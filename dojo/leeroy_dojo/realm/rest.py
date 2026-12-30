"""How a dungeon gate's group rested between fights, as its run's record has it (PM 2026-12-25 03:08). Until then a bot
drank only below 40 % mana while the group waited for everyone to have 65 %, so a member between the two held it up.

dungeon-clear writes the values its tank had when the run began into the record's `settings`; the pause a run really
used was in `watchdog` before. The realm's config is only what was asked for: a world can be older than its file."""

from __future__ import annotations

# What every dungeon gate registers. SmartRest is on at live; the dojo stays the stricter one.
GATE = dict(restManaPct=65, restHealthPct=0, smartRest=False, pauseGraceS=60)


def measured(record: dict) -> dict:
    """The registered settings as the record has them, without those it doesn't name."""
    settings, watchdog = (part if isinstance(part := record.get(key), dict) else {} for key in ("settings", "watchdog"))
    found = {**settings, "pauseGraceS": watchdog.get("pauseGraceS")}
    return {k: found[k] for k in GATE if found.get(k) is not None}


def fault(record: dict, expected: dict) -> str | None:
    """Why the group did not rest as registered, or None. The run's result plays no part."""
    found = measured(record)
    wrong = [f"{k} {found[k]}, not {want}" if k in found else f"{k} not in the record" for k, want in expected.items()
             if type(found.get(k)) is not type(want) or found[k] != want]
    return f"its group's rest settings: {'; '.join(wrong)}" if wrong else None


def names_another(record: dict, expected: dict) -> bool:
    """Whether the record names a setting that isn't the registered one. One it doesn't name proves nothing."""
    return fault(record, {k: want for k, want in expected.items() if k in measured(record)}) is not None


def refuse_older(state: dict, expected: dict) -> str | None:
    """Why a run folder takes no new run, or None: what it holds was run under other rest settings, or nobody
    measured them."""
    began = state.get("settings")
    if began == expected:
        return None
    how = "before its runs' rest settings were measured" if began is None else f"under other rest settings ({began})"
    return f"it began {how}; start a new one (what it holds is still judged and read)"
