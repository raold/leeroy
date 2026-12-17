#!/usr/bin/env bash
# Module preflight of ac-build.sh on synthetic module trees; no build, no live install.
set -euo pipefail
scripts=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
fail=0

mkmod() { # name file-content
    mkdir -p "$tmp/azerothcore-wotlk/modules/$1/src"
    printf '%s\n' "$2" > "$tmp/azerothcore-wotlk/modules/$1/src/loader.cpp"
}
run() { AC_ROOT="$tmp" bash "$scripts/ac-build.sh" --preflight 2>&1; }

for loc in C en_US.UTF-8; do
    if [ "$loc" != C ] && ! locale -a 2>/dev/null | grep -qix "${loc/UTF-8/utf8}\|$loc"; then
        echo "skip: locale $loc not installed"; continue
    fi
    export LC_ALL=$loc
    rm -rf "$tmp/azerothcore-wotlk"

    mkmod mod-foo 'void AddSC_Foo() {}
void Addmod_fooScripts() {}
void AddSC_ZedBotScripts() {}
void AddSC_TempestKeepBotScripts() {}'
    if out=$(run); then echo "ok: $loc many symbols pass"
    else echo "FAIL: $loc many symbols: $out"; fail=1; fi

    mkmod mod-bar-master 'void Addmod_bar_masterScripts_x() {}
void AddSC_BarScripts() {}
void Addmod_barScripts() {}'
    if out=$(run); then echo "FAIL: $loc mod-bar-master passed"; fail=1
    elif grep -q 'mod-bar-master: defines .* but loader will call Addmod_bar_masterScripts' <<<"$out"; then
        echo "ok: $loc mod-bar-master fails"
    else echo "FAIL: $loc wrong failure output: $out"; fail=1; fi
done
exit "$fail"
