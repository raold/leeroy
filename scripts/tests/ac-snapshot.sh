#!/usr/bin/env bash
# Synthetic install tree, configs and module repos only; never touches the installed server.
set -euo pipefail
scripts=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
temp_root=$(cd "${TMPDIR:-/tmp}" && pwd -P)
scratch=$(mktemp -d "$temp_root/leeroy-snapshot.XXXXXX")
case "$scratch" in "$temp_root"/leeroy-snapshot.*) ;; *) exit 1 ;; esac
trap 'rm -rf -- "$scratch"' EXIT

export AC_ROOT="$scratch/install"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null
conf="$AC_ROOT/build/bin/RelWithDebInfo/configs"
modconf="$conf/modules"
mkdir -p "$modconf"
git init -q "$AC_ROOT"

for m in mod-playerbots mod-ollama-chat mod-dungeon-clear mod-individual-progression; do
    r="$AC_ROOT/azerothcore-wotlk/modules/$m"
    mkdir -p "$r"
    git -C "$r" init -q -b main
    git -C "$r" config user.email t@example.invalid
    git -C "$r" config user.name t
    echo base > "$r/f"
    git -C "$r" add f
    git -C "$r" commit -q -m base
    git -C "$r" branch up
    git -C "$r" branch -q --set-upstream-to=up main
    echo local > "$r/f"
    git -C "$r" commit -q -am local
done

: > "$conf/worldserver.conf.dist"
: > "$modconf/mod_ollama_chat.conf.dist"
printf '%s\n' \
    'A.Url = "http://10.1.2.3:11434"' \
    'B.Url = "http://172.16.0.9/x" # also 172.31.255.254' \
    'C.Url = "http://192.168.1.50:80/v1"' \
    'D.Url = "http://100.64.0.1:1 http://100.127.255.255:2"' \
    'E.Url = "http://169.254.10.20"' \
    '# comment about 10.0.0.1, then 192.168.0.2.' \
    'F.List = 10.0.0.1,10.0.0.2' \
    > "$conf/worldserver.conf"
keep=(
    'G.Bind = 0.0.0.0'
    'H.Bind = 127.0.0.1'
    'I.Version = 10.2.3'
    'J.Public = 8.8.8.8'
    'K.Edge = 172.15.0.1 172.32.0.1 100.63.0.1 100.128.0.1 192.169.0.1 11.0.0.1'
    'L.Long = 1.10.0.0.5 10.0.0.1.5 256.1.1.1 10.256.0.1'
    'M.Password = "hunter2hunter2"'
)
printf '%s\n' "${keep[@]}" > "$modconf/mod_ollama_chat.conf"

run() { AC_SNAPSHOT_OUT="$AC_ROOT" bash "$scripts/ac-snapshot.sh" 2>&1; }
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

out=$(run) || { printf '%s\n' "$out" >&2; fail "snapshot refused clean synthetic configs"; }

masked="$AC_ROOT/config/worldserver.conf"
expected=(
    'A.Url = "http://<lan-address>:11434"'
    'B.Url = "http://<lan-address>/x" # also <lan-address>'
    'C.Url = "http://<lan-address>:80/v1"'
    'D.Url = "http://<lan-address>:1 http://<lan-address>:2"'
    'E.Url = "http://<lan-address>"'
    '# comment about <lan-address>, then <lan-address>.'
    'F.List = <lan-address>,<lan-address>'
)
[ "$(cat "$masked")" = "$(printf '%s\n' "${expected[@]}")" ] || { cat "$masked" >&2; fail "private addresses not masked as expected"; }

# Everything else is byte-identical, apart from the secret mask.
want=("${keep[@]:0:6}" 'M.Password = "<redacted>"')
[ "$(cat "$AC_ROOT/config/modules/mod_ollama_chat.conf")" = "$(printf '%s\n' "${want[@]}")" ] || fail "non-private values changed"

# A snapshot replaces only the exported series: the notes and tests kept beside it stay byte for byte, and a patch
# the module no longer carries goes.
pb="$AC_ROOT/patches/mod-playerbots"
mkdir -p "$pb/tests/sub"
printf 'add_executable(t t.cpp)\n' > "$pb/tests/CMakeLists.txt"
printf 'int main() { return 0; }\n' > "$pb/tests/sub/TestNote.cpp"
printf '# Notes\n' > "$pb/NOTES.md"
printf 'stale\n' > "$pb/0099-stale.patch"
kept=$(cd "$pb" && find . -type f ! -name '*.patch' | sort | xargs sha256sum)
out=$(run) || { printf '%s\n' "$out" >&2; fail "snapshot refused a patches/ folder with notes and tests"; }
[ "$(cd "$pb" && find . -type f ! -name '*.patch' | sort | xargs sha256sum)" = "$kept" ] \
    || fail "the notes and tests beside the patches were not kept"
[ ! -e "$pb/0099-stale.patch" ] || fail "a stale patch survived the snapshot"
[ "$(cd "$pb" && ls -- *.patch)" = "0001-local.patch" ] || fail "the series is not the module's local commits"

# A patch names the versions it changes in full: CI's clones of upstream hold no file contents, and git can fetch a
# version it lacks only by its full name (`git am --3way`, on an upstream that already has the change).
for m in mod-playerbots mod-ollama-chat mod-dungeon-clear mod-individual-progression; do
    names=$(git -C "$AC_ROOT/azerothcore-wotlk/modules/$m" rev-parse up:f main:f | paste -sd ' ' | sed 's/ /../')
    grep -q "^index $names 100644\$" "$AC_ROOT/patches/$m/0001-local.patch" || fail "$m: a short name in an index line"
done

# A private address in patches/ makes the check fail, naming the file but not the address.
r="$AC_ROOT/azerothcore-wotlk/modules/mod-playerbots"
echo 'host = 192.168.77.88' > "$r/f"
git -C "$r" commit -q -am planted
if out=$(run); then fail "leak check passed with a private address in patches/"; fi
grep -q 'patches/mod-playerbots' <<< "$out" || fail "leak check did not name the patch file"
if grep -q '192.168.77.88' <<< "$out"; then fail "leak check printed the address"; fi

echo "ac-snapshot tests passed"
