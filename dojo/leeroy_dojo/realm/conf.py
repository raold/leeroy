"""AzerothCore .conf files: render a training config from its .dist and the dojo's training rules, and check one."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

KEY_LINE = re.compile(r"^(\s*)([A-Za-z0-9_.]+)(\s*=\s*)(.*?)\s*$")
OVERLAY_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")


class ConfError(Exception):
    pass


def parse(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        m = KEY_LINE.match(line)
        if m and not line.lstrip().startswith("#"):
            values[m.group(2)] = unquote(m.group(4))
    return values


def unquote(value: str) -> str:
    return value[1:-1] if len(value) >= 2 and value[0] == '"' and value[-1] == '"' else value


def render(dist_text: str, overrides: dict[str, str]) -> str:
    """The .dist with each overridden key's value replaced in place (quoting kept); every override must exist."""
    seen: set[str] = set()
    out = []
    for line in dist_text.splitlines():
        m = KEY_LINE.match(line)
        if m and not line.lstrip().startswith("#") and m.group(2) in overrides:
            key = m.group(2)
            if key in seen:
                raise ConfError(f"{key} appears twice in the .dist")
            seen.add(key)
            value = overrides[key]
            if any(c in value for c in '"\r\n'):
                raise ConfError(f"refusing a value for {key} with a quote or line break")
            quoted = m.group(4).startswith('"') or value == "" or " " in value or "," in value
            out.append(f"{m.group(1)}{key}{m.group(3)}" + (f'"{value}"' if quoted else value))
        else:
            out.append(line)
    missing = sorted(set(overrides) - seen)
    if missing:
        raise ConfError(f"the .dist has no {', '.join(missing)}; the rules or the .dist are out of date")
    return "\n".join(out) + "\n"


@dataclass(frozen=True)
class FileRules:
    name: str
    dist: str
    isolation: frozenset[str]
    training: dict[str, str]
    ordinary: dict[str, str]
    ordinary_if_present: dict[str, str] = field(default_factory=dict)


def load_rules(path: Path, overlay: str | None = None) -> dict[str, FileRules]:
    """The rules for each file; with an overlay's name, that overlay's keys held to its reviewed values instead.
    Every overlay in the file is checked on every load, chosen or not."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("kind") != "leeroy-dojo-training-rules" or data.get("format") != 1:
        raise ConfError(f"{path} is not a dojo training rules file")
    rules = {}
    for name, spec in data["files"].items():
        training = {k: str(v["value"]) for k, v in spec.get("training", {}).items()}
        ordinary = {k: str(v) for k, v in spec.get("ordinary", {}).items()}
        optional = {k: str(v) for k, v in spec.get("ordinary_if_present", {}).items()}
        isolation = frozenset(spec.get("isolation", []))
        overlap = (set(training) & set(ordinary)) | (set(training) & isolation) | (set(ordinary) & isolation)
        overlap |= set(optional) & (set(training) | set(ordinary) | isolation)
        if overlap:
            raise ConfError(f"{name}: {', '.join(sorted(overlap))} listed twice in the rules")
        rules[name] = FileRules(name, spec["dist"], isolation, training, ordinary, optional)
    overlays = load_overlays(data.get("overlays", {}), rules)
    if overlay is None:
        return rules
    if overlay not in overlays:
        raise ConfError(f"{path} has no overlay {overlay!r}")
    for name, values in overlays[overlay].items():
        base = rules[name]
        rules[name] = FileRules(name, base.dist, base.isolation, {**base.training, **values},
                                {k: v for k, v in base.ordinary.items() if k not in values},
                                {k: v for k, v in base.ordinary_if_present.items() if k not in values})
    return rules


def load_overlays(spec, rules: dict[str, FileRules]) -> dict[str, dict[str, dict[str, str]]]:
    """Each overlay's values by file and key. An overlay is a reviewed exception a layout opts into by name: every
    key names a file the rules cover, is not an isolation key (those are checked apart), and has a value and a
    reason."""
    if not isinstance(spec, dict):
        raise ConfError("overlays must be an object")
    overlays = {}
    for oname, ospec in spec.items():
        if not OVERLAY_NAME.match(oname):
            raise ConfError(f"overlay name {oname!r} must be lower-case letters, digits and dashes")
        files = ospec.get("files") if isinstance(ospec, dict) else None
        if not isinstance(files, dict) or not files or not all(isinstance(v, dict) and v for v in files.values()):
            raise ConfError(f"overlay {oname!r} has no keys for a file it names")
        overlays[oname] = {}
        for name, entries in files.items():
            if name not in rules:
                raise ConfError(f"overlay {oname!r} names {name}, which the rules do not cover")
            for key, entry in entries.items():
                if key in rules[name].isolation:
                    raise ConfError(f"overlay {oname!r}: {key} in {name} is an isolation key, checked apart")
                why = entry.get("why") if isinstance(entry, dict) else None
                if not isinstance(entry, dict) or "value" not in entry or not isinstance(why, str) or not why.strip():
                    raise ConfError(f"overlay {oname!r}: {key} in {name} needs a value and a reason")
            overlays[oname][name] = {key: str(entry["value"]) for key, entry in entries.items()}
    return overlays


def check(rules: FileRules, conf: dict[str, str], dist: dict[str, str]) -> list[str]:
    """Every way conf breaks the rules (empty when it follows them). Values are never echoed for isolation keys."""
    problems = []
    ordinary = {**rules.ordinary, **{k: v for k, v in rules.ordinary_if_present.items() if k in dist or k in conf}}
    for key, want in ordinary.items():
        if dist.get(key) != want:
            problems.append(f"{key}: the .dist says {dist.get(key)!r}, the rules expect the stock {want!r}")
        if conf.get(key) != want:
            problems.append(f"{key} is {conf.get(key)!r}, not the ordinary {want!r}")
    for key, want in rules.training.items():
        if conf.get(key) != want:
            problems.append(f"{key} is {conf.get(key)!r}, not the training {want!r}")
    for key in sorted(set(dist) - set(conf)):
        problems.append(f"{key} is missing, so a compiled-in default would apply")
    for key in sorted(set(conf) - set(dist) - set(rules.training) - rules.isolation):
        problems.append(f"{key} is not in the .dist (an unreviewed setting)")
    for key in sorted(set(conf) & set(dist)):
        if key in rules.training or key in rules.isolation or key in rules.ordinary:
            continue
        if conf[key] != dist[key]:
            problems.append(f"{key} is {conf[key]!r}, not the stock {dist[key]!r}")
    return problems
