"""Made-up installers that say what the three real ones say, word for word where the release reads it, and keep their
world in world.json beside them. As the real ones they write a note before they ask MySQL."""
from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
from unittest import mock

COMMON = '''import json, sys
from pathlib import Path
file = Path(__file__).with_name("world.json")
world = json.loads(file.read_text())
def leave(code=0, why=""):
    file.write_text(json.dumps(world))
    if why:
        print(why, file=sys.stderr)
    sys.exit(code)
args = sys.argv[1:]
go, back = "--go" in args, "--rollback" in args
world["history"].append(" ".join(a for a in args if not a.endswith(".sql")))
def write(name):
    if "--sql-out" in args:
        Path(args[args.index("--sql-out") + 1]).write_bytes(world["sql"][name].encode())
        leave()
def free():
    if world["online"]:
        leave(1, "refusing: the owner is online; nothing was changed")
'''
PACKAGE = COMMON + '''note = world["pending"]
way_on = f"the install of {note and note['slug']} was cut short; re-run `{note and note['slug']} --go` first"
if args == ["--status"]:
    rows = {"creature": {str(n): dict(owners=[slug]) for n, slug in enumerate(world["in"])}}
    files = {f"{slug}-{n}": dict(owners=[slug, *world["shared"]][:1 + (n < len(world["shared"]))])
             for slug in world["in"] for n in range(world["copied"].get(slug, 0))}
    print(json.dumps(dict(rows=rows, files=files, pending=note)) if not world["mute"] else "no ledger")
    leave()
if args[0] == "--clear-pending":
    print(f"pending: {note}")
    if world["live"]:
        leave(1, f"refusing: the pending note's rows are live: creature [7]; {way_on}")
    if go and note:
        world["pending"] = None
        print("cleared")
    leave()
slug = args[0]
write(slug)
staged, copied = world["files"].get(slug, 0), world["copied"].get(slug, 0)
if back:
    if note:
        leave(1, f"refusing: unsettled pending note: {way_on}")
    users = [user for user, needs in world["needs"].items() if slug in needs and user in world["in"]]
    shared, changed = min(len(world["shared"]), copied), world["changed"] if copied else 0
    print(f"{slug}: would delete rows {{creature: 1 [7]}}")
    print(f"  kept: {world['kept'] or 'none'}")
    print(f"  files: delete {copied - shared - changed}, keep {shared + changed} (shared or changed)")
    if users:
        print(f"  REFUSED with --go: {', '.join(users)} needs it; roll that back first")
    if go:
        if users:
            leave(1, f"refusing: {', '.join(users)} needs it; roll that back first. Nothing was changed")
        free()
        if not world["stuck"]:
            world["in"].remove(slug)
            world["copied"].pop(slug, None)
        print("rolled back; restart the worldserver")
    leave()
problems = [f"needs {other} installed first" for other in world["needs"].get(slug, []) if other not in world["in"]]
problems += world["problems"].get(slug, [])
if note and note["slug"] != slug:
    problems.append(f"unsettled pending note for {note['slug']}: {way_on}")
if staged:
    print(f"server data: {staged} staged files -> D: {{'new': {staged - copied}, 'shared': 0, 'ours': {copied}, "
          "'identical': 0, 'CONFLICT': 0}")
else:
    print("server data: none staged yet (S)")
print(f"CONFLICT {world['conflicts']}")
new = int(slug not in world["in"])
if not go:
    print(f"problems: {problems or 'none'}")
    print(f"\\ndry run: would back up creature, copy {staged - copied} files, then run {new} statements in one "
          "transaction:")
    leave()
if problems:
    leave(1, "refusing, nothing was changed:\\n  " + "\\n  ".join(problems))
free()
world["pending"] = dict(slug=slug, ts="now", rows=dict(creature=["7"]))
if world["fails"] == slug:
    leave(1, "mysql.exe failed: a deadlock")
if world["cut"] == slug:
    world["live"], world["cut"] = True, ""
    leave(1)
world["pending"], world["live"] = None, False
if not world["lazy"]:
    world["in"] = sorted({*world["in"], slug})
if world["halfway"] == slug:  # the rows are in and told, and a file can't be copied
    world["copied"][slug], world["halfway"] = staged - 1, ""
    leave(1, "copy of 1 did not verify; stopped (ledger holds what is done)")
world["copied"][slug] = staged
leave()
'''
SCALE = COMMON + '''scale = args[args.index("--revise-scale") + 1] if "--revise-scale" in args else ""
if "--clear-pending" in args:
    print("pending note: 0 ids live (go into the ledger), 0 not live")
    note = world["scale note"]
    print("revise note: " + ("a cut-short revise to 0.22 is unsettled" if note == "waiting" else
                             "a cut-short revise read back applied" if note else "none"))
    if go and note:
        world["scale"], world["scale note"] = None if note == "waiting" else "0.22", None
    print("nothing to clear" if note != "waiting" else "dropped the cut-short revise's record; none of it was live")
    leave()
write("spells")
if not scale:
    leave(1, "the whole spell layer would go")
now = world["scale"]
if world["scale note"] and go:
    leave(1, "refusing to revise: a cut-short revise to 0.22 is unsettled; nothing changed")
if world["scale note"]:
    print("revise: a cut-short revise to 0.22 is unsettled; --revise-scale --go will refuse")
if back and not now:
    print("no scale revise is applied: nothing to put back")
    leave()
if back and now != scale:
    leave(1, f"the revise applied is {now}, not {scale}; nothing changed")
left = int(bool(now)) if back else int(now != scale)
what = f"back from {now} to the values in s.sql" if back else f"to {scale}" + (
    f" (from {now}; the old values stay s.sql's)" if now else "")
print(f"revise {what}: 40 effects of 30 spells (base points and die sides of spell_dbc, server only); {left * 55} "
      f"cells to UPDATE, {55 - left * 55} already there" + world["drift"])
if not go:
    print("dry run: nothing changed. --go backs up spell_dbc")
    leave()
free()
if world["fails"] == "scale":
    leave(1, "mysql.exe failed: a deadlock")
if world["cut"] == "scale":
    world["scale note"], world["cut"] = world["cut as"], ""
    leave(1)
world["scale"] = None if back else scale
leave()
'''
EXIT = COMMON + '''note = world["exit note"]
if "--clear-pending" in args:
    print("nothing to clear" if not note else "a cut-short --revise-exit is unsettled" if note == "waiting" else
          "a cut-short --revise-exit read back: applied")
    if go and note:
        world["exit"], world["exit note"] = note != "waiting", None
    leave()
write("exit")
if "--revise-exit" not in args:
    leave(1, "the whole map would go")
if note and go:
    leave(1, "refusing: a cut-short --revise-exit is unsettled; nothing changed")
if note:
    print("NOTE: a cut-short --revise-exit is unsettled")
print("960 now: parent 1")
if back and not world["exit"]:
    print("no revise applied: nothing to roll back")
    leave()
if back:
    print("revise applied now: parent 571; back to parent 1")
    if world["map"] in world["in"]:
        print("--go would refuse: the way in is installed") if not go else leave(1, "refusing: the way in is installed")
elif world["exit"]:
    print("revise applied now: parent 571; nothing to do")
    leave()
else:
    for why in world["problems"].get("exit", []):
        print(f"--go would refuse: {why}") if not go else leave(1, f"refusing: {why}; nothing changed")
    print("revise to (dungeons.json, portal_room.expand): parent 571")
if not go:
    print("\\ndry run: would back up instance_template, map_dbc, then run in one transaction:\\n"
          "UPDATE `instance_template` SET `parent` = 571;\\nUPDATE `map_dbc` SET `CorpseMapID` = 571;\\n"
          "re-run with --go to apply; restart the worldserver afterwards")
    leave()
free()
if world["fails"] == "exit":
    leave(1, "mysql.exe failed: a deadlock")
if world["cut"] == "exit":
    world["exit note"], world["cut"] = world["cut as"], ""
    leave(1)
world["exit"] = not back
leave()
'''
MAP, CREATURES = "made-up-temple", "made-up-temple-creatures"
SQL = {MAP: "the way in\n", CREATURES: "its creatures\n", "spells": "its spells\n", "exit": "its exit\n"}


def run(argv, **_):
    """One of them without a process of its own, which takes longer to start than to answer."""
    script, out, err, code = argv[2], io.StringIO(), io.StringIO(), 0
    with open(script, encoding="utf-8") as file:
        source = file.read()
    with (mock.patch.object(sys, "argv", argv[2:]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err)):
        try:
            exec(compile(source, script, "exec"), dict(__file__=script, __name__="__main__"))
        except SystemExit as ended:
            code = ended.code
    return subprocess.CompletedProcess(argv, code, out.getvalue(), err.getvalue())


def install(folder, files=0) -> dict:
    """The three scripts in this folder, and the world that they begin with."""
    for name, text in dict(package=PACKAGE, scale=SCALE, exit=EXIT).items():
        (folder / f"{name}.py").write_text(text, encoding="utf-8")
    world = dict(history=[], sql=dict(SQL), pending=None, conflicts=0, problems={}, kept=[], online=False, fails="",
                 cut="", live=False, lazy=False, mute=False, files={MAP: files} if files else {}, copied={}, shared=[],
                 changed=0, stuck=False, halfway="", needs={CREATURES: [MAP]}, map=MAP, scale=None, exit=False,
                 drift="", **{"in": [], "scale note": None, "exit note": None, "cut as": "waiting"})
    (folder / "world.json").write_text(json.dumps(world), encoding="utf-8")
    return world


def named(folder, every=True) -> list[dict]:
    """The parts as the settings file names them: all four, or the two packages alone."""
    return [*[dict(kind=kind, of=of, file=f"{name}.sql", installer=str(folder / f"{kind}.py"), data="")
              for kind, of, name in (("scale", "0.22", "spells"), ("exit", "960", "exit")) if every],
            *[dict(kind="package", of=slug, file=f"{slug}.sql", installer=str(folder / "package.py"), data="")
              for slug in (MAP, CREATURES)]]
