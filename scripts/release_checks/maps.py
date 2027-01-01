"""A dungeon's map files: the ground, the walls and the ways that the server knows. No report says which ones a run was
played on, so those that live gets are compared with those of the realm that played it."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re

from .approvals import Refused

OWN = r"maps/{0}\d{{4}}\.map|vmaps/{0}(?:\.vmtree|_\d\d_\d\d\.vmtile)|mmaps/{0}(?:\.mmap|\d{{4}}\.mmtile)"
MODEL = re.compile(rb"[\x20-\x7e]+?\.(?:m2|wmo)", re.IGNORECASE)  # a model that a vmaps file places
LOGS = (".log", ".err")  # the installer leaves them out


def files(roots: list[Path], map_id: int) -> dict[str, Path]:
    """The map's own files and those of the models on it, by their name below the data folder; the first root that has
    one counts. A model that none of them has is left out."""
    own, found = re.compile(OWN.format(f"{map_id:03}")), {}
    for root in reversed(roots):
        for kind in ("maps", "vmaps", "mmaps"):
            found.update({name: path for path in (root / kind).glob(f"{map_id:03}*")
                          if own.fullmatch(name := f"{kind}/{path.name}")})
    models = {model.decode() for name, path in found.items() if name.startswith("vmaps/")
              for model in MODEL.findall(path.read_bytes())}
    for name in (f"vmaps/{model}.vmo" for model in models):
        if there := [root / name for root in roots if (root / name).is_file()]:
            found[name] = there[0]
    return found


def against(played: Path, live: Path, staged: list[Path], map_id: int) -> list[str]:
    """What differs between the map that was played and the one that live has once the staged files are in."""
    if gone := [root for root in (played, live, *staged) if not root.is_dir()]:
        raise Refused([f"{root} isn't there" for root in gone])
    was, will = files([played], map_id), files([*staged, live], map_id)
    for root in staged:  # one that the map doesn't name goes in as well
        will.update({path.relative_to(root).as_posix(): path for path in root.rglob("*")
                     if path.is_file() and path.suffix.lower() not in LOGS})
    was.update({name: played / name for name in will.keys() - was.keys() if (played / name).is_file()})
    if not was and not will:
        raise Refused([f"no file of map {map_id} is anywhere"])
    bad = []
    for name in sorted(was.keys() | will.keys()):
        if name not in will:
            bad.append(f"{name}: only the played map has it")
        elif name not in was:
            bad.append(f"{name}: the played map hasn't got it")
        elif _sha(was[name]) != _sha(will[name]):
            bad.append(f"{name} isn't the played one")
    return bad


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
