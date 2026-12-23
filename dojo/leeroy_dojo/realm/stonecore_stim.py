"""The Stonecore's stimuli (Task 9, task9-stim-design.md and the PM's rulings of 2026-12-23): the core spans its native
stimulus relies on, each pinned by its digest and refused at prepare when the dojo core no longer holds it.

A creature a stimulus loads runs its JustRespawned, hence its Reset, at its first Update. Corborus and Slabhide are the
instance's summons, and Creature::Update skips that call for a temporary summon, so no late Reset undoes their intros,
her landing or their return after a wipe: SUMMON_SKIP pins that skip. Ozruk and Azil are rows: BossAI::_Reset returns
at once for a dead or engaged boss, and BOSS_RESET pins that opening (as Throne of the Tides' stimuli do); Azil's own
Reset tail still runs past it, which the native's settle and its cause-named azil_reset_after_start answer. The
stimuli also replay their area triggers through the receive loop and teleport the fixture near with its answer kept,
as Temple of the Jade Serpent's do."""

from dataclasses import replace

from .stim import CorePin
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
