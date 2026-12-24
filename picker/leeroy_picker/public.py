"""The public half of the training pairs: what a person answered in a public chat, and what the live
model answers to the same lines.

`sample` draws the contexts. A tenth of the people are held out: their replies are the gate's "unseen
people", and no training context even shows a line of theirs. `generate` asks the live model for its
reply to each, with the live preset and a neutral card (card.py). pairs.py puts the two together.

What `read_talk` leaves out of an IRC log, so that the human side is what a person typed to another:
the lines of the channel's scripts and those typed to them ("!..."), a line that lost a character in
the corpus's ASCII copy, and a reply that opens with "nick" or "word:" (text.left_out). Most replies in a
busy channel do, and a picker would learn that habit instead of how people talk. A model's reply that
opens so is left out by the same rule, when the pairs are made. Nothing is ever left out for what it says."""
import functools
import hashlib
import itertools
import json
import os
import re
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from statistics import median
from typing import Literal, TypeVar

from . import fetch
from .card import CHATTER_CARD
from .corpora import Corpus
from .files import Refused, check_out, jsonl, read_jsonl
from .ollama import Ollama, OllamaError
from .text import after_nick, left_out, mask_public, normalize, spoken, words

T = TypeVar("T")
Emit = Callable[[dict], object]
TWITCH = "twitchchat"
CONTEXT_LINES = 4
PUBLIC_MIN = 200        # the held-out pairs gate P0 takes at least (turing/pickergate.py)
FAILED_IN_ROW = 20      # so many requests in a row without an answer: the model is gone


@dataclass(frozen=True)
class Context:
    id: str
    corpus: str
    speaker: str                # who replied, an opaque id
    lines: tuple[str, ...]      # masked, oldest first
    human_reply: str            # masked
    split: Literal["train", "holdout_speakers"]


@dataclass(frozen=True)
class Reply:
    """A line of a corpus that answers another person's, with the lines before it. Masked."""
    id: str
    speaker: str
    lines: tuple[str, ...]
    others: tuple[str, ...]     # who said each of `lines`
    text: str
    first: bool = False         # a thread's first answer: the line it answers answers none


@dataclass(frozen=True)
class Shape:
    """What is counted of a reply no pair takes."""
    words: int                  # without the opening nick
    first: bool


@dataclass(frozen=True)
class Talk:
    corpus: str
    replies: tuple[Reply, ...]
    opened_with_nick: tuple[Shape, ...] = ()    # the replies that are not among them for that


# -- drawing -------------------------------------------------------------------------------------

def _rank(seed: str, ident: str) -> bytes:
    return hashlib.blake2b(f"{seed}|{ident}".encode(), digest_size=16).digest()


def evenly(items: Iterable[T], *, ident: Callable[[T], str], of: Callable[[T], str], seed: str) -> list[T]:
    """`items` in a seeded order that takes one `of` everybody before a second of anybody."""
    had: Counter = Counter()
    turns = []
    for item in sorted(items, key=lambda x: _rank(seed, ident(x))):
        turns.append((had[of(item)], item))
        had[of(item)] += 1
    return [item for _, item in sorted(turns, key=lambda t: t[0])]


def with_share(main: Sequence[T], extra: Sequence[T], share: float, size: int | None = None) -> list[T]:
    """The first of `main` and as many of `extra` as stay within `share` of the result, `size` in all."""
    if not 0 <= share < 1:
        raise Refused("bad_share")
    size = len(main) + len(extra) if size is None else size
    most = min(len(extra), int(share * size + 1e-9))
    kept = list(main[:size - most])
    return kept + list(extra[:min(most, int(share * len(kept) / (1 - share) + 1e-9))])


def few_held_out(pairs: int) -> list[dict]:
    """The warning that the gate will find too few pairs of unseen people, if it is so."""
    return [{"type": "eval", "few_holdout_pairs": pairs, "gate_needs": PUBLIC_MIN}] if pairs < PUBLIC_MIN else []


def _shapes(which: str, of: Sequence[Shape]) -> dict:
    """How long replies are and where they stand, as numbers of an event."""
    share = lambda some: round(sum(some) / len(of), 4)
    return {f"{which}_replies": len(of)} | ({
        f"{which}_words_median": median(s.words for s in of),
        f"{which}_one_word_share": share(s.words == 1 for s in of),
        f"{which}_first_answer_share": share(s.first for s in of)} if of else {})


def sample(corpora: Iterable[Talk], *, n: int = 10000, seed: str, speaker_holdout: float = 0.10,
           twitch_share_max: float = 0.20, emit: Emit | None = None) -> list[Context]:
    """`n` contexts, or as many as there are, from as many people as there are: `speaker_holdout` of
    the people, and of the contexts, are held out. TwitchChat gives single lines, and at most its
    share of either split. In a seeded order, so a run that stops early has some of everything. The counts
    show what leaving out the replies that open with a nick does to the length and the place of the rest."""
    pools: dict[tuple[str, bool], list[Context]] = defaultdict(list)
    kept: list[Shape] = []
    nick: list[Shape] = []
    for talk in corpora:
        kept += (Shape(len(normalize(r.text).split()), r.first) for r in talk.replies)
        nick += talk.opened_with_nick
        twitch = talk.corpus == TWITCH
        people = sorted({r.speaker for r in talk.replies}, key=lambda p: _rank(seed, p))
        held = set(people[:round(speaker_holdout * len(people))])
        for r in talk.replies:
            lines, others = (r.lines[-1:], r.others[-1:]) if twitch else (r.lines, r.others)
            if r.speaker in held:
                split = "holdout_speakers"
            elif held.isdisjoint(others):
                split = "train"
            else:
                continue
            pools[split, twitch].append(Context(r.id, talk.corpus, r.speaker, lines, r.text, split))
    out = []
    for split, size in (("holdout_speakers", round(speaker_holdout * n)), ("train", n - round(speaker_holdout * n))):
        main, extra = (evenly(pools[split, twitch], ident=lambda c: c.id, of=lambda c: c.speaker, seed=seed)
                       for twitch in (False, True))
        out += with_share(main, extra, twitch_share_max, size)
    out.sort(key=lambda c: _rank(seed, c.id))
    if emit:
        held = [c.speaker for c in out if c.split == "holdout_speakers"]
        emit({"type": "eval", "contexts": len(out), "train": len(out) - len(held), "holdout_speakers": len(held),
              "people": len({c.speaker for c in out}), "people_held_out": len(set(held)),
              "twitch": sum(c.corpus == TWITCH for c in out), "left_out_human_nick": len(nick),
              **_shapes("all", kept + nick), **_shapes("kept", kept)})
        if len(out) < n:
            emit({"type": "eval", "fewer_than_asked": len(out), "asked": n})
        for warning in few_held_out(len(held)):
            emit(warning)
    return out


def contexts_file(contexts: Iterable[Context]) -> bytes:
    return jsonl(map(asdict, contexts))


def read_contexts(path: Path) -> list[Context]:
    return [Context(**{**row, "lines": tuple(row["lines"])}) for row in read_jsonl(path)]


# -- reading a corpus ----------------------------------------------------------------------------

def _folded(nick: str) -> str:
    nick = nick.lower()
    return nick.partition("|")[0].rstrip("_-`^") or nick


def person(corpus: str, nick: str) -> str:
    """An opaque id: one for "Bob", "bob_" and "bob|away"."""
    nick = _folded(nick)
    return hashlib.blake2b(f"{corpus}|{nick}".encode(), digest_size=8).hexdigest()


def read_talk(corpus: Corpus, root: Path = fetch.CORPORA) -> Talk:
    """The replies of a fetched corpus; refused when a file of it is not the pinned one."""
    if corpus.format != "irc":
        raise Refused("corpus_format_unknown", corpus.name)
    found = list(_irc(corpus, fetch.checked_folder(corpus, root)))
    return Talk(corpus.name, tuple(r for r in found if isinstance(r, Reply)),
                tuple(r for r in found if isinstance(r, Shape)))


_SAID = re.compile(r"\[\d\d:\d\d\] <([^>\s]+)> ?(.*)")
_SEEN = re.compile(r"=== (\S+)(?: is now known as (\S+))?")
_TO = re.compile(r"([^\s:]+):(?:\s|$)")     # "nick: text", as one says who is answered


class _Session:
    """One log of IRC Disentanglement: "[HH:MM] <nick> text" and "=== nick ..." lines, counted from 0,
    and its links, "<line> <line that answers it> -" (a line linked to itself answers none)."""

    def __init__(self, name: str, log: str, links: str, bots: set[str]):
        self.name, self.nicks, self.words = name, set(), Counter()
        self.renamed: list[tuple[str, str]] = []
        self.lines: list[tuple[str, str] | None] = []
        for line in log.split("\n"):
            if seen := _SEEN.match(line):
                self.nicks.update(n.lower() for n in seen.groups() if n)
                if seen[2]:
                    self.renamed.append((_folded(seen[1]), _folded(seen[2])))
            said = _SAID.fullmatch(line)
            if said:
                self.nicks.add(said[1].lower())
                self.words.update(words(said[2]))
            chat = said and said[1].lower() not in bots and not said[2].startswith("!") and (
                "<unconvertable>" not in said[2])
            self.lines.append((said[1], said[2]) if chat else None)
        self.before: dict[int, list[int]] = defaultdict(list)
        for link in links.split("\n"):
            if link.strip():
                one, other = map(int, link.split()[:2])
                if one != other:
                    self.before[max(one, other)].append(min(one, other))


def _one_nick_each(renamed: Iterable[tuple[str, str]]) -> dict[str, str]:
    """For every nick somebody changed from or to, the first by the alphabet of all that person used. A nick
    many use ("ubuntu") makes one person of them: for the split that errs on the safe side."""
    group: dict[str, set[str]] = {}
    for old, new in renamed:
        both = group.get(old, {old}) | group.get(new, {new})
        group.update(dict.fromkeys(both, both))
    return {nick: min(nicks) for nick, nicks in group.items()}


def _irc(corpus: Corpus, folder: Path) -> Iterable[Reply | Shape]:
    text = lambda name: (folder / name).read_text(encoding="utf-8")
    bots, sessions = {b.lower() for b in corpus.bots}, []
    for name in sorted(corpus.files):
        if name.endswith(".ascii.txt"):
            stem = name.removesuffix(".ascii.txt")
            sessions.append(_Session(PurePosixPath(stem).name, text(name), text(f"{stem}.annotation.txt"), bots))
    for s in sessions:      # those answered who neither spoke nor came in while the log ran
        s.nicks |= {to[1].lower() for x in s.lines if x and (to := _TO.match(x[1]))}
        s.nicks |= {n.strip("-_`^|") for n in s.nicks} - {""}
    # "ubuntu", "root" and "the" are nicks too. One that is used more where nobody has it is a word.
    here, anywhere = Counter(), Counter()
    for s in sessions:
        anywhere.update(s.words)
        here.update({n: s.words[n] for n in s.nicks})
    ordinary = {n for n in here if anywhere[n] - here[n] > here[n]}
    first = _one_nick_each(r for s in sessions for r in s.renamed)
    for s in sessions:
        yield from _replies(corpus.name, s, s.nicks - ordinary, first)


def _replies(corpus: str, s: _Session, nicks: set[str], first: dict[str, str]) -> Iterable[Reply | Shape]:
    """The session's replies to another person; only the shape of one that opens with a nick."""
    who = lambda at: person(corpus, first.get(nick := _folded(s.lines[at][0]), nick))
    said = functools.cache(lambda at: mask_public(s.lines[at][1], nicks))
    for at in sorted(s.before):
        if s.lines[at] is None:
            continue
        answered = [x for x in s.before[at] if s.lines[x] and who(x) != who(at)]
        if not answered:
            continue
        chain = [max(answered)]
        begins = not s.before.get(chain[0])
        if why := left_out(said(at)):
            if why == "nick":
                yield Shape(len(normalize(after_nick(said(at))).split()), begins)
            continue
        while len(chain) < CONTEXT_LINES and (up := [x for x in s.before.get(chain[-1], ()) if s.lines[x]]):
            chain.append(max(up))
        chain.reverse()
        yield Reply(f"{corpus}:{s.name}:{at}", who(at), tuple(map(said, chain)), tuple(map(who, chain)), said(at),
                    begins)


# -- the live model's replies --------------------------------------------------------------------

def asked(context: Context) -> str:
    """What stands for a context's lines beside the reply to them: the same id may get other lines from
    a later version of the reader."""
    return hashlib.blake2b(json.dumps(context.lines).encode(), digest_size=8).hexdigest()


def model_reply(raw: str) -> tuple[str, str]:
    """What the model said in a stored reply, and why no pair takes it: "nick", "think" (it never got to an
    answer), "empty" or ""."""
    said = spoken(raw)
    return said, "think" if not said and "<think>" in raw else left_out(said)


def left_out_replies(raw: Iterable[str]) -> tuple[Counter, list[dict]]:
    """How many of the model's stored replies no pair takes, by why, and the warning when that is over a third."""
    raw, why = list(raw), Counter(nick=0, think=0, empty=0)
    why.update(reason for reply in raw if (reason := model_reply(reply)[1]))
    return why, [{"type": "eval", "many_left_out": why.total(), "model_replies": len(raw)}] if (
        3 * why.total() > len(raw)) else []


def _setup(preset: dict) -> dict:
    """What is sent along with every context."""
    if not isinstance(preset.get("options"), dict) or not preset["options"] or "think" not in preset:
        raise Refused("preset_incomplete")
    return {"card": CHATTER_CARD, "think": preset["think"], "options": preset["options"]}


def check_replies(folder: Path, preset: dict) -> None:
    """Refused when the replies in `folder` (one model's) were not asked for as they would be now, with this
    card and `preset`, or when its setup.json does not say how. Writes nothing; no folder is fine."""
    setup, path = _setup(preset), folder / "setup.json"
    if not path.exists() and not (folder / "replies.jsonl").exists():
        return
    try:
        there = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        there = None
    if there != setup:
        raise Refused("replies_of_another_preset")


def _replies_file(out: Path, digest: str, preset: dict) -> Path:
    """<out>/<digest>/replies.jsonl, with what is sent along beside it in setup.json."""
    folder = check_out(out) / digest
    check_replies(folder, preset)
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / "setup.json").exists():
        (folder / "setup.json").write_text(json.dumps(_setup(preset), indent=1) + "\n", encoding="utf-8")
    return folder / "replies.jsonl"


def _done(path: Path) -> dict[tuple[str, str], str]:
    """The replies that are there. A last one cut off half way is taken out of the file."""
    if not path.exists():
        return {}
    raw = path.read_bytes()
    whole = raw.rfind(b"\n") + 1
    if whole < len(raw):
        os.truncate(path, whole)
    return {(r["id"], r["context"]): r["reply"] for r in read_jsonl(path)}


def generate(contexts: Sequence[Context], *, ollama: str, model: str, preset: dict, out: Path, slots: int = 4,
             digest: str | None = None, emit: Emit) -> Path:
    """The live model's reply to each context, one JSON line each in <out>/<the model's digest>/, `slots`
    at a time. `preset` is an export's preset.json, sent as it is. What is there already is not asked
    again, so a run that was stopped goes on, and a later one with the same model reuses it all. A
    reply that fails is left for the next run; OllamaError after FAILED_IN_ROW of them. It ends with how
    many replies to these contexts no pair will take, and a warning when that is over a third: look at
    the card before anything is trained. With `digest`, refused when the tag has other weights by now: a
    run's `train` reads the folder of those. Returns the replies' file."""
    _setup(preset)
    server = Ollama(ollama)
    live = server.digest(model)
    if digest is not None and live != digest:
        raise Refused("live_model_changed")
    path = _replies_file(out, live, preset)
    done = _done(path)
    todo = [c for c in contexts if (c.id, asked(c)) not in done]
    emit({"type": "loaded", "contexts": len(contexts), "cached": len(contexts) - len(todo)})

    def ask(c: Context) -> tuple[str, int]:
        began = time.perf_counter()
        reply = server.chat(model, [{"role": "system", "content": CHATTER_CARD},
                                    {"role": "user", "content": "\n".join(c.lines)}],
                            options=preset["options"], think=preset["think"])
        return reply, round((time.perf_counter() - began) * 1000)

    left, running, written, failed, in_row = iter(todo), {}, 0, Counter(), 0
    with ThreadPoolExecutor(slots) as pool, open(path, "ab") as f:
        while True:
            for c in itertools.islice(left, slots - len(running)):
                running[pool.submit(ask, c)] = c
            if not running:
                break
            for future in wait(running, return_when=FIRST_COMPLETED).done:
                c = running.pop(future)
                try:
                    reply, ms = future.result()
                except OllamaError as exc:
                    failed[f"failed_{exc.code}"] += 1
                    in_row += 1
                    if in_row == FAILED_IN_ROW:
                        raise
                    continue
                written, in_row = written + 1, 0
                f.write(jsonl([{"id": c.id, "context": asked(c), "reply": reply}]))
                f.flush()
                done[c.id, asked(c)] = reply
                emit({"type": "step", "step": written, "of": len(todo), "ms": ms, "failed": failed.total()})
    out_for, warnings = left_out_replies(done[key] for c in contexts if (key := (c.id, asked(c))) in done)
    emit({"type": "eval", "written": written, "failed": failed.total(), **failed,
          **{f"left_out_model_{why}": k for why, k in out_for.items()}})
    for warning in warnings:
        emit(warning)
    return path
