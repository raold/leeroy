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
    "api graphql"*) printf '%s' "$*" >"$FIX/query"; cat "$FIX/threads.json" ;;
    *) echo "stub gh: unexpected $*" >&2; exit 9 ;;
esac
STUB
chmod +x "$tmp/gh"

# Scenario knobs, reset by reset().
reset() {
    BASE=main DRAFT=false MERGE=CLEAN
    LEAVE_OUT="" FAIL_CHECK="" THREAD=true SKIPPED="" PLAN=""
    REVIEW_SHA=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb REVIEWER="chatgpt-codex-connector[bot]" LOCAL_BODY="" TOP_MERGE=false
    ISSUE_BODY="" INLINE_SHA="" INLINE_NOW="" REVIEWER_TYPE=Bot LOCAL_ASSOC=OWNER LOCAL_USER=raold NO_REVIEW=false
    PENDING_CHECK="" CODEX_THREAD=""
    STATE="" STATE_SHA=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb STATE_FINDINGS=null STATE_USER="chatgpt-codex-connector[bot]"
    REQUESTED="" REQUEST_ASSOC=OWNER
    HEAD="" THREAD_SHA=$STATE_SHA                          # HEAD: empty is the last commit
    STATE2="" STATE2_SHA=$STATE_SHA STATE2_AT=09:30        # a second, older state comment
    RECEIPT="" RECEIPT_AT=09:59 FINDING="" FINDING_AT=09:58 # a clean receipt, a finding posted as a plain comment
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
        [ "$ctx" = "$SKIPPED" ] && concl=SKIPPED
        if [ "$ctx" = "$PENDING_CHECK" ]; then
            rollup+="{\"__typename\":\"CheckRun\",\"name\":\"$ctx\",\"status\":\"IN_PROGRESS\",\"conclusion\":\"\"},"
            continue
        fi
        rollup+="{\"__typename\":\"CheckRun\",\"name\":\"$ctx\",\"status\":\"COMPLETED\",\"conclusion\":\"$concl\"},"
    done
    for ctx in $PLAN; do  # one check named plan for each conclusion; PENDING has none yet
        if [ "$ctx" = PENDING ]; then
            rollup+='{"__typename":"CheckRun","name":"plan","status":"IN_PROGRESS","conclusion":""},'
        else
            rollup+="{\"__typename\":\"CheckRun\",\"name\":\"plan\",\"status\":\"COMPLETED\",\"conclusion\":\"$ctx\"},"
        fi
    done
    rollup+='{"__typename":"StatusContext","context":"unrelated","state":"FAILURE"}'
    local head=$HEAD
    [ -n "$head" ] || { head=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb; [ "$TOP_MERGE" = false ] || head=cccccccccccccccccccccccccccccccccccccccc; }
    cat >"$fix/pr.json" <<JSON
{"baseRefName":"$BASE","isDraft":$DRAFT,"mergeStateStatus":"$MERGE","headRefOid":"$head",
 "statusCheckRollup":[$rollup]}
JSON
    if [ "$NO_REVIEW" = true ]; then
        echo '[[]]' >"$fix/reviews.json"
    else
        echo "[[{\"user\":{\"login\":\"$REVIEWER\",\"type\":\"$REVIEWER_TYPE\"},\"state\":\"COMMENTED\",\"commit_id\":\"$REVIEW_SHA\"}]]" >"$fix/reviews.json"
    fi
    local ic=() bot="chatgpt-codex-connector[bot]"
    [ -n "$LOCAL_BODY" ] && ic+=("{\"user\":{\"login\":\"$LOCAL_USER\"},\"author_association\":\"$LOCAL_ASSOC\",\"body\":\"$LOCAL_BODY\"}")
    [ -n "$ISSUE_BODY" ] && ic+=("{\"user\":{\"login\":\"chatgpt-codex-connector[bot]\",\"type\":\"Bot\"},\"created_at\":\"2026-11-25T09:59:00Z\",\"updated_at\":\"2026-11-25T10:00:00Z\",\"body\":$ISSUE_BODY}")
    # Codex edits one state comment for the pull request's whole life: created early, updated at 10:00.
    [ -n "$STATE" ] && ic+=("{\"user\":{\"login\":\"$STATE_USER\",\"type\":\"Bot\"},\"created_at\":\"2026-11-25T08:00:00Z\",\"updated_at\":\"2026-11-25T10:00:00Z\",\"body\":\"<!-- codex-review-state:v1 {\\\"code_review\\\":{\\\"commit_sha\\\":\\\"$STATE_SHA\\\",\\\"has_any_findings\\\":$STATE_FINDINGS,\\\"has_unresolved_findings\\\":$STATE_FINDINGS,\\\"status\\\":\\\"$STATE\\\"}} -->\"}")
    [ -n "$STATE2" ] && ic+=("{\"user\":{\"login\":\"$STATE_USER\",\"type\":\"Bot\"},\"created_at\":\"2026-11-25T08:00:00Z\",\"updated_at\":\"2026-11-25T$STATE2_AT:00Z\",\"body\":\"<!-- codex-review-state:v1 {\\\"code_review\\\":{\\\"commit_sha\\\":\\\"$STATE2_SHA\\\",\\\"has_unresolved_findings\\\":false,\\\"status\\\":\\\"$STATE2\\\"}} -->\"}")
    [ -n "$RECEIPT" ] && ic+=("{\"user\":{\"login\":\"$bot\",\"type\":\"Bot\"},\"created_at\":\"2026-11-25T$RECEIPT_AT:00Z\",\"body\":\"<!-- codex-review-receipt:v1 --> Codex Review: Didn't find any major issues. **Reviewed commit:** \`${RECEIPT:0:10}\`\"}")
    [ -n "$FINDING" ] && ic+=("{\"user\":{\"login\":\"$bot\",\"type\":\"Bot\"},\"created_at\":\"2026-11-25T$FINDING_AT:00Z\",\"body\":\"<!-- codex-code-review-finding:v1 --> https://github.com/raold/leeroy/blob/$FINDING/scripts/x.sh#L1-L2 **P2** Quote it\"}")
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
    [ -n "$CODEX_THREAD" ] && codex_thread=",{\"isResolved\":$CODEX_THREAD,\"comments\":{\"nodes\":[{\"author\":{\"login\":\"chatgpt-codex-connector\",\"__typename\":\"Bot\"},\"originalCommit\":{\"oid\":\"$THREAD_SHA\"}}]}}"
    cat >"$fix/threads.json" <<JSON
{"data":{"repository":{"pullRequest":{"reviewThreads":{"pageInfo":{"hasNextPage":false},"nodes":[{"isResolved":true},{"isResolved":$THREAD}$codex_thread]}}}}}
JSON
}

pass=0 fail=0
old=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa new=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb top=cccccccccccccccccccccccccccccccccccccccc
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
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa LOCAL_USER=helper LOCAL_ASSOC=COLLABORATOR LOCAL_BODY="claude-local reviewed bbbbbbb"; run "claude-local from a collaborator accepted" 0 "" --codex-skip "no answer"
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa LOCAL_BODY="claude-local reviewed bbbbbbb"; run "claude-local prefix accepted" 0 "" --codex-skip "no answer"
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa LOCAL_BODY="claude-local reviewed aaaaaaa"; run "claude-local for another commit rejected" 1 "no review of that commit"
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa INLINE_SHA=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb; run "inline comment on the commit accepted" 0 ""
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa INLINE_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa INLINE_NOW=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb; run "inline comment carried forward to an unreviewed commit rejected" 1 "no review of that commit"
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"status\":\"completed\",\"commit_sha\":\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\",\"has_unresolved_findings\":false}} -->"'; run "completed codex state receipt accepted" 0 ""
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa ISSUE_BODY='"<!-- codex-review-receipt:v1 --> Did not find any major issues. **Reviewed commit:** `bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb`"'; run "codex receipt marker accepted" 0 ""
reset; REVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"status\":\"running\",\"commit_sha\":\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\"}} -->"'; run "running codex state rejected" 1 "no review of that commit"
reset; run "json ready shape" 0 '"ready": true' --json
reset; DRAFT=true; run "json not-ready shape" 1 '"reasons": ["PR is a draft"]' --json
reset; TOP_MERGE=true; run "json head" 0 '"head": "cccccccccccccccccccccccccccccccccccccccc"' --json

# A required check that is skipped counts only when the check that plans the suites succeeded on this head.
reset; SKIPPED=mind PLAN=SUCCESS; run "a check skipped by a successful plan passes" 0 "checks: 8 passed, 0 pending, 1 failed (unrelated), 1 skipped"
reset; SKIPPED=mind; run "a skipped check without a plan blocks" 1 "required check mind is SKIPPED"
reset; SKIPPED=mind PLAN=FAILURE; run "a skipped check with a failed plan blocks" 1 "required check mind is SKIPPED"
reset; SKIPPED=mind PLAN=PENDING; run "a skipped check with a running plan blocks" 1 "required check mind is SKIPPED"
reset; SKIPPED=mind PLAN="SUCCESS CANCELLED"; run "a skipped check with one of two plans cancelled blocks" 1 "required check mind is SKIPPED"
reset; FAIL_CHECK=mind PLAN=SUCCESS; run "a plan does not lift a failed check" 1 "required check mind is FAILURE"
reset; LEAVE_OUT=mind PLAN=SUCCESS; run "a plan does not lift a missing check" 1 "required check mind is missing"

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
receipt_only; run "nothing from Codex blocks" 1 "codex: nothing on bbbbbbb
not ready:
Codex hasn't started or hasn't finished; wait"
receipt_only; STATE=running STATE_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa; run "running on an older commit blocks" 1 "Codex is still reviewing aaaaaaa"
receipt_only; TOP_MERGE=true STATE=running; run "running on the commit under a merge of main blocks" 1 "Codex is still reviewing bbbbbbb"
receipt_only; TOP_MERGE=true STATE=running STATE_SHA=cccccccccccccccccccccccccccccccccccccccc; run "running on the merge head blocks" 1 "Codex is still reviewing ccccccc"
receipt_only; REQUESTED=09:00; run "requested and no state yet blocks" 1 "a Codex review was requested at 2026-11-25T09:00:00Z and has not started"
receipt_only; STATE=completed STATE_FINDINGS=false REQUESTED=10:30; run "requested after the last state blocks" 1 "a Codex review was requested at 2026-11-25T10:30:00Z and has not started"
receipt_only; STATE=completed STATE_FINDINGS=false REQUESTED=09:30; run "a request the state answered does not block" 0 "codex: finished clean on bbbbbbb"
receipt_only; STATE=completed STATE_FINDINGS=false REQUESTED=10:30 REQUEST_ASSOC=NONE; run "a stranger's request does not block" 0 "codex: finished clean on bbbbbbb"
receipt_only; STATE=completed STATE_FINDINGS=true CODEX_THREAD=true; run "findings with every Codex thread resolved pass" 0 "codex: finished with findings on bbbbbbb, 0 of its 1 thread(s) open"
receipt_only; STATE=completed STATE_FINDINGS=true CODEX_THREAD=false; run "findings with a Codex thread open block" 1 "Codex's findings on bbbbbbb have 1 open thread(s)"
receipt_only; STATE=completed STATE_FINDINGS=true; run "findings without a Codex thread block" 1 "Codex reports findings, and neither a thread of its own nor a clean receipt settles them on bbbbbbb"
receipt_only; STATE=completed; run "finished without a word on findings blocks" 1 "Codex finished on bbbbbbb without saying whether it has findings"
receipt_only; STATE=failed STATE_FINDINGS=true; run "a failed review blocks" 1 "Codex's review of bbbbbbb failed"
receipt_only; STATE=paused; run "an unknown status blocks" 1 "Codex's state cannot be read: unknown status paused"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\": -->"'; run "a broken state blocks" 1 "Codex's state cannot be read"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"status\":\"running\"}} -->"'; run "a state without its commit blocks" 1 "Codex's state cannot be read"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v2 {} -->"'; run "a state of another version blocks" 1 "Codex's state cannot be read"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"commit_sha\":null,\"status\":null}} -->"'; run "a state without a code review is none" 1 "codex: nothing on bbbbbbb"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":null} -->"'; run "a null code review blocks" 1 "Codex's state cannot be read"
reset; STATE=running STATE_USER=stranger; run "a state comment by another account is ignored" 0 "codex: no state for bbbbbbb, only its review"
receipt_only; STATE=completed STATE_FINDINGS=false STATE_SHA=$old; run "finished on an older commit only blocks" 1 "codex: nothing on bbbbbbb (its latest is completed on aaaaaaa)"
receipt_only; TOP_MERGE=true STATE=completed STATE_FINDINGS=false; run "finished on the commit under a merge of main passes" 0 "codex: finished clean on bbbbbbb"
receipt_only; RECEIPT=$old; run "a receipt for an older commit only blocks" 1 "Codex hasn't started or hasn't finished; wait"
receipt_only; STATE=completed STATE_FINDINGS=false REQUESTED=10:00; run "a request in the same second as the state blocks" 1 "requested at 2026-11-25T10:00:00Z and has not started"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"commit_sha\":null,\"status\":\"running\"}} -->"'; run "running without a commit blocks" 1 "Codex is still reviewing an unnamed commit"
receipt_only; STATE=completed STATE_FINDINGS=false STATE2=running; run "an older state comment still running blocks" 1 "Codex is still reviewing bbbbbbb"
receipt_only; STATE=completed STATE_FINDINGS=false STATE2=paused; run "an older state comment that cannot be read blocks" 1 "Codex's state cannot be read: unknown status paused"
receipt_only; STATE=completed STATE_FINDINGS=false STATE2=completed STATE2_SHA=$old; run "two finished state comments pass" 0 "codex: finished clean on bbbbbbb"

# A stated finding needs a resolved thread of its own, or a clean receipt after it.
receipt_only; STATE=completed STATE_FINDINGS=true CODEX_THREAD=true THREAD_SHA=$old; run "findings with only older threads resolved block" 1 "Codex reports findings, and neither a thread of its own nor a clean receipt settles them on bbbbbbb"
receipt_only; STATE=completed STATE_FINDINGS=true CODEX_THREAD=true THREAD_SHA=$old RECEIPT=$new; run "a clean receipt for the commit settles the pull request's findings" 0 "codex: finished on bbbbbbb with a clean receipt, the findings are on other commits"
receipt_only; STATE=completed STATE_FINDINGS=true CODEX_THREAD=true THREAD_SHA=$old RECEIPT=$old; run "a clean receipt for an older commit settles nothing" 1 "Codex reports findings"
receipt_only; TOP_MERGE=true STATE=completed STATE_FINDINGS=true STATE_SHA=$top CODEX_THREAD=true; run "a resolved thread under a merge of main counts" 0 "0 of its 1 thread(s) open"
receipt_only; STATE=completed STATE_FINDINGS=true CODEX_THREAD=true FINDING=$new; run "a finding posted as a comment blocks" 1 "Codex posted a finding on bbbbbbb as a comment, with no clean receipt after it"
receipt_only; STATE=completed STATE_FINDINGS=false FINDING=$new RECEIPT=$new RECEIPT_AT=09:57; run "a receipt before the posted finding does not settle it" 1 "Codex posted a finding on bbbbbbb"
receipt_only; STATE=completed STATE_FINDINGS=true FINDING=$new RECEIPT=$new; run "a clean receipt after the posted finding settles it" 0 "with a clean receipt"
receipt_only; STATE=completed STATE_FINDINGS=false FINDING=$old; run "a finding posted on an older commit is settled by a clean finish on a later one" 0 "codex: finished clean on bbbbbbb"
receipt_only; STATE=completed STATE_FINDINGS=false ISSUE_BODY='"<!-- codex-code-review-finding:v1 --> no link"'; run "a posted finding without its commit blocks" 1 "Codex posted a finding on an unnamed commit"
receipt_only; STATE=completed RECEIPT=$new; run "a clean receipt stands in for unstated findings" 0 "codex: finished on bbbbbbb with a clean receipt"
receipt_only; STATE=completed ISSUE_BODY='"<!-- codex-review-receipt:v1 --> Codex Review: 2 issues. **Reviewed commit:** `bbbbbbbbbb`"'; run "a receipt that is not clean does not" 1 "without saying whether it has findings"
receipt_only; STATE=completed RECEIPT=$old; run "a receipt for an older commit does not" 1 "without saying whether it has findings"

# The head the checks belong to is the head the reviews are held against.
reset; HEAD=$top; run "a head that moved while reading blocks" 1 "the head is ccccccc but the commits end at bbbbbbb"
query=$(cat "$fix/query")
for field in hasNextPage isResolved login __typename originalCommit oid; do
    if [[ $query =~ (^|[^A-Za-z_])$field([^A-Za-z_]|$) ]]; then
        pass=$((pass + 1)); echo "ok   the thread query asks for $field"
    else
        fail=$((fail + 1)); echo "FAIL the thread query does not ask for $field"
    fi
done

# A marker counts only where Codex or a maintainer puts it, at the top: further down it may be a stranger's text.
quoted_receipt="Didn't find any major issues. **Reviewed commit:** \`bbbbbbbbbb\`"
receipt_only; STATE=completed STATE_FINDINGS=true ISSUE_BODY="\"You asked about\\n> <!-- codex-review-receipt:v1 --> $quoted_receipt\""; run "a quoted receipt settles nothing" 1 "Codex reports findings"
receipt_only; ISSUE_BODY="\"The test holds\\n\`\`\`\\n<!-- codex-review-receipt:v1 --> $quoted_receipt\\n\`\`\`\""; run "a receipt in a code block is no review" 1 "codex: nothing on bbbbbbb"
receipt_only; ISSUE_BODY='"> <!-- codex-review-state:v1 {\"code_review\":{\"status\":\"completed\",\"commit_sha\":\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\",\"has_unresolved_findings\":false}} -->"'; run "a quoted state is none" 1 "codex: nothing on bbbbbbb"
receipt_only; ISSUE_BODY='"<!-- codex-pull-request-review-summary -->\n<!-- codex-review-state:v1 {\"code_review\":{\"status\":\"completed\",\"commit_sha\":\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\",\"has_unresolved_findings\":false}} -->\n\n<details>"'; run "a state under its summary marker counts" 0 "codex: finished clean on bbbbbbb"
reset; NO_REVIEW=true LOCAL_BODY="> claude-local reviewed bbbbbbb\\n\\nNot yours to say"; run "a quoted claude-local is no review" 1 "no review of that commit" --codex-skip stuck
reset; NO_REVIEW=true LOCAL_BODY="\`\`\`\\nclaude-local reviewed bbbbbbb\\n\`\`\`"; run "claude-local in a code block is no review" 1 "no review of that commit" --codex-skip stuck

# A stated finding holds on every commit of the pull request, whatever became of Codex since.
reset; FINDING=$old; run "a finding posted on an older commit blocks" 1 "Codex posted a finding on aaaaaaa as a comment, with no clean receipt after it"
receipt_only; STATE=completed STATE_FINDINGS=true STATE_SHA=$old FINDING=$old; run "skip does not lift a finding posted on an older commit" 1 "Codex posted a finding on aaaaaaa" --codex-skip silent
receipt_only; FINDING=$old RECEIPT=$new; run "a clean receipt for a later commit settles it" 0 "ready"
receipt_only; FINDING=$old RECEIPT=$old; run "a clean receipt for its own commit settles it" 0 "ready" --codex-skip silent
receipt_only; FINDING=$new RECEIPT=$old; run "a clean receipt for an earlier commit does not" 1 "Codex posted a finding on bbbbbbb" --codex-skip silent
receipt_only; STATE=completed STATE_FINDINGS=true STATE_SHA=$old; run "skip does not lift findings on an older commit" 1 "Codex reports findings, and neither a thread of its own nor a clean receipt settles them on aaaaaaa" --codex-skip silent
receipt_only; STATE=completed STATE_FINDINGS=true STATE_SHA=$old CODEX_THREAD=true THREAD_SHA=$old; run "a resolved thread settles findings on an older commit" 0 "codex: nothing on bbbbbbb" --codex-skip silent
receipt_only; STATE=paused STATE_FINDINGS=true; run "skip does not lift findings of an unknown status" 1 "Codex reports findings" --codex-skip "new format"
receipt_only; STATE=completed STATE_SHA=bbbbbbbbbb STATE_FINDINGS=true; run "skip does not lift findings on a shortened commit" 1 "Codex reports findings" --codex-skip "new format"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"has_unresolved_findings\": true -->"'; run "skip does not lift findings of a broken state" 1 "Codex reports findings" --codex-skip "new format"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"status\":\"completed\",\"commit_sha\":\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\",\"has_any_findings\":true}} -->"'; run "skip does not lift findings that may be open" 1 "Codex reports findings" --codex-skip "new format"
receipt_only; STATE=completed STATE_FINDINGS=true STATE_SHA=$old RECEIPT=$old; run "a clean receipt settles findings on its own older commit" 0 "ready" --codex-skip silent
receipt_only; STATE=completed STATE_FINDINGS=true STATE_SHA=$old STATE2=completed STATE2_AT=10:30; run "a later clean finish settles findings on an older commit" 0 "ready"
receipt_only; STATE=completed STATE_FINDINGS=false FINDING=$old FINDING_AT=10:30; run "a finding posted after the clean finish blocks" 1 "Codex posted a finding on aaaaaaa"
receipt_only; FINDING=dddddddddddddddddddddddddddddddddddddddd RECEIPT=$old; run "a finding on a commit that left the pull request blocks" 1 "Codex posted a finding on ddddddd" --codex-skip silent
receipt_only; STATE=failed STATE_FINDINGS=false FINDING=$old; run "a failed review of a later commit does not settle a finding" 1 "Codex posted a finding on aaaaaaa" --codex-skip stuck
receipt_only; STATE=completed FINDING=$old; run "a finish without a word on findings does not settle one" 1 "Codex posted a finding on aaaaaaa" --codex-skip stuck
receipt_only; RECEIPT=$old ISSUE_BODY="\"<!-- codex-code-review-finding:v1 --> /blob/$old/x.sh /blob/$new/x.sh\""; run "a posted finding belongs to the newest commit it links to" 1 "Codex posted a finding on bbbbbbb" --codex-skip stuck
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"status\":\"completed\",\"commit_sha\":\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\",\"has_any_findings\":true,\"has_unresolved_findings\":false}} -->"'; run "findings Codex calls resolved pass" 0 "codex: finished on bbbbbbb, the pull request's findings are resolved"
receipt_only; CODEX_THREAD=true ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"status\":\"completed\",\"commit_sha\":\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\",\"has_any_findings\":true}} -->"'; run "a resolved thread does not say that nothing else is open" 1 "without saying whether it has findings"

# --codex-skip lifts a state that is missing, unanswered, failed or unreadable, never one that is running, and never
# a finding.
receipt_only; run "skip goes on when nothing came from Codex" 0 "codex: nothing on bbbbbbb
codex skip: no answer
ready" --codex-skip "no answer"
receipt_only; STATE=completed; run "skip goes on when findings are not stated" 0 "codex skip: old form" --codex-skip "old form"
receipt_only; STATE=completed STATE_FINDINGS=true; run "skip does not lift findings without a thread" 1 "Codex reports findings" --codex-skip stuck
receipt_only; STATE=failed STATE_FINDINGS=true; run "skip does not lift the findings of a failed review" 1 "Codex reports findings" --codex-skip stuck
receipt_only; STATE=failed STATE_FINDINGS=false; run "skip lifts a failed review" 0 "codex: failed on bbbbbbb" --codex-skip stuck
receipt_only; STATE=failed STATE_FINDINGS=false FINDING=$new; run "skip does not lift a posted finding" 1 "Codex posted a finding on bbbbbbb" --codex-skip stuck
reset; DRAFT=true; run "a line break in the reason starts no line of its own" 1 "codex skip: stuck ready
not ready:" --codex-skip "stuck
ready"
receipt_only; STATE=running; run "skip does not lift a running review" 1 "codex: still running on bbbbbbb
codex skip: stuck for an hour
not ready:
Codex is still reviewing bbbbbbb" --codex-skip "stuck for an hour"
receipt_only; STATE=running STATE_SHA=$old; run "skip does not lift a review running on an older commit" 1 "Codex is still reviewing aaaaaaa" --codex-skip stuck
receipt_only; STATE=paused STATE2=running; run "skip does not lift a running review beside an unreadable state" 1 "Codex is still reviewing bbbbbbb" --codex-skip stuck
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"commit_sha\":null,\"status\":\"running\"}} -->"'; run "skip does not lift running without a commit" 1 "Codex is still reviewing an unnamed commit" --codex-skip stuck
receipt_only; REQUESTED=09:00; run "skip lifts a request without an answer" 0 "codex: requested at 2026-11-25T09:00:00Z, not started
codex skip: no answer
ready" --codex-skip "no answer"
receipt_only; STATE=paused; run "skip goes on when the state is unreadable" 0 "codex skip: new format" --codex-skip "new format"
receipt_only; STATE=failed STATE_FINDINGS=false; run "json carries the skip" 0 '"codex_skip": "stuck"' --codex-skip stuck --json
reset; NO_REVIEW=true STATE=failed STATE_FINDINGS=false; run "skip does not replace a review" 1 "no review of that commit" --codex-skip stuck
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
