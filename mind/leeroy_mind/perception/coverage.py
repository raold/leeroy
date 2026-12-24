"""Whether a prompt carries what was observed, by its values rather than any block's wording, so a
prompt from before the perception block and one from after it are measured alike; and the
awareness card's hygiene (a location that contradicts the zone, combat never known, a stale raid
held up as facts over a newer event)."""
import re
import sqlite3
from collections import Counter, defaultdict
from typing import Sequence

from leeroy_mind.wow import DUNGEONS, MAP_NAMES, RAID_INSTANCES

from .observed import Observed

# The continent each instance the card names (wow.MAP_NAMES, the awareness card's names for a map)
# is entered from: "Icecrown Citadel, Northrend" is a stale continent, not a contradiction. Throne
# of the Tides' and the Stonecore's entrances are their portals in Dalaran; Blackrock Caverns' is
# in Blackrock Mountain.
INSTANCE_CONTINENT = {**{n: "Northrend" for n in (*RAID_INSTANCES.values(), *DUNGEONS.values())},
                      "Onyxia's Lair": "Kalimdor", "the Culling of Stratholme": "Kalimdor",
                      "Blackrock Caverns": "Eastern Kingdoms",
                      "the Vortex Pinnacle": "Eastern Kingdoms"}  # Red: the opposite answer
FACTS = "facts; keep to them"  # the grounding card's head
# The perception block: its heading line and the lines under it, up to a blank line
_BLOCK = re.compile(r"^(?:Recent events:|What just happened\b).*(?:\n.+)*", re.M)
_PARAGRAPH = re.compile(r"\n[ \t]*\n")
_RESULT = re.compile(r"\b(?:won|lost|win|loss)\b", re.I)
_SCORE = re.compile(r"(?<![\d-])\d+\s*-\s*\d+(?![\d-])")  # 1600-0; never a date's 2026-12
_SECONDS = re.compile(r"(?<![\d.:])(\d+(?:\.\d+)?)\s*(?:s|secs?|seconds?)\b", re.I)
_CLOCK = re.compile(r"(?<![\d:])(\d{1,3}):([0-5]\d)(?![\d:])")
_DEATH = r"\b(?:died|dead|death)\b"
_LOCATION = re.compile(r"Location: ([^\n]+)")
_ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth",
             "tenth", "eleventh", "twelfth", "thirteenth", "fourteenth", "fifteenth", "sixteenth",
             "seventeenth", "eighteenth", "nineteenth", "twentieth")
KILL_TIME_TOLERANCE_S = 1.0
YOU_TO_RANK = 60    # characters from "you" to her rank
NAME_TO_DEATH = 40  # characters between his name and the death word


def _has(text: str, value: str) -> bool:
    return value.casefold() in text.casefold()


def _bg(values, prompt):
    # in one block: a calendar event named after a battleground is not the match's result
    return any(_has(block, v) and bool(_RESULT.search(block) or _SCORE.search(block))
               for block in _PARAGRAPH.split(prompt) for v in values)


def _boss(values, prompt):
    block = "\n".join(_BLOCK.findall(prompt))
    return any(_has(block, v) for v in values)


def _durations(text: str) -> list[float]:
    return ([float(m[1]) for m in _SECONDS.finditer(text)]
            + [int(m[1]) * 60 + int(m[2]) for m in _CLOCK.finditer(text)])


def _kill_time(values, prompt):
    real = float(values[0])
    return any(abs(d - real) <= KILL_TIME_TOLERANCE_S for d in _durations(prompt))


def _meter(values, prompt):
    rank = int(values[0])
    forms = [rf"(?<!\d){rank}(?:st|nd|rd|th)\b", rf"#{rank}(?!\d)"]
    if 1 <= rank <= len(_ORDINALS):
        forms.append(rf"\b{_ORDINALS[rank - 1]}\b")
    return bool(re.search(rf"\byour?\b.{{0,{YOU_TO_RANK}}}?(?:{'|'.join(forms)})", prompt, re.I))


def _death(values, prompt):
    for name in values:
        n = rf"\b{re.escape(name)}\b"
        gap = f".{{0,{NAME_TO_DEATH}}}"
        if re.search(f"{n}{gap}{_DEATH}|{_DEATH}{gap}{n}", prompt, re.I):
            return True
    return False


def _achievement(values, prompt):
    return any(_has(prompt, v) for v in values)


_CHECKS = {"bg_result": _bg, "boss_name_block": _boss, "kill_time": _kill_time,
           "meter_rank": _meter, "his_death": _death, "achievement": _achievement}


def covered(obs: Observed, prompt: str) -> bool:
    """Whether the prompt carries the observation:
    - bg_result: the battleground's name with a result word (won, lost, win, loss) or a score in
      the same block (no blank line between them);
    - boss_name_block: the boss's name under "Recent events:" or "What just happened";
    - kill_time: the fight's length within 1 s, as "N s", "N sec", "N seconds" or "m:ss";
    - meter_rank: her rank ("2nd", "#2", "second") within 60 characters after "you";
    - his_death: one of his names within 40 characters of died, dead or death;
    - achievement: the achievement's name."""
    check = _CHECKS.get(obs.category)
    return bool(check and obs.values and check(obs.values, prompt))


def location_contradiction(prompt: str, maps: dict[str, str]) -> bool:
    """A card's "Location: <zone>, <map>" whose map is not the zone's (`maps`, zone_maps). An
    instance's zone shown with the continent it lies on is stale, not contradictory; an unknown
    zone or map decides nothing."""
    for m in _LOCATION.finditer(prompt):
        zone, sep, shown = m[1].strip().rpartition(", ")
        truth = maps.get(zone)
        if not sep or truth is None or shown == truth or shown not in MAP_NAMES.values():
            continue
        if INSTANCE_CONTINENT.get(truth) != shown:
            return True
    return False


def stale_anchor(prompt: str, obs: Sequence[Observed], raid_end: float | None, ts: float) -> bool:
    """The grounding card holds up a raid as facts that ended before the newest thing she saw,
    which therefore lies outside it. `raid_end` is None while the raid was still on at `ts`."""
    seen = [o.at for o in obs if o.at <= ts]
    return FACTS in prompt and raid_end is not None and bool(seen) and raid_end < max(seen)


def combat_unknown(prompt: str) -> bool:
    return "Combat: unknown" in prompt


def zone_maps(conn: sqlite3.Connection) -> dict[str, str]:
    """Zone name -> the name of its map: the majority map of the bridge's own (map, zone) pairs on
    chat lines (origin human or game; the mind's own lines carry the talk world's map, which lags a
    zone change), named by the majority zone_name of its zone events. A zone on a map the card
    cannot name is left out."""
    names: defaultdict[int, Counter] = defaultdict(Counter)
    for zone_id, name, n in conn.execute(
            "SELECT json_extract(payload, '$.zone_id'), json_extract(payload, '$.zone_name'), "
            "count(*) FROM game_event WHERE type='zone' AND json_valid(payload) GROUP BY 1, 2"):
        if type(zone_id) is int and isinstance(name, str) and name.strip():
            names[zone_id][name.strip()] += n
    on: defaultdict[int, Counter] = defaultdict(Counter)
    for map_id, zone_id, n in conn.execute(
            "SELECT map, zone, count(*) FROM chat_line "
            "WHERE zone>0 AND origin IN ('human', 'game') GROUP BY map, zone"):
        on[zone_id][map_id] += n
    out = {}
    for zone_id, maps in sorted(on.items()):
        map_id = maps.most_common(1)[0][0]
        if zone_id in names and map_id in MAP_NAMES:
            out[names[zone_id].most_common(1)[0][0]] = MAP_NAMES[map_id]
    return out
