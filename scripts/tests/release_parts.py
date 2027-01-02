"""Made-up installers that say what the three real ones say, word for word where the release reads it, and keep their
world in world.json beside them. As the real ones they write a note before they ask MySQL, note a map file as theirs
before they copy it, and leave a table that they have emptied, and a key that holds nothing, in their records. They
flush nothing either, so after a power cut a test may set their record and their files as it likes."""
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
PACKAGE = COMMON + '''import hashlib
STAGED, LIVE = Path(__file__).parent / "@STAGED@", Path(r"@LIVE@")
note = world["pending"]
way_on = f"the install of {note and note['slug']} was cut short; re-run `{note and note['slug']} --go` first"
def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
if args == ["--status"]:
    print("no ledger" if world["mute"] else json.dumps(dict(rows=world["rows"], files=world["files"], pending=note)))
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
if back:
    if note:
        leave(1, f"refusing: unsettled pending note: {way_on}")
    known = world["rows"].get("creature", {})
    users = [user for user, needs in world["needs"].items() if slug in needs and user in known]
    mine = {path: of for path, of in world["files"].items() if slug in of["owners"]}
    goes = [path for path, of in mine.items()
            if of["owners"] == [slug] and Path(path).exists() and sha(path) == of["sha256"]]
    gone = slug in world["rows"].get("creature", {}) and slug not in world["in"]
    print(f"{slug}: would delete rows {{creature: 1 [7]}}")
    print(f"  kept: {world['kept'] + [f'creature {slug} (gone already)'] * gone or 'none'}")
    print(f"  files: delete {len(goes)}, keep {len(mine) - len(goes)} (shared or changed)")  # a missing one as well
    if users:
        print(f"  REFUSED with --go: {', '.join(users)} needs it; roll that back first")
    if go:
        if users:
            leave(1, f"refusing: {', '.join(users)} needs it; roll that back first. Nothing was changed")
        free()
        if not world["stuck"]:
            if slug in world["in"]:
                world["in"].remove(slug)
            if world["cut back"] == slug and not goes:
                world["cut back"] = ""
                leave(1, "KeyboardInterrupt")
            for n, path in enumerate(goes):
                if world["cut back"] == slug and n == len(goes) // 2:  # its record still names all that it had
                    world["cut back"] = ""
                    leave(1, "KeyboardInterrupt")
                Path(path).unlink()
            world["rows"].get("creature", {}).pop(slug, None)  # the table stays there, empty
            for path, of in mine.items():
                of["owners"].remove(slug)
                if not of["owners"]:
                    del world["files"][path]
        print("rolled back; restart the worldserver")
    leave()
problems = [f"needs {other} installed first" for other in world["needs"].get(slug, []) if other not in world["in"]]
problems += world["problems"].get(slug, [])
if note and note["slug"] != slug:
    problems.append(f"unsettled pending note for {note['slug']}: {way_on}")
plan = []
for src in sorted(STAGED.rglob("*")) if slug == world["map"] else []:
    if src.is_file():
        dst = LIVE / src.relative_to(STAGED)
        owners = world["files"].get(str(dst), {}).get("owners", [])
        plan.append((src, dst, "new" if not dst.exists() else "CONFLICT" if sha(dst) != sha(src) else
                     "ours" if slug in owners else "shared" if owners else "identical"))
count = {how: sum(state == how for *_, state in plan) for how in ("new", "shared", "ours", "identical", "CONFLICT")}
if plan:
    print(f"server data: {len(plan)} staged files -> {LIVE}: {count}")
    for _, dst, how in plan:
        if how == "CONFLICT":
            print(f"   CONFLICT {dst} differs from the staged file")
            problems.append(f"file {dst} differs")
else:
    print("server data: none staged yet (S)")
print(f"CONFLICT {world['conflicts'] + count['CONFLICT']}")
new = int(slug not in world["in"])
if not go:
    print(f"problems: {problems or 'none'}")
    print(f"\\ndry run: would back up creature, copy {count['new']} files, then run {new} statements in one "
          "transaction:")
    leave()
if problems:
    leave(1, "refusing, nothing was changed:\\n  " + "\\n  ".join(problems))
free()
for _, dst, _ in plan:
    dst.with_name(dst.name + ".cata-tmp").unlink(missing_ok=True)
world["pending"] = dict(slug=slug, ts="now", rows=dict(creature=["7"]))
if world["fails"] == slug:
    leave(1, "mysql.exe failed: a deadlock")
if world["cut"] == slug:
    world["live"], world["cut"] = True, ""
    leave(1)
world["pending"], world["live"] = None, False
if not world["lazy"]:
    world["in"] = sorted({*world["in"], slug})
    world["rows"].setdefault("creature", {})[slug] = dict(owners=[slug])
for src, dst, how in plan:  # the rows are in and told by now
    breaks = src.name == world["halfway"]
    if breaks:
        world["halfway"] = ""
    if breaks and how != "new":
        leave(1, "KeyboardInterrupt")
    of = world["files"].setdefault(str(dst), dict(sha256=sha(src), owners=[]))
    if how in ("new", "shared", "ours") and slug not in of["owners"]:
        of["owners"].append(slug)
    if not of["owners"]:
        del world["files"][str(dst)]
    if how == "new":
        dst.parent.mkdir(parents=True, exist_ok=True)
        if breaks:
            dst.with_name(dst.name + ".cata-tmp").write_bytes(b"half of it")
            leave(1, "OSError: [Errno 28] No space left on device")
        dst.write_bytes(src.read_bytes())
leave()
'''
SCALE = COMMON + '''scale = args[args.index("--revise-scale") + 1] if "--revise-scale" in args else ""
if "--clear-pending" in args:
    print("pending note: 0 ids live (go into the ledger), 0 not live")
    note = world.get("scale note")
    print("revise note: " + ("a cut-short revise to 0.22 is unsettled" if note == "waiting" else
                             "a cut-short revise read back applied" if note else "none"))
    if go and note:
        world["scale"], world["scale note"] = world["scale" if note == "waiting" else "scale asked"], None
    print("nothing to clear" if note != "waiting" else "dropped the cut-short revise's record; none of it was live")
    leave()
write("spells")
if not scale:
    leave(1, "the whole spell layer would go")
now = world["scale"]
if world.get("scale note") and go:
    leave(1, "refusing to revise: a cut-short revise to 0.22 is unsettled; nothing changed")
if world.get("scale note"):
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
    world["scale note"], world["cut"], world["scale asked"] = world["cut as"], "", None if back else scale
    leave(1)
world["scale"], world["scale note"] = None if back else scale, None
leave()
'''
EXIT = COMMON + '''note = world["exit note"]
if "--clear-pending" in args:
    print("nothing to clear" if not note else "a cut-short --revise-exit is unsettled" if note == "waiting" else
          "a cut-short --revise-exit read back: applied")
    if go and note:
        world["exit"], world["exit note"] = world["exit" if note == "waiting" else "exit asked"], None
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
    world["exit note"], world["cut"], world["exit asked"] = world["cut as"], "", not back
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


def noted(*slugs) -> dict:
    """The rows of these packages, as the installer's record has them."""
    return {"creature": {slug: dict(owners=[slug]) for slug in slugs}}


def install(folder, staged="data", live=None) -> dict:
    """The three scripts in this folder, and the world that they begin with. `staged`: where the map's files lie, seen
    from the scripts, if it has any. `live`: where they go."""
    for name, text in dict(package=PACKAGE, scale=SCALE, exit=EXIT).items():
        text = text.replace("@STAGED@", staged).replace("@LIVE@", str(live or folder / "live"))
        (folder / f"{name}.py").write_text(text, encoding="utf-8")
    world = dict(history=[], sql=dict(SQL), pending=None, conflicts=0, problems={}, kept=[], online=False, fails="",
                 cut="", live=False, lazy=False, mute=False, rows={}, files={}, stuck=False, halfway="",
                 needs={CREATURES: [MAP]}, map=MAP, scale=None, exit=False, drift="",
                 **{"in": [], "exit note": None, "cut as": "waiting", "cut back": "", "scale asked": None,
                    "exit asked": None})
    (folder / "world.json").write_text(json.dumps(world), encoding="utf-8")
    return world


def named(folder, every=True) -> list[dict]:
    """The parts as the settings file names them: all four, or the two packages alone."""
    return [*[dict(kind=kind, of=of, file=f"{name}.sql", installer=str(folder / f"{kind}.py"), data="")
              for kind, of, name in (("scale", "0.22", "spells"), ("exit", "960", "exit")) if every],
            *[dict(kind="package", of=slug, file=f"{slug}.sql", installer=str(folder / "package.py"), data="")
              for slug in (MAP, CREATURES)]]
