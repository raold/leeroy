"""Bounded raid-lead actions, with receipts before any remote side effect.

The wiring ticks this listener and forwards Resurrect as well as RaidListener
events. Member has no alive/instance fields: known deaths remain excluded until
resurrection evidence; the game-side job checks actual ownership and castability.
"""

import asyncio
from dataclasses import asdict
import math
from uuid import uuid4

from leeroy_mind.logs import log as log_event
from leeroy_mind.wow import BOSS_NAMES, boss_name, faction_known, is_raid_fight

from .boss_calls import BOSS_CALLS, call_for, parse_dc_status
from .lines import member_name, public_text, template
from .loot import _get, _once, _put
from .protocol import BotDo
from .raids import CATALOG
from .roles import role_of


ACTION_TIMEOUT_S = 5.0
MAX_EVENT_AGE_S = 60.0


class CallGap:
    def __init__(self, clock, *, min_gap_s=20.0):
        if not math.isfinite(min_gap_s) or min_gap_s < 0:
            raise ValueError("invalid call gap")
        self.clock, self.min_gap_s = clock, min_gap_s
        self._last = None

    def ok(self, now) -> bool:
        return math.isfinite(now) and (self._last is None or now - self._last >= self.min_gap_s)

    def mark(self, now):
        if not math.isfinite(now):
            raise ValueError("invalid call time")
        self._last = now if self._last is None else max(now, self._last)


class RaidCalls:
    def __init__(self, ports, *, gap: CallGap, pre_call=None, lust_held=None):
        self.ports, self.gap = ports, gap
        self.pre_call, self.lust_held = pre_call, lust_held
        self._run = None
        self._epoch = 0
        self._lock = asyncio.Lock()
        self._go_due = None
        self._ready_revision = 0
        self._dead = {}
        self._resurrected = {}
        self._pull = None
        self._ended = {}
        self._killed = set()
        self._last_pre = None
        self.briefs = False  # [raidlead] briefs (raidlead.service.attach): the playbooks' pre-pull brief

    def _save(self):
        with self.ports.conn:
            _put(self.ports.conn, self._prefix + "state", {
                "pull": self._pull, "ended": self._ended, "killed": sorted(self._killed),
                "dead": {str(g): ts for g, ts in self._dead.items()},
                "resurrected": {str(g): ts for g, ts in self._resurrected.items()}, "last_pre": self._last_pre})

    def _speaker(self):
        """Who calls it: the run's lead, or the member he names to lead later in a raid he drives
        (raidlead, through the ports' speaking_lead); his own lead_guid means nobody does."""
        speaking = getattr(self.ports, "speaking_lead", None)
        guid = speaking(self._run) if speaking is not None else None
        return guid if guid is not None else self._run.plan.lead_guid

    def _valid(self, epoch, *, instance=True):
        run = self._run
        if (run is None or epoch != self._epoch
                or self._speaker() == self.ports.human_guid or self._human != self.ports.human_guid
                or bool(self.ports.human_online()) == bool(run.plan.offline)
                or run.session._closing or asdict(run.plan) != self._plan
                or asdict(run.session.plan) != self._plan):
            return False
        row = self.ports.conn.execute("SELECT ended FROM guild_raid WHERE raid_id=?", (self._raid_id,)).fetchone()
        ctx = run.session.ctx
        if (row is None or row[0] is not None or ctx.raid_id != self._raid_id
                or ctx.map_id != self._map or _get(self.ports.conn, f"guild:raid:{self._raid_id}:plan") != self._plan):
            return False
        if instance and (type(ctx.instance_id) is not int or not 0 < ctx.instance_id <= 0xFFFFFFFF
                         or ctx.instance_id != self._instance
                         or _get(self.ports.conn, f"guild:raid:{self._raid_id}:instance") != ctx.instance_id):
            return False
        return self._eligible(self._speaker(), living=False) and self._eligible(run.plan.tank_guid, living=False)

    def _eligible(self, guid, *, living=True):
        member = self.ports.cast().get(guid)
        return (guid in self._members and guid != self.ports.human_guid and member is not None
                and member.online and member.map == self._map and member.level >= 80
                and guid not in self.ports.away() and self.ports.persona(guid) is not None
                and (not living or guid not in self._dead))

    def _fresh(self, ts):
        return (type(ts) is int and ts > 0 and self._run.session.started - 5 <= ts / 1000
                and -5 <= self.ports.clock.now() - ts / 1000 <= MAX_EVENT_AGE_S)

    async def _say(self, text, epoch, *, key, urgent=False, pre_pull=False):
        if not self._valid(epoch):
            return False
        now = self.ports.clock.now()
        if not urgent and not self.gap.ok(now):
            return False
        if not _once(self.ports.conn, self._prefix + "line:" + key):
            return False
        # Reserve the shared gap before awaiting another listener's potential say.
        self.gap.mark(now)
        # pre_pull: said before the pull by construction, never fenced by native (talk/fight.py)
        said = await self.ports.say(self._speaker(), "raid", public_text(self.ports, text),
                                    **({"pre_pull": True} if pre_pull else {}))
        return said is True and self._valid(epoch)

    async def _action(self, guids, action, param, epoch, *, key, target=0):
        guids = tuple(guids)
        if (not guids or not self._valid(epoch) or not all(self._eligible(g) for g in guids)
                or target and (target not in self._members or not self._eligible(target, living=False))):
            return False
        receipt = self._prefix + "action:" + key
        if not _once(self.ports.conn, receipt):
            return False  # Includes cancelled, timed-out and otherwise uncertain earlier sends.
        command = BotDo(uuid4().hex, guids, action, param, target)
        issued = self.ports.clock.now()
        try:
            async with asyncio.timeout(ACTION_TIMEOUT_S):
                ack = await self.ports.send(command)
                if (not self._valid(epoch) or ack is None or ack.id != command.id or ack.ok is not True
                        or not all(self._eligible(g) for g in guids)):
                    return False
                result = await self.ports.wait_job(command.id, ACTION_TIMEOUT_S)
        except Exception:
            return False
        if (not self._valid(epoch) or not all(self._eligible(g) for g in guids)
                or target and not self._eligible(target, living=False) or result is None
                or result.id != command.id or result.kind != "bot_do" or result.state != "done"
                or result.skipped or len(result.guids) != len(guids) or set(result.guids) != set(guids)
                or type(result.ts) is not int or not issued - 5 <= result.ts / 1000 <= self.ports.clock.now() + 5):
            return False
        with self.ports.conn:
            _put(self.ports.conn, receipt, {"done": True})
        return True

    async def on_start(self, run):
        # A repeated start of the same raid never resets its attempted-action/death evidence.
        if self._run is not None and self._raid_id == run.session.raid_id:
            return
        self._epoch += 1
        self._run, self._human = run, self.ports.human_guid
        self._raid_id, self._plan = run.session.raid_id, asdict(run.plan)
        self._map = CATALOG[run.plan.raid_key].map_id
        self._instance = run.session.ctx.instance_id
        self._members = frozenset(run.plan.members)
        self._prefix = f"guild:calls:{self._raid_id}:"
        self._go_due = None
        state = _get(self.ports.conn, self._prefix + "state") or {}
        self._dead = {int(g): ts for g, ts in state.get("dead", {}).items()}
        self._resurrected = {int(g): ts for g, ts in state.get("resurrected", {}).items()}
        self._killed = set(state.get("killed", ()))
        self._pull, self._ended, self._last_pre = state.get("pull"), state.get("ended", {}), state.get("last_pre")
        self._roles = {}
        for guid in self._members:
            member, persona = self.ports.cast().get(guid), self.ports.persona(guid)
            if member is not None and persona is not None:
                self._roles[guid] = role_of(member.class_, member.spec_tab, persona.play.raid_role)
        epoch = self._epoch
        async with self._lock:
            if not self._valid(epoch):
                return
            tank = await self._action((run.plan.tank_guid,), "co", "+mark rti", epoch, key="mark-tank")
            damage = tuple(g for g in sorted(self._members) if self._roles.get(g) == "damage" and self._eligible(g))
            marks = await self._action(damage, "rti", "skull", epoch, key="mark-damage") if damage else False
            if tank and marks:
                await self._say(template("marks"), epoch, key="marks", pre_pull=True)
            warlock = self._caster(9)
            if warlock is not None and await self._action((warlock,), "nc", "+ss tank", epoch, key="soulstone"):
                await self._say(template("ss_on", name=member_name(self.ports, run.plan.tank_guid)), epoch,
                                key="soulstone", pre_pull=True)

    def _caster(self, cls, *, participants=None):
        for guid in sorted(self._members):
            if (self._eligible(guid) and self.ports.cast()[guid].class_ == cls
                    and (participants is None or guid in participants)):
                return guid
        return None

    async def on_ready(self, run):
        epoch = self._epoch
        if run is not self._run or not self._valid(epoch):
            return
        async with self._lock:
            revision = self._ready_revision
            attempt = _get(self.ports.conn, f"guild:raid:{self._raid_id}:ready-attempt") or 0
            if (await self._say(template("pull_countdown", seconds=5), epoch, key=f"countdown:{attempt}",
                                urgent=True, pre_pull=True)
                    and revision == self._ready_revision):
                self._go_due = (self.ports.clock.now() + 5, epoch, attempt)

    def cancel_ready(self, run):
        if run is self._run:
            self._ready_revision += 1
            self._go_due = None
            if hasattr(self.ports, "invalidate_run"):
                self.ports.invalidate_run(run)

    async def tick(self):
        if self._lock.locked() or self._go_due is None:
            return
        async with self._lock:
            due, epoch, attempt = self._go_due
            now = self.ports.clock.now()
            if now < due and self._valid(epoch):
                return
            self._go_due = None
            if due <= now <= due + 5 and self._pull is None:
                await self._say(template("pull_go"), epoch, key=f"go:{attempt}", urgent=True, pre_pull=True)

    async def on_go(self, run):
        if run is self._run:
            await self.tick()

    async def on_dc_status(self, ev):
        epoch = self._epoch
        if (not self._valid(epoch) or ev.tank_guid != self._run.plan.tank_guid or not self._fresh(ev.ts)
                or self._pull is not None):
            return
        state = parse_dc_status(ev.payload)
        if state is None or state.state not in {"resting", "idle"} or not state.next_entry or not state.next_name.strip():
            return
        plan = self._run.plan
        # the instance difficulty (25 is 1, heroic adds 2): a heroic run gets its heroic call
        name, call = call_for(self._map, state.next_name, int(plan.size == 25) + 2 * int(plan.heroic))
        brief = None
        async with self._lock:
            if not self._valid(epoch) or not self._fresh(ev.ts) or name == self._last_pre or self._pull is not None:
                return
            # Drop crowded plans rather than queueing a stale plan for a later boss.
            self._last_pre = name
            self._save()
            text = call.pre
            indexes = [boss for (map_id, boss), known in BOSS_NAMES.items()
                       if map_id == self._map and known == name]
            if self.briefs and len(indexes) == 1:
                brief = self._brief(indexes[0], name)
            if self.pre_call is not None and len(indexes) == 1:
                replacement = self.pre_call(self._map, indexes[0])
                if replacement:
                    text, brief = replacement, None
            key = f"pre:{state.next_entry}:{ev.ts}"
            if brief is None:
                await self._say(text, epoch, key=key, pre_pull=True)
                return
            if not self._reserve(epoch, key=key):
                return
        await self._say_brief(*brief, epoch)

    def _brief(self, boss_id, name) -> tuple[str, tuple[str, ...]] | None:
        """The raid playbooks' brief for the next boss ([raidlead] briefs; raidlead.callouts
        .boss_brief): its context id and its lines, cleaned as every public call is; None for the
        standing call."""
        from leeroy_mind.raidlead.briefs import LINE_BYTES, playbook_role
        from leeroy_mind.raidlead.callouts import BossContext, boss_brief
        plan, cast = self._run.plan, self.ports.cast()
        roles = tuple(sorted(playbook_role(role, cast[g].class_, cast[g].spec_tab)
                             for g, role in self._roles.items() if g in cast))
        context = BossContext(self._map, boss_id, name, plan.size, plan.heroic, roles)
        text = boss_brief(context)
        lines = tuple(public_text(self.ports, line) for line in (text or "").split("\n"))
        if not text or any(not line or len(line.encode("utf-8")) > LINE_BYTES for line in lines):
            return None
        return context.context_id, lines

    def _reserve(self, epoch, *, key) -> bool:
        """_say's checks for a call of several lines: the gap and its once-only receipt, once."""
        now = self.ports.clock.now()
        if not self._valid(epoch) or not self.gap.ok(now) or not _once(self.ports.conn, self._prefix + "line:" + key):
            return False
        self.gap.mark(now)
        return True

    async def _say_brief(self, context_id, lines, epoch):
        """The brief's lines word for word, outside the lock so an engage is never held up behind
        them; each goes out only while the run is valid and no pull has begun."""
        def still():
            return self._valid(epoch) and self._pull is None
        said = 0
        for line in lines:
            if not still() or not await self.ports.say(self._speaker(), "raid", line, before_transport=still,
                                                       pre_pull=True):
                break
            said += 1
        log_event("raidlead_brief", context=context_id, lines=said, via="prepull",
                  outcome="said" if said == len(lines) else "cut" if said else "dropped")

    async def on_boss(self, ev):
        epoch = self._epoch
        if (not self._valid(epoch) or not self._fresh(ev.ts) or ev.map != self._map
                or ev.instance_id != self._run.session.ctx.instance_id
                or type(ev.boss_id) is not int or not 0 <= ev.boss_id <= 1024
                or not is_raid_fight(ev.map, ev.boss_id) or self._run.plan.tank_guid not in ev.members
                or not set(ev.members) <= self._members | {self._human}
                or ev.state not in {"engaged", "killed", "wiped"}):
            return
        async with self._lock:
            if not self._valid(epoch) or not self._fresh(ev.ts):
                return
            boss = str(ev.boss_id)
            if ev.state != "engaged":
                if self._pull is None or self._pull["boss"] != ev.boss_id or ev.ts < self._pull["ts"]:
                    return
                self._ended[boss] = ev.ts
                if ev.state == "killed":
                    self._killed.add(ev.boss_id)
                self._pull = None
                self._save()
                return
            if self._pull is not None or ev.boss_id in self._killed or ev.ts <= self._ended.get(boss, 0):
                return
            self._pull = {"boss": ev.boss_id, "ts": ev.ts, "members": sorted(set(ev.members))}
            self._go_due = None
            self._save()
            call = BOSS_CALLS.get((ev.map, ev.boss_id), call_for(ev.map, boss_name(ev.map, ev.boss_id, ev.boss_name))[1])
            held = self.lust_held is not None and self.lust_held(ev.map, ev.boss_id)
            if call.lust and not held:
                await self._lust_locked(epoch, self._pull)

    async def lust(self, run):
        """Shared once-per-pull path for engage and a validated delayed call."""
        epoch, pull = self._epoch, self._pull
        if run is not self._run or pull is None or not self._valid(epoch):
            return False
        async with self._lock:
            return await self._lust_locked(epoch, pull)

    async def _lust_locked(self, epoch, pull):
        if pull is not self._pull or pull is None or not self._valid(epoch):
            return False
        shaman = self._caster(7, participants=pull["members"])
        if shaman is None:
            return False
        faction = faction_known(self.ports.cast()[shaman].race)
        key = f"pull:{pull['boss']}:{pull['ts']}:lust"
        if (not faction or not await self._action((shaman,), "cast",
                "bloodlust" if faction == "horde" else "heroism", epoch, key=key)
                or pull is not self._pull or not self._valid(epoch)):
            return False
        await self._say(template("lust_now"), epoch, key=key, urgent=True)
        return pull is self._pull and self._valid(epoch)

    async def on_death(self, ev):
        epoch = self._epoch
        if (not self._valid(epoch) or not self._fresh(ev.ts) or ev.map != self._map
                or ev.guid not in self._members or ev.ts <= self._resurrected.get(ev.guid, 0)):
            return
        # Record immediately, even when another hook is waiting for a job.
        self._dead[ev.guid] = max(ev.ts, self._dead.get(ev.guid, 0))
        self._save()
        async with self._lock:
            if (not self._valid(epoch) or not self._fresh(ev.ts) or ev.guid not in self._dead
                    or self._pull is None or ev.ts < self._pull["ts"]
                    or ev.guid not in self._pull["members"]
                    or (ev.guid != self._run.plan.tank_guid and self._roles.get(ev.guid) not in {"tank", "healer"})):
                return
            druid = self._caster(11, participants=self._pull["members"])
            key = f"pull:{self._pull['boss']}:{self._pull['ts']}:brez"
            if druid is not None and await self._action((druid,), "cast", "rebirth", epoch, key=key, target=ev.guid):
                await self._say(template("brez", name=member_name(self.ports, ev.guid)), epoch, key=key, urgent=True)

    async def on_resurrect(self, ev):
        if (self._valid(self._epoch) and self._fresh(ev.ts) and self._eligible(ev.guid, living=False)):
            # Keep evidence even if its death has not arrived yet. Replayed death
            # packets must not undo a newer resurrection after listener recovery.
            self._resurrected[ev.guid] = max(ev.ts, self._resurrected.get(ev.guid, 0))
            if self._dead.get(ev.guid, 0) <= self._resurrected[ev.guid]:
                self._dead.pop(ev.guid, None)
            self._save()

    def invalidate(self, run):
        if run is not self._run:
            return
        self._epoch += 1
        self._go_due = None
        self._run = None
        self._pull = None
        self._dead.clear()
        self._resurrected.clear()

    async def on_end(self, outcome, *, run=None):
        if run is not None and self._run is not None and run is not self._run:
            return
        self.invalidate(self._run)
