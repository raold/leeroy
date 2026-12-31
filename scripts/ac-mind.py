"""Windows mind lifecycle helper for ac-server.sh; never selects Python by name alone.

`stop` asks the mind for its own shutdown first, through its control endpoint, as the
console's Stop does. It is forced at once when the endpoint is off, does not answer or
refuses, and after console.control.GRACEFUL_S when the mind has not ended by then; the line
it prints says which. Captured process handles and creation times prevent PID reuse from
targeting another process. An unidentified held lock always requires manual intervention.

The identity rules and the actions live in leeroy_mind.lifecycle, which the guild
console uses too; this script is their command line.

`models` names the mind's models Ollama still has loaded. It only asks, and unloads nothing.
"""
import argparse
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mind"))

try:
    from leeroy_mind.lifecycle import (  # this checkout's own module
        OwnershipError, Outcome, Process, WindowsProcesses, canonical, family, launch_problem,
        matches, mind_action, mind_base_python, run_action, spawn_mind)
except Exception as exc:  # main() reports it in one line, as it reports every other failure
    _UNLOADED = exc
else:
    _UNLOADED = None

__all__ = ["OwnershipError", "Outcome", "Process", "WindowsProcesses", "canonical", "family",
           "launch_problem", "matches", "mind_action", "run_action", "spawn_mind", "still_loaded",
           "stop_mind", "main"]


def stop_mind(root, data, python, base_python, *, processes, locked, link, **clock):
    """The console's stop: prints its message and returns its exit code. The endpoint is asked once."""
    from leeroy_mind.console.control import MindHandle
    outcome = MindHandle(root, data, python=python, base_python=base_python, processes=processes,
                         locked=locked, link=link, tries=1, **clock).act("stop")
    print(f"    {outcome.message}")
    return outcome.code


def still_loaded(data, admin=None):
    """One line on the mind's models that Ollama lists as loaded, None when it lists none."""
    from leeroy_mind.config import load_config
    from leeroy_mind.console.gpuview import LocalAdmin
    from leeroy_mind.llm.client import LLMError
    from leeroy_mind.nightly.gpu import norm
    cfg = load_config(data / "mind.toml")
    models = cfg.models
    own = {norm(m) for m in (models.live, models.live_fallback, models.reflection, models.embedding)}
    try:
        rows = asyncio.run((admin or LocalAdmin)(cfg.ollama.url, timeout=3).loaded())
    except LLMError:
        return "mind: Ollama did not answer; whether a model is still loaded is unknown"
    found = [f"{m['name']} ({m['size_vram'] / 1e9:.1f} GB on the GPU)"
             for m in rows if norm(m["name"]) in own]
    return f"mind: still loaded in Ollama: {', '.join(found)}" if found else None


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("start", "stop", "status", "models"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    if _UNLOADED is not None:
        print(f"mind: {type(_UNLOADED).__name__}; no unverified process was stopped",
              file=sys.stderr)
        return 1
    if os.name != "nt":
        parser.error("mind process control is supported only on Windows")
    root, data = args.root.resolve(), args.data_dir.resolve()
    python = root / "mind" / ".venv" / "Scripts" / "python.exe"
    if canonical(sys.executable) != canonical(python):
        print("mind: helper must use this checkout's mind venv", file=sys.stderr)
        return 1
    sys.path.insert(0, str(root / "mind"))
    try:
        if args.action == "models":
            if (line := still_loaded(data)) is not None:
                print(line)
            return 0
        from leeroy_mind.app import instance_lock_held
        if args.action == "stop":
            try:
                from leeroy_mind.console.mindlink import MindLink
                return stop_mind(root, data, python, mind_base_python(root), link=MindLink(data),
                                 processes=WindowsProcesses(), locked=instance_lock_held)
            except OwnershipError:
                raise  # a refusal: force would refuse it too
            except Exception as exc:  # the console's files are edited in place: a stop must work without them
                print(f"mind: {type(exc).__name__}; no clean stop, forcing it", file=sys.stderr)
        return run_action(args.action, root, data, python, mind_base_python(root),
                          processes=WindowsProcesses(), locked=instance_lock_held)
    except OwnershipError as exc:
        print(f"mind: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        # CIM failures can include whole command lines. Never print their raw payload.
        print(f"mind: {type(exc).__name__}; no unverified process was stopped", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
