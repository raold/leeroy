"""What the judge itself says against the new server's start: its gate on the dungeon's rows (G1), read from live's own
logs by the code of the commit that judged the sets."""
from __future__ import annotations

from pathlib import Path

from . import judge

# Runs in the judge's own code: argv is its dojo/, the sets' data folder, the table's key, the map and three logs.
ASK = r'''
import json, re
from pathlib import Path
from types import SimpleNamespace
from leeroy_dojo.realm import gates, ids, sets
data, key, map_id, *logs = sys.argv[2:]
def lines(path):
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    return [re.sub(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ", "", line) for line in text.splitlines()]
def loaded():
    table = sets.TABLES[key]
    paths, layers = sets._paths(SimpleNamespace(data=Path(data)), table)
    rows, on_map = ids.load_ids(paths, layers=layers), gates.map_line(int(map_id))
    server, errors, before = map(lines, logs)
    # Live's own older rows have numbers that the dungeon's rows have too. A line that was there before the release and
    # names neither the map nor a script is one of those.
    old = {line for line in before if not on_map.search(line) and not any(script in line for script in rows.scripts)}
    kept = [line for line in errors if line not in old]
    # Live's settings write no warnings into that log, so what the start itself says of the dungeon counts as well.
    kept += [line for line in server if on_map.search(line) or any(script in line for script in rows.scripts)]
    boot = gates.Boot(lines=tuple(server), errors=tuple(kept))
    s5 = getattr(table, "s5_runs", False)  # then its judge takes those runs too, and the ids of its loot
    [gate] = [gate for gate in table.judge([], [], *[[]] * s5, {}, (boot,), rows, *[frozenset()] * s5)
              if gate.name == "G1"]
    return [gate.verdict, f"{gate.detail} ({sum(line in old for line in errors)} older lines left out)"]
print(json.dumps(ask(loaded)))
'''


def against(repo: Path, commit: str, data: Path, dungeon: str, map_id: int, server: Path, errors: Path,
            before: Path) -> list[str]:
    """Why the server's start isn't the judged one. `before`: the errors that live had right before the release."""
    said = judge.ask(repo, commit, ASK, data, dungeon, map_id, server, errors, before)
    if "error" in said:
        return [f"the judge can't read it: {said['error']}"]
    verdict, detail = said["said"]
    print(f"  the judge's G1 on live: {verdict}: {detail}; live writes no warnings, which the judged starts did, so "
          "only what stands in its two logs was read")
    return [] if verdict == "pass" else [f"G1 {verdict}: {detail}"]
