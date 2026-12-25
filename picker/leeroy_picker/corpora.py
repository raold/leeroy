"""The public corpora the picker may learn from: corpora.toml, and what an entry must show before it is
used. The licence is read on the corpus's own page and its string, address and date are kept; an entry
that could not be confirmed stays off and says why.

Left out for good, whatever their pages say later: NPS Chat, DailyDialog, the Ubuntu Dialogue Corpus,
Reddit and Discord dumps, PersonaChat, WildChat and OASST."""
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path, PurePosixPath

from .files import Refused

ALLOWED_LICENCES = frozenset({"CC-BY-4.0", "CC0-1.0", "MIT", "BSD-2-Clause", "BSD-3-Clause", "ISC", "Apache-2.0"})
FORMATS = frozenset({"irc"})    # those public.py reads
REGISTRY = Path(__file__).with_name("corpora.toml")


@dataclass(frozen=True)
class Corpus:
    name: str
    enabled: bool = False
    reason: str = ""                # why it is off
    role: str = ""                  # primary | secondary
    source: str = ""
    licence: str = ""               # its SPDX name
    licence_text: str = ""          # as its page has it
    licence_url: str = ""
    code_licence: str = ""
    checked: str = ""               # the day the licence was read, YYYY-MM-DD
    revision: str = ""
    download: str = ""              # with {revision} and {file}
    format: str = ""
    files: Mapping[str, str] = field(default_factory=dict)    # path -> sha256
    bots: tuple[str, ...] = ()      # nicks of the channel's own scripts
    contexts: int = 0               # how many to sample
    share_max: float = 0.0          # of the public pairs, for a secondary one


def load_registry(path: Path = REGISTRY) -> list[Corpus]:
    """Every entry. Refused when an enabled one is not confirmed, licensed and pinned, or one that is
    off gives no reason."""
    out = []
    for name, entry in tomllib.loads(Path(path).read_text(encoding="utf-8")).items():
        try:
            corpus = Corpus(name=name, **{**entry, "bots": tuple(entry.get("bots", ()))})
        except TypeError:
            raise Refused("registry_unknown_key", name) from None
        wrong = _wrong(corpus) if corpus.enabled else "" if corpus.reason else "corpus_off_without_reason"
        if wrong:
            raise Refused(wrong, name)
        out.append(corpus)
    return out


def _wrong(c: Corpus) -> str:
    if c.licence not in ALLOWED_LICENCES:
        return "licence_not_allowed"
    try:
        date.fromisoformat(c.checked)
    except ValueError:
        return "licence_not_checked"
    if not c.revision or not c.download.startswith("https://"):
        return "corpus_not_pinned"
    if c.format not in FORMATS:
        return "corpus_format_unknown"
    if not c.files or not all(re.fullmatch("[0-9a-f]{64}", sha) for sha in c.files.values()):
        return "corpus_without_sha256"
    if any(":" in f or "\\" in f or PurePosixPath(f).is_absolute() or ".." in PurePosixPath(f).parts for f in c.files):
        return "corpus_file_outside_folder"
    return ""
