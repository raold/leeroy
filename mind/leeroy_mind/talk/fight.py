"""Quiet fights: `[talk] fight_silence` (default on; owner ruling 2026-12-19: "it never really worked
or was needed to have voice callouts during raid. id rather the bots just know what to do and not
talk during a fight").

While his group is in a boss fight (RaidState.fighting: his raid in COMBAT, or a boss of any
instance, a dungeon's too, engaged and not yet killed or wiped, from native's boss events as they
arrive, 20 minutes at most), nothing the mind sends goes to his group: party, raid or raid
warning, typed or moved into a voice room, and nothing is spoken in the raid voice rooms. Every
source reaches the game or the voice service through Pipeline._blocked, so its one check covers
them all: the raid lead's callouts, orders, acks and refusals, guild life's calls, the training
voice lead's urgent callouts, banter, openers and reactions. Such a line ends `fight_silence`
before it is composed, or between its fragments.

An answer he is owed (owed.owes_him) is never ended by it, whatever path it takes: it waits
(Pipeline._fight_waits, _fight_hold) before it is composed, between its fragments and at the send
lock, until the fight and the raid rules' wipe silence and debrief after it let it go, then is
said, its deadline moved on by the wait, HOLD_MAX_S in all at most. That covers the raid lead's
answers to his questions too (the plan, a boss brief's answer, an order it asks him to say again:
raidlead/service.py marks them owed). His raid orders and addon pastes are not owed (talk/owed.py),
so their acks end like the rest; the order itself is still carried out.

Trash: the mind sees no combat outside boss fights; the bridge does, at the send. Native's
quiet_in_combat (talk/README.md) refuses a line while its speaker or he is in combat. With
fight_silence on, the group callouts and urgent turns combat_quiet leaves unmarked carry that mark
too (native_quiet), but for the loot master's and DKP officer's lines (window_exempt: the auction
runs on its own clock across trash pulls), post-fight lines (a kill or wipe reaction's
fight_end_ms) and pre-pull lines (TurnMeta.pre_pull: the ready check, the countdown and its go,
boss briefs, marks, the soulstone and the pre-pull call, marked where they are said; a bot's
combat flag sticks in dungeons, and those calls are not tried again). Answers he is owed are never
marked: a native refusal is final.

Pre-pull lines and post-fight lines (kill cheer, gz, wipe debrief) are said outside the fight and
stay. Whispers, say/yell and Discord are untouched.
Logs: `say_held_fight` (an answer held, and how long) and `say_dropped_fight` (a line ended);
ids, kinds and codes, never a text."""
import logging

from leeroy_mind.talk.turns import TurnKind
from leeroy_mind.voice.rooms import RAID_ROOMS

log = logging.getLogger("leeroy_mind.talk")

FIGHT_SILENCE = "fight_silence"  # the drop reason of a line the fight ended
GROUP = frozenset({"party", "raid", "raid_warning"})
ROOMS = frozenset(f"voice:{room}" for room in RAID_ROOMS)
NATIVE_KINDS = frozenset({TurnKind.CALLOUT, TurnKind.URGENT})
HOLD_POLL_S = 1.0
HOLD_MAX_S = 25 * 60.0  # past RaidState's MAX_FIGHT_S and a wipe silence: a held answer never waits forever


def on(cfg) -> bool:
    return getattr(cfg.talk, "fight_silence", False) is True


def group_place(channel: str) -> bool:
    """A place his group hears: party, raid, raid warning or a raid voice room."""
    return channel in GROUP or channel in ROOMS


def group_line(turn, meta) -> bool:
    """The turn is for his group: its channel, or the one it was typed on before Comms moved it
    into a voice room (TurnMeta.typed_on)."""
    typed = meta.typed_on[0] if meta.typed_on else ""
    return group_place(turn.channel) or typed in GROUP


def silenced(pipe, turn, meta, now: float) -> bool:
    """The switch is on, the line is for his group and his group is in a boss fight."""
    return on(pipe.cfg) and group_line(turn, meta) and pipe.raid.fighting(now)


def native_quiet(cfg, turn, meta, native: bool) -> bool:
    """fight_silence's part of a Say's quiet_in_combat (Pipeline._deliver): a group callout or
    urgent turn, never the loot master's lines, a post-fight or pre-pull line or an answer he is
    owed, and only with a native that has the fence (without it, the boss-fight check above still
    holds)."""
    return (on(cfg) and native and turn.channel in GROUP and turn.kind in NATIVE_KINDS
            and not (meta.window_exempt or meta.fight_end_ms or meta.pre_pull or meta.owed_answer))


def logged_drop(turn, meta, *, layer: str) -> None:
    """One line for a group line the fight ended: `layer` encounter (the mind's boss fight) or
    combat (native's refusal at the send)."""
    log.info("say_dropped_fight: guid=%d kind=%s channel=%s source=%s layer=%s", turn.speaker,
             turn.kind, turn.channel, meta.why or "-", layer)


def logged_hold(turn, meta, waited: float) -> None:
    log.info("say_held_fight: guid=%d kind=%s channel=%s source=%s waited_s=%d", turn.speaker,
             turn.kind, turn.channel, meta.why or "-", int(waited))
