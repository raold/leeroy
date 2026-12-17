"""Paired A/B runs of mod-leeroy's humanizer (`Leeroy.Humanizer.*`, #597) on the dojo's own cases, and their judge.

Each pair runs one case twice on one candidate build, one fixture checkpoint and a fresh world each time:
- control: `Leeroy.Humanizer.Enable = 0` with `.Measure = 1`, so the minute's counters still run;
- treatment: `Enable = 1`.
The knobs (`.Space`, `.Delay`, `.Facing`) are written 1 on both sides; the only difference is the master switch. The
members' humanizer streams are seeded from their guids (`Humanizer::MemberSeed`) and `Leeroy.Humanizer.SeedSalt`:
each pair gets its own salt (pair_salts), the same on both arms, so a pair's two sides draw from the same seeds and no
two pairs replay the same draws (the 1215b window's three treatment runs replayed one stream). Every config load logs
`humanizer_seed salt=`, so each run's log says the salt its world ran with. Pairs alternate their order (control
first, then treatment first), so drift across the window does not land on one side.

The switch is written into the dojo realm's own runtime `mod_leeroy.conf` while the realm is stopped: every run boots
its own world from the restored checkpoint, so `.reload config` has nothing to flip. Every `humanizer_minute` line
then states the switch the world ran with (`on=`), and the judge checks it.

The judge applies the prototype's kill criteria (PR #597, humanizer-fit.md 3.4) and its success measures. Plumbing
(nothing comparable was measured) is kept apart from behaviour (what the humanizer did).

`flip="profiles"` judges the skill profiles (`Leeroy.Humanizer.Profiles`, X3) instead: both sides humanized
(`Enable = 1`), the control with `Profiles = 0`, the treatment with `Profiles = 1`, and each pair on its own seed salt
(`Leeroy.Humanizer.SeedSalt`, as every case: pair_salts, on both of its sides). The kill lines are the same; the keep
line is the spread between members, from mod-leeroy's own `humanizer_member` lines (`spread_decision`): the
between-member sd of the members' mean follow delay over the within-member sd, corrected for sampling noise (one-way
random-effects ANOVA), at least SPREAD_KEEP, the members' means apart beyond chance (an F test at SPREAD_ALPHA) and the
spread above the control's beyond chance (each member's treatment mean against its own control mean, the same guids).
A keep covers what acted: the follow delay, precision (the spots it moved) and, only when the treatment waited enough
urgent delays, the urgent path; the report's `scope` says which.

`poison-clouds` is the urgent case: Grobbulus's poison cloud set under every member of the owner's party, round after
round (poison.py `clouds`). It is a static ground zone with no landing deadline, where the hazard exit waits the urgent
delay. The humanizer's purpose there is a human-paced reaction, so the treatment takes more hits than the superhuman
control by design, and the enable flip is judged on an absolute human band instead of a hits ratio near 1: no death, the
members' median reaction (poison to their first move out of the cloud, as his dodge is timed) within CLOUDS_MEDIAN_MS
and their p90 within CLOUDS_P90_MS, their median exit within CLOUDS_EXIT_TOLERANCE_MS of the control's, the hits within
CLOUDS_HIT_BUDGET x the control's (the stated cost of reacting like a person), and the world-thread budget. Every
treatment run must have exercised the path (URGENT_MIN_WAITS waited and URGENT_MIN_MEMBERS members a cloud began with
inside it), else the decision is `not_exercised`; a control run that failed its own case makes it `control_failed`,
ahead of the kills that compare against it (hits, exit) but after the absolute ones (a death, the band, the cost). With
`flip="profiles"` (PM ruling R-B) the control already runs the humanizer, so the relative lines stay: hits within the
A/B's keep target (HIT_KEEP x control), no death, and time inside a cloud paired by member within
PROFILE_INSIDE_TOLERANCE_MS; every profiled member's median reaction (poison to its first move out) must be within
PROFILE_WORST_MEDIAN_MS or within PROFILE_WORST_RISE_MS of its own control median (the band alone with fewer than
MIN_MEMBER_DRAWS control reactions); it judges the urgent spread with the same noise-corrected tests on the members'
urgent delays, and every treatment run must also show URGENT_MIN_MEMBERS members with an urgent draw in their own
`humanizer_member` lines (which count every draw whole). The same order holds: a failed control voids its relative
kills (hits, paired time inside).

`poison-follow` is the follow case: the owner walks his party through Patchwerk's room a leg at a time, away from every
hazard (poison.py `follow`), so H2's follow delay acts on stock follow under him. A start is timed from the member's own
fall-behind (the last tick stock follow's test turned true before its first move) to that move; his set-out timing is
kept beside it, reported. Its lines (PM, pre-registered after the 1215b window was ruled instrument-limited) read those
starts, the busy ones apart, the minute lines' follow delays and their mean draw; the shared hits, deaths and cost
lines stand, and stacking, herd and facing are reported, not judged (his legs are not a fight). The order: absolute
kills, relative kills, not_exercised, then hold or keep (_follow_verdict). Its profiles flip (PM ruling, pre-registered
2026-12-16, refined in round 4b) judges the follow spread there (_follow_profiles), on PROFILE_FOLLOW_MIN_PAIRS pairs:
K4 with the flip's 1.2x hits line above the shared floor and deaths beyond the control's, K1, the salt and pairs gates,
K2 on its own line (4000 + two AI updates + a tick, no control p90), K3 as the enable flip's, the population's median
start from fall-behind within PROFILE_FOLLOW_SHIFT_MS above the control's, every profiled member's within
PROFILE_FOLLOW_WORST_MS or PROFILE_WORST_RISE_MS of its own control, the floors, then keep on the spread. The keep's
scope covers the urgent path from poison-clouds and the follow delay from poison-follow, each from its own case.
"""
from __future__ import annotations

from collections import Counter
import json
import math
from pathlib import Path
import random
import re
import subprocess
import time
import uuid

from . import conf, mysql, offline, poison, presence, world
from .layout import LayoutError, read_conf
from .ra import RaError

LEEROY_CONF = "modules/mod_leeroy.conf"
KEYS = ("Leeroy.Humanizer.Enable", "Leeroy.Humanizer.Space", "Leeroy.Humanizer.Delay", "Leeroy.Humanizer.Facing",
        "Leeroy.Humanizer.Measure")
SIDES = {"control": dict(zip(KEYS, ("0", "1", "1", "1", "1"))),
         "treatment": dict(zip(KEYS, ("1", "1", "1", "1", "1")))}
# The profiles A/B: the humanizer on both sides, the skill profiles off in the control and on in the treatment, at
# their full spread.
PROFILE_KEYS = ("Leeroy.Humanizer.Profiles", "Leeroy.Humanizer.ProfileSpread")
FLIPS = ("enable", "profiles")
FLIP_SIDES = {"enable": SIDES,
              "profiles": {"control": dict(SIDES["treatment"], **dict(zip(PROFILE_KEYS, ("0", "1")))),
                           "treatment": dict(SIDES["treatment"], **dict(zip(PROFILE_KEYS, ("1", "1"))))}}
# The members' seed salt (mod-leeroy, dojo-only): one value per pair, both arms (pair_salts); 0 is the live stream.
SALT_KEY = "Leeroy.Humanizer.SeedSalt"
SEED_LINE = re.compile(r"\bhumanizer_seed salt=(\d+)\b")
# toc-slime-pools is primary (the pools tick, so a slow exit costs hits); Living Poison's control had none in 14 runs.
# Either can have a zero baseline, which the floor below covers.
CASES = ("toc-slime-pools", "poison-cross", "poison-clouds", "poison-follow")
# The cases whose party is the owner's online group, so the humanizer's world pass samples it on both sides.
OWNER_CASES = ("poison-cross", "poison-clouds", "poison-follow")
# poison-clouds: the urgent path counts as exercised only when EVERY treatment run waited this many urgent delays (its
# own minute lines' urgent_delays; one run gives about 72) and had this many members a cloud began with inside it.
URGENT_MIN_WAITS = 30
URGENT_MIN_MEMBERS = 8
# poison-follow (PM, pre-registered after 1215b: PM log, "08:3x fix-follow-tail returned MEASUREMENT"; narrowed in the
# instrument's review rounds). Every start is timed from the member's own fall-behind (poison.follow_start's own_ms).
# Exercised only when EVERY treatment run drew FOLLOW_MIN_DELAYS follow delays (its own minute lines; 8 legs of 9
# members give up to 72) and timed FOLLOW_MIN_STARTS starts from fall-behind over FOLLOW_MIN_MEMBERS members, and the
# pairs ran on distinct seed salts. K1: the mean draw (follow_ms / follow_delays, pooled over the treatment) within
# FOLLOW_DRAW_BAND_MS, the normal class's mean 1.5 s (mu 0.5 + tau 1.0), judged over FOLLOW_MIN_DRAWS draws. K2, a hold
# that outlives its draw: over FOLLOW_LATE_PERCENT percent of the treatment's moved starts timed from fall-behind and
# not busy at it past FOLLOW_CLAMP_MS (the class's clamp) + the control's p90 over the same kind of starts + that
# member's AI update (FOLLOW_REACT_MS + guid % FOLLOW_REACT_SPREAD: playerbots' ReactDelay under a master with no AI,
# and its per-bot yield) + one world tick. A start already seated, drinking, casting or channelling when it fell behind
# is set aside (reported per side); one that turned busy only inside its hold (a conjure or a drink begun while held) is
# judged, since the hold opened that standing window. A never-moved start has no first move and is K3's. The busy starts
# (at the fall-behind and in the hold, apart), the casts begun in a hold and the starts carried over from the last leg
# (never timed) are reported per side. K3: the never-moved share (arrived legs out, busy and carried starts in) over the
# control's by more than FOLLOW_STILL_GAP_POINTS percentage points. Keep: the treatment's median start less the
# control's within FOLLOW_SHIFT_BAND_MS (the draw's median, about 1.2 s, give or take 0.4). Pairs not on distinct salts
# are not_exercised before K2, K3 or the shift can decide (their counts carry replayed draws), and their reasons are set
# aside even when K1 or K4, which decide first, kills.
FOLLOW_MIN_DELAYS = 30
FOLLOW_MIN_STARTS = 30
FOLLOW_MIN_MEMBERS = 8
FOLLOW_MIN_DRAWS = 100
FOLLOW_DRAW_BAND_MS = (1250, 1750)
FOLLOW_CLAMP_MS = 4000
FOLLOW_LATE_PERCENT = 1
FOLLOW_REACT_MS = 100
FOLLOW_REACT_SPREAD = 201
FOLLOW_STILL_GAP_POINTS = 1
FOLLOW_SHIFT_BAND_MS = (800, 1600)
# poison-clouds, the enable flip's human band (PM ruling R-A, 2026-12-12). The members' reaction: from a cloud's poison
# to the member's first move out of it (the fixture's MovesOut: a new spline ending outside the reach, or half a yard
# farther from the centre; a chase or a step that stays inside is not one), timed as his own dodge is (cue to first
# key or first displacement: median 1.02 s, n 8, icc-combatlog.md), a median within that plus 0.25 s and a bounded
# tail. The exit (first step out of the reach) includes the walk to the edge, so it is not the band.
CLOUDS_MEDIAN_MS = 1250
CLOUDS_P90_MS = 2000
HIS_DODGE_MEDIAN_MS = 1020
# The exit's safety line, so a delay that holds the exit itself cannot hide behind an early move: the treatment's
# median exit within this of the control's, the tolerance for one human reaction (his dodge plus a quarter second).
CLOUDS_EXIT_TOLERANCE_MS = 1250
# The receipt flags sides whose shares of exposures begun already moving out differ by more than this (the reaction
# is timed over the rest, so a large gap means the two sides' reactions are drawn from different exposures).
MOVING_SHARE_GAP = 0.20
# The fixture samples once a world tick, so the first movement is resolved to a tick. When any run's mean tick
# (observe_ms / samples) is over this, the reaction is read instead as the exit less the walk to the edge at run speed
# (the fixture's `estimates`), labelled an estimate in the receipt.
FIRST_MOVE_RESOLUTION_MS = 100
# The hits budget, the stated cost of reacting like a person. The cloud ticks once a second from a second after its
# aura, so an exposure costs one Poison hit for every whole second inside. The control steps out in about 0.85 s (the
# hazard pass's 0-0.5 s, an AI update, a 2-yard walk): a free member takes the first tick perhaps a third of the time,
# and a casting one waits out its cast in both arms. The urgent delay adds its draw (ex-Gaussian mean 0.50 s, clamped
# to 0.15-1.0 s), so a free member's step moves to about 1.35 s and takes the first tick about nine times in ten, and
# never a second one from the delay alone (its ceiling is 1 s). Per round (4 free members, 5 casting) that is about 7
# hits against 12, 1.7x; a treatment within 2.0x has paid that cost and no more. The floor keeps a near-zero control
# from making one hit a kill.
CLOUDS_HIT_BUDGET = 2.0
# An exposure with no answer (the member never stepped out, or never moved) counts in the quantiles as the cloud's
# life less its first second: it stood there at least that long.
CLOUD_STAYED_MS = poison.STAYED_MS
# poison-clouds, the profiles flip (PM ruling R-B), whose control already runs the humanizer: the profiles keep the
# population's mean reaction (0.995), so a member's mean time inside a cloud per exposure may rise by a quarter second
# (lapses and noise) over its own in the control, paired by member and pair, no more; and every profiled member (its
# median reaction, poison to first movement, over MIN_MEMBER_DRAWS or more) stays within an absolute band a quarter
# second wider than the population's CLOUDS_MEDIAN_MS, room for the slowest reaction scale (1.3x) and no more, or
# within PROFILE_WORST_RISE_MS of its own control median (PM ruling 2026-12-15, pre-registered: a member as slow
# without its profile, a caster waiting out its casts, is not the profile's doing). A member kills only over both
# lines; one with fewer than MIN_MEMBER_DRAWS control reactions (none included) is judged on the band alone, and one
# with fewer in the treatment is not judged; a note says which.
PROFILE_INSIDE_TOLERANCE_MS = 250.0
PROFILE_WORST_MEDIAN_MS = 1500
PROFILE_WORST_RISE_MS = 250
# poison-follow, the profiles flip (PM ruling, pre-registered 2026-12-16 before any run; PM log 10:2x): both sides
# humanized, the control with Profiles 0. The profiles keep the population's mean, so the treatment's median start from
# fall-behind may sit at most PROFILE_FOLLOW_SHIFT_MS above the control's (as far below is a miss: they made everyone
# faster), and every profiled member's median start from fall-behind at most PROFILE_FOLLOW_WORST_MS, or within
# PROFILE_WORST_RISE_MS of its own control median: the 1216a population median from fall-behind (1254 ms) times the
# slowest reaction scale (1.3) plus 250 ms, 1254 x 1.3 + 250, rounded up. Round 4b (PM, before any run): one member's
# median of 24 starts is too noisy for that line (a correct build was modelled to kill in about 14% of 3-pair A/Bs, 5%
# at 5 pairs), so the flip runs PROFILE_FOLLOW_MIN_PAIRS pairs and fewer are not_exercised, their relative reasons set
# aside; and K2's line drops the control's p90, which on this flip already holds #597's draw (1216a's humanized p90 was
# 3564 ms): 4000 + PROFILE_FOLLOW_K2_UPDATES of the member's AI updates (the arm and the release) + one world tick.
PROFILE_FOLLOW_SHIFT_MS = 250
PROFILE_FOLLOW_WORST_MS = 1900
PROFILE_FOLLOW_MIN_PAIRS = 5
PROFILE_FOLLOW_K2_UPDATES = 2
CLOUD_MEMBERS = 9
MIN_PAIRS = 3
MAX_PAIRS = 20
SLIME_MEMBERS = 10
# Kill: hits per member-minute above max(1.5 x control, control + 0.1), the PR's rule, which is "+50%" whenever the
# control has 0.2 or more and keeps a zero baseline from turning one hit into a kill.
HIT_RISE, HIT_FLOOR = 1.5, 0.1
# Kill: the humanizer's added AI time, treatment minus control, in pmon microseconds per bot AI update.
PMON_KILL_US = 20.0
# Kill: the humanizer's own world-thread time (`world_us`: its 4 Hz pass and the hazard and mechanic jobs' held-cast
# scans, which pmon never times), over the bots' AI updates pmon counted in the same run: the same 20 us per bot
# per update. The minute lines span the whole run and pmon's sample only the job, so the figure errs high.
WORLD_KILL_US = 20.0
# Keep (humanizer-fit.md 3.4): hits within +20% of control, exact-spot share under 2%, herd within 1.5x chance and
# standing facing turns in 10-18% of standing seconds (his own 14.5%).
HIT_KEEP = 1.2
EXACT_KEEP = 0.02
HERD_KEEP = 1.5
FACING_BAND = (0.10, 0.18)
HIS_FACING = 0.145
MINUTE_FIELDS = ("on", "space", "delay", "facing", "members", "samples", "within1", "exact", "moving", "standing",
                 "defined", "starts", "herd_milli", "facing_turns", "nudges", "in_hazard", "urgent_delays",
                 "urgent_skipped", "urgent_ms", "cast_interrupts", "follow_delays", "follow_ms", "spaced", "rotated",
                 "crowded", "world_us", "window_ms", "urgent_absorbed")
SUMMED = MINUTE_FIELDS[5:]
# Fields a profiles candidate adds to the minute line; a #597 candidate's lines lack them.
OPTIONAL_SUMMED = ("lapses", "jittered")
MEMBER_FIELDS = ("guid", "profiles", "hint", "tier", "skill_milli", "reaction_milli", "lapse_milli", "jitter_milli",
                 "facing_milli", "urgent", "urgent_ms", "urgent_ms2", "follow", "follow_ms", "follow_ms2", "lapses",
                 "jittered", "nudges", "window_ms")
MEMBER_SUMMED = ("urgent", "urgent_ms", "urgent_ms2", "follow", "follow_ms", "follow_ms2", "lapses", "jittered",
                 "nudges")
MEMBER_PROFILE = ("hint", "tier", "skill_milli", "reaction_milli", "lapse_milli", "jitter_milli", "facing_milli")
# The spread keep line (X3 brief): between-member sd of the members' reaction at least 25% of the within-member sd.
# A member counts with MIN_MEMBER_DRAWS delays of a kind, a spread needs MIN_SPREAD_MEMBERS such members, and the
# urgent path is judged only when the treatment waited MIN_URGENT_WAITS urgent delays.
SPREAD_KEEP = 0.25
# Both chance tests (members apart, and apart more than in the control) at this level: noise alone keeps at most
# about this often (TestSpreadDecision simulates it).
SPREAD_ALPHA = 0.05
MIN_MEMBER_DRAWS = 5
MIN_SPREAD_MEMBERS = 8
MIN_URGENT_WAITS = 30
KEY_VALUE = re.compile(r"(\w+)=(\S+)")
OFFLINE_ENDED = {"tearing_down"}


def _int(value):
    return value if type(value) is int and value >= 0 else None


def _ratio(a, b):
    return a / b if b else None


def keys_for(flip):
    """The switches a flip writes."""
    return (KEYS + PROFILE_KEYS if flip == "profiles" else KEYS) + (SALT_KEY,)


def order(pair):
    """Odd pairs run the control first, even pairs the treatment first."""
    return ("control", "treatment") if pair % 2 else ("treatment", "control")


def minute_summary(text):
    """mod-leeroy's own `humanizer_minute` lines in one run's Server.log: the switches each line reports and its
    counters summed. A line cut short is counted as torn, never read; `humanizer_invalid` warnings are counted; the
    seed salts its config loads stated (`humanizer_seed salt=`) are kept."""
    summary = dict(lines=0, torn=0, invalid_switches=0, on=[], knobs=[], profiles=[], without_profiles=0,
                   seed_salts=[], members_max=0, totals={k: 0 for k in SUMMED + OPTIONAL_SUMMED})
    on, knobs, profiles, salts = set(), set(), set(), set()
    for raw in text.splitlines():
        if "humanizer_invalid" in raw:
            summary["invalid_switches"] += 1
            continue
        seed = SEED_LINE.search(raw)
        if seed:
            salts.add(int(seed.group(1)))
            continue
        at = raw.find("humanizer_minute ")
        if at < 0:
            continue
        fields = dict(KEY_VALUE.findall(raw[at:]))
        try:
            line = {key: int(fields[key]) for key in MINUTE_FIELDS}
        except (KeyError, ValueError):
            summary["torn"] += 1
            continue
        if any(value < 0 for value in line.values()):
            summary["torn"] += 1
            continue
        summary["lines"] += 1
        on.add(line["on"])
        knobs.add((line["space"], line["delay"], line["facing"]))
        summary["members_max"] = max(summary["members_max"], line["members"])
        for key in SUMMED:
            summary["totals"][key] += line[key]
        for key in OPTIONAL_SUMMED:
            value = fields.get(key, "0")
            summary["totals"][key] += int(value) if value.isdigit() else 0
        if fields.get("profiles", "").isdigit():
            profiles.add(int(fields["profiles"]))
        else:
            summary["without_profiles"] += 1
    summary["on"], summary["knobs"] = sorted(on), [list(k) for k in sorted(knobs)]
    summary["profiles"], summary["seed_salts"] = sorted(profiles), sorted(salts)
    return summary


def member_summary(text):
    """mod-leeroy's own `humanizer_member` lines in one run's Server.log, summed per member: each member's profile as
    its last line gave it and its counts. A line cut short is counted as torn, never read."""
    summary = dict(lines=0, torn=0, profiles=[], members={})
    profiles = set()
    for raw in text.splitlines():
        at = raw.find("humanizer_member ")
        if at < 0:
            continue
        fields = dict(KEY_VALUE.findall(raw[at:]))
        try:
            line = {key: int(fields[key]) for key in MEMBER_FIELDS}
        except (KeyError, ValueError):
            summary["torn"] += 1
            continue
        if any(line[key] < 0 for key in MEMBER_FIELDS if key != "skill_milli") or not line["guid"]:
            summary["torn"] += 1
            continue
        summary["lines"] += 1
        profiles.add(line["profiles"])
        member = summary["members"].setdefault(line["guid"], {key: 0 for key in MEMBER_SUMMED})
        member.update({key: line[key] for key in MEMBER_PROFILE})
        for key in MEMBER_SUMMED:
            member[key] += line[key]
    summary["profiles"] = sorted(profiles)
    return summary


def pooled_members(runs):
    """One side's members over its runs, by guid: the checkpoint restores the same characters in every run, so a
    member's counts add up across them."""
    pooled = {}
    for r in runs:
        for guid, member in ((r.get("members") or {}).get("members") or {}).items():
            into = pooled.setdefault(guid, {key: 0 for key in MEMBER_SUMMED})
            into.update({key: member[key] for key in MEMBER_PROFILE if key in member})
            for key in MEMBER_SUMMED:
                into[key] += member.get(key, 0)
    return pooled


def _beta_fraction(a, b, x):
    """The continued fraction of the regularized incomplete beta function (modified Lentz)."""
    tiny = 1e-300
    c, d = 1.0, 1.0 - (a + b) * x / (a + 1.0)
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 400):
        for numerator in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                          -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d = 1.0 + numerator * d
            d = 1.0 / (d if abs(d) > tiny else tiny)
            c = 1.0 + numerator / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1.0) < 1e-13:
            break
    return h


def _beta_regularized(a, b, x):
    """I_x(a, b), the regularized incomplete beta function."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1) / (a + b + 2):
        return front * _beta_fraction(a, b, x) / a
    return 1.0 - front * _beta_fraction(b, a, 1 - x) / b


def f_survival(f, df1, df2):
    """P(F > f) for an F distribution with (df1, df2) degrees of freedom: a test's chance of so large a ratio by
    chance alone."""
    if not f > 0:
        return 1.0
    return _beta_regularized(df2 / 2.0, df1 / 2.0, df2 / (df2 + df1 * f))


def spread(members, kind):
    """The spread between members of one delay kind ("follow" or "urgent"), from their counts, sums and sums of
    squares (ms). Members with MIN_MEMBER_DRAWS delays or more count. `ratio` is the between-member sd over the
    within-member sd with the sampling noise taken out (one-way random-effects ANOVA, unbalanced): the members' means
    differ by chance alone by about the within sd over the root of their draws, which at a raid's 20 draws a member
    is a quarter of the within sd, the whole keep line. `raw_ratio` is the uncorrected sd of the means over the root
    of the mean within variance, for the record only. `p` is the one-way ANOVA F test's chance that members this far
    apart come from one distribution. None when fewer than MIN_SPREAD_MEMBERS members count."""
    rows = [(m[kind], m[f"{kind}_ms"], m[f"{kind}_ms2"]) for m in members.values()
            if m.get(kind, 0) >= MIN_MEMBER_DRAWS]
    k, total = len(rows), sum(n for n, _, _ in rows)
    out = dict(members=k, draws=total, ratio=None, raw_ratio=None, between_ms=None, within_ms=None, p=None)
    if k < MIN_SPREAD_MEMBERS:
        return out
    means = [s / n for n, s, _ in rows]
    variances = [max(0.0, (s2 - s * s / n) / (n - 1)) for n, s, s2 in rows]
    grand = sum(s for _, s, _ in rows) / total
    msb = sum(n * (m - grand) ** 2 for (n, _, _), m in zip(rows, means)) / (k - 1)
    msw = sum((n - 1) * v for (n, _, _), v in zip(rows, variances)) / (total - k)
    n0 = (total - sum(n * n for n, _, _ in rows) / total) / (k - 1)
    if msw <= 0:
        return out
    between = max(0.0, (msb - msw) / n0)
    mean_of_means = sum(means) / k
    raw_sd = (sum((m - mean_of_means) ** 2 for m in means) / (k - 1)) ** 0.5
    out.update(ratio=between ** 0.5 / msw ** 0.5, raw_ratio=raw_sd / (sum(variances) / k) ** 0.5,
               between_ms=between ** 0.5, within_ms=msw ** 0.5, p=f_survival(msb / msw, k - 1, total - k))
    return out


def paired_spread(treated, control, kind):
    """Whether the treatment spreads the members more than the control does, beyond chance. The sides run the same
    guids, so each member's mean delay can be set against its own: without a profile effect a member's treatment mean
    differs from its control mean only by sampling noise, whatever spread the control has of its own (#597's member
    offsets); with one, the differences spread more. F = the variance of the differences over their expected noise
    (each member's within variances over its draws, both sides), at (members - 1, draws - 2 x members) degrees of
    freedom; `p` its chance. Members with MIN_MEMBER_DRAWS delays on both sides count; None below MIN_SPREAD_MEMBERS.
    The sides' streams start alike, which only lowers the true noise: the test errs towards no keep."""
    rows = [(treated[guid], control[guid]) for guid in treated if guid in control
            and treated[guid].get(kind, 0) >= MIN_MEMBER_DRAWS and control[guid].get(kind, 0) >= MIN_MEMBER_DRAWS]
    k = len(rows)
    out = dict(members=k, f=None, p=None)
    if k < MIN_SPREAD_MEMBERS:
        return out

    def stats(m):
        n, s, s2 = m[kind], m[f"{kind}_ms"], m[f"{kind}_ms2"]
        return n, s / n, max(0.0, (s2 - s * s / n) / (n - 1))
    diffs, noise, df2 = [], [], 0
    for t, c in rows:
        (nt, mt, vt), (nc, mc, vc) = stats(t), stats(c)
        diffs.append(mt - mc)
        noise.append(vt / nt + vc / nc)
        df2 += nt + nc - 2
    expected = sum(noise) / k
    if expected <= 0:
        return out
    mean = sum(diffs) / k
    f = sum((d - mean) ** 2 for d in diffs) / (k - 1) / expected
    out.update(f=f, p=f_survival(f, k - 1, df2))
    return out


def spread_decision(treated, control, kind="follow"):
    """One sample's keep test (both sides' members by guid): the treatment's corrected spread at least SPREAD_KEEP,
    its members apart beyond chance (`spread`'s F test) and apart more than in the control (above its spread, and
    `paired_spread`'s test), both at SPREAD_ALPHA. `measurable` when both tests could be made."""
    t, c, pair = spread(treated, kind), spread(control, kind), paired_spread(treated, control, kind)
    measurable = t["ratio"] is not None and pair["p"] is not None
    ok = (measurable and t["ratio"] >= SPREAD_KEEP and t["p"] < SPREAD_ALPHA and pair["p"] < SPREAD_ALPHA
          and (c["ratio"] is None or t["ratio"] > c["ratio"]))
    return dict(ok=bool(ok), measurable=measurable, treatment=t, control=c, paired=pair)


def judge_spread(treated, control, kind, basis):
    """The keep test over the pairs: `treated` and `control` hold each pair's members (one dict a pair, in order).
    "pooled": the pairs ran their own seed salts, so they are independent samples: the sides' members are summed by
    guid and tested once. "per pair": they repeat one stream, so pooling would count the same draws again: each pair is
    tested alone and a majority of the pairs that can be tested must pass (a repeated sample passes or fails together,
    so this keeps noise at a single test's rate)."""
    if basis == "pooled":
        decision = spread_decision(_pool(treated), _pool(control), kind)
        return dict(basis=basis, ok=decision["ok"], measurable=decision["measurable"], decisions=[decision],
                    ratio=decision["treatment"]["ratio"])
    decisions = [spread_decision(t, c, kind) for t, c in zip(treated, control)]
    tested = [d for d in decisions if d["measurable"]]
    ratios = sorted(d["treatment"]["ratio"] for d in tested)
    return dict(basis=basis, ok=bool(tested) and 2 * sum(d["ok"] for d in tested) > len(tested),
                measurable=bool(tested), decisions=decisions, ratio=ratios[len(ratios) // 2] if ratios else None)


def _pool(samples):
    pooled = {}
    for members in samples:
        for guid, member in members.items():
            into = pooled.setdefault(guid, {key: 0 for key in MEMBER_SUMMED})
            for key in MEMBER_SUMMED:
                into[key] += member.get(key, 0)
    return pooled


def _pair_salts(sides, pairs):
    """Each pair's seed salt as staged on both arms and as each run's world said it (`humanizer_seed`), and whether the
    pairs ran on distinct salts: both arms staged the same value, each run's log says exactly that value, and no two
    pairs share one."""
    rows, values = [], []
    for pair in range(1, pairs + 1):
        arms = {side: next((r for r in sides[side] if r.get("pair") == pair), {}) for side in SIDES}
        staged = {side: arms[side].get("seed_salt") for side in SIDES}
        echoed = {side: list((arms[side].get("humanizer") or {}).get("seed_salts") or []) for side in SIDES}
        salt = staged["treatment"] if staged["treatment"] == staged["control"] else None
        ran = type(salt) is int and all(echoed[side] == [salt] for side in SIDES)
        rows.append(dict(pair=pair, salt=salt, echoed=echoed))
        values.append(salt if ran else None)
    independent = bool(values) and None not in values and len(set(values)) == len(values)
    return rows, independent


def spread_basis(sides, pairs):
    """Whether the pairs are independent samples ("pooled": they ran on distinct seed salts, _pair_salts) or repeats
    of one stream ("per pair"), and how many members drew exactly the same delays in every run of a side (identical
    sums: a repeated stream seen directly)."""
    independent = _pair_salts(sides, pairs)[1]
    repeats = 0
    for side in SIDES:
        samples = [((r.get("members") or {}).get("members") or {}) for r in sides[side]]
        if len(samples) > 1:
            for guid, member in samples[0].items():
                key = tuple(member.get(k, 0) for k in ("follow", "follow_ms", "follow_ms2", "urgent", "urgent_ms"))
                if key[0] and all(tuple(s.get(guid, {}).get(k, 0) for k in ("follow", "follow_ms", "follow_ms2",
                                                                            "urgent", "urgent_ms")) == key
                                  for s in samples[1:]):
                    repeats += 1
    return ("pooled" if independent and not repeats else "per pair"), repeats


def _pmon_updates(stats):
    """(microseconds, count) of the "Total" metric's `PlayerbotAI::UpdateAIInternal <map>` rows in a
    `pmon_total.json`; None when the sample is not an enabled monitor's or holds no update."""
    if not isinstance(stats, dict) or stats.get("enabled") is not True or stats.get("timeUnit") != "microseconds":
        return None
    total = count = 0
    for metric in stats.get("metrics") or []:
        if not isinstance(metric, dict) or metric.get("type") != "Total":
            continue
        for row in metric.get("rows") or []:
            if (isinstance(row, dict) and isinstance(row.get("name"), str)
                    and row["name"].startswith("PlayerbotAI::UpdateAIInternal")
                    and _int(row.get("totalTime")) is not None and _int(row.get("count")) is not None):
                total += row["totalTime"]
                count += row["count"]
    return (total, count) if count else None


def pmon_per_update(stats):
    """Microseconds per bot AI update in a `pmon_total.json`: the update rows' time over their count."""
    updates = _pmon_updates(stats)
    return updates[0] / updates[1] if updates else None


def pmon_update_count(stats):
    """How many bot AI updates the sample counted: what the humanizer's world-thread time is spread over."""
    updates = _pmon_updates(stats)
    return updates[1] if updates else None


def slime_measures(rows):
    """One toc-slime-pools run from its trace (`observations.jsonl`, about one row a second): the final slime counters,
    the time with a live pool (one cast within 1.5 s, the fixture's own rule) while the job ran, and the members who
    died (alive -> dead while the job was active, slots 1-10)."""
    plumbing = []
    rows = [r for r in rows if isinstance(r, dict)]
    last = next((r["slime"] for r in reversed(rows) if isinstance(r.get("slime"), dict)), None)
    if last is None:
        return dict(plumbing=["the run kept no slime observation"], hits=None, late_hits=None, member_minutes=None,
                    deaths=None, wipes=None)
    counts = {k: _int(last.get(k)) for k in ("hits", "late_hits", "unknown_hits", "max_gap_ms")}
    if any(v is None for v in counts.values()):
        plumbing.append("invalid slime counters")
    else:
        if counts["unknown_hits"]:
            plumbing.append("a slime hit came from a pool whose cast was never seen")
        if not 0 < counts["max_gap_ms"] <= 200:
            plumbing.append("the slime sampling had a gap over 200 ms or never ran")
    if last.get("mechanics_enabled") is not True:
        plumbing.append("the mechanic responder was off")
    if not any(isinstance(p, dict) and _int(p.get("casts")) for p in last.get("pools") or []):
        plumbing.append("no Slime Pool was ever cast")
    exposure_ms, alive, deaths, wipes = 0.0, {}, 0, 0
    for a, b in zip(rows, rows[1:]):
        native = a.get("native") if isinstance(a.get("native"), dict) else {}
        pools = (a.get("slime") or {}).get("pools") if isinstance(a.get("slime"), dict) else None
        live = any(isinstance(p, dict) and _int(p.get("casts")) and _int(p.get("last_ms")) is not None
                   and p["last_ms"] <= 1500 for p in pools or [])
        if (native.get("stage") == "running" and live and isinstance(a.get("observed_at"), (int, float))
                and isinstance(b.get("observed_at"), (int, float)) and b["observed_at"] > a["observed_at"]):
            exposure_ms += (b["observed_at"] - a["observed_at"]) * 1000
    for r in rows:
        native = r.get("native") if isinstance(r.get("native"), dict) else {}
        if native.get("active") is not True or native.get("stage") in OFFLINE_ENDED:
            continue
        wipes = max(wipes, _int((native.get("event") or {}).get("wipes")) or 0)
        for body in r.get("bodies") or []:
            if isinstance(body, dict) and body.get("slot") in range(1, 11) and type(body.get("alive")) is bool:
                if alive.get(body["slot"], True) and not body["alive"]:
                    deaths += 1
                alive[body["slot"]] = body["alive"]
    if exposure_ms <= 0:
        plumbing.append("no live Slime Pool was observed while the job ran")
    return dict(plumbing=plumbing, hits=counts["hits"], late_hits=counts["late_hits"],
                member_minutes=SLIME_MEMBERS * exposure_ms / 60000 if exposure_ms > 0 else None,
                deaths=deaths, wipes=wipes)


def poison_measures(child):
    """One Living Poison crossing from its own receipt: the hits either count saw (the native fixture's and
    mod-leeroy's `living_poison_minute`), the members' observed minutes, every death during observation, and the
    case's own crossing rules (`outcome`): the party walked the lanes to their end and every living member got there
    within the window after the leader (poison.verdict's cross rules; hits and deaths are judged by the A/B itself)."""
    o = child.get("observation") if isinstance(child.get("observation"), dict) else {}
    counts = child.get("log_counts") if isinstance(child.get("log_counts"), dict) else {}
    plumbing = list(child.get("plumbing_problems") or [])
    for key in ("verdict_error", "restore_error"):
        if child.get(key):
            plumbing.append(f"{key}: {child[key]}")
    native, logged = _int(o.get("poison_hit_events")), _int(counts.get("hit_events"))
    observe = _int(o.get("observe_ms"))
    members = o.get("members") if isinstance(o.get("members"), list) else None
    deaths = o.get("deaths") if isinstance(o.get("deaths"), list) else None
    if native is None or logged is None or not observe or not members or deaths is None:
        plumbing.append("no hit, time or death receipt")
        return dict(plumbing=plumbing, hits=None, member_minutes=None, deaths=None, outcome=[])
    outcome = []
    if o.get("crossed") is not True:
        outcome.append("the party never walked the lane to its end")
    elif any(not isinstance(m, dict) or (m.get("dead_at_end") is not True
             and not poison.finished_in_window(m.get("crossed_ms"), o.get("cross_ms"))) for m in members):
        outcome.append(f"a member did not reach the lanes' end within {poison.CROSS_WINDOW_MS // 1000} s of the leader")
    return dict(plumbing=plumbing, hits=max(native, logged), member_minutes=len(members) * observe / 60000,
                deaths=len(deaths), outcome=outcome)


def clouds_measures(child):
    """One clouds run from its own receipt: the cloud's poison hits over the members' observed minutes, every death,
    its exposures and time inside, the members it put in a cloud, and the case's own rule (`outcome`: every exposure
    answered, poison.py's)."""
    o = child.get("observation") if isinstance(child.get("observation"), dict) else {}
    plumbing = list(child.get("plumbing_problems") or [])
    for key in ("verdict_error", "restore_error"):
        if child.get(key):
            plumbing.append(f"{key}: {child[key]}")
    clouds = o.get("clouds")
    observe = _int(o.get("observe_ms"))
    deaths = o.get("deaths") if isinstance(o.get("deaths"), list) else None
    if not poison.clouds_valid(clouds) or not observe or deaths is None:
        plumbing.append("no cloud, time or death receipt")
        return dict(plumbing=plumbing, hits=None, member_minutes=None, deaths=None, outcome=[], exposures=None,
                    inside_ms=None, exposed_members=None)
    summary = poison.clouds_summary(clouds)
    outcome = []
    if summary["exposures"] and summary["stayed"] / summary["exposures"] > poison.CLOUD_STAYED_SHARE:
        outcome.append(f"members stayed in a cloud until it went in {summary['stayed']} of {summary['exposures']} "
                       f"exposures (over {poison.CLOUD_STAYED_SHARE:.0%})")
    # Per member by guid, each with no answer at CLOUD_STAYED_MS: its time inside, exposures, exits (`answers`),
    # first movements (`moves`, over the exposures it began standing still) and exit-based estimates (`estimates`).
    per_member = {m["guid"]: dict(inside_ms=m["inside_ms"], exposures=m["answered"] + m["stayed"] + m["died"],
                                  answers=list(m["answers"]) + [CLOUD_STAYED_MS] * m["stayed"],
                                  moves=list(m["moves"]) + [CLOUD_STAYED_MS] * m["still"],
                                  estimates=list(m["estimates"])
                                  + [CLOUD_STAYED_MS] * (m["moved"] + m["still"] - len(m["estimates"])))
                  for m in clouds["members"]}
    samples = _int(o.get("samples"))
    return dict(plumbing=plumbing, hits=clouds["hits"], member_minutes=CLOUD_MEMBERS * observe / 60000,
                deaths=len(deaths), outcome=outcome, exposures=summary["exposures"],
                inside_ms=sum(m["inside_ms"] for m in clouds["members"]), exposed_members=summary["exposed_members"],
                answers=[a for m in clouds["members"] for a in m["answers"]], stayed=summary["stayed"],
                moves=[a for m in per_member.values() for a in m["moves"]],
                estimates=[a for m in per_member.values() for a in m["estimates"]],
                moving_at_start=summary["moving_at_start"], tick_ms=observe / samples if samples else None,
                entries=sum(m["entries"] for m in clouds["members"]), answer_ms=summary["answer_ms"],
                combat_share=summary["combat_share"], dummy_share=summary["dummy_share"], cloud_members=per_member)


def follow_measures(child):
    """One follow run from its own receipt: the native fixture's Living Poison hits (none are expected away from the
    lanes) over the members' observed minutes, every death, its first moves (from his set-out), its starts by how they
    ended, how many members had a timed start, its legs and their full windows, its mean world tick, and the case's own
    rule (`outcome`, poison.py's; the A/B judges never-moved starts through K3 only). From the fall-behind format also
    each start from rest (`follow_records`: poison.follow_start), its arrived legs, and how many starts and members it
    timed from fall-behind; a block from before the fix has none (`follow_format` "setout")."""
    o = child.get("observation") if isinstance(child.get("observation"), dict) else {}
    plumbing = list(child.get("plumbing_problems") or [])
    for key in ("verdict_error", "restore_error"):
        if child.get(key):
            plumbing.append(f"{key}: {child[key]}")
    follow = o.get("follow")
    observe, hits = _int(o.get("observe_ms")), _int(o.get("poison_hit_events"))
    deaths = o.get("deaths") if isinstance(o.get("deaths"), list) else None
    if not poison.follow_valid(follow) or not observe or hits is None or deaths is None:
        plumbing.append("no follow, time, hit or death receipt")
        return dict(plumbing=plumbing, hits=None, member_minutes=None, deaths=None, outcome=[], follow_moves=None)
    samples = _int(o.get("samples"))
    tick = observe / samples if samples else None
    summary = poison.follow_summary(follow, tick)
    return dict(plumbing=plumbing, hits=hits, member_minutes=CLOUD_MEMBERS * observe / 60000, deaths=len(deaths),
                outcome=poison.follow_outcome(summary), follow_moves=summary["moves"], follow_still=summary["still"],
                follow_moving=summary["moving"], follow_timed=summary["timed"],
                follow_members_timed=sum(1 for m in follow["members"] if m["moved"] + m["still"]),
                follow_legs=summary["legs"], follow_windows=summary["leg_window_ms"], tick_ms=tick,
                follow_format=summary["format"], follow_arrived=summary["arrived"], follow_records=summary["records"],
                follow_own_timed=summary["own_timed"], follow_members_own_timed=summary["members_own_timed"])


def _read(path):
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None


def summarise(case, side, pair, child):
    """One child run as the judge reads it: its infrastructure, its receipts and its humanizer and pmon evidence."""
    out = Path(child["out"]) if isinstance(child.get("out"), str) else None
    record = dict(pair=pair, side=side, out=child.get("out"), child_ok=child.get("ok") is True,
                  stopped=child.get("stopped") is True, error=child.get("error"),
                  checkpoint=child.get("fixture_checkpoint_sha256"),
                  source={k: (child.get("source") or {}).get(k) for k in ("revisions", "worldserver_sha256")}
                  if isinstance(child.get("source"), dict) else None,
                  plumbing=[], humanizer=None, members=None, pmon_us=None, pmon_updates=None, world_us=None)
    if child.get("error"):
        record["plumbing"].append(f"run error: {child['error']}")
    if child.get("shutdown_error"):
        record["plumbing"].append(f"shutdown error: {child['shutdown_error']}")
    if not record["stopped"]:
        record["plumbing"].append("the realm did not stop")
    try:
        if case == "poison-cross":
            measures = poison_measures(child)
        elif case == "poison-clouds":
            measures = clouds_measures(child)
        elif case == "poison-follow":
            measures = follow_measures(child)
        else:
            if child.get("cleanup") is not True:
                record["plumbing"].append("the offline job's cleanup was not proved")
            text = _read(out / "observations.jsonl") if out else None
            rows = [json.loads(line) for line in text.splitlines() if line.strip()] if text else []
            measures = slime_measures(rows)
            record["gate_failure"] = child.get("gate_failure")
            record["reached"] = child.get("reached") is True
            # The case's own gate (an entry, an escape, a pool grown and 3 s all outside). A run stopped for a late
            # or unknown hit is judged by the hits and the plumbing instead.
            measures["outcome"] = [] if record["reached"] or record["gate_failure"] or child.get("error") else [
                "the raid never met the Slime Pool gate (an entry, an escape and 3 s all outside)"]
        record["plumbing"] += measures.pop("plumbing")
        record.update(measures)
        log = _read(out / "Server.log") if out else None
        if log is None:
            record["plumbing"].append("the run kept no Server.log")
        else:
            record["humanizer"] = minute_summary(log)
            record["members"] = member_summary(log)
            record["world_us"] = record["humanizer"]["totals"]["world_us"]
        stats = json.loads(_read(out / child.get("performance_file", "pmon_total.json")) or "null") if out else None
        record["pmon_us"] = pmon_per_update(stats)
        record["pmon_updates"] = pmon_update_count(stats)
    except (OSError, ValueError) as error:
        record["plumbing"].append(f"unreadable run evidence: {error}")
    if record["pmon_us"] is None:
        record["plumbing"].append("no pmon sample of the bots' AI updates")
    return record


def _pooled(runs, key):
    values = [r.get(key) for r in runs]
    return sum(values) if values and all(isinstance(v, (int, float)) for v in values) else None


def _world_per_update(world_us, updates):
    """The humanizer's world-thread microseconds spread over the bots' AI updates; None without both."""
    return world_us / updates if isinstance(world_us, (int, float)) and isinstance(updates, int) and updates else None


def _stacking(runs):
    """The pooled minute counters of one side, as shares (the play panel's definitions)."""
    totals = {k: sum(((r.get("humanizer") or {}).get("totals") or {}).get(k, 0) for r in runs)
              for k in SUMMED + OPTIONAL_SUMMED}
    observed = _ratio(totals["herd_milli"] / 1000, totals["starts"])
    chance = _ratio(totals["starts"], totals["defined"])
    return dict(samples=totals["samples"], within1=_ratio(totals["within1"], totals["samples"]),
                exact=_ratio(totals["exact"], totals["samples"]),
                herd_ratio=observed / chance if observed is not None and chance else None,
                facing=_ratio(totals["facing_turns"], totals["standing"]),
                in_hazard=_ratio(totals["in_hazard"], totals["samples"]),
                acted={k: totals[k] for k in ("nudges", "urgent_delays", "urgent_skipped", "urgent_ms",
                                              "cast_interrupts", "follow_delays", "follow_ms", "spaced", "rotated",
                                              "crowded", "lapses", "jittered", "urgent_absorbed")})


def _profiles_success(sides, measured, rate, misses, notes, case=None):
    """The profiles flip's keep targets: hits within +20% of control and the spread between members, scoped to what
    acted in the treatment (`measured["scope"]`). On poison-clouds the urgent spread is the target: nobody follows
    there, and the urgent delay is what the case is for; on poison-follow the follow spread is (the urgent spread
    never enters its scope: urgent answers are poison-clouds' to judge), and its hits target is K4's line, the ratio
    above the shared floor (round 4b), so below the floor the ratio does not judge."""
    if case == "poison-follow":
        keep_line = max(HIT_KEEP * rate["control"], rate["control"] + HIT_FLOOR)
        target = f"<= max({HIT_KEEP} x control, control + {HIT_FLOOR}) ({keep_line:.3f})"
    else:
        keep_line = HIT_KEEP * rate["control"]
        target = f"<= {HIT_KEEP} x control ({keep_line:.3f})"
    success = dict(hits=dict(value=rate["treatment"], target=target, met=rate["treatment"] <= keep_line))
    pairs = sorted({r.get("pair") for side in SIDES for r in sides[side]})
    basis, repeats = spread_basis(sides, len(pairs))
    by_pair = {side: [next((((r.get("members") or {}).get("members") or {}) for r in sides[side]
                            if r.get("pair") == p), {}) for p in pairs] for side in SIDES}
    spreads = {kind: judge_spread(by_pair["treatment"], by_pair["control"], kind, basis)
               for kind in ("follow", "urgent")}
    measured["spread"] = dict(spreads, basis=basis, identical_repeats=repeats)
    if basis == "per pair":
        notes.append(f"spread basis: per pair ({repeats} members drew identical delays in every run of a side, or the "
                     "pairs did not run on distinct seed salts): the pairs repeat one stream, so each pair is judged "
                     "alone and a majority must pass; pooling them would count the same draws again")
    acted = measured["treatment"]["stacking"]["acted"]
    scope = []
    follow = spreads["follow"]
    if not follow["measurable"] and case == "poison-clouds":
        notes.append("follow delays do not act in poison-clouds (nobody follows): the follow spread is not judged "
                     "here")
    elif not follow["measurable"]:
        misses.append(f"follow spread: fewer than {MIN_SPREAD_MEMBERS} members drew {MIN_MEMBER_DRAWS} or more follow "
                      "delays on both sides of a sample: run more pairs")
    else:
        scope.append("follow")
        first = follow["decisions"][0]
        success["follow_spread"] = dict(value=follow["ratio"], basis=basis,
                                        p=[d["treatment"]["p"] for d in follow["decisions"]],
                                        paired_p=[d["paired"]["p"] for d in follow["decisions"]],
                                        control=first["control"]["ratio"],
                                        target=f">= {SPREAD_KEEP}, members apart and above control beyond chance "
                                               f"(p < {SPREAD_ALPHA})", met=follow["ok"])
    if acted["jittered"]:
        scope.append("precision")
    else:
        notes.append("in the treatment, precision never moved a spot: this receipt does not cover it")
    urgent = spreads["urgent"]
    if case == "poison-follow":
        notes.append(f"scope: the treatment waited {acted['urgent_delays']} urgent delays; urgent answers are judged "
                     f"on poison-clouds, so a keep here covers {' and '.join(scope) or 'nothing'} only")
    elif acted["urgent_delays"] >= MIN_URGENT_WAITS and urgent["measurable"]:
        scope.append("urgent")
        success["urgent_spread"] = dict(value=urgent["ratio"], basis=basis,
                                        target=f">= {SPREAD_KEEP}, members apart and above control beyond chance "
                                               f"(p < {SPREAD_ALPHA})", met=urgent["ok"])
    elif case == "poison-clouds":
        misses.append(f"urgent spread: the treatment waited {acted['urgent_delays']} urgent delays; fewer than "
                      f"{MIN_SPREAD_MEMBERS} members drew {MIN_MEMBER_DRAWS} or more on both sides of a sample")
    else:
        notes.append(f"scope: the treatment waited {acted['urgent_delays']} urgent delays ({acted['urgent_skipped']} "
                     f"skipped by a deadline; {MIN_URGENT_WAITS} and a spread over {MIN_SPREAD_MEMBERS} members are "
                     "needed): the reaction scale and lapses on urgent answers (hazard exits, mechanic moves) are not "
                     f"judged here, so a keep covers {' and '.join(scope) or 'nothing'} only")
    if not scope:
        misses.append("nothing the profiles change acted in the treatment")
    measured["scope"] = scope
    measured["success"] = success
    misses[:0] = [f"{name}: {item['value']:.4f} against {item['target']}" if isinstance(item["value"], float)
                  else f"{name}: {item['value']} against {item['target']}"
                  for name, item in success.items() if not item["met"]]


def verdict(case, runs, *, pairs, error=None, flip="enable", stopped=None):
    """The A/B's verdict. Plumbing: the pairs are incomplete, not comparable or their evidence is missing, so nothing
    is judged. Behaviour: a kill criterion tripped (`kill`), or a success target was missed (`hold`); `keep` only
    when neither. `flip="profiles"` judges the skill profiles: both sides humanized, the spread between members as
    the keep line, scoped to what acted (`measured["scope"]`). A `stopped` A/B (the live realm's presence guard) is
    not_exercised on the pairs it completed, its reason in a note, unless the runs themselves are plumbing."""
    plumbing, kill, misses, notes = [], [], [], []
    runs = [r for r in runs if isinstance(r, dict)]
    sides = {side: [r for r in runs if r.get("side") == side] for side in SIDES}
    profiles = flip == "profiles"
    measured = dict(case=case, pairs=pairs, runs=len(runs), flip=flip)

    def result(decision):
        behavior = [f"kill: {k}" for k in kill] + [f"miss: {m}" for m in misses]
        return dict(ok=decision == "keep", decision=decision, kill=bool(kill) and not plumbing,
                    problems=plumbing + behavior, plumbing_problems=plumbing, behavior_problems=behavior,
                    kill_reasons=list(kill), misses=list(misses), notes=notes, measured=measured)

    if error:
        plumbing.append(f"A/B error: {error}")
    if stopped:
        notes.append(f"stopped: {stopped}")
    if pairs < MIN_PAIRS:
        plumbing.append(f"{pairs} pairs is a sample, never a receipt: {MIN_PAIRS} or more are needed")
    complete = sum(1 for p in range(1, pairs + 1) if all(any(r.get("pair") == p for r in sides[s]) for s in SIDES))
    measured["complete_pairs"] = complete
    if complete < pairs and not stopped:
        plumbing.append(f"only {complete} of {pairs} pairs completed")
    for r in runs:
        plumbing += [f"pair {r.get('pair')} {r.get('side')}: {p}" for p in r.get("plumbing") or []]
    if len({json.dumps(r.get("source"), sort_keys=True) for r in runs}) > 1 or any(not r.get("source") for r in runs):
        plumbing.append("the runs did not all measure the same candidate build")
    if len({r.get("checkpoint") for r in runs}) > 1 or any(not r.get("checkpoint") for r in runs):
        plumbing.append("the runs did not all restore the same fixture checkpoint")
    for side, want in (("control", 0), ("treatment", 1)):
        for r in sides[side]:
            h = r.get("humanizer")
            if not isinstance(h, dict):
                continue
            where = f"pair {r.get('pair')} {side}"
            on = 1 if profiles else want
            if h["invalid_switches"]:
                plumbing.append(f"{where}: mod-leeroy read a humanizer switch as invalid")
            if h["torn"]:
                plumbing.append(f"{where}: {h['torn']} humanizer_minute lines were cut short")
            if h["on"] and h["on"] != [on]:
                plumbing.append(f"{where}: a humanizer_minute line says on={1 - on}, not the side's {on}")
            if (side == "treatment" or profiles) and h["knobs"] and h["knobs"] != [[1, 1, 1]]:
                plumbing.append(f"{where}: a knob was off in a {side} line")
            if profiles:
                m = r.get("members") if isinstance(r.get("members"), dict) else {}
                if h["without_profiles"]:
                    plumbing.append(f"{where}: {h['without_profiles']} humanizer_minute lines carry no profiles=: a "
                                    "candidate without skill profiles")
                elif h["profiles"] and h["profiles"] != [want]:
                    plumbing.append(f"{where}: a humanizer_minute line says profiles={1 - want}, not the side's {want}")
                if m.get("torn"):
                    plumbing.append(f"{where}: {m['torn']} humanizer_member lines were cut short")
                if m.get("profiles") and m["profiles"] != [want]:
                    plumbing.append(f"{where}: a humanizer_member line says profiles={1 - want}, not the side's {want}")
            if case in OWNER_CASES and not h["totals"]["samples"]:
                plumbing.append(f"{where}: the humanizer's pass never sampled the party (Measure off, or the party "
                                "was not the owner's)")
            if case == "toc-slime-pools" and (side == "treatment" or profiles) and not h["lines"]:
                plumbing.append(f"{where}: no humanizer_minute: the humanizer never answered a mechanic move")
            if (side == "treatment" and r.get("pmon_us") is not None
                    and _world_per_update(r.get("world_us"), r.get("pmon_updates")) is None):
                plumbing.append(f"{where}: no world-thread time to spread over the bots' AI updates (world_us or "
                                "pmon's update count)")
    if plumbing:
        return result("invalid")
    if stopped:
        return result("not_exercised")

    rate = {}
    for side in SIDES:
        hits, minutes = _pooled(sides[side], "hits"), _pooled(sides[side], "member_minutes")
        rate[side] = hits / minutes if hits is not None and minutes else None
        pmon = [r["pmon_us"] for r in sides[side]]
        per_run = [dict(pair=r["pair"], out=r["out"], child_ok=r["child_ok"], pmon_us=r["pmon_us"],
                        world_us=r.get("world_us"), pmon_updates=r.get("pmon_updates"),
                        world_us_per_update=_world_per_update(r.get("world_us"), r.get("pmon_updates")),
                        **{k: r.get(k) for k in ("hits", "member_minutes", "deaths", "late_hits", "wipes")})
                   for r in sides[side]]
        world, updates = _pooled(sides[side], "world_us"), _pooled(sides[side], "pmon_updates")
        measured[side] = dict(hits=hits, member_minutes=minutes, hits_per_member_minute=rate[side],
                              deaths=_pooled(sides[side], "deaths"), pmon_us_per_update=sum(pmon) / len(pmon),
                              world_us=world, pmon_updates=updates,
                              world_us_per_update=_world_per_update(world, updates),
                              stacking=_stacking(sides[side]), runs=per_run)
    if rate["control"] is None or rate["treatment"] is None:
        plumbing.append("no exposure to compare hits over")
        return result("invalid")
    control, treatment = measured["control"], measured["treatment"]
    # poison-follow's profiles flip (PM, pre-registered; floor in round 4b): K4's hits line is the flip's own +20%
    # (HIT_KEEP) above the shared floor (the control's + HIT_FLOOR a member-minute), which judges below it; and only a
    # death beyond the control's kills, since both sides run the humanizer.
    follow_profiles = profiles and case == "poison-follow"
    line = max((HIT_KEEP if follow_profiles else HIT_RISE) * rate["control"], rate["control"] + HIT_FLOOR)
    measured["hit_line"] = line
    # poison-clouds' enable flip pays a stated hits cost for reacting like a person (CLOUDS_HIT_BUDGET), its own line;
    # its profiles flip, against the humanizer alone, keeps this one, as a relative kill (a failed control voids it).
    relative = []
    if follow_profiles and rate["treatment"] > line:
        kill.append(f"hits rose to {rate['treatment']:.3f} per member-minute against the control's "
                    f"{rate['control']:.3f}, over max({HIT_KEEP} x control, control + {HIT_FLOOR}) ({line:.3f})")
    elif rate["treatment"] > line and (case != "poison-clouds" or profiles):
        (relative if case == "poison-clouds" else kill).append(
            f"hits rose to {rate['treatment']:.3f} per member-minute against the control's {rate['control']:.3f}, "
            f"over the line {line:.3f}")
    if follow_profiles:
        if (treatment["deaths"] or 0) > (control["deaths"] or 0):
            kill.append(f"the treatment lost {treatment['deaths']} members, more than the control's "
                        f"{control['deaths'] or 0}")
    elif treatment["deaths"]:
        kill.append(f"the treatment lost {treatment['deaths']} members")
    if control["deaths"]:
        notes.append(f"the control lost {control['deaths']} members: its own baseline is not clean")
    # The case's own outcome rules: a treatment that fails them is never kept (a follow delay that leaves a member
    # behind must not pass); a control that fails them is a baseline that is not clean.
    for side in SIDES:
        failed = [f"pair {r['pair']} {side}: {o}" for r in sides[side] for o in r.get("outcome") or []]
        measured[side]["outcome_failures"] = failed
        if case == "poison-follow":
            continue  # its own rule (the never-moved share) reaches the decision through K3 only
        if side == "treatment":
            misses += failed
        else:
            notes += [f"{f}: the control failed its own case" for f in failed]
    # A whole bot AI update costs hundreds of microseconds and moves from run to run by more than the line, so the cost
    # kills only when the treatment is dearer in every pair as well; a mean over the line that the pairs disagree on is
    # a miss to look at, never a pass.
    deltas = [next(r["pmon_us"] for r in sides["treatment"] if r["pair"] == p)
              - next(r["pmon_us"] for r in sides["control"] if r["pair"] == p) for p in range(1, pairs + 1)]
    delta = sum(deltas) / len(deltas)
    measured["pmon_delta_us"], measured["pmon_pair_deltas_us"] = delta, deltas
    if delta > PMON_KILL_US and all(d > 0 for d in deltas):
        kill.append(f"the bots' AI updates cost {delta:.1f} us more with the humanizer on, over {PMON_KILL_US:.0f} us, "
                    "and more in every pair")
    elif delta > PMON_KILL_US:
        misses.append(f"cost: {delta:.1f} us more per AI update on average, over {PMON_KILL_US:.0f} us, but the pairs "
                      f"disagree ({', '.join(f'{d:+.1f}' for d in deltas)}): run more pairs")
    # The world-thread cost pmon never sees: the treatment's own `world_us`, spread over its bots' AI updates. A whole
    # run's world time is measured directly (no noisy update to subtract), so the pooled figure judges; a pair over
    # the line with the pool under it is a miss to look at.
    world_pairs = [next(r["world_us_per_update"] for r in treatment["runs"] if r["pair"] == p)
                   for p in range(1, pairs + 1)]
    measured["world_pair_us"] = world_pairs
    world = treatment["world_us_per_update"]
    if world > WORLD_KILL_US:
        kill.append(f"the humanizer's world-thread work cost {world:.1f} us per bot AI update, over "
                    f"{WORLD_KILL_US:.0f} us")
    elif any(v > WORLD_KILL_US for v in world_pairs):
        misses.append(f"world cost: {world:.1f} us per bot AI update pooled, but a pair is over {WORLD_KILL_US:.0f} us "
                      f"({', '.join(f'{v:.1f}' for v in world_pairs)}): run more pairs")
    notes.append("the cost lines: pmon times the bots' AI updates; the humanizer's world-thread pass and held-cast "
                 "scans are its own world_us, spread over the same updates (whole-run minutes over the job's updates, "
                 "so it errs high)")
    if profiles:
        if case == "poison-clouds":
            control_failed, exercised = _clouds_profiles(sides, measured, kill, relative, misses, notes)
            _profiles_success(sides, measured, rate, misses, notes, case)
            return _clouds_decision(kill, relative, control_failed, exercised, misses, notes, result)
        if case == "poison-follow":
            return _follow_profiles(sides, measured, rate, kill, misses, notes, result, pairs)
        _profiles_success(sides, measured, rate, misses, notes, case)
        return result("kill" if kill else "hold" if misses else "keep")
    acted = treatment["stacking"]["acted"]
    if case == "poison-clouds":
        return _clouds_verdict(sides, measured, rate, kill, misses, notes, result)
    owner = case in ("poison-cross", "poison-follow")
    quiet = [what for what, done in (
        ("H1 never reordered a spot", acted["spaced"] + acted["rotated"] + acted["crowded"]),
        (f"H2's urgent delay never held a bot ({acted['urgent_skipped']} answers a deadline cut, "
         f"{acted['urgent_absorbed']} the latency had spent): this receipt does not "
         "cover its hit cost", acted["urgent_delays"]),
        ("H2's follow delay never held a bot", acted["follow_delays"] if owner else 1),
        ("H3 never turned a member", acted["nudges"] if owner else 1)) if not done]
    notes += [f"in the treatment, {what}" for what in quiet]
    if case == "poison-follow":
        return _follow_verdict(sides, measured, kill, misses, notes, result, pairs)

    keep_line = HIT_KEEP * rate["control"]
    success = dict(hits=dict(value=rate["treatment"], target=f"<= {HIT_KEEP} x control ({keep_line:.3f})",
                             met=rate["treatment"] <= keep_line))
    a, b = control["stacking"], treatment["stacking"]
    if a["samples"] and b["samples"]:
        success["within1_falls"] = dict(value=b["within1"], control=a["within1"], target="below control",
                                        met=b["within1"] < a["within1"])
        success["exact_falls"] = dict(value=b["exact"], control=a["exact"], target="below control",
                                      met=b["exact"] < a["exact"])
        success["exact_under_2pct"] = dict(value=b["exact"], target=f"< {EXACT_KEEP}", met=b["exact"] < EXACT_KEEP)
        success["herd_near_chance"] = dict(value=b["herd_ratio"], control=a["herd_ratio"],
                                           target=f"<= {HERD_KEEP} x chance",
                                           met=b["herd_ratio"] is not None and b["herd_ratio"] <= HERD_KEEP)
        rises = b["facing"] is not None and a["facing"] is not None and b["facing"] > a["facing"]
        success["facing_rises"] = dict(value=b["facing"], control=a["facing"], his=HIS_FACING,
                                       target=f"above control and within {FACING_BAND[0]}-{FACING_BAND[1]}",
                                       met=rises and FACING_BAND[0] <= b["facing"] <= FACING_BAND[1])
    else:
        notes.append("stacking, herd and facing were not measured: the humanizer's pass sampled no members on one "
                     "side (an offline raid's members are fenced from it, busy:training_owner, as on live)")
    measured["success"] = success
    misses[:0] = [f"{name}: {item['value']:.4f} against {item['target']}" if isinstance(item["value"], float)
                  else f"{name}: {item['value']} against {item['target']}"
                  for name, item in success.items() if not item["met"]]
    return result("kill" if kill else "hold" if misses else "keep")


def _inside_per_exposure(runs):
    """Mean ms inside a cloud per exposure, pooled over a side's runs; None without exposures."""
    inside, exposures = _pooled(runs, "inside_ms"), _pooled(runs, "exposures")
    return inside / exposures if inside is not None and exposures else None


def _clouds_answers(runs):
    """A side's exits (first steps out), pooled over its runs: every answer, and each stayed exposure at
    CLOUD_STAYED_MS."""
    out = []
    for r in runs:
        out += [a for a in r.get("answers") or [] if type(a) is int]
        out += [CLOUD_STAYED_MS] * (r.get("stayed") or 0)
    return out


def _clouds_list(runs, key):
    """A side's `moves` or `estimates` (each with no answer already at CLOUD_STAYED_MS), pooled over its runs."""
    return [a for r in runs for a in r.get(key) or [] if type(a) is int]


def _reaction_key(sides):
    """Which reading the bands judge: the measured first movement while every run's world tick resolves it, else the
    exit less the walk to the edge."""
    ticks = [r.get("tick_ms") for side in SIDES for r in sides[side]]
    fine = bool(ticks) and all(type(t) in (int, float) and t <= FIRST_MOVE_RESOLUTION_MS for t in ticks)
    return "moves" if fine else "estimates"


def _answer_stats(answers):
    if not answers:
        return dict(n=0, mean_ms=None, median_ms=None, p90_ms=None)
    return dict(n=len(answers), mean_ms=sum(answers) / len(answers), median_ms=poison._quantile(answers, 0.5),
                p90_ms=poison._quantile(answers, 0.9))


def _clouds_gates(sides, measured, notes, members_drew=None):
    """poison-clouds' two gates. `control_failed`: a control run failed its own case (deaths, or members staying in
    clouds over poison.CLOUD_STAYED_SHARE): the baseline is not clean, so nothing is kept against it. `exercised`:
    EVERY treatment run waited URGENT_MIN_WAITS urgent delays and had URGENT_MIN_MEMBERS members a cloud began with
    inside it (and, given `members_drew` per pair, that many members whose own lines show an urgent draw)."""
    failed = [f"pair {r['pair']}: " + "; ".join((r.get("outcome") or []) + (
        [f"{r['deaths']} deaths"] if r.get("deaths") else [])) for r in sides["control"]
        if r.get("outcome") or r.get("deaths")]
    per_run = []
    for r in sides["treatment"]:
        waits = ((r.get("humanizer") or {}).get("totals") or {}).get("urgent_delays", 0)
        exposed = r.get("exposed_members")
        drew = members_drew.get(r["pair"]) if members_drew is not None else None
        per_run.append(dict(pair=r["pair"], waits=waits, exposed_members=exposed, members_drew=drew,
                            exercised=waits >= URGENT_MIN_WAITS and type(exposed) is int
                            and exposed >= URGENT_MIN_MEMBERS
                            and (members_drew is None or (type(drew) is int and drew >= URGENT_MIN_MEMBERS))))
    exercised = bool(per_run) and all(run["exercised"] for run in per_run)
    measured["urgent"] = dict(runs=per_run, exercised=exercised,
                              waited=sum(run["waits"] for run in per_run))
    measured["control_failures"] = failed
    if failed:
        notes.append("control_failed: a control run failed its own case, so nothing is judged against it: "
                     + " | ".join(failed))
    if not exercised:
        short = [run for run in per_run if not run["exercised"]]
        notes.append("not exercised: " + "; ".join(
            f"pair {run['pair']} waited {run['waits']} urgent delays with {run['exposed_members']} members a cloud "
            f"began with inside" + (f" and {run['members_drew']} with an urgent draw of their own"
                                    if run["members_drew"] is not None else "") for run in short)
            + f" (every treatment run needs {URGENT_MIN_WAITS} waits and {URGENT_MIN_MEMBERS} members)")
    return bool(failed), exercised


def _clouds_report(sides, measured):
    """What the receipt shows beside the verdict: each side's reaction (n, mean, median, p90: the measured first
    movement, or the exit-based estimate when a run's world tick is too coarse, `reaction_basis`) against his own
    dodge, both readings apart, its exits (first steps out) and time inside per exposure, entries per exposure, the
    exposures begun already moving (no reaction to time), the treatment's realized urgent delay, and the fight's
    covariates (shares of member ticks in combat and fighting the dummy)."""
    key = _reaction_key(sides)
    measured["reaction_basis"] = ("first move out (measured, one world tick)" if key == "moves" else
                                  "exit less the walk to the edge at run speed (estimate)")
    measured["reaction_key"] = key
    for side in SIDES:
        runs = sides[side]
        exposures = _pooled(runs, "exposures")
        measured[side]["reaction"] = _answer_stats(_clouds_list(runs, key))
        measured[side]["first_move"] = _answer_stats(_clouds_list(runs, "moves"))
        measured[side]["first_move_estimate"] = _answer_stats(_clouds_list(runs, "estimates"))
        moving = _pooled(runs, "moving_at_start") or 0
        timed = len(_clouds_list(runs, "moves"))
        measured[side]["moving_at_start"] = moving
        measured[side]["moving_at_start_share"] = moving / (moving + timed) if moving + timed else None
        measured[side]["tick_ms"] = [r.get("tick_ms") for r in runs]
        measured[side]["exit"] = _answer_stats(_clouds_answers(runs))
        measured[side]["entries_per_exposure"] = (_pooled(runs, "entries") / exposures
                                                  if exposures and _pooled(runs, "entries") is not None else None)
        measured[side]["inside_ms_per_exposure"] = _inside_per_exposure(runs)
        measured[side]["combat_share"] = [r.get("combat_share") for r in runs]
        measured[side]["dummy_share"] = [r.get("dummy_share") for r in runs]
    acted = measured["treatment"]["stacking"]["acted"]
    measured["treatment"]["realized_urgent_ms"] = (acted["urgent_ms"] / acted["urgent_delays"]
                                                   if acted["urgent_delays"] else None)
    measured["his_dodge_median_ms"] = HIS_DODGE_MEDIAN_MS
    shares = [measured[side]["moving_at_start_share"] for side in ("control", "treatment")]
    measured["moving_at_start_imbalance"] = (None not in shares and abs(shares[0] - shares[1]) > MOVING_SHARE_GAP)


def _moving_note(measured):
    """The receipt's flag when the two sides' shares of exposures begun moving out differ by over MOVING_SHARE_GAP."""
    if not measured["moving_at_start_imbalance"]:
        return []
    a, b = (measured[side]["moving_at_start_share"] for side in ("control", "treatment"))
    return [f"moving_at_start imbalance: {b:.0%} of the treatment's exposures began with the member already moving out "
            f"against {a:.0%} of the control's (over {MOVING_SHARE_GAP:.0%} apart): the reactions are timed over "
            "different exposures"]


def _clouds_decision(kill, relative, control_failed, exercised, misses, notes, result):
    """The clouds order: an absolute kill (a treatment death, the cost lines, the human band) first; then a control
    that failed its own case, which voids every line that compares against it; then a relative kill (hits, exit);
    then not_exercised; then hold or keep."""
    if kill:
        kill += relative
        return result("kill")
    if control_failed:
        if relative:
            notes.append("set aside against a failed control: " + "; ".join(relative))
        return result("control_failed")
    if relative:
        kill += relative
        return result("kill")
    if not exercised:
        return result("not_exercised")
    return result("hold" if misses else "keep")


def _clouds_verdict(sides, measured, rate, kill, misses, notes, result):
    """poison-clouds, the enable flip (PM ruling R-A): the human band. Absolute kills: a treatment death and the cost
    lines (shared), a median reaction (poison to first move out) over CLOUDS_MEDIAN_MS or a p90 over CLOUDS_P90_MS.
    Relative kills: hits over CLOUDS_HIT_BUDGET x the control's, a median exit more than CLOUDS_EXIT_TOLERANCE_MS after
    the control's. Then the order of _clouds_decision; a keep needs all of it to hold."""
    _clouds_report(sides, measured)
    control_failed, exercised = _clouds_gates(sides, measured, notes)
    notes += _moving_note(measured)
    relative = []
    budget = max(CLOUDS_HIT_BUDGET * rate["control"], rate["control"] + HIT_FLOOR)
    measured["clouds_hit_budget"] = budget
    if rate["treatment"] > budget:
        relative.append(f"hits rose to {rate['treatment']:.3f} per member-minute against the control's "
                        f"{rate['control']:.3f}, over the human-reaction budget {budget:.3f} ({CLOUDS_HIT_BUDGET}x)")
    exits = (measured["control"]["exit"], measured["treatment"]["exit"])
    if exits[0]["n"] and exits[1]["n"]:
        line = exits[0]["median_ms"] + CLOUDS_EXIT_TOLERANCE_MS
        measured["exit_line_ms"] = line
        if exits[1]["median_ms"] > line:
            relative.append(f"the members' median exit from a cloud took {exits[1]['median_ms']} ms against the "
                            f"control's {exits[0]['median_ms']} ms, over its {line} ms ({CLOUDS_EXIT_TOLERANCE_MS} ms, "
                            "one human reaction)")
    else:
        misses.append("no exit from a cloud was measured on a side")
    reaction, basis = measured["treatment"]["reaction"], measured["reaction_basis"]
    if measured["reaction_key"] != "moves":
        notes.append(f"the reaction is an estimate: a run's world tick was over {FIRST_MOVE_RESOLUTION_MS} ms, too "
                     "coarse for the first move out, so it is read as the exit less the walk to the edge")
    if reaction["n"] < URGENT_MIN_WAITS:
        misses.append(f"only {reaction['n']} reactions were measured in the treatment (members standing still when "
                      f"the poison began; {URGENT_MIN_WAITS} are needed)")
    if reaction["n"]:
        if reaction["median_ms"] > CLOUDS_MEDIAN_MS:
            kill.append(f"the members' median reaction to a cloud ({basis}) took {reaction['median_ms']} ms, over "
                        f"{CLOUDS_MEDIAN_MS} ms (his dodge median {HIS_DODGE_MEDIAN_MS} ms plus 250)")
        if reaction["p90_ms"] > CLOUDS_P90_MS:
            kill.append(f"the members' p90 reaction to a cloud ({basis}) took {reaction['p90_ms']} ms, over "
                        f"{CLOUDS_P90_MS} ms")
    notes.append("stacking, herd and facing are reported, not judged: a fight under clouds is not his walk")
    return _clouds_decision(kill, relative, control_failed, exercised, misses, notes, result)


def _clouds_profiles(sides, measured, kill, relative, misses, notes):
    """poison-clouds, the profiles flip (PM ruling R-B), against #597's humanizer as its control. Absolute kills (into
    `kill`): a treatment death and the cost lines (shared), any profiled member's median reaction (poison to its
    first move out, or the exit-based estimate as `reaction_basis` says) over PROFILE_WORST_MEDIAN_MS (members with
    MIN_MEMBER_DRAWS reactions; fewer are noted, not judged) and over its own control median by more than
    PROFILE_WORST_RISE_MS (the band alone, with a note, when the control has fewer than MIN_MEMBER_DRAWS of it); the
    receipt lists every member over the band (`members_over_line`) and the slowest (`worst_member`). Relative kills
    (into `relative`, voided by a failed control): hits over the A/B's line (shared; the 1.2x keep target is
    _profiles_success's) and time inside paired by member (each pair's mean, over the members in both runs, of the rise
    per exposure; kill when the mean over pairs is over PROFILE_INSIDE_TOLERANCE_MS and so is a majority of pairs, a
    miss when the pairs disagree). Returns (control_failed, exercised): every treatment run must also show
    URGENT_MIN_MEMBERS members whose own humanizer_member lines drew an urgent delay (they count every draw whole,
    whatever the anchor left to wait)."""
    _clouds_report(sides, measured)
    notes += _moving_note(measured)
    members_drew = {r["pair"]: sum(1 for m in ((r.get("members") or {}).get("members") or {}).values()
                                   if m.get("urgent", 0) > 0) for r in sides["treatment"]}
    control_failed, exercised = _clouds_gates(sides, measured, notes, members_drew)
    pairs = sorted({r["pair"] for r in sides["treatment"]})
    rises = []
    for p in pairs:
        t, c = (next((r for r in sides[side] if r["pair"] == p), {}).get("cloud_members") or {}
                for side in ("treatment", "control"))
        per_member = [t[g]["inside_ms"] / t[g]["exposures"] - c[g]["inside_ms"] / c[g]["exposures"]
                      for g in t if g in c and t[g]["exposures"] and c[g]["exposures"]]
        rises.append(dict(pair=p, members=len(per_member),
                          rise_ms=sum(per_member) / len(per_member) if per_member else None))
    paired = [r["rise_ms"] for r in rises if r["rise_ms"] is not None]
    mean = sum(paired) / len(paired) if paired and len(paired) == len(rises) else None
    over = sum(1 for v in paired if v > PROFILE_INSIDE_TOLERANCE_MS)
    measured["inside_paired"] = dict(pairs=rises, mean_rise_ms=mean, tolerance_ms=PROFILE_INSIDE_TOLERANCE_MS)
    if mean is None:
        misses.append("time inside: a pair had no member measured in both runs")
    elif mean > PROFILE_INSIDE_TOLERANCE_MS and over * 2 > len(rises):
        relative.append(f"members stayed {mean:.0f} ms longer inside a cloud per exposure than in the control, paired "
                        f"by member, over the {PROFILE_INSIDE_TOLERANCE_MS:.0f} ms tolerance in {over} of {len(rises)} "
                        "pairs")
    elif mean > PROFILE_INSIDE_TOLERANCE_MS:
        misses.append(f"time inside: {mean:.0f} ms longer per exposure on average, paired by member, over "
                      f"{PROFILE_INSIDE_TOLERANCE_MS:.0f} ms, but only {over} of {len(rises)} pairs agree: run more "
                      "pairs")
    key, basis = measured["reaction_key"], measured["reaction_basis"]
    reactions = {side: {} for side in SIDES}
    for side in SIDES:
        for r in sides[side]:
            for guid, m in (r.get("cloud_members") or {}).items():
                reactions[side].setdefault(guid, []).extend(m.get(key) or [])
    # Every member with MIN_MEMBER_DRAWS reactions, each against itself in the control (PM ruling 2026-12-15).
    bands, over = _member_bands(reactions["treatment"], reactions["control"], line=PROFILE_WORST_MEDIAN_MS,
                                what=f"median reaction to a cloud ({basis})", values="reactions to a cloud",
                                short="reactions", kill_into=kill, notes=notes)
    # A failed control's stayed exposures count at the cloud's life in its members' medians, which can spare a member
    # over the band; never a false keep (a failed control is never kept against), but the receipt says which.
    for b in over if control_failed else ():
        if not b["kill"] and b["judged"] == "both lines":
            notes.append(f"member {b['guid']}'s control median of {b['control_median_ms']} ms comes from a control "
                         f"that failed its own case, where an exposure stayed in counts at {CLOUD_STAYED_MS} ms: its "
                         f"rise of {b['rise_ms']} ms may read low (a failed control is never a keep)")
    if not bands:
        measured["worst_member"], measured["members_over_line"] = None, []
        misses.append(f"no member gave {MIN_MEMBER_DRAWS} reactions to a cloud in the treatment")
        return control_failed, exercised
    worst = max(bands.values(), key=lambda b: b["median_ms"])
    measured["worst_member"] = dict(worst, line_ms=PROFILE_WORST_MEDIAN_MS, rise_line_ms=PROFILE_WORST_RISE_MS,
                                    basis=basis)
    measured["members_over_line"] = over
    return control_failed, exercised


def _member_band(guid, treated, own, line=PROFILE_WORST_MEDIAN_MS):
    """One member's band on the profiles flip (PM rulings 2026-12-15 and 2026-12-16, pre-registered): its treatment
    median (MIN_MEMBER_DRAWS or more values) kills when over `line` (PROFILE_WORST_MEDIAN_MS for a reaction to a cloud,
    PROFILE_FOLLOW_WORST_MS for a start from fall-behind) and over its own control median by more than
    PROFILE_WORST_RISE_MS; with fewer than MIN_MEMBER_DRAWS control values (none included) the band alone judges it."""
    median, base = poison._quantile(treated, 0.5), poison._quantile(own, 0.5)
    alone = len(own) < MIN_MEMBER_DRAWS
    rise = median - base if base is not None else None
    kill = median > line and (alone or rise > PROFILE_WORST_RISE_MS)
    return dict(guid=guid, median_ms=median, n=len(treated), control_median_ms=base, control_n=len(own), rise_ms=rise,
                judged="band alone" if alone else "both lines", kill=kill)


def _member_bands(treated, control, *, line, what, values, short, kill_into, notes):
    """Every profiled member against itself (_member_band at `line`): `treated` and `control` map a guid to its values
    on each side. A member with fewer than MIN_MEMBER_DRAWS values in the treatment is not judged, nor is one only
    the control timed; one with fewer in the control is judged on the line alone; one over the line within
    PROFILE_WORST_RISE_MS of its own control is as slow without its profile. A note names each; each kill goes to
    `kill_into`. `what` names the median ("median start from fall-behind"), `values` and `short` the values in full
    and in short ("starts from fall-behind", "starts"). Returns (bands by guid, the members over the line, slowest
    first)."""
    bands = {g: _member_band(g, a, control.get(g, []), line)
             for g, a in sorted(treated.items()) if len(a) >= MIN_MEMBER_DRAWS}
    for g, a in sorted(treated.items()):
        if len(a) < MIN_MEMBER_DRAWS:
            notes.append(f"member {g} gave {len(a)} {values} in the treatment (fewer than {MIN_MEMBER_DRAWS}): not "
                         f"judged on the {line} ms line")
    for g, a in sorted(control.items()):
        if g not in treated:
            notes.append(f"member {g} gave {len(a)} {values} in the control and none in the treatment: not judged")
    over = sorted((b for b in bands.values() if b["median_ms"] > line), key=lambda b: (-b["median_ms"], b["guid"]))
    for b in bands.values():
        if b["judged"] == "band alone":
            notes.append(f"member {b['guid']}'s control gave {b['control_n']} {values} (fewer than "
                         f"{MIN_MEMBER_DRAWS}): it is judged on the {line} ms line alone")
    for b in over:
        took = f"member {b['guid']}'s {what} took {b['median_ms']} ms (n {b['n']}), over {line} ms"
        own = f"its own control median of {b['control_median_ms']} ms (n {b['control_n']})"
        if b["kill"] and b["judged"] == "band alone":
            kill_into.append(f"{took}, on the line alone: its control gave {b['control_n']} {short} (fewer than "
                             f"{MIN_MEMBER_DRAWS})")
        elif b["kill"]:
            kill_into.append(f"{took}, and {b['rise_ms']} ms over {own}: more than {PROFILE_WORST_RISE_MS} ms")
        else:
            notes.append(f"{took}, but within {PROFILE_WORST_RISE_MS} ms of {own}: as slow without its profile, so "
                         "no kill")
    return bands, over


def _follow_side(runs):
    """One side's follow readout. From fall-behind (`starts`: n, mean, median, p90 of every start timed from its own
    fall-behind, a never-moved one at its hold to the leg's close; `k2_starts` the same over K2's population, the moved
    starts not busy when they fell behind, busy inside the hold or not), the starts by how they ended (moved and never
    moved, arrived legs apart, moves with no fall-behind standing), the never-moved share, the busy starts (`busy`: how
    many, how many busy at the fall-behind and how many only in the hold, and by kind), the casts begun between a
    fall-behind and the first move; from his set-out, kept beside it and reported (`setout`: a never-moved start at the
    longest leg window plus one world tick, above every measured start); the minute lines' follow delays and their ms,
    and the mean follow draw (follow_ms / follow_delays: the drawn delay, not the hold it realized); the starts carried
    over from the last leg (`carried`: never timed, their outcome in the never-moved share). `_judged` (K2's population)
    is for the verdict and leaves the receipt."""
    totals = [((r.get("humanizer") or {}).get("totals") or {}) for r in runs]
    delays = sum(t.get("follow_delays", 0) for t in totals)
    drawn = sum(t.get("follow_ms", 0) for t in totals)
    moves = [a for r in runs for a in r.get("follow_moves") or [] if type(a) is int]
    windows = [a for r in runs for a in r.get("follow_windows") or [] if type(a) is int]
    ticks = [r["tick_ms"] for r in runs if isinstance(r.get("tick_ms"), (int, float))]
    setout_still = _pooled(runs, "follow_still") or 0
    still_ms = poison.follow_still_ms(windows, moves, max(ticks, default=None))
    records = [dict(x, pair=r.get("pair")) for r in runs for x in r.get("follow_records") or []]
    timed = [x for x in records if x["end"] in poison.FOLLOW_TIMED_ENDS]
    own = [x for x in timed if x["own_ms"] is not None]
    judged = [x for x in own if x["end"] == "moved" and not x["busy_fall"]]
    busy = [x for x in timed if x["busy"]]
    still = sum(1 for x in timed if x["end"] == "still")
    spells = Counter(str(c["spell"]) for x in timed for c in x["casts"])
    return dict(
        starts=_answer_stats([x["own_ms"] for x in own]), k2_starts=_answer_stats([x["own_ms"] for x in judged]),
        moved=len(timed) - still, still=still, arrived=sum(1 for x in records if x["end"] == "arrived"),
        moving=_pooled(runs, "follow_moving"), never_moved_share=still / len(timed) if timed else None,
        moved_unanchored=sum(1 for x in timed if x["end"] == "moved" and x["fall_ms"] < 0),
        carried=sum(1 for x in timed if x["carried"]),
        busy=dict(starts=len(busy), at_fall=sum(1 for x in busy if x["busy_fall"]),
                  in_hold=sum(1 for x in busy if not x["busy_fall"]),
                  kinds={name: sum(1 for x in busy if (x["busy_fall"] | x["busy_hold"]) & bit)
                         for name, bit in poison.BUSY_KINDS.items()}),
        casts_in_hold=dict(starts=sum(1 for x in timed if x["cast_count"]),
                           casts=sum(x["cast_count"] for x in timed), spells=dict(sorted(spells.items()))),
        setout=_answer_stats(moves + [still_ms] * setout_still), setout_still=setout_still, setout_still_ms=still_ms,
        follow_delays=delays, follow_ms=drawn, mean_follow_draw_ms=drawn / delays if delays else None,
        runs=[dict(pair=r["pair"], seed_salt=r.get("seed_salt"),
                   seed_salts_logged=(r.get("humanizer") or {}).get("seed_salts"), format=r.get("follow_format"),
                   follow_delays=t.get("follow_delays", 0), follow_ms=t.get("follow_ms", 0),
                   own_timed=r.get("follow_own_timed"), members_own_timed=r.get("follow_members_own_timed"),
                   setout_timed=r.get("follow_timed"), arrived=r.get("follow_arrived"), legs=r.get("follow_legs"),
                   tick_ms=r.get("tick_ms"))
              for r, t in zip(runs, totals)],
        _judged=judged)


def _follow_report(sides, measured, pairs):
    """poison-follow's readout: each side's (_follow_side), the realized effect from fall-behind (`median_shift_ms`,
    the treatment's median start less the control's) and from his set-out (`setout_median_shift_ms`, reported), the
    receipts' format (`fall_behind`, or `setout` when a run's block is from before the fix), the world tick, and each
    pair's seed salt (_pair_salts)."""
    report = {side: _follow_side(sides[side]) for side in SIDES}
    for key, out in (("starts", "median_shift_ms"), ("setout", "setout_median_shift_ms")):
        medians = (report["control"][key]["median_ms"], report["treatment"][key]["median_ms"])
        report[out] = medians[1] - medians[0] if None not in medians else None
    formats = {r.get("follow_format") for side in SIDES for r in sides[side]}
    report["format"] = "fall_behind" if formats == {"fall_behind"} else "setout"
    ticks = [r["tick_ms"] for side in SIDES for r in sides[side] if isinstance(r.get("tick_ms"), (int, float))]
    report["tick_ms"] = max(1, math.ceil(max(ticks, default=0)))
    report["salts"], report["independent_pairs"] = _pair_salts(sides, pairs)
    measured["follow"] = report
    return report


def _follow_own(runs):
    """A side's starts timed from their own fall-behind (the readout's `starts`: moved and never moved, carried and
    unanchored out), by guid."""
    out = {}
    for r in runs:
        for x in r.get("follow_records") or []:
            if x["end"] in poison.FOLLOW_TIMED_ENDS and x["own_ms"] is not None:
                out.setdefault(x["guid"], []).append(x["own_ms"])
    return out


def _follow_floors(report, notes):
    """poison-follow's not_exercised floors: whether every treatment run drew FOLLOW_MIN_DELAYS follow delays and timed
    FOLLOW_MIN_STARTS starts from fall-behind over FOLLOW_MIN_MEMBERS members, with a note naming each run short of
    them, and one when the pairs did not run on distinct salts."""
    treatment = report["treatment"]
    short = [run for run in treatment["runs"]
             if run["follow_delays"] < FOLLOW_MIN_DELAYS or (run["own_timed"] or 0) < FOLLOW_MIN_STARTS
             or (run["members_own_timed"] or 0) < FOLLOW_MIN_MEMBERS]
    exercised = bool(treatment["runs"]) and not short
    report["exercised"] = exercised and report["independent_pairs"]
    if short:
        notes.append("not exercised: " + "; ".join(
            f"pair {run['pair']} drew {run['follow_delays']} follow delays and timed {run['own_timed'] or 0} starts "
            f"from fall-behind over {run['members_own_timed'] or 0} members" for run in short)
            + f" (every treatment run needs {FOLLOW_MIN_DELAYS} delays and {FOLLOW_MIN_STARTS} starts timed from "
            f"fall-behind over {FOLLOW_MIN_MEMBERS} members)")
    if not report["independent_pairs"]:
        notes.append("not exercised: the pairs did not run on distinct seed salts (each pair's salt, staged on both "
                     "arms and stated by each run's world: " + "; ".join(
                         f"pair {row['pair']} {row['salt']} (logged control {row['echoed']['control']}, treatment "
                         f"{row['echoed']['treatment']})" for row in report["salts"]) + ")")
    return exercised


def _follow_k1(report, kill, misses):
    """K1: the treatment's mean follow draw within FOLLOW_DRAW_BAND_MS, judged over FOLLOW_MIN_DRAWS draws."""
    low, high = FOLLOW_DRAW_BAND_MS
    draws, mean = report["treatment"]["follow_delays"], report["treatment"]["mean_follow_draw_ms"]
    report["k1"] = dict(draws=draws, mean_ms=mean, band_ms=list(FOLLOW_DRAW_BAND_MS), judged=draws >= FOLLOW_MIN_DRAWS)
    if draws < FOLLOW_MIN_DRAWS:
        misses.append(f"too few draws to check the follow draw: {draws} pooled ({FOLLOW_MIN_DRAWS} are needed)")
    elif not low <= mean <= high:
        kill.append(f"the mean follow draw was {mean:.0f} ms over {draws} draws, outside {low}-{high} ms (the normal "
                    "class's mean 1.5 s)")


def _follow_k2(report, judged, relative, profiles=False):
    """K2, a hold that outlives its draw: start by start against its member's own line, over the moved starts not busy
    when they fell behind (a start that turned busy in its hold is judged); `judged` holds each side's. The enable
    flip's line is FOLLOW_CLAMP_MS + the control's p90 over the same kind of starts + the member's AI update + one
    tick. On the profiles flip (round 4b) the control is humanized, so its p90 already holds #597's draw and cannot
    stand in for un-held latency: the line is FOLLOW_CLAMP_MS + PROFILE_FOLLOW_K2_UPDATES of the member's AI updates
    (the arm and the release) + one tick, and the control's starts are not read."""
    p90 = None if profiles else poison._quantile([x["own_ms"] for x in judged[0]], 0.9)
    updates = PROFILE_FOLLOW_K2_UPDATES if profiles else 1
    base = FOLLOW_CLAMP_MS + (p90 or 0) + report["tick_ms"]

    def line(guid):
        return base + updates * (FOLLOW_REACT_MS + guid % FOLLOW_REACT_SPREAD)
    late = [dict(guid=x["guid"], leg=x["leg"], pair=x.get("pair"), own_ms=x["own_ms"], line_ms=line(x["guid"]),
                 busy_fall=x["busy_fall"], busy_hold=x["busy_hold"], busy_last_ms=x["busy_last_ms"],
                 cast_count=x["cast_count"])
            for x in judged[1] if x["own_ms"] > line(x["guid"])]
    n = len(judged[1])
    report["k2"] = dict(control_p90_ms=p90, ai_updates=updates, tick_ms=report["tick_ms"], base_line_ms=base,
                        late=len(late), starts=n, share=len(late) / n, late_starts=late)
    if 100 * len(late) > FOLLOW_LATE_PERCENT * n:
        count = {1: "one", 2: "two", 3: "three", 4: "four"}.get(updates, str(updates))
        terms = (f"{count} of the member's AI updates ({updates} x ({FOLLOW_REACT_MS} + guid % {FOLLOW_REACT_SPREAD}) "
                 "ms: the arm and the release)" if profiles else
                 f"the control's p90 {p90} ms + the member's AI update ({FOLLOW_REACT_MS} + guid % "
                 f"{FOLLOW_REACT_SPREAD} ms)")
        relative.append(f"{len(late)} of {n} treatment starts free at their fall-behind ({len(late) / n:.1%}) "
                        f"came more than {FOLLOW_CLAMP_MS} ms (the clamp) + {terms} + one tick "
                        f"({report['tick_ms']} ms) after their own fall-behind: a hold that outlived its draw "
                        f"(over {FOLLOW_LATE_PERCENT}%)")


def _follow_k3(report, relative, misses):
    """K3: the never-moved share against the control's (arrived legs out, busy starts in), exactly in whole starts."""
    (cs, cn), (ts, tn) = ((side["still"], side["moved"] + side["still"])
                          for side in (report["control"], report["treatment"]))
    if not cn or not tn:
        misses.append("no follow start from rest was timed on a side")
    elif 100 * (ts * cn - cs * tn) > FOLLOW_STILL_GAP_POINTS * tn * cn:
        relative.append(f"the treatment's members never followed in {ts} of {tn} starts from rest ({ts / tn:.1%}) "
                        f"against the control's {cs} of {cn} ({cs / cn:.1%}): over it by more than "
                        f"{FOLLOW_STILL_GAP_POINTS} point (arrived legs out, busy and carried starts in)")


def _follow_verdict(sides, measured, kill, misses, notes, result, pairs):
    """poison-follow's pre-registered lines (see FOLLOW_*), with the PM's round-1 order: absolute kills (K4's shared
    deaths, cost and hits lines, already in `kill`; K1 the mean draw), then pairs not on distinct salts (not_exercised:
    the relative lines' counts carry replayed draws, so their kills are set aside in a note), then the relative kills
    (K2 a hold that outlives its draw, K3 the never-moved share, a median shift over the band), then the other
    not_exercised floors, then hold (a miss: a shift under the band, too few draws to check K1, receipts with no
    fall-behind) or keep. No control gate: K3 is relative to the control. The set-out timing, busy and carried starts,
    casts begun in a hold, stacking, herd and facing are reported, not judged."""
    report = _follow_report(sides, measured, pairs)
    relative = []
    measured["success"] = {}
    notes.append("stacking, herd and facing are reported, not judged: his legs are a walk, and poison-follow's lines "
                 "are the follow starts and draws")
    notes.append("busy starts (seated, drinking, casting or channelling at the fall-behind or in the hold before the "
                 "move), starts carried over from the last leg and casts begun in a hold are reported per side, not "
                 "judged; the set-out timing is reported beside the fall-behind's")
    # not_exercised: every treatment run drew the delays and timed the starts from fall-behind over enough members,
    # and the pairs ran on distinct salts.
    exercised = _follow_floors(report, notes)
    _follow_k1(report, kill, misses)
    judged = (report["control"].pop("_judged"), report["treatment"].pop("_judged"))
    if report["format"] != "fall_behind":
        misses.append("the receipts carry no fall-behind (a build from before the instrument fix): K2, K3 and the keep "
                      "shift cannot be read; the set-out timing is reported only")
        return _follow_decision(kill, relative, report["independent_pairs"], exercised, misses, notes, result)
    if not judged[0] or not judged[1]:
        misses.append("no moved start free at its fall-behind was timed from it on a side")
    else:
        _follow_k2(report, judged, relative)
        # Keep: the realized effect, from fall-behind.
        shift, (floor, ceiling) = report["median_shift_ms"], FOLLOW_SHIFT_BAND_MS
        measured["success"] = dict(shift=dict(value=shift, target=f"{floor}-{ceiling} ms",
                                              met=floor <= shift <= ceiling))
        if shift > ceiling:
            relative.append(f"followers start later than the designed draw: {shift} ms from fall-behind "
                            f"({floor}-{ceiling} ms)")
        elif shift < floor:
            misses.append(f"follow delay shifts starts by less than the designed draw: {shift} ms from fall-behind "
                          f"({floor}-{ceiling} ms)")
    _follow_k3(report, relative, misses)
    return _follow_decision(kill, relative, report["independent_pairs"], exercised, misses, notes, result)


def _follow_profiles(sides, measured, rate, kill, misses, notes, result, pairs):
    """poison-follow, the profiles flip (PM ruling, pre-registered 2026-12-16 before any run; see PROFILE_FOLLOW_*):
    both sides humanized, so the control is #597's follow delay alone. In order: absolute kills (K4: hits over
    max(HIT_KEEP x the control's, the control's + HIT_FLOOR), a treatment death beyond the control's and the cost lines,
    already in `kill`; K1 the treatment's mean draw, as the enable flip's); then pairs not on distinct salts or fewer
    than PROFILE_FOLLOW_MIN_PAIRS, not_exercised with the relative reasons set aside; then the relative kills: K2 on
    the profiles flip's own line (_follow_k2), K3 exactly as the enable flip's, the population's median start from
    fall-behind more than PROFILE_FOLLOW_SHIFT_MS above the control's (as far below is a miss), and every profiled
    member's median start from fall-behind over PROFILE_FOLLOW_WORST_MS and over its own control median by more than
    PROFILE_WORST_RISE_MS (the line alone with fewer than MIN_MEMBER_DRAWS control starts); then the enable flip's
    30/30/8 floors (not_exercised) and a measurable follow spread (a miss); then keep on the follow spread target
    (_profiles_success, scoped to what acted). Stacking, herd, facing, the set-out timing and busy at the fall-behind
    against busy in the hold are reported, not judged."""
    report = _follow_report(sides, measured, pairs)
    relative = []
    notes.append("stacking, herd, facing, the set-out timing and busy at the fall-behind against busy in the hold are "
                 "reported, not judged: the profiles flip on poison-follow judges the follow starts, draws and spread")
    exercised = _follow_floors(report, notes)
    enough = pairs >= PROFILE_FOLLOW_MIN_PAIRS
    report["exercised"] = report["exercised"] and enough
    if not enough:
        notes.append(f"not exercised: {pairs} pairs; the profiles flip on poison-follow needs "
                     f"{PROFILE_FOLLOW_MIN_PAIRS} (one member's median over fewer starts is too noisy for its "
                     f"{PROFILE_FOLLOW_WORST_MS} ms line)")
    _follow_k1(report, kill, misses)
    judged = (report["control"].pop("_judged"), report["treatment"].pop("_judged"))
    if report["format"] != "fall_behind":
        misses.append("the receipts carry no fall-behind (a build from before the instrument fix): K2, K3, the "
                      "population shift and the members' line cannot be read")
    else:
        if not judged[1]:
            misses.append("no moved start free at its fall-behind was timed from it in the treatment")
        else:
            _follow_k2(report, judged, relative, profiles=True)
        _follow_k3(report, relative, misses)
        # The population: the profiles keep its mean, so its median start may not move far either way.
        shift = report["median_shift_ms"]
        medians = (report["control"]["starts"]["median_ms"], report["treatment"]["starts"]["median_ms"])
        report["population_shift"] = dict(value_ms=shift, control_median_ms=medians[0], treatment_median_ms=medians[1],
                                          line_ms=PROFILE_FOLLOW_SHIFT_MS)
        took = (f"the treatment's median start from fall-behind took {medians[1]} ms against the control's "
                f"{medians[0]} ms")
        if shift is None:
            misses.append("no start was timed from fall-behind on a side: the population shift cannot be read")
        elif shift > PROFILE_FOLLOW_SHIFT_MS:
            relative.append(f"{took}: {shift} ms later, more than {PROFILE_FOLLOW_SHIFT_MS} ms (the profiles keep the "
                            "population's mean)")
        elif shift < -PROFILE_FOLLOW_SHIFT_MS:
            misses.append(f"{took}: {-shift} ms earlier, more than {PROFILE_FOLLOW_SHIFT_MS} ms (the profiles made "
                          "everyone faster)")
        # Every profiled member, against itself in the control.
        starts = {side: _follow_own(sides[side]) for side in SIDES}
        bands, over = _member_bands(starts["treatment"], starts["control"], line=PROFILE_FOLLOW_WORST_MS,
                                    what="median start from fall-behind", values="starts from fall-behind",
                                    short="starts", kill_into=relative, notes=notes)
        report["members_over_line"] = over
        worst = max(bands.values(), key=lambda b: b["median_ms"]) if bands else None
        report["worst_member"] = worst and dict(worst, line_ms=PROFILE_FOLLOW_WORST_MS,
                                                rise_line_ms=PROFILE_WORST_RISE_MS, basis="start from fall-behind")
        if not bands:
            misses.append(f"no member gave {MIN_MEMBER_DRAWS} starts from fall-behind in the treatment")
    _profiles_success(sides, measured, rate, misses, notes, "poison-follow")
    return _follow_decision(kill, relative, report["independent_pairs"], exercised, misses, notes, result,
                            enough_pairs=enough)


def _follow_decision(kill, relative, independent, exercised, misses, notes, result, enough_pairs=True):
    """poison-follow's order, on both flips: an absolute kill (K4, K1) first; then pairs not on distinct salts (and,
    on the profiles flip, fewer than PROFILE_FOLLOW_MIN_PAIRS pairs), which make it not_exercised before a relative
    line (K2, K3, the shift, the profiles flip's members) can decide; then the relative kills; then the other
    not_exercised floors; then hold or keep. Behind either gate the relative reasons are set aside in a note whatever
    decides, an absolute kill included: their counts carry replayed draws, or too few to judge."""
    gates = ([] if independent else ["pairs not run on distinct seed salts"]) + (
        [] if enough_pairs else [f"fewer than {PROFILE_FOLLOW_MIN_PAIRS} pairs"])
    if gates and relative:
        notes.append(f"set aside on {' and '.join(gates)}: " + "; ".join(relative))
        relative = []
    if kill:
        kill += relative
        return result("kill")
    if gates:
        return result("not_exercised")
    if relative:
        kill += relative
        return result("kill")
    if not exercised:
        return result("not_exercised")
    return result("hold" if misses else "keep")


def _child(case, layout, log):
    if case == "poison-cross":
        return poison.run(layout, case="cross", profile=True, log=log)
    if case == "poison-clouds":
        return poison.run(layout, case="clouds", profile=True, log=log)
    if case == "poison-follow":
        return poison.run(layout, case="follow", profile=True, log=log)
    return offline.run(layout, target="toc-slime-pools", profile=True, log=log)


def pair_salts(pairs):
    """One seed salt per pair (Leeroy.Humanizer.SeedSalt): distinct, never 0 (the live stream), and within the native
    key's 32 bits."""
    return random.SystemRandom().sample(range(1, 2 ** 31), pairs)


def run(layout, *, case, pairs=MIN_PAIRS, flip="enable", log=print):
    """Run the pairs on a stopped dojo realm, then judge them. A run the realm did not stop from ends the A/B. Before
    each boot the live realm must read 0 players (presence.owner_offline); else the A/B stops there, restores the conf
    and is not_exercised on the pairs it completed (`stopped` in the receipt). Each pair runs both arms on its own seed
    salt (pair_salts); the receipt shows them (`salts`, and each run's `seed_salt`)."""
    if case not in CASES or type(pairs) is not int or not 1 <= pairs <= MAX_PAIRS or flip not in FLIPS:
        raise LayoutError(f"choose a humanizer A/B case, a flip ({', '.join(FLIPS)}) and 1-{MAX_PAIRS} pairs")
    keys, sides = keys_for(flip), FLIP_SIDES[flip]
    if world.running(layout):
        raise world.WorldError("the humanizer A/B requires a stopped dedicated dojo realm")
    # The children run it too; this one comes before the first write into the realm's configs.
    world.preflight(layout)
    path = layout.configs / LEEROY_CONF
    priors = read_conf(path)
    missing = [key for key in keys if key not in priors]
    if missing:
        raise LayoutError(f"the dojo's {LEEROY_CONF} has no {', '.join(missing)}: "
                          f"provision a {'skill-profiles' if flip == 'profiles' else 'humanizer'} candidate first")
    label = "humanizer-ab-profiles" if flip == "profiles" else "humanizer-ab"
    out = layout.data / "runs" / (time.strftime("%Y%m%d_%H%M%S") + f"-{label}-{case}-" + uuid.uuid4().hex[:8])
    out.mkdir(parents=True, exist_ok=False)
    salts = pair_salts(pairs)
    report = dict(kind="dojo-humanizer-ab", format=1, case=case, flip=flip, requested_pairs=pairs, ok=False,
                  out=str(out), sides=sides, salts=[dict(pair=p, salt=salts[p - 1]) for p in range(1, pairs + 1)],
                  runs=[])
    try:
        for pair, side in [(p, s) for p in range(1, pairs + 1) for s in order(p)]:
            if stopped := presence.owner_offline(layout, log, label=f"humanizer A/B {case}"):
                report["stopped"] = stopped
                log(f"humanizer A/B {case}: stopped before pair {pair} {side}: {stopped}")
                break
            staged = dict(sides[side], **{SALT_KEY: str(salts[pair - 1])})
            offline._set(layout, LEEROY_CONF, staged)
            if any(read_conf(path).get(k) != v for k, v in staged.items()):
                raise LayoutError("the humanizer switches did not take in the dojo's mod_leeroy.conf")
            log(f"humanizer A/B {case}: pair {pair}/{pairs}, {side}, seed salt {salts[pair - 1]}")
            child = _child(case, layout, log)
            report["runs"].append(dict(summarise(case, side, pair, child), seed_salt=salts[pair - 1]))
            if child.get("stopped") is not True or child.get("error"):
                break  # the realm is not known to be clean
    except (world.WorldError, RaError, mysql.MysqlError, subprocess.SubprocessError, OSError, ValueError, LayoutError,
            conf.ConfError) as error:
        report["error"] = str(error)
    finally:
        try:
            if world.running(layout):
                report["restore_error"] = ("the realm is still running: the humanizer switches were left as the "
                                           "last run's")
            else:
                offline._set(layout, LEEROY_CONF, {key: priors[key] for key in keys})
        except (world.WorldError, OSError, ValueError, conf.ConfError) as error:
            report["restore_error"] = str(error)
        failure = "; ".join(report[k] for k in ("error", "restore_error") if k in report) or None
        report.update(verdict(case, report["runs"], pairs=pairs, error=failure, flip=flip,
                              stopped=report.get("stopped")))
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def summary_line(report):
    """The CLI's one line: the decision, the hit rates against the line, deaths and the pmon delta."""
    m = report.get("measured") or {}
    c, t = m.get("control") or {}, m.get("treatment") or {}

    def num(value, fmt="{:.3f}"):
        return fmt.format(value) if isinstance(value, (int, float)) else "n/a"
    follow = m.get("follow") or {}
    starts = [((follow.get(side) or {}).get("starts") or {}).get("median_ms") for side in SIDES]
    follow_part = (f"; follow start from fall-behind: control {num(starts[0], '{}')} ms, treatment "
                   f"{num(starts[1], '{}')} ms (shift {num(follow.get('median_shift_ms'), '{}')} ms), "
                   f"{(follow.get('treatment') or {}).get('follow_delays', 'n/a')} follow delays (mean draw "
                   f"{num((follow.get('treatment') or {}).get('mean_follow_draw_ms'), '{:.0f}')} ms)" if follow else "")
    if report.get("flip") == "profiles":
        spreads = m.get("spread") or {}
        follow_spread = spreads.get("follow") or {}
        first = (follow_spread.get("decisions") or [{}])[0]
        base = (first.get("control") or {}).get("ratio")
        return (f"Skill profiles A/B {report.get('case')}: {report.get('decision')} (covers "
                f"{', '.join(m.get('scope') or []) or 'nothing'}); follow spread {num(follow_spread.get('ratio'))} "
                f"against control {num(base)} (keep at {SPREAD_KEEP}, beyond chance at p < {SPREAD_ALPHA}; "
                f"{spreads.get('basis', 'n/a')}); hits/member-min control "
                f"{num(c.get('hits_per_member_minute'))}, treatment {num(t.get('hits_per_member_minute'))} "
                f"(kill above {num(m.get('hit_line'))}); deaths {c.get('deaths', 'n/a')}/{t.get('deaths', 'n/a')}; "
                f"pmon +{num(m.get('pmon_delta_us'), '{:.2f}')} us/update{follow_part} ({report.get('out')})")
    return (f"Humanizer A/B {report.get('case')}: {report.get('decision')}; hits/member-min control "
            f"{num(c.get('hits_per_member_minute'))}, treatment {num(t.get('hits_per_member_minute'))} "
            f"(kill above {num(m.get('hit_line'))}); deaths {c.get('deaths', 'n/a')}/{t.get('deaths', 'n/a')}; "
            f"pmon +{num(m.get('pmon_delta_us'), '{:.2f}')} us/update; world "
            f"{num(t.get('world_us_per_update'), '{:.2f}')} us/update{follow_part} ({report.get('out')})")
