"""The text a picker reads: masked, then with its typography evened out, so it learns how people talk
and not how they type. `normalize` and `channel_tag` follow the mind's rules (turing/pickertext.py),
which are shared as data: tests/fixtures/text_golden.json is the mind's own file, byte for byte."""
import re
from collections.abc import Iterable

NAME = "[NAME]"
CHANNEL_TAGS = ("whisper", "dm", "guild", "party", "raid", "discord")
_MASK = re.compile(r"\[(?:NAME|PLACE|GUILD)\]")
_NO_APOSTROPHES = dict.fromkeys(map(ord, "'\u2018\u2019\u02bc"))
_TAGS = {"whisper": "whisper", "party": "party", "raid": "raid", "raid_warning": "raid",
         "guild": "guild", "officer": "guild", "say": "guild", "yell": "guild"}
_WORD = re.compile(r"[\w\[\]\\`^{}|-]+")    # what an IRC nick may be made of
_EDGES = "-_`^|[]{}\\"
_TO = re.compile(r"\W*(?:\[NAME\]|[^\s:]+:(?:\s|$))", re.IGNORECASE)    # "nick: text", as one says who is answered
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


def normalize(text: str) -> str:
    """Lower case but for the masks, no apostrophes, single spaces, no closing . ! ? or ellipsis."""
    text, out, at = text.translate(_NO_APOSTROPHES), [], 0
    for mask in _MASK.finditer(text):
        out += text[at:mask.start()].lower(), mask[0]
        at = mask.end()
    out.append(text[at:].lower())
    return " ".join("".join(out).split()).rstrip(".!?\u2026 ")


def channel_tag(channel: str) -> str:
    """The tag of a stored channel. Never of a tag: "dm" is one, and no stored channel."""
    kind, colon, _ = channel.partition(":")
    return "dm" if colon and kind in ("dm", "gdm") else _TAGS.get(channel, "discord")


def words(text: str) -> set[str]:
    """The words of a line as `mask_public` compares them with the nicks: "bob_" is "bob" too."""
    found = {w.lower() for w in _WORD.findall(text)}
    return (found | {w.strip(_EDGES) for w in found}) - {""}


def mask_public(text: str, speakers: Iterable[str]) -> str:
    """`text` with the nicks of `speakers` as [NAME], in any case and as whole words only, and an
    opening "nick:", which says who is answered, as [NAME] without its colon."""
    nicks = {s.lower() for s in speakers}

    def swap(word: re.Match) -> str:
        for form in (word[0], word[0].strip(_EDGES)):
            if form.lower() in nicks:
                return word[0].replace(form, NAME, 1)
        return word[0]
    return re.sub(r"^\[NAME\]:(?=\s|$)", NAME, _WORD.sub(swap, text))


def spoken(reply: str) -> str:
    """A model's reply without its thinking, or "" when that never ends."""
    said = _THINK.sub("", reply)
    return "" if "<think>" in said else said.strip()


def after_nick(text: str) -> str:
    """What a line says once it has named the one it answers."""
    return _TO.sub("", text, count=1).lstrip(" ,.:;!?-")


def left_out(text: str) -> str:
    """Why a line is no side of a public pair, a person's and a model's alike: "nick" when it opens with
    the one it answers, "empty", or "". Only its form counts. A rule for one side would show the picker
    which side it reads."""
    return "nick" if _TO.match(text) else "" if normalize(text) else "empty"
