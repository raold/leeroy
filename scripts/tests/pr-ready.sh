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
    "pr view"*) printf '%s' "$*" >"$FIX/view"; cat "$FIX/pr.json" ;;
    *rulesets/*) cat "$FIX/ruleset.json" ;;
    *pulls/*/commits*) cat "$FIX/commits.json" ;;
    *pulls/*/comments*) cat "$FIX/rcomments.json" ;;
    *pulls/*/reviews*) cat "$FIX/reviews.json" ;;
    *pulls/*/files*) cat "$FIX/files.json" ;;
    *issues/*/comments*) cat "$FIX/icomments.json" ;;
    *"actions/workflows/ci.yml/runs?head_sha="*) cat "$FIX/runs.json" ;;
    *"actions/runs/200/jobs?"*) cat "$FIX/jobs.json" ;;
    *"actions/runs/200/attempts/"*) url=$*; cat "$FIX/attempt-${url##*/}.json" ;;
    "api graphql"*) printf '%s' "$*" >"$FIX/query"; cat "$FIX/threads.json" ;;
    *) echo "stub gh: unexpected $*" >&2; exit 9 ;;
esac
STUB
chmod +x "$tmp/gh"

# Main's own table of the suites, as gh gives the file: what plan may skip.
full='{"text":"SUITES = {\n'
for ctx in leeroy-tests mind voice dojo-tests dojo voice-rehearsal console-e2e selfie dojo-microsim; do
    full+="    \\\"$ctx\\\": ([], []),\\n"
done
full+='}\n"}'

# Scenario knobs, reset by reset().
reset() {
    BASE=main DRAFT=false MERGE=CLEAN
    LEAVE_OUT="" FAIL_CHECK="" THREAD=true SKIPPED="" PLAN=success ALSO=""
    CI='"completed","conclusion":"success"' CI_HEAD="" ATTEMPT=1 CI_ATTEMPT="" OLDER="" OTHER="" SUITES=$full
    EARLIER=""                                             # how the ci run's attempts before ATTEMPT ended, else failure
    FILES="mind/x.py README.md" CHANGED=""                 # new<old is a rename, -name deleted; CHANGED: empty is all
    REVIEW_SHA=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb REVIEWER="chatgpt-codex-connector[bot]" LOCAL_BODY="" TOP_MERGE=false
    ISSUE_BODY="" INLINE_SHA="" INLINE_NOW="" REVIEWER_TYPE=Bot LOCAL_ASSOC=OWNER LOCAL_USER=raold NO_REVIEW=false
    PENDING_CHECK="" CODEX_THREAD=""
    STATE="" STATE_SHA=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb STATE_FINDINGS=null STATE_USER="chatgpt-codex-connector[bot]"
    REQUESTED="" REQUEST_ASSOC=OWNER
    SECURITY="" SEC_ANY=null SEC_OPEN=null                 # the state's security review; SEC_OPEN: empty leaves it out
    HEAD="" THREAD_SHA=$STATE_SHA                          # HEAD: empty is the last commit
    STATE2="" STATE2_SHA=$STATE_SHA STATE2_AT=09:30        # a second, older state comment
    RECEIPT="" RECEIPT_AT=09:59:59                         # a clean receipt; Codex updates its state a second later
    FINDING="" FINDING_AT=09:58                            # a finding posted as a plain comment
    THREAD_BY=code                                         # whose thread CODEX_THREAD is: code, security or nobody's
}

# A head commit covered by a claude-local receipt only, so that nothing but Codex's state decides.
receipt_only() {
    reset
    NO_REVIEW=true LOCAL_BODY="claude-local reviewed bbbbbbb"
}

write() {
    # The newest ci run on the head is 200, its jobs are 2000 and up. OLDER: checks an older run, 100, skipped;
    # OTHER: checks of another workflow, all skipped but plan; ALSO: more required checks.
    local rollup="" jobs="" ctx job=2000 link=https://github.com/raold/leeroy/actions/runs concl
    for ctx in shellcheck secrets leeroy-tests mind voice dojo-tests dojo voice-rehearsal $ALSO; do
        [ "$ctx" = "$LEAVE_OUT" ] || [ "$ctx" = plan ] && continue  # plan has its own knob
        concl=SUCCESS job=$((job + 1))
        [ "$ctx" = "$FAIL_CHECK" ] && concl=FAILURE
        [[ " $SKIPPED " == *" $ctx "* ]] && concl=SKIPPED
        if [ "$ctx" = "$PENDING_CHECK" ]; then
            rollup+="{\"__typename\":\"CheckRun\",\"name\":\"$ctx\",\"status\":\"IN_PROGRESS\",\"conclusion\":\"\"},"
            continue
        fi
        rollup+="{\"__typename\":\"CheckRun\",\"name\":\"$ctx\",\"status\":\"COMPLETED\",\"conclusion\":\"$concl\",\"workflowName\":\"ci\",\"detailsUrl\":\"$link/200/job/$job\"},"
        jobs+="{\"id\":$job,\"run_id\":200,\"run_attempt\":$ATTEMPT,\"name\":\"$ctx\",\"status\":\"completed\",\"conclusion\":\"${concl,,}\"},"
    done
    if [ "$PLAN" = pending ]; then
        rollup+='{"__typename":"CheckRun","name":"plan","status":"IN_PROGRESS","conclusion":""},'
        jobs+='{"id":2000,"run_id":200,"run_attempt":1,"name":"plan","status":"in_progress","conclusion":null},'
    elif [ -n "$PLAN" ]; then
        rollup+="{\"__typename\":\"CheckRun\",\"name\":\"plan\",\"status\":\"COMPLETED\",\"conclusion\":\"${PLAN^^}\",\"workflowName\":\"ci\",\"detailsUrl\":\"$link/200/job/2000\"},"
        jobs+="{\"id\":2000,\"run_id\":200,\"run_attempt\":$ATTEMPT,\"name\":\"plan\",\"status\":\"completed\",\"conclusion\":\"$PLAN\"},"
    fi
    echo "[{\"total_count\":9,\"jobs\":[${jobs%,}]}]" >"$fix/jobs.json"
    job=1000
    for ctx in $OLDER; do
        job=$((job + 1))
        rollup+="{\"__typename\":\"CheckRun\",\"name\":\"$ctx\",\"status\":\"COMPLETED\",\"conclusion\":\"SKIPPED\",\"workflowName\":\"ci\",\"detailsUrl\":\"$link/100/job/$job\"},"
    done
    [ -z "$OLDER" ] || rollup+="{\"__typename\":\"CheckRun\",\"name\":\"plan\",\"status\":\"COMPLETED\",\"conclusion\":\"SUCCESS\",\"workflowName\":\"ci\",\"detailsUrl\":\"$link/100/job/1000\"},"
    job=3000
    for ctx in $OTHER; do
        concl=SKIPPED job=$((job + 1))
        [ "$ctx" = plan ] && concl=SUCCESS
        rollup+="{\"__typename\":\"CheckRun\",\"name\":\"$ctx\",\"status\":\"COMPLETED\",\"conclusion\":\"$concl\",\"workflowName\":\"ci\",\"detailsUrl\":\"$link/300/job/$job\"},"
    done
    rollup+='{"__typename":"StatusContext","context":"unrelated","state":"FAILURE"}'
    local head=$HEAD
    [ -n "$head" ] || { head=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb; [ "$TOP_MERGE" = false ] || head=cccccccccccccccccccccccccccccccccccccccc; }
    # GitHub lists the newest run first; the older one stands first here, so that its number has to decide.
    local runs="{\"id\":100,\"run_number\":7,\"run_attempt\":1,\"path\":\".github/workflows/ci.yml\",\"head_sha\":\"$head\",\"status\":\"completed\",\"conclusion\":\"success\"}"
    [ -n "$OLDER" ] || runs=""
    [ -z "$CI" ] || runs+="${runs:+,}{\"id\":200,\"run_number\":8,\"run_attempt\":${CI_ATTEMPT:-$ATTEMPT},\"path\":\".github/workflows/ci.yml\",\"head_sha\":\"${CI_HEAD:-$head}\",\"status\":$CI}"
    echo "{\"total_count\":2,\"workflow_runs\":[$runs]}" >"$fix/runs.json"
    local n=0 ended
    rm -f "$fix"/attempt-*.json
    for ended in $EARLIER failure failure; do
        n=$((n + 1))
        [ "$ended" = unreadable ] ||
            echo "{\"id\":200,\"run_attempt\":$n,\"status\":\"completed\",\"conclusion\":\"$ended\"}" >"$fix/attempt-$n.json"
    done
    local files="" name count=0
    for name in $FILES; do
        count=$((count + 1))
        case $name in
            *"<"*) files+=",[{\"filename\":\"${name%<*}\",\"status\":\"renamed\",\"previous_filename\":\"${name#*<}\"}]" ;;
            -*) files+=",[{\"filename\":\"${name#-}\",\"status\":\"removed\"}]" ;;
            *) files+=",[{\"filename\":\"$name\",\"status\":\"modified\"}]" ;;
        esac
    done
    echo "[${files#,}]" >"$fix/files.json"
    case $FILES in unreadable) rm "$fix/files.json" ;; "["*) echo "$FILES" >"$fix/files.json" ;; esac
    cat >"$fix/pr.json" <<JSON
{"baseRefName":"$BASE","isDraft":$DRAFT,"mergeStateStatus":"$MERGE","headRefOid":"$head","changedFiles":${CHANGED:-$count},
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
    local security=null of=null
    [ -z "$SECURITY" ] || security="\\\"$SECURITY\\\"" of="\\\"$STATE_SHA\\\""
    security=",\\\"security_review\\\":{\\\"commit_sha\\\":$of,\\\"has_any_findings\\\":$SEC_ANY,${SEC_OPEN:+\\\"has_unresolved_findings\\\":$SEC_OPEN,}\\\"status\\\":$security}"
    # Codex edits one state comment for the pull request's whole life: created early, updated at 10:00.
    [ -n "$STATE" ] && ic+=("{\"user\":{\"login\":\"$STATE_USER\",\"type\":\"Bot\"},\"created_at\":\"2026-11-25T08:00:00Z\",\"updated_at\":\"2026-11-25T10:00:00Z\",\"body\":\"<!-- codex-review-state:v1 {\\\"code_review\\\":{\\\"commit_sha\\\":\\\"$STATE_SHA\\\",\\\"has_any_findings\\\":$STATE_FINDINGS,\\\"has_unresolved_findings\\\":$STATE_FINDINGS,\\\"status\\\":\\\"$STATE\\\"}$security} -->\"}")
    [ -n "$STATE2" ] && ic+=("{\"user\":{\"login\":\"$STATE_USER\",\"type\":\"Bot\"},\"created_at\":\"2026-11-25T08:00:00Z\",\"updated_at\":\"2026-11-25T$STATE2_AT:00Z\",\"body\":\"<!-- codex-review-state:v1 {\\\"code_review\\\":{\\\"commit_sha\\\":\\\"$STATE2_SHA\\\",\\\"has_unresolved_findings\\\":false,\\\"status\\\":\\\"$STATE2\\\"}} -->\"}")
    [ -n "$RECEIPT" ] && ic+=("{\"user\":{\"login\":\"$bot\",\"type\":\"Bot\"},\"created_at\":\"2026-11-25T${RECEIPT_AT}Z\",\"body\":\"<!-- codex-review-receipt:v1 --> Codex Review: Didn't find any major issues. **Reviewed commit:** \`${RECEIPT:0:10}\`\"}")
    [ -n "$FINDING" ] && ic+=("{\"user\":{\"login\":\"$bot\",\"type\":\"Bot\"},\"created_at\":\"2026-11-25T$FINDING_AT:00Z\",\"body\":\"<!-- codex-code-review-finding:v1 --> https://github.com/raold/leeroy/blob/$FINDING/scripts/x.sh#L1-L2 **P2** Quote it\"}")
    [ -n "$REQUESTED" ] && ic+=("{\"user\":{\"login\":\"someone\"},\"author_association\":\"$REQUEST_ASSOC\",\"created_at\":\"2026-11-25T$REQUESTED:00Z\",\"updated_at\":\"2026-11-25T$REQUESTED:00Z\",\"body\":\"@codex review\"}")
    local IFS=,
    echo "[[${ic[*]}]]" >"$fix/icomments.json"
    unset IFS
    local also=""
    for ctx in $ALSO; do also+=",{\"context\":\"$ctx\"}"; done
    cat >"$fix/ruleset.json" <<JSON
{"id":26388753,"rules":[{"type":"deletion"},{"type":"required_status_checks","parameters":{"required_status_checks":[
{"context":"shellcheck"},{"context":"secrets"},{"context":"leeroy-tests"},{"context":"mind"},
{"context":"voice"},{"context":"dojo-tests"},{"context":"dojo"},{"context":"voice-rehearsal"}$also]}}]}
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
    local mark="\\n\\n<!-- codex-$THREAD_BY-review-finding:v1 -->"
    [ "$THREAD_BY" != nobody ] || mark=""
    [ -n "$CODEX_THREAD" ] && codex_thread=",{\"isResolved\":$CODEX_THREAD,\"comments\":{\"nodes\":[{\"author\":{\"login\":\"chatgpt-codex-connector\",\"__typename\":\"Bot\"},\"originalCommit\":{\"oid\":\"$THREAD_SHA\"},\"body\":\"**P2** Quote it$mark\"}]}}"
    cat >"$fix/threads.json" <<JSON
{"data":{"repository":{"object":$SUITES,"pullRequest":{"reviewThreads":{"pageInfo":{"hasNextPage":false},"nodes":[{"isResolved":true},{"isResolved":$THREAD}$codex_thread]}}}}}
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

# A skipped required check is excused only for a suite that ci's own plan skipped, in the newest ci run on this head.
skipped() { reset; SKIPPED=$1; }
skipped mind; run "a suite skipped by plan passes and is named" 0 "checks: 8 passed, 0 pending, 1 failed (unrelated), 1 skipped
skipped by plan: mind
threads:"
all="leeroy-tests mind voice dojo-tests dojo voice-rehearsal"
skipped "$all console-e2e selfie dojo-microsim"; ALSO="console-e2e selfie dojo-microsim"; run "every suite may be skipped by plan" 0 "skipped by plan: leeroy-tests, mind, voice, dojo-tests, dojo, voice-rehearsal, console-e2e, selfie, dojo-microsim
"
skipped mind; run "json carries the skipped suites" 0 '"skipped_by_plan": "mind"' --json
skipped mind; CI='"completed","conclusion":"failure"'; run "a ci run that failed in a check of no concern still counts" 0 "skipped by plan: mind"
for name in shellcheck secrets; do
    skipped $name; run "plan never skips $name" 1 "required check $name is SKIPPED, which plan may not decide"
done
for name in verify-observe minds Mind; do
    skipped $name; ALSO=$name; run "plan never skips $name" 1 "required check $name is SKIPPED, which plan may not decide"
done
reset; PLAN=skipped ALSO=plan; run "plan never skips itself" 1 "required check plan is SKIPPED, which plan may not decide"
skipped mind; PLAN=""; run "a skipped suite without a plan blocks" 1 "required check mind is SKIPPED, and the newest ci run has no plan"
skipped mind; PLAN=pending; run "a skipped suite with a running plan blocks" 1 "required check mind is SKIPPED, and plan is in_progress"
for name in failure cancelled skipped; do
    skipped mind; PLAN=$name; run "a skipped suite with a plan that ended in $name blocks" 1 "required check mind is SKIPPED, and plan is $name"
done
skipped mind; PLAN="" OTHER=plan; run "the plan of another workflow does not count" 1 "required check mind is SKIPPED, and the newest ci run has no plan"
skipped mind; PLAN=failure OLDER=mind; run "the plan of an older ci run does not count" 1 "required check mind is SKIPPED, and plan is failure"
skipped mind; CI='"completed","conclusion":"cancelled"'; run "a cancelled ci run excuses nothing" 1 "required check mind is SKIPPED, and the newest ci run is cancelled; only a new run (a push) clears that"
skipped mind; CI='"completed","conclusion":"timed_out"'; run "a ci run that timed out excuses nothing" 1 "required check mind is SKIPPED, and the newest ci run is timed_out"
for name in in_progress queued; do
    skipped mind; CI="\"$name\",\"conclusion\":null"; run "a ci run that is $name excuses nothing" 1 "required check mind is SKIPPED, and the newest ci run is $name"
done
skipped mind; CI=""; run "a skipped suite without a ci run blocks" 1 "required check mind is SKIPPED, and there is no ci run on this head"
skipped mind; CI='"in_progress","conclusion":null'; run "a ci run at work needs no new one" 1 '["required check mind is SKIPPED, and the newest ci run is in_progress"]' --json
skipped mind; CI_HEAD=$old; run "a ci run on another head does not count" 1 "required check mind is SKIPPED, and there is no ci run on this head"
reset; LEAVE_OUT=mind OLDER=mind; run "a suite only an older ci run skipped blocks" 1 "required check mind is SKIPPED, and the newest ci run did not skip it"
reset; OLDER=mind; run "a suite the newest ci run ran passes, whatever an older one skipped" 0 "ready"
skipped mind; OLDER=mind; run "a suite both runs skipped passes" 0 "skipped by plan: mind"
reset; OLDER=shellcheck; run "an older ci run may not skip shellcheck either" 1 "required check shellcheck is SKIPPED, which plan may not decide"
skipped mind; ATTEMPT=1 CI_ATTEMPT=2; run "an older attempt of the ci run does not count" 1 "required check mind is SKIPPED, and the newest ci run has no plan"
skipped mind; ATTEMPT=2; run "the newest attempt of the ci run counts" 0 "skipped by plan: mind"
# A rerun of the failed jobs may copy what a cancelled attempt skipped.
skipped mind; ATTEMPT=2 EARLIER=cancelled; run "a ci run with a cancelled attempt excuses nothing" 1 "required check mind is SKIPPED, and attempt 1 of the newest ci run is cancelled; only a new run (a push) clears that"
skipped mind; ATTEMPT=3 EARLIER="cancelled failure"; run "the first of three attempts counts" 1 "and attempt 1 of the newest ci run is cancelled"
skipped mind; ATTEMPT=3 EARLIER="failure cancelled"; run "the second of three attempts counts" 1 "and attempt 2 of the newest ci run is cancelled"
skipped mind; ATTEMPT=2 EARLIER=timed_out; run "an attempt that timed out excuses nothing" 1 "and attempt 1 of the newest ci run is timed_out; only a new run (a push) clears that"
skipped mind; ATTEMPT=2 EARLIER=unreadable; run "an attempt that cannot be read is a tool error" 2 "reading attempt 1 of ci run 200 failed"
reset; OTHER=mind; run "a check of another workflow named like a suite blocks" 1 "required check mind is SKIPPED, and the newest ci run did not skip it"
reset; LEAVE_OUT=mind OTHER=mind; run "a check of another workflow does not stand in for a suite" 1 "required check mind is SKIPPED, and the newest ci run did not skip it"
reset; FAIL_CHECK=mind; run "plan does not lift a failed check" 1 "required check mind is FAILURE"
reset; LEAVE_OUT=mind; run "plan does not lift a missing check" 1 "required check mind is missing"

# Plan and the suites' conditions run as the pull request has them, so one that changes ci's own files is excused nothing.
for name in .github/workflows/ci.yml .github/workflows/new.yml .github/actions/setup/action.yml scripts/ci/suites.py; do
    skipped mind; FILES="mind/x.py $name"; run "a change of $name excuses nothing" 1 "required check mind is SKIPPED, and the pull request changes $name"
done
skipped mind; FILES="mind/x.py -scripts/ci/plan.py"; run "a deleted file of ci's excuses nothing" 1 "and the pull request changes scripts/ci/plan.py"
skipped mind; FILES="docs/ci.yml<.github/workflows/ci.yml"; run "the old name of a renamed file counts" 1 "and the pull request changes .github/workflows/ci.yml"
skipped mind; FILES="scripts/ci/x.py<mind/x.py"; run "the new name of a renamed file counts" 1 "and the pull request changes scripts/ci/x.py"
skipped mind; FILES="scripts/ci"; run "a link in the place of ci's folder counts" 1 "and the pull request changes scripts/ci"
skipped mind; FILES="scripts/cinema.py scripts/ci.sh docs/scripts/ci/x.md .github/dependabot.yml"; run "files with names like ci's change nothing" 0 "skipped by plan: mind"
reset; OLDER=mind FILES=scripts/ci/suites.py; run "nor is what an older ci run skipped" 1 "required check mind is SKIPPED, and the pull request changes scripts/ci/suites.py"
reset; FILES=.github/workflows/ci.yml; run "a change of ci does not matter without a skipped check" 0 "ready"
skipped mind; FILES=unreadable; run "a list of files that cannot be read excuses nothing" 1 "required check mind is SKIPPED, and the list of changed files cannot be read"
for name in '[{"message":"x"}]' '[[{"filename":null,"status":"added"}]]' '[[{"filename":"docs/x.md","status":"renamed"}]]' '[['; do
    skipped mind; FILES=$name CHANGED=1; run "nor does one of another form: $name" 1 "and the list of changed files cannot be read"
done
reset; FILES=unreadable; run "a list that cannot be read does not matter without a skipped check" 0 "ready"
skipped mind; CHANGED=3; run "a list that is too short excuses nothing" 1 "required check mind is SKIPPED, and the list of changed files is not complete (2 of 3)"
skipped mind; CHANGED=1; run "a list of another length excuses nothing" 1 "and the list of changed files is not complete (2 of 1)"
skipped mind; FILES="mind/x.py mind/x.py"; run "a file listed twice stands for none that is missing" 1 "and the list of changed files is not complete (1 of 2)"
skipped mind; CHANGED=null; run "a list without a number to compare excuses nothing" 1 "and the list of changed files is not complete (2 of None)"

# Main's scripts/ci/suites.py names the suites; without it nothing is excused.
skipped mind; SUITES=null; run "nothing is excused while main has no table" 1 "required check mind is SKIPPED, and main has no scripts/ci/suites.py"
reset; OLDER=mind SUITES=null; run "nor what an older ci run skipped" 1 "required check mind is SKIPPED, and main has no scripts/ci/suites.py"
reset; SUITES=null; run "a missing table does not matter without a skipped check" 0 "ready"
table='{"text":"\"\"\"Suites\"\"\"\nMIND = [\"mind/**\"]\nSUITES = {\n    \"voice\": ([\"voice/**\"], []),\n    \"arena\": (MIND, []),\n    \"secrets\": ([], []),\n}\n"}'
skipped "voice arena"; ALSO=arena SUITES=$table; run "main's table names the suites" 0 "skipped by plan: voice, arena"
skipped mind; SUITES=$table; run "a suite main's table does not name blocks" 1 "required check mind is SKIPPED, which plan may not decide"
skipped secrets; SUITES=$table; run "main's table cannot name secrets" 1 "required check secrets is SKIPPED, which plan may not decide"
for name in '{"text":"SUITES = {"}' '{"text":"SUITES = load()"}' '{"text":"OTHER = {}"}' '{"text":null}' '{}'; do
    skipped mind; SUITES=$name; run "a table that cannot be read excuses nothing: $name" 1 "required check mind is SKIPPED, and scripts/ci/suites.py on main cannot be read"
done
reset; SUITES='{"text":null}'; run "a table that cannot be read does not matter without a skipped check" 0 "ready"

# One line per source, also when it passes.
reset; STATE=completed STATE_FINDINGS=false; run "a pass says what it read" 0 "checks: 9 passed, 0 pending, 1 failed (unrelated)
threads: 0 open of 2
review: Codex on bbbbbbb
codex: finished clean on bbbbbbb
ready"
receipt_only; STATE=running; run "a refusal says what it read, then why" 1 "checks: 9 passed, 0 pending, 1 failed (unrelated)
threads: 0 open of 2
review: claude-local (raold) on bbbbbbb
codex: still running on bbbbbbb
not ready:
Codex is still reviewing bbbbbbb"
reset; PENDING_CHECK=dojo; run "pending checks are counted" 1 "checks: 8 passed, 1 pending, 1 failed (unrelated)"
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
receipt_only; STATE='paused\\nready'; run "a line break in a source or a reason starts no line of its own" 1 "codex: unreadable, unknown status paused ready
not ready:
Codex's state cannot be read: unknown status paused ready"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\": -->"'; run "a broken state blocks" 1 "Codex's state cannot be read"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"status\":\"running\"}} -->"'; run "a state without its commit blocks" 1 "Codex's state cannot be read"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v2 {} -->"'; run "a state of another version blocks" 1 "Codex's state cannot be read"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"commit_sha\":null,\"status\":null}} -->"'; run "a state without a code review is none" 1 "codex: nothing on bbbbbbb"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":null} -->"'; run "a null code review blocks" 1 "Codex's state cannot be read"
reset; STATE=running STATE_USER=stranger; run "a state comment by another account is ignored" 0 "codex: no state for bbbbbbb, only its review"
receipt_only; STATE=completed STATE_FINDINGS=false STATE_SHA=$old; run "finished on an older commit only blocks" 1 "codex: nothing on bbbbbbb (its latest is completed on aaaaaaa)"
receipt_only; STATE=completed STATE_FINDINGS=false SECURITY=failed; run "a failed security review is no clean finish" 1 "codex: its security review of bbbbbbb failed
not ready:
Codex's security review of bbbbbbb failed"
receipt_only; STATE=completed STATE_FINDINGS=false SECURITY=paused; run "a security review of an unknown status blocks" 1 "Codex's security review of bbbbbbb is paused"
receipt_only; STATE=completed STATE_FINDINGS=false SECURITY=running; run "a running security review blocks" 1 "Codex is still reviewing bbbbbbb"
receipt_only; STATE=completed STATE_FINDINGS=false SECURITY=completed; run "a finished security review passes" 0 "codex: finished clean on bbbbbbb"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"status\":\"completed\",\"commit_sha\":\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\",\"has_unresolved_findings\":false},\"security_review\":\"failed\"} -->"'; run "a security review of another form blocks" 1 "Codex's security review cannot be read"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"status\":\"completed\",\"commit_sha\":\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\",\"has_unresolved_findings\":false},\"security_review\":{\"status\":null,\"commit_sha\":\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\"}} -->"'; run "a security review without a status is not an empty one" 1 "Codex's security review of bbbbbbb has no status"
reset; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"status\":null,\"commit_sha\":null},\"security_review\":{\"status\":\"failed\",\"commit_sha\":null}} -->"'; run "a failed security review without a code review blocks" 1 "Codex's security review of an unnamed commit failed"
receipt_only; TOP_MERGE=true STATE=completed STATE_FINDINGS=false; run "finished on the commit under a merge of main passes" 0 "codex: finished clean on bbbbbbb"
receipt_only; RECEIPT=$old; run "a receipt for an older commit only blocks" 1 "Codex hasn't started or hasn't finished; wait"
receipt_only; STATE=completed STATE_FINDINGS=false REQUESTED=10:00; run "a request in the same second as the state blocks" 1 "requested at 2026-11-25T10:00:00Z and has not started"
receipt_only; REQUESTED=09:00 RECEIPT=$new; run "a request that a receipt answered does not block" 0 "codex: no state for bbbbbbb, only its review"
receipt_only; REQUESTED=09:00 RECEIPT=$old; run "a receipt for an older commit answers no request" 1 "requested at 2026-11-25T09:00:00Z and has not started"
receipt_only; REQUESTED=10:30 RECEIPT=$new; run "nor does one that is older than the request" 1 "requested at 2026-11-25T10:30:00Z and has not started"
receipt_only; REQUESTED=10:00 RECEIPT=$new RECEIPT_AT=10:00:00; run "nor one of the same second" 1 "requested at 2026-11-25T10:00:00Z and has not started"
receipt_only; REQUESTED=09:00 ISSUE_BODY='"<!-- codex-review-receipt:v1 --> Codex Review: 2 issues. **Reviewed commit:** `bbbbbbbbbb`"'; run "nor one that is not clean" 1 "requested at 2026-11-25T09:00:00Z and has not started"
receipt_only; STATE=completed STATE_FINDINGS=false STATE_SHA=$old REQUESTED=10:30 RECEIPT=$new RECEIPT_AT=10:40:00; run "a receipt answers a request that is newer than the state" 0 "codex: no state for bbbbbbb, only its review"
receipt_only; STATE=running REQUESTED=09:00 RECEIPT=$new; run "a receipt does not end a running review" 1 "Codex is still reviewing bbbbbbb"
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"commit_sha\":null,\"status\":\"running\"}} -->"'; run "running without a commit blocks" 1 "Codex is still reviewing an unnamed commit"
receipt_only; STATE=completed STATE_FINDINGS=false STATE2=running; run "an older state comment still running blocks" 1 "Codex is still reviewing bbbbbbb"
receipt_only; STATE=completed STATE_FINDINGS=false STATE2=paused; run "an older state comment that cannot be read blocks" 1 "Codex's state cannot be read: unknown status paused"
receipt_only; STATE=completed STATE_FINDINGS=false STATE2=completed STATE2_SHA=$old; run "two finished state comments pass" 0 "codex: finished clean on bbbbbbb"

# A stated finding needs a resolved thread of its own, or a clean receipt after it.
receipt_only; STATE=completed STATE_FINDINGS=true CODEX_THREAD=true THREAD_SHA=$old; run "findings with only older threads resolved block" 1 "Codex reports findings, and neither a thread of its own nor a clean receipt settles them on bbbbbbb"
receipt_only; STATE=completed STATE_FINDINGS=true CODEX_THREAD=true THREAD_SHA=$old RECEIPT=$new; run "a clean receipt for the commit settles the pull request's findings" 0 "codex: finished on bbbbbbb with a clean receipt, the findings are on other commits"
receipt_only; STATE=completed STATE_FINDINGS=true CODEX_THREAD=true THREAD_SHA=$old RECEIPT=$old; run "a clean receipt for an older commit settles nothing" 1 "Codex reports findings"
# A second review of the same commit may find what the first did not: its state is minutes newer than that receipt.
receipt_only; STATE=completed STATE_FINDINGS=true RECEIPT=$new RECEIPT_AT=09:00:00; run "findings of a later review of the commit block" 1 "Codex reports findings, and neither a thread of its own nor a clean receipt settles them on bbbbbbb"
receipt_only; STATE=completed STATE_FINDINGS=true RECEIPT=$new RECEIPT_AT=09:00:00; run "also with a skip" 1 "Codex reports findings" --codex-skip stuck
receipt_only; STATE=completed STATE_FINDINGS=true RECEIPT=$new RECEIPT_AT=09:59:30; run "a receipt half a minute before the state belongs to it" 0 "with a clean receipt"
receipt_only; STATE=completed STATE_FINDINGS=true RECEIPT=$new RECEIPT_AT=09:59:29; run "one before that does not" 1 "Codex reports findings"
receipt_only; STATE=completed STATE_FINDINGS=true RECEIPT=$new RECEIPT_AT=10:20:00; run "a receipt after the findings settles them" 0 "with a clean receipt"
receipt_only; STATE=completed STATE_FINDINGS=true RECEIPT=$new RECEIPT_AT=soon; run "a receipt without a time settles nothing" 1 "Codex reports findings"
receipt_only; STATE=completed STATE_FINDINGS=true RECEIPT=$new RECEIPT_AT=09:00:00 CODEX_THREAD=true; run "a resolved thread settles the later findings" 0 "codex: finished with findings on bbbbbbb, 0 of its 1 thread(s) open"
receipt_only; STATE=completed STATE_FINDINGS=true STATE_SHA=$old RECEIPT=$new RECEIPT_AT=09:00:00; run "nor does an earlier receipt for a later commit" 1 "Codex reports findings, and neither a thread of its own nor a clean receipt settles them on aaaaaaa" --codex-skip silent
receipt_only; STATE=completed RECEIPT=$new RECEIPT_AT=09:00:00; run "nor does it stand in for unstated findings" 1 "without saying whether it has findings"
receipt_only; STATE=completed RECEIPT=$new STATE2=completed STATE2_AT=10:30; run "only the state without a word needs the receipt" 0 "codex: finished on bbbbbbb with a clean receipt"
receipt_only; TOP_MERGE=true STATE=completed STATE_FINDINGS=true STATE_SHA=$top CODEX_THREAD=true; run "a resolved thread under a merge of main counts" 0 "0 of its 1 thread(s) open"
receipt_only; STATE=completed STATE_FINDINGS=true CODEX_THREAD=true FINDING=$new; run "a finding posted as a comment blocks" 1 "Codex posted a finding on bbbbbbb as a comment, with no clean receipt after it"
receipt_only; STATE=completed STATE_FINDINGS=false FINDING=$new RECEIPT=$new RECEIPT_AT=09:57:00; run "a receipt before the posted finding does not settle it" 1 "Codex posted a finding on bbbbbbb"
receipt_only; STATE=completed STATE_FINDINGS=true FINDING=$new RECEIPT=$new; run "a clean receipt after the posted finding settles it" 0 "with a clean receipt"
receipt_only; STATE=completed STATE_FINDINGS=false FINDING=$old; run "a finding posted on an older commit is settled by a clean finish on a later one" 0 "codex: finished clean on bbbbbbb"
receipt_only; STATE=completed STATE_FINDINGS=false ISSUE_BODY='"<!-- codex-code-review-finding:v1 --> no link"'; run "a posted finding without its commit blocks" 1 "Codex posted a finding on an unnamed commit"
receipt_only; STATE=completed RECEIPT=$new; run "a clean receipt stands in for unstated findings" 0 "codex: finished on bbbbbbb with a clean receipt"
receipt_only; STATE=completed ISSUE_BODY='"<!-- codex-review-receipt:v1 --> Codex Review: 2 issues. **Reviewed commit:** `bbbbbbbbbb`"'; run "a receipt that is not clean does not" 1 "without saying whether it has findings"
receipt_only; STATE=completed RECEIPT=$old; run "a receipt for an older commit does not" 1 "without saying whether it has findings"

# The head the checks belong to is the head the reviews are held against.
reset; HEAD=$top; run "a head that moved while reading blocks" 1 "the head is ccccccc but the commits end at bbbbbbb"
query=$(cat "$fix/query")
for field in hasNextPage isResolved login __typename originalCommit oid body main:scripts/ci/suites.py text; do
    if [[ $query =~ (^|[^A-Za-z_])$field([^A-Za-z_]|$) ]]; then
        pass=$((pass + 1)); echo "ok   the thread query asks for $field"
    else
        fail=$((fail + 1)); echo "FAIL the thread query does not ask for $field"
    fi
done

if [[ $(cat "$fix/view") == *,changedFiles* ]]; then
    pass=$((pass + 1)); echo "ok   the pull request is asked for its number of changed files"
else
    fail=$((fail + 1)); echo "FAIL the pull request is not asked for its number of changed files"
fi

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
receipt_only; STATE=completed STATE_FINDINGS=false SECURITY=failed FINDING=$old; run "nor does a finish whose security review failed" 1 "Codex posted a finding on aaaaaaa" --codex-skip stuck
receipt_only; STATE=completed FINDING=$old; run "a finish without a word on findings does not settle one" 1 "Codex posted a finding on aaaaaaa" --codex-skip stuck
receipt_only; RECEIPT=$old ISSUE_BODY="\"<!-- codex-code-review-finding:v1 --> /blob/$old/x.sh /blob/$new/x.sh\""; run "a posted finding belongs to the newest commit it links to" 1 "Codex posted a finding on bbbbbbb" --codex-skip stuck
receipt_only; ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"status\":\"completed\",\"commit_sha\":\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\",\"has_any_findings\":true,\"has_unresolved_findings\":false}} -->"'; run "findings Codex calls resolved pass" 0 "codex: finished on bbbbbbb, the pull request's findings are resolved"
receipt_only; CODEX_THREAD=true ISSUE_BODY='"<!-- codex-review-state:v1 {\"code_review\":{\"status\":\"completed\",\"commit_sha\":\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\",\"has_any_findings\":true}} -->"'; run "a resolved thread does not say that nothing else is open" 1 "without saying whether it has findings"

# Each part of a state speaks for itself: a finding of the security review is settled by a resolved thread or by that
# part's own word, never by the code review's.
state='<!-- codex-review-state:v1 {' code='\"code_review\":{\"status\":\"completed\",\"commit_sha\":\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\"'
security='\"security_review\":{\"status\":\"completed\",\"commit_sha\":\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\"'
any='\"has_any_findings\":true' none='\"has_unresolved_findings\":false'
secure() { receipt_only; STATE=completed STATE_FINDINGS=false SECURITY=completed SEC_ANY=true; }
for skip in "" stuck; do
    args=() with=""
    [ -z "$skip" ] || { args=(--codex-skip "$skip"); with=", also with a skip"; }
    secure; SEC_OPEN=true RECEIPT=$new; run "a clean receipt does not settle a security finding$with" 1 "Codex's security review has findings on bbbbbbb, and no resolved thread of its own settles them" "${args[@]}"
    secure; SEC_OPEN=null; run "security findings that may be open block$with" 1 "Codex's security review has findings on bbbbbbb" "${args[@]}"
    secure; SEC_OPEN=""; run "security findings without a word on open ones block$with" 1 "Codex's security review has findings on bbbbbbb" "${args[@]}"
    secure; SEC_OPEN=null RECEIPT=$new; run "nor does a receipt settle those$with" 1 "Codex's security review has findings on bbbbbbb" "${args[@]}"
done
for name in failed paused; do
    secure; SECURITY=$name; run "skip does not lift the findings of a security review that is $name" 1 "Codex's security review has findings on bbbbbbb" --codex-skip stuck
done
secure; SECURITY="" SEC_ANY=true; run "skip does not lift the findings of a security review without a status" 1 "Codex's security review has findings on an unnamed commit" --codex-skip stuck
receipt_only; ISSUE_BODY="\"$state$code,$none},$security,$any -->\""; run "skip does not lift security findings of a broken state" 1 "Codex's security review has findings on bbbbbbb" --codex-skip stuck
receipt_only; ISSUE_BODY="\"$state$security,$any},$code,$none}} -->\""; run "the order of the parts does not matter" 1 "Codex's security review has findings on bbbbbbb"
receipt_only; ISSUE_BODY="\"$state$code,$none},$security,$any}} -->\\n$none\""; run "nor does what stands behind the state" 1 "Codex's security review has findings on bbbbbbb"
receipt_only; ISSUE_BODY="\"$state$code,$any},$security,$none}} -->\""; run "the security review does not settle the code review's findings" 1 "Codex reports findings" --codex-skip stuck
secure; SEC_OPEN=true STATE_SHA=$old STATE2=completed STATE2_AT=10:30; run "a later clean finish does not settle a security finding" 1 "Codex's security review has findings on aaaaaaa"
secure; SEC_OPEN=true CODEX_THREAD=true THREAD_BY=security THREAD_SHA=$old; run "a resolved thread on an older commit does not either" 1 "Codex's security review has findings on bbbbbbb"
secure; SEC_OPEN=true CODEX_THREAD=false THREAD_BY=security; run "an open thread keeps a security finding open" 1 "Codex's security findings on bbbbbbb have 1 open thread(s)"
secure; SEC_OPEN=true CODEX_THREAD=true THREAD_BY=security; run "a resolved thread settles a security finding" 0 "codex: finished with security findings on bbbbbbb, 0 of its 1 thread(s) open"
for name in code nobody; do
    secure; SEC_OPEN=true CODEX_THREAD=true THREAD_BY=$name; run "a resolved thread of $name's settles no security finding" 1 "Codex's security review has findings on bbbbbbb, and no resolved thread of its own settles them"
done
secure; SEC_OPEN=true CODEX_THREAD=false; run "an open thread of the code review is none of the security review's" 1 "Codex's security review has findings on bbbbbbb, and no resolved thread of its own settles them"
receipt_only; STATE=completed STATE_FINDINGS=true CODEX_THREAD=true THREAD_BY=security; run "nor does a resolved security thread settle the code review's findings" 1 "Codex reports findings, and neither a thread of its own nor a clean receipt settles them on bbbbbbb"
receipt_only; STATE=completed STATE_FINDINGS=true CODEX_THREAD=true THREAD_BY=nobody; run "a thread without a marker is the code review's" 0 "codex: finished with findings on bbbbbbb, 0 of its 1 thread(s) open"
secure; SEC_OPEN=false; run "security findings Codex calls resolved pass" 0 "codex: finished clean on bbbbbbb"

# --codex-skip lifts a state that is missing, unanswered, failed or unreadable, never one that is running, and never
# a finding.
receipt_only; run "skip goes on when nothing came from Codex" 0 "codex: nothing on bbbbbbb
codex skip: no answer
ready" --codex-skip "no answer"
receipt_only; STATE=completed; run "skip goes on when findings are not stated" 0 "codex skip: old form" --codex-skip "old form"
receipt_only; STATE=completed STATE_FINDINGS=true; run "skip does not lift findings without a thread" 1 "Codex reports findings" --codex-skip stuck
receipt_only; STATE=failed STATE_FINDINGS=true; run "skip does not lift the findings of a failed review" 1 "Codex reports findings" --codex-skip stuck
receipt_only; STATE=failed STATE_FINDINGS=false; run "skip lifts a failed review" 0 "codex: failed on bbbbbbb" --codex-skip stuck
receipt_only; STATE=completed STATE_FINDINGS=false SECURITY=failed; run "skip lifts a failed security review" 0 "codex: its security review of bbbbbbb failed" --codex-skip stuck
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

# The ci run is read only for a skipped check, and then a failure to read it is one too.
for want in 0 2; do
    reset; [ "$want" = 0 ] || SKIPPED=mind
    write; rm "$fix/runs.json"
    out=$(FIX="$fix" GH="$tmp/gh" PR_READY_SLEEP=0 bash "$here/pr-ready.sh" 7 2>&1); rc=$?
    if [ "$rc" = "$want" ]; then pass=$((pass + 1)); echo "ok   no ci runs to read is exit $want"; else fail=$((fail + 1)); echo "FAIL no ci runs to read: rc=$rc (want $want) $out"; fi
done

echo "pr-ready: $pass passed, $fail failed"
[ "$fail" = 0 ]
