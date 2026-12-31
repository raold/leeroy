// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoTjsRun.h"

#include <algorithm>
#include <cmath>
#include <limits>

namespace Dojo::Tjs
{
namespace
{
namespace Enc = Dungeon::Encounter;

// A Bounds without its aura this long after its cast isn't on its way any more: the aura follows in his next update.
constexpr uint64_t LostBoundsMs = 2000;

std::size_t Index(Boss boss)
{
    return static_cast<std::size_t>(boss);
}

uint32_t Ms(uint64_t ms)
{
    return ms > std::numeric_limits<uint32_t>::max() ? std::numeric_limits<uint32_t>::max()
                                                      : static_cast<uint32_t>(ms);
}

uint64_t Since(uint64_t from, uint64_t to)
{
    return to > from ? to - from : 0;
}

bool Hydrolance(uint32_t spell)
{
    return spell == Id::HydrolanceBottom || spell == Id::HydrolanceSide || spell == Id::HydrolancePulse;
}

bool TrialFoe(uint32_t entry)
{
    return entry == Id::Strife || entry == Id::Peril;
}

bool Courtyard(uint32_t entry)
{
    return entry == Id::MinionOfDoubt || entry == Id::LesserSha;
}

bool LibElite(uint32_t entry)
{
    return std::find(Id::LibElites.begin(), Id::LibElites.end(), entry) != Id::LibElites.end();
}

// 106062 went: a script's remove, a dispel or its expiry; never a death or an evade.
bool Gone(AuraEnd end)
{
    return end == AuraEnd::Scripted || end == AuraEnd::Dispelled || end == AuraEnd::Expired;
}

std::optional<Boss> CreditBoss(uint32_t entry)
{
    switch (entry)
    {
        case Id::Mari:
            return Boss::Mari;
        case Id::Lorewalker:
            return Boss::Lorewalker;
        case Id::Liu:
            return Boss::Liu;
        default:
            return std::nullopt;
    }
}

std::optional<Boss> BossOf(uint32_t entry)
{
    return entry == Id::Sha ? std::optional<Boss>(Boss::Sha) : CreditBoss(entry);
}
}  // namespace

std::optional<Boss> HitBoss(uint32_t spell)
{
    switch (spell)
    {
        case Id::HydrolanceBottom:
        case Id::HydrolanceSide:
        case Id::HydrolancePulse:
        case Id::WashAwayHit:
        case Id::CorruptedWaters:
            return Boss::Mari;
        case Id::JadeFireDamage:
            return Boss::Liu;
        case Id::WitherWill:
        case Id::ShaMelee:
            return Boss::Sha;
        default:
            return std::nullopt;
    }
}

FloorBand BandOf(float floorZ, float distance, bool inFrontArc)
{
    if (floorZ <= NoHeight)
        return FloorBand::Unknown;
    if (distance < (inFrontArc ? WadingFront : WadingBehind) && floorZ > WadingLow && floorZ < WadingHigh)
        return FloorBand::Wading;
    if (distance < LowerReach && floorZ > LowerLow && floorZ < LowerHigh)
        return FloorBand::Lower;
    return FloorBand::Dry;
}

std::optional<Door> DoorOf(uint32_t goEntry)
{
    switch (goEntry)
    {
        case Id::DoorMari:
            return Door::Mari;
        case Id::DoorTwin:
            return Door::Twin;
        case Id::DoorScrollkeepersExit:
            return Door::ScrollkeepersExit;
        case Id::DoorFountainExit:
            return Door::FountainExit;
        case Id::DoorSha:
            return Door::Sha;
        default:
            return std::nullopt;
    }
}

void Run::Engage(Boss boss, uint64_t nowMs)
{
    pulls.Engage(boss, nowMs);
    open[Index(boss)] = true;
    counts[Index(boss)] = PullCounts{};
    counts[Index(boss)].engaged = nowMs;
}

void Run::FireHit(PullCounts& c, uint64_t player, uint64_t puddle, uint64_t nowMs)
{
    auto [chain, fresh] = c.fireChain.try_emplace(player, nowMs, nowMs);
    auto& [first, last] = chain->second;
    if (fresh || nowMs < last || nowMs - last > StreakGapMs)
        first = nowMs;
    last = nowMs;
    PullCounts::Streak& s = c.fire[{ player, puddle }];
    if (!s.ticks || nowMs != s.last)  // a tick that hits twice counts once
    {
        if (!s.ticks || nowMs < s.last || nowMs - s.last > StreakGapMs)
            s.ticks = 0;
        ++s.ticks;
        s.last = nowMs;
    }
    c.fireMax = std::max<uint32_t>({ c.fireMax, s.ticks, 1 + Ms((last - first) / 1000) });
}

PullEnd Run::EndOf(PullCounts const& c, bool kill, bool partyLeft, std::optional<uint32_t> alive)
{
    if (kill)
        return PullEnd::Kill;
    if (c.wiped)  // someone who stands up again before the reading does not undo it
        return PullEnd::Wipe;
    if (partyLeft)
        return PullEnd::Lost;
    if (!alive)
        return PullEnd::Unknown;
    return *alive == 0 ? PullEnd::Wipe : PullEnd::Reset;
}

std::vector<std::string> Run::End(Boss boss, bool kill, bool partyLeft, Sample const& sample, uint64_t nowMs)
{
    std::vector<std::string> lines;
    open[Index(boss)] = false;
    PullCounts& c = Of(boss);
    uint64_t const closeMs = c.wiped ? std::min(*c.wiped, nowMs) : nowMs;
    std::optional<FightLine> const line = pulls.End(boss, kill, nowMs);
    if (line)
    {
        lines.push_back(FormatFight(*line, boss == Boss::Lorewalker ? c.told : Variant::None));
        EndLine end;
        end.instance = instance;
        end.pull = line->pull;
        end.boss = boss;
        end.alive = sample.living ? sample.living : c.living;
        end.result = EndOf(c, kill, partyLeft, end.alive);
        end.ms = line->ms;
        end.bossPct = c.healthPct;
        end.homeYards = c.homeYards;
        end.evade = c.evade;
        lines.push_back(FormatEnd(end));
    }
    if (kill)
        killed[Index(boss)] = true;
    switch (boss)
    {
        case Boss::Mari:
        {
            c.hydroVolleys = std::max(c.hydroVolleys, sample.hydroVolleys);  // the end tick's counters count
            c.washTicks = std::max(c.washTicks, sample.washTicks);
            c.watersTicks = std::max(c.watersTicks, sample.watersTicks);
            mech.Add(MechId::WatersTicks, c.watersTicks);
            uint64_t const burstAt = c.burstStart.value_or(closeMs);
            uint64_t const goneAt = c.bubbleGone.value_or(closeMs);
            // A burst reads from its end, or from when it was due if none came, but never from later than one cut and
            // its recast allow: the bubble's bar fails a burst that is lost, and one that is cut again and again.
            std::optional<uint64_t> burstEnd = c.burstEnd;
            if (c.burstStart && c.burstLast)
                burstEnd = std::min(burstEnd.value_or(*c.burstLast + BurstCastMs),
                    *c.burstStart + BurstRecastMs + BurstCastMs);
            MariChain chain;
            chain.waters = c.waters;
            chain.burst = c.burstStart.has_value();
            chain.water4ToBurst = c.water4 ? Ms(Since(*c.water4, burstAt)) : 0;
            chain.burstEndToGone = burstEnd ? Ms(Since(*burstEnd, goneAt)) : 0;
            bool const late = c.water4 && Since(*c.water4, burstAt) > BurstWindowMs;
            bool const held = burstEnd && Since(*burstEnd, goneAt) > BubbleGoneMs;
            if (c.water4 && (late || held))
                mech.Add(MechId::BubbleStuckPulls);
            mech.Flag(MechId::BubbleGoneSeen, c.burstEnd && c.bubbleGone);
            lastMari = chain;
            if (!kill)
                break;
            std::map<uint32_t, uint32_t> members;
            for (auto const& [volley, player] : c.hydroPairs)
                ++members[volley];
            uint32_t membersMax = 0;
            for (auto const& [volley, n] : members)
                membersMax = std::max(membersMax, n);
            uint32_t washMax = 0;
            for (auto const& [player, n] : c.washHits)
                washMax = std::max(washMax, n);
            mech.Set(MechId::Waters, c.waters);
            mech.Flag(MechId::Burst, chain.burst);
            mech.Set(MechId::BubbleDmg, c.bubbleDmg);
            mech.Set(MechId::Phase1Ms, Ms(Since(c.engaged, burstAt)));
            mech.Set(MechId::HydroVolleys, c.hydroVolleys);
            mech.Set(MechId::HydroPairs, static_cast<uint32_t>(c.hydroPairs.size()));
            mech.Set(MechId::HydroMembersMax, membersMax);
            mech.Set(MechId::WashSeen, c.washSeen);
            mech.Set(MechId::WashTicks, c.washTicks);
            mech.Set(MechId::WashHitsMax, washMax);
            mech.SetRate(MechId::MariReach, c.reach);
            mech.Flag(MechId::MariLoot, c.loot);
            mech.Flag(MechId::MariCredit, c.credit);
            mech.Set(MechId::Water4ToBurstMs, chain.water4ToBurst);
            mech.Set(MechId::BurstEndToBubbleGoneMs, chain.burstEndToGone);
            break;
        }
        case Boss::Lorewalker:
        {
            if (!kill)
                break;
            uint64_t sunMax = c.sunMax;
            for (auto const& [sun, from] : c.sunFrom)
                if (!c.sunsDone.count(sun))
                    sunMax = std::max(sunMax, Since(from, closeMs));  // never died: read long
            uint64_t shaMax = c.shaMax;
            for (auto const& [sha, from] : c.shaFrom)
                if (!c.shasDone.count(sha))
                    shaMax = std::max(shaMax, Since(from, closeMs));
            mech.Set(MechId::SunsDead, c.sunsDead);
            mech.Flag(MechId::ZaoCorrupted, c.zaoCorrupted);
            mech.Set(MechId::IntensityMax59051, c.intensity59051);
            mech.Set(MechId::IntensityMax59726, c.intensity59726);
            mech.Set(MechId::UltimateCasts, c.ultimates);
            mech.Set(MechId::SunsSelectable, static_cast<uint32_t>(c.sunFrom.size()));
            mech.Set(MechId::SunMsMax, Ms(sunMax));
            mech.Set(MechId::ShasReleased, static_cast<uint32_t>(c.shaFrom.size()));
            mech.Set(MechId::ShaMsMax, Ms(shaMax));
            mech.Set(MechId::ShasMeleeHit, static_cast<uint32_t>(c.shasHit.size()));
            mech.Flag(MechId::LoreCredit, c.credit);
            mech.Set(MechId::LoreHolder, c.holder);
            mech.Flag(MechId::LoreLoot, c.holderLoot);
            mech.Flag(MechId::FirstLootEmpty, c.firstLootEmpty.value_or(false));
            break;
        }
        case Boss::Liu:
        {
            LiuChain chain;
            chain.lethalSeen = c.lethal.has_value();
            chain.lethalToBreath = c.lethal ? Ms(Since(*c.lethal, c.breath.value_or(closeMs))) : 0;
            chain.breathToDone = c.breath ? Ms(Since(*c.breath, c.liuDied.value_or(closeMs))) : 0;
            lastLiu = chain;
            if (!kill)
                break;
            mech.SetRate(MechId::EssencePct, c.essencePct.value_or(0.0));
            mech.SetRate(MechId::YulonPct, c.yulonPct.value_or(0.0));
            mech.Set(MechId::JadeFirePuddles, static_cast<uint32_t>(c.puddles.size()));
            mech.Set(MechId::JadeFireStreakSMax, c.fireMax);
            mech.Flag(MechId::LiuLoot, c.loot);
            mech.Flag(MechId::LiuCredit, c.credit);
            mech.Set(MechId::LethalToBreathMs, chain.lethalToBreath);
            mech.Flag(MechId::LethalSeen, chain.lethalSeen);
            mech.Set(MechId::BreathToDoneMs, chain.breathToDone);
            break;
        }
        case Boss::Sha:
        {
            if (!kill)
                break;
            uint32_t expected = 0, made = c.strayFigments, wrong = 0;
            for (PullCounts::Wave const& wave : c.waves)
            {
                if (!wave.up)
                {
                    // Cut by his own death: no Bounds. He fought on without it: one was lost, and its figments say so.
                    if (closeMs > wave.at + LostBoundsMs)
                        made += wave.made;
                    continue;
                }
                expected += wave.living;
                made += wave.made;
                if (wave.made != wave.living)
                    ++wrong;
            }
            mech.Set(MechId::BoundsCasts, c.bounds);
            mech.Set(MechId::BoundsByFigments, c.boundsByFigments);
            mech.Set(MechId::BoundsExpired, c.boundsExpired);
            mech.Set(MechId::GatheringDoubtSeen, c.doubtSeen);
            mech.Set(MechId::ReleaseHeals, c.releaseHeals);
            mech.Set(MechId::TouchDispels, c.touchDispels);
            mech.Set(MechId::FigmentsExpected, expected);
            mech.Set(MechId::FigmentsMade, made);
            mech.Set(MechId::FigmentsWrong, wrong);
            break;
        }
    }
    return lines;
}

std::vector<std::string> Run::Tick(std::array<uint8_t, BossCount> const& states, Sample const& sample, uint64_t nowMs)
{
    std::vector<std::string> lines;
    if (closed)
        return lines;
    for (auto const& [boss, event] : watch.Observe(states))
    {
        if (event == BossEvent::Engage)
        {
            Engage(boss, nowMs);
            continue;
        }
        bool const kill = event == BossEvent::Kill;
        std::vector<std::string> const ended = End(boss, kill, false, sample, nowMs);
        lines.insert(lines.end(), ended.begin(), ended.end());
        // The second of Mari's and Lorewalker's DONE, from the read before it was seen (errs long).
        if (kill && (boss == Boss::Mari || boss == Boss::Lorewalker) && !secondDone &&
            states[Index(Boss::Mari)] == Enc::Done && states[Index(Boss::Lorewalker)] == Enc::Done)
            secondDone = lastRead.value_or(nowMs);
    }
    lastStates = states;
    Read(sample, nowMs);
    return lines;
}

void Run::Baseline(std::array<uint8_t, BossCount> const& states)
{
    if (lastRead)
        return;
    watch.Start(states);
    lastStates = states;
    lastRead = openMs;
}

void Run::Read(Sample const& sample, uint64_t nowMs)
{
    uint64_t const before = lastRead.value_or(nowMs);  // a start seen only by a sample errs long
    if (sample.told != Variant::None)
        told = sample.told;
    for (std::size_t i = 0; i < BossCount; ++i)
    {
        if (!open[i])
            continue;
        PullCounts& c = counts[i];
        if (sample.living)
            c.living = sample.living;
        if (!sample.healthPct[i] && !sample.homeYards[i])
            continue;
        c.healthPct = sample.healthPct[i];  // he fights (again): an evade before it did not end the pull
        c.homeYards = sample.homeYards[i];
        c.evade.reset();
    }
    if (Open(Boss::Mari))
    {
        PullCounts& c = Of(Boss::Mari);
        c.hydroVolleys = std::max(c.hydroVolleys, sample.hydroVolleys);
        c.washTicks = std::max(c.washTicks, sample.washTicks);
        c.watersTicks = std::max(c.watersTicks, sample.watersTicks);
        c.bubble = sample.mariBubble;
        if (sample.mariWash)
        {
            ++c.washSeen;
            c.reach = std::max(c.reach, sample.mariReach);
        }
    }
    if (Open(Boss::Lorewalker))
    {
        PullCounts& c = Of(Boss::Lorewalker);
        if (c.told == Variant::None)
            c.told = sample.told;
        for (uint64_t sun : sample.sunsSelectable)
            c.sunFrom.try_emplace(sun, before);
    }
    if (Open(Boss::Liu))
    {
        PullCounts& c = Of(Boss::Liu);
        if (sample.liuEssence && !c.essencePct)
            c.essencePct = sample.liuPct;
        if (sample.yulonSeen && !c.yulonPct)
            c.yulonPct = sample.liuPct;
        if (sample.yulonBeaten && !c.lethal)
            c.lethal = before;
    }
    if (Open(Boss::Sha) && sample.figmentDoubt)
        ++Of(Boss::Sha).doubtSeen;
    // A door's sample against its boss: Mari's shut exactly while she fights, the Sha's never open in his fight.
    // The samples in the boss's own fight are counted beside it: with none, the door was never read (gate audit).
    if (std::optional<bool> const door = sample.doors[std::size_t(Door::Mari)])
    {
        bool const fighting = lastStates[Index(Boss::Mari)] == Enc::InProgress;
        if (fighting)
            mech.Add(MechId::DoorMariSamples);
        if (*door == fighting)
            mech.Add(MechId::DoorMariWrong);
    }
    if (std::optional<bool> const door = sample.doors[std::size_t(Door::Sha)];
        door && lastStates[Index(Boss::Sha)] == Enc::InProgress)
    {
        mech.Add(MechId::DoorShaSamples);
        if (*door)
            mech.Add(MechId::DoorShaWrong);
    }
    lastRead = nowMs;
}

void Run::TankDamage(uint32_t damage, uint32_t health, uint32_t maxHealth)
{
    uint32_t const loss = std::min(damage, health);
    for (std::size_t i = 0; i < BossCount; ++i)
        pulls.TankLoss(static_cast<Boss>(i), loss, maxHealth);
}

void Run::Prepared(uint32_t casterEntry, uint32_t spell, uint64_t nowMs, uint32_t living)
{
    if (casterEntry == Id::Sha && spell == Id::Bounds && Open(Boss::Sha))
    {
        Of(Boss::Sha).waves.push_back({ nowMs, living, 0, false });
        return;
    }
    if (casterEntry != Id::Mari || spell != Id::BubbleBurst || !Open(Boss::Mari))
        return;
    PullCounts& c = Of(Boss::Mari);
    if (!c.burstStart)
        c.burstStart = nowMs;
    c.burstLast = nowMs;
}

void Run::Cast(uint32_t casterEntry, uint32_t spell, uint64_t nowMs)
{
    if (spell == Id::BubbleBurst && casterEntry == Id::Mari && Open(Boss::Mari))
    {
        if (!Of(Boss::Mari).burstEnd)
            Of(Boss::Mari).burstEnd = nowMs;
    }
    else if (spell == Id::UltimatePower && TrialFoe(casterEntry) && Open(Boss::Lorewalker))
        ++Of(Boss::Lorewalker).ultimates;
    else if (spell == Id::CleansingBreath && casterEntry == Id::Yulon && Open(Boss::Liu))
    {
        if (!Of(Boss::Liu).breath)
            Of(Boss::Liu).breath = nowMs;
    }
    else if (spell == Id::Nothingness && Open(Boss::Sha))  // one pulse, whatever its caster (Q10)
    {
        mech.Add(MechId::NothingnessPulses);
        mech.Raise(MechId::TouchHoldersMax, static_cast<uint32_t>(touchHolders.size()));
    }
}

void Run::SpellHit(Who victim, uint32_t spell, TjsHit const& hit, uint64_t nowMs)
{
    if (!victim.IsPlayer() || hit.landed == 0)
        return;
    if (spell == Id::Nothingness)
    {
        if (Open(Boss::Sha))
            mech.Add(MechId::NothingnessHits);
        return;
    }
    std::optional<Boss> const boss = HitBoss(spell);
    if (!boss || !Open(*boss))
        return;
    PullCounts& c = Of(*boss);
    if (Hydrolance(spell))
        c.hydroPairs.emplace(hit.volley, victim.guid);
    else if (spell == Id::WashAwayHit)
        ++c.washHits[victim.guid];
    else if (spell == Id::CorruptedWaters)
    {
        mech.Add(MechId::WatersHits);
        if (hit.band == FloorBand::Dry)
            mech.Add(MechId::WatersHitsDry);
        else if (hit.band == FloorBand::Wading)
            mech.Add(MechId::WatersHitsWading);
        else if (hit.band == FloorBand::Unknown)
            mech.Add(MechId::WatersHitsUnknown);
    }
    else if (spell == Id::JadeFireDamage)
        FireHit(c, victim.guid, hit.caster.guid, nowMs);
    auto const entrant = entrants.find(victim.guid);
    if (entrant == entrants.end())
        return;
    Kept k;
    k.attacker = hit.caster.guid;
    k.atMs = nowMs;
    k.maxHealth = hit.maxHealth;
    k.line.spell = spell;
    k.line.victim = entrant->second.number;
    k.line.role = hit.role;
    k.line.src = hit.caster.entry;
    k.line.ms = Ms(Since(c.engaged, nowMs));
    k.line.band = hit.band;
    kept[victim.guid] = k;
}

std::optional<std::string> Run::Lost(Who victim, uint64_t attacker, uint32_t damage, uint64_t nowMs)
{
    auto const found = kept.find(victim.guid);
    if (found == kept.end())
        return std::nullopt;
    Kept const k = found->second;
    kept.erase(found);
    if (k.attacker != attacker || k.atMs != nowMs || damage == 0 || k.maxHealth == 0)
        return std::nullopt;
    Hit line = k.line;
    line.pct = 100.0 * damage / k.maxHealth;
    return FormatHit(line);
}

void Run::Heal(uint32_t targetEntry, uint32_t healerEntry, uint32_t spell)
{
    if (spell == Id::ReleaseDoubt && (targetEntry == Id::Sha || healerEntry == Id::Sha) && Open(Boss::Sha))
        ++Of(Boss::Sha).releaseHeals;
}

void Run::Damage(Who attacker, bool meleeDps, Who victim, uint32_t damage, uint64_t)
{
    if (damage == 0 || !attacker.IsPlayer())
        return;
    if (victim.entry == Id::Mari && Open(Boss::Mari) && Of(Boss::Mari).bubble)
        ++Of(Boss::Mari).bubbleDmg;
    else if (victim.entry == Id::HauntingSha && meleeDps && Open(Boss::Lorewalker))
        Of(Boss::Lorewalker).shasHit.insert(victim.guid);
}

void Run::AuraApplied(Who who, uint32_t spell, uint32_t stacks, uint64_t)
{
    if (spell == Id::Touch && who.IsPlayer())
    {
        touchHolders.insert(who.guid);
        if (Open(Boss::Sha))
        {
            mech.Add(MechId::TouchApplications);
            mech.Raise(MechId::TouchHoldersMax, static_cast<uint32_t>(touchHolders.size()));
        }
    }
    else if (spell == Id::WaterBubble && who.entry == Id::Mari && Open(Boss::Mari))
        Of(Boss::Mari).bubble = true;
    else if (spell == Id::ShaCorruption && who.entry == Id::Zao && Open(Boss::Lorewalker))
        Of(Boss::Lorewalker).zaoCorrupted = true;
    else if (spell == Id::Intensity && TrialFoe(who.entry) && Open(Boss::Lorewalker))
    {
        uint32_t& most = who.entry == Id::Strife ? Of(Boss::Lorewalker).intensity59051
                                                 : Of(Boss::Lorewalker).intensity59726;
        most = std::max(most, stacks);
    }
    else if (spell == Id::Bounds && who.entry == Id::Sha && Open(Boss::Sha))
    {
        PullCounts& c = Of(Boss::Sha);
        ++c.bounds;
        if (!c.waves.empty())
            c.waves.back().up = true;
    }
}

void Run::AuraRemoved(Who who, uint32_t spell, AuraEnd end, uint64_t nowMs)
{
    if (spell == Id::Touch && who.IsPlayer())
    {
        touchHolders.erase(who.guid);
        if (end == AuraEnd::Dispelled && Open(Boss::Sha))
            ++Of(Boss::Sha).touchDispels;
    }
    else if (spell == Id::WaterBubble && who.entry == Id::Mari && Open(Boss::Mari))
    {
        PullCounts& c = Of(Boss::Mari);
        c.bubble = false;
        // From the burst's start: its own effect (164) takes the bubble off in handle_immediate, before the cast's
        // hook sets burstEnd, in the same millisecond (r1 C2). The chain reads max(0, gone - burstEnd).
        bool const burst = (c.burstStart && nowMs >= *c.burstStart) || (c.burstEnd && nowMs >= *c.burstEnd);
        if (Gone(end) && burst && !c.bubbleGone)
            c.bubbleGone = nowMs;
    }
    else if (spell == Id::Bounds && who.entry == Id::Sha && Open(Boss::Sha))
    {
        if (end == AuraEnd::Scripted)
            ++Of(Boss::Sha).boundsByFigments;
        else if (end == AuraEnd::Expired)
            ++Of(Boss::Sha).boundsExpired;
    }
}

void Run::Created(Who who, uint64_t nowMs)
{
    switch (who.entry)
    {
        case Id::Liu:
            mech.Flag(MechId::LiuSummoned, true);
            if (!liuAdded)
                liuAdded = nowMs;
            break;
        case Id::HauntingSha:  // a respawn is the same guid: its first add stands (A20)
            if (Open(Boss::Lorewalker))
                Of(Boss::Lorewalker).shaFrom.try_emplace(who.guid, nowMs);
            break;
        case Id::JadeFire:
            if (Open(Boss::Liu))
                Of(Boss::Liu).puddles.insert(who.guid);
            break;
        case Id::Figment:
            if (Open(Boss::Sha))
            {
                PullCounts& c = Of(Boss::Sha);
                ++(c.waves.empty() ? c.strayFigments : c.waves.back().made);
            }
            break;
        default:
            break;
    }
}

void Run::Died(Who who, Death const& death, uint64_t nowMs)
{
    if (who.IsPlayer())
    {
        Down(who.guid);
        if (death.living == 0)  // the party's wipe closes each open pull's chains
            for (std::size_t i = 0; i < BossCount; ++i)
                if (open[i] && !counts[i].wiped)
                    counts[i].wiped = nowMs;
        return;
    }
    if (death.paying)
    {
        ++payingKills;
        for (auto& entry : entrants)
            if (entry.second.down)
                ++entry.second.deadKills;
    }
    if (LibElite(who.entry))
        ++libElites;
    if (Courtyard(who.entry) && ++courtyard == CourtyardKills)
        kill17 = nowMs;
    switch (who.entry)
    {
        case Id::CorruptLivingWater:
            if (Open(Boss::Mari) && ++Of(Boss::Mari).waters == 4)
                Of(Boss::Mari).water4 = nowMs;
            break;
        case Id::Mari:
            if (Open(Boss::Mari))
                Of(Boss::Mari).loot = death.lootItems;
            break;
        case Id::Sun:
            if (Open(Boss::Lorewalker))
            {
                PullCounts& c = Of(Boss::Lorewalker);
                ++c.sunsDead;
                if (c.sunsDone.insert(who.guid).second)
                    if (auto const from = c.sunFrom.find(who.guid); from != c.sunFrom.end())
                        c.sunMax = std::max(c.sunMax, Since(from->second, nowMs));
            }
            break;
        case Id::HauntingSha:
            if (Open(Boss::Lorewalker))
            {
                PullCounts& c = Of(Boss::Lorewalker);
                if (c.shasDone.insert(who.guid).second)
                    if (auto const from = c.shaFrom.find(who.guid); from != c.shaFrom.end())
                        c.shaMax = std::max(c.shaMax, Since(from->second, nowMs));
            }
            break;
        case Id::Zao:
        case Id::Strife:
        case Id::Peril:
            if (Open(Boss::Lorewalker))
            {
                PullCounts& c = Of(Boss::Lorewalker);
                if (TrialFoe(who.entry) && !c.firstLootEmpty)
                    c.firstLootEmpty = !death.lootItems;
                c.holder = who.entry;  // the last to die holds the loot
                c.holderLoot = death.lootItems;
            }
            break;
        case Id::Liu:
            if (Open(Boss::Liu))
            {
                PullCounts& c = Of(Boss::Liu);
                if (!c.liuDied)
                    c.liuDied = nowMs;
                c.loot = death.lootItems;
            }
            break;
        default:
            break;
    }
}

void Run::Evaded(Who who, uint8_t reason, double homeYards)
{
    std::optional<Boss> const boss = BossOf(who.entry);
    if (closed || !boss || !Open(*boss))
        return;
    PullCounts& c = Of(*boss);
    c.evade = reason;
    c.homeYards = homeYards;
}

void Run::Credited(uint32_t creditEntry, bool updated)
{
    if (std::optional<Boss> const boss = CreditBoss(creditEntry); updated && boss && Open(*boss))
        Of(*boss).credit = true;
}

void Run::DoorChanged(uint32_t goEntry, bool opened, std::array<uint8_t, BossCount> const& states, uint64_t nowMs)
{
    std::optional<Door> const door = DoorOf(goEntry);
    if (!opened || !door || *door == Door::Mari || *door == Door::Sha)
        return;
    if (states[Index(Boss::Mari)] != Enc::Done || states[Index(Boss::Lorewalker)] != Enc::Done)
    {
        mech.Flag(MechId::DoorsEarly, true);
        return;
    }
    std::optional<uint64_t>& at = *door == Door::Twin ? twinAt
                                  : *door == Door::ScrollkeepersExit ? scrollkeepersAt
                                                                     : fountainAt;
    if (!at)
        at = nowMs;
}

void Run::Down(uint64_t player)
{
    if (auto const entrant = entrants.find(player); entrant != entrants.end())
        entrant->second.down = true;
}

void Run::Up(uint64_t player)
{
    if (auto const entrant = entrants.find(player); entrant != entrants.end())
        entrant->second.down = false;
}

void Run::Entered(uint64_t player, uint32_t level, uint32_t needed, bool alive)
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
    entrant.needed = needed;
    entrant.down = !alive;
    entrants.emplace(player, entrant);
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
        if (std::optional<double> const five = Gained5(amount, *entrant.rate))
            entrant.gained5 += *five;
    entrant.rate.reset();  // one kill's rate pays its one amount
}

std::vector<std::string> Run::Close(std::array<uint8_t, BossCount> const& states, Sample const& sample, uint64_t nowMs)
{
    if (closed)
        return {};
    std::vector<std::string> lines = Tick(states, sample, nowMs);
    std::vector<std::string> const rest = Close(nowMs);
    lines.insert(lines.end(), rest.begin(), rest.end());
    return lines;
}

std::vector<std::string> Run::Close(uint64_t nowMs)
{
    std::vector<std::string> lines;
    if (closed)
        return lines;
    for (std::size_t i = 0; i < BossCount; ++i)
        if (open[i])
        {
            std::vector<std::string> const lost = End(static_cast<Boss>(i), false, true, Sample{}, nowMs);
            lines.insert(lines.end(), lost.begin(), lost.end());
        }
    closed = true;
    if (!killed[Index(Boss::Mari)] && lastMari)  // no kill: the last pull's (A12, A20)
    {
        mech.Set(MechId::Waters, lastMari->waters);
        mech.Flag(MechId::Burst, lastMari->burst);
        mech.Set(MechId::Water4ToBurstMs, lastMari->water4ToBurst);
        mech.Set(MechId::BurstEndToBubbleGoneMs, lastMari->burstEndToGone);
    }
    if (!killed[Index(Boss::Liu)] && lastLiu)  // A10; lethal_seen with its own pull's pair (Q17)
    {
        mech.Set(MechId::LethalToBreathMs, lastLiu->lethalToBreath);
        mech.Flag(MechId::LethalSeen, lastLiu->lethalSeen);
        mech.Set(MechId::BreathToDoneMs, lastLiu->breathToDone);
    }
    if (kill17)
    {
        mech.Set(MechId::Kill17Ms, Ms(Since(openMs, *kill17)));
        mech.Set(MechId::LiuAfterMs, Ms(Since(*kill17, liuAdded.value_or(nowMs))));  // the add may come first: 0
    }
    if (secondDone)
    {
        bool const exits = scrollkeepersAt && fountainAt;
        mech.Flag(MechId::TwinOpened, twinAt.has_value());
        mech.Set(MechId::TwinAfterMs, Ms(Since(*secondDone, twinAt.value_or(nowMs))));
        mech.Flag(MechId::ExitsOpened, exits);
        mech.Set(MechId::ExitsAfterMs,
                 Ms(Since(*secondDone, exits ? std::max(*scrollkeepersAt, *fountainAt) : nowMs)));
    }
    mech.SetVariant(told);
    if (told != Variant::None)  // a line without a story cannot be written (Q12)
    {
        std::vector<Entrant const*> order;
        for (auto const& [player, entrant] : entrants)
            order.push_back(&entrant);
        std::sort(order.begin(), order.end(),
                  [](Entrant const* a, Entrant const* b) { return a->number < b->number; });
        for (Entrant const* entrant : order)
        {
            XpLine line;
            line.member = entrant->number;
            line.level = entrant->level;
            line.gained = Ms(entrant->gained);
            line.needed = entrant->needed;
            line.libElitesKilled = libElites;
            line.variant = told;
            line.gained5 = Ms(static_cast<uint64_t>(std::llround(entrant->gained5)));
            line.deadKills = entrant->deadKills;
            line.payingKills = payingKills;
            lines.push_back(FormatXp(line));
        }
    }
    uint32_t mask = 0;
    for (std::size_t i = 0; i < BossCount; ++i)
        if (lastStates[i] == Enc::Done)
            mask |= 1u << i;
    mech.Set(MechId::DoneMask, mask);
    lines.push_back(FormatMech(instance, mech));
    return lines;
}

std::string_view RunSetup::Force(Variant variant)
{
    if (variant == Variant::None)
        return "bad_force";
    if (pending)
        return "force_pending";
    pending = variant;
    return "";
}

void RunSetup::Clear()
{
    pending.reset();
}

Variant RunSetup::Consume(uint32_t instance, bool stimulus)
{
    auto const [it, fresh] = forced.try_emplace(instance, stimulus ? Variant::None : pending.value_or(Variant::None));
    if (fresh && !stimulus)
        pending.reset();
    return it->second;
}

std::optional<Variant> RunSetup::ForcedOf(uint32_t instance) const
{
    auto const found = forced.find(instance);
    if (found == forced.end())
        return std::nullopt;
    return found->second;
}

bool RunSetup::ZeroXp(uint32_t instance, uint64_t player)
{
    return zeroed.emplace(instance, player).second;
}
}  // namespace Dojo::Tjs
