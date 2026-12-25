// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyTjsPolicy.h"
#include "TestHarness.h"

#include <cctype>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <ctime>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

using namespace Leeroy::TjsPolicy;

namespace
{
// The core's encounter states (InstanceScript.h).
enum : std::uint32_t
{
    NotStarted = 0,
    InProgress = 1,
    Fail = 2,
    Done = 3,
    Special = 4,
    ToBeDecided = 5
};

// The instance's save as the core writes it and reads it back (InstanceScript.cpp: SetHeaders, Load, GetSaveData):
// each header character, each boss state, then each persistent number, all followed by a space. SetHeaders keeps only
// a header's letters. A header that differs refuses the whole save; a boss caught in progress, failing or special
// loads as not started.
struct CoreSave
{
    std::string headers;
    std::vector<std::uint32_t> bosses = std::vector<std::uint32_t>(4, NotStarted);
    std::vector<std::uint32_t> data;

    void SetHeaders(std::string const& given)
    {
        for (char header : given)
            if (std::isalpha(static_cast<unsigned char>(header)))
                headers.push_back(header);
    }

    void SetPersistentDataCount(std::uint32_t count) { data.resize(count); }
    std::uint32_t GetPersistentData(std::uint32_t index) const { return index < data.size() ? data[index] : 0; }

    void StorePersistentData(std::uint32_t index, std::uint32_t value)
    {
        if (index < data.size())
            data[index] = value;
    }

    std::string Write() const
    {
        std::ostringstream out;
        for (char header : headers)
            out << header << ' ';
        for (std::uint32_t state : bosses)
            out << state << ' ';
        for (std::uint32_t value : data)
            out << value << ' ';
        return out.str();
    }

    bool Read(std::string const& text)
    {
        std::istringstream in(text);
        for (char header : headers)
        {
            char got = 0;
            in >> got;
            if (got != header)
                return false;
        }

        for (std::uint32_t& state : bosses)
        {
            std::uint32_t got = 0;
            in >> got;
            if (got == InProgress || got == Fail || got == Special)
                got = NotStarted;
            if (got < ToBeDecided)
                state = got;
        }

        for (std::uint32_t& value : data)
            in >> value;
        return true;
    }
};

// A fresh instance of ours, before any Load.
CoreSave Fresh()
{
    CoreSave save;
    save.SetHeaders(SaveHeader);
    DeclareSave(save);
    return save;
}

bool Near(float a, float b)
{
    return std::fabs(a - b) < 0.001f;
}
}

LEEROY_TEST(TjsPolicy_EncounterLine)
{
    CHECK_EQ(EncounterLine("mari", "engage", 0, 5, 0), "tjs_encounter boss=mari event=engage ms=0 alive=5 deaths=0");
    CHECK_EQ(EncounterLine("sha", "bounds_end", 61000, 4, 1, "figments"),
        "tjs_encounter boss=sha event=bounds_end ms=61000 alive=4 deaths=1 reason=figments");
    CHECK_EQ(EncounterLine("liu", "breath_retry", 9000, 5, 0, "no_breath"),
        "tjs_encounter boss=liu event=breath_retry ms=9000 alive=5 deaths=0 reason=no_breath");
}

// Who started a boss's fight: S1 and a full clear must show a player started Liu's, never a Serpent Warrior (62171).
LEEROY_TEST(TjsPolicy_EngagedLineNamesWho)
{
    CHECK_EQ(EngagedLine("liu", true, true, 0), "tjs_engaged boss=liu by=player entry=0");
    CHECK_EQ(EngagedLine("liu", false, true, 417), "tjs_engaged boss=liu by=pet entry=417");
    CHECK_EQ(EngagedLine("liu", false, false, 62171), "tjs_engaged boss=liu by=creature entry=62171");
}

// A lost Bubble Burst comes again in her first phase and nowhere else.
LEEROY_TEST(TjsPolicy_ALostBurstComesAgainInItsPhaseOnly)
{
    for (int i = 0; i < 16; ++i)
    {
        bool const alive = i & 1, engaged = i & 2, beaten = i & 4, washing = i & 8;
        CHECK_EQ(BurstAgain(alive, engaged, beaten, washing), i == 3);
    }
}

// A warrior sets off once: not again when it is already on its way, and never dead.
LEEROY_TEST(TjsPolicy_AWarriorLeavesOnceAndAlive)
{
    CHECK(WarriorLeaves(true, false));
    CHECK(!WarriorLeaves(true, true));
    CHECK(!WarriorLeaves(false, false));
    CHECK(!WarriorLeaves(false, true));
}

namespace
{
// A trial foe that casts as the core's UnitAI::DoCast lets it: an untriggered cast is refused during another.
struct CastingFoe
{
    bool agony;
    std::uint32_t aura = 0;
    int asked = 0;

    void DoCastSelf(std::uint32_t spell, bool triggered = false)
    {
        ++asked;
        if (agony && !triggered)
            return;

        aura = spell;
    }
};
}

namespace
{
// A map's respawns as the core keeps them under dynamic respawn. A death in a dungeon saves the creature's own time at
// once; its corpse saves that time again as it decays, and takes the object with it. A spawn no living object stands
// for comes back at the saved time. A creature loaded dead stays an object, and rises at its own time as well.
struct RespawnMap
{
    enum class State { Alive, Corpse, Dead };

    struct Spawn
    {
        RespawnMap* map;
        State state = State::Alive;
        std::uint32_t delay = 7200;
        std::time_t back = 0;
        std::time_t decays = 0;

        bool IsAlive() const { return state == State::Alive; }
        void SetRespawnDelay(std::uint32_t seconds) { delay = seconds; }
        void SetRespawnTime(std::uint32_t seconds) { back = map->now + seconds; }
    };

    static constexpr std::uint32_t CorpseDelay = 300;
    std::time_t now = 1000000;
    std::vector<std::uint32_t> spawns;
    std::map<std::uint32_t, std::time_t> saved;
    std::multimap<std::uint32_t, Spawn*> objects;
    std::map<std::uint32_t, Spawn> made;

    explicit RespawnMap(std::vector<std::uint32_t> ids) : spawns(std::move(ids)) { Load(); }
    RespawnMap(RespawnMap const&) = delete;

    std::multimap<std::uint32_t, Spawn*>& GetCreatureBySpawnIdStore() { return objects; }
    void SaveCreatureRespawnTime(std::uint32_t spawnId, std::time_t& back) { saved[spawnId] = back; }

    void Make(std::uint32_t spawnId)
    {
        Spawn spawn{ this };
        if (auto const at = saved.find(spawnId); at != saved.end())
        {
            spawn.state = State::Dead;
            spawn.back = at->second;
        }
        made[spawnId] = spawn;
        objects.emplace(spawnId, &made[spawnId]);
    }

    // A server restart: the objects go, and every spawn is made again from what was saved.
    void Load()
    {
        objects.clear();
        made.clear();
        for (std::uint32_t spawnId : spawns)
            Make(spawnId);
    }

    void Kill(std::uint32_t spawnId)
    {
        Spawn& spawn = made.at(spawnId);
        spawn.state = State::Corpse;
        spawn.decays = now + CorpseDelay;
        spawn.back = now + spawn.delay + CorpseDelay;
        saved[spawnId] = spawn.back;
    }

    void Wait(std::time_t seconds)
    {
        now += seconds;
        for (std::uint32_t spawnId : spawns)
        {
            if (auto const at = made.find(spawnId); at != made.end())
            {
                Spawn& spawn = at->second;
                if (spawn.state == State::Corpse && spawn.decays <= now)
                {
                    saved[spawnId] = spawn.back;
                    objects.erase(spawnId);
                    made.erase(at);
                }
                else if (spawn.state == State::Dead && spawn.back <= now)
                {
                    spawn.state = State::Alive;
                    saved.erase(spawnId);
                }
            }

            if (auto const due = saved.find(spawnId); !Stands(spawnId) && due != saved.end() && due->second <= now)
            {
                saved.erase(due);
                objects.erase(spawnId);
                Make(spawnId);
            }
        }
    }

    bool Stands(std::uint32_t spawnId) const { return made.count(spawnId) && made.at(spawnId).IsAlive(); }
};

constexpr std::uint32_t LibraryElite = 5402183;
constexpr std::uint32_t HauntingSha = 5402106;
constexpr std::uint32_t AYear = 31536000;
constexpr std::time_t TwoHoursAndMore = 2 * 3600 + 600;
constexpr std::time_t LongerThanAnInstance = 8 * 86400;

// Neither the hours in which their spawn rows would bring them back nor a restart does.
void CheckGone(RespawnMap& map)
{
    for (std::time_t wait : { std::time_t(10), std::time_t(RespawnMap::CorpseDelay), TwoHoursAndMore })
    {
        map.Wait(wait);
        CHECK(!map.Stands(LibraryElite));
        CHECK(!map.Stands(HauntingSha));
    }

    map.Load();
    CHECK(!map.Stands(LibraryElite));
    map.Wait(LongerThanAnInstance);
    CHECK(!map.Stands(LibraryElite));
    CHECK(!map.Stands(HauntingSha));
}
}

// The story takes its creatures for good. The bots' route kills them all before the Scroll, whose death starts it, and
// their spawn rows bring back what was killed after 2 h. Without the story they are ordinary trash.
LEEROY_TEST(TjsPolicy_WithoutTheStoryTheyComeBackAfterTwoHours)
{
    RespawnMap map({ LibraryElite, HauntingSha });
    map.Kill(LibraryElite);
    map.Wait(RespawnMap::CorpseDelay);
    CHECK(map.GetCreatureBySpawnIdStore().count(LibraryElite) == 0);
    CHECK(!map.Stands(LibraryElite));
    CHECK(map.Stands(HauntingSha));
    map.Wait(TwoHoursAndMore);
    CHECK(map.Stands(LibraryElite));
}

LEEROY_TEST(TjsPolicy_KilledBeforeTheStoryWithItsCorpseThere)
{
    RespawnMap map({ LibraryElite, HauntingSha });
    map.Kill(LibraryElite);
    map.Kill(HauntingSha);
    map.Wait(60);
    CHECK(map.GetCreatureBySpawnIdStore().count(LibraryElite) == 1);
    KeepAway(map, map.spawns, map.now, AYear);
    CheckGone(map);
}

LEEROY_TEST(TjsPolicy_KilledBeforeTheStoryWithItsCorpseGone)
{
    RespawnMap map({ LibraryElite, HauntingSha });
    map.Kill(LibraryElite);
    map.Kill(HauntingSha);
    map.Wait(3600);
    CHECK(map.GetCreatureBySpawnIdStore().empty());
    KeepAway(map, map.spawns, map.now, AYear);
    CheckGone(map);
}

// Alive, they leave with the story. One that dies first, by a blow or by the script that takes it away, has its year.
LEEROY_TEST(TjsPolicy_AliveAsTheStoryStarts)
{
    RespawnMap map({ LibraryElite, HauntingSha });
    KeepAway(map, map.spawns, map.now, AYear);
    CHECK(map.Stands(LibraryElite));
    map.Wait(1);
    map.Kill(LibraryElite);
    map.Kill(HauntingSha);
    CheckGone(map);
}

// Killed, then a restart, then the story: they are loaded dead, and such a one comes back at its own time or the saved
// one, whichever is first.
LEEROY_TEST(TjsPolicy_KilledBeforeARestartAndTheStory)
{
    RespawnMap map({ LibraryElite, HauntingSha });
    map.Kill(LibraryElite);
    map.Kill(HauntingSha);
    map.Wait(3600);
    map.Load();
    CHECK(map.GetCreatureBySpawnIdStore().count(LibraryElite) == 1);
    KeepAway(map, map.spawns, map.now, AYear);
    CheckGone(map);
}

// Loaded again right after the story started, before anything else was saved: the year is what counts.
LEEROY_TEST(TjsPolicy_AfterAReloadTheSavedYearCounts)
{
    RespawnMap map({ LibraryElite, HauntingSha });
    map.Kill(LibraryElite);
    map.Wait(3600);
    std::time_t const told = map.now;
    KeepAway(map, map.spawns, map.now, AYear);
    map.Load();
    for (std::uint32_t spawnId : map.spawns)
    {
        CHECK(map.saved.count(spawnId) == 1);
        CHECK(map.saved[spawnId] == told + std::time_t(AYear));
    }
    CheckGone(map);
}

// S7 (a) stalled on this: Agony is being cast 1.5 s of every 2 s, and a first hit that landed then got no Intensity for
// the whole fight. It comes with that hit whatever the foe is casting, and Agony goes on.
LEEROY_TEST(TjsPolicy_TheFirstHitBringsIntensityDuringAgony)
{
    CastingFoe foe{ true };
    bool fighting = false;
    TakeUpIntensity(foe, 113316, fighting, false);
    CHECK_EQ(foe.aura, 113316u);
    CHECK(foe.agony);
    CHECK(fighting);

    TakeUpIntensity(foe, 113316, fighting, false);  // once a fight
    CHECK_EQ(foe.asked, 1);

    CastingFoe idle{ false };
    fighting = false;
    TakeUpIntensity(idle, 113316, fighting, true);  // it has it already
    CHECK_EQ(idle.asked, 0);
    TakeUpIntensity(idle, 113316, fighting, false);
    CHECK_EQ(idle.aura, 113316u);
}

LEEROY_TEST(TjsPolicy_LiuAtTheSeventeenthKill)
{
    CHECK(LiuAfterKills == 17);
    CHECK(!LiuDue(0));
    CHECK(!LiuDue(9));
    CHECK(!LiuDue(16));
    CHECK(LiuDue(17));
}

// Liu is a summon: a restart loses her, and only the save knows she came.
LEEROY_TEST(TjsPolicy_LiuResummonedOnlyWhenSummonedAndNotDone)
{
    CHECK(ResummonLiu(true, false));
    CHECK(!ResummonLiu(true, true));
    CHECK(!ResummonLiu(false, false));
    CHECK(!ResummonLiu(false, true));
}

LEEROY_TEST(TjsPolicy_TwinDoorNeedsBoth)
{
    CHECK(!TwinDoorOpen(false, false, false));
    CHECK(!TwinDoorOpen(true, false, false));
    CHECK(!TwinDoorOpen(false, true, false));
    CHECK(TwinDoorOpen(true, true, false));
}

// M15: Liu's fight shuts the twin door behind the group.
LEEROY_TEST(TjsPolicy_TwinDoorShutsForLiu)
{
    CHECK(!TwinDoorOpen(true, true, true));
    CHECK(!TwinDoorOpen(true, false, true));
}

LEEROY_TEST(TjsPolicy_OtherDoorsFollowTheirBosses)
{
    CHECK(!ExitsOpen(false, false));
    CHECK(!ExitsOpen(true, false));
    CHECK(!ExitsOpen(false, true));
    CHECK(ExitsOpen(true, true));

    CHECK(!ShaDoorOpen(false, false));
    CHECK(ShaDoorOpen(true, false));
    CHECK(!ShaDoorOpen(true, true));

    CHECK(MariDoorOpen(false));
    CHECK(!MariDoorOpen(true));
}

// S2: a restart with Mari and Lorewalker done and 9 of the 17 courtyard adds dead; then the rest come.
LEEROY_TEST(TjsPolicy_SaveDataRoundTrips)
{
    CoreSave before = Fresh();
    before.bosses = { Done, Done, NotStarted, NotStarted };
    SaveCourtyardKills(before, 9);

    CoreSave after = Fresh();
    CHECK(after.Read(before.Write()));
    CHECK(after.bosses == before.bosses);
    CHECK_EQ(SavedCourtyardKills(after), 9u);
    CHECK(!SavedLiuSummoned(after));
    CHECK(!ResummonLiu(SavedLiuSummoned(after), after.bosses[BossLiu] == Done));

    std::uint32_t kills = SavedCourtyardKills(after);
    while (!LiuDue(kills))
        ++kills;
    CHECK_EQ(kills, 17u);
    SaveCourtyardKills(after, kills);
    SaveLiuSummoned(after);

    // A second restart before Liu dies brings her back; one after her death does not.
    CoreSave again = Fresh();
    CHECK(again.Read(after.Write()));
    CHECK_EQ(SavedCourtyardKills(again), 17u);
    CHECK(ResummonLiu(SavedLiuSummoned(again), again.bosses[BossLiu] == Done));

    again.bosses[BossLiu] = Done;
    CoreSave last = Fresh();
    CHECK(last.Read(again.Write()));
    CHECK(!ResummonLiu(SavedLiuSummoned(last), last.bosses[BossLiu] == Done));

    // A boss caught in progress loads as not started.
    CoreSave mid = Fresh();
    mid.bosses = { Done, InProgress, NotStarted, NotStarted };
    CoreSave read = Fresh();
    CHECK(read.Read(mid.Write()));
    CHECK_EQ(read.bosses[BossLorewalker], static_cast<std::uint32_t>(NotStarted));
}

// The door comes from the loaded boss states, the core's own path, so a restart cannot lose it.
LEEROY_TEST(TjsPolicy_TwinDoorAppliedOnLoad)
{
    CoreSave before = Fresh();
    before.bosses = { Done, Done, NotStarted, NotStarted };
    CoreSave after = Fresh();
    CHECK(after.Read(before.Write()));
    CHECK(TwinDoorOpen(after.bosses[BossMari] == Done, after.bosses[BossLorewalker] == Done,
        after.bosses[BossLiu] == InProgress));
    CHECK(ExitsOpen(after.bosses[BossMari] == Done, after.bosses[BossLorewalker] == Done));
}

// pandaria's save ("T J S", the four states, its door, its Liu) is refused whole: nothing of it lands in our numbers.
// The core keeps only a header's letters, so ours is all letters and longer than pandaria's (Codex P1 on #696).
LEEROY_TEST(TjsPolicy_OldSaveStringIsRejected)
{
    CHECK_EQ(Fresh().headers, std::string(SaveHeader));
    CHECK(Fresh().headers != "TJS");
    CoreSave after = Fresh();
    CHECK(!after.Read("T J S 3 3 3 0 3 3"));
    CHECK(after.bosses == std::vector<std::uint32_t>(4, NotStarted));
    CHECK_EQ(SavedCourtyardKills(after), 0u);
    CHECK(!SavedLiuSummoned(after));
}

LEEROY_TEST(TjsPolicy_IsWipeOnlyWithNobodyAlive)
{
    CHECK(IsWipe(0));
    CHECK(!IsWipe(1));
    CHECK(!IsWipe(5));
}

LEEROY_TEST(TjsPolicy_ForcedVariantWins)
{
    CHECK(PickVariant(0, 0) == Variant::Suns);
    CHECK(PickVariant(1, 0) == Variant::Trial);
    CHECK(PickVariant(0, 2) == Variant::Trial);
    CHECK(PickVariant(1, 1) == Variant::Suns);
    CHECK(PickVariant(1, 2) == Variant::Trial);
    CHECK(PickVariant(0, 1) == Variant::Suns);
    CHECK(PickVariant(1, 7) == Variant::Trial); // an unknown forcing is no forcing
}

// M6: the observer reads the story told in the forcing's numbers, 0 being none told yet, so a forced run reads its
// own forcing back whatever the roll.
LEEROY_TEST(TjsPolicy_ToldVariantReadsAsItsForcing)
{
    std::uint32_t const suns = static_cast<std::uint32_t>(ForcedVariant::Suns);
    std::uint32_t const trial = static_cast<std::uint32_t>(ForcedVariant::Trial);
    CHECK_EQ(ToldVariant(Variant::Suns), suns);
    CHECK_EQ(ToldVariant(Variant::Trial), trial);
    for (std::uint32_t roll : { 0u, 1u })
        for (std::uint32_t forced : { suns, trial })
            CHECK_EQ(ToldVariant(PickVariant(roll, forced)), forced);
}

// N-M2: pandaria's GetPositionWithDistInOrientation, with no combat reach.
LEEROY_TEST(TjsPolicy_AheadAddsNoReach)
{
    auto const [x, y] = Ahead(0.0f, 0.0f, 0.0f, 18.0f);
    CHECK(Near(x, 18.0f));
    CHECK(Near(y, 0.0f));

    auto const [x2, y2] = Ahead(900.559f, -2620.396f, 1.5707964f, 15.0f); // pi / 2
    CHECK(Near(x2, 900.559f));
    CHECK(Near(y2, -2620.396f + 15.0f));
}

// N3-I1: the facing per volley and pandaria's order.
LEEROY_TEST(TjsPolicy_HydroFacingPerPhase)
{
    CHECK(Near(HydroFacing(static_cast<std::uint32_t>(HydroPhase::Bottom)), 1.23f));
    CHECK(Near(HydroFacing(static_cast<std::uint32_t>(HydroPhase::Right)), 3.55f));
    CHECK(Near(HydroFacing(static_cast<std::uint32_t>(HydroPhase::Left)), 5.25f));
    CHECK(Near(HydroFacing(0), 1.23f));
    CHECK(NextHydroPhase(static_cast<std::uint32_t>(HydroPhase::Bottom)) == HydroPhase::Left);
    CHECK(NextHydroPhase(static_cast<std::uint32_t>(HydroPhase::Left)) == HydroPhase::Right);
    CHECK(NextHydroPhase(static_cast<std::uint32_t>(HydroPhase::Right)) == HydroPhase::Bottom);
}

LEEROY_TEST(TjsPolicy_ScriptedKillPicksTheRightKiller)
{
    CHECK_EQ(Killer(7, { 3, 7, 9 }), 7u);
    CHECK_EQ(Killer(7, { 3, 9 }), 3u); // the recipient is gone or dead
    CHECK_EQ(Killer(0, { 9, 3 }), 9u);
    CHECK_EQ(Killer(7, {}), 0u);
    CHECK_EQ(Killer(0, {}), 0u);
}

// Review focus 1: a member dead before Bounds of Reality gets no figment, so Bounds can end.
LEEROY_TEST(TjsPolicy_FigmentsOnlyForLivingMembers)
{
    CHECK_EQ(FigmentCount({ true, true, true, true, true }), 5u);
    CHECK_EQ(FigmentCount({ true, false, true, true, true }), 4u);
    CHECK_EQ(FigmentCount({ false, false }), 0u);
    CHECK_EQ(FigmentCount({}), 0u);
}

// The last figment's death ends the Bounds, once.
LEEROY_TEST(TjsPolicy_BoundsEndWithTheirLastFigment)
{
    BoundsWave wave;
    wave.Begin(3);
    std::uint32_t const now = wave.Generation();
    CHECK(!wave.AuraUp());
    CHECK(!wave.FigmentDied(now));
    CHECK(!wave.FigmentDied(now));
    CHECK(wave.FigmentDied(now));
    CHECK(!wave.AuraExpired());
    CHECK(!wave.FigmentDied(now));
}

// 117665 is channeled: its aura goes up an update after the cast, and the figments can all be dead by then.
LEEROY_TEST(TjsPolicy_BoundsEndAsTheyGoUpWithEveryFigmentDead)
{
    BoundsWave wave;
    wave.Begin(2);
    CHECK(!wave.FigmentDied(wave.Generation()));
    CHECK(!wave.FigmentDied(wave.Generation())); // no aura to take off yet
    CHECK(wave.AuraUp());
    CHECK(!wave.AuraExpired());

    wave.Begin(2);
    CHECK(!wave.FigmentDied(wave.Generation()));
    CHECK(!wave.AuraUp());
    CHECK(wave.FigmentDied(wave.Generation()));
}

// Bounds that run out do it once, and a figment's death after that ends nothing. Without a figment they run out too.
LEEROY_TEST(TjsPolicy_BoundsRunOut)
{
    BoundsWave wave;
    wave.Begin(2);
    CHECK(!wave.AuraUp());
    CHECK(!wave.FigmentDied(wave.Generation()));
    CHECK(wave.AuraExpired());
    CHECK(!wave.AuraExpired());
    CHECK(!wave.FigmentDied(wave.Generation()));

    wave.Begin(0);
    CHECK(!wave.AuraUp());
    CHECK(wave.AuraExpired());
}

// He dies or evades between the cast and the aura: neither the aura nor a figment ends anything after that.
LEEROY_TEST(TjsPolicy_ClearedBoundsEndNothing)
{
    BoundsWave wave;
    wave.Begin(1);
    std::uint32_t const old = wave.Generation();
    wave.Clear();
    CHECK(!wave.FigmentDied(old));
    CHECK(!wave.AuraUp());
    CHECK(!wave.AuraExpired());

    wave.Begin(1);
    CHECK(wave.Generation() != old);
    CHECK(!wave.AuraUp());
    CHECK(!wave.FigmentDied(old));
    CHECK(wave.FigmentDied(wave.Generation()));
}

// Finding 11: the dry walkway at 174.698 and its slopes to 174.74 are spared; the pools are not.
LEEROY_TEST(TjsPolicy_WashAwaySparesTheWalkway)
{
    CHECK(OutOfPool(174.698f));
    CHECK(OutOfPool(174.74f));
    CHECK(!OutOfPool(174.157f));
    CHECK(!OutOfPool(170.2f));
}

LEEROY_TEST(TjsPolicy_CorruptedWatersHitsOnlyThePool)
{
    for (float z : { 174.157f, 174.05f, 174.40f })
    {
        CHECK(InWadingPool(z, 10.0f, true));
        CHECK(InWadingPool(z, 10.0f, false));
    }
    CHECK(InLowerPool(170.189f, 25.0f));

    CHECK(!InWadingPool(174.698f, 10.0f, true));
    CHECK(!InLowerPool(174.698f, 10.0f));
    CHECK(!InWadingPool(170.93f, 10.0f, true));
    CHECK(!InLowerPool(170.93f, 10.0f));

    // pandaria's reach: 20 yd in front of the room's centre, 14 behind it, 30 for the lower pool.
    CHECK(InWadingPool(174.16f, 19.9f, true));
    CHECK(!InWadingPool(174.16f, 20.1f, true));
    CHECK(InWadingPool(174.16f, 13.9f, false));
    CHECK(!InWadingPool(174.16f, 14.1f, false));
    CHECK(InLowerPool(170.2f, 29.9f));
    CHECK(!InLowerPool(170.2f, 30.1f));
}

// Each fountain trigger's water lands at its own foot, on the wading floor.
LEEROY_TEST(TjsPolicy_LivingWaterLandsInThePool)
{
    struct Case
    {
        Point trigger;
        Point foot;
    };
    Case const cases[] = {
        { { 1059.94f, -2581.65f, 176.14f }, { 1055.74f, -2574.84f, 174.17f } },
        { { 1023.31f, -2569.70f, 176.034f }, { 1030.78f, -2566.83f, 174.17f } },
        { { 1022.74f, -2544.29f, 173.776f }, { 1029.37f, -2548.76f, 174.21f } },
        { { 1075.23f, -2561.33f, 173.876f }, { 1067.23f, -2561.13f, 174.15f } },
    };
    std::set<std::pair<float, float>> feet;
    for (Case const& c : cases)
    {
        Point const got = WaterFoot(c.trigger.x, c.trigger.y);
        CHECK(Near(got.x, c.foot.x));
        CHECK(Near(got.y, c.foot.y));
        CHECK(Near(got.z, c.foot.z));
        CHECK(InWadingPool(got.z, 0.0f, true));
        feet.insert({ got.x, got.y });
    }
    CHECK_EQ(feet.size(), std::size_t(4));
}

// I14: the instance corrupts Zao itself at the fifth Haunting Sha.
// F-K: a restart brings the Scroll back dead; only a story that has not started may have it back.
LEEROY_TEST(TjsPolicy_ScrollComesBackOnlyBeforeTheStory)
{
    CHECK(ScrollComesBack(true, NotStarted));
    CHECK(ScrollComesBack(true, Fail));
    CHECK(!ScrollComesBack(true, InProgress));
    CHECK(!ScrollComesBack(true, Done));
    CHECK(!ScrollComesBack(false, NotStarted));
}

// C1 (re-review r2 N2): the Scroll's return names its path, in the numbers GetData(DATA_SCROLL_BACK_PATH) reads.
LEEROY_TEST(TjsPolicy_ScrollBackLineNamesItsPath)
{
    CHECK_EQ(ScrollBackLine(ScrollBack::Object), "tjs_scroll_back path=object");
    CHECK_EQ(ScrollBackLine(ScrollBack::SpawnId), "tjs_scroll_back path=spawn_id");
    CHECK_EQ(static_cast<std::uint32_t>(ScrollBack::None), 0u);
    CHECK_EQ(static_cast<std::uint32_t>(ScrollBack::Object), 1u);
    CHECK_EQ(static_cast<std::uint32_t>(ScrollBack::SpawnId), 2u);
}

LEEROY_TEST(TjsPolicy_ZaoCorruptsAtTheFifthSha)
{
    CHECK(!ZaoCorruptsAt(0));
    CHECK(!ZaoCorruptsAt(4));
    CHECK(ZaoCorruptsAt(5));
}

// I11: whichever foe dies first, the other holds the loot.
LEEROY_TEST(TjsPolicy_TrialLootOnTheSecondFoe)
{
    CHECK_EQ(TrialLootHolder(StrifeEntry), PerilEntry);
    CHECK_EQ(TrialLootHolder(PerilEntry), StrifeEntry);
    CHECK_EQ(StrifeEntry, 59051u);
    CHECK_EQ(PerilEntry, 59726u);
}

LEEROY_TEST(TjsPolicy_MariKeepsHerReach)
{
    CHECK(Near(MariReach, 16.5f));
}

// C6: what each fight leaves on players, from the converted rows: the aura effects of the boss's and its summons'
// spells whose targets reach a player. Mari: Sha Residue's pool, the fountain's Corrupted Waters and Dry. Lorewalker:
// none, every spell of his story is on its caster or only deals damage. Liu: both Serpent Strikes' bleeds. The Sha:
// Touch of Nothingness and the figment's Draw Doubt on its member. Trash auras (Serrated Slash, Songbird Serenade,
// Shadows of Doubt, Shattered Resolve) are no boss's, and the buffs a kill gives are never taken back.
LEEROY_TEST(TjsPolicy_QuickKillFreesEveryone)
{
    auto set = [](std::vector<std::uint32_t> const& v) { return std::set<std::uint32_t>(v.begin(), v.end()); };
    CHECK(set(PlayerAuras(BossMari)) == std::set<std::uint32_t>({ 106653, 115167, 128437 }));
    CHECK(PlayerAuras(BossLorewalker).empty());
    CHECK(set(PlayerAuras(BossLiu)) == std::set<std::uint32_t>({ 106823, 106841 }));
    CHECK(set(PlayerAuras(BossSha)) == std::set<std::uint32_t>({ 106113, 106290 }));
    CHECK(PlayerAuras(4).empty());
    CHECK(PlayerAuras(99).empty());

    CHECK(set(DoneBuffs()) == std::set<std::uint32_t>({ 122714, 121483, 118714 }));
    for (std::uint32_t boss = 0; boss < 4; ++boss)
        for (std::uint32_t aura : PlayerAuras(boss))
            CHECK(!set(DoneBuffs()).count(aura));
}
