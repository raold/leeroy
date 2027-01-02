#!/usr/bin/env python3
"""Compare the modules' server scripts that see sent packets with the list mod-leeroy's calendar accepts.

Before it writes to the calendar, mod-leeroy checks at run time who listens to sent packets, and refuses the command
when it does not know one of them by name (CalendarPacketHooksSupported in Lib/LeeroyRealmCalendar.cpp). So a module
update that brings such a script turns the guild's calendar off without an error anywhere. This reads the sources of
the modules given and says it before the build.

    packet_listeners.py --leeroy MOD_LEEROY_DIR MODULE_DIR...

Reads each module's src/, as the server's build does. A ServerScript without a hook list gets every hook from the core,
so it counts as one that listens and as one that can hold packets back. A script it cannot read counts as a finding.
Prints one line per finding and exits 1 when there is any; standard library only.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path
from typing import NamedTuple

SENT, CAN_SEND = "SERVERHOOK_ON_PACKET_SENT", "SERVERHOOK_CAN_PACKET_SEND"
LIST = "src/Lib/LeeroyRealmCalendar.cpp"
LIMIT = "src/Lib/LeeroyRealmCalendar.h"
SOURCES = {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".inl", ".ipp"}
# Raw strings, strings, characters and comments, whichever starts first.
LITERAL = re.compile(r'R"([^()\\ \t\n]{0,16})\(.*?\)\1"|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|//[^\n]*|/\*.*?\*/', re.S)
CALL = re.compile(r"(?<![\w~])ServerScript\s*\(")
CLASS = re.compile(r"\b(?:class|struct)\s+[^;{}():]*?(\w+)\s*(?:\bfinal\s*)?:(?!:)[^;{}()]*\bServerScript\b[^;{}()]*\{")
NAME = re.compile(r'\s*"([^"\\\n]+)"\s*(?:,(.*))?\Z', re.S)
EMPTY = re.compile(r"\s*(?:std::vector\s*<\s*\w+\s*>\s*)?(?:\{\s*\}|\(\s*\))\s*\Z")


class Script(NamedTuple):
    place: str
    name: str | None  # None: this cannot tell what the script is called or listens to
    hooks: frozenset[str]


def without_comments(text: str) -> str:
    """The text with comments blanked, strings and line numbers kept."""
    def keep(match: re.Match) -> str:
        found = match.group()
        return re.sub(r"[^\n]", " ", found) if found.startswith(("//", "/*")) else found
    return LITERAL.sub(keep, text)


def arguments(text: str, start: int) -> str | None:
    """What stands between the parenthesis that opens before `start` and the one that closes it."""
    depth, i = 1, start
    while i < len(text):
        literal = LITERAL.match(text, i)
        if literal:
            i = literal.end()
            continue
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        if depth == 0:
            return text[start:i]
        i += 1
    return None


def scripts(module: Path) -> list[Script]:
    found: list[Script] = []
    classes: list[tuple[str, str]] = []
    everything = ""
    for path in sorted((module / "src").rglob("*")):
        if path.suffix.lower() not in SOURCES or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if "ServerScript" not in text:
            continue
        text = without_comments(text)
        code = LITERAL.sub(lambda match: re.sub(r"[^\n]", " ", match.group()), text)  # the same places, strings blanked

        def place(at: int) -> str:
            return f"{module.name}/{path.relative_to(module).as_posix()}:{text.count(chr(10), 0, at) + 1}"
        classes += [(match.group(1), place(match.start())) for match in CLASS.finditer(code)]
        everything += code + "\n;"
        for match in CALL.finditer(code):
            named = NAME.match(arguments(text, match.end()) or "")
            name, rest = named.groups() if named else (None, None)
            hooks = frozenset(re.findall(r"\bSERVERHOOK_\w+", rest or ""))
            if name and not hooks:
                if rest is None or EMPTY.match(rest):
                    hooks = frozenset((SENT, CAN_SEND))
                else:
                    name = None
            found.append(Script(place(match.start()), name, hooks))
    for name, place_ in classes:  # its constructor may stand in another file
        if not re.search(rf"\b{name}\s*\([^;{{}}]*\)[^;{{}}]*:[^;{{}}]*(?<![\w~])ServerScript\s*\(", everything):
            found.append(Script(place_, None, frozenset()))
    return found


def known(leeroy: Path) -> tuple[set[str], int] | None:
    """The names the calendar accepts and how many at most, or None when they are not where they were."""
    try:
        names = re.search(r"\bsupported\s*=\s*\{([^{}]*)\}", without_comments((leeroy / LIST).read_text(encoding="utf-8")))
        limit = re.search(r"\bkCalendarPacketProviders\s*=\s*(\d+)\s*;",
                          without_comments((leeroy / LIMIT).read_text(encoding="utf-8")))
    except OSError:
        return None
    found = set(re.findall(r'"([^"]+)"', names.group(1))) if names else set()
    return (found, int(limit.group(1))) if found and limit else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--leeroy", type=Path, required=True, help="mod-leeroy's folder, whose list counts")
    parser.add_argument("modules", type=Path, nargs="*")
    args = parser.parse_args()
    accepted = known(args.leeroy)
    if accepted is None:
        print(f"cannot read the calendar's list in mod-leeroy/{LIST} and its limit in {LIMIT}")
        return 1
    names, limit = accepted
    bad: list[str] = []
    listening: list[str] = []
    for script in (script for module in args.modules for script in scripts(module)):
        if script.name is None:
            bad.append(f"{script.place}: cannot tell this ServerScript's name or hooks")
            continue
        if SENT in script.hooks:
            listening.append(script.name)
            if script.name not in names:
                bad.append(f"{script.place}: {script.name} listens to sent packets and is not in the calendar's list")
        if CAN_SEND in script.hooks:
            bad.append(f"{script.place}: {script.name} can hold packets back, which the calendar accepts from no script")
    bad += [f"{name} is registered {n} times, which the calendar refuses" for name, n in Counter(listening).items() if n > 1]
    if len(listening) > limit:
        bad.append(f"{len(listening)} scripts listen to sent packets, the limit is {limit}")
    for line in bad:
        print(line)
    if not bad:
        print(f"{len(listening)} scripts listen to sent packets, all in the calendar's list")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
