"""The nightly speech tells panel (human-likeness round 1): the `speech` unit of the Turing panel
(panel.py), model-free. The before and after numbers of every speech-restraint task (S1-S24 of
the plan's measurement map) and his bot-moment flags per 100 member lines (F1), computed on a
read-only connection. Numbers only: no text leaves it.

The lines are the Turing corpus's (corpus.read_lines): his typed lines and the members', machine
text, spoken and deleted lines left out. A conversation is a whisper pair with him or a DM.
- A reply to him: a member line whose previous line in its conversation is his. Her reply's
  words are her turn's (her lines until his next, each within TURN_GAP_S of the one before), his
  words those of his turn before it; its latency the seconds since his line.
- A member-opened episode: a member's line that is the first in its conversation after
  EPISODE_S of silence.
- Play hours: his sessions' hours inside the window.
Every metric reads the window [start, end), except the `_7d` ones, which read the 7 days before
`end`, S21, which reads the 14 days before `end` (COSTUME_S), so a nightly row compares with the
baseline, and S1 and S2, which read his rows and the replies planned on them (utterance). Each is
a value over n:
- S1 game.replies_per_paste: the median, over his paste bursts begun in the window (gathered as
  the engine gathers one), of member lines said with a row of the burst as their trigger.
- S2 game.machine_rows_answered: replies planned on a machine row of his, said or dropped, but
  the one answer a paste gets (`reply:paste`); n: the replies planned on any line of his.
- S3 dm.ratio_median, S4 dm.shorter_share, S5 dm.p90_words: over the DM replies, the median of
  her words / his, the share where hers are fewer, the 90th percentile of hers.
- S6 private.absence_openers: the share of replies to him that open on an excuse
  (restraint.absence_opener); S7 private.absence_present: those excuses from a member whose own
  line in that conversation came within PRESENT_S before (n: the excuses).
- S8 private.openers_per_play_hour: member-opened episodes per play hour (n: episodes); S9
  private.opener_members_7d: the members who opened one; S10 private.opener_circle_share: the
  share opened by his close circle (`circle`).
- Over the members' private lines (n: lines): S11 private.capital_start (first letter a
  capital), S12 private.end_period (one full stop at the end), S14 private.apostrophes_per100
  (contractions with an apostrophe, features.APOSTROPHE), S15 private.star_fixes_per100 ("*word"
  lines), S17 private.names_him (one of his names), S18 private.epithets_7d (lines with "my
  king" and kin, a count).
- Over the members' DM lines: S13 dm.comma, S16 dm.asides (restraint.asides), S19 dm.hedged
  (reported only, never a target or a gate), S20 dm.honestly.
- S21 cast.costume_density: the median, over members with COSTUME_LINES typed lines or more in
  the 14 days (n),
  of the share of her lines holding one of her COSTUME_TOP content words (4+ letters, not in
  talk.words.COMMON_WORDS) ranked by the log-odds of her line holding it against a line of the
  rest of the cast (prior PRIOR), over its standard error.
- S22 guild.disagree_per_agree: disagreeing / agreeing openers (restraint.opener_stance) of the
  member guild lines whose previous guild line is another member's within STANCE_S (n: such
  lines); S23 discord.disagree_per_agree: the same in each Discord channel and group DM.
- S24 dm.latency_p50, whisper.latency_p50: the median seconds of a reply to him.
- F1 flags.per100: his bot-moment flags (signals.flags) per 100 member lines of the window.
A share or median over nothing is None; a count over nothing is 0."""
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Iterable, Sequence

from leeroy_mind.talk import restraint
from leeroy_mind.talk.pastes import PASTE_BURST_S, machine_kind, paste_kind
from leeroy_mind.talk.words import COMMON_WORDS

from .corpus import Line, read_lines, tables
from .features import APOSTROPHE, text_traits, tokens
from .panel import Metric

NAMES = ("game.replies_per_paste", "game.machine_rows_answered", "dm.ratio_median",
         "dm.shorter_share", "dm.p90_words", "private.absence_openers", "private.absence_present",
         "private.openers_per_play_hour", "private.opener_members_7d",
         "private.opener_circle_share", "private.capital_start", "private.end_period", "dm.comma",
         "private.apostrophes_per100", "private.star_fixes_per100", "dm.asides",
         "private.names_him", "private.epithets_7d", "dm.hedged", "dm.honestly",
         "cast.costume_density", "guild.disagree_per_agree", "discord.disagree_per_agree",
         "dm.latency_p50", "whisper.latency_p50", "flags.per100")

TURN_GAP_S = 300.0         # one side's lines this close together are one turn
EPISODE_S = 7200.0         # the silence before a line that opens an episode
PRESENT_S = 1800.0         # her own line this recently before an excuse: she was there
STANCE_S = 180.0           # a stance answers another member's line at most this old
WEEK_S = 7 * 86400.0       # the `_7d` metrics
BURST_LOOKBACK_S = 3600.0  # how far before the window his paste rows are read for burst starts
ANSWER_SLACK_S = 3600.0    # ... and past its end the answers to its last bursts are read
COSTUME_S = 14 * 86400.0   # S21 reads the 14 days before `end`, whatever the window
PASTE = ("meter", "check")
PASTE_ANSWER = "reply:paste"  # the why of the one answer a paste burst gets (talk/engine.py)
COSTUME_LINES = 30
COSTUME_TOP = 5
PRIOR = 0.5
STAR_FIX_RE = re.compile(r"^\s*\*[A-Za-z'’]+\s*$")
_CONTENT = re.compile(r"[a-z]+(?:['’][a-z]+)*")


@dataclass(frozen=True)
class Reply:
    line: Line
    dm: bool
    her: int        # her turn's words
    his: int        # his turn's words before it
    latency: float  # seconds after his line
    present: bool   # her own line in the conversation within PRESENT_S before


def speech_panel(conn, *, human: int, start: float, end: float, his_names: Sequence[str],
                 circle: Sequence[int]) -> dict[str, Metric]:
    week = end - WEEK_S
    lines = read_lines(conn, human=human, start=min(start, end - COSTUME_S) - EPISODE_S, end=end)
    inside = [x for x in lines if start <= x.ts < end]
    members = [x for x in inside if not x.human]
    convs: dict[str, list[Line]] = defaultdict(list)
    for x in lines:
        if x.family == "private":
            convs[x.conv].append(x)
    replies = [r for rows in convs.values() for r in _replies(rows) if start <= r.line.ts < end]
    openers = [x for rows in convs.values() for x in _openers(rows)]
    out = _pastes(conn, human, start, end)

    dm = [r for r in replies if r.dm]
    out["dm.ratio_median"] = _median([r.her / max(r.his, 1) for r in dm])
    out["dm.shorter_share"] = _share([r.her < r.his for r in dm])
    out["dm.p90_words"] = Metric(_pct([r.her for r in dm], 0.9), len(dm))
    out["dm.latency_p50"] = _median([r.latency for r in dm])
    out["whisper.latency_p50"] = _median([r.latency for r in replies if not r.dm])
    excuses = [r for r in replies if restraint.absence_opener(r.line.text)]
    out["private.absence_openers"] = Metric(len(excuses) / len(replies) if replies else None,
                                            len(replies))
    out["private.absence_present"] = Metric(sum(r.present for r in excuses), len(excuses))

    opened = [x for x in openers if start <= x.ts < end]
    hours = _play_hours(conn, start, end)
    out["private.openers_per_play_hour"] = Metric(len(opened) / hours if hours > 0 else None,
                                                  len(opened))
    recent = [x for x in openers if week <= x.ts < end]
    out["private.opener_members_7d"] = Metric(len({x.speaker for x in recent}), len(recent))
    ring = set(circle)
    out["private.opener_circle_share"] = _share([x.speaker in ring for x in opened])

    private = [x for x in members if x.family == "private"]
    traits = [text_traits(x.text) for x in private]
    out["private.capital_start"] = _share([t["capital"] > 0 for t in traits])
    out["private.end_period"] = _share([t["end_period"] > 0 for t in traits])
    out["private.apostrophes_per100"] = _per100(
        [sum(w in APOSTROPHE for w in tokens(x.text)) for x in private])
    out["private.star_fixes_per100"] = _per100([bool(STAR_FIX_RE.match(x.text)) for x in private])
    out["private.names_him"] = _share([restraint.names_him(x.text, his_names) for x in private])
    week_private = [x for x in lines
                    if x.family == "private" and not x.human and week <= x.ts < end]
    out["private.epithets_7d"] = Metric(sum(restraint.epithet(x.text) for x in week_private),
                                        len(week_private))

    dms = [x for x in private if x.conv.startswith("dm:")]
    out["dm.comma"] = _share(["," in x.text for x in dms])
    out["dm.asides"] = _share([bool(restraint.asides(x.text)) for x in dms])
    out["dm.hedged"] = _share([restraint.hedged(x.text) for x in dms])  # S19: reported only
    out["dm.honestly"] = _share([restraint.honestly(x.text) for x in dms])

    out["cast.costume_density"] = _costume(
        [x for x in lines if not x.human and end - COSTUME_S <= x.ts < end])
    guild = [x for x in lines if x.family == "game" and x.channel == "guild"]
    out["guild.disagree_per_agree"] = _stances([guild], start, end)
    discord: dict[str, list[Line]] = defaultdict(list)
    for x in lines:
        if x.family == "discord":
            discord[x.conv].append(x)
    out["discord.disagree_per_agree"] = _stances(discord.values(), start, end)
    out["flags.per100"] = _flags(conn, start, end, len(members))
    return {name: out[name] for name in NAMES}


def _words(text: str) -> int:
    return len(text.split())


def _replies(rows: list[Line]) -> Iterable[Reply]:
    """The replies to him in one conversation (its lines in time order)."""
    for i, line in enumerate(rows):
        if line.human or i == 0 or not rows[i - 1].human:
            continue
        her, j = _words(line.text), i
        while (j + 1 < len(rows) and not rows[j + 1].human
               and rows[j + 1].ts - rows[j].ts <= TURN_GAP_S):
            j += 1
            her += _words(rows[j].text)
        his, k = _words(rows[i - 1].text), i - 1
        while k > 0 and rows[k - 1].human and rows[k].ts - rows[k - 1].ts <= TURN_GAP_S:
            k -= 1
            his += _words(rows[k].text)
        present = False
        for m in range(i - 1, -1, -1):
            if rows[m].ts < line.ts - PRESENT_S:
                break
            if rows[m].speaker == line.speaker and not rows[m].human:
                present = True
                break
        yield Reply(line, line.conv.startswith("dm:"), her, his, line.ts - rows[i - 1].ts, present)


def _openers(rows: list[Line]) -> Iterable[Line]:
    """The member lines that open an episode in one conversation."""
    for i, line in enumerate(rows):
        if not line.human and (i == 0 or line.ts - rows[i - 1].ts >= EPISODE_S):
            yield line


def _pastes(conn, human: int, start: float, end: float) -> dict[str, Metric]:
    """S1 and S2. A burst is gathered as the engine gathers one (talk/engine.py _on_paste): his
    paste rows of one kind on one channel to one member, from the first until PASTE_BURST_S
    later."""
    started: dict[tuple, float] = {}
    bursts: list[tuple[float, list[int]]] = []
    current: dict[tuple, list[int]] = {}
    for ident, ts, channel, to, text in conn.execute(
            "SELECT id, ts, channel, to_guid, text FROM chat_line WHERE origin='human' "
            "AND from_guid=? AND ts >= ? AND ts < ? ORDER BY ts, id",
            (human, start - BURST_LOOKBACK_S, end)):
        if not isinstance(text, str) or machine_kind(text) not in PASTE:
            continue
        key = (channel, to, paste_kind(text))
        if key in started and ts - started[key] < PASTE_BURST_S:
            current[key].append(ident)
            continue
        started[key], current[key] = ts, [ident]
        bursts.append((ts, current[key]))
    bursts = [(ts, ids) for ts, ids in bursts if ts >= start]
    said: dict[int, int] = {}
    if bursts:
        said = dict(conn.execute(
            "SELECT trigger_line, count(*) FROM utterance WHERE ts >= ? AND ts < ? "
            "AND dropped IS NULL AND trigger_line IN (SELECT value FROM json_each(?)) "
            "GROUP BY trigger_line",
            (start, end + ANSWER_SLACK_S,
             "[" + ",".join(str(i) for _, ids in bursts for i in ids) + "]")).fetchall())
    per_burst = [sum(said.get(i, 0) for i in ids) for _, ids in bursts]
    planned = conn.execute(
        "SELECT u.why, l.text FROM utterance u JOIN chat_line l ON l.id = u.trigger_line "
        "WHERE u.ts >= ? AND u.ts < ? AND l.origin='human' AND l.from_guid=?",
        (start, end, human)).fetchall()
    machine = 0
    for why, text in planned:
        kind = machine_kind(text) if isinstance(text, str) else None
        if kind is not None and not (kind in PASTE and why == PASTE_ANSWER):
            machine += 1
    return {"game.replies_per_paste": _median(per_burst),
            "game.machine_rows_answered": Metric(machine, len(planned))}


def _play_hours(conn, start: float, end: float) -> float:
    total = 0.0
    for began, ended in conn.execute("SELECT started, ended FROM session WHERE started < ? AND "
                                     "(ended IS NULL OR ended > ?)", (end, start)):
        total += max(0.0, min(end if ended is None else ended, end) - max(began, start))
    return total / 3600


def _content(text: str) -> set[str]:
    return {w for w in _CONTENT.findall(text.casefold())
            if len(w) >= 4 and w.isalpha() and w not in COMMON_WORDS}


def _costume(members: list[Line]) -> Metric:
    """S21: each member's top content words by the log-odds of a line of hers holding one against a
    line of the rest of the cast, with an additive prior, over its standard error: the plain
    ratio ranks a word she used once (and nobody else) above her prop, so her top five would be
    one-off words."""
    by: dict[int, list[set[str]]] = defaultdict(list)
    for x in members:
        by[x.speaker].append(_content(x.text))
    own = {g: Counter(w for words in rows for w in words) for g, rows in by.items()}
    everyone: Counter = Counter()
    for counts in own.values():
        everyone.update(counts)
    total = sum(len(rows) for rows in by.values())
    densities = []
    for guid, rows in by.items():
        n = len(rows)
        if n < COSTUME_LINES:
            continue
        rest = total - n

        def odds(w: str, mine=own[guid], n=n, rest=rest) -> float:
            c, r = mine[w], everyone[w] - mine[w]
            her, them = (c + PRIOR, n - c + PRIOR), (r + PRIOR, rest - r + PRIOR)
            delta = math.log(her[0] / her[1]) - math.log(them[0] / them[1])
            return delta / math.sqrt(sum(1 / x for x in (*her, *them)))
        top = set(sorted(own[guid], key=lambda w: (-odds(w), -own[guid][w], w))[:COSTUME_TOP])
        densities.append(sum(bool(words & top) for words in rows) / n)
    return _median(densities)


def _stances(seqs: Iterable[list[Line]], start: float, end: float) -> Metric:
    """S22, S23: disagreeing / agreeing openers of member lines answering another member's."""
    agree = disagree = eligible = 0
    for seq in seqs:
        for prev, line in zip(seq, seq[1:]):
            if (line.human or prev.human or prev.speaker == line.speaker
                    or not start <= line.ts < end or line.ts - prev.ts > STANCE_S):
                continue
            eligible += 1
            stance = restraint.opener_stance(line.text)
            agree += stance == "agree"
            disagree += stance == "disagree"
    return Metric(disagree / agree if agree else None, eligible)


def _flags(conn, start: float, end: float, lines: int) -> Metric:
    """F1: None on a database without owner_flag."""
    if "owner_flag" not in tables(conn):
        return Metric(None, lines)
    from leeroy_mind.signals import flags
    count = len(flags.flags(conn, start=start, end=end))
    return Metric(100 * count / lines if lines else None, lines)


def _pct(values: list[float], p: float) -> float | None:
    xs = sorted(values)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def _median(values: list[float]) -> Metric:
    return Metric(_pct(values, 0.5), len(values))


def _share(flags: list[bool]) -> Metric:
    return Metric(sum(flags) / len(flags) if flags else None, len(flags))


def _per100(counts: list[int]) -> Metric:
    return Metric(100 * sum(counts) / len(counts) if counts else None, len(counts))
