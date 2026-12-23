"""The Temple of the Jade Serpent gate's judge (jade-serpent-plan.md, "Pre-registered dojo gate"), its stimulus part
for now: S1-S7's lines (modules/mod-dojo, DojoTjs.h's Format*Stim) judged against G7's S7 clause, G8, G9, G11, C1's
restart clause and its Scroll clause (#696 review r1 C1, its re-review r2 N2), C2's restart clause, and C4 and C8 at S5.
The sets' gates (G1-G12 and C1-C8 over set A and B) extend this module; they never rewrite stimulus_gates.

No data is never a pass (R1): a missing, malformed or unpaired line makes its gate "no data". A part that fails makes
its gate fail whatever another part could not read. Verdicts carry ids and counts only."""

from __future__ import annotations

from . import gates as g
from .gates import Gate, Malformed

MAP = 960
LABEL = "Temple of the Jade Serpent"
BOSSES = ("mari", "lorewalker", "liu", "sha")  # the instance's encounter numbers 0-3
# S4's Lorewalker wipes: the three registered cases (G8), then the Scroll's slow return (C1-S4).
CASES = ("suns2", "strife6", "peril-dead", "scroll-decay")
REGISTERED_CASES = CASES[:3]
# mod-leeroy's TjsPolicy::PlayerAuras and DoneBuffs (LeeroyTjsPolicy.cpp), which test_tjs_judge pins.
PLAYER_AURAS = {"mari": (106653, 115167, 128437), "lorewalker": (), "liu": (106823, 106841),
                "sha": (106113, 106290)}
DONE_BUFFS = (122714, 121483, 118714)
# Every creature mod-leeroy's Temple of the Jade Serpent scripts name (their NPC_ values, which test_tjs_judge pins):
# S3's fixture is alone in the instance, so an aura it keeps from one of them is the boss fight's.
TJS_ENTRIES = frozenset((
    56439, 56448, 56511, 56542, 56586, 56658, 56732, 56762, 56789, 56792, 56843, 56861, 56871, 56872, 56873, 56874,
    56882, 56893, 56915, 57080, 57109, 58319, 58815, 58826, 58856, 58865, 59051, 59149, 59544, 59545, 59546, 59547,
    59552, 59553, 59555, 59726, 62358, 65317, 65393))

QUICK_KILL_MS = 5000  # G9: every kill within 5 s of the pull
LIU_BACK_MS = 60000  # G8 S1
RESET_MS = 10000  # G8 S4 (the Scroll back, and every foe gone, each on its own clock) and the Scroll's return
KILLS_SAVED = 9  # G8 S2: the courtyard count restart-prep leaves, read at the restart's first sample
SUN_TRIGGERS = 5  # G8 S4: the next suns pull's
LIU_SUMMON_MS = 10000  # G8 S2 and C2
ULTIMATE_MS = 3000  # G7 S7 (a)
FIGMENT_DEAD_MS = 2000  # G7 S7 (b)
ARRIVAL_YD = 1.0  # G11
BOTS = 4
BOTS_MS = 30000
SCROLL_DECAY_S = 310  # the Scroll's corpse lasts 5 min 10 s

STIM_TAG = "dojo_tjs_stim"
LOREWALKER = {"case": CASES, "variant": ("suns", "trial"), "scroll_back_ms": "count",
              "scroll_path": ("object", "spawn_id", "none"), "scroll_backs": "count", "foes_left": "count",
              "foes_gone_ms": "count", "suns_next": "count", "done_at_death": "count", "next_done": "flag"}
DECAY = {"scroll_dead_s": "count", "scroll_looted": "flag", "story_again": "flag"}
S7_PARTS = {"a": {"stack10_ms": "count", "ultimate_ms": "count", "intensity_after": "count", "ultimate_casts": "count"},
            "b": {"release_heals": "count", "figment_dead_ms": "count"}}
STIM = {"wipe": {"phase3": "flag", "summons_left": "count", "liu_back_ms": "count", "phase2_again": "flag"},
        "quickkill": {"boss": "boss", "kill_ms": "count", "auras_left": "ids", "casters": "ids"},
        "lorewalker-wipe": LOREWALKER,
        "s7": {"s7_part": tuple(S7_PARTS)},
        "restart": {"kills_saved": "count", "twin_open": "flag", "exits_open": "flag", "liu_ms": "count"},
        "figments": {"living": "count1", "figments_made": "count", "killed_before_ms": "count",
                     "touch_applications": "count", "touch_holders_max": "count"},
        "entrance": {"arrived": "flag", "arrival_dist": "rate", "bots": "count", "bots_ms_max": "count",
                     "exit_dist": "rate", "refused79": "flag"}}
# C1-S2 and C1-S4 are clauses of C1, whose verdict is the AND of its clauses (PM, 2026-12-22).
STIM_GATES = ("G7-S7", "G8", "G9", "G11", "C1-S2", "C2-S2", "C4-S5", "C8-S5", "C1-S4")


def stim_schema(name: str, fields: dict) -> dict:
    """One line's fields: the stimulus's, with the Scroll's slow case's three more and each S7 part's own."""
    schema = STIM[name]
    if name == "lorewalker-wipe" and fields.get("case") == "scroll-decay":
        return schema | DECAY
    if name == "s7" and fields.get("s7_part") in S7_PARTS:
        return schema | S7_PARTS[fields["s7_part"]]
    return schema


def _stim(stimuli: dict, name: str) -> tuple[list[dict] | None, str]:
    """Every line given for one stimulus, typed; a line of another stimulus, or a quick kill whose auras and casters do
    not pair up, is malformed."""
    try:
        out = []
        for fields in g.raw(stimuli.get(name, []), STIM_TAG):
            if fields.get("name") != name:
                raise Malformed(f"stimulus {name}: a line of another stimulus")
            row = g.typed(fields, stim_schema(name, fields), f"stimulus {name}", BOSSES)
            if name == "quickkill" and len(row["auras_left"]) != len(row["casters"]):
                raise Malformed("stimulus quickkill: auras and casters unpaired")
            out.append(row)
    except Malformed as e:
        return None, str(e)
    return (out, "") if out else (None, f"no {name} stimulus")


def _each(rows: list[dict] | None, why: str, ok, label: str):
    if rows is None:
        return None, why
    good = sum(1 for r in rows if ok(r))
    return good == len(rows), f"{label} in {good}/{len(rows)}"


def _s7(stimuli: dict) -> Gate:
    """(a) Ultimate Power within 3 s of the 10th Intensity stack, the stacks gone at the cast, one cast while its aura
    holds. (b) Release Doubt heals the Sha exactly once, its figment dead within 2 s of the heal."""
    rows, why = _stim(stimuli, "s7")
    checks = {"a": (lambda r: r["ultimate_ms"] <= ULTIMATE_MS and r["intensity_after"] == 0
                    and r["ultimate_casts"] == 1, "S7 (a): one Ultimate Power within 3 s, Intensity gone"),
              "b": (lambda r: r["release_heals"] == 1 and r["figment_dead_ms"] <= FIGMENT_DEAD_MS,
                    "S7 (b): one Release Doubt heal, its figment dead within 2 s")}
    parts = []
    for part, (ok, label) in checks.items():
        mine = None if rows is None else [r for r in rows if r["s7_part"] == part] or None
        parts.append(_each(mine, why if rows is None else f"no S7 ({part})", ok, label))
    return g.gate("G7-S7", parts, fail_first=True)


def _registered(rows: list[dict] | None, why: str):
    """G8's S4: each registered case resets within 10 s (the Scroll back, and every foe gone, each read from the wipe
    on its own clock; none left at the reading), the next pull reaches its DONE, the next suns pull sees five sun
    triggers, and after one trial foe's death DONE comes only at the second."""
    if rows is None:
        return None, why

    def ok(r):
        return (r["scroll_back_ms"] <= RESET_MS and r["foes_gone_ms"] <= RESET_MS and r["foes_left"] == 0
                and r["next_done"] == 1
                and (r["case"] != "suns2" or r["suns_next"] == SUN_TRIGGERS)
                and (r["case"] != "peril-dead" or r["done_at_death"] == 2))
    mine = [r for r in rows if r["case"] in REGISTERED_CASES]
    good = sum(1 for r in mine if ok(r))
    missing = [c for c in REGISTERED_CASES if c not in {r["case"] for r in mine}]
    detail = f"S4: reset in 10 s and DONE next in {good}/{len(mine)}" + (
        f"; none of {', '.join(missing)}" if missing else "")
    if good < len(mine):
        return False, detail
    return (None if missing else True), detail


def _g8(stimuli: dict) -> Gate:
    wipes = _each(*_stim(stimuli, "wipe"),
                  lambda r: r["phase3"] == 1 and r["summons_left"] == 0 and r["liu_back_ms"] <= LIU_BACK_MS
                  and r["phase2_again"] == 1, "S1: every summon gone, Liu back in 60 s, phase 2 again")
    restarts = _each(*_stim(stimuli, "restart"), lambda r: r["kills_saved"] == KILLS_SAVED and r["twin_open"] == 1
                     and r["liu_ms"] <= LIU_SUMMON_MS, f"S2: {KILLS_SAVED} kills kept, the door open, Liu in 10 s")
    return g.gate("G8", [wipes, restarts, _registered(*_stim(stimuli, "lorewalker-wipe"))], fail_first=True)


def _g9(stimuli: dict) -> Gate:
    """One quick kill of each boss; one second after it, no aura of the boss's PlayerAuras and none a temple creature
    cast, the DONE buffs aside. A kill past 5 s reads nothing; an aura left fails whatever else is missing."""
    rows, why = _stim(stimuli, "quickkill")
    if rows is None:
        return Gate("G9", "no data", why)
    quick = [r for r in rows if r["kill_ms"] <= QUICK_KILL_MS]

    def left(r):
        return sum(1 for aura, caster in zip(r["auras_left"], r["casters"]) if aura not in DONE_BUFFS
                   and (aura in PLAYER_AURAS[r["boss"]] or caster in TJS_ENTRIES))
    most = {b: max((left(r) for r in quick if r["boss"] == b), default=0) for b in BOSSES}
    detail = (f"{len(quick)} of {len(rows)} kills within {QUICK_KILL_MS // 1000} s, most auras left: "
              + " ".join(f"{b}={n}" for b, n in most.items()))
    if any(most.values()):
        return Gate("G9", "fail", detail)
    if sorted(r["boss"] for r in quick) != sorted(BOSSES) or len(rows) != len(BOSSES):
        return Gate("G9", "no data", f"S3 needs one quick kill of each boss, {len(BOSSES)} in all; {detail}")
    return Gate("G9", "pass", detail)


def _g11(stimuli: dict) -> Gate:
    ok, detail = _each(*_stim(stimuli, "entrance"),
                       lambda r: r["arrived"] == 1 and r["arrival_dist"] <= ARRIVAL_YD and r["bots"] == BOTS
                       and r["bots_ms_max"] <= BOTS_MS and r["exit_dist"] <= ARRIVAL_YD and r["refused79"] == 1,
                       "arrived within 1 yd, 4 bots in 30 s, back at niche 7 within 1 yd, level 79 refused")
    return g.gate("G11", [(ok, detail)])


def _scroll_back(stimuli: dict) -> Gate:
    """C1's Scroll clause (#696 re-review r2 N2): a wipe more than 310 s after the Scroll's death, its gold unlooted,
    brings it back within 10 s by its spawn id, logged once, and the story starts again; and a registered case shows
    the object path, logged once."""
    rows, why = _stim(stimuli, "lorewalker-wipe")
    if rows is None:
        return Gate("C1-S4", "no data", why)
    decay = [r for r in rows if r["case"] == "scroll-decay"]
    read = [r for r in decay if r["scroll_dead_s"] > SCROLL_DECAY_S and r["scroll_looted"] == 0]
    if not decay:
        spawn = (None, "no scroll-decay case")
    elif len(read) < len(decay):
        spawn = (None, f"scroll-decay: {len(decay) - len(read)} waited 310 s or less, or looted")
    else:
        spawn = _each(read, "", lambda r: r["scroll_back_ms"] <= RESET_MS and r["scroll_path"] == "spawn_id"
                      and r["scroll_backs"] == 1 and r["story_again"] == 1,
                      "scroll-decay: back by its spawn id in 10 s, once, the story again")
    objects = [r for r in rows if r["case"] in REGISTERED_CASES and r["scroll_path"] == "object"]
    obj = _each(objects or None, "no registered case brought the Scroll's object back",
                lambda r: r["scroll_backs"] == 1, "the object path, once")
    return g.gate("C1-S4", [spawn, obj], fail_first=True)


def _restart(stimuli: dict, name: str, ok, label: str) -> Gate:
    return g.gate(name, [_each(*_stim(stimuli, "restart"), ok, label)])


def _figments(stimuli: dict, name: str, ok, label: str, needs=None) -> Gate:
    rows, why = _stim(stimuli, "figments")
    if rows is not None and needs is not None and not all(needs(r) for r in rows):
        return Gate(name, "no data", f"{label}: nothing to read")
    return g.gate(name, [_each(rows, why, ok, label)])


def stimulus_gates(stimuli: dict[str, list[str]]) -> list[Gate]:
    """The stimulus runner's verdicts, in STIM_GATES' order, from the stimuli's lines alone."""
    return [
        _s7(stimuli), _g8(stimuli), _g9(stimuli), _g11(stimuli),
        _restart(stimuli, "C1-S2", lambda r: r["twin_open"] == 1 and r["exits_open"] == 1,
                 "every door open after the restart"),
        _restart(stimuli, "C2-S2", lambda r: r["liu_ms"] <= LIU_SUMMON_MS, "Liu within 10 s of the 17th kill"),
        _figments(stimuli, "C4-S5", lambda r: r["figments_made"] == r["living"], "one figment per living member"),
        _figments(stimuli, "C8-S5", lambda r: r["touch_holders_max"] == 1, "one Touch holder at a time",
                  needs=lambda r: r["touch_applications"] >= 1),
        _scroll_back(stimuli)]
