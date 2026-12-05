"""What to fix first: the stored pulls' harm joined against the raid playbooks, ranked.

Read-only arithmetic, no model: deaths (``tg_death``), recorded hits by avoidable
mechanics (``tg_member`` damage taken), proved check failures (``tg_failure``) and,
when the caller read them, the native responder's activations
(``mechanic_response`` log lines) are joined to the playbook mechanic whose spell
ids name them (``leeroy_mind.raidplay``). Each item says why it is not handled:

- ``unnamed``: no mechanic of the boss names the spell;
- ``stock_claims``: the playbook says stock playerbots handles it (``playerbots``
  or ``partial`` without a responder rule), yet it kills or hits;
- ``rule_fires``: the native responder has a rule for it, yet hits continue;
- ``unhandled``: a mechanic names it and says nothing handles it;
- ``threat_tank``: the boss's melee killing blows, tank swaps, non-tanks holding
  the boss, melee in front, tanks dying out of healer range (an add's melee
  kill goes to its mechanic, any other creature's to its own ``unnamed`` item,
  by ``tg_death.source``, the killer's creature entry);
- ``throughput``: enrage timers, raid-wide damage spikes, healers out of mana;
- ``shared``: a proved failure of a check several mechanics share that matches
  none of them alone (it stays on its check, with ``candidates``; when they all
  have one class the item takes that class instead).

Items rank by recurring deaths, ``deaths x pulls`` (the pulls it showed in): a
fix is worth the deaths it would prevent in later pulls, and a killer seen in
many pulls will likely kill again, while one pull's deaths may be the cascade of
a wipe already lost. Ties go to deaths, then pulls, then members touched, then
hits and failure counts. No weight is fitted. The owner is left out of
every count. Only complete killed or wiped pulls of his raids and offline raids
are read. Trivial pulls (``score.trivial_reason``: deathless kills, no score, no
farm status) are still read here for their hits and failures; the report and
each item count them. Bases stay as ``hurt`` labels them: a killing
blow is best-effort attribution, a hit is a recorded damage request, a responder
activation is a command issued, not an arrival.
"""

from collections import Counter, defaultdict
import time
from pathlib import Path

from leeroy_mind import raidplay
from leeroy_mind.raidplay import DIFFICULTIES
from leeroy_mind.wow import boss_name, is_raid_fight

from .hurt import EVIDENCE as HURT_EVIDENCE, SpellNames, _int, _taken
from .score import owner_guid, trivial_reason

KINDS = ("his", "offline")
TOP = 10
MAX_PULLS = 500
MELEE_SPELLS = frozenset({0, 6603})  # untagged or melee killing blows; 6603 is Auto Attack
CLASSES = {
    "unnamed": "no mechanic names the spell",
    "stock_claims": "stock playerbots claims it, yet it kills or hits",
    "rule_fires": "the responder has a rule for it, yet hits continue",
    "unhandled": "a mechanic names it and nothing handles it",
    "threat_tank": "threat and tanking",
    "throughput": "throughput: enrage, damage spikes, healer mana",
    "shared": "a failed check several mechanics share, the failure naming none of them",
}
# Mechanic kinds whose recorded hits a body could have avoided (soak and stack hits are meant).
AVOIDABLE = frozenset({"avoid_ground", "move_out_cone", "run_out_debuff", "los", "spread", "kite", "face_away"})
THROUGHPUT_KINDS = frozenset({"enrage_timer", "raid_cooldowns"})
THREAT_KINDS = frozenset({"tank_swap_at_stacks"})
THREAT_FAILURES = frozenset({"behind", "aggro", "tank_range"})
EVIDENCE = {
    "deaths": HURT_EVIDENCE["deaths"],
    "hits": "recorded hits by an avoidable mechanic's spells (requested damage, best-effort attribution), "
            "not proof a member stood in it",
    "failures": HURT_EVIDENCE["mechanics"],
    "responder": "completed responder activations from native logs, assigned to a pull only when the whole "
                 "logged second lies in exactly one stored pull of that instance; lower bounds",
    "trivial": "trivial pulls (a kill with no death, under 10 s or with at least 99% of the boss damage his) have "
               "no score; their hits and failures still count here and each item says how many of its pulls were "
               "trivial",
    "like": "an unnamed spell sharing its name with a mechanic of the boss (like): perhaps an id the playbook "
            "lacks, perhaps another caster's spell; never merged into that mechanic's counts",
}


def classify(mechanic) -> str:
    """Why a playbook mechanic that still hurts is not handled."""
    if mechanic.kind in THROUGHPUT_KINDS:
        return "throughput"
    if mechanic.kind in THREAT_KINDS:
        return "threat_tank"
    if mechanic.responder_roles():
        return "rule_fires"
    return "stock_claims" if mechanic.handled_by in ("playerbots", "partial") else "unhandled"


class _Boss:
    """One boss's playbook lookups: spell id to mechanic, names to mechanics, checks to mechanics,
    the boss's own creatures and its adds' creatures to their mechanic."""

    def __init__(self, boss, spells: SpellNames):
        self.boss, self.spells = boss, spells
        self.by_id, self.by_name, self.by_check, self.by_add = defaultdict(list), {}, {}, {}
        self.creatures = frozenset(boss.creatures) if boss else frozenset()
        for m in boss.mechanics if boss else ():
            for spell in sorted(m.all_ids()):
                self.by_id[spell].append(m)
            for entry in m.adds:
                self.by_add.setdefault(entry, m)
            for name in {m.name, *(spells.name(i) for i in m.all_ids())}:
                if name:
                    self.by_name.setdefault(name.casefold(), m)
        for c in boss.checks if boss else ():
            mapped = tuple(m for m in boss.mechanics if m.check == c.id)
            if not mapped:
                continue
            for key in (*c.names, *(("spread",) if c.kind == "spread" else ())):
                self.by_check.setdefault((c.kind, key), (c, mapped))
            if len(mapped) == 1:  # an adds check names its creatures; shared, it says not whose
                for entry in c.entries:
                    self.by_add.setdefault(entry, mapped[0])

    def _names(self, mechanic):
        return {n.casefold() for n in (mechanic.name, *(self.spells.name(i) for i in mechanic.all_ids())) if n}

    def failure(self, kind, key):
        """(check, the mechanics a proved failure belongs to) or None. A check several mechanics
        share is resolved by the failure itself, never by playbook order: the mechanics the check
        exempts drop out (Lana'thel's spread check exempts Pact of the Darkfallen), then the one
        named like the failure's key (Burning Bile, not Paralytic Toxin), then, for a spread
        failure, a spread mechanic. More than one left means the failure stays on its check."""
        found = self.by_check.get((kind, key))
        if found is None:
            return None
        check, mapped = found
        exempt = {n.casefold() for n in check.exempt}
        for keep in (lambda m: not self._names(m) & exempt,
                     lambda m: key.casefold() in self._names(m),
                     lambda m: kind == "spread" and m.kind == "spread"):
            if len(mapped) > 1:
                mapped = tuple(m for m in mapped if keep(m)) or mapped
        return check, mapped

    def mechanic(self, spell, difficulty):
        """The mechanic whose spell ids name this spell, or None. When several do (Grobbulus's
        Poison is both the cloud the tank kites and the pool the responder leaves), the one it
        lands as at this difficulty wins, then one the responder answers, then an avoidable
        kind, then playbook order."""
        found = self.by_id.get(spell, ())
        return min(found, key=lambda m: (spell not in m.hit_ids(difficulty), not m.responder_roles(),
                                         m.kind not in AVOIDABLE), default=None)

    def like(self, name):
        """A mechanic sharing the spell's name (its own name or one of its ids' names), or None."""
        return self.by_name.get(name.casefold()) if name else None


def _item(key, cls, *, boss_key, title, mechanic=None):
    return dict(key=key, cls=cls, map=boss_key[0], boss_id=boss_key[1], boss=boss_name(*boss_key), title=title,
                mechanic=mechanic.id if mechanic else None, kind=mechanic.kind if mechanic else None,
                handled_by=mechanic.handled_by if mechanic else None, deaths=0, members_dead=set(),
                tank_deaths=0, hits=0, members_hit=set(), failures=Counter(), pulls=set(), wipes=set(), trivial=set(),
                contexts=set(), spells=set(), like=None, candidates=[], activations=None, moved=None)


def _pulls(conn, kinds, since_ms, owner):
    marks = ",".join("?" * len(kinds))
    rows, trivial, read = [], {}, 0
    for row in conn.execute(
            "SELECT id, context, map, boss_id, boss_entry, difficulty, instance_id, outcome, start_ms, end_ms, kind, complete "
            f"FROM tg_pull WHERE kind IN ({marks}) AND start_ms>=? ORDER BY start_ms DESC, id DESC",
            (*kinds, since_ms or 0)):
        if (not row["complete"] or row["outcome"] not in ("killed", "wiped") or row["difficulty"] not in DIFFICULTIES
                or not is_raid_fight(row["map"], row["boss_id"])):
            continue
        if read >= MAX_PULLS:
            break
        read += 1
        damage = dict(conn.execute("SELECT guid, damage_boss FROM tg_member WHERE pull=?", (row["id"],)).fetchall())
        deaths = conn.execute("SELECT count(*) FROM tg_death WHERE pull=?", (row["id"],)).fetchone()[0]
        reason = trivial_reason(row["outcome"], deaths, (row["end_ms"] - row["start_ms"]) / 1000, damage, owner)
        if reason:
            trivial[row["id"]] = reason
        rows.append(row)
    return rows, trivial, read >= MAX_PULLS


def fixes_report(conn, *, since_ms: int | None = None, kinds=KINDS, spells: SpellNames | None = None,
                 responses: dict | None = None, top: int = TOP) -> dict:
    """The top ``top`` things to fix. ``responses`` maps (context, mechanic id) to
    (activations, bots moved) from ``responder_counts``; None when the logs were not read."""
    spells = spells or SpellNames()
    kinds = tuple(k for k in KINDS if k in set(kinds))
    owner = owner_guid(conn)
    pulls, trivial, capped = _pulls(conn, kinds, since_ms, owner) if kinds else ([], {}, False)
    playbooks = raidplay.load()
    bosses, items = {}, {}

    def boss_of(key):
        if key not in bosses:
            bosses[key] = _Boss(playbooks.boss(*key), spells)
        return bosses[key]

    def get(key, cls, boss_key, title, mechanic=None):
        if key not in items:
            items[key] = _item(key, cls, boss_key=boss_key, title=title, mechanic=mechanic)
        return items[key]

    def mechanic_item(boss_key, mechanic):
        return get(("mechanic", mechanic.id), classify(mechanic), boss_key, mechanic.name, mechanic)

    def threat(boss_key):
        return get(("threat_tank",) + boss_key, "threat_tank", boss_key, "Threat and tanking")

    def melee(row, boss_key, book, creature):
        """A melee killing blow by its killer: the boss (threat and tanking), an add of a mechanic
        (that mechanic), or any other creature (its own item)."""
        if creature and (creature in book.creatures or creature == row["boss_entry"]):
            return threat(boss_key)
        if creature in book.by_add:
            return mechanic_item(boss_key, book.by_add[creature])
        title = f"Melee by creature {creature}" if creature else "Melee or untagged, no creature"
        return get(("melee",) + boss_key + (creature,), "unnamed", boss_key, title)

    def unnamed(boss_key, book, spell):
        name = spells.name(spell)
        label = name or f"spell {spell}"
        item = get(("unnamed",) + boss_key + (label.casefold(),), "unnamed", boss_key, label)
        like = book.like(name)
        item["like"] = like.id if like else None
        return item, like

    def touch(item, row):
        item["pulls"].add(row["id"])
        item["contexts"].add(row["context"])
        if row["outcome"] == "wiped":
            item["wipes"].add(row["id"])
        if row["id"] in trivial:
            item["trivial"].add(row["id"])

    by_id = {row["id"]: row for row in pulls}
    for row in pulls:
        boss_key, level = (row["map"], row["boss_id"]), DIFFICULTIES[row["difficulty"]]
        book = boss_of(boss_key)
        roles = {}
        for m in conn.execute("SELECT guid, role, detail FROM tg_member WHERE pull=?", (row["id"],)):
            roles[m["guid"]] = m["role"]
            if m["guid"] == owner:
                continue
            for spell, _, hits in _taken(m["detail"]):
                # An unnamed spell's hits count only when a same-named mechanic says it is avoidable.
                named = book.mechanic(spell, level)
                mechanic = named or book.like(spells.name(spell))
                if mechanic is None or mechanic.kind not in AVOIDABLE or not hits:
                    continue
                item = mechanic_item(boss_key, named) if named is not None else unnamed(boss_key, book, spell)[0]
                item["hits"] += hits
                item["members_hit"].add(m["guid"])
                item["spells"].add(spell)
                touch(item, row)
        for d in conn.execute("SELECT guid, spell, source FROM tg_death WHERE pull=?", (row["id"],)):
            if d["guid"] == owner:
                continue
            spell = d["spell"] if _int(d["spell"]) else 0
            if spell in MELEE_SPELLS:
                item = melee(row, boss_key, book, d["source"] if _int(d["source"]) else 0)
            elif (mechanic := book.mechanic(spell, level)) is not None:
                item = mechanic_item(boss_key, mechanic)
            else:
                item, _ = unnamed(boss_key, book, spell)
            item["deaths"] += 1
            item["members_dead"].add(d["guid"])
            item["tank_deaths"] += roles.get(d["guid"]) == "tank"
            item["spells"].add(spell)
            touch(item, row)
        for f in conn.execute("SELECT guid, kind, key, count FROM tg_failure WHERE pull=? AND count>0", (row["id"],)):
            if f["guid"] == owner:
                continue
            if f["kind"] in THREAT_FAILURES:
                item = threat(boss_key)
            elif f["kind"] == "healer_oom":
                item = get(("throughput",) + boss_key, "throughput", boss_key, "Healers out of mana")
            elif (found := book.failure(f["kind"], f["key"])) is not None:
                check, mapped = found
                if len(mapped) == 1:
                    item = mechanic_item(boss_key, mapped[0])
                else:  # still shared: kept on its check, with every mechanic it could be
                    classes = {classify(m) for m in mapped}
                    item = get(("check", check.id, f["key"]), classes.pop() if len(classes) == 1 else "shared",
                               boss_key, f"{f['key']} ({check.id})")
                    item["candidates"] = [m.id for m in mapped]
            else:
                continue
            item["failures"][f["kind"]] += f["count"]
            if f["guid"]:
                item["members_hit"].add(f["guid"])
            touch(item, row)
    if responses is not None:
        for item in items.values():
            if item["cls"] == "rule_fires":  # only a mechanic the responder answers has activations
                counts = [responses.get((ctx, item["mechanic"]), (0, 0)) for ctx in item["contexts"]]
                item["activations"] = sum(c[0] for c in counts)
                item["moved"] = sum(c[1] for c in counts)
    ranked = sorted(items.values(), key=lambda i: (
        -i["deaths"] * len(i["pulls"]), -i["deaths"], -len(i["pulls"]), -len(i["members_dead"] | i["members_hit"]),
        -i["hits"], -sum(i["failures"].values()), str(i["key"])))
    result = dict(
        items=[_public(i, rank, by_id) for rank, i in enumerate(ranked[:top], 1)],
        candidates=len(ranked), pulls=len(pulls), kinds=list(kinds), since_ms=since_ms,
        trivial_pulls=len(trivial), trivial=dict(sorted(Counter(trivial.values()).items())),
        responder="read" if responses is not None else "not_read", classes=dict(CLASSES),
        spell_names=spells.source, evidence=dict(EVIDENCE), truncated=["pulls"] if capped else [],
        data_gaps=_gaps(ranked))
    return result


def _public(item, rank, pulls):
    order = sorted(item["contexts"])
    return dict(rank=rank, weight=item["deaths"] * len(item["pulls"]), cls=item["cls"],
                cls_words=CLASSES[item["cls"]], title=item["title"],
                boss=item["boss"], map=item["map"], boss_id=item["boss_id"], mechanic=item["mechanic"],
                kind=item["kind"], handled_by=item["handled_by"], deaths=item["deaths"],
                members_dead=len(item["members_dead"]), tank_deaths=item["tank_deaths"], hits=item["hits"],
                members_hit=len(item["members_hit"]), failures=dict(sorted(item["failures"].items())),
                pulls=len(item["pulls"]), wipes=len(item["wipes"]), trivial_pulls=len(item["trivial"]), contexts=order,
                by_kind=dict(sorted(Counter(pulls[p]["kind"] for p in item["pulls"]).items())),
                spells=sorted(item["spells"]), like=item["like"], candidates=item["candidates"],
                activations=item["activations"], moved=item["moved"])


def _gaps(items):
    """Data changes the items point at, for a person to check against the scripts and Spell.dbc:
    unnamed spells sharing a mechanic's name (a missing id, or another caster's spell), and
    mechanics stock is said to handle that recorded deaths."""
    return dict(
        missing_hit_ids=[dict(like=i["like"], title=i["title"], spells=sorted(i["spells"]), deaths=i["deaths"],
                              hits=i["hits"], contexts=sorted(i["contexts"]))
                         for i in items if i["like"]],
        stock_with_deaths=[dict(mechanic=i["mechanic"], deaths=i["deaths"], members=len(i["members_dead"]))
                           for i in items if i["handled_by"] == "playerbots" and i["deaths"]])


def responder_counts(conn, native_dir: Path, data: Path, *, kinds=KINDS, since_ms=None, seconds=120.0,
                     byte_limit=4 * 1024 ** 3, event_limit=500_000, tz=None) -> tuple[dict, dict]:
    """(context, mechanic id) -> (activations, bots moved) from the retained native logs, and the
    logs' coverage. An activation counts for a pull only when its whole logged second lies inside
    exactly one stored pull of that map and instance and the mechanic is in that boss's playbook
    at the pull's difficulty (the debrief's rule); everything else stays unassigned."""
    from .debrief_logs import read_logs
    stored = conn.execute("SELECT context, map, boss_id, difficulty, instance_id, start_ms, end_ms, kind FROM tg_pull "
                          "WHERE start_ms>=?", (since_ms or 0,)).fetchall()
    wanted = [p for p in stored if p["kind"] in kinds]
    if not wanted:
        return {}, {"files": 0, "issues": {}, "complete": False}
    logs = read_logs(native_dir, data, min(p["start_ms"] for p in wanted) / 1000, max(p["end_ms"] for p in wanted) / 1000,
                     deadline=time.monotonic() + seconds, tz=tz, byte_limit=byte_limit, event_limit=event_limit)
    by_instance = defaultdict(list)
    for p in stored:
        by_instance[p["map"], p["instance_id"]].append(p)
    counts, unassigned = defaultdict(lambda: [0, 0]), 0
    for event in logs["events"]:
        if event["event"] != "mechanic_response":
            continue
        lo, hi = event["at"] * 1000, (event["at"] + 1) * 1000
        touching = [p for p in by_instance[event["map"], event["instance"]] if p["start_ms"] < hi and p["end_ms"] >= lo]
        if len(touching) != 1 or not touching[0]["start_ms"] <= lo or not hi <= touching[0]["end_ms"]:
            unassigned += 1
            continue
        p = touching[0]
        book = raidplay.playbook_for(p["map"], p["boss_id"], p["difficulty"])
        if p["kind"] not in kinds or book is None or event["id"] not in {m.id for m in book.mechanics}:
            unassigned += 1
            continue
        entry = counts[p["context"], event["id"]]
        entry[0] += 1
        entry[1] += event["members"]
    coverage = dict(logs["coverage"], unassigned=unassigned,
                    assigned=sum(c[0] for c in counts.values()))
    return {k: tuple(v) for k, v in counts.items()}, coverage
