"""What dungeon-clear's record tells of a run's kills, for the judges' tests, in the shape of the kept ones
(dc_testruns.jsonl, schema 14)."""

from leeroy_dojo.realm import brc, stonecore, tjs, tott, vortex_pinnacle

OBJECTIVE = {"entry": 0, "name": "objective", "via": "anchor"}
DEATH = {"t": 900, "name": "b", "opponent": "", "opponentEntry": 0, "onBoss": False}  # of a fall, say
# What a clear finishes, in its order (patches/mod-dungeon-clear 0015, 0017 and 0018): objectives (None) and bosses.
WAY = {
    "brc": brc.BOSSES, "vortex-pinnacle": vortex_pinnacle.BOSSES,
    "tott": (None, None, None, "nazjar", None, "ulthok", None, "ghursha", None, "ozumat"),
    "stonecore": (None, None, None, None, "corborus", None, "slabhide", "ozruk", None, "azil"),
    "tjs": ("mari", None, None, "lorewalker", None, "liu", None, "sha")}
ENTRIES = {name: entry for judge in (brc, stonecore, tjs, tott, vortex_pinnacle)
           for name, entry in judge.ENTRIES.items()}


def kills(dungeon, alive=(), most=None):
    """The rows of its bossTimeline: every step before the first boss in `alive`, and the other bosses killed behind
    him, at `most` this many. Mari and the Lorewalker die in either order, his two objectives before him."""
    way = WAY[dungeon]
    end = min((i for i, step in enumerate(way) if step in alive), default=len(way))
    if dungeon == "tjs" and "mari" in alive and "lorewalker" not in alive:
        end = way.index("lorewalker")
    steps = [step for i, step in enumerate(way) if step not in alive and (step or i < end)]
    return [{"t": 60 * i, **({"entry": ENTRIES[step], "name": step, "via": "mask"} if step else OBJECTIVE)}
            for i, step in enumerate(steps[:most], 1)]


def ended(dungeon, killed, deaths, alive):
    """What a judge's own fixture says of a run's end: `killed` steps, or as many as its lines show."""
    rows = kills(dungeon, alive, killed)
    return {"result": "stalled_timeout" if alive else "success", "bossTimeline": rows,
            "bossesKilled": len(rows) if killed is None else killed,
            "deaths": [{**DEATH, "t": 900 + i} for i in range(deaths)], "wipeOnBoss": False,
            "wipeOpponentEntry": 0, "pulls": [], "pullsElided": 0, "stallAtEnd": ""}
