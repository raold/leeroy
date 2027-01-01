#!/usr/bin/env bash
# Dump all four AzerothCore databases.
#
# Usage: ac-backup.sh [label]      e.g. ac-backup.sh pre_core_update
#   AC_KEEP=N      how many whole sets with this label to retain (default 5)
#   AC_MYSQLDUMP   the mysqldump to run (also used by the isolated self-test)
# Ends with an error, and prunes nothing, unless all four dumps are whole. Its last line names the set.

source "$(dirname "${BASH_SOURCE[0]}")/common.sh"

LABEL="${1:-manual}"
KEEP="${AC_KEEP:-5}"
[[ $KEEP =~ ^[1-9][0-9]*$ ]] || die "AC_KEEP must be a whole number from 1"
DUMP="${AC_MYSQLDUMP:-$MYSQL_DIR/mysqldump.exe}"
[ -x "$DUMP" ] || die "mysqldump not found at $DUMP (set MYSQL_DIR)"
DATABASES=(acore_auth acore_characters acore_world acore_playerbots)

# whole DIR DATABASE...: mysqldump writes its closing line last, so a dump without one was cut,
# whatever the exit code said.
whole() {
    local dir=$1 db last
    shift
    for db in "$@"; do
        last=$(tail -c 200 "$dir/$db.sql" 2>/dev/null | tail -n 1 | tr -d '\0') || return 1
        [[ $last == '-- Dump completed'* ]] || return 1
    done
}

# label NAME: the label of a set that this script made; fails for any other name.
label() {
    [[ $1 =~ ^(.+)_[0-9]{8}_[0-9]{6}$ ]] && printf '%s' "${BASH_REMATCH[1]}"
}

# What db_backup/ holds, for each label. Nobody else deletes the sets of a label that is not used any more.
list() {
    local listed bytes path name others=0 others_bytes=0 all=0
    local -A sets=() size=()
    listed=$(du -sb "$AC_BACKUP"/* 2>/dev/null) || warn "not everything in $AC_BACKUP could be measured"
    while IFS=$'\t' read -r bytes path; do
        [ -n "$path" ] || continue
        all=$((all + bytes))
        if [ -d "$path" ] && name=$(label "$(basename "$path")"); then
            sets[$name]=$((${sets[$name]:-0} + 1))
            size[$name]=$((${size[$name]:-0} + bytes))
        else
            others=$((others + 1))
            others_bytes=$((others_bytes + bytes))
        fi
    done <<< "$listed"
    log "in $AC_BACKUP now"
    while IFS= read -r name; do
        [ -z "$name" ] || printf '    %-20s %s MB in %s set(s)\n' "$name" $((${size[$name]} / 1048576)) "${sets[$name]}"
    done < <(printf '%s\n' "${!sets[@]}" | sort)
    printf '    %-20s %s MB in %s, which this script never deletes\n' 'other names' $((others_bytes / 1048576)) "$others"
    printf '    %-20s %s MB\n' all $((all / 1048576))
}

trap ac_drop_cnf EXIT
trap 'warn "interrupted: this set is not whole, and nothing was pruned"; exit 130' INT TERM HUP
ac_mysql_cnf WorldDatabaseInfo || die "cannot write a private option file for mysqldump"

OUT="$AC_BACKUP/${LABEL}_$(date +%Y%m%d_%H%M%S)"
mkdir -p "$OUT"
log "backing up to $OUT"

cut=()
for db in "${DATABASES[@]}"; do
    if "$DUMP" --defaults-extra-file="$AC_CNF" \
            --single-transaction --routines --triggers --events \
            --default-character-set=utf8mb4 "$db" > "$OUT/$db.sql" 2>"$OUT/$db.err" && whole "$OUT" "$db"; then
        rm -f "$OUT/$db.err"
        printf '    %-20s %s MB\n' "$db" "$(du -m "$OUT/$db.sql" | cut -f1)"
    else
        warn "$db is not whole: $(tail -n 1 "$OUT/$db.err" | grep . || echo 'its closing line is missing')"
        cut+=("$db")
    fi
done
ac_drop_cnf
[ ${#cut[@]} -eq 0 ] || die "not whole: ${cut[*]}. Nothing was pruned; the cut set stays in $OUT"
trap - INT TERM HUP

# Prune ONLY sets this script created. db_backup/ also holds hand-made backups
# and a raw datadir copy; those are not ours to delete. Our sets are always
# "<label>_<YYYYmmdd>_<HHMMSS>" -- anything else is left alone. Each label has a $KEEP
# of its own, so that backups for one purpose never push out those for another. A cut set
# does not count towards it; it goes once it is older than the last whole set kept.
log "pruning the sets called $LABEL to their newest $KEEP whole ones"
kept=0
# shellcheck disable=SC2010  # the names grep matches are ones this script generated
ls -1dt "$AC_BACKUP"/*/ 2>/dev/null \
  | grep -E '_[0-9]{8}_[0-9]{6}/$' \
  | while read -r old; do
        [ "$(label "$(basename "$old")")" = "$LABEL" ] || continue
        if [ "$kept" -lt "$KEEP" ]; then
            if whole "$old" "${DATABASES[@]}"; then kept=$((kept + 1)); fi
            continue
        fi
        log "  removing $(basename "$old")"
        rm -rf "$old"
    done

list
log "done: $OUT"
