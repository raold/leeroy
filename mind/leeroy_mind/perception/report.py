"""The perception report over a window: per category, the reply prompts to him that were eligible
(he saw something the speaker saw too) and those that carried it; the stale anchor over those
replies; and the awareness card's hygiene and the prompt's size over every captured game prompt,
whatever its kind, since every kind carries the same card. Counts, rates and medians only."""
import re
import sqlite3
from collections import defaultdict
from statistics import median

from leeroy_mind.text import estimate_tokens

from .coverage import combat_unknown, covered, location_contradiction, stale_anchor, zone_maps
from .observed import CATEGORIES, GUARD_S, REPLY, PromptTurn, cutoff, observed, prompt_turns

# The guild raid the grounding card shows at a time: talk/grounding.py's _recent_raid, restated so
# the yardstick never imports what it measures.
OPEN_RAID_S, RECENT_RAID_S = 12 * 3600, 24 * 3600
_CARD = re.compile(r"<awareness_observations>.*?</awareness_observations>", re.S)
LABELS = {"bg_result": "BG result", "boss_name_block": "Boss named in the event block",
          "kill_time": "Kill time", "meter_rank": "Her rank on his meter",
          "his_death": "His death", "achievement": "Achievement named"}


def _rate(n: int, of: int) -> float | None:
    return n / of if of else None


def _raid_end(conn, ts: float) -> float | None:
    """When the raid the grounding card showed at `ts` ended; None while it was still on."""
    row = conn.execute(
        "SELECT ended FROM guild_raid WHERE started<=? AND ((ended IS NULL AND started>=?) OR "
        "ended>=?) ORDER BY (ended IS NULL) DESC, started DESC, raid_id DESC LIMIT 1",
        (ts, ts - OPEN_RAID_S, ts - RECENT_RAID_S)).fetchone()
    return row[0] if row and row[0] is not None and row[0] <= ts else None


def turn_report(conn: sqlite3.Connection, turn: PromptTurn, *, human: int, maps: dict[str, str],
                names: tuple[str, ...] = ()) -> dict:
    """One prompt: each category eligible and covered (0 or 1) and its flags."""
    obs = observed(conn, turn, human=human, names=names)
    cats = {c: {"eligible": 0, "covered": 0} for c in CATEGORIES}
    for o in obs:
        cats[o.category] = {"eligible": 1, "covered": int(covered(o, turn.prompt))}
    card, end = _CARD.search(turn.prompt), cutoff(turn)
    return {"id": turn.id, "channel": turn.channel, "kind": turn.kind, "categories": cats,
            "composed": int(turn.composed is not None),
            "stale_anchor": int(stale_anchor(turn.prompt, obs, _raid_end(conn, end), end)),
            "card": int(card is not None),
            "location_contradiction": int(location_contradiction(turn.prompt, maps)),
            "combat_unknown": int(combat_unknown(turn.prompt)), "tokens": turn.tokens,
            "awareness_tokens": estimate_tokens(card[0]) if card else 0}


def report(conn: sqlite3.Connection, *, human: int, start: float, end: float,
           names: tuple[str, ...] = ()) -> dict:
    """{"turns", "composed", "prompts", "cards", "categories": {category: {"eligible", "covered",
    "rate"}},
    "stale_anchor" | "location_contradiction" | "combat_unknown": {"n", "of", "rate"},
    "tokens": {channel: {"n", "median", "awareness"}}}; a rate over nothing is None."""
    maps = zone_maps(conn)
    prompts = prompt_turns(conn, start=start, end=end, kinds=None, human=human)
    cats = {c: {"eligible": 0, "covered": 0} for c in CATEGORIES}
    flags = {"stale_anchor": 0, "location_contradiction": 0, "combat_unknown": 0}
    turns = composed = cards = 0
    tokens: defaultdict[str, list[int]] = defaultdict(list)
    awareness: defaultdict[str, list[int]] = defaultdict(list)
    for turn in prompts:
        if turn.kind == REPLY:
            one = turn_report(conn, turn, human=human, maps=maps, names=names)
            turns += 1
            composed += one["composed"]
            flags["stale_anchor"] += one["stale_anchor"]
            for c, r in one["categories"].items():
                cats[c]["eligible"] += r["eligible"]
                cats[c]["covered"] += r["covered"]
        tokens[turn.channel].append(turn.tokens)
        if card := _CARD.search(turn.prompt):
            cards += 1
            awareness[turn.channel].append(estimate_tokens(card[0]))
            flags["location_contradiction"] += location_contradiction(turn.prompt, maps)
            flags["combat_unknown"] += combat_unknown(turn.prompt)
    of = {"stale_anchor": turns, "location_contradiction": cards, "combat_unknown": cards}
    return {
        "turns": turns, "composed": composed, "prompts": len(prompts), "cards": cards,
        "categories": {c: {**r, "rate": _rate(r["covered"], r["eligible"])}
                       for c, r in cats.items()},
        **{k: {"n": n, "of": of[k], "rate": _rate(n, of[k])} for k, n in flags.items()},
        "tokens": {ch: {"n": len(v), "median": median(v),
                        "awareness": median(awareness[ch]) if awareness[ch] else None}
                   for ch, v in sorted(tokens.items())}}


def _pct(rate: float | None) -> str:
    return "-" if rate is None else f"{rate:.0%}"


def render(data: dict) -> str:
    out = [f"Reply prompts to him (game channels): {data['turns']}; every game prompt: "
           f"{data['prompts']}, {data['cards']} with an awareness card."]
    if not data["turns"]:
        out.append("  (no reply prompts in this window)")
    elif data["composed"] < data["turns"]:
        out.append(f"  {data['turns'] - data['composed']} of them have no composition time: "
                   f"their windows end {GUARD_S:g} s before the line.")
    out.append("What he saw, and how often the prompt carried it:")
    for c in CATEGORIES:
        r = data["categories"][c]
        out.append(f"  {LABELS[c]:<32}{r['covered']} of {r['eligible']} ({_pct(r['rate'])})")
    out.append("The card:")
    for key, label, of in (("stale_anchor", "Stale raid facts over a newer event", "replies"),
                           ("location_contradiction", "Location contradicts the zone", "cards"),
                           ("combat_unknown", "Combat unknown", "cards")):
        r = data[key]
        out.append(f"  {label:<38}{r['n']} of {r['of']} {of} ({_pct(r['rate'])})")
    if data["tokens"]:
        out.append("Estimated tokens, median (awareness card):")
        for ch, t in data["tokens"].items():
            aware = "-" if t["awareness"] is None else f"{t['awareness']:g}"
            out.append(f"  {ch:<10}{t['median']:g} ({aware}) over {t['n']} prompts")
    return "\n".join(out)


def render_turn(data: dict) -> str:
    out = [f"Prompt {data['id']} ({data['channel']}, {data['kind']}): {data['tokens']} tokens"]
    out += [f"  {c}: eligible {r['eligible']}, covered {r['covered']}"
            for c, r in data["categories"].items()]
    out += [f"  {k}: {data[k]}" for k in ("composed", "card", "stale_anchor",
                                          "location_contradiction", "combat_unknown")]
    return "\n".join(out)
