"""A GPU run plan: the validated TOML file, its preview text and its quiet-time estimate."""
from __future__ import annotations

import hashlib
import json
import math
import re
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

TRACKS = ("rehearsal", "photo", "mechsim", "picker", "pref")
TRACK_TITLES = {
    "rehearsal": "Rehearsal",
    "picker": "Track 1, humanness picker",
    "pref": "Track 2, chat preference tuning",
    "photo": "Track 3, persona photo identity",
    "mechsim": "Track 4, dojo mechanic simulator",
}
EXCLUSIVE_GIB = 12.0
RESTORE_MIN = {"free": 0.5, "ollama": 0.5, "exclusive": 1.0}
ID_RE = r"^[a-z][a-z0-9-]{1,40}$"
LIVE_MODEL = "<live>"
MAX_PHASES = 12
_WIDTH = 78
_CLOSING = (
    "If you log in or post on Discord: the run stops, the guild is back in about 15-30 s",
    "If another program starts using the GPU: the run stops and the GPU stays free for it",
    "[ Go ]  [ Not now ]",
)


class PlanError(ValueError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


@dataclass(frozen=True)
class Input:
    path: str
    sha256: str


@dataclass(frozen=True)
class Phase:
    name: str
    gpu: str
    est_min: float
    vram_gib: float
    cmd: tuple[str, ...]
    cwd: str | None = None
    checkpoint_every_min: float = 0.0
    threads: int = 8
    ram_watch: bool = False

    @property
    def mode(self) -> Literal["none", "free", "exclusive", "ollama"]:
        return "ollama" if self.gpu.startswith("ollama:") else self.gpu  # type: ignore[return-value]

    @property
    def models(self) -> tuple[str, ...]:
        return tuple(self.gpu[len("ollama:"):].split(",")) if self.mode == "ollama" else ()

    @property
    def quiet(self) -> bool:
        return self.mode != "none"


@dataclass(frozen=True)
class Plan:
    id: str
    track: str
    purpose: str
    prepared: float
    inputs: tuple[Input, ...]
    phases: tuple[Phase, ...]
    disk_gib: float
    ram_gib: float
    checks: tuple[str, ...]


@dataclass(frozen=True)
class Check:
    label: str
    ok: bool
    note: str = ""


def _num(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _validate_gpu(gpu: object) -> None:
    if gpu in ("none", "free", "exclusive"):
        return
    if isinstance(gpu, str) and gpu.startswith("ollama:"):
        names = gpu[len("ollama:"):].split(",")
        if all(n and n == n.strip() and not any(c.isspace() for c in n) for n in names):
            return
    raise PlanError("bad_gpu", repr(gpu))


def validate(plan: Plan) -> None:
    """Raise PlanError (with .code) when the plan breaks a rule."""
    if not isinstance(plan.id, str) or not re.fullmatch(ID_RE, plan.id):
        raise PlanError("bad_id")
    if plan.track not in TRACKS:
        raise PlanError("bad_track")
    if not 1 <= len(plan.phases) <= MAX_PHASES:
        raise PlanError("no_phases")
    if not (_num(plan.prepared) and _num(plan.disk_gib) and _num(plan.ram_gib)
            and plan.disk_gib >= 0 and plan.ram_gib >= 0):
        raise PlanError("bad_number", "plan")
    for ph in plan.phases:
        _validate_gpu(ph.gpu)
        if not (_num(ph.est_min) and _num(ph.vram_gib) and _num(ph.checkpoint_every_min)
                and ph.est_min > 0 and ph.vram_gib >= 0 and ph.checkpoint_every_min >= 0):
            raise PlanError("bad_number", ph.name)
        if isinstance(ph.threads, bool) or not isinstance(ph.threads, int) or ph.threads < 1:
            raise PlanError("bad_number", ph.name)
        if not ph.cmd or not all(isinstance(c, str) for c in ph.cmd) or not _absolute(ph.cmd[0]):
            raise PlanError("bad_cmd", ph.name)
        if ph.mode == "free" and ph.vram_gib >= EXCLUSIVE_GIB:
            raise PlanError("needs_exclusive", ph.name)
    gpu_at = [i for i, ph in enumerate(plan.phases) if ph.mode != "none"]
    if gpu_at and any(plan.phases[i].mode == "none" for i in range(gpu_at[0], gpu_at[-1])):
        raise PlanError("cpu_between_gpu")
    if not plan.checks:
        raise PlanError("no_checks")


def _absolute(path: str) -> bool:
    return bool(re.match(r"^([A-Za-z]:[\\/]|/)", path))


def _req(table: dict, key: str, kind: type | tuple, where: str = "plan"):
    v = table.get(key)
    if not isinstance(v, kind) or (isinstance(v, bool) and bool not in _kinds(kind)):
        raise PlanError("bad_plan", f"{where}.{key}")
    return v


def _kinds(kind: type | tuple) -> tuple:
    return kind if isinstance(kind, tuple) else (kind,)


def _strings(values: object, where: str) -> tuple[str, ...]:
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise PlanError("bad_plan", where)
    return tuple(values)


def _from_toml(raw: dict) -> Plan:
    inputs_raw = raw.get("inputs", [])
    if not isinstance(inputs_raw, list):
        raise PlanError("bad_plan", "inputs")
    inputs = []
    for item in inputs_raw:
        if not isinstance(item, dict):
            raise PlanError("bad_plan", "inputs")
        sha = _req(item, "sha256", str, "inputs")
        if not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise PlanError("bad_plan", "inputs.sha256")
        inputs.append(Input(_req(item, "path", str, "inputs"), sha))
    phases_raw = raw.get("phases", [])
    if not isinstance(phases_raw, list):
        raise PlanError("bad_plan", "phases")
    phases = []
    for item in phases_raw:
        if not isinstance(item, dict):
            raise PlanError("bad_plan", "phases")
        cwd = item.get("cwd")
        if cwd is not None and not isinstance(cwd, str):
            raise PlanError("bad_plan", "phases.cwd")
        phases.append(Phase(
            name=_req(item, "name", str, "phases"), gpu=_req(item, "gpu", str, "phases"),
            est_min=_req(item, "est_min", (int, float), "phases"),
            vram_gib=_req(item, "vram_gib", (int, float), "phases"),
            cmd=_strings(item.get("cmd"), "phases.cmd"), cwd=cwd,
            checkpoint_every_min=item.get("checkpoint_every_min", 0.0),
            threads=item.get("threads", 8), ram_watch=item.get("ram_watch", False)))
        if not isinstance(phases[-1].ram_watch, bool):
            raise PlanError("bad_plan", "phases.ram_watch")
    return Plan(
        id=_req(raw, "id", str), track=_req(raw, "track", str), purpose=_req(raw, "purpose", str),
        prepared=_req(raw, "prepared", (int, float)), inputs=tuple(inputs), phases=tuple(phases),
        disk_gib=_req(raw, "disk_gib", (int, float)), ram_gib=_req(raw, "ram_gib", (int, float)),
        checks=_strings(raw.get("checks"), "checks"))


def _floats(plan: Plan) -> Plan:
    from dataclasses import replace
    return replace(
        plan, prepared=_f(plan.prepared), disk_gib=_f(plan.disk_gib), ram_gib=_f(plan.ram_gib),
        phases=tuple(replace(ph, est_min=_f(ph.est_min), vram_gib=_f(ph.vram_gib),
                             checkpoint_every_min=_f(ph.checkpoint_every_min)) for ph in plan.phases))


def _f(v):
    return float(v) if _num(v) else v


def load(path: Path) -> Plan:
    """Read and validate a plan file. Raises PlanError."""
    try:
        raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, OSError) as e:
        raise PlanError("bad_plan", type(e).__name__) from e
    plan = _floats(_from_toml(raw))
    validate(plan)
    return plan


def _s(text: str) -> str:
    return json.dumps(text, ensure_ascii=False).replace("\x7f", "\\u007f")


def _n(v: float) -> str:
    return repr(float(v))


def dump(plan: Plan) -> str:
    """The plan as TOML, byte-for-byte deterministic. `load` of it equals the plan."""
    out = [f"id = {_s(plan.id)}", f"track = {_s(plan.track)}", f"purpose = {_s(plan.purpose)}",
           f"prepared = {_n(plan.prepared)}", f"disk_gib = {_n(plan.disk_gib)}",
           f"ram_gib = {_n(plan.ram_gib)}",
           "checks = [" + ", ".join(_s(c) for c in plan.checks) + "]"]
    for i in plan.inputs:
        out += ["", "[[inputs]]", f"path = {_s(i.path)}", f"sha256 = {_s(i.sha256)}"]
    for ph in plan.phases:
        out += ["", "[[phases]]", f"name = {_s(ph.name)}", f"gpu = {_s(ph.gpu)}",
                f"est_min = {_n(ph.est_min)}", f"vram_gib = {_n(ph.vram_gib)}",
                "cmd = [" + ", ".join(_s(c) for c in ph.cmd) + "]"]
        if ph.cwd is not None:
            out.append(f"cwd = {_s(ph.cwd)}")
        out += [f"checkpoint_every_min = {_n(ph.checkpoint_every_min)}", f"threads = {ph.threads}",
                f"ram_watch = {'true' if ph.ram_watch else 'false'}"]
    return "\n".join(out) + "\n"


def digest(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def quiet_min(plan: Plan) -> float:
    """Minutes the guild is quiet: every GPU phase plus the restore after the last one."""
    gpu = [ph for ph in plan.phases if ph.quiet]
    if not gpu:
        return 0.0
    return sum(ph.est_min for ph in gpu) + RESTORE_MIN[gpu[-1].mode]


def _mode_words(ph: Phase) -> str:
    if ph.mode == "none":
        return "CPU only, guild back"
    if ph.mode == "free":
        return "GPU free, no chat model"
    if ph.mode == "exclusive":
        return "GPU to itself, Ollama closed"
    if ph.models == (LIVE_MODEL,):
        return "live model on Ollama"
    return f"{', '.join(ph.models)} on Ollama"


def _g(v: float) -> str:
    return f"{v:g}"


def preview(plan: Plan, checks: Sequence[Check], waits: Sequence[str], *,
            local: Callable[[float], datetime]) -> str:
    head = f"GPU run {plan.id} ({TRACK_TITLES[plan.track]})"
    stamp = "prepared " + local(plan.prepared).strftime("%m-%d %H:%M")
    lines = [head + stamp.rjust(max(_WIDTH - len(head), len(stamp) + 2)), f"Why: {plan.purpose}"]
    names = max(len(ph.name) for ph in plan.phases)
    words = max(len(_mode_words(ph)) for ph in plan.phases)
    mins = max(len(_g(ph.est_min)) for ph in plan.phases)
    for n, ph in enumerate(plan.phases, 1):
        vram = f"{_g(ph.vram_gib):>4} GB" if ph.mode != "none" else f"{'-':>4}"
        lines.append(f"  {n} {ph.name:<{names}}  {_mode_words(ph):<{words}}  "
                     f"{_g(ph.est_min):>{mins}} min  {vram}")
    verdicts = " | ".join(
        f"{c.label} ok" if c.ok else f"{c.label} FAIL" + (f" ({c.note})" if c.note else "")
        for c in checks)
    lines += [
        f"Guild quiet: about {math.ceil(quiet_min(plan))} min "
        "(everyone stays online; nobody speaks in WoW or Discord)",
        f"Waits meanwhile: {'; '.join(waits) if waits else 'none'}",
        f"Checks now: {verdicts}",
        *_CLOSING]
    return "\n".join(lines)
