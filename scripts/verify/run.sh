#!/usr/bin/env bash
# Diff-triggered verification before a release: runs only the checks a branch's changes need.
#
# Usage: scripts/verify/run.sh [--plan] [--ci] [--only CHECK[,CHECK...]] [BASE]
#   BASE     the merge target (default origin/main); the changes are `git diff BASE...HEAD`
#   --plan   print the checks the changes select, run nothing
#   --only   run only these of the selected checks
#   --ci     portable mode (Linux CI): patches apply to upstream, migrations run on a fixture
#            database, msvc is skipped; nothing of the live install is read
#
# Checks, fastest first; each prints ok / FAIL / skip / warn lines, and the exit status is 1
# when any FAILs:
#   workflows    .github/workflows changed together with other files (warn; FAIL with
#                VERIFY_STRICT_WORKFLOWS=1): a workflow change belongs in its own PR
#   identifiers  modules/*/src C++: added lines naming a <windows.h> macro (near, far, ...)
#   numbering    new mind migrations against the merge target: no number taken, no hole
#   patches      patches/<module>, a workflow that pins the modules' bases, or mod-leeroy's server scripts and the
#                calendar's list of them: the series entries the live module checkouts lack, `git am` in temporary --shared clones (scripts/ac-release-patches.py
#                prepare, as the release does), then the pin guard on the result (CLAUDE.md's awk
#                and the release helper's comment-aware check); --ci applies each whole series to its
#                upstream base instead, and wants every dungeon-clear test file in its test target. Then, as
#                `listeners`, every module's server scripts that see sent packets against that list
#                (packet_listeners.py): one it does not know turns the guild's calendar off
#   contract     guild/bridge command code: the mind's bridge, protocol, wire and contract test files
#   msvc         modules/mod-leeroy/src C++: `cl /Zs` of the changed translation units with the
#                live build's include paths and defines (modules.vcxproj)
#   migrate      mind migrations: the branch's `db migrate` on an online-backup copy of the live
#                mind.db, then PRAGMA integrity_check; the copy is deleted
#
# Read-only toward the live install: it reads modules.vcxproj, clones module checkouts with
# --shared, and opens mind.db read-only. What it writes lives in a temporary directory.
#
# Environment (local mode; defaults follow this repository's main worktree, the install root):
#   VERIFY_LIVE_ROOT    install root
#   VERIFY_MIND_DB      the database to copy (default $LEEROY_MIND_DATA/mind.db, else
#                       $VERIFY_LIVE_ROOT/mind-data/mind.db)
#   VERIFY_PYTHON       python with the mind's dependencies (default: the live mind venv; --ci: python3)
#   VERIFY_JOBS         concurrent cl.exe (default 4)
#   VERIFY_UPSTREAM_PLAYERBOTS, VERIFY_UPSTREAM_DUNGEON_CLEAR, VERIFY_UPSTREAM_INDIVIDUAL_PROGRESSION,
#   VERIFY_UPSTREAM_OLLAMA_CHAT   --ci clone sources
#   VERIFY_UPSTREAM_PLAYERBOTS_REF, VERIFY_UPSTREAM_DUNGEON_CLEAR_REF, VERIFY_UPSTREAM_INDIVIDUAL_PROGRESSION_REF
#                       --ci commit to apply each series on (the live install's upstream base); unset: the branch tip.
#                       mod-ollama-chat's is build.yml's OLLAMA_SHA, as in patches.yml

set -uo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
plan=0 ci=0 only="" base=""
while (($#)); do
    case "$1" in
        --plan) plan=1 ;;
        --ci) ci=1 ;;
        --only) only="${2:-}"; shift ;;
        --only=*) only="${1#--only=}" ;;
        -h|--help) sed -n '2,/^$/s/^# \{0,1\}//p' "${BASH_SOURCE[0]}"; exit 0 ;;
        -*) printf 'unknown option %s\n' "$1" >&2; exit 2 ;;
        *) base="$1" ;;
    esac
    shift
done
base="${base:-origin/main}"

repo="${VERIFY_REPO:-$(git rev-parse --show-toplevel 2>/dev/null)}" || true
[[ -n $repo && -d $repo ]] || { printf 'not inside a git checkout\n' >&2; exit 2; }
cd "$repo" || exit 2
git rev-parse -q --verify "$base^{commit}" >/dev/null || { printf 'unknown base %s (fetch first?)\n' "$base" >&2; exit 2; }
mb="$(git merge-base "$base" HEAD)" || { printf 'no merge base between %s and HEAD\n' "$base" >&2; exit 2; }

native_path() { if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else printf '%s\n' "$1"; fi; }

if ((ci)); then
    live=""
    py="${VERIFY_PYTHON:-python3}"
else
    common="$(git rev-parse --path-format=absolute --git-common-dir)"
    live="${VERIFY_LIVE_ROOT:-$(dirname "$common")}"
    py="${VERIFY_PYTHON:-}"
    if [[ -z $py ]]; then
        for py in "$live/mind/.venv/Scripts/python.exe" "$live/mind/.venv/bin/python" python3 python; do
            command -v "$py" >/dev/null 2>&1 && break
        done
    fi
fi

mapfile -d '' changed < <(git diff --name-only -z "$mb" HEAD)

oks=0 fails=0 skips=0 warns=0
report() {  # report STATUS CHECK MESSAGE
    local status="$1" check="$2"; shift 2
    printf '%-4s %s: %s\n' "$status" "$check" "$*"
    case "$status" in ok) ((oks++)) ;; FAIL) ((fails++)) ;; skip) ((skips++)) ;; warn) ((warns++)) ;; esac
    if ((ci)) && [[ -n ${GITHUB_ACTIONS:-} ]]; then
        case "$status" in FAIL) printf '::error title=verify %s::%s\n' "$check" "$*" ;;
                          warn) printf '::warning title=verify %s::%s\n' "$check" "$*" ;; esac
    fi
}
indent() { sed 's/^/       /'; }
# Python on Windows ends its lines with CRLF; its exit status survives the pipe (pipefail).
pyrun() { "$py" "$@" 2>&1 | tr -d '\r'; }

# --- selection -------------------------------------------------------------------------------
matching() {  # matching REGEX: the changed paths that match, one per line
    local path
    for path in "${changed[@]}"; do [[ $path =~ $1 ]] && printf '%s\n' "$path"; done
}
present() {  # the paths among stdin that exist in the checkout
    local path
    while IFS= read -r path; do [[ -f $path ]] && printf '%s\n' "$path"; done
}

cxx='\.(c|cc|cpp|cxx|h|hh|hpp|hxx|inl|ipp)$'
workflow_files="$(matching '^\.github/workflows/')"
other_files="$(for path in "${changed[@]}"; do [[ $path == .github/* ]] || printf '%s\n' "$path"; done)"
src_files="$(matching "^modules/[^/]+/src/.*$cxx")"
leeroy_src="$(matching "^modules/mod-leeroy/src/.*$cxx" | present)"
migration_files="$(matching '^mind/leeroy_mind/storage/(migrations/|db\.py$)')"
patch_files="$(matching '^patches/(mod-playerbots|mod-dungeon-clear|mod-individual-progression|mod-ollama-chat)/')"
pin_files="$(matching '^\.github/workflows/(build|patches|verify)\.yml$')"
listener_files="$(while IFS= read -r path; do
    [[ -n $path ]] && grep -lE 'ServerScript|CalendarPacketHooksSupported|kCalendarPacketProviders' "$path"; done <<<"$leeroy_src")"
contract_files="$(matching '^mind/leeroy_mind/(bridge|protocol)\.py$|^mind/leeroy_mind/guild/|^modules/mod-leeroy/src/(LeeroyCommands\.|Guild/BotCommands\.|Lib/(LeeroyProtocol|LeeroyBridge|LeeroyGuildCommands|LeeroyBotCommandPolicy)\.)|contracts?([^a-z]|$)')"

selected=()
[[ -n $workflow_files ]] && selected+=(workflows)
[[ -n $src_files ]] && selected+=(identifiers)
[[ -n $migration_files ]] && selected+=(numbering)
[[ -n $patch_files$pin_files$listener_files ]] && selected+=(patches)
[[ -n $contract_files ]] && selected+=(contract)
[[ -n $src_files ]] && selected+=(msvc)
[[ -n $migration_files ]] && selected+=(migrate)

if [[ -n $only ]]; then
    keep=()
    for check in "${selected[@]}"; do [[ ",$only," == *",$check,"* ]] && keep+=("$check"); done
    selected=("${keep[@]}")
fi

printf 'verify %s...HEAD: %d changed path(s); checks: %s\n' "$base" "${#changed[@]}" "${selected[*]:-none}"
if ((plan)) || ((${#selected[@]} == 0)); then exit 0; fi

scratch="$(mktemp -d "${TMPDIR:-/tmp}/leeroy-verify.XXXXXX")"
trap 'rm -rf "$scratch"' EXIT

# --- checks ----------------------------------------------------------------------------------
check_workflows() {
    if [[ -z $other_files ]]; then
        report ok workflows "only workflow files changed"
        return
    fi
    local message
    message="$(wc -l <<<"$workflow_files" | tr -d ' ') workflow file(s) changed together with $(wc -l <<<"$other_files" | tr -d ' ') other path(s): a change to the checks belongs in its own PR"
    if [[ ${VERIFY_STRICT_WORKFLOWS:-0} == 1 ]]; then report FAIL workflows "$message"; else report warn workflows "$message"; fi
}

check_identifiers() {
    local out
    if out="$(pyrun "$(native_path "$here/winmacros.py")" --repo "$(native_path "$repo")" --base "$mb")"; then
        report ok identifiers "$(tail -n 1 <<<"$out")"
    else
        report FAIL identifiers "$(tail -n 1 <<<"$out")"
        head -n -1 <<<"$out" | indent
    fi
}

check_numbering() {
    local out
    if out="$(pyrun "$(native_path "$here/migrate_check.py")" numbering --repo "$(native_path "$repo")" --base "$base")"; then
        report ok numbering "$out"
    else
        report FAIL numbering "$out"
    fi
}

# The release's own patch helper: beside this runner (CI takes both from the base), else the
# checkout's.
helper="$here/../ac-release-patches.py"
[[ -f $helper ]] || helper="$repo/scripts/ac-release-patches.py"

# pin_guard MODULE_DIR: "pin guard OK" when both checks pass: the operator's awk from CLAUDE.md
# (IsPinned before the death block, both before the group leave), and the release helper's
# function-bounded check, which ignores a guard that is only commented out.
pin_guard() {
    local file="$1/src/Bot/RandomPlayerbotMgr.cpp" awk_result helper_result
    awk_result="$(awk '/^bool RandomPlayerbotMgr::ProcessBot\(Player\* bot\)/{p=1}
         p && !g && /IsPinned\(botId\)/{g=NR}  p && !d && /bot->isDead\(\)/{d=NR}
         p && /leave group if leader is rndbot/{l=NR; exit}
         END{print (g && d && l && g < d && d < l) ? "pin guard OK" : "pin guard MISPLACED"}' "$file")"
    helper_result="$(pyrun -c 'import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("release_patches", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
try:
    module.pin_guard(Path(sys.argv[2]))
    print("ok")
except module.Refused as exc:
    print(exc)' "$(native_path "$helper")" "$(native_path "$1")")"
    if [[ $awk_result == "pin guard OK" && $helper_result == ok ]]; then
        printf 'pin guard OK\n'
    else
        printf 'pin guard MISPLACED (awk: %s; release check: %s)\n' "${awk_result#pin guard }" "$helper_result"
    fi
}

clone_at() {  # clone_at SOURCE DEST [COMMIT]: a throwaway --shared clone with a plain identity
    git clone --quiet --shared --no-checkout "$1" "$2" &&
        git -C "$2" config user.name "verify" && git -C "$2" config user.email "verify@example.invalid" &&
        git -C "$2" config core.autocrlf false && git -C "$2" config commit.gpgSign false &&
        git -C "$2" checkout --quiet --detach "${3:-HEAD}"
}

# The modules' trees as a release would leave them: [module]=clone, for those whose live checkout lacks entries.
declare -A patched=()
rehearsed=0
check_patches_live() {
    local modules="$live/azerothcore-wotlk/modules" journal="$scratch/patches/journal.json" out guard module clone name
    local -a row
    if [[ ! -d $modules/mod-playerbots/.git && ! -f $modules/mod-playerbots/.git ]]; then
        report skip patches "no live module checkouts under $modules"
        return
    fi
    mkdir -p "$scratch/patches"
    if ! out="$(pyrun "$(native_path "$helper")" prepare "$(native_path "$modules")" \
            "$(native_path "$repo/patches")" "$(native_path "$journal")")"; then
        report FAIL patches "release rehearsal refused: ${out#FAIL: release patches: }"
        return
    fi
    # The pin guard and check_listeners read the patched result: re-apply the entries a live checkout lacks.
    while IFS=$'\t' read -r -a row; do
        module="${row[0]}" clone="$scratch/patches/${row[0]}"
        clone_at "$modules/$module" "$clone" "${row[1]}" || { report FAIL patches "could not clone $module"; return; }
        for name in "${row[@]:2}"; do
            git -C "$clone" am --quiet --no-3way "$repo/patches/$module/$name" >/dev/null 2>&1 ||
                { report FAIL patches "$module: $name does not apply"; return; }
        done
        patched[$module]="$clone"
    done < <(pyrun -c 'import json, sys
for m in json.load(open(sys.argv[1], encoding="utf-8"))["modules"]:
    if m["patches"]:
        print("\t".join([m["name"], m["head"], *(p["name"] for p in m["patches"])]))' "$(native_path "$journal")")
    rehearsed=1
    guard="$(pin_guard "${patched[mod-playerbots]:-$modules/mod-playerbots}")"
    local missing
    missing="$(grep -oE '"missing": [0-9]+' <<<"$out" | grep -oE '[0-9]+$')"
    if [[ $guard == "pin guard OK" ]]; then
        report ok patches "${missing:-0} series entr$( ((${missing:-0} == 1)) && echo y || echo ies) the live checkouts lack apply in a rehearsal clone; $guard"
    else
        report FAIL patches "$guard after the series"
    fi
}

# test_files MODULE_DIR: the .cpp files in t/ that are called Test* or hold a TEST( line, one a line. The others there are
# helpers and tools.
test_files() {
    local file
    for file in "$1"/t/*.cpp; do
        [[ -e $file ]] || continue
        if [[ ${file##*/} == Test* ]] || grep -qE '^[[:space:]]*(TYPED_)?TEST(_F|_P)?[[:space:]]*\(' "$file"; then
            printf '%s\n' "$file"
        fi
    done
}

# unlisted_tests MODULE_DIR: the test files that add_executable(dungeon_clear_tests ...) in mod-dungeon-clear.cmake does
# not name, one a line. Such a file is never compiled, so its failure never shows. With no such list, all of them.
unlisted_tests() {
    local listed file
    listed="$(tr -d '\r' <"$1/mod-dungeon-clear.cmake" | sed 's/#.*//' |
        awk '/add_executable\(dungeon_clear_tests/{p=1} p{print} p && /\)/{exit}' | grep -oE '/t/[A-Za-z0-9_]+\.cpp')"
    while IFS= read -r file; do
        grep -Fxq "/t/${file##*/}" <<<"$listed" || printf 't/%s\n' "${file##*/}"
    done < <(test_files "$1")
}

# check_listeners: after the patches, on the modules they left in `modules_read` (--ci), or on the live install's as a
# release would leave them. Without that rehearsal, a module with a patch series counts as unread.
modules_read=() module_unread=0
check_listeners() {
    local leeroy="$repo/modules/mod-leeroy" module name out
    grep -rqs calendar_scripts_unsupported "$leeroy/src" || return 0  # no such guard, nothing to keep in step
    if ! ((ci)); then
        for module in "$live"/azerothcore-wotlk/modules/*/; do
            name="$(basename "$module")"
            [[ -d $module/src && $name != mod-leeroy ]] || continue
            if ((!rehearsed)) && compgen -G "$repo/patches/$name/*.patch" >/dev/null; then module_unread=1; continue; fi
            modules_read+=("${patched[$name]:-${module%/}}")
        done
        ((${#modules_read[@]})) || module_unread=1
    fi
    local -a paths=()
    for module in "$leeroy" "${modules_read[@]}"; do paths+=("$(native_path "$module")"); done
    if ! out="$(pyrun "$(native_path "$here/packet_listeners.py")" --leeroy "$(native_path "$leeroy")" "${paths[@]}")"; then
        report FAIL listeners "the modules' scripts could not be matched with the calendar's list (LeeroyRealmCalendar.cpp). The game server refuses every calendar command while one is unknown: read what it does with a packet before you add it"
        indent <<<"$out"
    elif ((module_unread)); then
        report skip listeners "not every module could be read; of the others, $out"
    else
        report ok listeners "$out"
    fi
}

check_patches_upstream() {
    local module url ref branch series clone n failed=0
    for module in mod-playerbots mod-dungeon-clear mod-individual-progression mod-ollama-chat; do
        local -a how=(--3way)
        branch=master
        series="$repo/patches/$module"
        compgen -G "$series/*.patch" >/dev/null || continue
        case "$module" in
            mod-playerbots) url="${VERIFY_UPSTREAM_PLAYERBOTS:-https://github.com/mod-playerbots/mod-playerbots.git}"
                ref="${VERIFY_UPSTREAM_PLAYERBOTS_REF:-}" ;;
            mod-dungeon-clear) url="${VERIFY_UPSTREAM_DUNGEON_CLEAR:-https://github.com/jrad7/mod-dungeon-clear.git}"
                ref="${VERIFY_UPSTREAM_DUNGEON_CLEAR_REF:-}" ;;
            mod-individual-progression) url="${VERIFY_UPSTREAM_INDIVIDUAL_PROGRESSION:-https://github.com/ZhengPeiRu21/mod-individual-progression.git}"
                ref="${VERIFY_UPSTREAM_INDIVIDUAL_PROGRESSION_REF:-}" ;;
            mod-ollama-chat) url="${VERIFY_UPSTREAM_OLLAMA_CHAT:-https://github.com/DustinHendrickson/mod-ollama-chat.git}"
                ref="$(sed -nE 's/^ *OLLAMA_SHA: ([0-9a-f]{40})$/\1/p' "$repo/.github/workflows/build.yml")"
                branch=main how+=(--keep-cr) ;;  # git am strips CRs, which breaks a patch to a CRLF file
        esac
        clone="$scratch/upstream/$module"
        if ! git clone --quiet --filter=blob:none --branch "$branch" "$url" "$clone" 2>/dev/null; then
            report skip patches "$module: upstream clone failed"
            module_unread=1
            continue
        fi
        if [[ -n $ref ]]; then
            # A pinned base (the live install's): a PR's series must apply to what ships. Drift against the upstream
            # tip is the nightly `patches` workflow's job.
            if ! git -C "$clone" checkout --quiet "$ref" 2>/dev/null; then
                report FAIL patches "$module: pinned upstream base $ref not found"
                failed=1 module_unread=1
                continue
            fi
            branch="base ${ref:0:8}"
        fi
        n="$(find "$series" -maxdepth 1 -name '*.patch' | wc -l | tr -d ' ')"
        if ! git -C "$clone" -c user.name=verify -c user.email=verify@example.invalid am --quiet "${how[@]}" "$series"/*.patch >"$scratch/am.log" 2>&1; then
            report FAIL patches "$module: the series ($n) no longer applies to upstream $branch"
            grep -E '^(error|Patch failed|CONFLICT)' "$scratch/am.log" | head -n 5 | indent
            failed=1 module_unread=1
            continue
        fi
        modules_read+=("$clone")
        if [[ $module == mod-playerbots ]]; then
            local guard
            guard="$(pin_guard "$clone")"
            if [[ $guard != "pin guard OK" ]]; then report FAIL patches "$module: $guard"; failed=1; continue; fi
            report ok patches "$module: $n patch(es) apply to upstream $branch; $guard"
        elif [[ $module == mod-dungeon-clear ]]; then
            local tests unlisted
            tests="$(test_files "$clone")"
            if [[ -z $tests ]]; then
                report FAIL patches "$module: no test file found in t/, so nothing shows that its tests are compiled"
                failed=1
                continue
            fi
            unlisted="$(unlisted_tests "$clone")"
            if [[ -n $unlisted ]]; then
                report FAIL patches "$module: $(wc -l <<<"$unlisted" | tr -d ' ') test file(s) not listed in dungeon_clear_tests (mod-dungeon-clear.cmake), so never compiled: $(paste -sd ' ' - <<<"$unlisted")"
                failed=1
                continue
            fi
            report ok patches "$module: $n patch(es) apply to upstream $branch; all $(wc -l <<<"$tests" | tr -d ' ') test files in t/ listed in dungeon_clear_tests"
        else
            report ok patches "$module: $n patch(es) apply to upstream $branch"
        fi
    done
    return "$failed"
}

check_contract() {
    if ! "$py" -c 'import pytest' >/dev/null 2>&1; then
        report skip contract "no pytest in $py"
        return
    fi
    # The wire tests by file, not `-k contract` (a substring match that also takes "contraction"
    # tests and misses the bridge's): bridge, protocol and wire test files, and any contract test
    # file or directory. Live tests stay out (pyproject's addopts also deselects their marker).
    local -a targets
    mapfile -t targets < <(cd "$repo/mind" && find tests -name 'test_*.py' \( -name '*bridge*' -o -name '*protocol*' \
        -o -name '*wire*' -o -path '*contract*' \) -not -name '*live*' -not -path '*contraction*' 2>/dev/null | LC_ALL=C sort)
    if ((${#targets[@]} == 0)); then
        report skip contract "no bridge, protocol, wire or contract test files in mind/tests"
        return
    fi
    local out rc
    out="$(cd "$repo/mind" && PYTHONDONTWRITEBYTECODE=1 pyrun -m pytest -q -p no:cacheprovider "${targets[@]}")"
    rc=$?
    if ((rc == 0)); then
        report ok contract "$(tail -n 1 <<<"$out") (${#targets[@]} wire/contract test file(s))"
    else
        report FAIL contract "$(tail -n 1 <<<"$out") (${#targets[@]} wire/contract test file(s))"
        grep -E '^(FAILED|ERROR) ' <<<"$out" | head -n 20 | indent
    fi
}

check_msvc() {
    local dojo
    dojo="$(matching "^modules/mod-dojo/src/.*$cxx")"
    [[ -n $dojo ]] && report skip msvc "mod-dojo is built only in the dojo's own core, not the live build"
    if [[ -z $leeroy_src ]]; then
        [[ -z $dojo ]] && report skip msvc "no mod-leeroy source left to compile"
        return
    fi
    if ((ci)); then report skip msvc "needs Windows and the live build tree"; return; fi
    local vcxproj="$live/build/modules/modules.vcxproj"
    if [[ ! -f $vcxproj ]]; then report skip msvc "no live build tree at $live/build"; return; fi
    [[ -n $(git status --porcelain --untracked-files=no -- modules/mod-leeroy) ]] &&
        report warn msvc "modules/mod-leeroy has uncommitted changes: the working copies are compiled"
    local -a files
    mapfile -t files <<<"$leeroy_src"
    local out rc
    out="$(pyrun "$(native_path "$here/msvc_syntax.py")" --vcxproj "$(native_path "$vcxproj")" \
        --live-module "$(native_path "$live/azerothcore-wotlk/modules/mod-leeroy")" \
        --module "$(native_path "$repo/modules/mod-leeroy")" --jobs "${VERIFY_JOBS:-4}" "${files[@]}" 2>&1)"
    rc=$?
    local tus
    tus="$(grep -cE '^(ok  |FAIL) msvc ' <<<"$out")"
    if ((rc == 0)); then
        report ok msvc "$tus translation unit(s) pass cl /Zs"
        grep -E '^note ' <<<"$out" | indent
    else
        report FAIL msvc "$(grep -c '^FAIL' <<<"$out") of $tus translation unit(s) fail cl /Zs"
        grep -vE '^ok  ' <<<"$out" | indent
    fi
}

check_migrate() {
    local out
    if ((ci)); then
        mkdir -p "$scratch/base"
        git archive "$base" mind | tar -x -C "$scratch/base" || { report FAIL migrate "could not extract $base's mind"; return; }
        if out="$(pyrun "$(native_path "$here/migrate_check.py")" fixture --base-mind "$(native_path "$scratch/base/mind")" \
                --mind "$(native_path "$repo/mind")" --scratch "$(native_path "$scratch")" 2>&1)"; then
            report ok migrate "$out"
        else
            report FAIL migrate "$out"
        fi
        return
    fi
    local db="${VERIFY_MIND_DB:-${LEEROY_MIND_DATA:-$live/mind-data}/mind.db}"
    if [[ ! -f $db ]]; then report skip migrate "no mind.db at $db"; return; fi
    if out="$(pyrun "$(native_path "$here/migrate_check.py")" live --source "$(native_path "$db")" \
            --mind "$(native_path "$repo/mind")" --scratch "$(native_path "$scratch")" 2>&1)"; then
        report ok migrate "$out"
    else
        report FAIL migrate "$out"
    fi
}

for check in "${selected[@]}"; do
    case "$check" in
        patches) if ((ci)); then check_patches_upstream; else check_patches_live; fi
            check_listeners ;;
        *) "check_$check" ;;
    esac
done

printf 'verify: %d ok, %d FAIL, %d warn, %d skip\n' "$oks" "$fails" "$warns" "$skips"
((fails == 0))
