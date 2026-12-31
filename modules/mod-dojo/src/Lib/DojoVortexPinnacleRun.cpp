// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoVortexPinnacleRun.h"

#include "DojoTjs.h"

#include <algorithm>
#include <cmath>
#include <limits>
#include <utility>

namespace Dojo::VortexPinnacle
{
namespace
{
std::size_t Index(Boss boss) { return static_cast<std::size_t>(boss); }

uint32_t Ms32(uint64_t ms)
{
    return static_cast<uint32_t>(std::min<uint64_t>(ms, std::numeric_limits<uint32_t>::max()));
}

// A dead spawn that will come back: its saved respawn within a day, or none saved.
bool Due(TrashSpawn const& spawn) { return !spawn.dueInS || *spawn.dueInS < RespawnDueS; }

struct CastField
{
    uint32_t spell;
    MechId field;
};
constexpr std::array<CastField, 5> CastsDone = { { { EdgeVisual, MechId::ErtVisuals },
                                                   { EdgeCheck, MechId::ErtChecks },
                                                   { Breath, MechId::AltBreaths },
                                                   { BreathDamage, MechId::AltBreathDone },
                                                   { Supremacy, MechId::AsaSupremacies } } };

struct SummonField
{
    uint32_t entry;
    Boss boss;
    MechId field;
};
constexpr std::array<SummonField, 6> Summons = { { { ErtansVortex, Boss::Ertan, MechId::SummonedErtan },
                                                   { InvisibleStalker, Boss::Altairus, MechId::SummonedAltairus },
                                                   { StormTarget, Boss::Asaad, MechId::SummonedAsaad },
                                                   { UnstableField, Boss::Asaad, MechId::SummonedAsaad },
                                                   { GroundingField, Boss::Asaad, MechId::SummonedAsaad },
                                                   { SkyfallStar, Boss::Asaad, MechId::SummonedAsaad } } };

// A spell the judge names, its boss, and the field a hit counts in; Storm's Edge counts by its cast (EdgeCast).
struct HitRule
{
    uint32_t spell;
    Boss boss;
    MechId field;
};
constexpr std::array<HitRule, 5> HitRules = { { { EdgeDamage, Boss::Ertan, MechId::Count },
                                                { CycloneShield, Boss::Ertan, MechId::ErtVortexHits },
                                                { LightningBlast, Boss::Altairus, MechId::AltBlastHits },
                                                { BreathDamage, Boss::Altairus, MechId::AltBreathOthers },
                                                { Supremacy, Boss::Asaad, MechId::AsaSupremacyHits } } };

constexpr std::array<MechId, BossCount> SummonsAlive = { MechId::SummonsAlive5sErtan, MechId::SummonsAlive5sAltairus,
                                                         MechId::SummonsAlive5sAsaad };
constexpr std::array<MechId, BossCount> TrashDead = { MechId::TrashDeadErtan, MechId::TrashDeadAltairus,
                                                      MechId::TrashDeadAsaad };
constexpr std::array<MechId, BossCount> TrashDue = { MechId::TrashDueErtan, MechId::TrashDueAltairus,
                                                     MechId::TrashDueAsaad };

std::optional<Boss> BossOfEntry(uint32_t entry)
{
    switch (entry)
    {
        case ErtanEntry:
            return Boss::Ertan;
        case AltairusEntry:
            return Boss::Altairus;
        case AsaadEntry:
            return Boss::Asaad;
        default:
            return std::nullopt;
    }
}
}  // namespace

bool BossSummon(uint32_t entry)
{
    return std::any_of(Summons.begin(), Summons.end(), [entry](SummonField const& s) { return s.entry == entry; });
}

bool HitSpell(uint32_t spell)
{
    return std::any_of(HitRules.begin(), HitRules.end(), [spell](HitRule const& r) { return r.spell == spell; });
}

std::optional<std::string> Walk::Port(Teleport const& t, uint64_t ms)
{
    std::optional<Island> from;
    if (auto const known = islands.find(t.guid); known != islands.end())
        from = known->second;
    if (t.spot == Place::Other && (!t.to || t.to == from))
        return std::nullopt;
    if (auto const waiting = pending.find(t.guid); waiting != pending.end() && waiting->second.spot == t.spot)
        return std::nullopt;
    pending[t.guid] = { t.spot, t.dest, ms };
    return FormatPort({ t.guid, from, t.box, t.spot, ms });
}

std::vector<std::string> Walk::Sample(std::vector<MemberSample> const& members,
                                      std::array<bool, IslandCount> const& live, uint64_t ms)
{
    std::vector<std::string> lines;
    for (auto it = pending.begin(); it != pending.end();)
    {
        auto const member = std::find_if(members.begin(), members.end(),
                                         [&it](MemberSample const& m) { return m.guid == it->first; });
        bool const landed = member != members.end() && !member->teleporting;
        if (!landed && ms < it->second.ms + LandMs)
        {
            ++it;
            continue;
        }
        std::optional<float> dist;
        if (landed && ms <= it->second.ms + LandMs)
            dist = std::hypot(member->at.x - it->second.dest.x, member->at.y - it->second.dest.y,
                              member->at.z - it->second.dest.z);
        lines.push_back(FormatLand(it->first, it->second.spot, dist, ms));
        it = pending.erase(it);
    }
    for (MemberSample const& m : members)
    {
        if (!m.ground)
            continue;
        auto const known = islands.find(m.guid);
        if (known != islands.end() && known->second == *m.ground)
            continue;
        islands[m.guid] = *m.ground;
        lines.push_back(FormatIsland(m.guid, *m.ground, live[static_cast<std::size_t>(*m.ground)], ms));
    }
    std::map<uint32_t, Fall> now;
    for (MemberSample const& m : members)
    {
        Fall fall{ sampled, std::nullopt };  // a new member came in after the last sample
        if (auto const before = falls.find(m.guid); before != falls.end())
        {
            fall = before->second;
            falls.erase(before);
        }
        bool const falling = m.alive && !m.floor;
        if (falling && !fall.from)
            fall.from = fall.last;
        if (fall.from)
            voidMax = std::max(voidMax, ms - *fall.from);
        if (!falling)
            fall.from.reset();
        fall.last = ms;
        now[m.guid] = fall;
    }
    for (auto const& [guid, fall] : falls)  // members no longer sampled: their falls lasted until now
        if (fall.from)
            voidMax = std::max(voidMax, ms - *fall.from);
    falls = std::move(now);
    sampled = ms;
    return lines;
}

uint64_t Walk::VoidMsMax() const { return voidMax; }

Run::Run(uint32_t instance, uint64_t openMs) : instance(instance), openMs(openMs) { }

uint32_t Run::Instance() const { return instance; }

std::string Run::Opened() const { return FormatOpen(instance); }

bool Run::Closed() const { return closed; }

uint64_t Run::Since(uint64_t nowMs) const { return nowMs > openMs ? nowMs - openMs : 0; }

void Run::Count(MechId field)
{
    std::optional<Boss> const boss = KillOf(field);
    if (!closed && boss && open[Index(*boss)])
        ++counts[Index(*boss)].n[std::size_t(field)];
}

bool Run::Dead(Boss boss) const { return states[Index(boss)] == Dungeon::Encounter::Done; }

std::array<bool, IslandCount> Run::Live() const { return { true, Dead(Boss::Ertan), Dead(Boss::Altairus) }; }

bool Run::AllSafe(PullCounts const& pull)
{
    return !pull.living.empty() &&
           std::includes(pull.safe.begin(), pull.safe.end(), pull.living.begin(), pull.living.end());
}

std::string Run::ReadCurrents(World const& world)
{
    uint32_t carrying = 0;
    uint32_t same = 0;
    for (CurrentSample const& current : world.currents)
    {
        carrying += current.carrying ? 1 : 0;
        same += engagedCurrents.count(current.guid) ? 1 : 0;
    }
    // Another GUID, or missing: a new one leaves one of the engage's missing, since no more than CurrentCount are read.
    uint32_t const changed = CurrentCount - std::min(same, CurrentCount);
    std::string line = FormatCurrents(currents->pull, currents->kill, carrying, changed);
    currents.reset();
    return line;
}

void Run::End(Boss boss, Result result, World const& world, uint64_t ms, std::vector<std::string>& lines)
{
    std::size_t const i = Index(boss);
    PullCounts& pull = counts[i];
    bool const kill = result == Result::Kill;
    std::optional<FightLine> const line = pulls.End(boss, kill, ms);
    open[i] = false;
    if (!line)
        return;
    lines.push_back(FormatFight(*line));
    if (result == Result::Wipe && !pull.sampled)
        result = Result::Unknown;
    else if (result == Result::Wipe && !pull.living.empty())
        result = Result::Reset;
    EndLine end{ boss, line->pull, result, line->ms, pull.hp, std::nullopt };
    if (pull.sampled)
        end.alive = static_cast<uint32_t>(pull.living.size());
    if (pull.wiped && !kill)  // the encounter may stay on until the party, raised, has left
        end = EndLine{ boss, line->pull, Result::Wipe,
                       result == Result::Lost ? pull.wiped->ms - pull.engaged : line->ms, pull.wiped->hp, 0u };
    lines.push_back(FormatEnd(end));
    if (boss == Boss::Altairus)
    {
        currents = OwedCurrents{ line->pull, kill, ms + CurrentsMs };
        if (!pull.safe10s)
            pull.safe10s = AllSafe(pull);
    }
    if (!kill)
        return;
    for (TrashSpawn const& spawn : world.trash)
        if (spawn.group == boss && spawn.dead)
            pull.trashDead.insert(spawn.guid);
    pull.n[std::size_t(TrashDead[i])] = static_cast<uint32_t>(pull.trashDead.size());
    kills[i] = pull;
    doneMs[i] = ms;
}

std::vector<std::string> Run::Apply(std::array<uint8_t, BossCount> const& now, World const& world, uint64_t ms)
{
    std::vector<std::string> lines;
    states = now;
    for (auto const& [boss, event] : watch.Observe(now))
    {
        std::size_t const i = Index(boss);
        if (event != Dungeon::BossEvent::Engage)
        {
            End(boss, event == Dungeon::BossEvent::Kill ? Result::Kill : Result::Wipe, world, ms, lines);
            continue;
        }
        if (!pulls.Engage(boss, ms))
            continue;
        open[i] = true;
        counts[i] = PullCounts{};
        counts[i].engaged = ms;
        if (boss != Boss::Altairus)
            continue;
        if (currents)  // pulled again before the last pull's reading was due
            lines.push_back(ReadCurrents(world));
        engagedCurrents.clear();
        for (CurrentSample const& current : world.currents)
            engagedCurrents.insert(current.guid);
    }
    return lines;
}

std::vector<std::string> Run::BossStates(std::array<uint8_t, BossCount> const& now, World const& world, uint64_t nowMs)
{
    if (closed)
        return {};
    return Apply(now, world, Since(nowMs));
}

std::vector<std::string> Run::Sample(World const& world, uint64_t nowMs)
{
    if (closed)
        return {};
    uint64_t const ms = Since(nowMs);
    for (std::size_t i = 0; i < BossCount; ++i)
    {
        if (!open[i])
            continue;
        PullCounts& pull = counts[i];
        pull.sampled = true;
        pull.hp = world.bossHp[i];
        pull.living.clear();
        for (MemberSample const& m : world.members)
            if (m.alive)
                pull.living.insert(m.guid);
        if (!world.members.empty() && pull.living.empty() && !pull.wiped)
            pull.wiped = PullCounts::Wipe{ ms, pull.hp };
        if (i == Index(Boss::Altairus) && !pull.safe10s && ms >= pull.engaged + SafeAreaMs)
            pull.safe10s = AllSafe(pull);
    }
    return Read(world, ms);
}

std::vector<std::string> Run::Read(World const& world, uint64_t ms)
{
    std::vector<std::string> lines = walk.Sample(world.members, Live(), ms);
    for (std::size_t i = 0; i < BossCount; ++i)
    {
        if (!kills[i] || kills[i]->after || ms < doneMs[i] + AfterKillMs)
            continue;
        PullCounts& kill = *kills[i];
        kill.after = true;
        for (uint32_t const entry : world.summons)
            for (SummonField const& summon : Summons)
                if (summon.entry == entry && Index(summon.boss) == i)
                    ++kill.n[std::size_t(SummonsAlive[i])];
        for (uint32_t const guid : kill.trashDead)
        {
            auto const spawn = std::find_if(world.trash.begin(), world.trash.end(),
                                            [guid](TrashSpawn const& s) { return s.guid == guid; });
            if (spawn == world.trash.end() || !spawn->dead || Due(*spawn))
                ++kill.n[std::size_t(TrashDue[i])];
        }
    }
    if (currents && ms >= currents->due)
        lines.push_back(ReadCurrents(world));

    for (GaleSample const& gale : world.gales)
        galeQuiet[gale.guid] = gale.quiet;
    galeOwed.erase(std::remove_if(galeOwed.begin(), galeOwed.end(),
                                  [&](QuietOwed const& hit)
                                  {
                                      bool const inTime = ms <= hit.ms + GaleQuietMs;
                                      bool const quiet = inTime && galeQuiet[hit.gale];
                                      galeQuiets += quiet ? 1 : 0;
                                      return quiet || !inTime;
                                  }),
                   galeOwed.end());
    return lines;
}

std::vector<std::string> Run::Close(std::array<uint8_t, BossCount> const& now, World const& world, uint64_t nowMs)
{
    if (closed)
        return {};
    uint64_t const ms = Since(nowMs);
    std::vector<std::string> lines = Apply(now, world, ms);
    std::vector<std::string> const due = Read(world, ms);
    lines.insert(lines.end(), due.begin(), due.end());
    for (std::size_t i = 0; i < BossCount; ++i)
        if (open[i])
            End(static_cast<Boss>(i), Result::Lost, world, ms, lines);

    Mech mech;
    uint32_t mask = 0;
    uint32_t deadEnd = 0;
    uint32_t dueEnd = 0;
    for (std::size_t i = 0; i < BossCount; ++i)
        if (Dead(static_cast<Boss>(i)))
            mask |= 1u << i;
    for (TrashSpawn const& spawn : world.trash)
    {
        if (!Dead(spawn.group) || !spawn.dead)
            continue;
        ++deadEnd;
        dueEnd += Due(spawn) ? 1 : 0;
    }
    // One dead at its boss's done that stands again or is gone came back: due too, or a late death would hide it.
    for (std::optional<PullCounts> const& kill : kills)
        if (kill)
            for (uint32_t const guid : kill->trashDead)
                dueEnd += std::none_of(world.trash.begin(), world.trash.end(),
                                       [guid](TrashSpawn const& s) { return s.guid == guid && s.dead; }) ? 1 : 0;
    mech.Set(MechId::DoneMask, mask);
    mech.Set(MechId::GaleCasts, galeCasts);
    mech.Set(MechId::GaleHits, galeHits);
    mech.Set(MechId::GaleQuiets, galeQuiets);
    mech.Set(MechId::VoidMsMax, Ms32(walk.VoidMsMax()));
    mech.Set(MechId::TrashDeadEnd, deadEnd);
    mech.Set(MechId::TrashDueEnd, dueEnd);
    for (std::size_t id = 0; id < std::size_t(MechId::Count); ++id)
    {
        std::optional<Boss> const boss = KillOf(static_cast<MechId>(id));
        if (!boss || !kills[Index(*boss)])
            continue;
        PullCounts const& kill = *kills[Index(*boss)];
        MechId const field = static_cast<MechId>(id);
        bool const late = field == SummonsAlive[Index(*boss)] || field == TrashDue[Index(*boss)];
        if (late && !kill.after)
            continue;
        mech.Set(field, field == MechId::AltSafe10s ? uint32_t(kill.safe10s.value_or(false)) : kill.n[id]);
    }
    closed = true;
    for (std::size_t i = 0; i < BossCount; ++i)
        if (bossLoot[i])
            lines.push_back(FormatLoot(static_cast<Boss>(i), *bossLoot[i], credit[i]));
    std::vector<Entrant const*> order;
    for (auto const& [player, entrant] : entrants)
        order.push_back(&entrant);
    std::sort(order.begin(), order.end(), [](Entrant const* a, Entrant const* b) { return a->number < b->number; });
    for (Entrant const* entrant : order)
    {
        XpLine line;
        line.member = entrant->number;
        line.level = entrant->level;
        line.gained = Ms32(entrant->gained);
        line.gained5 = Ms32(static_cast<uint64_t>(std::llround(std::max(0.0, entrant->gained5))));
        line.deadKills = entrant->deadKills;
        line.payingKills = payingKills;
        lines.push_back(FormatXp(line));
    }
    lines.push_back(FormatMech(instance, mech));
    return lines;
}

std::optional<std::string> Run::Port(Teleport const& teleport, uint64_t nowMs)
{
    return closed ? std::nullopt : walk.Port(teleport, Since(nowMs));
}

std::optional<std::string> Run::Added(Boss group, uint32_t guid, uint64_t nowMs)
{
    if (closed || !Dead(group))
        return std::nullopt;
    return FormatBack(group, guid, Since(nowMs));
}

void Run::TankLoss(uint32_t damage, uint32_t maxHealth)
{
    for (std::size_t i = 0; i < BossCount; ++i)
        pulls.TankLoss(static_cast<Boss>(i), damage, maxHealth);
}

void Run::CastStarted(uint32_t spell)
{
    if (spell == BreathDamage)
        Count(MechId::AltBreathCasts);
}

void Run::CastDone(uint32_t spell)
{
    if (!closed && (spell == GaleWeak || spell == GaleStrong))
        ++galeCasts;
    for (CastField const& cast : CastsDone)
        if (cast.spell == spell)
            Count(cast.field);
}

void Run::EdgeCast(bool held) { Count(held ? MechId::ErtEdgeHeld : MechId::ErtEdgeAvoidable); }

void Run::AuraApplied(uint32_t spell, uint32_t entry)
{
    if (spell == EdgeAura && entry == ErtanEntry)
        Count(MechId::ErtAuras);
    if (spell == CallTheWind && entry == AirCurrent)
        Count(MechId::AltWinds);
}

void Run::SafeAreaOn(uint32_t member, uint64_t nowMs)
{
    PullCounts& pull = counts[Index(Boss::Altairus)];
    if (!closed && open[Index(Boss::Altairus)] && Since(nowMs) <= pull.engaged + SafeAreaMs)
        pull.safe.insert(member);
}

void Run::Summoned(uint32_t entry)
{
    for (SummonField const& summon : Summons)
        if (summon.entry == entry)
            Count(summon.field);
    if (entry == GroundingField)
        Count(MechId::AsaFields);
    if (entry == SkyfallStar)
        Count(MechId::AsaStars);
}

void Run::GaleHit(uint64_t gale, uint64_t nowMs)
{
    if (closed)
        return;
    ++galeHits;
    // A hit on a gale already quiet quiets nothing, and neither does one nobody has sampled.
    if (auto const phase = galeQuiet.find(gale); phase != galeQuiet.end() && !phase->second)
        galeOwed.push_back({ gale, Since(nowMs) });
}

std::optional<std::string> Run::MemberHit(Hit hit, bool aimed, uint32_t damage, uint32_t maxHealth, uint64_t nowMs)
{
    auto const rule = std::find_if(HitRules.begin(), HitRules.end(),
                                   [&hit](HitRule const& r) { return r.spell == hit.spell; });
    if (closed || rule == HitRules.end() || !open[Index(rule->boss)])
        return std::nullopt;
    if (rule->field != MechId::Count && !(rule->spell == BreathDamage && aimed))
        Count(rule->field);
    if (maxHealth == 0)
        return std::nullopt;
    uint64_t const ms = Since(nowMs);
    uint64_t const engaged = counts[Index(rule->boss)].engaged;
    hit.ms = Ms32(ms > engaged ? ms - engaged : 0);
    hit.pct = 100.0 * damage / maxHealth;
    return FormatHit(hit);
}

void Run::Entered(uint64_t player, uint32_t level, bool alive)
{
    if (closed)
        return;
    if (auto const known = entrants.find(player); known != entrants.end())
    {
        known->second.down = !alive;
        return;
    }
    Entrant entrant;
    entrant.number = static_cast<uint32_t>(entrants.size() + 1);
    entrant.level = level;
    entrant.down = !alive;
    entrants.emplace(player, entrant);
}

std::optional<uint32_t> Run::Number(uint64_t player) const
{
    auto const entrant = entrants.find(player);
    if (entrant == entrants.end())
        return std::nullopt;
    return entrant->second.number;
}

void Run::MemberDown(uint64_t player)
{
    if (auto const entrant = entrants.find(player); entrant != entrants.end())
        entrant->second.down = true;
}

void Run::MemberUp(uint64_t player)
{
    if (auto const entrant = entrants.find(player); entrant != entrants.end())
        entrant->second.down = false;
}

void Run::KillRate(uint64_t player, double xpRate)
{
    if (auto const entrant = entrants.find(player); entrant != entrants.end())
        entrant->second.rate = xpRate;
}

void Run::XpGained(uint64_t player, uint32_t amount)
{
    auto const found = entrants.find(player);
    if (closed || found == entrants.end())
        return;
    Entrant& entrant = found->second;
    entrant.gained += amount;
    if (entrant.rate)
        if (std::optional<double> const five = Tjs::Gained5(amount, *entrant.rate))
            entrant.gained5 += *five;
    entrant.rate.reset();  // one kill's rate pays its one amount
}

void Run::Credited(uint32_t creditEntry, uint32_t members)
{
    if (std::optional<Boss> const boss = BossOfEntry(creditEntry); boss && !closed)
        credit[Index(*boss)] = members;
}

std::optional<std::string> Run::Died(CreatureDeath const& death)
{
    if (closed)
        return std::nullopt;
    if (death.recipient && death.xp)
    {
        ++payingKills;
        for (auto& [player, entrant] : entrants)
            if (entrant.down)
                ++entrant.deadKills;
    }
    if (std::optional<Boss> const boss = BossOfEntry(death.entry))
    {
        if (!bossLoot[Index(*boss)])
            bossLoot[Index(*boss)] = death.items;
        return std::nullopt;
    }
    if (death.elite && death.recipient)
        return FormatGold(death.entry, death.summon, death.copper, death.items);
    return std::nullopt;
}
}  // namespace Dojo::VortexPinnacle
