import json
from dataclasses import asdict, dataclass


class OllamaError(Exception):
    pass


@dataclass(frozen=True)
class Context:
    id: str
    corpus: str
    speaker: str
    lines: tuple
    human_reply: str
    split: str


@dataclass(frozen=True)
class Reply:
    id: str
    speaker: str
    lines: tuple
    others: tuple
    text: str


@dataclass(frozen=True)
class Talk:
    corpus: str
    replies: tuple


def person(corpus, nick):
    return nick


def read_talk(corpus, root):
    return Talk(corpus.name, ())


def sample(corpora, *, n=10000, seed, speaker_holdout=0.10, twitch_share_max=0.20, emit=None):
    return [Context(r.id, t.corpus, r.speaker, r.lines, r.text, "train") for t in corpora for r in t.replies][:n]


def asked(context):
    return ""


def contexts_file(contexts):
    return "".join(json.dumps(asdict(c)) + "\n" for c in contexts).encode()


def read_contexts(path):
    return []


def generate(contexts, *, ollama, model, preset, out, slots=4, emit):
    pass
