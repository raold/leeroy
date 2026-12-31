"""`realm sc-stim`: the Stonecore gate's in-world stimuli (Task 9, task9-stim-design.md and the PM's rulings of
2026-12-23) on a stopped dojo realm with mod-leeroy off, through the shared runner (stim.py), judged from their lines
(stonecore.stimulus_gates).

The native stimulus (modules/mod-dojo/src/Runtime/DojoStonecoreStimulus.cpp, `dojo sc`) runs three boots. The first:
S3's quick kill of each boss, S1's and S2's wipes at Corborus and Slabhide, S8's wipe in Azil's phase 2, S7's soft-lock
guard, S9's evade of Azil's as the fixture leaves her fight alive, then the first restart-prep, which leaves the fixture
saved between Corborus's intro and his death. The second: S4's first restart into that instance, then the second prep,
between Slabhide's intro and her death. The third: S4's second restart, then S6's teleporters, the fixture and three
playerbots, last for the cleanup its party brings. The restart reads its point from the instance it loads. S5 is no
stimulus: it is the sets' clear at level 83.

Each boot reads the live realm twice, 5 min apart (Q1); between stimuli the live realm is read again and fg_game's
now() runs through each (Q2, Q4): either stops the run, named, the stimulus it caught void.

A creature a stimulus loads runs its JustRespawned, hence its Reset, at its first Update. Corborus and Slabhide are the
instance's summons, and Creature::Update skips that call for a temporary summon, so no late Reset undoes their intros,
her landing or their return after a wipe: SUMMON_SKIP pins that skip. Ozruk and Azil are rows: BossAI::_Reset returns
at once for a dead or engaged boss, and BOSS_RESET pins that opening (as Throne of the Tides' stimuli do); Azil's own
Reset tail still runs past it, which the native's settle and its cause-named azil_reset_after_start answer. The
stimuli also replay their area triggers through the receive loop and teleport the fixture near with its answer kept,
as Temple of the Jade Serpent's do."""

import re
import time  # noqa: F401  (stim's clock, patched through this module as the other stimuli's are)
from dataclasses import replace

from . import mysql, offline, presence, raids, stonecore, world  # noqa: F401  (stim's modules, patched the same way)
from .found_run import OVERLAY
from .stim import PREPARED, CorePin, Dungeon
from .stim import run as run_dungeon
from .stim import stimuli_of
from .tjs_stim import NEAR_TELEPORT as TJS_NEAR_TELEPORT
from .tott_stim import RECEIVE_LOOP as TOTT_RECEIVE_LOOP

# Creature::Update at core 020e207d (Creature.cpp:709-720): a temporary summon's first Update skips JustRespawned.
SUMMON_SKIP = CorePin(path="src/server/game/Entities/Creature/Creature.cpp",
                      start="if (IsAIEnabled && TriggerJustRespawned && getDeathState() != DeathState::Dead)",
                      end="switch (m_deathState)",
                      sha256="f1fbeced54fd4599c06e342d56143bc3340eb6a39c302d54f4c7654d7ed2b576",
                      why="the intros, Slabhide's landing and the returns after a wipe the stimuli start on the "
                          "instance's summons, which a late first Reset must leave alone")
# BossAI::_Reset at core 020e207d (ScriptedCreature.cpp:648-654): a dead or engaged boss is left alone.
BOSS_RESET = CorePin(path="src/server/game/AI/ScriptedAI/ScriptedCreature.cpp",
                     start="void BossAI::_Reset()",
                     end="me->SetCombatPulseDelay(0);",
                     sha256="30ba2b83cdd56d0d9dc9183dea84b15c0cf05517acbe9e41eb622262d4d3d60d",
                     why="the pulls the stimuli start on Ozruk and Azil on freshly loaded grids, which a boss's late "
                         "first Reset must leave alone")
RECEIVE_LOOP = replace(TOTT_RECEIVE_LOOP, why="the replay of its in-world calls in DojoStonecoreStimulus.cpp")
NEAR_TELEPORT = replace(TJS_NEAR_TELEPORT, why="NearTo in DojoStonecoreStimulus.cpp, a player's NearTeleportTo with "
                                              "its answer kept")
CORE_PINS = (RECEIVE_LOOP, NEAR_TELEPORT, BOSS_RESET, SUMMON_SKIP)

FIRST_BOOT = (tuple(("quickkill", boss) for boss in stonecore.BOSSES)
              + (("wipe", "corborus"), ("wipe", "slabhide"), ("azil-wipe", None), ("softlock", None),
                 ("azil-evade", None), ("restart-prep", "corborus")))
SECOND_BOOT = (("restart", PREPARED), ("restart-prep", "slabhide"))
THIRD_BOOT = (("restart", PREPARED), ("teleport", None))
SESSIONS = ("first", "corborus-restart", "slabhide-restart")  # each boot's directory for its native logs
STIMULUS_DEADLINE_S = 480  # the native's own deadline, cleanup, the far teleport home
DEADLINES = ((("softlock", None), 720), (("azil-wipe", None), 600))  # S7's whole clear; S8's phase 2, wipe, respawn
SLUGS = ("stonecore", "stonecore-creatures")
PRESENCE_GAP_S = 300  # Q1: each boot reads the live realm twice, 5 min apart

DUNGEON = Dungeon(key="sc", label="Stonecore", sessions=(FIRST_BOOT, SECOND_BOOT, THIRD_BOOT), session_names=SESSIONS,
                  gates=stonecore.STIM_GATES, judge=stonecore.stimulus_gates, instance=stonecore.INSTANCE,
                  scope="S1-S4 and S6-S9: G8, G9, G11, C2b, C5b, C7, C9-S9 and C9-S8; S9's line and S8's evades are "
                        "printed after the gates too; G10 comes from S5's clear at level 83 in the sets",
                  overlay=OVERLAY, deadline_s=STIMULUS_DEADLINE_S, core_pins=CORE_PINS, deadlines=DEADLINES,
                  slugs=SLUGS, presence_gap_s=PRESENCE_GAP_S, live_guards=True,
                  hits=tuple(sorted(stonecore.HIT_SPELLS)))

# C9's lines: the name, its stimulus, the one field shown (or None: the line), what it should say and who reads that.
READINGS = (("S9", "azil-evade", None, "evades=1 fixture_alive=1", "C9-S9 reads these two"),
            ("S8", "azil-wipe", "evades", "evades=0", "C9-S8 reads it"))


def readings(report):
    """S9's line and S8's evades as they were written, or that there is none, each beside what it should say: a gate
    names no value of a line that it can't read, and none reads the rest of S9's."""
    stimuli, out = stimuli_of(report.get("stimuli", [])), []
    for name, stimulus, field, expected, reader in READINGS:
        lines = [line for line in stimuli.get(stimulus, []) if f"{stonecore.STIM_TAG} " in line]
        if field:
            lines = [" ".join(re.findall(rf"\b{field}=\S*", line)) or f"no {field}" for line in lines]
        out.append(f"{name}: {'; '.join(lines) or 'no line'} (expected {expected}; {reader})")
    return out


def run(layout, log=print):
    return run_dungeon(layout, DUNGEON, log)
