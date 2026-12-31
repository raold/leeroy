"""mod-leeroy's config while a reading lends its owner's place to the character of dungeon-clear's lab (brc_live's
`clash`). Until the original is back, its copy lies in the run's folder and the run's state.json names it under `lent`,
so a runner that was killed in between leaves enough to put it back, which its `--resume` does. world.preflight asks
`refusal` for every runner, so no world boots on a config that was left that way."""

from __future__ import annotations

import contextlib
import hashlib
import json
from pathlib import Path

CONF = "modules/mod_leeroy.conf"
COPY = "mod_leeroy.conf.original"


def digest(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def refusal(layout) -> str | None:
    """Why no world may start: the config is still exactly as a reading lent it."""
    now = digest(Path(layout.configs) / CONF)
    for folder in sorted((Path(layout.data) / "runs").glob("*-brc-live-*")):
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):  # such a folder lent nothing that is known
            state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
            if state["lent"]["ours"] == now:
                return (f"{CONF} still names the lab's character as mod-leeroy's owner. {folder.name} holds the "
                        f"original, and `brc-live {state['reading']} --resume {folder} --reason \"...\"` puts it back")
    return None
