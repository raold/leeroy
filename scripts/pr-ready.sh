#!/usr/bin/env bash
# Pre-merge readiness gate for leeroy pull requests.
#   pr-ready.sh <pr-number> [--json] [--codex-skip "<reason>"]
# Prints one line per source it read (checks, threads, review, codex), then "ready" or the reasons why not.
# Codex decides too, whoever else reviewed: not ready before it has finished on the last non-merge commit or a
# later merge of main, while a review of it is requested or running, or when it failed, cannot be read or does not
# say whether it has findings. A finding it stated on any commit of the pull request needs a resolved thread or a
# clean word of Codex's that isn't older, on that commit or a later one; one of its security review needs a resolved
# thread of that review or its own word, never the code review's. Its markers and `claude-local reviewed <sha>` count
# at the top of a comment only, not in a quote or a code block. --codex-skip goes on without Codex, prints the reason
# and the state it skipped, and lifts neither a stated finding nor a running review: wait for that.
# A required check that is SKIPPED is excused only when main's scripts/ci/suites.py names it as a suite, plan succeeded
# in the newest ci run on this head, that run is complete, no attempt of it was cancelled, and the check is a job of its
# newest attempt. Nothing is excused when the pull request changes ci's own files (workflows, actions, scripts/ci), or
# when the list of its files cannot be read or is not complete.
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
        --json baseRefName,isDraft,mergeStateStatus,headRefOid,statusCheckRollup,changedFiles \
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
# The newest ci run on the head and its jobs, by default those of its newest attempt, say who skipped a check; its
# earlier attempts and the pull request's files, whether that counts.
echo '{"workflow_runs":[]}' >"$tmp/runs.json"
echo '[]' >"$tmp/jobs.json"
echo null >"$tmp/files.json"
if grep -q '"SKIPPED"' "$tmp/pr.json"; then
    head=$("$py" -c 'import json,sys; sys.stdout.write(json.load(open(sys.argv[1]))["headRefOid"])' "$tmp/pr.json") ||
        err "reading the head of pr $pr failed"
    ghc api "repos/$repo/actions/workflows/ci.yml/runs?head_sha=$head&per_page=100" >"$tmp/runs.json" ||
        err "reading ci's runs failed"
    newest=$("$py" -c '
import json, sys
runs = json.load(open(sys.argv[1], encoding="utf-8"))["workflow_runs"]
sys.stdout.write("{id} {run_attempt}".format_map(max(runs, key=lambda r: r["run_number"])) if runs else "")' "$tmp/runs.json") || err "reading ci's newest run failed"
    read -r run attempts <<<"$newest"
    [ -z "$run" ] || ghc api --paginate --slurp "repos/$repo/actions/runs/$run/jobs?per_page=100" >"$tmp/jobs.json" ||
        err "reading the jobs of ci run $run failed"
    for ((n = 1; n < ${attempts:-1}; n++)); do
        ghc api "repos/$repo/actions/runs/$run/attempts/$n" >"$tmp/attempt-$n.json" ||
            err "reading attempt $n of ci run $run failed"
    done
    ghc api --paginate --slurp "repos/$repo/pulls/$pr/files?per_page=100" >"$tmp/files.json" ||
        echo null >"$tmp/files.json"
fi
ghc api --paginate --slurp "repos/$repo/pulls/$pr/commits" >"$tmp/commits.json" || err "reading commits failed"
ghc api --paginate --slurp "repos/$repo/pulls/$pr/comments" >"$tmp/rcomments.json" || err "reading review comments failed"
ghc api --paginate --slurp "repos/$repo/pulls/$pr/reviews" >"$tmp/reviews.json" || err "reading reviews failed"
ghc api --paginate --slurp "repos/$repo/issues/$pr/comments" >"$tmp/icomments.json" || err "reading PR comments failed"
ghc api graphql -F owner="${repo%%/*}" -F name="${repo##*/}" -F number="$pr" -f query='
query($owner:String!,$name:String!,$number:Int!){
  repository(owner:$owner,name:$name){
    object(expression:"main:scripts/ci/suites.py"){ ... on Blob{ text } }
    pullRequest(number:$number){
      reviewThreads(first:100){ pageInfo{hasNextPage} nodes{
        isResolved comments(first:1){ nodes{ author{ login __typename } originalCommit{ oid } body } }
      } }
    }
  }
}' >"$tmp/threads.json" || err "reading review threads failed"

set +e
PYTHONIOENCODING=utf-8 "$py" - "$tmp" "$json" "$bot" "$skip" <<'PY'
import ast, json, re, sys
from datetime import datetime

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
    """(whether it is one of the security review's, its commit) of a thread of Codex's, or None for another's."""
    # GraphQL gives the App's login without the [bot] suffix, and its type as __typename.
    first = ((t.get("comments") or {}).get("nodes") or [{}])[0]
    author = first.get("author") or {}
    if not is_codex({"login": author.get("login"), "type": author.get("__typename")}):
        return None
    # Every thread seen so far carries codex-code-review-finding, and one without a marker counts as the code review's.
    return (bool(re.search(r"<!-- codex-security[\w-]*:", first.get("body") or "")),
            (first.get("originalCommit") or {}).get("oid") or "unknown")


def is_covered(sha, covered):
    return len(sha) >= 7 and any(c.startswith(sha) for c in covered)


# Codex starts a comment with its marker, or with the summary's own and then the marker.
TOP = r"(?:<!-- [\w-]+ -->\r?\n)?<!-- "


def codex_comments(comments, marker):
    return [c for c in comments if is_codex(c.get("user")) and re.match(f"{TOP}{marker}:", c.get("body") or "")]


def codex_state(c):
    """One state comment of Codex's as (its code review, why it cannot be read). Both are None in one that names
    no code review."""
    m = re.match(TOP + "codex-review-state:v1 (.*?) -->", c["body"])
    try:
        st = json.loads(m[1])["code_review"]
        status, sha = st["status"], st["commit_sha"]
    except (ValueError, KeyError, TypeError):
        return None, "its state comment has another form"
    if status is None and sha is None:
        return None, None
    if status not in ("running", "completed", "failed"):
        return None, f"unknown status {status}"
    if not re.fullmatch(r"[0-9a-f]{40}", str(sha)):
        return None, "it names no commit"
    return st, None


def security_review(body):
    """Why Codex's security review keeps this state comment from being clean, or None. Most hold an empty one."""
    try:
        review = json.loads(re.match(TOP + "codex-review-state:v1 (.*?) -->", body)[1]).get("security_review") or {}
        status, at = review.get("status"), short(review.get("commit_sha") or "")
        if status == "completed" or not any(review.values()):
            return None
        return f"of {at} " + {"failed": "failed", None: "has no status"}.get(status, f"is {status}")
    except (AttributeError, TypeError, ValueError):
        return "cannot be read"


def review_parts(body):
    """The text of a state comment without its security review, and that of the security review, readable or not."""
    pieces = re.split(r'"(code|security)_review"\s*:', body)
    code, security = pieces[0], ""
    for name, text in zip(pieces[1::2], pieces[2::2]):
        if name == "security":  # what stands behind the state is no word of this review's
            inside, _, text = text.partition("-->")
            security += inside
        code += text
    return code, security


def states_finding(part):
    """Whether this part of a state comment says that findings are open or leaves open whether they are."""
    flag = r'"has_%s_findings"\s*:%s'
    return bool(re.search(flag % ("unresolved", r"(?!\s*(?:false|null)\b)"), part)
                or re.search(flag % ("any", r"(?!\s*(?:false|null)\b)"), part)
                and not re.search(flag % ("unresolved", r"\s*false\b"), part))


def stated_commit(body):
    m = re.search(r'"commit_sha"\s*:\s*"([0-9a-f]{7,40})"', body)
    return m[1] if m else ""


def short(sha):
    return sha[:7] or "an unnamed commit"


def receipt_commit(body):
    """The commit a clean receipt of Codex's names, or nothing."""
    m = re.match(TOP + r"codex-review-receipt:v1 -->[\s\S]*?Reviewed commit:\*\* `([0-9a-f]{7,40})`", body)
    return m[1] if m and "find any major issues" in body else ""


def same_finish(receipt, state):
    """Whether a receipt of this time may speak for the findings of a state updated at that one. Codex posts it 1 to
    5 s before it updates its state, and a review takes a minute or more: an older one is of an earlier review."""
    try:
        given, stated = (datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ") for at in (receipt, state))
    except ValueError:
        return False
    return (stated - given).total_seconds() <= 30


def codex_requested(comments):
    """When a maintainer last asked for a code review in a comment, or nothing."""
    return max((c.get("created_at") or "" for c in comments
                if is_maintainer(c) and re.search(r"(?mi)^\s*@codex\s+review\b", c.get("body") or "")), default="")


def codex_findings(comments, judged, order, covered):
    """(what a finished review says of findings, why findings block the merge, whether it says nothing of them).
    A finding on any commit of the pull request blocks until it is settled on that commit or a later one: one stated
    in a state comment by a resolved thread of the same review, any of the code review's by a clean receipt or a clean
    finish that isn't older."""
    receipts = [(receipt_commit(c["body"]), c.get("created_at") or "")
                for c in codex_comments(comments, "codex-review-receipt")]
    last = order.index(covered[0])

    def place(sha):
        return next((i for i, c in enumerate(order) if len(sha) >= 7 and c.startswith(sha)), -1)

    def onward(sha):
        """The first commit whose review speaks for this one; the last real one when it left the pull request."""
        return last if place(sha) < 0 else min(place(sha), last)

    def clean(sha):
        """When Codex last gave a clean receipt for this commit or a later one, or nothing."""
        return max((when for named, when in receipts if place(named) >= onward(sha)), default="")

    def settled(sha, state):
        """Whether that receipt is of the review this state comment tells of, or of a later one."""
        return same_finish(clean(sha), state.get("updated_at") or "")

    def finished_clean(sha, when):
        """Codex finished without open findings on a later commit; most clean reviews leave a receipt, not all."""
        return bool(sha) and any(
            st and st["status"] == "completed" and st.get("has_unresolved_findings") is False
            and not security_review(c["body"])
            and (c.get("updated_at") or "") > when
            and place(st["commit_sha"]) >= (last if place(sha) < 0 else place(sha) + 1) for c, st, _ in judged)

    here = [(c, st) for c, st, _ in judged if st and st["commit_sha"] in covered and st["status"] != "running"]
    at = here[-1][1]["commit_sha"][:7] if here else ""
    said, blocks = "", []
    # A finding posted as a plain comment has no thread. Its marker counts wherever it stands: that only blocks.
    for c in comments:
        body = c.get("body") or ""
        if is_codex(c.get("user")) and "<!-- codex-code-review-finding:" in body:
            sha = max(re.findall(r"/blob/([0-9a-f]{40})/", body), key=place, default="")
            when = c.get("created_at") or "9999"
            if clean(sha) <= when and not finished_clean(sha, when):
                said = said or f"finished with a finding on {short(sha)}, posted as a comment"
                blocks.append(f"Codex posted a finding on {short(sha)} as a comment, with no clean receipt after it")
    # The flags cover the whole pull request, not only the commit the state names. The state is not updated when a
    # thread is resolved, so the threads decide.
    def own_threads(of_security):
        """The commits of this review's threads, how many of them are open, and both in words."""
        own = [(codex_thread(t)[1], t["isResolved"]) for t in threads["nodes"]
               if codex_thread(t) and codex_thread(t)[0] == of_security]
        left = sum(1 for _, resolved in own if not resolved)
        return [named for named, _ in own], left, f"{left} of its {len(own)} thread(s) open"

    for c, _, _ in judged:
        code, security = review_parts(c["body"])
        if states_finding(security):
            sha = stated_commit(security)
            on = short(sha)
            own, left, count = own_threads(True)
            said = said or f"finished with security findings on {on}, {count}"
            if left:
                blocks.append(f"Codex's security findings on {on} have {left} open thread(s)")
            elif not any(place(named) >= onward(sha) for named in own):
                blocks.append(f"Codex's security review has findings on {on}, and no resolved thread of its own "
                              "settles them")
        if not states_finding(code):
            continue
        sha = stated_commit(code)
        on = short(sha)
        own, left, count = own_threads(False)
        if settled(sha, c):
            said = said or f"finished on {on} with a clean receipt, the findings are on other commits"
        elif left:
            said = said or f"finished with findings on {on}, {count}"
            blocks.append(f"Codex's findings on {on} have {left} open thread(s)")
        elif any(place(named) >= onward(sha) for named in own):
            said = said or f"finished with findings on {on}, {count}"
        elif not finished_clean(sha, c.get("updated_at") or "9999"):
            said = said or f"finished on {on}, findings on the pull request, {count}"
            blocks.append("Codex reports findings, and neither a thread of its own nor a clean receipt settles them "
                          f"on {on}")
    blocks = list(dict.fromkeys(blocks))
    unstated = [c for c, st in here if not isinstance(st.get("has_unresolved_findings"), bool)]
    if unstated:
        clear = all(settled("", c) for c in unstated)
        word = "with a clean receipt" if clear else "without a word on findings"
        return said or f"finished on {at} {word}", blocks, not clear
    if any(st.get("has_any_findings") for _, st in here):
        return said or f"finished on {at}, the pull request's findings are resolved", blocks, False
    return said or f"finished clean on {at}", blocks, False


def codex(comments, order, covered, reviewed):
    """(what Codex's comments say, why they block the merge whatever is skipped, why its state does or None).
    `order` are the pull request's commits, `covered` the last real one and the merges of main after it, `reviewed`
    whether one of Codex's own reviews names one of them. Every state comment is judged, whichever is newest."""
    head = covered[0][:7]
    judged = [(c, *codex_state(c)) for c in codex_comments(comments, "codex-review-state")]
    states = [st for _, st, _ in judged if st]
    finished, blocks, silent = codex_findings(comments, judged, order, covered)
    # Read from the text, so that a state we cannot read hides no running review.
    texts = [c["body"] for c, _, _ in judged]
    running = [short(stated_commit(text)) for text in texts if re.search(r'"status"\s*:\s*"running"', text)]
    blocks += [f"Codex is still reviewing {at}" for at in dict.fromkeys(running)]
    line = f"still running on {running[0]}" if running else ""
    for _, _, broken in judged:
        if broken:
            line += ("; " if line else "") + f"unreadable, {broken}"
            return line, blocks, f"Codex's state cannot be read: {broken}"
    if running:
        return line, blocks, None
    asked = codex_requested(comments)
    answers = [c.get("updated_at") or "" for c, _, _ in judged]
    answers += [c.get("created_at") or "" for c in codex_comments(comments, "codex-review-receipt")
                if is_covered(receipt_commit(c["body"]), covered)]
    if asked and asked >= max(answers, default=""):
        # Codex answers a request within seconds by setting its state to running, or without one by its receipt.
        return (f"requested at {asked}, not started", blocks,
                f"a Codex review was requested at {asked} and has not started")
    why = next(filter(None, map(security_review, texts)), None)
    if why:
        return f"its security review {why}", blocks, f"Codex's security review {why}"
    here = [st for st in states if st["commit_sha"] in covered]
    for st in here:
        if st["status"] == "failed":
            return f"failed on {st['commit_sha'][:7]}", blocks, f"Codex's review of {st['commit_sha'][:7]} failed"
    if here:
        at = here[-1]["commit_sha"][:7]
        return finished, blocks, f"Codex finished on {at} without saying whether it has findings" if silent else None
    if reviewed:
        return f"no state for {head}, only its review", blocks, None
    latest = "".join(f" (its latest is {st['status']} on {st['commit_sha'][:7]})" for st in states[-1:])
    return (f"nothing on {head}{latest}", blocks,
            f"Codex hasn't started or hasn't finished; wait (nothing from it on {head})")


def suite_names(blob):
    """The suites plan may skip, by main's own table of them. Empty when main has none or it cannot be read."""
    try:
        table = next(node.value for node in ast.parse(blob["text"]).body
                     if isinstance(node, ast.Assign) and [getattr(t, "id", "") for t in node.targets] == ["SUITES"])
        names = [key.value for key in table.keys]
    except (AttributeError, KeyError, StopIteration, SyntaxError, TypeError, ValueError):
        return []
    return [name for name in names if name not in ("shellcheck", "secrets", "plan", "verify-observe")]


def nothing_excused():
    """Why no skipped check of this pull request is excused, or None. Plan and the suites' conditions run as the pull
    request has them, so what it changes of ci's own files may be what skipped a suite."""
    if not suites:
        return (", and main has no scripts/ci/suites.py" if repository["object"] is None else
                ", and scripts/ci/suites.py on main cannot be read")
    try:
        files = flatten(load("files"))
        listed = len({f["filename"] for f in files})
        names = [f[key] for f in files for key in ("filename", "previous_filename")
                 if key == "filename" or f["status"] == "renamed"]
        own = [n for n in names if (n + "/").startswith((".github/workflows/", ".github/actions/", "scripts/ci/"))]
    except (KeyError, TypeError, ValueError):
        return ", and the list of changed files cannot be read"
    if own:
        return f", and the pull request changes {own[0]}"
    if listed != pr.get("changedFiles"):
        return f", and the list of changed files is not complete ({listed} of {pr.get('changedFiles')})"
    return None


def job_id(check):
    """The Actions job behind a check, whatever the check and its workflow are named."""
    m = re.search(r"/actions/runs/\d+/job/(\d+)$", check.get("detailsUrl") or "")
    return int(m[1]) if m else None


def not_excused(name, check):
    """Why the skipped check of this name is not excused, or None when ci's plan skipped it."""
    if closed:
        return closed
    if name not in suites:
        return ", which plan may not decide"
    if not ci:
        return ", and there is no ci run on this head"
    # A cancelled attempt shows its suites as skipped without anybody having decided it, and a later one may copy them.
    for n in range(ci["run_attempt"], 0, -1):
        attempt = ci if n == ci["run_attempt"] else load(f"attempt-{n}")
        how = attempt["conclusion"] if attempt["status"] == "completed" else attempt["status"]
        if how not in ("success", "failure"):
            clears = "; only a new run (a push) clears that" if attempt["status"] == "completed" else ""
            return f", and {'' if attempt is ci else f'attempt {n} of '}the newest ci run is {how}{clears}"
    plans = [j["conclusion"] or j["status"] for j in jobs if j["name"] == "plan"]
    if plans != ["success"]:
        return f", and plan is {plans[0]}" if plans else ", and the newest ci run has no plan"
    if job_id(check) not in [j["id"] for j in jobs if j["name"] == name and j["conclusion"] == "skipped"]:
        return ", and the newest ci run did not skip it"
    return None


def outdated(name, check, checks):
    """Whether an older ci run on this head skipped the suite and the newest has a check of its own for it."""
    newest = [j["id"] for j in jobs if j["name"] == name]
    older = re.search(r"/actions/runs/(\d+)/", check.get("detailsUrl") or "")
    return (not closed and name in suites and bool(older)
            and int(older[1]) in [r["id"] for r in runs if r["id"] != ci["id"]]
            and any(job_id(c) in newest for c in checks))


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
repository = load("threads")["data"]["repository"]
threads = repository["pullRequest"]["reviewThreads"]
suites = suite_names(repository["object"])
runs = [r for r in load("runs")["workflow_runs"] if r["head_sha"] == pr["headRefOid"]]
ci = max(runs, key=lambda r: r["run_number"], default=None)
jobs = [j for page in load("jobs") for j in page["jobs"]
        if ci and (j["run_id"], j["run_attempt"]) == (ci["id"], ci["run_attempt"])]
closed = nothing_excused()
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
excused = []
for ctx in required:
    checks = [r for r in pr["statusCheckRollup"] or []
              if r.get("name") == ctx or r.get("context") == ctx]
    if not checks:
        reasons.append(f"required check {ctx} is missing")
        continue
    for r in checks:
        res = r.get("conclusion") or r.get("state") or r.get("status") or "PENDING"
        if res == "SUCCESS" or res == "SKIPPED" and outdated(ctx, r, checks):
            continue
        why = not_excused(ctx, r) if res == "SKIPPED" else ""
        if why is not None:
            reasons.append(f"required check {ctx} is {res}{why}")
            break
        excused.append(ctx)
if excused:
    sources["skipped by plan"] = ", ".join(dict.fromkeys(excused))

if threads["pageInfo"]["hasNextPage"]:
    reasons.append("more than 100 review threads; cannot verify all resolved")
open_threads = sum(1 for t in threads["nodes"] if not t["isResolved"])
if open_threads:
    reasons.append(f"{open_threads} unresolved review thread(s)")
sources["threads"] = f"{open_threads} open of {len(threads['nodes'])}"

# The checks belong to the head read first; a push in between, or the API's limit of 250 commits, breaks the pair.
if commits and commits[-1]["sha"] != pr["headRefOid"]:
    reasons.append(f"the head is {pr['headRefOid'][:7]} but the commits end at {commits[-1]['sha'][:7]}; run this again")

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
    for c in codex_comments(icomments, "codex-review-state"):
        st, _ = codex_state(c)
        if st and st["status"] == "completed":
            seen.append(("Codex", st["commit_sha"]))
    for c in codex_comments(icomments, "codex-review-receipt"):
        if receipt_commit(c["body"]):
            seen.append(("Codex", receipt_commit(c["body"])))
    for c in icomments:
        m = re.match(r"claude-local reviewed ([0-9a-f]{7,40})", c.get("body") or "")
        if m and is_maintainer(c):
            seen.append((f"claude-local ({(c.get('user') or {}).get('login')})", m[1]))
    # The last real commit, or a merge of main made after it, counts as reviewed.
    covered = [c["sha"] for c in commits[commits.index(last):]]
    on_head = [(who, s) for who, s in seen if is_covered(s, covered)]
    if on_head:
        sources["review"] = ", ".join(dict.fromkeys(f"{who} on {s[:7]}" for who, s in on_head))
    else:
        reasons.append(f"last non-merge commit {sha[:7]} has no review of that commit")
        older = [(i, who, c["sha"][:7]) for i, c in enumerate(commits) for who, s in seen if c["sha"].startswith(s)]
        latest = ", the latest is {1} on {2}".format(*max(older)) if older else ""
        sources["review"] = f"none on {sha[:7]}{latest}"
    sources["codex"], blocks, waiting = codex(icomments, [c["sha"] for c in commits], covered,
                                              any(who == "Codex" for who, _ in on_head))
    reasons += blocks
    if waiting and not skip:
        reasons.append(waiting)
if skip:
    sources["codex skip"] = " ".join(skip.split())

ready = not reasons
if as_json:
    print(json.dumps({"ready": ready, "reasons": reasons, "head": pr["headRefOid"],
                      **{name.replace(" ", "_"): line for name, line in sources.items()}}))
else:
    for name, line in sources.items():  # on one line each: a line break could print a "ready" of its own
        print(f"{name}: {' '.join(line.split())}")
    print("ready" if ready else "not ready:")
    for r in reasons:
        print(" ".join(r.split()))
sys.exit(0 if ready else 10)
PY
rc=$?
[ "$rc" -eq 0 ] || [ "$rc" -eq 10 ] || err "evaluation failed"
[ "$rc" -eq 0 ] || rc=1
exit "$rc"
