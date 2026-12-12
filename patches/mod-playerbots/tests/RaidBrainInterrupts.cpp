// Patch 0079: interrupts only casts a kick can stop, one bot per cast, after a reaction. RaidBrainPolicy.h and
// RaidBrainClaims.cpp are compiled as the module ships them; StoppableCast, KickNow and KickStillWanted are cut from
// RaidBrain.cpp and run against fake game types.
#include "RaidBrainClaims.h"
#include "RaidBrainPolicy.h"

#include <algorithm>
#include <atomic>
#include <cstdint>
#include <initializer_list>
#include <iostream>
#include <map>
#include <set>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

using int32 = std::int32_t;
using uint8 = std::uint8_t;
using uint32 = std::uint32_t;
using std::uint64_t;

namespace
{
void check(bool pass, std::string const& what)
{
    if (!pass)
        throw std::runtime_error("raid brain interrupt regression: " + what);
}
}  // namespace

// ---- Fake game boundary: the core's names, only what the cut functions touch.
enum CurrentSpellTypes : uint8
{
    CURRENT_MELEE_SPELL = 0,
    CURRENT_GENERIC_SPELL = 1,
    CURRENT_CHANNELED_SPELL = 2,
    CURRENT_AUTOREPEAT_SPELL = 3
};
enum SpellState : uint32
{
    SPELL_STATE_NULL = 0,
    SPELL_STATE_PREPARING = 1,
    SPELL_STATE_CASTING = 2,
    SPELL_STATE_FINISHED = 3,
    SPELL_STATE_IDLE = 4,
    SPELL_STATE_DELAYED = 5
};
enum : uint8
{
    EFFECT_0 = 0,
    EFFECT_1 = 1,
    EFFECT_2 = 2
};
constexpr uint32 SPELL_EFFECT_APPLY_AURA = 6;
constexpr uint32 SPELL_EFFECT_INTERRUPT_CAST = 68;
constexpr uint32 SPELL_AURA_MOD_STUN = 12;
constexpr uint32 SPELL_AURA_MOD_SILENCE = 27;
constexpr uint32 SPELL_PREVENTION_TYPE_NONE = 0;
constexpr uint32 SPELL_PREVENTION_TYPE_SILENCE = 1;
constexpr uint32 SPELL_PREVENTION_TYPE_PACIFY = 2;
constexpr uint32 SPELL_INTERRUPT_FLAG_INTERRUPT = 0x08;
constexpr uint32 CHANNEL_INTERRUPT_FLAG_INTERRUPT = 0x08;

struct SpellEffectInfo
{
    uint32 Effect = 0;
    uint32 ApplyAuraName = 0;
};

class SpellInfo
{
public:
    uint32 Id = 0;
    uint32 PreventionType = 0;
    uint32 InterruptFlags = 0;
    uint32 ChannelInterruptFlags = 0;
    int32 maxDuration = 0;
    SpellEffectInfo Effects[3];

    int32 GetMaxDuration() const { return maxDuration; }
};

class Spell
{
public:
    SpellInfo const* info = nullptr;
    uint32 state = SPELL_STATE_NULL;
    int32 castTime = 0;
    int32 timer = 0;

    SpellInfo const* GetSpellInfo() const { return info; }
    uint32 getState() const { return state; }
    int32 GetCastTime() const { return castTime; }
    int32 GetCastTimeRemaining() { return timer; }
};

struct ObjectGuid
{
    uint64_t raw = 0;
    uint64_t GetRawValue() const { return raw; }
};

class Unit
{
public:
    ObjectGuid guid;
    uint32 mapId = 631;
    uint32 instanceId = 1;
    Spell* current[4] = {};
    std::set<std::pair<uint32, uint32>> immune;  // (spell id, effect index)

    Spell* GetCurrentSpell(CurrentSpellTypes type) const { return current[type]; }
    bool IsImmunedToSpellEffect(SpellInfo const* spellInfo, uint32 index) const
    {
        return immune.count({spellInfo->Id, index}) > 0;
    }
    ObjectGuid GetGUID() const { return guid; }
    uint32 GetMapId() const { return mapId; }
    uint32 GetInstanceId() const { return instanceId; }
};

class Player : public Unit
{
};

struct FakeValue
{
    uint32 value = 0;
    uint32 Get() const { return value; }
};

class FakeContext
{
public:
    std::map<std::string, FakeValue> ids;

    template <class T>
    FakeValue* GetValue(std::string const& name, std::string const& qualifier)
    {
        check(name == "spell id", "the cut functions read only spell ids");
        return &ids[qualifier];
    }
};

class PlayerbotAI
{
public:
    Player* bot = nullptr;
    FakeContext context;
    bool canCast = true;
    std::vector<std::string>* casts = nullptr;

    FakeContext* GetAiObjectContext() { return &context; }
    Player* GetBot() { return bot; }
    bool CanCastSpell(std::string const& name, Unit* /*target*/) { return canCast && !name.empty(); }
};

struct FakeSpellMgr
{
    std::map<uint32, SpellInfo const*> spells;
    SpellInfo const* GetSpellInfo(uint32 id) const
    {
        auto const it = spells.find(id);
        return it == spells.end() ? nullptr : it->second;
    }
} fakeSpellMgr;
#define sSpellMgr (&fakeSpellMgr)

struct FakeConfig
{
    uint32 RaidBrainKickMinMs = 300;
    uint32 RaidBrainKickMaxMs = 800;
} fakeConfig;
#define sPlayerbotAIConfig fakeConfig

uint32 fakeNow = 100000;
uint32 getMSTime() { return fakeNow; }
std::vector<uint32> draws;  // urand answers, in order; an empty list answers the minimum
uint32 urand(uint32 min, uint32 max)
{
    check(min <= max, "urand bounds");
    if (draws.empty())
        return min;
    uint32 const value = draws.front();
    draws.erase(draws.begin());
    check(value >= min && value <= max, "a scripted draw stays inside the configured reaction");
    return value;
}

#include "RaidBrainScope.inc"
#include "RaidBrainEffectStops.inc"
namespace RaidBrain
{
#include "RaidBrainHasInterruptEffect.inc"
#include "RaidBrainStoppableCast.inc"
#include "RaidBrainKickNow.inc"
#include "RaidBrainKickStillWanted.inc"
}  // namespace RaidBrain

namespace
{
SpellInfo MakeCast(uint32 id, uint32 prevention, uint32 interruptFlags, uint32 channelFlags = 0, int32 duration = 0)
{
    SpellInfo info;
    info.Id = id;
    info.PreventionType = prevention;
    info.InterruptFlags = interruptFlags;
    info.ChannelInterruptFlags = channelFlags;
    info.maxDuration = duration;
    return info;
}

SpellInfo MakeOurs(uint32 id, std::initializer_list<SpellEffectInfo> effects)
{
    SpellInfo info;
    info.Id = id;
    uint32 i = 0;
    for (SpellEffectInfo const& effect : effects)
        info.Effects[i++] = effect;
    return info;
}

// The bots' interrupts, as Spell.dbc 3.3.5a has them.
SpellInfo const kick = MakeOurs(1766, {{SPELL_EFFECT_INTERRUPT_CAST, 0}});
SpellInfo const counterspell = MakeOurs(2139, {{SPELL_EFFECT_INTERRUPT_CAST, 0}});
SpellInfo const silencingShot = MakeOurs(34490, {{31, 0}, {SPELL_EFFECT_APPLY_AURA, SPELL_AURA_MOD_SILENCE}});
SpellInfo const hammerOfJustice = MakeOurs(10308, {{SPELL_EFFECT_APPLY_AURA, SPELL_AURA_MOD_STUN}});

// The ICC 25 log's hostile casts, as Spell.dbc has them.
SpellInfo const frostbolt = MakeCast(59638, SPELL_PREVENTION_TYPE_SILENCE, 0xF);
SpellInfo const frostboltVolley = MakeCast(71889, SPELL_PREVENTION_TYPE_SILENCE, 0x9);
SpellInfo const bloodNova = MakeCast(73058, SPELL_PREVENTION_TYPE_NONE, 0x0);
SpellInfo const whirlwind = MakeCast(41056, SPELL_PREVENTION_TYPE_PACIFY, 0x9, 0x3C3C, 15000);
SpellInfo const shadowBoltDeathwhisper = MakeCast(72008, SPELL_PREVENTION_TYPE_SILENCE, 0x0);
SpellInfo const belowZero = MakeCast(69705, SPELL_PREVENTION_TYPE_SILENCE, 0x9, 0x3C2C, 900000);
SpellInfo const poisonSpit = MakeCast(70189, SPELL_PREVENTION_TYPE_SILENCE, 0x1);

void Cast(Unit& caster, Spell& spell, SpellInfo const& info, uint32 state, int32 castTime, int32 timer,
          CurrentSpellTypes type = CURRENT_GENERIC_SPELL)
{
    spell.info = &info;
    spell.state = state;
    spell.castTime = castTime;
    spell.timer = timer;
    caster.current[CURRENT_GENERIC_SPELL] = nullptr;
    caster.current[CURRENT_CHANNELED_SPELL] = nullptr;
    caster.current[type] = &spell;
}

bool Stoppable(Unit& caster, SpellInfo const& ours)
{
    RaidBrain::CastState cast;
    return RaidBrain::StoppableCast(&caster, &ours, cast);
}
}  // namespace

int main()
{
    using namespace RaidBrain;

    // ---- What a kick can stop (Spell::EffectInterruptCast) and a silence (HandleAuraModSilence).
    {
        CastState cast;
        cast.active = true;
        cast.silenceable = true;
        cast.interruptible = true;
        check(Stops(StopKind::Interrupt, cast) && Stops(StopKind::Silence, cast), "an ordinary cast is stopped");
        cast.interruptible = false;
        check(!Stops(StopKind::Interrupt, cast) && Stops(StopKind::Silence, cast),
              "without its interrupt flag only a silence stops it");
        cast.silenceable = false;
        check(!Stops(StopKind::Interrupt, cast) && !Stops(StopKind::Silence, cast), "nothing stops an unsilenceable cast");
        cast.silenceable = true;
        cast.active = false;
        check(!Stops(StopKind::Silence, cast), "nothing stops a cast that is not under way");
        check(!Stops(StopKind::None, CastState{true, false, true, true, 1, 0, 0}), "a spell with no stop stops nothing");
    }

    // ---- StoppableCast against the log's casts, through the cut module code.
    {
        Unit caster;
        caster.guid.raw = 0xF130008F7A0001ull;
        Spell spell;
        Cast(caster, spell, frostbolt, SPELL_STATE_PREPARING, 2500, 1800);
        RaidBrain::CastState cast;
        check(StoppableCast(&caster, &kick, cast), "a Frostbolt cast is kicked");
        check(cast.spellId == 59638 && cast.elapsedMs == 700 && cast.remainingMs == 1800 && !cast.channeled,
              "the cast's elapsed and remaining times are read");
        check(Stoppable(caster, silencingShot), "and silenced");
        check(!Stoppable(caster, hammerOfJustice), "a stun is not an interrupt here, as in stock");
        caster.immune.insert({1766, 0});
        check(!Stoppable(caster, kick), "a target immune to the interrupt effect is not kicked");
        check(Stoppable(caster, counterspell), "another interrupt the target is not immune to still works");
        caster.immune.clear();

        Cast(caster, spell, frostboltVolley, SPELL_STATE_PREPARING, 2000, 1900);
        check(Stoppable(caster, kick), "Frostbolt Volley is kicked");
        Cast(caster, spell, bloodNova, SPELL_STATE_PREPARING, 2000, 1966);
        check(!Stoppable(caster, kick) && !Stoppable(caster, silencingShot), "Blood Nova cannot be stopped (7 kicks)");
        Cast(caster, spell, shadowBoltDeathwhisper, SPELL_STATE_PREPARING, 2000, 1500);
        check(!Stoppable(caster, kick), "Deathwhisper's Shadow Bolt has no interrupt flag (6 then 4 kicks)");
        check(Stoppable(caster, silencingShot), "but a silence stops it");
        Cast(caster, spell, poisonSpit, SPELL_STATE_PREPARING, 2000, 1500);
        check(!Stoppable(caster, kick), "Poison Spit's interrupt flags lack the interrupt bit");
        Cast(caster, spell, whirlwind, SPELL_STATE_CASTING, 0, 12000, CURRENT_CHANNELED_SPELL);
        check(!Stoppable(caster, kick) && !Stoppable(caster, silencingShot), "a Whirlwind channel cannot be stopped");
        Cast(caster, spell, belowZero, SPELL_STATE_CASTING, 0, 899000, CURRENT_CHANNELED_SPELL);
        check(StoppableCast(&caster, &kick, cast) && cast.channeled && cast.elapsedMs == 1000,
              "a channel is read from its channel flags and duration");

        // Not casting now: the log's 37% of kicks on a target that was not casting.
        Cast(caster, spell, frostbolt, SPELL_STATE_DELAYED, 2500, 0);
        check(!Stoppable(caster, kick), "a Frostbolt already in flight is not kicked");
        Cast(caster, spell, frostbolt, SPELL_STATE_PREPARING, 0, 0);
        check(!Stoppable(caster, kick), "a spell with no cast time is not kicked");
        Cast(caster, spell, frostbolt, SPELL_STATE_FINISHED, 2500, 0);
        check(!Stoppable(caster, kick), "a finished cast is not kicked");
        caster.current[CURRENT_GENERIC_SPELL] = nullptr;
        check(!Stoppable(caster, kick), "a target casting nothing is not kicked");
        check(!StoppableCast(nullptr, &kick, cast) && !StoppableCast(&caster, nullptr, cast), "null inputs are refused");
        check(HasInterruptEffect(&kick) && !HasInterruptEffect(&silencingShot) && !HasInterruptEffect(nullptr),
              "only interrupt effects mark a spell used for nothing but stopping casts");
    }

    // ---- Reaction: the bot waits its drawn reaction, never past the cast.
    {
        CastState cast{true, false, true, true, 1, 200, 2300};
        check(!KickDue(cast, 600), "a reaction of 600 ms waits at 200 ms");
        cast.elapsedMs = 600;
        check(KickDue(cast, 600), "and kicks at 600 ms");
        CastState shortCast{true, false, true, true, 71733, 200, 380};
        check(KickDue(shortCast, 800), "Acid Burst (0.58 s) is kicked 200 ms in, once less than the margin is left");
        shortCast.remainingMs = KICK_MARGIN_MS + 1;
        check(!KickDue(shortCast, 800), "with more than the margin left the reaction still waits");
    }

    // ---- The claim: one bot per cast, a backup only after a miss.
    {
        KickClaim claim;
        std::uint32_t const start = 50000;
        check(KickHolder(&claim, 59638, start, 7, 50100) == Holder::None, "an empty claim is free");
        check(TakeKick(claim, 59638, start, 7, 50100), "the first bot takes the cast");
        check(KickHolder(&claim, 59638, start + 250, 8, 50200) == Holder::Other,
              "another bot reading the start 250 ms off sees it taken");
        check(!TakeKick(claim, 59638, start, 8, 50200), "and cannot take it");
        check(KickHolder(&claim, 59638, start + SAME_CAST_MS, 8, 50200) == Holder::Other,
              "a player's cast pushed back twice (read 1 s later) is the same cast");
        check(KickHolder(&claim, 59638, start + SAME_CAST_MS + 1, 8, 50200) == Holder::None,
              "a start read more than 1 s apart is another cast");
        check(TakeKick(claim, 59638, start, 7, 50300) && claim.untilMs == 50100 + KICK_CLAIM_MS,
              "the claimer keeps its claim and its deadline");
        check(KickHolder(&claim, 59638, start, 8, 50100 + KICK_CLAIM_MS) == Holder::None, "the claim runs out");
        check(!TakeKick(claim, 59638, start, 7, 50100 + KICK_CLAIM_MS), "a claimer that missed never takes it back");
        check(TakeKick(claim, 59638, start, 8, 50100 + KICK_CLAIM_MS), "the backup takes it");
        check(TakeKick(claim, 59638, start + 3000, 7, 53100), "the next cast is a new claim");
        check(TakeKick(claim, 70281, start + 3000, 9, 53150) && claim.claimer == 9, "another spell is another cast");
        KickClaim wrapped;
        check(TakeKick(wrapped, 59638, 0xFFFFFF00u, 7, 0xFFFFFF80u), "a claim across the wrap is taken");
        check(KickHolder(&wrapped, 59638, 0xFFFFFF00u, 8, 0x00000200u) == Holder::Other,
              "and still held after the wrap");
        check(KickHolder(&wrapped, 59638, 0xFFFFFF00u, 8, 0xFFFFFF80u + KICK_CLAIM_MS) == Holder::None,
              "and runs out after the wrap");
    }

    // ---- The shared table: casters apart per instance, pruned, and one winner across threads.
    {
        check(ClaimKick(1, 100, 59638, 1000, 7, 1100), "a claim on instance 1");
        check(ClaimKick(2, 100, 59638, 1000, 8, 1100), "the same GUID on instance 2 is another caster");
        check(PeekKick(1, 100, 59638, 1000, 8, 1200) == Holder::Other, "instance 1 stays bot 7's");
        for (std::uint64_t caster = 1000; caster < 1600; ++caster)
            ClaimKick(3, caster, 1, 2000, 7, 2000);
        check(KickClaimsKept() >= 600, "claims are kept while they may matter");
        ClaimKick(3, 5000, 1, 2000 + 20000, 7, 2000 + 20000);
        check(KickClaimsKept() < 600, "a grown table drops claims long past their deadline");

        std::atomic<int> winners{0};
        std::vector<std::thread> threads;
        for (std::uint64_t bot = 1; bot <= 8; ++bot)
            threads.emplace_back([bot, &winners]() {
                if (ClaimKick(4, 77, 59638, 9000, bot, 9100))
                    ++winners;
            });
        for (std::thread& thread : threads)
            thread.join();
        check(winners == 1, "eight bots on eight threads: one takes the cast");
    }

    // ---- KickNow and KickStillWanted, cut from the module: the dogpile is gone.
    {
        Unit caster;
        caster.guid.raw = 0xF130008F7A0099ull;
        caster.instanceId = 7;
        Spell spell;
        fakeSpellMgr.spells = {{1766, &kick}, {2139, &counterspell}};
        std::vector<Player> bodies(6);
        std::vector<PlayerbotAI> bots(6);
        std::vector<KickMemo> memos(6);
        for (std::size_t i = 0; i < bots.size(); ++i)
        {
            bodies[i].guid.raw = 0x100 + i;
            bots[i].bot = &bodies[i];
            bots[i].context.ids["kick"].value = 1766;
        }

        // Frostbolt, 2.5 s: each bot drew a reaction; the first whose reaction passed takes it, the others hold.
        fakeNow = 200000;
        Cast(caster, spell, frostbolt, SPELL_STATE_PREPARING, 2500, 2500);
        draws = {700, 300, 500, 800, 450, 650};
        int kicks = 0;
        int firstKickAt = -1;
        for (int t = 0; t <= 2400; t += 100)
        {
            fakeNow = 200000 + t;
            spell.timer = 2500 - t;
            for (std::size_t i = 0; i < bots.size() && caster.current[CURRENT_GENERIC_SPELL]; ++i)
                if (KickNow(&bots[i], &caster, "kick", memos[i]))
                {
                    check(i == 1, "the bot with the shortest reaction kicks");
                    for (std::size_t j = 0; j < bots.size(); ++j)
                        check(KickStillWanted(&bots[j], &caster, 1766) == (j == 1),
                              "only the claimer's queued kick still runs");
                    firstKickAt = t;
                    ++kicks;
                    caster.current[CURRENT_GENERIC_SPELL] = nullptr;  // the kick lands
                }
        }
        check(firstKickAt == 300, "the kick comes at its 300 ms reaction, not on the first tick");
        check(kicks == 1, "six bots with a kick: the cast draws one");

        // The claimer cannot kick (cooldown, range): nobody else waits on it, the next ready bot takes it.
        fakeNow = 300000;
        Cast(caster, spell, frostbolt, SPELL_STATE_PREPARING, 2500, 2500);
        memos.assign(6, KickMemo());
        draws = {300, 300, 300, 300, 300, 300};
        bots[0].canCast = false;
        fakeNow += 300;
        spell.timer = 2200;
        check(!KickNow(&bots[0], &caster, "kick", memos[0]), "a bot that cannot kick takes nothing");
        check(KickNow(&bots[1], &caster, "kick", memos[1]), "the next ready bot takes the cast");
        check(!KickNow(&bots[2], &caster, "kick", memos[2]), "the rest hold theirs");
        bots[0].canCast = true;

        // The claimer's kick missed (resisted, immune to it): after the claim runs out the backup kicks.
        fakeNow += KICK_CLAIM_MS;
        spell.timer -= KICK_CLAIM_MS;
        check(!KickNow(&bots[1], &caster, "kick", memos[1]), "the claimer does not kick the same cast twice");
        check(KickNow(&bots[2], &caster, "kick", memos[2]), "the backup kicks after the miss");

        // Blood Nova and a target already done casting draw no kick at all.
        fakeNow = 400000;
        memos.assign(6, KickMemo());
        Cast(caster, spell, bloodNova, SPELL_STATE_PREPARING, 2000, 1000);
        for (std::size_t i = 0; i < bots.size(); ++i)
            check(!KickNow(&bots[i], &caster, "kick", memos[i]) && !KickStillWanted(&bots[i], &caster, 1766),
                  "nobody kicks Blood Nova");
        Cast(caster, spell, frostbolt, SPELL_STATE_DELAYED, 2500, 0);
        check(!KickStillWanted(&bots[3], &caster, 1766), "a kick queued for a Frostbolt now in flight does not run");
        draws.clear();
    }

    std::cout << "raid brain interrupt regressions passed\n";
}
