from dataclasses import dataclass, field

ALLOWED_LICENCES = frozenset()


@dataclass(frozen=True)
class Corpus:
    name: str = ""
    enabled: bool = False
    licence: str = ""
    checked: str = ""
    revision: str = ""
    download: str = ""
    format: str = ""
    files: dict = field(default_factory=dict)
    bots: tuple = ()
    contexts: int = 0
    share_max: float = 0.0


def load_registry(path=None):
    return []
