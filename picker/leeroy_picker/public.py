"""The public half of the training pairs: what a person answered in a public chat, and what the live
model answers to the same lines.

`sample` draws the contexts. A tenth of the people are held out: their replies are the gate's "unseen
people", and no training context even shows a line of theirs. `generate` asks the live model for its
reply to each, with the live preset and a neutral card (card.py). pairs.py puts the two together.

What `read_talk` leaves out of an IRC log, so that the human side is what a person typed to another:
the lines of the channel's scripts and those typed to them ("!..."), a line that lost a character in
the corpus's ASCII copy, and a reply that opens with a nick. Over half of the replies in a busy channel do;
the live model never would, and a picker would learn that habit instead of how people talk.
Nothing is ever left out for what it says."""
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
from typing import Literal, TypeVar

from . import fetch
from .card import CHATTER_CARD
from .corpora import Corpus
from .files import Refused, check_out, jsonl, read_jsonl
from .ollama import Ollama, OllamaError
from .text import NAME, mask_public, normalize, words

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


@dataclass(frozen=True)
class Talk:
    corpus: str
    replies: tuple[Reply, ...]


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


def warn_if_few(held_out: int, emit: Emit) -> None:
    if held_out < PUBLIC_MIN:
        emit({"type": "eval", "few_holdout_pairs": held_out, "gate_needs": PUBLIC_MIN})


def sample(corpora: Iterable[Talk], *, n: int = 10000, seed: str, speaker_holdout: float = 0.10,
           twitch_share_max: float = 0.20, emit: Emit | None = None) -> list[Context]:
    """`n` contexts, or as many as there are, from as many people as there are: `speaker_holdout` of
    the people, and of the contexts, are held out. TwitchChat gives single lines, and at most its
    share of either split. In a seeded order, so a run that stops early has some of everything."""
    pools: dict[tuple[str, bool], list[Context]] = defaultdict(list)
    for talk in corpora:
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
              "twitch": sum(c.corpus == TWITCH for c in out)})
        if len(out) < n:
            emit({"type": "eval", "fewer_than_asked": len(out), "asked": n})
        warn_if_few(len(held), emit)
    return out


def contexts_file(contexts: Iterable[Context]) -> bytes:
    return jsonl(map(asdict, contexts))


def read_contexts(path: Path) -> list[Context]:
    return [Context(**{**row, "lines": tuple(row["lines"])}) for row in read_jsonl(path)]


# -- reading a corpus ----------------------------------------------------------------------------

def person(corpus: str, nick: str) -> str:
    """An opaque id: one for "Bob", "bob_" and "bob|away"."""
    nick = nick.lower()
    nick = nick.partition("|")[0].rstrip("_-`^") or nick
    return hashlib.blake2b(f"{corpus}|{nick}".encode(), digest_size=8).hexdigest()


def read_talk(corpus: Corpus, root: Path = fetch.CORPORA) -> Talk:
    """The replies of a fetched corpus; refused when a file of it is not the pinned one."""
    if corpus.format != "irc":
        raise Refused("corpus_format_unknown", corpus.name)
    return Talk(corpus.name, tuple(_irc(corpus, fetch.checked_folder(corpus, root))))


_SAID = re.compile(r"\[\d\d:\d\d\] <([^>\s]+)> ?(.*)")
_SEEN = re.compile(r"=== (\S+)(?: is now known as (\S+))?")
_TO = re.compile(r"([^\s:]+):(?:\s|$)")     # "nick: text", as one says who is answered


class _Session:
    """One log of IRC Disentanglement: "[HH:MM] <nick> text" and "=== nick ..." lines, counted from 0,
    and its links, "<line> <line that answers it> -" (a line linked to itself answers none)."""

    def __init__(self, name: str, log: str, links: str, bots: set[str]):
        self.name, self.nicks, self.words = name, set(), Counter()
        self.lines: list[tuple[str, str] | None] = []
        for line in log.split("\n"):
            if seen := _SEEN.match(line):
                self.nicks.update(n.lower() for n in seen.groups() if n)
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


def _irc(corpus: Corpus, folder: Path) -> Iterable[Reply]:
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
    for s in sessions:
        yield from _replies(corpus.name, s, s.nicks - ordinary)


def _replies(corpus: str, s: _Session, nicks: set[str]) -> Iterable[Reply]:
    who = lambda at: person(corpus, s.lines[at][0])
    said = functools.cache(lambda at: mask_public(s.lines[at][1], nicks))
    for at in sorted(s.before):
        if s.lines[at] is None:
            continue
        answered = [x for x in s.before[at] if s.lines[x] and who(x) != who(at)]
        if not answered or said(at).startswith(NAME) or _TO.match(said(at)) or not normalize(said(at)):
            continue
        chain = [max(answered)]
        while len(chain) < CONTEXT_LINES and (up := [x for x in s.before.get(chain[-1], ()) if s.lines[x]]):
            chain.append(max(up))
        chain.reverse()
        yield Reply(f"{corpus}:{s.name}:{at}", who(at), tuple(map(said, chain)), tuple(map(who, chain)), said(at))


# -- the live model's replies --------------------------------------------------------------------

def asked(context: Context) -> str:
    """What stands for a context's lines beside the reply to them: the same id may get other lines from
    a later version of the reader."""
    return hashlib.blake2b(json.dumps(context.lines).encode(), digest_size=8).hexdigest()


def _replies_file(out: Path, digest: str, preset: dict) -> Path:
    """<out>/<digest>/replies.jsonl, with what was sent along beside it in setup.json; refused when
    that is not what would be sent now."""
    folder = check_out(out) / digest
    folder.mkdir(parents=True, exist_ok=True)
    setup, path = {"card": CHATTER_CARD, "think": preset["think"], "options": preset["options"]}, folder / "setup.json"
    if not path.exists():
        path.write_text(json.dumps(setup, indent=1) + "\n", encoding="utf-8")
    if json.loads(path.read_text(encoding="utf-8")) != setup:
        raise Refused("replies_of_another_preset")
    return folder / "replies.jsonl"


def _done(path: Path) -> set[tuple[str, str]]:
    """The replies that are there. A last one cut off half way is taken out of the file."""
    if not path.exists():
        return set()
    raw = path.read_bytes()
    whole = raw.rfind(b"\n") + 1
    if whole < len(raw):
        os.truncate(path, whole)
    return {(r["id"], r["context"]) for r in read_jsonl(path)}


def generate(contexts: Sequence[Context], *, ollama: str, model: str, preset: dict, out: Path, slots: int = 4,
             emit: Emit) -> Path:
    """The live model's reply to each context, one JSON line each in <out>/<the model's digest>/, `slots`
    at a time. `preset` is an export's preset.json, sent as it is. What is there already is not asked
    again, so a run that was stopped goes on, and a later one with the same model reuses it all. A
    reply that fails is left for the next run; OllamaError after FAILED_IN_ROW of them. Returns the
    replies' file."""
    if not isinstance(preset.get("options"), dict) or not preset["options"] or "think" not in preset:
        raise Refused("preset_incomplete")
    server = Ollama(ollama)
    digest = server.digest(model)
    path = _replies_file(out, digest, preset)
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
                emit({"type": "step", "step": written, "of": len(todo), "ms": ms, "failed": failed.total()})
    emit({"type": "eval", "written": written, "failed": failed.total(), **failed})
    return path
