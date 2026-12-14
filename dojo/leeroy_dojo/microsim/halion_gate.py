"""The Halion arena's fidelity gate, and the scout that decides first whether the stored pulls can support one.

With a combat log (`extract --arena halion --log`) whose pulls hold at least MIN_LOG_CARRIES replayable bot carries
among them, the gate reads every carry from the log (carrier, start, end, the mark's stack, how it ended, the blast's
victims) and links each to the fire npc it summoned (link_fires), then replays each one on the pull's real layout at
its start, earlier fires still burning: the carrier under the current rule, everyone else following its recorded
track (and, once more, under the rule too). Each member's realm follows its logged twilight spans through the replay,
the RS spot in use follows the logged meteors' ping-pong, and the replay stops at the end of the log window the
measured counts come from, so both sides count the same window. Every count is pooled over all the logged pulls
before any check, and
each pull's own totals are reported beside the pooled ones. The carrier's delay is calibrated on carry time
(median, p90), pooled the same way over the same carries. Held out:
debuff ticks during the carry (which follow from carry time), and two that do not, each against its own measured
number: hits on others (the blast plus fire ticks, the brief's primary metric) and fire ticks on the carrier. Hits on
others with the whole raid under the rule is judged too, but against the same measured hits, so it can fail the gate
and never counts toward passing. A count check is informative once its simulated or measured total reaches N_MIN and
is then judged within 2x; below that it must pass an exact Poisson test. PASSED needs every check within and both
independent ones informative; short of that the gate is INCONCLUSIVE (data) and says about how many more bot carries
would get there, or that the fires cannot be linked. Without a combat log nothing is independent, so it never
passes. The owner's carries, and carries ended by a death or the twilight realm, are not judged; their fires still
burn.

Without a log, the primary check is the brief's own metric: Combustion hits on other members (the blast plus fire
ticks), replayed per recorded cast with the core's random target under the current rule and compared with the pull's
whole-pull totals, as the Death and Decay gate's "random target" check does. A pull can carry that check only if:
- it is a real pull (not a test or instant kill) with Combustions in it;
- its boss cast list is not full (data.BOSS_CAST_CAP): a full list is missing later casts while the members'
  totals cover the whole pull;
- the bots carried the debuff: the owner's carries are his own movement, ended by the RS script's server-side
  removal once he is 35 yd from Halion, and their hits cannot be told apart from the bots' in the totals;
- the raid stood through its casts, so a replayed cast meets the bodies the real one met.
Anything per carry (carry time, stacks at the drop, where it dropped) needs each cast's carrier, which the recorder
does not keep; only a combat log or a recorder change gives it. If no pull carries the primary check, the gate is
BLOCKED (data) and says what would close it.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from . import arena as A
from . import halion_arena as H
from . import halion_rules as HR
from .data import (BOSS_CAST_CAP, COMBUSTION, EXPLOSION, FIRE, MARK, METEOR, NPC_PERIODIC, SCALE_AURA,
                   TWILIGHT_DIVISION, TWILIGHT_PHASING, TWILIGHT_REALM)

METEOR_CAST = METEOR[0]

FACTOR = 2.0
OWNER_SHARE_MAX = 0.2   # at most this share of a pull's applications on the owner
MIN_RAID_CASTS = 3      # recorded casts with the raid standing that a pull needs
REAL_PULL_S = 30.0      # the first Combustion comes 15-18 s in: anything shorter cannot hold one


def _alive_at(pull: dict, second: float) -> int:
    n = 0
    for track in pull["tracks"].values():
        at = A._at(track, second)
        if at is not None and (at[2] is None or at[2] > 0):
            n += 1
    return n


def scout_pull(pull: dict) -> dict:
    """What one stored pull can measure about Fiery Combustion, and why it cannot carry a check."""
    members = pull["members"]
    bots = {g: m for g, m in members.items() if g != A.OWNER_GUID}
    owner = members.get(A.OWNER_GUID, {})
    apps = sum(m["comb_apps"] for m in members.values())
    bot_apps = sum(m["comb_apps"] for m in bots.values())
    ticks = sum(m["comb_ticks"] for m in members.values())
    bot_ticks = sum(m["comb_ticks"] for m in bots.values())
    duration = (pull["end_ms"] - pull["start_ms"]) / 1000.0
    recorded = list(pull.get("comb_casts", []))
    capped = pull.get("boss_casts", BOSS_CAST_CAP) >= BOSS_CAST_CAP
    alive = {s: _alive_at(pull, s + 0.5) for s in recorded}
    raid_casts = [s for s in recorded if alive[s] >= HR.MIN_ALIVE * pull["size"]]
    seconds = int(duration)
    standing = sum(1 for s in range(0, seconds, 5) if _alive_at(pull, s) >= HR.MIN_ALIVE * pull["size"]) * 5
    comb_deaths = [d for d in pull.get("deaths", []) if d[2] in (COMBUSTION, EXPLOSION, *FIRE)]
    reasons = []
    if duration < REAL_PULL_S or len(members) < pull["size"] / 2 or pull["kind"] == "other":
        reasons.append("test_pull")
    if apps == 0:
        reasons.append("no_combustion")
    if capped and apps > len(recorded):
        reasons.append("cast_list_capped")
    if apps and (owner.get("comb_apps", 0) / apps) > OWNER_SHARE_MAX:
        reasons.append("owner_carried")
    if apps and len(raid_casts) < MIN_RAID_CASTS:
        reasons.append("raid_down_through_casts")
    return {
        "pull": pull["id"], "kind": pull["kind"], "difficulty": pull["difficulty"], "size": pull["size"],
        "outcome": pull["outcome"], "duration_s": round(duration, 1), "members": len(members),
        "boss_casts_recorded": pull.get("boss_casts", 0), "cast_list_full": capped,
        "last_recorded_cast_s": max((s for _, s in pull.get("casts", [])), default=None),
        "combustion_casts_recorded": recorded, "applications": apps, "applications_owner": owner.get("comb_apps", 0),
        "applications_bots": bot_apps, "bot_carriers": sorted(g for g, m in bots.items() if m["comb_apps"]),
        "debuff_ticks": ticks, "debuff_ticks_owner": owner.get("comb_ticks", 0), "debuff_ticks_bots": bot_ticks,
        "mark_casts": sum(m["mark_casts"] for m in members.values()),
        "explosion_hits": sum(m["expl_hits"] for m in members.values()),
        "fire_hits": sum(m["fire_hits"] for m in members.values()), "fire_hits_owner": owner.get("fire_hits", 0),
        "fire_max_stack": max((m["fire_max_stack"] for m in members.values()), default=0),
        "deaths": len(pull.get("deaths", [])), "combustion_deaths": len(comb_deaths),
        "alive_at_recorded_casts": alive, "casts_with_raid_standing": raid_casts,
        "seconds_with_raid_standing": standing, "unusable": reasons}


# Each candidate check, the quantity the stored pulls hold for it, and what replaying it needs.
CANDIDATES = (
    ("hits on others per cast (blast + fire)", "whole-pull explosion and fire hits per member",
     "every cast recorded, bots carrying, the raid standing (random-target replay); per cast: a combat log"),
    ("blast hits on others per drop", "whole-pull 74607 hits per member", "as above"),
    ("fire ticks on others per drop", "whole-pull fire hits per member", "as above"),
    ("debuff ticks per bot carry (carry time)", "per member: applications and 74562 ticks",
     "each carry's cast time and carrier (positions at the cast): a combat log or the recorder's cast target"),
    ("stacks at the drop", "only as 1 + ticks per application, per member",
     "per application: the mark's stack at removal (log doses or the recorder)"),
    ("time in fire", "fire hits only (one a second inside)", "as hits on others"),
    ("deaths to Combustion", "tg_death rows with the killing spell and place", "as hits on others; n is tiny"),
)


def informative_ticks(pulls: list[dict], rule: HR.CurrentRule, runs: int = 64, seed: int = 3) -> dict | None:
    """Not a gate: the current rule's debuff ticks per carry for the pulls' measured bot carriers, at every recorded
    cast with the raid standing (their real cast is mostly unknown), against the measured bot ticks per carry."""
    rows, preds = [], []
    measured_apps = measured_ticks = 0
    for pull in pulls:
        carriers = {g: m for g, m in pull["members"].items() if g != A.OWNER_GUID and m["comb_apps"]}
        if not carriers:
            continue
        measured_apps += sum(m["comb_apps"] for m in carriers.values())
        measured_ticks += sum(m["comb_ticks"] for m in carriers.values())
        for lay in HR.layouts_from_pulls([pull]):
            for g in carriers:
                if g not in lay.guids or not lay.alive[lay.guids.index(g)]:
                    continue
                idx = lay.guids.index(g)
                m, st = HR.evaluate(rule, [lay], runs=runs, seed=seed, casts=1, difficulty=_diff(pull),
                                    targets=np.full((runs, 1), idx), trajectories=True, until_drop=True)
                done = st.landed & ~np.isnan(st.drop_at)
                ticks = float((st.stacks[done] - 1).mean()) if done.any() else None
                rows.append({"cast_s": lay.cast_s, "carrier": "bot", "predicted_ticks": ticks,
                             "measured_ticks": pull["members"][g]["comb_ticks"],
                             "carry_s": m.carry_s})
                if ticks is not None:
                    preds.append(ticks)
    if not rows or not measured_apps:
        return None
    pred = float(np.mean(preds))
    meas = measured_ticks / measured_apps
    return {"note": "informative only, not a gate check: the measured carries' cast times are unknown",
            "measured_bot_carries": measured_apps, "measured_bot_ticks": measured_ticks,
            "measured_ticks_per_carry": round(meas, 3), "predicted_ticks_per_carry": round(pred, 3),
            "ratio": round(pred / meas, 3) if meas else None, "layouts_x_carriers": len(rows),
            "predicted_min_max": [round(min(preds), 3), round(max(preds), 3)] if preds else None}


def pull_difficulty(pull: dict) -> str | None:
    """The encounter rules a stored pull ran under, one of H.DIFFICULTIES: 10 or 25 by its size, heroic for the map
    difficulties 2 and 3 (the recorder writes the size, 10 or 25, and the map's spawn mode, 0-3). None when either
    cannot be read: the gate and the comparison both read a pull's difficulty here, and neither defaults it."""
    size, mode = pull.get("size"), pull.get("difficulty")
    if size not in (10, 25) or mode not in (0, 1, 2, 3):
        return None
    return ("25" if size == 25 else "10") + ("h" if mode in (2, 3) else "")


def _diff(pull: dict) -> str:
    diff = pull_difficulty(pull)
    if diff is None:
        raise ValueError(f"pull {pull.get('id')}: its difficulty cannot be read (size {pull.get('size')!r}, "
                         f"difficulty {pull.get('difficulty')!r})")
    return diff


# --- the combat-log gate ------------------------------------------------------------------------------------------

N_MIN = 10            # a count check is informative once its simulated or measured total reaches this
P_MIN = 0.05          # below N_MIN, an exact two-sided Poisson test of the measured count against the simulated mean
MIN_INDEPENDENT = 2   # held-out checks that do not follow from carry time, informative and within 2x, for PASSED
MIN_LOG_CARRIES = 6   # replayable bot carries, summed over every logged pull (the pooled total), before any gating
MIN_LINKED = 0.8      # share of the replayed carries whose fire is linked for the fire checks to count
BLAST_WINDOW_S = 1.0
BIRTH_WINDOW_S = (-0.1, 0.6)  # the npc's own auras land on the drop's map update
ENDING_WINDOW_S = 0.3  # a death or a twilight entry this close to the removal ended the debuff
SPATIAL_TOL = 12.0     # yards: 1 Hz tracks of a carrier on Nitro Boosts and of the bodies its fire burnt
METEOR_GAP_S = 55.0    # longer between two logged meteors, past the recorder's window, may hide a missing line
METEOR_FIRST_S = 25.0  # the first Meteor Strike comes 20-25 s into the pull
METEOR_SLACK_S = 5.0   # ... or a little later while Halion finishes a breath
PHASE_TWO_DELAY_S = 10.0  # Twilight Phasing also delays every physical event 10 s (boss_halion.cpp DelayEvents)
DOT_EXPIRY_S = 29.5
CALIBRATION_GRID = {"react_extra_s": (0.0, 0.3, 0.6, 1.0, 1.5), "hold_p": (0.0, 0.25, 0.5)}
LOG_CALIBRATION = ("log: carry time, median s", "log: carry time, p90 s")
HITS = "log: hits on others (blast + fire), total"
SELF = "log: fire ticks on the carrier, total"
HITS_RULE = "log: hits on others (blast + fire), total, whole raid under the rule"
TICKS = "log: debuff ticks during the carry, total"
# Held out, not a consequence of carry time (unlike TICKS), and each judged against its own measured number. HITS_RULE
# is judged against the same measured hits as HITS, so it can fail the gate but never counts toward MIN_INDEPENDENT.
INDEPENDENT = (HITS, SELF)


def _window_ms(pull: dict, next_start_ms: int | None = None) -> tuple[int, int]:
    """The log window read for a pull: from 2 s before its start to 2 s after its end, or to 2 s before the next
    pull's start when that comes sooner. Its end is every carry's observation cutoff, on both sides of the gate."""
    hi = pull["end_ms"] + 2000
    if next_start_ms is not None:
        hi = min(hi, next_start_ms - 2000)
    return pull["start_ms"] - 2000, hi


def _pull_events(pull: dict, log: dict, next_start_ms: int | None = None) -> list:
    lo, hi = _window_ms(pull, next_start_ms)
    return [[(e[0] - pull["start_ms"]) / 1000.0, *e[1:]] for e in log["events"] if lo <= e[0] <= hi]


def observed_until(pull: dict, next_start_ms: int | None = None) -> float:
    """The observation cutoff in pull seconds: the end of the window `_pull_events` reads. Nothing after it is in the
    measured counts, and the replays simulate nothing after it either."""
    return (_window_ms(pull, next_start_ms)[1] - pull["start_ms"]) / 1000.0


def poisson_p(obs: int, mu: float) -> float:
    """Exact two-sided Poisson test of a count `obs` against the mean `mu`: the probability of every count no more
    likely than `obs`."""
    obs = int(round(obs))
    if mu <= 0:
        return 1.0 if obs == 0 else 0.0

    def pmf(k):
        return math.exp(k * math.log(mu) - mu - math.lgamma(k + 1))

    limit = pmf(obs) * (1 + 1e-7)
    top = int(mu + 20 * math.sqrt(mu) + 20 + obs)
    return min(1.0, sum(p for p in (pmf(k) for k in range(top + 1)) if p <= limit))


def count_check(sim: float | None, obs: int | None, role: str, *, n: int, why_unavailable: str = "") -> dict:
    """A count check in one of four states: informative (max(sim, obs) >= N_MIN, judged within 2x), uninformative
    (both under N_MIN, judged by the exact Poisson test), failed, or unavailable (not judged)."""
    out = {"role": role, "simulated": None if sim is None else round(float(sim), 3), "measured": obs, "carries": n}
    if why_unavailable or sim is None or obs is None:
        out.update(state="unavailable", within=None, why=why_unavailable or "no data")
        return out
    if max(sim, obs) >= N_MIN:
        r = sim / obs if obs else None
        ok = r is not None and 1 / FACTOR <= r <= FACTOR
        out.update(state="informative" if ok else "failed", within=ok, ratio=None if r is None else round(r, 3))
    else:
        p = poisson_p(obs, sim)
        out.update(state="uninformative" if p >= P_MIN else "failed", within=p >= P_MIN, poisson_p=round(p, 4))
    return out


def ratio_check(sim: float | None, obs: float | None, role: str) -> dict:
    r = None if sim is None or not obs else sim / obs
    ok = r is not None and 1 / FACTOR <= r <= FACTOR
    return {"role": role, "simulated": None if sim is None else round(float(sim), 3),
            "measured": None if obs is None else round(float(obs), 3), "ratio": None if r is None else round(r, 3),
            "state": "informative" if ok else "failed", "within": ok}


def verdict(checks: dict, independent=INDEPENDENT, more: dict | None = None) -> tuple[str, bool]:
    """FAILED if any judged check fails; PASSED only if, besides, at least MIN_INDEPENDENT of the held-out checks
    that do not follow from the calibration target are informative and within 2x; otherwise INCONCLUSIVE (data)."""
    if any(c["state"] == "failed" for c in checks.values()):
        return "FAILED (kill: fidelity)", False
    good = [k for k in independent if k in checks and checks[k]["state"] == "informative"]
    if len(good) >= MIN_INDEPENDENT:
        return "PASSED", True
    need = sorted((more or {}).values())
    if len(need) >= MIN_INDEPENDENT and math.isfinite(need[MIN_INDEPENDENT - 1]) and need[MIN_INDEPENDENT - 1] > 0:
        return f"INCONCLUSIVE (data): ~{int(need[MIN_INDEPENDENT - 1])} more bot carries", False
    return "INCONCLUSIVE (data): no informative independent check is in reach at these rates", False


def more_carries(sim_total: float, obs_total: float, n: int) -> float:
    """Bot carries still needed for this count to reach N_MIN at its present rate per carry."""
    rate = max(sim_total, obs_total) / n if n else 0.0
    return max(0, math.ceil(N_MIN / rate) - n) if rate > 0 else math.inf


# --- reading the log ---------------------------------------------------------------------------------------------

def realm_spans(events: list, heroic: bool, start_s: float = -2.0, end_s: float = 1e9,
                phase2_start: float | None = None) -> dict:
    """guid -> [(from, to, inferred, unbounded)] in the twilight realm. An APPLIED without its REMOVED ends at that
    member's next physical-only event (Combustion on it, a blast or meteor on it, normal fire on it); a REMOVED
    without its APPLIED starts at the member's last such event, and never before its previous REMOVED. Spans so closed
    are flagged inferred; an inferred span that finds no closing event runs to `end_s` and is flagged unbounded, and so
    is one that finds no opening event (no earlier REMOVED, no evidence) at its start. Pass events that run past the
    pull's end (realm_events) so a phase-3 span still open at a kill (the core removes 74807 only at the exit portal or
    once the encounter is over) closes on the member's next REMOVED or physical-only event. Nobody can be in the
    twilight realm before Twilight Phasing, so with `phase2_start` an inferred start is never earlier than it."""
    evidence: dict[int, list] = {}
    for s, kind, spell, src, dst, extra in events:
        if dst <= 0:
            continue
        if ((spell == COMBUSTION and kind == "AURA_APPLIED") or (spell == EXPLOSION and kind in ("DAMAGE", "MISSED"))
                or (spell == METEOR_CAST and kind == "CAST_SUCCESS")
                or (not heroic and spell in FIRE and kind in ("DAMAGE", "MISSED"))):
            evidence.setdefault(dst, []).append(s)

    def after(g, a, limit):
        later = [e for e in evidence.get(g, []) if a < e < limit]
        return min(later) if later else None

    spans: dict[str, list] = {}
    open_: dict[int, float] = {}
    last_removed: dict[int, float] = {}
    for s, kind, spell, src, dst, extra in events:
        if spell != TWILIGHT_REALM or dst <= 0:
            continue
        if kind == "AURA_APPLIED":
            if dst in open_:
                a = open_.pop(dst)
                z = after(dst, a, s)
                spans.setdefault(str(dst), []).append((a, s if z is None else z, True, False))
            open_[dst] = s
        elif kind == "AURA_REMOVED":
            if dst in open_:
                spans.setdefault(str(dst), []).append((open_.pop(dst), s, False, False))
            else:
                floor = last_removed.get(dst, start_s)
                if phase2_start is not None:  # the twilight realm opens at Twilight Phasing
                    floor = max(floor, phase2_start)
                before = [e for e in evidence.get(dst, []) if floor <= e < s]
                # with neither an earlier REMOVED nor any evidence, its start is as open as an unclosed end
                open_start = not before and dst not in last_removed
                spans.setdefault(str(dst), []).append((max(before) if before else floor, s, True, open_start))
            last_removed[dst] = s
    for dst, a in open_.items():
        z = after(dst, a, end_s)
        spans.setdefault(str(dst), []).append((a, end_s if z is None else z, True, z is None))
    return spans


def in_twilight(spans: dict, guid: str, s: float) -> bool:
    return any(a <= s < z for a, z, *_ in spans.get(guid, []))


def unbounded_at(spans: dict, guids, s: float) -> list[str]:
    """The members among `guids` whose realm at `s` rests on an unbounded inferred span."""
    return [g for g in guids if any(a <= s < z for a, z, _, unbounded in spans.get(g, []) if unbounded)]


def _realm_events(pull: dict, log: dict, next_start_ms: int | None = None) -> list:
    """The log from the pull's start to the next pull's start (less 2 s), or to the log's end, in pull seconds: realm
    spans are inferred over it, so they close on events after the pull (then are read only inside it), but never on
    a later pull's lines. A span still open at that cut stays unbounded."""
    lo = pull["start_ms"] - 2000
    hi = math.inf if next_start_ms is None else next_start_ms - 2000
    return [[(e[0] - pull["start_ms"]) / 1000.0, *e[1:]] for e in log["events"] if lo <= e[0] < hi]


def pull_realms(pull: dict, source: list) -> dict:
    """Every member's twilight spans over `source` (the pull's events, or realm_events past its end), floored at
    Twilight Phasing when phase 2 is seen: the one reading both the measured side and the replays use."""
    p2 = phase_two(pull, source)
    return realm_spans(source, _diff(pull).endswith("h"), phase2_start=None if p2 is None else p2[0])


def _realm_clock(spans: dict, guids: list, n: int, b: int, origin: float):
    """realm(t) -> (twilight, unknown), each (b, n), at replay second t (pull second origin + t): who stands in the
    twilight realm by the logged or inferred spans, and who rests on an unbounded one (realm unknown)."""
    rows = [(j, a, z, unbounded) for j, g in enumerate(guids) for a, z, _, unbounded in spans.get(g, [])]

    def realm(t: float):
        s = origin + t
        twi = np.zeros(n, dtype=bool)
        unk = np.zeros(n, dtype=bool)
        for j, a, z, unbounded in rows:
            if a <= s < z:
                twi[j] = True
                unk[j] |= unbounded
        return np.repeat(twi[None], b, 0), np.repeat(unk[None], b, 0)

    return realm


def _realm_unknown(c: dict) -> bool:
    """A bot carry left unjudged only because a living member's realm at its start is unbounded (one already out by
    the owner's hand, a death or the twilight realm is not counted here)."""
    return bool(c.get("realm_unbounded")) and not c["owner"] and c["how"] not in ("death", "twilight")


def _alive_at_s(pull: dict, guid: str, s: float) -> bool:
    track = pull["tracks"].get(guid)
    at = A._at(track, s) if track else None
    return at is not None and (at[2] is None or at[2] > 0)


def phase_two(pull: dict, events: list) -> tuple[float, float | None] | None:
    """(start, end) of phase 2 in pull seconds, when the physical Halion is phased out and casts nothing: from its
    Twilight Phasing (74808, in the log or the recorder's cast list) to the phasing's removal or Twilight Division
    (75063) in the log; the end is None when the log does not show it. None when no phase 2 is seen."""
    start = [s for s, kind, spell, src, dst, extra in events if spell == TWILIGHT_PHASING]
    start += [s for spell, s in pull.get("casts", []) if spell == TWILIGHT_PHASING]
    if not start:
        return None
    p0 = min(start)
    end = [s for s, kind, spell, src, dst, extra in events if s > p0 and (
        (spell == TWILIGHT_PHASING and kind == "AURA_REMOVED") or spell == TWILIGHT_DIVISION)]
    return p0, (min(end) if end else None)


def logged_meteors(pull: dict, events: list) -> list[tuple[float, bool | None]]:
    """Every Meteor Strike in the log (its cast's second, in log order) and whether it moves the RS ping-pong: its
    target's tracked place at the cast away from both RS tank spots (H.meteor_flips, the arena's own rule). None when
    its target is not logged or not tracked."""
    out = []
    for s, kind, spell, src, dst, extra in events:
        if spell != METEOR_CAST or kind != "CAST_SUCCESS":
            continue
        track = pull["tracks"].get(str(dst)) if dst > 0 else None
        at = A._at(track, s) if track else None
        out.append((s, None if at is None else
                    bool(H.meteor_flips(np.array([at[0] - H.HOME[0], at[1] - H.HOME[1]])))))
    return out


def parity_at(pull: dict, events: list, second: float,
              meteors: list | None = None) -> tuple[int | None, str]:
    """The RS meteor ping-pong's parity at `second` and how it is known. Each meteor whose target stood away from
    both RS tank spots flips it. Unknown (None) when:
    - the recorder and the log count different meteors over [0, min(second, the recorder's last cast)];
    - past the first meteor's time (plus slack) the log's first meteor is later than that, or there is none;
    - past the recorder's window, a gap between logged meteors (counted from the pull's start, phase 2 left out)
      could hide one, or phase 2 began but its end is not logged;
    - a meteor's target is not logged or not tracked.
    `meteors` is logged_meteors(pull, events), when the caller already holds it."""
    logged = [m for m in (logged_meteors(pull, events) if meteors is None else meteors) if m[0] < second]
    capped = pull.get("boss_casts", BOSS_CAST_CAP) >= BOSS_CAST_CAP
    last = max((s for _, s in pull.get("casts", [])), default=0.0)
    window = min(second, last) if capped else second
    rec = sum(1 for s in pull.get("meteor_casts", []) if s < window)
    log_n = sum(1 for s, _ in logged if s < window)
    if rec != log_n:
        return None, f"recorder {rec} meteors, log {log_n} over the first {window:g} s"
    first_by = METEOR_FIRST_S + METEOR_SLACK_S
    if second > first_by and (not logged or logged[0][0] > first_by):
        return None, f"no meteor logged by {first_by:g} s"
    if second > window:
        times = [0.0] + [s for s, _ in logged] + [second]
        phase2 = phase_two(pull, events)
        if phase2 is not None and phase2[1] is None and second > phase2[0]:
            # where phase 3 began is not logged: a missing meteor after it could not be told from phase 2's silence
            return None, "phase 2's end not logged"

        def quiet(a, b):  # the time between two logged meteors less the phase-2 window, when no meteor can fall
            if phase2 is None or phase2[1] is None:  # (an unlogged end matters only past its start: refused above)
                return b - a
            p0, p1 = phase2
            return (b - a) - max(0.0, min(b, p1 + PHASE_TWO_DELAY_S) - max(a, p0))

        if any(b > window and quiet(a, b) > METEOR_GAP_S for a, b in zip(times, times[1:])):
            return None, "a gap between logged meteors past the recorder's window"
    if any(flips is None for _, flips in logged):
        return None, "a meteor target not logged or not tracked"
    return sum(flips for _, flips in logged) % 2, "log"


def _parity_clock(pull: dict, events: list, origin: float, b: int, meteors: list | None = None):
    """parity(t) -> (values (b,), parity, how): the RS ping-pong's parity in each of b runs at replay second t (pull
    second origin + t), with parity_at's reading there. Read it forward, before each step. Where the log knows the
    parity (parity_at), every run holds it. Where it does not, each run keeps its own value, and every logged meteor
    passed since the last reading flips it when the meteor would flip the log's (logged_meteors, the arena's
    meteor_flips with its skips at both RS tank spots). Unknown at the start, run r starts on r % 2, as before; a
    logged meteor whose target cannot be placed (either outcome possible) splits the runs once more, on the next bit
    of the run's index. A reading that turns unknown without such a meteor (a meteor the log may have missed, an
    unlogged phase 3) names no moment to apply anything at: each run keeps its value."""
    meteors = logged_meteors(pull, events) if meteors is None else meteors
    events = [e for e in events if e[2] in (TWILIGHT_PHASING, TWILIGHT_DIVISION)]  # what else parity_at reads
    ahead = [m for m in meteors if m[0] >= origin]
    runs = np.arange(b)
    par0, _ = parity_at(pull, events, origin, meteors=meteors)
    now = {"t": -math.inf, "next": 0, "bit": 0 if par0 is not None else 1,
           "values": np.full(b, par0) if par0 is not None else runs % 2}

    def parity(t: float):
        if t < now["t"]:
            raise ValueError("the parity clock reads forward only")
        s = origin + t
        values, bit, j = now["values"], now["bit"], now["next"]
        while j < len(ahead) and ahead[j][0] < s:  # parity_at counts a meteor once past its second
            flips = ahead[j][1]
            if flips is None:
                values, bit = values ^ ((runs >> bit) & 1), bit + 1
            elif flips:
                values = values ^ 1
            j += 1
        par, how = parity_at(pull, events, s, meteors=meteors)
        if par is not None:
            values, bit = np.full(b, par), 0
        now.update(t=t, next=j, bit=bit, values=values)
        return values.copy(), par, how

    return parity


def carries_from_log(pull: dict, events: list, realm_events: list | None = None,
                     observed_until_s: float | None = None) -> list[dict]:
    """Every Fiery Combustion carry in a logged pull: its carrier, when it began and ended, the mark's stack at the
    end, how it ended (the bots' removal, a dispel, expiry, death, the twilight realm), the blast's victims, who stood
    in the twilight realm at its start and every member's realm spans for the replay (from `realm_events`, the log
    past the pull's end, else `events`), its observation cutoff (`observed_until_s`, the end of the window `events`
    were read over; by default the pull's end + 2 s) and whether its fire outlived it, and the fire it left with its
    ticks on others and on the carrier (see link_fires)."""
    cut = observed_until(pull) if observed_until_s is None else observed_until_s
    carries, open_, orphans = [], {}, 0
    for s, kind, spell, src, dst, extra in events:
        if dst <= 0:
            continue
        if spell == COMBUSTION and kind == "AURA_APPLIED":
            orphans += dst in open_  # applied again with no removal between: a drop the log missed
            open_[dst] = {"carrier": str(dst), "applied_s": s, "stacks": None, "ticks": 0}
        elif spell == COMBUSTION and kind == "PERIODIC_DAMAGE" and dst in open_:
            open_[dst]["ticks"] += 1
        elif spell == MARK and kind in ("AURA_APPLIED", "AURA_APPLIED_DOSE") and dst in open_:
            open_[dst]["stacks"] = 1 if kind == "AURA_APPLIED" else int(extra)
        elif spell == COMBUSTION and kind == "AURA_REMOVED" and dst in open_:
            c = open_.pop(dst)
            c["removed_s"] = s
            c["stacks"] = c["stacks"] or 1 + c["ticks"]
            carries.append(c)

    def near(kind_ok, g, t):
        return any(kind_ok(e) and e[4] == g and abs(e[0] - t) <= ENDING_WINDOW_S for e in events)

    for c in carries:
        g = int(c["carrier"])
        t = c["removed_s"]
        c["owner"] = c["carrier"] == A.OWNER_GUID
        c["dispelled"] = near(lambda e: e[1] == "DISPEL" and e[5] in (COMBUSTION, MARK), g, t)
        died = near(lambda e: e[1] == "UNIT_DIED", g, t)
        twilight = near(lambda e: e[2] == TWILIGHT_REALM and e[1] == "AURA_APPLIED", g, t)
        c["how"] = ("death" if died else "twilight" if twilight else "dispel" if c["dispelled"]
                    else "expiry" if t - c["applied_s"] >= DOT_EXPIRY_S else "removed")
        c["blast_victims"] = sorted({str(e[4]) for e in events
                                     if e[2] == EXPLOSION and e[1] in ("DAMAGE", "MISSED") and e[3] == g
                                     and e[4] > 0 and e[4] != g and -0.05 <= e[0] - t <= BLAST_WINDOW_S})
    orphans += len(open_)  # applied and never removed in the pull
    spans = pull_realms(pull, realm_events if realm_events is not None else events)
    inferred = sum(1 for v in spans.values() for span in v if span[2])
    tracked = list(pull["tracks"])
    for c in carries:
        s0 = c["applied_s"]
        c["twilight_at_start"] = [g for g in tracked if in_twilight(spans, g, s0)]
        # a living member whose realm at the start is only a guess with no bound: the carry is not judged
        c["realm_unbounded"] = unbounded_at(spans, [g for g in tracked if _alive_at_s(pull, g, s0)], s0)
        c["realm_spans"] = spans  # the replay reads every member's realm from these at each step
        c["observed_until_s"] = cut
        c["fire_past_window"] = c["removed_s"] + H.FIRE_LIFE > cut  # its fire could still tick after the cutoff
        # the logger in the twilight realm at this drop (its birth window included): no order link for this carry
        lo, hi = c["removed_s"] + BIRTH_WINDOW_S[0], c["removed_s"] + BIRTH_WINDOW_S[1]
        c["order_refused_carry"] = any(a <= hi and z >= lo for a, z, *_ in spans.get(A.OWNER_GUID, []))
    refused = order_refusal(pull, events, orphans)
    for c in carries:
        c["order_refused"] = refused
        c["realm_inferred_spans"] = inferred  # the pull's count, over the same events the carries' realms use
    link_fires(pull, events, carries, allow_order=not refused)
    return carries


def _fire_npcs(events: list) -> dict:
    npcs: dict[int, dict] = {}
    for s, kind, spell, src, dst, extra in events:
        if spell in FIRE and kind in ("DAMAGE", "MISSED") and src < 0:
            npcs.setdefault(src, {"birth": None, "stack": None, "ticks": []})["ticks"].append((s, dst))
        elif spell in (NPC_PERIODIC, SCALE_AURA) and dst < 0 and kind in ("AURA_APPLIED", "AURA_APPLIED_DOSE"):
            n = npcs.setdefault(dst, {"birth": None, "stack": None, "ticks": []})
            n["birth"] = s if n["birth"] is None else min(n["birth"], s)
            if spell == SCALE_AURA and kind == "AURA_APPLIED_DOSE":
                n["stack"] = max(n["stack"] or 0, int(extra))
    return npcs


def _drop_point(pull: dict, c: dict):
    track = pull["tracks"].get(c["carrier"])
    at = A._at(track, c["removed_s"]) if track else None
    return None if at is None else (at[0], at[1])


def _feasible(pull: dict, c: dict, npc: dict) -> bool:
    """Could this fire (seen only through its ticks) be this carry's: its ticks inside its life, and every body it
    burnt standing near where the carrier dropped."""
    ticks = npc["ticks"]
    if not ticks:
        return False
    first, last = ticks[0][0] - c["removed_s"], ticks[-1][0] - c["removed_s"]
    if not (H.FIRE_EVERY - 0.1 <= first and last <= H.FIRE_LIFE + 1.5):
        return False
    drop = _drop_point(pull, c)
    if drop is None:
        return True
    reach = float(H.fire_radius(c["stacks"])) + SPATIAL_TOL
    for s, dst in ticks:
        track = pull["tracks"].get(str(dst)) if dst > 0 else None
        at = A._at(track, s) if track else None
        if at is not None and math.hypot(at[0] - drop[0], at[1] - drop[1]) > reach:
            return False
    return True


def _max_monotone(feasible: list[list[bool]]) -> int:
    k = len(feasible)
    m = len(feasible[0]) if k else 0
    dp = [[0] * (m + 1) for _ in range(k + 1)]
    for i in range(1, k + 1):
        for j in range(1, m + 1):
            dp[i][j] = max(dp[i - 1][j], dp[i][j - 1], dp[i - 1][j - 1] + feasible[i - 1][j - 1])
    return dp[k][m]


def order_refusal(pull: dict, events: list, orphans: int = 0) -> str:
    """Why summon-order links cannot be trusted anywhere in this pull ('' when they can): the log holds fewer
    Combustion applications than the recorder, or a logged application has no removal; either way a drop is missing
    from the log and its fire's ticks would be taken for another carry's. (A carry dropped while the logger was in
    the twilight realm loses its own order link only: `order_refused_carry`.)"""
    why = []
    cons = _consistency(pull, events)
    if cons["log"]["applications"] < cons["tg"]["applications"]:
        why.append(f"the log has {cons['log']['applications']} Combustion applications, the recorder "
                   f"{cons['tg']['applications']}")
    if orphans:
        why.append(f"{orphans} Combustion applied with no removal logged (a missed drop)")
    return "; ".join(why)


def link_fires(pull: dict, events: list, carries: list[dict], allow_order: bool = True) -> None:
    """Link each carry to the fire npc it summoned, and count that fire's ticks (`fire_other`, `fire_self`).

    First by the npc's own birth auras (74629, 70507 on itself) on the drop's update, matched on time and, when the
    log carries 70507's dose, on the mark's stack. Then, unless `allow_order` is off (order_refusal), for fires seen
    only by their ticks, in summon order (spawn counters rise with each summon): a monotone matching of carries in
    drop order to npcs in spawn order, over feasible pairs, keeping only links every maximum matching shares. A carry
    left unlinked is unknown on both sides of the fire checks (`fire_linked` False, its fire counts None)."""
    npcs = _fire_npcs(events)
    for c in carries:
        c.update(fire_linked=False, fire_link=None, fire_npc=None, fire_other=None, fire_self=None)
    taken: dict[int, int] = {}
    for npc_id, n in npcs.items():
        if n["birth"] is None:
            continue
        cands = [i for i, c in enumerate(carries)
                 if BIRTH_WINDOW_S[0] <= n["birth"] - c["removed_s"] <= BIRTH_WINDOW_S[1]
                 and (n["stack"] is None or n["stack"] == c["stacks"])]
        if len(cands) == 1:
            i = cands[0]
            taken[i] = 0 if i in taken else npc_id  # two npcs claiming one carry: neither is trusted
    links = {i: (npc, "birth") for i, npc in taken.items() if npc}
    # the rest, in summon order
    fixed = sorted((carries[i]["removed_s"], -npc) for i, (npc, _) in links.items())
    free_c = [i for i in sorted(range(len(carries)), key=lambda i: carries[i]["removed_s"]) if i not in links]
    used = {npc for npc, _ in links.values()}
    free_n = sorted((i for i, n in npcs.items() if i not in used and n["birth"] is None), key=lambda i: -i)

    def consistent(c, npc):
        return all((carries[c]["removed_s"] < t) == (-npc < counter) for t, counter in fixed)

    feas = [[consistent(c, f) and _feasible(pull, carries[c], npcs[f]) for f in free_n] for c in free_c]
    best = _max_monotone(feas) if allow_order and free_c and free_n else 0
    if best:
        # one maximum matching, then keep only the pairs every maximum matching needs
        k, m = len(free_c), len(free_n)
        dp = [[0] * (m + 1) for _ in range(k + 1)]
        for i in range(1, k + 1):
            for j in range(1, m + 1):
                dp[i][j] = max(dp[i - 1][j], dp[i][j - 1], dp[i - 1][j - 1] + feas[i - 1][j - 1])
        pairs, i, j = [], k, m
        while i and j:
            if feas[i - 1][j - 1] and dp[i][j] == dp[i - 1][j - 1] + 1:
                pairs.append((i - 1, j - 1))
                i, j = i - 1, j - 1
            elif dp[i][j] == dp[i - 1][j]:
                i -= 1
            else:
                j -= 1
        for a, b in pairs:
            feas[a][b] = False
            forced = _max_monotone(feas) < best
            feas[a][b] = True
            # a carry dropped while the logger was in the twilight realm takes part in the matching (its fire must
            # not go to another) but never takes an order link itself
            if forced and not carries[free_c[a]].get("order_refused_carry"):
                links[free_c[a]] = (free_n[b], "order")
    for i, (npc_id, how) in links.items():
        c = carries[i]
        g = int(c["carrier"])
        ticks = npcs[npc_id]["ticks"]
        c.update(fire_linked=True, fire_link=how, fire_npc=npc_id,
                 fire_self=sum(1 for s, dst in ticks if dst == g),
                 fire_other=sum(1 for s, dst in ticks if dst > 0 and dst != g))


def _track_arrays(pull: dict, guids: list, start: float, steps: int, dt: float, n: int = A.MAX_AGENTS):
    """Positions (T, n, 2) yards from Halion's home and presence (T, n) of these members from `start` on (slots
    past the members stand far away, absent)."""
    t = start + dt * np.arange(steps + 1)
    pos = np.full((len(t), n, 2), 1000.0)
    alive = np.zeros((len(t), n), dtype=bool)
    for j, g in enumerate(guids):
        tr = np.asarray(pull["tracks"].get(g, []), dtype=float) if pull["tracks"].get(g) else None
        if tr is None or not len(tr):
            continue
        pos[:, j, 0] = np.interp(t, tr[:, 0], tr[:, 1]) - H.HOME[0]
        pos[:, j, 1] = np.interp(t, tr[:, 0], tr[:, 2]) - H.HOME[1]
        hp = np.where(np.isnan(tr[:, 3]), 100.0, tr[:, 3])
        alive[:, j] = (np.interp(t, tr[:, 0], hp) > 0) & (t >= tr[0, 0] - 1) & (t <= tr[-1, 0] + 1)
    return pos, alive


def replayable(pull: dict, carries: list[dict]) -> list[dict]:
    """The bot carries a replay can judge: not the owner's, not ended by a death or the twilight realm (the bot did
    not choose that drop), not resting on an unbounded inferred twilight span for anyone's realm at its start, and
    the carrier tracked at its start."""
    out = []
    for c in carries:
        if c["owner"] or c["how"] in ("death", "twilight") or c.get("realm_unbounded"):
            continue
        lay = A.layout_at(pull, c["applied_s"])
        if lay is not None and c["carrier"] in lay.guids:
            out.append(c)
    return out


def replay_carries(rule, pull: dict, carries: list[dict], events: list, *, runs: int = 32, seed: int = 11,
                   crowd: str = "tracks", dt: float = H.DT, until_drop: bool = False, only=None) -> list[dict]:
    """Replay each replayable bot carry (or those in `only`) on the pull's real layout at its start, the earlier
    fires still burning: the carrier under `rule`, everyone else either following its recorded track
    (`crowd="tracks"`: the carrier's choices against the real raid) or under `rule` too (`crowd="rule"`). Each
    carry's episode holds exactly that carry and its earlier fires, nothing else.

    Every member's realm follows its logged or inferred twilight spans at each step (`realm_spans`, read by
    carries_from_log with the measured side's window, cut and floor), so a member leaving the twilight realm mid-fire
    can be burnt and one entering it cannot; one whose realm rests on an unbounded span at a step counts no hit the
    realm decides (H.State.unknown). Nothing after the carry's observation cutoff (`observed_until_s`, the end of the
    log window the measured counts come from) is simulated: a run whose drop would fall after it adds no drop, blast or
    fire and stays out of carry time and ticks, as the log holds only carries whose removal it shows. The RS spot in
    use follows the logged meteors through the replay (_parity_clock, read before each step), as the live script's
    ping-pong flips when a marker is placed mid-carry. Returns per carry the simulated means over `runs`; the parity at
    the carry's logged drop and how it is known (`parity`, `parity_how`, the measured drop distance's reading too);
    the median drop distance from the spot each run had in force at its own drop (`drop_dist`); and whether the cutoff
    stopped it with its debuff or fire still live in a run (`truncated`). `until_drop` stops each replay once every
    run has dropped (carry time and ticks only)."""
    diff = _diff(pull)
    fallback = None
    out = []
    rng = np.random.default_rng(seed)
    meteors = logged_meteors(pull, events)
    for c in (only if only is not None else replayable(pull, carries)):
        lay = HR.to_local(A.layout_at(pull, c["applied_s"])).padded()
        guids = lay.guids
        n = len(lay.role)
        prior = [p for p in carries if p is not c and c["applied_s"] - H.FIRE_LIFE < p["removed_s"] <= c["applied_s"]]
        b = runs
        parity = _parity_clock(pull, events, c["applied_s"], b, meteors)
        k = 1 + len(prior)
        pos, role = np.repeat(lay.pos[None], b, 0), np.repeat(lay.role[None], b, 0)
        alive, bot = np.repeat(lay.alive[None], b, 0), np.repeat(lay.bot[None], b, 0)
        tanks = np.flatnonzero((lay.role == 0) & lay.alive)
        tank = tanks[np.argmin(np.hypot(*(lay.pos[tanks] - np.asarray(H.TANK_SPOT)).T))] if len(tanks) else 0
        ep = H.draw_episode(rng, role, alive, bot, casts=k, meteors=False, tank=np.full(b, tank))
        ep.cast_at[:, 1:] = np.inf  # no cast but this carry's: the earlier ones are seeded as fires below
        ep.target[:, 0] = guids.index(c["carrier"])
        ep.parity0 = parity(0.0)[0]  # the arena's meteors are off: the clock sets each run's parity every step
        st = H.new_state(pos, role, alive, bot, ep, diff, t0=0.0)
        spans = c.get("realm_spans")
        if spans is None:  # a carry not read by carries_from_log: the same reading over `events`
            fallback = pull_realms(pull, events) if fallback is None else fallback
            spans = fallback
        realm = _realm_clock(spans, guids, n, b, c["applied_s"])
        st.twilight, st.unknown = realm(0.0)
        for j, p in enumerate(prior, start=1):
            drop = _drop_point(pull, p)
            if drop is None:
                continue
            mask = np.zeros((b, k), dtype=bool)
            mask[:, j] = True
            if p["carrier"] in guids:
                ep.target[:, j] = guids.index(p["carrier"])
            center = np.zeros((b, k, 2))
            center[:, j] = (drop[0] - H.HOME[0], drop[1] - H.HOME[1])
            H.seed_fires(st, mask, center, np.full((b, k), p["stacks"]),
                         np.full((b, k), p["removed_s"] - c["applied_s"]))
        steps = int(np.ceil(H.stop_time(st) / dt)) + 1
        if crowd == "tracks":
            tpos, talive = _track_arrays(pull, guids, c["applied_s"], steps, dt, n)
            free = np.ones(n, dtype=bool)
            free[guids.index(c["carrier"])] = False
            st.free = np.repeat(free[None], b, 0) & np.repeat(lay.alive[None] | talive.any(0)[None], b, 0)
            st.lethal = False
        view = HR.make_view(st, dt)
        if hasattr(rule, "reset"):
            rule.reset(view, np.random.default_rng(rng.integers(1 << 62)), ep)
        i = 0
        stop = H.stop_time(st)
        cut = c.get("observed_until_s", observed_until(pull)) - c["applied_s"]  # in replay seconds
        cut_short = cut < stop
        end = cut if cut_short else stop
        at_drop = st.parity.copy()  # each run's parity in force when it dropped
        while st.t < end - 1e-9:
            h = min(dt, end - st.t) if cut_short else dt  # the last step ends on the cutoff
            st.twilight, st.unknown = realm(st.t)
            st.parity = parity(st.t)[0]
            view = HR.make_view(st, h)
            vel, drop_req = rule(view)
            if crowd == "tracks":  # a track's velocity over its whole step, so a shorter last step stops on it
                nxt = tpos[min(i + 1, len(tpos) - 1)][None]
                vel = np.where(st.free[..., None], (nxt - st.pos) / dt, vel)
                st.alive = np.where(st.free, talive[min(i, len(talive) - 1)][None], st.alive)
            undropped = np.isnan(st.drop_at[:, 0])
            H.advance(st, np.asarray(vel, dtype=float), drop_req, h)
            at_drop = np.where(undropped & ~np.isnan(st.drop_at[:, 0]), st.parity, at_drop)
            i += 1
            if until_drop and not np.isnan(st.drop_at[:, 0]).any():
                break
        live = st.landed[:, 0] & (st.carrying[:, 0] | (st.t < st.drop_at[:, 0] + H.FIRE_LIFE))
        truncated = bool(cut_short and st.t >= end - 1e-9 and live.any())
        done = ~np.isnan(st.drop_at[:, 0])
        spot = np.where(at_drop[:, None] == 0, np.asarray(H.SPOT_A), np.asarray(H.SPOT_B))
        drop_d = np.hypot(*(st.patch_c[:, 0] - spot).T)
        par, how = parity_at(pull, events, c["removed_s"], meteors=meteors)
        out.append({"carrier": c["carrier"], "applied_s": c["applied_s"], "carry_s": st.drop_at[done, 0].tolist(),
                    "ticks": float((st.stacks[done, 0] - 1).mean()) if done.any() else None,
                    "blast": float(st.expl_hits[:, 0].mean()), "fire_other": float(st.fire_hits_other[:, 0].mean()),
                    "fire_self": float(st.fire_hits_self[:, 0].mean()), "episode_casts": k,
                    "drop_dist": float(np.median(drop_d[done])) if done.any() else None,
                    "parity": par, "parity_how": how, "truncated": truncated,
                    "realm_unknown_hits": float(st.unknown_hits[:, 0].mean())})
    return out


def _measured_drop_dist(pull: dict, events: list, c: dict) -> float | None:
    """The logged drop's distance from the RS spot in force at the drop (None when the parity there is unknown)."""
    drop = _drop_point(pull, c)
    par, _ = parity_at(pull, events, c["removed_s"])
    if drop is None or par is None:
        return None
    spot = np.asarray(H.SPOT_A if par == 0 else H.SPOT_B)
    return float(np.hypot(drop[0] - H.HOME[0] - spot[0], drop[1] - H.HOME[1] - spot[1]))


def _carry_stats(sim: list[dict]):
    times = [t for r in sim for t in r["carry_s"]]
    return (float(np.median(times)) if times else None, float(np.quantile(times, 0.9)) if times else None)


def calibrate_log(sets: list, runs: int = 16, log=print) -> dict:
    """Fit the carrier's delay (react_extra_s, hold_p) to the judged carries' carry times (median and p90), pooled
    over every logged pull: `sets` is [(pull, carries, events, judged)], and the checks judge the same carries."""
    times = [c["removed_s"] - c["applied_s"] for _, _, _, judged in sets for c in judged]
    obs_med, obs_p90 = float(np.median(times)), float(np.quantile(times, 0.9))
    table = []
    for extra in CALIBRATION_GRID["react_extra_s"]:
        for hold in CALIBRATION_GRID["hold_p"]:
            rule = HR.CurrentRule(react_extra_s=extra, hold_p=hold)
            sim = [r for pull, carries, events, judged in sets if judged
                   for r in replay_carries(rule, pull, carries, events, runs=runs, crowd="tracks", until_drop=True,
                                           only=judged)]
            med, p90 = _carry_stats(sim)
            loss = sum(np.log(max(a or 1e-3, 1e-3) / max(b, 1e-3)) ** 2 for a, b in ((med, obs_med), (p90, obs_p90)))
            table.append({"react_extra_s": extra, "hold_p": hold, "carry_median": med, "carry_p90": p90,
                          "loss": round(float(loss), 4)})
            log(f"calibrate halion extra={extra} hold={hold} loss={loss:.3f} median={med} p90={p90}")
    best = min(table, key=lambda r: r["loss"])
    return {"best": best, "observed": {"carry_median": obs_med, "carry_p90": obs_p90, "carries": len(times)},
            "table": table, "near_best": sum(1 for r in table if r["loss"] < 0.05)}


COUNTS = ("obs_ticks", "sim_ticks", "obs_hits", "sim_hits", "sim_hits_rule", "obs_self", "sim_self", "obs_blast",
          "sim_blast", "sim_hits_all", "sim_self_all", "sim_unknown", "sim_unknown_rule")


def _pull_totals(judged: list[dict], sim: list[dict], full: list[dict]) -> dict:
    """One pull's measured and simulated totals over its judged carries (fire counts over its linked ones only), and
    how many of them the observation cutoff truncated: it fell while the measured fire, or a debuff or fire in a run
    of either replay, was still live. Those carries stay judged, every side counted up to the cutoff."""
    by = {(r["carrier"], r["applied_s"]): (r, f) for r, f in zip(sim, full)}
    linked = [c for c in judged if c["fire_linked"]]
    lr = [by[(c["carrier"], c["applied_s"])] for c in linked]
    return {
        "carries": len(judged), "linked": len(linked),
        "truncated": sum(1 for c in judged if c.get("fire_past_window")
                         or any(x.get("truncated") for x in by[(c["carrier"], c["applied_s"])])),
        "sim_unknown": sum(r.get("realm_unknown_hits", 0.0) for r, _ in lr),
        "sim_unknown_rule": sum(f.get("realm_unknown_hits", 0.0) for _, f in lr),
        "obs_times": [c["removed_s"] - c["applied_s"] for c in judged],
        "sim_times": [t for r in sim for t in r["carry_s"]],
        "obs_ticks": sum(c["stacks"] - 1 for c in judged), "sim_ticks": sum(r["ticks"] or 0.0 for r in sim),
        "obs_hits": sum(len(c["blast_victims"]) + c["fire_other"] for c in linked),
        "sim_hits": sum(r["blast"] + r["fire_other"] for r, _ in lr),
        "sim_hits_rule": sum(f["blast"] + f["fire_other"] for _, f in lr),
        "obs_self": sum(c["fire_self"] for c in linked), "sim_self": sum(r["fire_self"] for r, _ in lr),
        "obs_blast": sum(len(c["blast_victims"]) for c in linked), "sim_blast": sum(r["blast"] for r, _ in lr),
        "sim_hits_all": sum(r["blast"] + r["fire_other"] for r in sim),
        "sim_self_all": sum(r["fire_self"] for r in sim)}


def _checks(t: dict, role_suffix: str = "", judge_unlinked: bool = False) -> tuple[dict, str]:
    """The gate's checks on totals `t` (one pull's, or every pull's pooled), and why the fire checks are unavailable
    (empty when they count). With `judge_unlinked` the fire checks are judged over the linked carries even when too
    few are linked (for the pulls-disagree rule only)."""
    n, k = t["carries"], t["linked"]
    gap = "" if n and k / n >= MIN_LINKED else f"fire linked for {k} of {n} carries"
    held = "held-out" + role_suffix
    off = "" if judge_unlinked else gap
    return {
        LOG_CALIBRATION[0]: ratio_check(float(np.median(t["sim_times"])) if t["sim_times"] else None,
                                        float(np.median(t["obs_times"])), "calibration" + role_suffix),
        LOG_CALIBRATION[1]: ratio_check(float(np.quantile(t["sim_times"], 0.9)) if t["sim_times"] else None,
                                        float(np.quantile(t["obs_times"], 0.9)), "calibration" + role_suffix),
        TICKS: count_check(t["sim_ticks"], t["obs_ticks"], "held-out (follows from carry time)" + role_suffix, n=n),
        HITS: count_check(t["sim_hits"], t["obs_hits"], held, n=k, why_unavailable=off),
        SELF: count_check(t["sim_self"], t["obs_self"], held, n=k, why_unavailable=off),
        HITS_RULE: count_check(t["sim_hits_rule"], t["obs_hits"], held, n=k, why_unavailable=off)}, gap


def _disagrees(c: dict) -> bool:
    """A pull's own count check that is informative (max(sim, obs) >= N_MIN) and outside 2x. An uninformative one
    (judged by the Poisson test) never counts as disagreeing."""
    if c.get("state") != "failed" or "poisson_p" in c or c.get("simulated") is None or c.get("measured") is None:
        return False
    return "ratio" in c and "carries" in c and max(c["simulated"], c["measured"]) >= N_MIN


def log_gate(pull: dict, carries: list[dict], events: list, runs: int = 64, log=print) -> dict:
    """The log gate on one logged pull alone (pooled_log_gate over a single pull)."""
    return pooled_log_gate([(pull, carries, events)], runs=runs, log=log)


def pooled_log_gate(sets: list, runs: int = 64, log=print) -> dict:
    """Calibrate the carrier's delay on carry time, then judge every other logged quantity held out (see verdict),
    with every carry replayed on its own pull's layout and the counts pooled over all logged pulls before any check
    or verdict. Each pull's own totals and checks are reported beside the pooled ones. They enter the verdict in one
    way only: a pull with an informative count check (max(sim, obs) >= N_MIN) outside 2x turns a pooled PASSED into
    "INCONCLUSIVE (pulls disagree: ...)"; its uninformative checks never block. `sets` is [(pull, carries, events)]."""
    data = [(p, c, ev, replayable(p, c)) for p, c, ev in sets]
    judged_all = [c for _, _, _, j in data for c in j]
    every = [c for _, cs, _ in sets for c in cs]
    base = {"pulls": [p["id"] for p, *_ in data], "carries": len(judged_all), "carries_all": len(every),
            "carries_by_how": {h: sum(1 for c in every if c["how"] == h)
                               for h in ("removed", "dispel", "expiry", "death", "twilight")},
            "owner_carries": sum(1 for c in every if c["owner"]),
            "realm_unknown_carries": [{"pull": p["id"], "carrier": c["carrier"], "applied_s": c["applied_s"],
                                       "members_on_unbounded_spans": len(c["realm_unbounded"])}
                                      for p, cs, _ in sets for c in cs if _realm_unknown(c)]}
    if not judged_all:
        return {**base, "status": "BLOCKED (data): no replayable bot carry", "passed": False, "checks": {},
                "per_pull": []}
    cal = calibrate_log(data, runs=max(runs // 4, 8), log=log)
    rule = HR.CurrentRule(react_extra_s=cal["best"]["react_extra_s"], hold_p=cal["best"]["hold_p"])
    pooled = {k: 0.0 for k in COUNTS} | {"carries": 0, "linked": 0, "truncated": 0, "obs_times": [], "sim_times": []}
    per_pull, sim_all, measured_all, dists, sim_d, parity, inferred, consistency = [], [], [], [], [], {}, 0, {}
    for p, carries, ev, judged in data:
        consistency[p["id"]] = _consistency(p, ev)
        inferred += carries[0]["realm_inferred_spans"] if carries else 0
        refused = carries[0].get("order_refused", "") if carries else ""
        away = sum(1 for c in carries
                   if c.get("order_refused_carry") and not c["owner"] and c.get("fire_link") != "birth")
        if not judged:
            per_pull.append({"pull": p["id"], "carries": 0, "order_links_refused": refused,
                             "order_refused_carries": away})
            continue
        sim = replay_carries(rule, p, carries, ev, runs=runs, crowd="tracks", only=judged)
        full = replay_carries(rule, p, carries, ev, runs=runs, crowd="rule", only=judged)
        t = _pull_totals(judged, sim, full)
        for key in pooled:
            pooled[key] = pooled[key] + t[key]
        own, gap_p = _checks(t, " (this pull)")
        row = {"pull": p["id"], "carries": t["carries"], "linked": t["linked"], "truncated": t["truncated"],
               "totals": {k: round(float(t[k]), 3) for k in COUNTS},
               "checks": own, "order_links_refused": refused, "order_refused_carries": away}
        if gap_p:  # its fire checks are unavailable on its own link share: still judged over its linked carries
            linked_only, _ = _checks(t, " (this pull, linked carries only)", judge_unlinked=True)
            row["checks_linked_only"] = {k: linked_only[k] for k in (HITS, SELF, HITS_RULE)}
        per_pull.append(row)
        sim_all += [r | {"pull": p["id"]} for r in sim]
        measured_all += [{k: c[k] for k in ("carrier", "applied_s", "removed_s", "stacks", "how", "fire_link",
                                            "fire_other", "fire_self")} | {"blast": len(c["blast_victims"]),
                                                                           "pull": p["id"]} for c in judged]
        dists += [d for d in (_measured_drop_dist(p, ev, c) for c in judged) if d is not None]
        sim_d += [r["drop_dist"] for r in sim if r["drop_dist"] is not None and r["parity"] is not None]
        for r in sim:
            parity[r["parity_how"]] = parity.get(r["parity_how"], 0) + 1
    checks, gap = _checks(pooled)
    # carries still needed for each independent check, at its present rate (only meaningful once fires link)
    more = {HITS: more_carries(pooled["sim_hits"], pooled["obs_hits"], pooled["linked"]),
            SELF: more_carries(pooled["sim_self"], pooled["obs_self"], pooled["linked"])}
    status, passed = verdict(checks, more=None if gap else more)
    births = sum(1 for _, _, ev, _ in data for n in _fire_npcs(ev).values() if n["birth"] is not None)
    if gap and status.startswith("INCONCLUSIVE"):
        # more carries cannot help: the fire checks need the fires linked to their drops
        lines = ("the log has no fire-npc birth lines (74629, 70507)" if not births
                 else "the log's fire-npc birth lines (74629, 70507) cover too few fires")
        refusals = sorted({r["order_links_refused"] for r in per_pull if r.get("order_links_refused")})
        if refusals:
            lines += "; order links refused for whole pulls: " + "; ".join(refusals)
        away = sum(r.get("order_refused_carries", 0) for r in per_pull)
        if away:
            lines += f"; no order link for {away} carries dropped while the logger was in the twilight realm"
        status = f"INCONCLUSIVE (data): the fire checks are unavailable, fires cannot be linked ({gap}; {lines})"
    disagree = [r["pull"] for r in per_pull
                if any(_disagrees(c) for c in [*r.get("checks", {}).values(),
                                               *r.get("checks_linked_only", {}).values()])]
    if passed and disagree:  # a pull whose own informative count is outside 2x cannot be outvoted by the pool
        status, passed = f"INCONCLUSIVE (pulls disagree: {', '.join(disagree)})", False
    informative = {
        "blast hits on others, linked carries": {"simulated": round(pooled["sim_blast"], 3),
                                                 "measured": int(pooled["obs_blast"])},
        "drop distance from the RS spot in use, median yd": {
            "simulated": float(np.median(sim_d)) if sim_d else None,
            "measured": float(np.median(dists)) if dists else None,
            "note": "from the spot in force at the drop (each run's own in the replay); carries whose parity at "
                    "the logged drop is unknown are left out on both sides; the measured place is a 1 Hz track read "
                    "at the removal second"},
        "fires linked": {"birth": sum(1 for c in judged_all if c["fire_link"] == "birth"),
                         "order": sum(1 for c in judged_all if c["fire_link"] == "order"),
                         "unlinked": sum(1 for c in judged_all if not c["fire_linked"]),
                         "share": round(pooled["linked"] / pooled["carries"], 3)},
        "parity": parity, "twilight spans inferred": inferred,
        "hits not counted, realm unknown (simulated, linked carries)": {
            "tracked crowd": round(pooled["sim_unknown"], 3),
            "whole raid under the rule": round(pooled["sim_unknown_rule"], 3),
            "note": "blasts and normal-mode fire ticks on members resting on an unbounded twilight span, counted on "
                    "neither side; the log can hold none (each would be physical-only evidence that bounds the "
                    "span), and heroic fire burns both realms, so its ticks always count"},
        "dispels of Combustion": sum(1 for c in every if c["dispelled"]),
        "carries still needed": (None if gap else {k: (None if math.isinf(v) else v) for k, v in more.items()}),
        "fire-npc birth lines": births,
        "log vs tg totals": consistency}
    return {**base, "calibration": cal, "rule": rule.params(), "checks": checks, "informative": informative,
            "status": status, "passed": passed, "per_pull": per_pull, "pulls_disagree": disagree,
            "truncated_carries": pooled["truncated"],
            "per_carry_measured": measured_all,
            "per_carry_simulated": sim_all}


def _consistency(pull: dict, events: list) -> dict:
    """The log's own totals beside the recorder's for the same pull. The recorder's fire hits are its taken_by hit
    counts for the fire spells, which may include the heroic fire's periodic ticks (not verified), so the log's fire
    is given both ways: area ticks only, and area plus periodic ticks."""
    log = {"applications": 0, "debuff_ticks": 0, "explosion_hits": 0, "fire_area_ticks": 0,
           "fire_area_and_periodic_ticks": 0}
    for s, kind, spell, src, dst, extra in events:
        if dst <= 0:
            continue
        if spell == COMBUSTION and kind == "AURA_APPLIED":
            log["applications"] += 1
        elif spell == COMBUSTION and kind == "PERIODIC_DAMAGE":
            log["debuff_ticks"] += 1
        elif spell == EXPLOSION and kind in ("DAMAGE", "MISSED"):
            log["explosion_hits"] += 1
        elif spell in FIRE and kind in ("DAMAGE", "MISSED"):
            log["fire_area_ticks"] += 1
            log["fire_area_and_periodic_ticks"] += 1
        elif spell in FIRE and kind in ("PERIODIC_DAMAGE", "PERIODIC_MISSED"):
            log["fire_area_and_periodic_ticks"] += 1
    m = pull["members"].values()
    tg = {"applications": sum(v["comb_apps"] for v in m), "debuff_ticks": sum(v["comb_ticks"] for v in m),
          "explosion_hits": sum(v["expl_hits"] for v in m), "fire_hits": sum(v["fire_hits"] for v in m)}
    return {"log": log, "tg": tg}


def load_log(data_dir: Path) -> dict | None:
    import json
    path = Path(data_dir) / "log_halion.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def gate(data_dir: Path, rule: HR.CurrentRule | None = None, runs: int = 64, log=print) -> dict:
    """Scout every stored pull; gate on the logged pulls pooled when the combat log covers MIN_LOG_CARRIES
    replayable bot carries among them, else on tg-only pulls that can carry the random-target replay, else BLOCKED
    (data). A pull the log does not cover adds nothing to the pool."""
    pulls = HR.load_pulls(data_dir)
    rule = rule or HR.CurrentRule()
    scouted = [scout_pull(p) for p in pulls]
    out = {"rule": rule.params(), "pulls": scouted, "candidates": [{"check": c, "stored": q, "needs": n}
                                                                   for c, q, n in CANDIDATES], "checks": {}}
    clog = load_log(data_dir)
    logged = []
    if clog:
        seen = []
        starts = sorted(q["start_ms"] for q in pulls)
        for p in pulls:
            nxt = next((t for t in starts if t > p["start_ms"]), None)
            ev = _pull_events(p, clog, nxt)
            carries = carries_from_log(p, ev, realm_events=_realm_events(p, clog, nxt),
                                       observed_until_s=observed_until(p, nxt))
            bots = len(replayable(p, carries))
            unknown = [c for c in carries if _realm_unknown(c)]
            members = sorted({g for c in unknown for g in c["realm_unbounded"]})
            seen.append({"pull": p["id"], "carries": len(carries), "replayable_bot_carries": bots,
                         "realm_unknown_carries": len(unknown),
                         "realm_unknown_reason": (f"{len(members)} members' twilight spans are open (no logged "
                                                  "start or end)"
                                                  if unknown else "")})
            if bots:
                logged.append((p, carries, ev))
        out["log_pulls"] = seen
    pooled_carries = sum(s["replayable_bot_carries"] for s in out.get("log_pulls", []))
    realm_unknown = [s for s in out.get("log_pulls", []) if s["realm_unknown_carries"]]
    if logged and pooled_carries >= MIN_LOG_CARRIES:
        res = pooled_log_gate(logged, runs=runs, log=log)
        out["log_gate"] = res
        out["checks"] = dict(res["checks"])
        out["usable_pulls"] = res["pulls"]
        out["passed"] = res["passed"]
        out["status"] = res["status"]
        return out
    usable = [p for p, s in zip(pulls, scouted) if not s["unusable"]]
    out["usable_pulls"] = [p["id"] for p in usable]
    if not usable:
        why = "no stored Halion pull can carry the primary check (hits on others per cast)"
        if clog:
            why += (f", and the logged pulls hold {pooled_carries} replayable bot carries in all"
                    f" ({MIN_LOG_CARRIES} needed)")
        if realm_unknown:
            why += ("; not judged, the realm unknown: " + ", ".join(
                f"{s['realm_unknown_carries']} bot carries in pull {s['pull']} ({s['realm_unknown_reason']})"
                for s in realm_unknown))
        out.update({"status": "BLOCKED (data)", "passed": False, "why": why,
                    "informative": informative_ticks(pulls, rule, runs=runs), "missing": MISSING})
        return out
    checks = {}
    for pull in usable:  # the random-target replay of every recorded cast
        lays = HR.layouts_from_pulls([pull], min_alive=0.0)
        if not lays:
            continue
        m = HR.evaluate(rule, lays, runs=runs, seed=5, casts=1, difficulty=_diff(pull))
        measured = sum(v["expl_hits"] + v["fire_hits"] for v in pull["members"].values())
        checks[f"tg {pull['id']}: hits on others (random target)"] = count_check(
            m.hits_other_per_cast * len(lays), measured, "held-out", n=len(lays))
    out["checks"] = checks
    # Without a combat log nothing counts as independent: these checks can fail the gate, never pass it
    status, passed = verdict(checks, independent=(), more={})
    out["passed"] = passed
    out["status"] = status if not status.startswith("INCONCLUSIVE") else "INCONCLUSIVE (data): needs a combat log"
    return out


MISSING = [
    {"source": "his /combatlog of a Halion pull (the PM asks him)",
     "gives": "per carry: who and when (74562 applied/removed), the mark's stack at the drop (74567 doses), the "
              "blast's victims (74607), every fire tick per body (74630/75882/75883/75884), dispels, deaths; the "
              "drop place from tg_track at the removal second",
     "ask": "a pull of Halion's phase 1 (or 3) on this server, recorded with /combatlog and its tg pull, in which "
            "the raid lives through at least six Combustions carried by bots (his own carries are left out by "
            "guid); 25H or 25N",
     "ready": "data.parse_log_halion reads it (`extract --arena halion --log <file>`)"},
    {"source": "a recorder change (per-mechanic slots, already queued)",
     "gives": "watched boss spells get their own slots so Tail Lash and Flame Breath (every 10-12 s each) cannot "
              "starve Fiery Combustion (every 25 s); each cast keeps its target (CreatureCast has it, "
              "TrackCast drops it); per member, each watched debuff's applied and removed second and the mark's "
              "stack at removal (the mark is self-cast, so today it counts only as the member's cast)",
     "then": "tg pulls alone gate carry time, stacks at the drop and the drop place"},
    {"source": "a dojo Ruby Sanctum fixture (proposal; not written, not run)",
     "gives": "controlled carries: a raid-acceptance scenario after the Lich King Defile probe's pattern, the real "
              "Halion encounter and the stock RS strategy on fixture bots, recording each carrier's path, removal, "
              "stacks, blast victims and fire ticks; the dojo has no Ruby Sanctum target today",
     "cost": "native and dojo build work, run only while the owner is offline"},
]
