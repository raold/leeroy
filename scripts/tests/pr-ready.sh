#!/usr/bin/env bash
# scripts/pr-ready.sh against a stub gh returning canned JSON; no network, nothing real.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
fix="$tmp/fix"
mkdir -p "$fix"

cat >"$tmp/gh" <<'STUB'
#!/usr/bin/env bash
case "$*" in
    "pr view"*) cat "$FIX/pr.json" ;;
    *rulesets/*) cat "$FIX/ruleset.json" ;;
    *pulls/*/commits*) cat "$FIX/commits.json" ;;
    *pulls/*/comments*) cat "$FIX/rcomments.json" ;;
    *pulls/*/reviews*) cat "$FIX/reviews.json" ;;
    *issues/*/comments*) cat "$FIX/icomments.json" ;;
    "api graphql"*) cat "$FIX/threads.json" ;;
    *) echo "stub gh: unexpected $*" >&2; exit 9 ;;
esac
STUB
chmod +x "$tmp/gh"

# Scenario knobs, reset by reset().
reset() {
    BASE=main DRAFT=false MERGE=CLEAN
    LEAVE_OUT="" FAIL_CHECK="" THREAD=true
    REVIEW_SHA=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb REVIEWER="chatgpt-codex-connector[bot]" LOCAL_BODY="" TOP_MERGE=false
    ISSUE_BODY="" INLINE_SHA="" INLINE_NOW="" REVIEWER_TYPE=Bot LOCAL_ASSOC=OWNER LOCAL_USER=raold NO_REVIEW=false
    PENDING_CHECK="" CODEX_THREAD=""
    STATE="" STATE_SHA=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb STATE_FINDINGS=null STATE_USER="chatgpt-codex-connector[bot]"
    REQUESTED="" REQUEST_ASSOC=OWNER
}

# A head commit covered by a claude-local receipt only, so that nothing but Codex's state decides.
receipt_only() {
    reset
    NO_REVIEW=true LOCAL_BODY="claude-local reviewed bbbbbbb"
}

write() {
    local rollup="" ctx
    for ctx in shellcheck secrets leeroy-tests mind voice dojo-tests dojo voice-rehearsal; do
        [ "$ctx" = "$LEAVE_OUT" ] && continue
        local concl=SUCCESS
        [ "$ctx" = "$FAIL_CHECK" ] && concl=FAILURE
        if [ "$ctx" = "$PENDING_CHECK" ]; then
            rollup+="{\"__typename\":\"CheckRun\",\"name\":\"$ctx\",\"status\":\"IN_PROGRESS\",\"conclusion\":\"\"},"
            continue
        fi
        rollup+="{\"__typename\":\"CheckRun\",\"name\":\"$ctx\",\"status\":\"COMPLETED\",\"conclusion\":\"$concl\"},"
    done
    rollup+='{"__typename":"StatusContext","context":"unrelated","state":"FAILURE"}'
    cat >"$fix/pr.json" <<JSON
{"baseRefName":"$BASE","isDraft":$DRAFT,"mergeStateStatus":"$MERGE","headRefOid":"cccccccccccccccccccccccccccccccccccccccc",
 "statusCheckRollup":[$rollup]}
JSON
    if [ "$NO_REVIEW" = true ]; then
        echo '[[]]' >"$fix/reviews.json"
    else
        echo "[[{\"user\":{\"login\":\"$REVIEWER\",\"type\":\"$REVIEWER_TYPE\"},\"state\":\"COMMENTED\",\"commit_id\":\"$REVIEW_SHA\"}]]" >"$fix/reviews.json"
    fi
    local ic=()
    [ -n "$LOCAL_BODY" ] && ic+=("{\"user\":{\"login\":\"$LOCAL_USER\"},\"author_association\":\"$LOCAL_ASSOC\",\"body\":\"$LOCAL_BODY\"}")
    [ -n "$ISSUE_BODY" ] && ic+=("{\"user\":{\"login\":\"chatgpt-codex-connector[bot]\",\"type\":\"Bot\"},\"body\":$ISSUE_BODY}")
    # Codex edits one state comment for the pull request's whole life: created early, updated at 10:00.
    [ -n "$STATE" ] && ic+=("{\"user\":{\"login\":\"$STATE_USER\",\"type\":\"Bot\"},\"created_at\":\"2026-11-25T08:00:00Z\",\"updated_at\":\"2026-11-25T10:00:00Z\",\"body\":\"<!-- codex-review-state:v1 {\\\"code_review\\\":{\\\"commit_sha\\\":\\\"$STATE_SHA\\\",\\\"has_any_findings\\\":$STATE_FINDINGS,\\\"has_unresolved_findings\\\":$STATE_FINDINGS,\\\"status\\\":\\\"$STATE\\\"}} -->\"}")
    [ -n "$REQUESTED" ] && ic+=("{\"user\":{\"login\":\"someone\"},\"author_association\":\"$REQUEST_ASSOC\",\"created_at\":\"2026-11-25T$REQUESTED:00Z\",\"updated_at\":\"2026-11-25T$REQUESTED:00Z\",\"body\":\"@codex review\"}")
    local IFS=,
    echo "[[${ic[*]}]]" >"$fix/icomments.json"
    unset IFS
    cat >"$fix/ruleset.json" <<'JSON'
{"id":26388753,"rules":[{"type":"deletion"},{"type":"required_status_checks","parameters":{"required_status_checks":[
{"context":"shellcheck"},{"context":"secrets"},{"context":"leeroy-tests"},{"context":"mind"},
{"context":"voice"},{"context":"dojo-tests"},{"context":"dojo"},{"context":"voice-rehearsal"}]}}]}
JSON
    local merge_entry=""
    if [ "$TOP_MERGE" = true ]; then
        merge_entry=',{"sha":"cccccccccccccccccccccccccccccccccccccccc","parents":[{"sha":"b"},{"sha":"m"}],"commit":{"committer":{"date":"2026-11-25T11:00:00Z"}}}'
    fi
    cat >"$fix/commits.json" <<JSON
[[{"sha":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","parents":[{"sha":"p"}],"commit":{"committer":{"date":"2026-11-25T08:00:00Z"}}},
{"sha":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","parents":[{"sha":"a"}],"commit":{"committer":{"date":"2026-11-25T09:00:00Z"}}}$merge_entry]]
JSON
    if [ -n "$INLINE_SHA" ]; then
        # GitHub keeps original_commit_id at the commit the comment was written on and moves
        # commit_id to the newest head while the commented line is unchanged.
        echo "[[{\"user\":{\"login\":\"chatgpt-codex-connector[bot]\"},\"original_commit_id\":\"$INLINE_SHA\",\"commit_id\":\"${INLINE_NOW:-$INLINE_SHA}\"}]]" >"$fix/rcomments.json"
    else
        echo '[[]]' >"$fix/rcomments.json"
    fi
    local codex_thread=""
    [ -n "$CODEX_THREAD" ] && codex_thread=",{\"isResolved\":$CODEX_THREAD,\"comments\":{\"nodes\":[{\"author\":{\"login\":\"chatgpt-codex-connector\",\"__typename\":\"Bot\"}}]}}"
    cat >"$fix/threads.json" <<JSON
{"data":{"repository":{"pullRequest":{"reviewThreads":{"pageInfo":{"hasNextPage":false},"nodes":[{"isResolved":true},{"isResolved":$THREAD}$codex_thread]}}}}}
JSON
}

pass=0 fail=0
run() { # name expected-rc expected-substring [extra args]
    local name=$1 want=$2 sub=$3 out rc
    shift 3
    write
    out=$(FIX="$fix" GH="$tmp/gh" PR_READY_SLEEP=0 bash "$here/pr-ready.sh" 7 "$@" 2>&1)
    rc=$?
    if [ "$rc" = "$want" ] && { [ -z "$sub" ] || [[ $out == *"$sub"* ]]; }; then
        pass=$((pass + 1)); echo "ok   $name"
    else
        fail=$((fail + 1)); echo "FAIL $name: rc=$rc (want $want), output: $out"
    fi
}

reset; run "ready" 0 ""
reset; BASE=feature; run "base not main" 1 "not main"
reset; DRAFT=true; run "draft" 1 "draft"
reset; MERGE=BLOCKED; run "not clean" 1 "BLOCKED"
reset; MERGE=UNKNOWN; run "unknown state gives up after retries" 1 "UNKNOWN"
reset; LEAVE_OUT=mind; run "required check missing" 1 "mind is missing"
reset; FAIL_CHECK=dojo; run "required check failing" 1 "dojo is FAILURE"
reset; THREAD=false; run "unresolved thread" 1 "unresolved review thread"
reset; TOP_MERGE=true; run "merge of main after reviewed commit is ready" 0 ""
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa; run "review of an older commit rejected" 1 "no review of that commit"
reset; TOP_MERGE=true REVIEW_SHA=cccccccccccccccccccccccccccccccccccccccc; run "review of the merge head accepted" 0 ""
reset; REVIEWER=someone-else; run "review by another account not accepted" 1 "no review of that commit"
reset; REVIEWER="chatgpt-codex-connector"; run "bare login typed Bot accepted" 0 ""
reset; REVIEWER="chatgpt-codex-connector" REVIEWER_TYPE=User; run "human account named like the bot rejected" 1 "no review of that commit"
reset; NO_REVIEW=true; run "no review at all rejected" 1 "no review of that commit"
reset; NO_REVIEW=true TOP_MERGE=true; run "merge head with no review at all rejected" 1 "no review of that commit"
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa LOCAL_USER=stranger LOCAL_ASSOC=NONE LOCAL_BODY="claude-local reviewed bbbbbbb"; run "claude-local from a stranger rejected" 1 "no review of that commit"
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa LOCAL_USER=helper LOCAL_ASSOC=COLLABORATOR LOCAL_BODY="claude-local reviewed bbbbbbb"; run "claude-local from a collaborator accepted" 0 ""
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa LOCAL_BODY="claude-local reviewed bbbbbbb"; run "claude-local prefix accepted" 0 ""
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa LOCAL_BODY="claude-local reviewed aaaaaaa"; run "claude-local for another commit rejected" 1 "no review of that commit"
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa INLINE_SHA=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb; run "inline comment on the commit accepted" 0 ""
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa INLINE_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa INLINE_NOW=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb; run "inline comment carried forward to an unreviewed commit rejected" 1 "no review of that commit"
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"status\":\"completed\",\"commit_sha\":\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\"}} -->"'; run "completed codex state receipt accepted" 0 ""
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa ISSUE_BODY='"<!-- codex-review-receipt:v1 --> - Reviewed commit:** `bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb`"'; run "codex receipt marker accepted" 0 ""
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"status\":\"running\",\"commit_sha\":\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\"}} -->"'; run "running codex state rejected" 1 "no review of that commit"
reset; run "json ready shape" 0 '"ready": true' --json
reset; DRAFT=true; run "json not-ready shape" 1 '"reasons": ["PR is a draft"]' --json
reset; run "json head" 0 '"head": "cccccccccccccccccccccccccccccccccccccccc"' --json

# One line per source, also when it passes.
reset; STATE=completed STATE_FINDINGS=false; run "a pass says what it read" 0 "checks: 8 passed, 0 pending, 1 failed (unrelated)
threads: 0 open of 2
review: Codex on bbbbbbb
codex: finished clean on bbbbbbb
ready"
receipt_only; STATE=running; run "a refusal says what it read, then why" 1 "checks: 8 passed, 0 pending, 1 failed (unrelated)
threads: 0 open of 2
review: claude-local (raold) on bbbbbbb
codex: still running on bbbbbbb
not ready:
Codex is still reviewing bbbbbbb"
reset; PENDING_CHECK=dojo; run "pending checks are counted" 1 "checks: 7 passed, 1 pending, 1 failed (unrelated)"
reset; THREAD=false; run "open threads are counted" 1 "threads: 1 open of 2"
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa; run "a review of an older commit is named" 1 "review: none on bbbbbbb, the latest is Codex on aaaaaaa"
reset; NO_REVIEW=true; run "no review at all is said" 1 "review: none on bbbbbbb"
receipt_only; STATE=running; run "json carries the source lines" 1 '"codex": "still running on bbbbbbb"' --json

# Codex's state for the head commit.
receipt_only; run "codex never started: said, not blocked" 0 "codex: none, it never started on bbbbbbb"
receipt_only; STATE=running STATE_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa; run "running on an older commit does not block" 0 "codex: none, it never started on bbbbbbb (its latest is running on aaaaaaa)"
receipt_only; TOP_MERGE=true STATE=running; run "running on the commit under a merge of main blocks" 1 "Codex is still reviewing bbbbbbb"
receipt_only; TOP_MERGE=true STATE=running STATE_SHA=cccccccccccccccccccccccccccccccccccccccc; run "running on the merge head blocks" 1 "Codex is still reviewing ccccccc"
receipt_only; REQUESTED=09:00; run "requested and no state yet blocks" 1 "a Codex review was requested at 2026-11-25T09:00:00Z and has not started"
receipt_only; STATE=completed STATE_FINDINGS=false REQUESTED=10:30; run "requested after the last state blocks" 1 "a Codex review was requested at 2026-11-25T10:30:00Z and has not started"
receipt_only; STATE=completed STATE_FINDINGS=false REQUESTED=09:30; run "a request the state answered does not block" 0 "codex: finished clean on bbbbbbb"
receipt_only; REQUESTED=09:00 REQUEST_ASSOC=NONE; run "a stranger's request does not block" 0 "codex: none"
receipt_only; STATE=completed STATE_FINDINGS=true CODEX_THREAD=true; run "findings with every Codex thread resolved pass" 0 "codex: finished with findings on bbbbbbb, 0 of its 1 thread(s) open"
receipt_only; STATE=completed STATE_FINDINGS=true CODEX_THREAD=false; run "findings with a Codex thread open block" 1 "Codex's findings on bbbbbbb have 1 open thread(s)"
receipt_only; STATE=completed STATE_FINDINGS=true; run "findings without a Codex thread block" 1 "Codex reports findings on bbbbbbb but has no thread to resolve"
receipt_only; STATE=completed; run "finished without a word on findings is not called clean" 0 "codex: finished on bbbbbbb, findings not stated"
receipt_only; STATE=failed STATE_FINDINGS=true; run "a failed review blocks" 1 "Codex's review of bbbbbbb failed"
receipt_only; STATE=paused; run "an unknown status blocks" 1 "Codex's state cannot be read: unknown status paused"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\": -->"'; run "a broken state blocks" 1 "Codex's state cannot be read"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"status\":\"running\"}} -->"'; run "a state without its commit blocks" 1 "Codex's state cannot be read"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v2 {} -->"'; run "a state of another version blocks" 1 "Codex's state cannot be read"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"commit_sha\":null,\"status\":null}} -->"'; run "a state without a code review is none" 0 "codex: none"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":null} -->"'; run "a null code review blocks" 1 "Codex's state cannot be read"
receipt_only; STATE=running STATE_USER=stranger; run "a state comment by another account is ignored" 0 "codex: none"

# --codex-skip lifts Codex's state only.
receipt_only; STATE=running; run "skip goes on while it runs" 0 "codex: still running on bbbbbbb
codex skip: stuck for an hour
ready" --codex-skip "stuck for an hour"
receipt_only; STATE=paused; run "skip goes on when the state is unreadable" 0 "codex skip: new format" --codex-skip "new format"
receipt_only; STATE=running; run "json carries the skip" 0 '"codex_skip": "stuck"' --codex-skip stuck --json
reset; NO_REVIEW=true STATE=running; run "skip does not replace a review" 1 "no review of that commit" --codex-skip stuck
receipt_only; STATE=completed STATE_FINDINGS=true CODEX_THREAD=false; run "skip does not lift an open thread" 1 "unresolved review thread" --codex-skip stuck
receipt_only; STATE=running; run "skip needs a reason" 2 "--codex-skip needs a reason" --codex-skip
receipt_only; STATE=running; run "skip refuses an empty reason" 2 "--codex-skip needs a reason" --codex-skip " "
receipt_only; STATE=running; run "skip does not eat the next option" 2 "--codex-skip needs a reason" --codex-skip --json

# Tool error: a failing gh gives exit 2.
printf '#!/usr/bin/env bash
exit 1\n' >"$tmp/gh-bad"; chmod +x "$tmp/gh-bad"
out=$(GH="$tmp/gh-bad" PR_READY_SLEEP=0 bash "$here/pr-ready.sh" 7 2>&1); rc=$?
if [ "$rc" = 2 ]; then pass=$((pass + 1)); echo "ok   tool error is exit 2"; else fail=$((fail + 1)); echo "FAIL tool error: rc=$rc $out"; fi

echo "pr-ready: $pass passed, $fail failed"
[ "$fail" = 0 ]
