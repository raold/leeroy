#!/usr/bin/env bash
# A scratch install and a stand-in for mysqldump only; never a real database or db_backup/.
set -euo pipefail
scripts=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
temp_root=$(cd "${TMPDIR:-/tmp}" && pwd -P)
scratch=$(mktemp -d "$temp_root/leeroy-backup.XXXXXX")
case "$scratch" in "$temp_root"/leeroy-backup.*) ;; *) exit 1 ;; esac
trap 'rm -rf -- "$scratch"' EXIT

# MYSQL_DIR names no folder, so nothing here can reach the installed mysqldump.
export AC_ROOT="$scratch/install with spaces" MYSQL_DIR="$scratch/none" AC_MYSQLDUMP="$scratch/mysqldump"
export TMPDIR="$scratch/tmp" HOW="$scratch/how" CALLS="$scratch/calls" SEEN="$scratch/seen"
unset AC_KEEP
sets="$AC_ROOT/db_backup" conf="$AC_ROOT/build/bin/RelWithDebInfo/configs/worldserver.conf"
mkdir -p "$TMPDIR" "$HOW" "$sets" "$(dirname "$conf")"

# Notes its arguments and what its option file holds, then ends as $HOW/<database> says.
cat > "$AC_MYSQLDUMP" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >> "$CALLS"
option() { # the value of $1 in $cnf, as MySQL's my_default.cc reads a line
    local line c quote='' escape='' text='' i
    line=$(grep "^$1=" "$cnf" | tail -n 1)
    for ((i = 0; i < ${#line}; i++)); do
        c=${line:i:1}
        if [[ $c == [\'\"] && -z $escape ]]; then
            if [ -z "$quote" ]; then quote=$c; elif [ "$quote" = "$c" ]; then quote=''; fi
        fi
        if [ -z "$quote" ] && [ "$c" = '#' ]; then break; fi # a comment
        if [ -n "$quote" ] && [ "$c" = '\' ] && [ -z "$escape" ]; then escape=1; else escape=''; fi
        text+=$c
    done
    text=${text#*=}
    text=${text#"${text%%[![:space:]]*}"}
    text=${text%"${text##*[![:space:]]}"}
    if [[ ${#text} -ge 2 && ${text:0:1} == [\'\"] && ${text: -1} == "${text:0:1}" ]]; then text=${text:1:${#text}-2}; fi
    line=''
    for ((i = 0; i < ${#text}; i++)); do
        c=${text:i:1}
        if [ "$c" = '\' ] && ((i + 1 < ${#text})); then
            i=$((i + 1))
            c=${text:i:1}
            case "$c" in n) c=$'\n' ;; t) c=$'\t' ;; r) c=$'\r' ;; b) c=$'\b' ;; s) c=' ' ;; [\'\"\\]) ;; *) c="\\$c" ;; esac
        fi
        line+=$c
    done
    printf '%s' "$line"
}
case "$1" in # MySQL takes it only as the first argument
    --defaults-extra-file=*)
        cnf=${1#*=}
        if command -v cygpath >/dev/null 2>&1; then who=$(icacls "$cnf" | grep -c ':(')
        else who=$(stat -c %a "$(dirname "$cnf")"); fi
        printf '%s\n' "$cnf" "$who" "$(option host);$(option port);$(option user);$(option password)" > "$SEEN" ;;
esac
db=${!#} how=whole
if [ -e "$HOW/$db" ]; then how=$(cat "$HOW/$db"); fi
printf -- '-- MySQL dump 10.13\nINSERT INTO `t` VALUES (1);\n'
case "$how" in
    whole) printf -- '\n-- Dump completed on 2026-12-31 12:00:00\n' ;;
    cut) printf 'INSERT INTO `t` VAL' ;; # and ends with 0
    fails) printf 'mysqldump: Error 2013: Lost connection\n' >&2; exit 3 ;;
    *) kill -s "$how" "$PPID"; exit 1 ;; # Ctrl+C reaches both
esac
EOF
chmod +x "$AC_MYSQLDUMP"

checks=0 failed=0
check() { # check WHAT COMMAND...
    local what=$1
    shift
    checks=$((checks + 1))
    if ! "$@"; then printf 'FAIL: %s\n' "$what" >&2; failed=$((failed + 1)); fi
}
is() { [ "$1" = "$2" ] || { printf '  %q\n  is not %q\n' "$1" "$2" >&2; return 1; }; }
absent() { ! grep -rqF -- "$@"; }
says() { grep -qF -- "$1" <<< "$out"; }
mute() { ! says "$1"; }
password() { printf '# the server'\''s own file\nWorldDatabaseInfo     = "127.0.0.1;3306;acore;%s;acore_world"%s\n' "$1" "${2:-}" > "$conf"; }
fresh() { rm -rf -- "$sets" "${HOW:?}"; mkdir -p "$sets" "$HOW"; }
run() { # run LABEL: the output in $out, the exit code in $rc
    : > "$CALLS"
    : > "$SEEN"
    before=" $(ls "$sets" | tr '\n' ' ')"
    rc=0
    out=$(bash "$scripts/ac-backup.sh" "$@" 2>&1) || rc=$?
}
made() { # made NAME DAYS_OLD [cut]: a set from before
    local db
    mkdir -p "$sets/$1"
    for db in acore_auth acore_characters acore_world acore_playerbots; do
        printf -- 'INSERT INTO `t` VALUES (1);\n-- Dump completed on 2026-01-01 12:00:00\n' > "$sets/$1/$db.sql"
    done
    if [ "${3:-}" = cut ]; then printf 'INSERT INTO `t` VAL' > "$sets/$1/acore_world.sql"; fi
    touch -d "$2 days ago" "$sets/$1"
}
old() { # the names in db_backup that were there before this run
    local path names=''
    for path in "$sets"/*; do
        case "$before" in *" ${path##*/} "*) names+=" ${path##*/}" ;; esac
    done
    printf '%s' "${names# }"
}
new() { # how many sets this run has made
    local path n=0
    for path in "$sets"/*; do
        case "$before" in *" ${path##*/} "*) ;; *) if [ -e "$path" ]; then n=$((n + 1)); fi ;; esac
    done
    printf '%s' "$n"
}
line() { grep -qE "^ +$1$" <<< "$out"; }

# --- the password ---------------------------------------------------------------------------
for secret in plain 'ha#sh' "sin'gle" 'dou"ble' 'mi"x#ed' 'two  spaces ' 'back\slash\\n' 'eq="ual= "' ' `$HOME` $(x) %PATH% !' '\'; do
    fresh
    password "$secret"
    run new
    check "a whole backup with the password <$secret>" is "$rc" 0
    check "mysqldump reads the password <$secret>" is "$(sed -n 3p "$SEEN")" "127.0.0.1;3306;acore;$secret"
    check "no -p on a command line for <$secret>" absent ' -p' "$CALLS"
    if [ ${#secret} -gt 1 ]; then
        check "no command line, dump or message holds <$secret>" absent "$secret" "$CALLS" "$sets"
        check "the script does not print <$secret>" mute "$secret"
    fi
done
fresh
password crlf $'\r'
run new
check 'a worldserver.conf with Windows line ends' is "$(sed -n 3p "$SEEN")" '127.0.0.1;3306;acore;crlf'
cnf=$(sed -n 1p "$SEEN")
check 'the option file is outside db_backup' [ -n "$cnf" ]
case "$cnf" in *db_backup*) check 'the option file is outside db_backup' false ;; esac
if command -v cygpath >/dev/null 2>&1; then
    check 'the option file has one entry in its access list' is "$(sed -n 2p "$SEEN")" 1
    mkdir "$scratch/stubs"
    printf '#!/usr/bin/env bash\nexit 5\n' > "$scratch/stubs/icacls"
    chmod +x "$scratch/stubs/icacls"
    fresh
    PATH="$scratch/stubs:$PATH" run new
    check 'no dump when the option file cannot be closed to others' is "$rc $(wc -c < "$CALLS") $(new)" '1 0 0'
    check 'and it says why' says 'icacls could not close'
else
    check 'only this user can open the option file'\''s folder' is "$(sed -n 2p "$SEEN")" 700
fi
fresh
TMPDIR="$scratch/none" run new
check 'no dump without a place for the option file' is "$rc $(wc -c < "$CALLS") $(new)" '1 0 0'

# --- the option file is gone after every end ------------------------------------------------
password 'kept#secret'
gone() { [ -z "$(ls -A "$TMPDIR")" ]; }
for how in whole cut fails INT TERM HUP; do
    fresh
    made new_20260101_010101 9
    printf '%s' "$how" > "$HOW/acore_characters"
    AC_KEEP=1 run new
    check "after '$how' no option file is left" gone
    check "after '$how' an option file was used" [ -s "$SEEN" ]
    if [ "$how" = whole ]; then
        check 'a whole backup ends well' is "$rc" 0
        check 'and prunes' is "$(old)" ''
        check 'and says where it is' says 'done: '
    else
        check "'$how' ends with an error" [ "$rc" -ne 0 ]
        check "'$how' prunes nothing" is "$(old)" new_20260101_010101
        check "'$how' does not say done" mute 'done: '
    fi
    case "$how" in
        cut|fails)
            check "'$how' names the database" says acore_characters
            check "'$how' leaves its .err, which the off-machine backup refuses" [ -e "$(printf '%s' "$sets"/new_*/acore_characters.err)" ]
            check "'$how' still dumps the others" is "$(wc -l < "$CALLS" | tr -d ' ')" 4 ;;
        INT|TERM|HUP) check "'$how' dumps nothing more" is "$(wc -l < "$CALLS" | tr -d ' ')" 2 ;;
    esac
done

# --- the prune ------------------------------------------------------------------------------
fresh
for n in 1 2 3 4 5 6; do made "new_2026010${n}_010101" $((20 - n)); done
hand='2026-09-07_1326 keep_20260101_010101-keep move-20260101_010101 mysql84_datadir_raw_2026-09-02_0400 pre-20260101T010101'
for name in $hand; do made "$name" 90; done
printf 'x\n' > "$sets/file_20260101_010101"
run new
check 'five sets are kept' is "$rc $(old)" "0 2026-09-07_1326 file_20260101_010101 keep_20260101_010101-keep move-20260101_010101 mysql84_datadir_raw_2026-09-02_0400 new_20260103_010101 new_20260104_010101 new_20260105_010101 new_20260106_010101 pre-20260101T010101"
check 'with the new one' is "$(new)" 1

fresh
made new_20260101_010101 9
made new_20260102_010101 8 cut
made new_20260103_010101 7
made new_20260104_010101 6 cut
made new_20260105_010101 5 cut
AC_KEEP=2 run new
check 'cut sets do not count' is "$rc $(old)" '0 new_20260103_010101 new_20260104_010101 new_20260105_010101'

# Each label has a number of its own: a release that is tried again and again pushes out nothing but its own sets.
fresh
for n in 1 2 3 4 5 6; do made "a_2026010${n}_010101" $((40 - n)); done
made a_20260107_010101 50 cut
made n.w_20260101_010101 50
made new_20260101_010101 45
made new_20260102_010101 44
made new_too_20260101_010101 50
made pre_new_20260101_010101 50
AC_KEEP=1 run new
check 'the sets of other labels stay' is "$rc $(old) $(new)" '0 a_20260101_010101 a_20260102_010101 a_20260103_010101 a_20260104_010101 a_20260105_010101 a_20260106_010101 a_20260107_010101 n.w_20260101_010101 new_too_20260101_010101 pre_new_20260101_010101 1'
AC_KEEP=2 run 'n.w'
check 'a label is no pattern' is "$rc $(old) $(new)" "0 ${before:1:-1} 1"
fresh
made manual_20260101_010101 9
made new_20260101_010101 9
AC_KEEP=1 run
check 'without a label it is manual' is "$rc $(old) $(new)" '0 new_20260101_010101 1'
check 'and its name says so' says '/manual_'

# --- what is there at the end ---------------------------------------------------------------
fresh
made new_20260101_010101 9
made a_b_20260101_010101 9
made a_b_20260102_010101 8 cut
made a_b_20260101_010101-keep 9
mkdir "$sets/raw"
head -c 3145728 /dev/zero > "$sets/a_b_20260101_010101/more.sql"
head -c 1048576 /dev/zero > "$sets/a_b_20260102_010101/more.sql"
head -c 2097152 /dev/zero > "$sets/raw/ibdata1"
run new
check 'each label has a line' line 'a_b +4 MB in 2 set\(s\)'
check 'with the new set' line 'new +0 MB in 2 set\(s\)'
check 'what has another name is never deleted here' line 'other names +2 MB in 2, which this script never deletes'
check 'and all together' line 'all +6 MB'
check 'the release reads the set from the last line' is "$(tail -n 1 <<< "$out" | grep -c "done: $sets/new_")" 1
mkdir "$scratch/no-du"
printf '#!/usr/bin/env bash\nexit 1\n' > "$scratch/no-du/du"
chmod +x "$scratch/no-du/du"
fresh # the set of the run before may be of the same second, and so have the same name
PATH="$scratch/no-du:$PATH" run new
check 'sizes that cannot be read are no failure' is "$rc $(new)" '0 1'
check 'and it says so' says 'not everything in'

for keep in 0 -1 x ''; do
    fresh
    made new_20260101_010101 9
    AC_KEEP=$keep run new
    if [ -n "$keep" ]; then check "AC_KEEP=$keep is refused before anything" is "$rc $(old) $(new)" '1 new_20260101_010101 0'
    else check 'an empty AC_KEEP is the default' is "$rc $(old) $(new)" '0 new_20260101_010101 1'; fi
done

[ "$failed" -eq 0 ] || { printf '%s of %s backup checks failed\n' "$failed" "$checks" >&2; exit 1; }
printf 'ok: %s backup checks\n' "$checks"
