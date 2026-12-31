"""The re-runnable external blind experiment: a seeded set of masked whispers and DMs (his lines
and the members', plus short excerpts) for fresh judges with no context, the key kept apart, and
the scorer for the answer files the judges hand back. Read only on mind.db.

Privacy: a set holds masked chat lines by design, so it is written only under
<data dir>/turing/blind/<name>/ (`out_path` refuses anything else and any link or junction), and
nothing here prints a line's text: output is ids, counts and codes. The word lists that decide
what is left out (his private life, guild names, places, explicit words) are read from the local
<data dir>/turing/blind.toml, which is never committed. The exclusion rules apply to both sides
by the same function; `explicit` keeps explicit lines out of a set shown to outside judges and
never touches what the guild says."""
import json
import os
import random
import re
import sqlite3
import sys
import time
import tomllib
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Sequence

from leeroy_mind.logs import log

from . import corpus
from .corpus import Line

RULES = ("admin", "owner_life", "meetup", "explicit", "gendered", "photo", "one_word")
BLIND_DIR = Path("turing") / "blind"
LINES_PER_CELL = 15      # per side and medium
EXCERPT_GAP = 600.0      # seconds between two lines of one excerpt, at most
EXCERPT_LEN = (4, 8)
MEDIA = ("whisper", "dm")
GLUED_MIN = 4            # letters of a listed word looked for at the start and the end of a longer one


@dataclass(frozen=True)
class BlindCfg:
    owner_life: tuple[str, ...] = ()
    guild_names: tuple[str, ...] = ()
    places: tuple[str, ...] = ()
    explicit: tuple[str, ...] = ()
    gendered: tuple[str, ...] = ()   # extra address or reference terms that give a sex away


def local_path(data_dir) -> Path:
    return Path(data_dir) / "turing" / "blind.toml"


def _local_reads(data_dir) -> bool:
    try:
        tomllib.loads(local_path(data_dir).read_text(encoding="utf-8-sig"))
        return True
    except (OSError, UnicodeError, tomllib.TOMLDecodeError):
        return False


def load_local(data_dir) -> BlindCfg:
    """<data dir>/turing/blind.toml (top-level lists owner_life, guild_names, places, explicit);
    missing or unreadable: empty lists and a warning."""
    path = local_path(data_dir)
    try:
        table = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError):
        print("turing blind: no readable turing/blind.toml in the data dir; the word lists are "
              "empty", file=sys.stderr)
        return BlindCfg()

    def words(key):
        v = table.get(key, [])
        return tuple(w.strip() for w in v if isinstance(w, str) and w.strip()) \
            if isinstance(v, list) else ()
    return BlindCfg(words("owner_life"), words("guild_names"), words("places"), words("explicit"),
                    words("gendered"))


_ADMIN = re.compile(
    r"\b(?:bots?|chatbots?|playerbots?|ai|llm|gpt|chatgpt|ollama|worldserver|reboot)\b"
    r"|\b(?:what|which|the|your|a|language) models?\b"
    r"|\bthe (?:mind|prompt|console|server)\b|\bserver (?:is|was|went|crashed|down)\b"
    r"|\brestart (?:the |your )?(?:server|mind|bots?|it)\b"
    r"|\b(?:a|the|ask|call|contact) gms?\b|\bgm island\b|\bgms\b"
    r"|^\s*(?:[/!]\w|\.[A-Za-z])", re.I)
_MEETUP = re.compile(r"\b(?:meet(?:ing)? (?:up|in person|irl)|come over|visit you|your address|"
                     r"phone number|my number|facetime|video ?call|whatsapp|snapchat|telegram|"
                     r"instagram|skype)\b", re.I)
_PARTNER = r"(?:husband|wife|boyfriend|girlfriend|hubby|gf|bf|missus)"
_GENDER = re.compile(
    r"\b(?:babe|baby|girls?|ma'?am|sir|bro|dude|handsome|beautiful|gorgeous)\b"
    r"|(?:^|,\s*|\b(?:hey|yo|thanks|thank you|yes|no|ok|okay|well|oh|sorry|cheers)\s+)"
    r"(?:man[,.!?]*(?:\s|$)|miss(?:[,.!?]+(?:\s|$)|\s*$))|,\s*man\b|\bman[!?]+\s*$"
    r"|\b(?:my|your) " + _PARTNER + r"\b"
    r"|\bi(?:'m| am|m) an? (?:man|woman|guy|girl|male|female|lady|dude)\b"
    r"|\bas an? (?:man|woman|guy|girl|male|female)\b"
    r"|\b(?:i'm|i am|im) (?:a )?(?:mum|mom|dad|mother|father)\b", re.I)
_PHOTO = re.compile(r"\b(?:photos?|pics?|pictures?|selfies?|images?|screenshots?)\b|https?://",
                    re.I)


def _any(words, text) -> bool:
    low = text.casefold()
    return any(w.casefold() in low for w in words)


def _explicit(words, text) -> bool:
    return any(re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", text, re.I) for w in words)


def rule(text: str, name: str, cfg: BlindCfg) -> bool:
    """Whether the rule `name` (one of RULES) matches this line, whatever the others say."""
    t = text.strip().replace("’", "'")
    match name:
        case "admin":
            return bool(_ADMIN.search(t))
        case "owner_life":
            return _any(cfg.owner_life, t)
        case "meetup":
            return bool(_MEETUP.search(t))
        case "explicit":
            return _explicit(cfg.explicit, t)
        case "gendered":
            return bool(_GENDER.search(t)) or _explicit(cfg.gendered, t)
        case "photo":
            return bool(_PHOTO.search(t))
        case "one_word":
            return len(re.findall(r"\w+", t)) < 2
    raise ValueError(f"no blind rule {name}")


def excluded(text: str, cfg: BlindCfg) -> str | None:
    """The first rule (RULES order) that keeps this line out of a set, or None."""
    return next((name for name in RULES if rule(text, name, cfg)), None)


# Letters, apostrophes and hyphens that casefold and NFD leave apart from the plain one.
_PLAIN = {**dict.fromkeys("’‘‛ʼʻʹ′`´＇", "'"), "æ": "ae", "œ": "oe", "ø": "o", "ð": "d", "đ": "d",
          "ł": "l", "þ": "th", "ı": "i", "\u2010": "-", "\u2011": "-"}
_TOKENS = re.compile(r"(\[(?:NAME|PLACE|GUILD)\])")
# Between the words of a listed name: spaces, one hyphen or underscore, or nothing ("new-ashford",
# "nightsfall"); never a full stop or a dash between spaces, which part two sentences.
_JOIN = r"(?:\s+|[-_])?"
# Around a name, in folded text. "_" is no letter ("_Belra_"). A name joined by an apostrophe to a
# longer word is part of that word (Zul'Gurub, Anub'arak); "belra'll" and "belra'd" are not.
_BEFORE = r"(?<![^\W_])(?<![^\W_]{2}')"
_AFTER = r"(?:'?s)?(?![^\W_]|'(?!(?:ll|ve|re)(?![^\W_]))[^\W_]{2})"


def _fold(text: str) -> tuple[str, Sequence[int]]:
    """`text` without case, accents or kinds of apostrophe, and the place in `text` that each of its
    characters came from, then the end: folding may change the length."""
    if text.isascii():
        return text.lower().replace("`", "'"), range(len(text) + 1)
    out, at = [], []
    for i, char in enumerate(text):
        for c in unicodedata.normalize("NFD", char.casefold()):
            if not unicodedata.combining(c):
                plain = _PLAIN.get(c, c)
                out.append(plain)
                at += [i] * len(plain)
    return "".join(out), [*at, len(text)]


def _listed(words: Iterable[str], *, letters: int = 1) -> list[str]:
    """Each listed name of two characters or more (and `letters` letters) as a pattern for folded
    text, longest first: its apostrophes may be left out, its words joined in any way (_JOIN)."""
    names = {" ".join(re.split(r"[\s_-]+", _fold(w)[0].strip(" _-"))) for w in words if w}
    return ["".join("'?" if c == "'" else _JOIN if c == " " else re.escape(c) for c in w)
            for w in sorted(names, key=lambda w: (-len(w), w))
            if len(w) >= 2 and sum(map(str.isalnum, w)) >= letters]


@lru_cache(maxsize=16)
def _masked(words: tuple[str, ...]) -> re.Pattern | None:
    listed = _listed(words)
    return re.compile(f"{_BEFORE}({'|'.join(listed)}){_AFTER}") if listed else None


def _swap(text: str, words: Sequence[str], token: str) -> str:
    """Every listed word as `token`, its ending kept ("[NAME]'s"); a token already there stays."""
    pattern = _masked(tuple(words))
    if pattern is None:
        return text
    out = _TOKENS.split(text)
    for k in range(0, len(out), 2):
        low, at = _fold(out[k])
        said, end = "", 0
        for m in pattern.finditer(low):
            said += out[k][end:at[m.start(1)]] + token
            end = at[m.end(1)]
        out[k] = said + out[k][end:]
    return "".join(out)


def mask(text: str, names: Sequence[str], places: Sequence[str], guilds: Sequence[str]) -> str:
    """Guild names as [GUILD], places as [PLACE], then every name (cast, real names, his) as
    [NAME], however typed: any case, with or without its accents and apostrophes, its words joined
    or hyphenated, between underscores, possessive. Longer words that hold one, and WoW zones and
    bosses, are left alone."""
    text = _swap(text, guilds, "[GUILD]")
    text = _swap(text, places, "[PLACE]")
    return _swap(text, names, "[NAME]")


@lru_cache(maxsize=16)
def _loose(words: tuple[str, ...]) -> list[tuple[str, re.Pattern]]:
    begins, ends = r"(?<![^\W_])", r"(?:'?s)?(?![^\W_])"
    kinds = (("whole", 1, begins, ends), ("glued", GLUED_MIN, begins, ""), ("glued", GLUED_MIN, "", ends))
    return [(kind, re.compile(f"{before}(?:{'|'.join(listed)}){after}"))
            for kind, letters, before, after in kinds if (listed := _listed(words, letters=letters))]


def leftover(text: str, words: Sequence[str]) -> str | None:
    """What a masked text still holds of the listed words, outside its tokens: "whole" for one as a
    word of its own, "glued" for one of GLUED_MIN letters or more that begins or ends a longer word
    ("belrabot", "lilbelra", but "willing" too for a Will), else None. Looser than the mask, to check it."""
    low = " [] ".join(_fold(part)[0] for part in _TOKENS.split(text)[::2])
    return next((kind for kind, pattern in _loose(tuple(words)) if pattern.search(low)), None)


@dataclass
class Item:
    ref: str
    side: str       # him | bot
    channel: str    # whisper | dm
    text: str       # masked


@dataclass
class Excerpt:
    channel: str
    human: str      # A | B
    rows: list      # (offset seconds, letter, masked text, ref)


@dataclass
class BlindSet:
    lines: list[Item]
    convos: list[Excerpt]
    seed: str
    start: float
    end: float
    excluded: dict
    short: dict = field(default_factory=dict)


def _medium(line: Line) -> str:
    return "whisper" if line.channel == "whisper" else "dm"


def _partner(line: Line) -> int:
    return int(line.conv.split(":")[1]) if line.human else line.speaker


def _all_names(conn, human, his) -> list[str]:
    names = set(corpus.names_by_guid(conn, human=human, his=his).values()) | set(his)
    names |= {n for n, _ in corpus.persona_names(conn)}
    if "persona_core" in corpus.tables(conn):
        for (rels,) in conn.execute("SELECT json_extract(json,'$.relationships') FROM persona_core "
                                    "WHERE json_valid(json)"):
            try:
                names |= {r["other"] for r in json.loads(rels or "[]") if isinstance(r, dict)}
            except (ValueError, TypeError):
                pass
    return sorted(n for n in names if isinstance(n, str) and n.strip())


def _places(conn, cfg) -> list[str]:
    out = set(cfg.places)
    if "persona_core" in corpus.tables(conn):
        out |= {h for (h,) in conn.execute("SELECT json_extract(json,'$.identity.home') FROM "
                                           "persona_core WHERE json_valid(json)")
                if isinstance(h, str) and h.strip()}
    return sorted(out)


def _excerpt_candidates(private: list[Line], ok: set[str], rng) -> list[list[Line]]:
    by_conv: dict[str, list[Line]] = {}
    for line in private:
        by_conv.setdefault(line.conv, []).append(line)
    out = []
    for conv in sorted(by_conv):
        segs, cur = [], []
        for line in by_conv[conv]:
            if line.ref not in ok or (cur and line.ts - cur[-1].ts > EXCERPT_GAP):
                if len(cur) >= EXCERPT_LEN[0]:
                    segs.append(cur)
                cur = []
            if line.ref in ok:
                cur.append(line)
        if len(cur) >= EXCERPT_LEN[0]:
            segs.append(cur)
        for seg in segs:
            size = rng.randint(EXCERPT_LEN[0], min(EXCERPT_LEN[1], len(seg)))
            start = rng.randint(0, len(seg) - size)
            win = seg[start:start + size]
            if {x.human for x in win} == {True, False}:
                out.append(win)
    return out


def build(conn, *, human: int, start: float, end: float, seed: str, cfg: BlindCfg,
          lines: int = 60, convos: int = 10, skip: frozenset = frozenset(),
          his_names: Sequence[str] = ()) -> BlindSet:
    """`lines` split evenly over side (him, bot) and medium (whisper, dm); `convos` excerpts, 80%
    DM. Seeded: the same seed and data give the same set."""
    rng = random.Random(f"blind:{seed}")
    names, places = _all_names(conn, human, his_names), _places(conn, cfg)
    private = [x for x in corpus.read_lines(conn, human=human, start=start, end=end)
               if x.family == "private" and (x.channel == "whisper" or x.channel.startswith("dm:"))]
    tally = {r: {"him": 0, "bot": 0} for r in RULES}
    ok = set()
    for x in private:
        if x.ref in skip:  # a gap: never picked, and no excerpt reaches across it
            continue
        rule = excluded(x.text, cfg)
        if rule:
            tally[rule]["him" if x.human else "bot"] += 1
        else:
            ok.add(x.ref)
    short = {}
    dm_n = round(convos * 0.8)
    want = {"dm": dm_n, "whisper": convos - dm_n}
    cands = _excerpt_candidates(private, ok, rng)
    rng.shuffle(cands)
    taken, used_conv, used_refs = {"dm": 0, "whisper": 0}, set(), set()
    chosen = []
    for win in cands:
        m = _medium(win[0])
        if taken[m] < want[m] and win[0].conv not in used_conv:
            taken[m] += 1
            used_conv.add(win[0].conv)
            used_refs |= {x.ref for x in win}
            chosen.append((m, win))
    for m in MEDIA:
        if taken[m] < want[m]:
            short[f"convos.{m}"] = want[m] - taken[m]
    rng.shuffle(chosen)
    excerpts = []
    for m, win in chosen:
        human_letter = rng.choice("AB")
        member = "B" if human_letter == "A" else "A"
        base = win[0].ts
        excerpts.append(Excerpt(m, human_letter, [
            (int(x.ts - base), human_letter if x.human else member,
             mask(x.text, names, places, cfg.guild_names), x.ref) for x in win]))
    per = lines // 4
    items = []
    pool = [x for x in private if x.ref in ok and x.ref not in used_refs]
    for side in ("him", "bot"):
        # members by what they can give: partner -> medium -> lines. A member who has both media
        # is spent only on what the single-medium members cannot fill, so the quotas are met
        # whenever they can be (one line per member a side).
        lines_of: dict[int, dict[str, list[Line]]] = {}
        for x in pool:
            if x.human == (side == "him"):
                lines_of.setdefault(_partner(x), {}).setdefault(_medium(x), []).append(x)
        groups = {"whisper": [], "dm": [], "both": []}
        for p in sorted(lines_of):
            media = lines_of[p]
            groups["both" if len(media) == 2 else next(iter(media))].append(p)
        for g in groups.values():
            rng.shuffle(g)
        chosen = {m: groups[m][:per] for m in MEDIA}
        spare = groups["both"]
        for m in MEDIA:
            need = per - len(chosen[m])
            chosen[m] = chosen[m] + spare[:need]
            spare = spare[need:]
        for m in MEDIA:
            for p in chosen[m]:
                x = rng.choice(lines_of[p][m])
                items.append(Item(x.ref, side, m, mask(x.text, names, places, cfg.guild_names)))
            if len(chosen[m]) < per:
                short[f"lines.{side}.{m}"] = per - len(chosen[m])
    rng.shuffle(items)
    return BlindSet(items, excerpts, seed, start, end, tally, short)


def _flat(text: str) -> str:
    return " ".join(text.split())


def _clock(seconds: int) -> str:
    return f"({seconds // 60}:{seconds % 60:02d})"


JUDGE = """# Blind judging

`blind-lines.md` holds single lines and `blind-convos.md` holds short excerpts of two-person
chats. In each, one side is a person typing and the other is written by a program. Names,
places and guild names are masked. Judge from the writing alone. Use no other context.

Answer one item per line, exactly in this form (confidence 0.5 to 1.0, a few words of tell):

    L<n> | H|A | confidence | tell
    C<n> | human=A|B | confidence | tell

For lines, H means a human typed it and A means a program wrote it. For an excerpt, say which
speaker is the human. Answer every item.
"""


def render_lines(s: BlindSet) -> str:
    out = ["# Blind lines", ""]
    out += [f"L{i} ({x.channel}): {_flat(x.text)}" for i, x in enumerate(s.lines, 1)]
    return "\n".join(out) + "\n"


def render_convos(s: BlindSet) -> str:
    out = ["# Blind conversations", ""]
    for i, e in enumerate(s.convos, 1):
        out += [f"## C{i} ({e.channel})", ""]
        out += [f"{_clock(t)} {who}: {_flat(text)}" for t, who, text, _ in e.rows]
        out.append("")
    return "\n".join(out) + "\n"


def render_key(s: BlindSet) -> str:
    out = ["# Blind key (private)", "", "## blind-lines.md", "", "| n | truth | channel | ref |",
           "|---|---|---|---|"]
    out += [f"| {i} | {'HUMAN' if x.side == 'him' else 'AI'} | {x.channel} | {x.ref} |"
            for i, x in enumerate(s.lines, 1)]
    out += ["", "## blind-convos.md", "", "| n | human | channel | refs |", "|---|---|---|---|"]
    out += [f"| {i} | {e.human} | {e.channel} | {' '.join(r[3] for r in e.rows)} |"
            for i, e in enumerate(s.convos, 1)]
    out += ["", "## How to read", "", "truth: HUMAN is his line, AI is a member's."]
    return "\n".join(out) + "\n"


def manifest(s: BlindSet) -> dict:
    counts: dict[str, int] = {}
    for x in s.lines:
        k = f"{x.side}.{x.channel}"
        counts[k] = counts.get(k, 0) + 1
    return {"seed": s.seed, "since": s.start, "until": s.end, "lines": len(s.lines),
            "convos": len(s.convos), "counts": counts,
            "excerpt_lines": sum(len(e.rows) for e in s.convos),
            "excluded": s.excluded, "short": s.short}


SET_FILES = ("blind-lines.md", "blind-convos.md", "blind-key.md", "JUDGE.md", "manifest.json")


class LinkInSet(ValueError):
    """A link or junction sits where the set would write or move private files (code link_in_set)."""


def _linked(p: Path) -> bool:
    return p.is_symlink() or p.is_junction()


def check_set(out: Path) -> None:
    """Refuse (LinkInSet) when `out/archive`, a stamp directory under it, an answer file or a
    destination file is a link or junction, so nothing private is moved or written through it;
    a stale <name>.tmp from a crash is refused if it is a link, else removed."""
    out = Path(out)
    if not out.exists():
        return
    archive = out / "archive"
    paths = [archive]
    if archive.is_dir() and not _linked(archive):
        paths += list(archive.iterdir())
    paths += [out / n for n in SET_FILES] + list(out.glob("judge-*.md"))
    if any(_linked(p) for p in paths):
        raise LinkInSet("link_in_set")
    for name in SET_FILES:
        tmp = out / (name + ".tmp")
        if _linked(tmp):
            raise LinkInSet("link_in_set")
        if tmp.exists():
            tmp.unlink()


def write(out: Path, s: BlindSet) -> None:
    """The set's files in `out` (created). The caller checks the path (out_path)."""
    out = Path(out)
    check_set(out)
    out.mkdir(parents=True, exist_ok=True)
    check_set(out)
    files = {"blind-lines.md": render_lines(s), "blind-convos.md": render_convos(s),
             "blind-key.md": render_key(s), "JUDGE.md": JUDGE,
             "manifest.json": json.dumps(manifest(s), sort_keys=True, indent=1) + "\n"}
    # each file goes through a temp file and os.replace, so a link already sitting at the
    # destination is replaced, never followed to somewhere outside the set
    for name, text in files.items():
        tmp = out / (name + ".tmp")
        tmp.write_bytes(text.encode("utf-8"))
        os.replace(tmp, out / name)


def archive_old(out: Path) -> str | None:
    """Before a rebuild: the old key and every judge-*.md answer file go to archive/<stamp>/
    inside the set (score_dir reads only the top level), so old answers are never scored
    against new items. Returns the stamp, or None when there was nothing to move."""
    out = Path(out)
    check_set(out)
    old = [p for p in (*out.glob("judge-*.md"), out / "blind-key.md") if p.is_file()]
    if not old:
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = out / "archive" / stamp
    n = 1
    while dest.exists():
        dest = out / "archive" / f"{stamp}-{n}"
        n += 1
    dest.mkdir(parents=True)
    if _linked(out / "archive") or _linked(dest):  # re-checked after the mkdir
        raise LinkInSet("link_in_set")
    for p in old:
        os.replace(p, dest / p.name)
    return dest.name


def out_path(path, data_dir) -> Path:
    """`path` for a set: refused (ValueError) unless strictly below <data dir>/turing/blind/ and
    reached through no link or junction (a set holds masked chat lines, so it never lands where
    git or a sync could take it)."""
    raw = Path(os.path.abspath(Path(path).expanduser()))
    root = Path(os.path.abspath(Path(data_dir).expanduser() / BLIND_DIR))
    if any(p.is_symlink() or p.is_junction() for p in (raw, *raw.parents)):
        raise ValueError("a blind set path goes through a link or junction")
    if raw == root or not raw.is_relative_to(root):
        raise ValueError(f"a blind set is kept only under {root}")
    return raw


_CONF = r"(?:confidence\s*)?([0-9.]+)"


def _auc(scored) -> float:
    pos = [s for s, y in scored if y]
    neg = [s for s, y in scored if not y]
    return sum((p > q) + 0.5 * (p == q) for p in pos for q in neg) / max(1, len(pos) * len(neg))


_LROW = re.compile(r"^L(\d+)\s*\|\s*([HA])\s*\|\s*" + _CONF + r"\s*(?:\||$)", re.M)
_CROW = re.compile(r"^C(\d+)\s*\|\s*human\s*=\s*([AB])\s*\|\s*" + _CONF + r"\s*(?:\||$)", re.M)


def _answers(text: str, rx, known) -> tuple[dict, dict]:
    """Answers by item id (the first one of a duplicate) for the ids in `known`, and the
    problems: unparsed rows, unknown ids, duplicates, confidences clamped into [0, 1]."""
    got, bad = {}, {"unparsed": 0, "unknown_ids": [], "duplicates": 0, "clamped": 0}
    kind = "L" if rx is _LROW else "C"
    # a bulleted, bold or quoted answer row is not read: counted as unparsed, never guessed at
    bad["unparsed"] += len(re.findall(rf"^(?!{kind}\d)[\s>*_`#-]*{kind}\d+[*_`]*\s*\|", text, re.M))
    for row in re.findall(rf"^{kind}\d+\b.*$", text, re.M):
        m = rx.match(row)
        try:
            n, pick, conf = int(m[1]), m[2], float(m[3])
        except (TypeError, ValueError):
            bad["unparsed"] += 1
            continue
        if n not in known:
            bad["unknown_ids"].append(n)
        elif n in got:
            bad["duplicates"] += 1
        else:
            if not 0.0 <= conf <= 1.0:
                bad["clamped"] += 1
            got[n] = (pick, min(1.0, max(0.0, conf)))
    return got, bad


def score_dir(out: Path) -> dict:
    """The judges' answers (judge-*.md in `out`) against blind-key.md: per judge the lines
    correct, balanced accuracy, AUC, excerpts correct and the split by channel; and the items
    every judge got right or wrong."""
    out = Path(out)
    key = (out / "blind-key.md").read_text(encoding="utf-8")
    lines_sec, _, rest = key.partition("## blind-convos.md")
    convo_sec = rest.split("## How")[0]
    truth_l = {int(m[1]): ("H" if m[2] == "HUMAN" else "A") for m in re.finditer(
        r"^\|\s*(\d+)\s*\|\s*(AI|HUMAN)\s*\|", lines_sec, re.M)}
    chan = {int(m[1]): m[2] for m in re.finditer(
        r"^\|\s*(\d+)\s*\|\s*(?:AI|HUMAN)\s*\|\s*(\w+)", lines_sec, re.M)}
    truth_c = {int(m[1]): m[2] for m in re.finditer(r"^\|\s*(\d+)\s*\|\s*([AB])\s*\|",
                                                    convo_sec, re.M)}
    res: dict = {"key": {"lines": len(truth_l), "human": sum(v == "H" for v in truth_l.values()),
                         "convos": len(truth_c)}, "judges": {}}
    votes: dict[int, list[str]] = {}
    participating = 0
    files = sorted(out.glob("judge-*.md"))
    if not files:
        raise ValueError("no judge-*.md answer files in the set's directory")
    res["errors"] = {}
    for f in files:
        try:
            t = f.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            res["errors"][f.name] = "unreadable"
            continue
        L, badl = _answers(t, _LROW, truth_l)
        C, badc = _answers(t, _CROW, truth_c)
        tp = sum(1 for n in truth_l if n in L and truth_l[n] == "A" and L[n][0] == "A")
        fn = sum(1 for n in truth_l if n in L and truth_l[n] == "A" and L[n][0] == "H")
        tn = sum(1 for n in truth_l if n in L and truth_l[n] == "H" and L[n][0] == "H")
        fp = sum(1 for n in truth_l if n in L and truth_l[n] == "H" and L[n][0] == "A")
        sc = [((L[n][1] if L[n][0] == "A" else 1 - L[n][1]), truth_l[n] == "A")
              for n in truth_l if n in L]
        by: dict[str, list[bool]] = {}
        for n in truth_l:
            if n in L:
                by.setdefault(chan.get(n, "?"), []).append(L[n][0] == truth_l[n])
                votes.setdefault(n, []).append(L[n][0])
        participating += bool(L)
        res["judges"][f.name] = {
            "lines_correct": tp + tn, "lines_answered": len(L),
            "accuracy": (tp + tn) / max(1, len(L)),
            "balanced": 0.5 * (tp / max(1, tp + fn) + tn / max(1, tn + fp)), "auc": _auc(sc),
            "ai_caught": [tp, tp + fn], "human_called_human": [tn, tn + fp],
            "convos_correct": sum(1 for n in truth_c if n in C and C[n][0] == truth_c[n]),
            "convos_answered": len(C), "by_channel": {k: [sum(v), len(v)] for k, v in by.items()},
            "unparsed": badl["unparsed"] + badc["unparsed"],
            "unknown_ids": sorted(badl["unknown_ids"]) + sorted(badc["unknown_ids"]),
            "duplicates": badl["duplicates"] + badc["duplicates"],
            "clamped": badl["clamped"] + badc["clamped"]}
    if votes:
        k = participating  # judges that answered at least one line; an item counts only if all did
        right = [n for n, v in votes.items() if len(v) == k and all(x == truth_l[n] for x in v)]
        wrong = [n for n, v in votes.items() if len(v) == k and all(x != truth_l[n] for x in v)]
        res["items"] = {"judges": k, "all_right": sorted(right), "all_wrong": sorted(wrong),
                        "all_wrong_ai": sorted(n for n in wrong if truth_l[n] == "A"),
                        "all_wrong_human": sorted(n for n in wrong if truth_l[n] == "H")}
    return res


def _skip_refs(blind_root: Path, name) -> frozenset:
    if not name:
        return frozenset()
    key = out_path(blind_root / name, blind_root.parents[1]) / "blind-key.md"
    return frozenset(re.findall(r"\b[cd]:\d+\b", key.read_text(encoding="utf-8")))


def run(args, root: Path) -> int:
    """`turing blind build|score`: counts only on stdout."""
    try:
        out = out_path(args.out, root)
    except ValueError as exc:
        print(f"turing blind: {exc}", file=sys.stderr)
        return 2
    if args.blind_action == "score":
        try:
            res = score_dir(out)
        except (OSError, ValueError) as exc:
            print("turing blind score failed: "
                  + (str(exc) if isinstance(exc, ValueError) else type(exc).__name__),
                  file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(res, sort_keys=True))
        else:
            print(f"key: {res['key']['lines']} lines ({res['key']['human']} human), "
                  f"{res['key']['convos']} convos")
            for name, j in res["judges"].items():
                print(f"{name}: lines {j['lines_correct']}/{j['lines_answered']} "
                      f"acc={j['accuracy']:.2f} bal={j['balanced']:.2f} AUC={j['auc']:.2f} | "
                      f"AI caught {j['ai_caught'][0]}/{j['ai_caught'][1]}, human called human "
                      f"{j['human_called_human'][0]}/{j['human_called_human'][1]} | convos "
                      f"{j['convos_correct']}/{j['convos_answered']}")
                if j["unparsed"] or j["unknown_ids"] or j["duplicates"] or j["clamped"]:
                    print(f"  warning: {j['unparsed']} unparsed rows, unknown ids "
                          f"{j['unknown_ids']}, {j['duplicates']} duplicate answers, "
                          f"{j['clamped']} confidences clamped")
            for name, why in res["errors"].items():
                print(f"{name}: {why}, skipped")
            if "items" in res:
                i = res["items"]
                print(f"judges={i['judges']}: all right on {len(i['all_right'])}, all wrong on "
                      f"{len(i['all_wrong'])} (bots passed as human {i['all_wrong_ai']}, human "
                      f"taken for bot {i['all_wrong_human']})")
        return 0
    if args.lines < 4 or args.lines % 4:
        print("turing blind: --lines must be a multiple of 4 (two sides, two media)",
              file=sys.stderr)
        return 2
    if (out / "blind-key.md").exists() and not args.replace:
        print("turing blind: this set already has a key; pass --replace to rebuild it",
              file=sys.stderr)
        return 2
    if not _local_reads(root) and not args.allow_empty_lists:
        print("turing blind: no readable turing/blind.toml in the data dir, so the owner_life, "
              "explicit and guild_names lists are empty and unscreened lines could reach an "
              "outside judge; write or fix it, or pass --allow-empty-lists", file=sys.stderr)
        return 2
    db = root / "mind.db"
    if not db.is_file():
        print(f"turing: no mind.db in {root}", file=sys.stderr)
        return 2
    from .cli import _his_names, _human
    try:
        conn = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True, timeout=5.0)
        try:
            now = time.time()
            end = args.until or now
            s = build(conn, human=_human(conn), start=args.since or now - 30 * 86400, end=end, seed=args.seed,
                      cfg=load_local(root), lines=args.lines, convos=args.convos,
                      skip=_skip_refs(root / BLIND_DIR, args.skip), his_names=_his_names(conn, root))
        finally:
            conn.close()
        check_set(out)
        if args.replace:
            archive_old(out)
        write(out, s)
    except LinkInSet:
        print("turing blind: link_in_set: a link or junction is inside the set directory",
              file=sys.stderr)
        return 2
    except (sqlite3.Error, ValueError, OSError) as exc:
        print(f"turing blind build failed: {type(exc).__name__}", file=sys.stderr)
        return 1
    m = manifest(s)
    log("turing_blind_built", lines=m["lines"], convos=m["convos"])
    print(f"blind set: {m['lines']} lines, {m['convos']} excerpts ({m['excerpt_lines']} lines)")
    print(f"  by side and medium: {m['counts']}")
    print(f"  excluded: {m['excluded']}")
    if m["short"]:
        print(f"  short: {m['short']}")
    return 0
