"""The night makes one schedule for each pair, using only named places and activities."""
from collections import Counter
from datetime import date, datetime, time, timedelta
import json
import zlib
from itertools import combinations
from zoneinfo import ZoneInfo

from leeroy_mind.culture import wowcal
from leeroy_mind.nightly.llm import ReflectionError, check_schema, system_prompt
from leeroy_mind.nightly.store import set_run_plan
from leeroy_mind.realm.calendar_time import TIMEZONE
from leeroy_mind.server.state import roster_ties, tie_kind
from leeroy_mind.tuning.edits import load, member_edits

PAIRINGS = {"city": ("city",), "inn": ("inn",), "fishing": ("fish",),
            "gathering": ("herb", "ore"), "camp": ("camp",), "duel_practice": ("duel",),
            "holiday": ("holiday",), "offline": (), "questing": ("camp",)}
HOLIDAYS = {"brewfest_durotar": "brewfest", "org_bonfire": "midsummer"}
SLOTS = tuple(range(8, 26, 2))
AWAY_MAX = 20  # members away at once; the planner fills no slot beyond it, and the run defers past it
MIN_LEFT = 3600  # a slot with less than this left is not worth planning


def boundary(night, hour):
    day = date.fromisoformat(night) + timedelta(days=1 + hour // 24)
    return datetime.combine(day, time(hour % 24), ZoneInfo(TIMEZONE)).timestamp()


def window(night):
    return boundary(night, 8), boundary(night, 26)


def slots_for(conn, night, now=None):
    """The night's slots; with `now`, only those that still have MIN_LEFT seconds to run."""
    start, end = window(night)
    # An earlier raid on this calendar day can still be going when the first slot opens.
    cutoff = conn.execute("SELECT min(at) FROM realm_calendar WHERE kind='raid' AND state='posted' "
                          "AND at>=? AND at<?", (boundary(night, 0), end)).fetchone()[0]
    limit = end if cutoff is None else cutoff
    return {f"{h % 24:02}": (a, b) for h in SLOTS
            if (a := boundary(night, h)) < (b := boundary(night, h+2)) <= limit
            and (now is None or b - max(a, now) >= MIN_LEFT)}


def away_load(conn, night):
    """Members already planned away (anything but offline) at each slot start."""
    return Counter({r[0]: r[1] for r in conn.execute(
        "SELECT starts,count(*) FROM day_plan WHERE night=? AND activity!='offline' GROUP BY starts", (night,))})


def holidays(store, now):
    values = {k: store.get_meta(k) for k in wowcal.META_KEYS}
    active = wowcal.load_active(values.get(wowcal.ACTIVE_KEY))
    names = [e.name.casefold() for e, on in wowcal.from_meta(values, now=now, ahead_days=0)
             if on and e.entry in active]
    return {p for p, key in HOLIDAYS.items() if any(key in name for name in names)}


def choices(places, *, holiday, paired):
    result = {}
    for activity, kinds in PAIRINGS.items():
        if activity == "duel_practice" and not paired:
            continue
        available = [p.name for kind in kinds for p in places.by_kind(kind)]
        if activity == "offline":
            available = ["none"]
        if activity == "holiday":
            available = [p for p in available if holiday and p in holiday]
        if available:
            result[activity] = available
    return result


def schema(options, slots):
    slots = tuple(slots)
    def enum(values):
        return {"type": "string", "enum": list(values)}
    block = {"slot": enum(slots), "activity": enum(options),
             "place": enum(sorted({p for places in options.values() for p in places}))}
    return {"title": "day_plans", "type": "object", "additionalProperties": False, "required": ["blocks"],
            "properties": {"blocks": {"type": "array", "minItems": min(2, len(slots)), "maxItems": min(4, len(slots)),
                "items": {"type": "object", "additionalProperties": False,
                          "properties": block, "required": list(block)}}}}


def completed_units(ctx):
    return ctx.store.conn.execute("SELECT count(*) FROM night_step WHERE night=? AND stage='day_plans'",
                                  (ctx.night,)).fetchone()[0]


def unit_key(ctx, night, guid):
    """The night_step unit of a member: plain for the run's own night, prefixed when it plans another's."""
    return str(guid) if night == ctx.night else f"{night}:{guid}"


def target_night(ctx):
    """The night whose day this run plans: its own, or tonight's when its own day is already over.

    An interrupted night resumes in a later window (the scheduler runs the oldest unfinished night),
    so the night after it never gets a run of its own. The resumed run plans that night's day instead."""
    if len(slots_for(ctx.store.conn, ctx.night, ctx.clock.now())) >= 2:
        return ctx.night
    from leeroy_mind.nightly.scheduler import tonight
    return max(ctx.night, tonight(ctx.clock.local(), ctx.settings))


def remaining_schedule(ctx, *, exclude=()):
    """Choose unfinished, reciprocal cohorts before either reserving or spending model time."""
    conn = ctx.store.conn
    night = target_night(ctx)
    slots = slots_for(conn, night, ctx.clock.now())
    if len(slots) < 2:
        return slots, [], {}
    planned = {r[0] for r in conn.execute("SELECT DISTINCT member FROM day_plan WHERE night=?", (night,))}
    finished = {r[0] for r in conn.execute("SELECT unit FROM night_step WHERE night=? AND stage='day_plans'",
                                          (ctx.night,))}
    available = {g for g in ctx.members() if g not in planned and unit_key(ctx, night, g) not in finished and g not in exclude}
    if not available:
        return slots, [], {}
    overlays = load(conn, ctx.clock.now())
    edits = {g: member_edits(overlays, g) for g in available}
    graph = roster_ties(conn, available)
    ranked = []
    for a, b in combinations(sorted(available), 2):
        ties = {graph.get((a, b)), graph.get((b, a))}
        if ties & {"rival", "feud"}:
            continue
        positive = bool(ties & {"friend", "crush"})
        preferred = b in edits[a].partners or a in edits[b].partners
        ranked.append((not positive, not preferred, a, b))
    cohorts = []
    for _, _, a, b in sorted(ranked):
        if a in available and b in available:
            cohorts.append((a, b))
            available.difference_update((a, b))
    cohorts.extend((g,) for g in sorted(available))
    if sum(map(len, cohorts)) > AWAY_MAX:  # more members than a slot holds: the night picks where the list starts
        turn = zlib.crc32(night.encode()) % len(cohorts)
        cohorts = cohorts[turn:] + cohorts[:turn]
    return slots, cohorts, edits


def preferences(persona, edits):
    return {"outside_raids": persona.game.outside_raids, "motivation": persona.game.motivation,
            "skill": edits.skill or persona.play.skill, "role": persona.play.raid_role,
            "activities": edits.activities, "rooms": dict(edits.rooms), "channels": dict(edits.channels)}


async def stage_day_plans(ctx, places, *, enabled=lambda: True):
    if not ctx.settings.day_plans or not enabled():
        return
    night = target_night(ctx)
    slots, cohorts, edits = remaining_schedule(ctx)
    # The reservation belongs to the run's own night; a pass for tonight's day spends none of it.
    limit = ctx.plan["units"].get("day_plans", 0) if ctx.plan and night == ctx.night else None
    # Older saved plans only recorded completed units. New reservations debit the actual
    # requests (including reasoner's correction) before the model, even across a resume.
    used = ctx.plan.get("day_calls")
    if used is None:
        used = completed_units(ctx) if limit is not None else 0

    class PairChanged(Exception):
        pass

    def validate_pair():
        if len(members) == 2:
            a, b = members
            if {tie_kind(ctx.store.conn, a, b), tie_kind(ctx.store.conn, b, a)} & {"rival", "feud"}:
                raise PairChanged

    def reserve_call():
        nonlocal used
        validate_pair()
        if not enabled() or limit is not None and used >= limit:
            raise ReflectionError("day_plan_admission_closed", fatal=False)
        if limit is not None:
            used += 1
            ctx.plan["day_calls"] = used
            set_run_plan(ctx.store, ctx.night, ctx.plan)

    if not cohorts:
        return
    active = holidays(ctx.store, ctx.clock.now())
    system = system_prompt("day_plans", "Choose different slots for tomorrow's WoW day: no fewer than min_blocks, no more than max_blocks. "
        "Choose only listed activity/place pairs. Build one shared schedule for these members.",
        ctx.settings.data_dir, human=ctx.ident)
    attempted = set()
    while cohorts:
        if not enabled() or limit is not None and used >= limit:
            return
        members = cohorts.pop(0)
        unit = unit_key(ctx, night, members[0])
        options = choices(places, holiday=active, paired=len(members) == 2)
        away = away_load(ctx.store.conn, night)
        room = {k: v for k, v in slots.items() if away[v[0]] + len(members) <= AWAY_MAX}
        if not room:  # every slot is full: nobody more could be away then, so the model is not asked
            attempted.update(members)
            ctx.skip("day_plans", unit)
            continue
        layout = schema(options, room)
        question = json.dumps({"members": [preferences(ctx.persona(g), edits[g]) for g in members],
                               "pairings": options, "start_hours": list(room),
                               "min_blocks": min(2, len(room)), "max_blocks": min(4, len(room))})
        try:
            answer = await ctx.reasoner.json(system, question, layout, before_call=reserve_call)
            check_schema(layout, answer)
            blocks = answer["blocks"]
            if len({b["slot"] for b in blocks}) != len(blocks):
                raise ValueError("duplicate_day_slot")
            if any(b["place"] not in options[b["activity"]] for b in blocks):
                raise ValueError("invalid_day_pairing")
            validate_pair()
        except PairChanged:
            slots, cohorts, edits = remaining_schedule(ctx, exclude=attempted)
            continue
        except (ValueError, ReflectionError) as exc:
            if isinstance(exc, ReflectionError) and exc.fatal:
                raise
            ctx.fail("day_plans", unit, exc)
            attempted.update(members)
            continue

        if not enabled():
            return

        def write(store):
            validate_pair()
            current = slots_for(store.conn, night, ctx.clock.now())
            away = away_load(store.conn, night)
            if any(b["slot"] not in current for b in blocks) or any(
                    b["activity"] != "offline" and away[current[b["slot"]][0]] + len(members) > AWAY_MAX
                    for b in blocks):
                return
            for b in blocks:
                for member in members:
                    companions = [g for g in members if g != member] if b["activity"] != "offline" else []
                    store.conn.execute("INSERT INTO day_plan(night,member,starts,ends,activity,place,"
                        "partners,status) VALUES(?,?,?,?,?,?,?,'planned')", (night, member,
                        *current[b["slot"]], b["activity"], None if b["place"] == "none" else b["place"],
                        json.dumps(companions)))
        try:
            with ctx.store.transaction():
                validate_pair()
                ctx.commit("day_plans", unit, write)
        except PairChanged:
            slots, cohorts, edits = remaining_schedule(ctx, exclude=attempted)
            continue
        attempted.update(members)


def attach(runner, settings, places):
    """The nightly reload owns registration. Previously captured callbacks also see the switch."""
    stage = None

    def configure(on):
        nonlocal stage
        if on == (stage is not None):
            return
        if not on:
            runner.stages = tuple(s for s in runner.stages if s.fn is not stage)
            stage = None
            return

        def current(ctx):
            return stage is run and ctx.settings.day_plans

        async def run(ctx):
            if current(ctx):
                await stage_day_plans(ctx, places(), enabled=lambda: current(ctx))

        stage = run
        # Early, before the long reflect stage: an owner login pauses that one for a day, and a plan
        # written after its day has begun is born expired.
        runner.add_stage("day_plans", run, after="tier0", model="reflection", wants_gpu=current)

    configure(settings.day_plans)
    return configure
