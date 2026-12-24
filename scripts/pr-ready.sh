#!/usr/bin/env bash
# Pre-merge readiness gate for leeroy pull requests.
#   pr-ready.sh <pr-number> [--json] [--codex-skip "<reason>"]
# Prints one line per source it read (checks, threads, review, codex), then "ready" or the reasons why not.
# Codex's own state for the head commit decides too, whoever else reviewed it: not ready while its review is
# requested, running, failed or unreadable, or while its findings are open. --codex-skip goes on without Codex's
# state and prints the reason; it lifts nothing else.
# Exit 0 ready, 1 not ready (reasons printed), 2 tool error.
# GH=<cmd> overrides the gh binary (tests); PR_READY_SLEEP overrides the 10 s UNKNOWN retry wait.
set -euo pipefail

repo=raold/leeroy
ruleset=26388753
gh_cmd=${GH:-gh}
bot=chatgpt-codex-connector

err() { printf 'pr-ready: %s\n' "$*" >&2; exit 2; }

pr=""
json=0
skip=""
while [ $# -gt 0 ]; do
    case "$1" in
        --json) json=1 ;;
        --codex-skip)
            case "${2:-}" in -*) ;; *[![:space:]]*) skip=$2 ;; esac
            [ -n "$skip" ] || err "--codex-skip needs a reason"
            shift ;;
        -*) err "unknown option $1" ;;
        *) [ -z "$pr" ] || err "one PR number only"; pr=$1 ;;
    esac
    shift
done
case "$pr" in ''|*[!0-9]*) err 'usage: pr-ready.sh <pr-number> [--json] [--codex-skip "<reason>"]' ;; esac

py=${PR_READY_PYTHON:-}
if [ -z "$py" ]; then
    if python3 -c '' >/dev/null 2>&1; then py=python3; else py=python; fi
fi

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# Not named gh: with the default GH the wrapper would call itself. Word splitting
# is intended so GH can carry arguments.
# shellcheck disable=SC2086
ghc() { command $gh_cmd "$@"; }

fetch_pr() {
    ghc pr view "$pr" --repo "$repo" \
        --json baseRefName,isDraft,mergeStateStatus,headRefOid,statusCheckRollup \
        >"$tmp/pr.json" || err "gh pr view $pr failed"
}

fetch_pr
state=$("$py" -c 'import json,sys; print(json.load(open(sys.argv[1]))["mergeStateStatus"])' "$tmp/pr.json")
tries=1
while [ "$state" = UNKNOWN ] && [ "$tries" -lt 6 ]; do
    sleep "${PR_READY_SLEEP:-10}"
    fetch_pr
    state=$("$py" -c 'import json,sys; print(json.load(open(sys.argv[1]))["mergeStateStatus"])' "$tmp/pr.json")
    tries=$((tries + 1))
done

ghc api "repos/$repo/rulesets/$ruleset" >"$tmp/ruleset.json" || err "reading ruleset $ruleset failed"
ghc api --paginate --slurp "repos/$repo/pulls/$pr/commits" >"$tmp/commits.json" || err "reading commits failed"
ghc api --paginate --slurp "repos/$repo/pulls/$pr/comments" >"$tmp/rcomments.json" || err "reading review comments failed"
ghc api --paginate --slurp "repos/$repo/pulls/$pr/reviews" >"$tmp/reviews.json" || err "reading reviews failed"
ghc api --paginate --slurp "repos/$repo/issues/$pr/comments" >"$tmp/icomments.json" || err "reading PR comments failed"
ghc api graphql -F owner="${repo%%/*}" -F name="${repo##*/}" -F number="$pr" -f query='
query($owner:String!,$name:String!,$number:Int!){
  repository(owner:$owner,name:$name){
    pullRequest(number:$number){
      reviewThreads(first:100){ pageInfo{hasNextPage} nodes{
        isResolved comments(first:1){ nodes{ author{ login __typename } } }
      } }
    }
  }
}' >"$tmp/threads.json" || err "reading review threads failed"

set +e
PYTHONIOENCODING=utf-8 "$py" - "$tmp" "$json" "$bot" "$skip" <<'PY'
import json, re, sys

tmp, as_json, bot, skip = sys.argv[1], sys.argv[2] == "1", sys.argv[3], sys.argv[4]
sys.stdout.reconfigure(newline="\n")


def load(name):
    with open(f"{tmp}/{name}.json", encoding="utf-8") as f:
        return json.load(f)


def flatten(pages):
    out = []
    for p in pages:
        out.extend(p if isinstance(p, list) else [p])
    return out


def is_codex(user):
    # The App's own login carries the [bot] suffix, which no human account can have;
    # a bare login counts only when GitHub types the account as a Bot.
    user = user or {}
    name = user.get("login") or ""
    return name == f"{bot}[bot]" or (name == bot and user.get("type") == "Bot")


def codex_thread(t):
    # GraphQL gives the App's login without the [bot] suffix, and its type as __typename.
    first = ((t.get("comments") or {}).get("nodes") or [{}])[0]
    author = first.get("author") or {}
    return is_codex({"login": author.get("login"), "type": author.get("__typename")})


def codex_state(comments):
    """Codex's newest state comment as (when it was updated, its code review, why it cannot be read). The review
    is None without such a comment, and in one that names no code review."""
    found = [c for c in comments if is_codex(c.get("user")) and "<!-- codex-review-state:" in (c.get("body") or "")]
    if not found:
        return "", None, None
    c = max(found, key=lambda c: c.get("updated_at") or "")
    m = re.search(r"<!-- codex-review-state:v1 (.*?) -->", c["body"])
    try:
        st = json.loads(m[1])["code_review"]
        status, sha = st["status"], st["commit_sha"]
    except (ValueError, KeyError, TypeError):
        return "", None, "its state comment has another form"
    if status is None and sha is None:
        return c.get("updated_at") or "", None, None
    if status not in ("running", "completed", "failed"):
        return "", None, f"unknown status {status}"
    if not re.fullmatch(r"[0-9a-f]{40}", str(sha)):
        return "", None, "it names no commit"
    return c.get("updated_at") or "", st, None


def codex_requested(comments):
    """When a maintainer last asked for a code review in a comment, or nothing."""
    return max((c.get("created_at") or "" for c in comments
                if is_maintainer(c) and re.search(r"(?mi)^\s*@codex\s+review\b", c.get("body") or "")), default="")


def codex(comments, covered, reviewed):
    """(what Codex's state says about the head commit, why that blocks the merge or None). `covered` are the last
    real commit and the merges of main after it, `reviewed` whether one of Codex's own reviews names one of them."""
    updated, st, broken = codex_state(comments)
    if broken:
        return f"unreadable, {broken}", f"Codex's state cannot be read: {broken}"
    here = st is not None and st["commit_sha"] in covered
    at = st["commit_sha"][:7] if st else ""
    if here and st["status"] == "running":
        return f"still running on {at}", f"Codex is still reviewing {at}"
    asked = codex_requested(comments)
    if asked and asked >= updated:
        # Codex answers a request within seconds by setting its state to running.
        return f"requested at {asked}, not started", f"a Codex review was requested at {asked} and has not started"
    if not here:
        latest = f" (its latest is {st['status']} on {at})" if st else ""
        if reviewed:
            return f"no state for {covered[0][:7]}, only its review", None
        return f"none, it never started on {covered[0][:7]}{latest}", None
    if st["status"] == "failed":
        return f"failed on {at}", f"Codex's review of {at} failed"
    if st.get("has_unresolved_findings") is None:
        return f"finished on {at}, findings not stated", None
    if not st.get("has_unresolved_findings"):
        return f"finished with findings on {at}, resolved" if st.get("has_any_findings") else f"finished clean on {at}", None
    # The state is not updated when a thread is resolved, so the threads decide.
    own = [t for t in threads["nodes"] if codex_thread(t)]
    left = sum(1 for t in own if not t["isResolved"])
    line = f"finished with findings on {at}, {left} of its {len(own)} thread(s) open"
    if left:
        return line, f"Codex's findings on {at} have {left} open thread(s)"
    return line, None if own else f"Codex reports findings on {at} but has no thread to resolve"


def count_checks(rollup):
    passed, pending, failed, skipped = 0, 0, [], 0
    for r in rollup:
        res = r.get("conclusion") or r.get("state") or "PENDING"
        if res == "SUCCESS":
            passed += 1
        elif res in ("SKIPPED", "NEUTRAL"):
            skipped += 1
        elif res in ("PENDING", "EXPECTED"):
            pending += 1
        else:
            failed.append(r.get("name") or r.get("context") or "?")
    line = f"{passed} passed, {pending} pending, {len(failed)} failed"
    if failed:
        line += f" ({', '.join(failed)})"
    return line + (f", {skipped} skipped" if skipped else "")


def is_maintainer(c):
    # A claude-local receipt counts only from someone who can write to the repo.
    return (c.get("author_association") in ("OWNER", "MEMBER", "COLLABORATOR")
            or (c.get("user") or {}).get("login") == "raold")


pr, ruleset = load("pr"), load("ruleset")
commits, rcomments = flatten(load("commits")), flatten(load("rcomments"))
icomments = flatten(load("icomments"))
threads = load("threads")["data"]["repository"]["pullRequest"]["reviewThreads"]
reasons = []
sources = {"checks": count_checks(pr["statusCheckRollup"] or [])}

if pr["baseRefName"] != "main":
    reasons.append(f"base is {pr['baseRefName']}, not main")
if pr["isDraft"]:
    reasons.append("PR is a draft")
if pr["mergeStateStatus"] != "CLEAN":
    reasons.append(f"mergeStateStatus is {pr['mergeStateStatus']}, not CLEAN")

required = []
for rule in ruleset.get("rules", []):
    if rule.get("type") == "required_status_checks":
        required += [c["context"] for c in rule["parameters"]["required_status_checks"]]
if not required:
    reasons.append("ruleset lists no required status checks")
for ctx in required:
    runs = [r for r in pr["statusCheckRollup"] or []
            if r.get("name") == ctx or r.get("context") == ctx]
    if not runs:
        reasons.append(f"required check {ctx} is missing")
        continue
    for r in runs:
        res = r.get("conclusion") or r.get("state") or r.get("status") or "PENDING"
        if res != "SUCCESS":
            reasons.append(f"required check {ctx} is {res}")
            break

if threads["pageInfo"]["hasNextPage"]:
    reasons.append("more than 100 review threads; cannot verify all resolved")
open_threads = sum(1 for t in threads["nodes"] if not t["isResolved"])
if open_threads:
    reasons.append(f"{open_threads} unresolved review thread(s)")
sources["threads"] = f"{open_threads} open of {len(threads['nodes'])}"

real = [c for c in commits if len(c.get("parents", [])) < 2]
if not real:
    reasons.append("PR has no non-merge commit")
    sources["review"] = sources["codex"] = "no commit to review"
else:
    last = real[-1]
    sha = last["sha"]
    # (who, commit) of each review, bound by SHA: a review of an older revision proves nothing.
    seen = []
    for r in flatten(load("reviews")):
        if is_codex(r.get("user")) and r.get("commit_id"):
            seen.append(("Codex", r["commit_id"]))
    for c in rcomments:
        # Only original_commit_id: GitHub moves commit_id to the newest head while the
        # commented line is unchanged, so it would vouch for commits the bot never saw.
        if is_codex(c.get("user")) and c.get("original_commit_id"):
            seen.append(("Codex", c["original_commit_id"]))
    for c in icomments:
        body = c.get("body") or ""
        if is_codex(c.get("user")):
            m = re.search(r"<!-- codex-review-state:v1 (.*?) -->", body)
            if m:
                try:
                    st = json.loads(m[1])["code_review"] or {}
                except (ValueError, KeyError, TypeError):
                    st = {}
                if st.get("status") == "completed" and st.get("commit_sha"):
                    seen.append(("Codex", st["commit_sha"]))
            elif "<!-- codex-review-receipt:v1 -->" in body:
                m = re.search(r"Reviewed commit:\*\* `([0-9a-f]{7,40})`", body)
                if m:
                    seen.append(("Codex", m[1]))
        if is_maintainer(c):
            who = f"claude-local ({(c.get('user') or {}).get('login')})"
            seen += [(who, sha) for sha in re.findall(r"claude-local reviewed ([0-9a-f]{7,40})", body)]
    # The last real commit, or a merge of main made after it, counts as reviewed.
    covered = [c["sha"] for c in commits[commits.index(last):]]
    on_head = [(who, s) for who, s in seen if len(s) >= 7 and any(c.startswith(s) for c in covered)]
    if on_head:
        sources["review"] = ", ".join(dict.fromkeys(f"{who} on {s[:7]}" for who, s in on_head))
    else:
        reasons.append(f"last non-merge commit {sha[:7]} has no review of that commit")
        older = [(i, who, c["sha"][:7]) for i, c in enumerate(commits) for who, s in seen if c["sha"].startswith(s)]
        latest = ", the latest is {1} on {2}".format(*max(older)) if older else ""
        sources["review"] = f"none on {sha[:7]}{latest}"
    sources["codex"], blocked = codex(icomments, covered, any(who == "Codex" for who, _ in on_head))
    if blocked and not skip:
        reasons.append(blocked)
if skip:
    sources["codex skip"] = skip

ready = not reasons
if as_json:
    print(json.dumps({"ready": ready, "reasons": reasons, "head": pr["headRefOid"],
                      **{name.replace(" ", "_"): line for name, line in sources.items()}}))
else:
    for name, line in sources.items():
        print(f"{name}: {line}")
    print("ready" if ready else "not ready:")
    for r in reasons:
        print(r)
sys.exit(0 if ready else 10)
PY
rc=$?
[ "$rc" -eq 0 ] || [ "$rc" -eq 10 ] || err "evaluation failed"
[ "$rc" -eq 0 ] || rc=1
exit "$rc"
