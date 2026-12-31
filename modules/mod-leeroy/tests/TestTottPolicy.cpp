// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyTottPolicy.h"
#include "TestHarness.h"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <fstream>
#include <iterator>
#include <map>
#include <regex>
#include <set>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

using namespace Leeroy::Tott;

namespace
{
// The core's persistent data, as InstanceScript keeps it (InstanceScript.h: a store past the count is refused, a read
// past it is 0), writes it (each number and a space) and reads it back (as many numbers as the count).
struct CoreSave
{
    std::vector<std::uint32_t> data;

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
        for (std::uint32_t value : data)
            out << value << ' ';
        return out.str();
    }

    void Read(std::string const& text)
    {
        std::istringstream in(text);
        for (std::uint32_t& value : data)
            in >> value;
    }
};
}

LEEROY_TEST(TottPolicy_EncounterLine)
{
    CHECK_EQ(EncounterLine("ulthok", "engage", 0, 5, 0),
        "tott_encounter boss=ulthok event=engage ms=0 alive=5 deaths=0");
    CHECK_EQ(EncounterLine("ozumat", "done", 96000, 4, 1),
        "tott_encounter boss=ozumat event=done ms=96000 alive=4 deaths=1");
}

// The opening events only move forward, as CPP's triggers do, and Ulthok comes down only right after the defense system.
LEEROY_TEST(TottPolicy_ProgressMovesForwardOnly)
{
    CHECK(ProgressMayMove(Progress::None, Progress::FirstInvaders));
    CHECK(ProgressMayMove(Progress::None, Progress::Gauntlet)); // past the first invaders without their trigger
    CHECK(ProgressMayMove(Progress::FirstInvaders, Progress::Gauntlet));
    CHECK(ProgressMayMove(Progress::Gauntlet, Progress::DefenseSystem));
    CHECK(ProgressMayMove(Progress::DefenseSystem, Progress::UlthokArrived));
    CHECK(ProgressMayMove(Progress::DefenseSystem, Progress::NeptulonIntro));
    CHECK(ProgressMayMove(Progress::UlthokArrived, Progress::NeptulonIntro));
    CHECK(!ProgressMayMove(Progress::Gauntlet, Progress::Gauntlet));
    CHECK(!ProgressMayMove(Progress::Gauntlet, Progress::FirstInvaders));
    CHECK(!ProgressMayMove(Progress::Gauntlet, Progress::UlthokArrived));
    CHECK(!ProgressMayMove(Progress::NeptulonIntro, Progress::UlthokArrived));
    CHECK(!ProgressMayMove(Progress::FirstInvaders, Progress::None));
}

LEEROY_TEST(TottPolicy_SavedProgressOutOfRangeIsNone)
{
    CHECK(ProgressOf(0) == Progress::None);
    CHECK(ProgressOf(3) == Progress::DefenseSystem);
    CHECK(ProgressOf(5) == Progress::NeptulonIntro);
    CHECK(ProgressOf(6) == Progress::None);
    CHECK(ProgressOf(4294967295u) == Progress::None);
}

// Ulthok breaks through the ceiling once Naz'jar is dead and the defense system was used, and only once.
LEEROY_TEST(TottPolicy_UlthokNeedsNazjarAndTheDefenseSystem)
{
    CHECK(CanSummonUlthok(true, Progress::DefenseSystem));
    CHECK(!CanSummonUlthok(false, Progress::DefenseSystem));
    CHECK(!CanSummonUlthok(true, Progress::Gauntlet));
    CHECK(!CanSummonUlthok(true, Progress::UlthokArrived));
    CHECK(!CanSummonUlthok(true, Progress::NeptulonIntro));
}

// Door 4 opens on the fourth Tainted Sentry's death, and the count stops there.
LEEROY_TEST(TottPolicy_DoorFourOpensAtTheFourthSentry)
{
    CHECK(!DoorFourOpen(0));
    CHECK(!DoorFourOpen(3));
    CHECK(DoorFourOpen(4));
    CHECK_EQ(SentryDied(0), 1u);
    CHECK_EQ(SentryDied(3), 4u);
    CHECK_EQ(SentryDied(4), 4u);
    CHECK_EQ(SentryDied(4294967295u), 4u);
}

// The instance's save, written and read back the way the core does: each event's progress and each count of dead
// sentries comes back as it went in, and the save holds the progress first.
LEEROY_TEST(TottPolicy_SaveDataRoundTrips)
{
    for (Progress progress : { Progress::None, Progress::FirstInvaders, Progress::Gauntlet, Progress::DefenseSystem,
        Progress::UlthokArrived, Progress::NeptulonIntro })
        for (std::uint32_t dead = 0; dead <= 4; ++dead)
        {
            CoreSave before;
            DeclareSave(before);
            SaveProgress(before, progress);
            SaveSentriesDead(before, dead);

            CoreSave after;
            DeclareSave(after);
            after.Read(before.Write());
            CHECK(SavedProgress(after) == progress);
            CHECK_EQ(SavedSentriesDead(after), dead);
        }

    CoreSave save;
    DeclareSave(save);
    SaveProgress(save, Progress::DefenseSystem);
    SaveSentriesDead(save, 4);
    CHECK_EQ(save.Write(), std::string("3 4 "));

    // A store that has not declared its count keeps nothing.
    CoreSave undeclared;
    SaveProgress(undeclared, Progress::Gauntlet);
    CHECK(SavedProgress(undeclared) == Progress::None);
}

// What a restart puts back from the save: the event index and the dead sentries go in as the numbers the instance
// stores, the boss states as they load.
LEEROY_TEST(TottPolicy_RestartPutsBackTheLayout)
{
    auto restart = [](Progress progress, bool nazjarDone, bool ulthokDone, bool ozumatDone, std::uint32_t sentries)
    {
        std::uint32_t const stored = static_cast<std::uint32_t>(progress);
        return Restart(ProgressOf(stored), nazjarDone, ulthokDone, ozumatDone, sentries);
    };

    Layout const fresh = restart(Progress::None, false, false, false, 0);
    CHECK(!fresh.defenseUsable);
    CHECK(!fresh.corridorOpen);
    CHECK(!fresh.coralBroken);
    CHECK(!fresh.ulthokAtHome);
    CHECK(fresh.wingSpawned);
    CHECK(!fresh.doorFourOpen);

    Layout const nazjarDead = restart(Progress::Gauntlet, true, false, false, 0);
    CHECK(nazjarDead.defenseUsable);
    CHECK(!nazjarDead.corridorOpen);

    // A restart between the defense system and Ulthok: the console is spent, the way on is open, and Ulthok is still
    // to come through the ceiling at his trigger.
    Layout const beforeUlthok = restart(Progress::DefenseSystem, true, false, false, 0);
    CHECK(!beforeUlthok.defenseUsable);
    CHECK(beforeUlthok.corridorOpen);
    CHECK(!beforeUlthok.coralBroken);
    CHECK(!beforeUlthok.ulthokAtHome);
    CHECK(CanSummonUlthok(true, ProgressOf(static_cast<std::uint32_t>(Progress::DefenseSystem))));

    Layout const ulthokWaits = restart(Progress::UlthokArrived, true, false, false, 0);
    CHECK(ulthokWaits.ulthokAtHome);
    CHECK(ulthokWaits.coralBroken);
    CHECK(ulthokWaits.corridorOpen);

    // Past Neptulon's greeting with Ulthok still alive: he stays, and so does the hole he made.
    Layout const ulthokSkipped = restart(Progress::NeptulonIntro, true, false, false, 2);
    CHECK(ulthokSkipped.ulthokAtHome);
    CHECK(ulthokSkipped.coralBroken);
    CHECK(ulthokSkipped.wingSpawned);
    CHECK(!ulthokSkipped.doorFourOpen);

    Layout const ulthokDead = restart(Progress::NeptulonIntro, true, true, false, 3);
    CHECK(!ulthokDead.ulthokAtHome);
    CHECK(ulthokDead.wingSpawned);

    // After the sentries: door 4 stays open and the corruptions stay gone.
    Layout const sentriesDead = restart(Progress::NeptulonIntro, true, true, false, 4);
    CHECK(sentriesDead.doorFourOpen);
    CHECK(!sentriesDead.wingSpawned);

    Layout const ozumatDead = restart(Progress::NeptulonIntro, true, true, true, 0);
    CHECK(ozumatDead.doorFourOpen);
    CHECK(!ozumatDead.wingSpawned);
}

// Naz'jar raises her shield at 60% and again at 30%, and can't die before both, nor while one is up.
LEEROY_TEST(TottPolicy_NazjarShieldsAt60And30)
{
    CHECK_EQ(NazjarShieldAt(0), 60u);
    CHECK_EQ(NazjarShieldAt(1), 30u);
    CHECK_EQ(NazjarShieldAt(2), 0u);
    CHECK_EQ(NazjarShieldAt(9), 0u);
    CHECK(!NazjarMayDie(0, false));
    CHECK(!NazjarMayDie(1, false));
    CHECK(!NazjarMayDie(2, true));
    CHECK(NazjarMayDie(2, false));
}

LEEROY_TEST(TottPolicy_UlthokSqueezeNeverTheTank)
{
    std::vector<Member> const party = {
        { .tank = true }, {}, { .alive = false }, { .charmed = true }, { .engaged = false }, {}
    };
    CHECK(SqueezeCandidates(party) == std::vector<std::size_t>({ 1, 5 }));
    CHECK(SqueezeCandidates({ { .tank = true } }).empty());
    CHECK(SqueezeCandidates({}).empty());
}

// Erunak never drops below half his health: a hit that would take him past half stops there, and half is his release.
LEEROY_TEST(TottPolicy_GhurshaReleasesAt50)
{
    CHECK_EQ(ErunakFloor(1000), 500u);
    CHECK_EQ(ErunakFloor(1001), 501u);
    CHECK_EQ(CappedDamage(600, ErunakFloor(1000), 300), 100u);
    CHECK_EQ(CappedDamage(500, ErunakFloor(1000), 300), 0u);
    CHECK_EQ(CappedDamage(1000, ErunakFloor(1000), 300), 300u);
    CHECK_EQ(CappedDamage(400, ErunakFloor(1000), 300), 0u);
    CHECK(!ErunakReleased(501, 1000));
    CHECK(ErunakReleased(500, 1000));
    CHECK(ErunakReleased(0, 1000));
}

LEEROY_TEST(TottPolicy_EnslaveEndsAtHalfHealthOrTwentySeconds)
{
    CHECK(!EnslaveEnds(0, 100.0f));
    CHECK(!EnslaveEnds(19999, 50.1f));
    CHECK(EnslaveEnds(20000, 100.0f));
    CHECK(EnslaveEnds(1000, 50.0f));
    CHECK(EnslaveEnds(1000, 0.0f));
}

// Half health counts only before the time is up, and a member who died, left or lost the charm was not broken free.
LEEROY_TEST(TottPolicy_EnslaveEndNamesItsReason)
{
    CHECK(EnslaveEndOf(0, {}) == EnslaveEnd::None);
    CHECK(EnslaveEndOf(19999, { .healthPct = 50.1f }) == EnslaveEnd::None);
    CHECK(EnslaveEndOf(19999, { .healthPct = 50.0f }) == EnslaveEnd::Half);
    CHECK(EnslaveEndOf(1000, { .healthPct = 12.5f }) == EnslaveEnd::Half);
    CHECK(EnslaveEndOf(20000, {}) == EnslaveEnd::Timer);
    CHECK(EnslaveEndOf(20000, { .healthPct = 40.0f }) == EnslaveEnd::Timer);
    CHECK(EnslaveEndOf(1000, { .alive = false, .charmed = false, .healthPct = 0.0f }) == EnslaveEnd::Died);
    CHECK(EnslaveEndOf(20000, { .alive = false, .charmed = false, .healthPct = 0.0f }) == EnslaveEnd::Died);
    CHECK(EnslaveEndOf(1000, { .here = false }) == EnslaveEnd::Left);
    CHECK(EnslaveEndOf(1000, { .charmed = false }) == EnslaveEnd::CharmGone);
    CHECK(EnslaveEndOf(1000, { .charmed = false, .healthPct = 30.0f }) == EnslaveEnd::CharmGone);
}

// It ends in exactly the updates in which it ended before it had a reason.
LEEROY_TEST(TottPolicy_EnslaveEndKeepsItsMoment)
{
    for (std::uint32_t ms : { 0u, 1000u, 19999u, 20000u, 20050u })
        for (float hp : { 100.0f, 50.1f, 50.0f, 0.5f })
            CHECK((EnslaveEndOf(ms, { .healthPct = hp }) != EnslaveEnd::None) == EnslaveEnds(ms, hp));
}

LEEROY_TEST(TottPolicy_EnslaveLine)
{
    CHECK_EQ(EnslaveLine(4, 100.0f), std::string("tott_enslave player=4 hp=100.00"));
    CHECK_EQ(EnslaveLine(9, 45.049f), std::string("tott_enslave player=9 hp=45.05"));
}

LEEROY_TEST(TottPolicy_EnslaveEndLine)
{
    CHECK_EQ(EnslaveEndLine(4, 12034, { .healthPct = 49.873f }, EnslaveEnd::Half),
        std::string("tott_enslave_end player=4 ms=12034 hp=49.87 why=half"));
    CHECK_EQ(EnslaveEndLine(9, 20012, { .healthPct = 96.3f }, EnslaveEnd::Timer),
        std::string("tott_enslave_end player=9 ms=20012 hp=96.30 why=timer"));
    CHECK_EQ(EnslaveEndLine(9, 20012, { .healthPct = 100.0f }, EnslaveEnd::Reset),
        std::string("tott_enslave_end player=9 ms=20012 hp=100.00 why=reset"));
    CHECK_EQ(EnslaveEndLine(9, 700, { .alive = false, .healthPct = 0.0f }, EnslaveEnd::Died),
        std::string("tott_enslave_end player=9 ms=700 hp=0.00 why=died"));
    CHECK_EQ(EnslaveEndLine(9, 700, { .healthPct = 7.049f }, EnslaveEnd::GhurshaDead),
        std::string("tott_enslave_end player=9 ms=700 hp=7.05 why=ghursha_dead"));
    CHECK_EQ(EnslaveEndLine(9, 700, { .charmed = false }, EnslaveEnd::CharmGone),
        std::string("tott_enslave_end player=9 ms=700 hp=100.00 why=charm_gone"));
    CHECK_EQ(EnslaveEndLine(9, 700, { .here = false }, EnslaveEnd::Left),
        std::string("tott_enslave_end player=9 ms=700 hp=- why=left"));
}

// Enslave takes a non-tank, and only while someone else would stay free (alive and not charmed): the charm alone can't
// wipe the party.
LEEROY_TEST(TottPolicy_EnslaveNeverTheLastFreeMember)
{
    CHECK(EnslaveCandidates({ { .tank = true }, {} }) == std::vector<std::size_t>({ 1 }));
    CHECK(EnslaveCandidates({ { .tank = true }, {}, {} }) == std::vector<std::size_t>({ 1, 2 }));
    CHECK(EnslaveCandidates({ { .tank = true, .alive = false }, {} }).empty());
    CHECK(EnslaveCandidates({ { .tank = true, .charmed = true }, {} }).empty());
    CHECK(EnslaveCandidates({ { .tank = true }, { .charmed = true }, { .alive = false } }).empty());
    CHECK(EnslaveCandidates({ { .tank = true }, { .engaged = false }, { .charmed = true } }).empty());
    CHECK(EnslaveCandidates({ { .tank = true }, {}, { .engaged = false } }) == std::vector<std::size_t>({ 1 }));
}

// Absorb Magic takes all of a hit with any magic in it, and heals him by that much; weapons go through.
LEEROY_TEST(TottPolicy_AbsorbMagicHealsWhatItAbsorbs)
{
    CHECK_EQ(AbsorbMagicHeal(1000, 1), 0u);
    CHECK_EQ(AbsorbMagicHeal(1000, 4), 1000u);
    CHECK_EQ(AbsorbMagicHeal(1000, 32), 1000u);
    CHECK_EQ(AbsorbMagicHeal(1000, 33), 1000u);
    CHECK_EQ(AbsorbMagicHeal(1000, 64), 1000u);
    CHECK_EQ(AbsorbMagicHeal(0, 4), 0u);
}

// Ozumat stops at 1 health: the blow that would kill him ends the fight instead.
LEEROY_TEST(TottPolicy_OzumatCannotDieBeforeDone)
{
    CHECK_EQ(CappedDamage(10, 1, 100), 9u);
    CHECK_EQ(CappedDamage(1, 1, 100), 0u);
    CHECK_EQ(CappedDamage(100, 1, 10), 10u);
    CHECK(!OzumatBeaten(100, 99));
    CHECK(OzumatBeaten(100, 100));
    CHECK(OzumatBeaten(1, 1));
}

namespace
{
// A Blight of Ozumat that a member stands in from one moment to another; its pulses come `phase` ms after the full and
// the half second.
struct Blight
{
    std::uint32_t phase = 0;
    std::uint32_t from = 0;
    std::uint32_t to = 0;
};

// What a member takes in these Blights, one point a stack and tick, with the marks as our core keeps them: another
// Blight's mark replaces the one that is there, it ticks first after a second, and it stays six seconds past its last
// pulse. `late` is by how much each second pulse comes late, as a busy world's do.
std::vector<unsigned> TicksIn(std::vector<Blight> const& blights, std::uint32_t untilMs, std::uint32_t late = 0)
{
    std::vector<unsigned> ticks;
    std::size_t whose = blights.size();
    unsigned stacks = 0;
    std::uint32_t fedAt = 0;
    std::uint32_t tickAt = 0;
    for (std::uint32_t now = 0; now < untilMs; now += 10)
    {
        if (stacks && now - fedAt >= 6000)
            stacks = 0;

        if (stacks && now == tickAt)
        {
            ticks.push_back(stacks);
            tickAt += 1000;
        }

        for (std::size_t i = 0; i < blights.size(); ++i)
        {
            auto const& [phase, from, to] = blights[i];
            std::uint32_t const into = (now + 1000 - phase) % 1000;
            if (now < std::max(from, phase) || now >= to || (into != 0 && into != BlightPulseMs + late))
                continue;

            bool const own = stacks && whose == i;
            BlightPulse const pulse = BlightPulseOn(stacks != 0, own, now - fedAt);
            if (pulse == BlightPulse::LeavesOut)
                continue;

            if (!own && (!stacks || pulse == BlightPulse::Marks))
            {
                stacks = 0;
                tickAt = now + 1000;
            }

            ++stacks;
            whose = i;
            fedAt = now;
        }
    }
    return ticks;
}

unsigned Sum(std::vector<unsigned> const& ticks)
{
    unsigned sum = 0;
    for (unsigned const tick : ticks)
        sum += tick;
    return sum;
}
}

// One Blight: a tick a second, with two stacks more each.
LEEROY_TEST(TottPolicy_OneBlightHurtsMoreEachSecond)
{
    CHECK((TicksIn({ { 0, 0, 5000 } }, 5000) == std::vector<unsigned>{ 2, 4, 6, 8 }));
    CHECK(TicksIn({}, 5000).empty());
}

// Two or three Blights under one member hurt as one of them does, never less, wherever their pulses fall.
LEEROY_TEST(TottPolicy_BlightsThatOverlapHurtAsOneDoes)
{
    for (std::uint32_t phase = 0; phase < 500; phase += 50)
        for (std::uint32_t late : { 0u, 100u, 200u })
        {
            Blight const first{ 0, 0, 20000 }, second{ phase, 0, 20000 }, third{ 250, 0, 20000 };
            unsigned const one = Sum(TicksIn({ first }, 20000, late));
            CHECK(one > 0);
            CHECK_EQ(Sum(TicksIn({ first, second }, 20000, late)), one);
            CHECK_EQ(Sum(TicksIn({ first, second, third }, 20000, late)), one);
        }
}

// Ozumat puts the next Blight under a member who still stands in the last one.
LEEROY_TEST(TottPolicy_ASecondBlightDoesNotStopTheFirst)
{
    unsigned const one = Sum(TicksIn({ { 0, 0, 20000 } }, 20000));
    for (std::uint32_t phase = 0; phase < 500; phase += 50)
        CHECK_EQ(Sum(TicksIn({ { 0, 0, 20000 }, { phase, 7300, 20000 } }, 20000)), one);
}

// Out of one Blight into another: the mark goes on, and its ticks stay a second apart. Without that the second Blight
// would begin again at one stack, which hurts less than standing in none.
LEEROY_TEST(TottPolicy_ABlightTakesOverWhenTheFirstIsLeft)
{
    unsigned const left = Sum(TicksIn({ { 0, 0, 10000 } }, 14000));
    for (std::uint32_t phase = 0; phase < 500; phase += 50)
    {
        std::vector<unsigned> const ticks = TicksIn({ { 0, 0, 10000 }, { phase, 8000, 20000 } }, 14000);
        CHECK_EQ(ticks.size(), std::size_t(13));
        CHECK(std::is_sorted(ticks.begin(), ticks.end()));
        CHECK(Sum(ticks) > left);
        CHECK(Sum(ticks) <= Sum(TicksIn({ { 0, 0, 20000 } }, 14000)));
    }
}

// Out of all of them the mark runs out after six seconds, and the next Blight begins anew.
LEEROY_TEST(TottPolicy_ABlightLongLeftIsForgotten)
{
    std::vector<unsigned> const ticks = TicksIn({ { 0, 0, 1000 }, { 0, 10000, 12000 } }, 13000);
    CHECK((ticks == std::vector<unsigned>{ 2, 2, 2, 2, 2, 2, 2, 4 }));
}

// Who marks: the first Blight, then its own pulses however close they come, and no other while they come.
LEEROY_TEST(TottPolicy_OneBlightMarksAMember)
{
    CHECK(BlightPulseOn(false, false, 0) == BlightPulse::Marks);
    CHECK(BlightPulseOn(true, true, 0) == BlightPulse::Marks);
    CHECK(BlightPulseOn(true, true, 5999) == BlightPulse::Marks);
    CHECK(BlightPulseOn(true, false, 0) == BlightPulse::LeavesOut);
    CHECK(BlightPulseOn(true, false, 750) == BlightPulse::LeavesOut);
    CHECK(BlightPulseOn(true, false, 751) == BlightPulse::TakesOver);
}

// O1: Ozumat where CPP's vehicle held him, 74 yards from Neptulon's floor and 43 up. Only the reach we give him makes
// him a melee target from the floor; his own would not.
LEEROY_TEST(TottPolicy_OzumatSitsWithinReachOfTheFloor)
{
    float const apart = Distance(OzumatO1, NeptulonFloor);
    CHECK(apart > 74.0f && apart < 74.2f);
    CHECK(apart <= MeleeRangeTo(OzumatReach));
    CHECK(apart > MeleeRangeTo(50.0f));
}

LEEROY_TEST(TottPolicy_NeptulonDeathFailsTheEncounter)
{
    CHECK(OzumatFails(false, 5));
    CHECK(OzumatFails(true, 0));
    CHECK(OzumatFails(false, 0));
    CHECK(!OzumatFails(true, 1));
}

// What a boss leaves on players, checked against the boss's own script rather than a copy of the table: each aura is
// a spell that script declares, and none is one its creatures only cast on themselves. Ghur'sha's charm is among them.
LEEROY_TEST(TottPolicy_QuickKillFreesEveryone)
{
    std::pair<std::uint32_t, char const*> const bosses[] = {
        { 0, "Nazjar.cpp" }, { 1, "Ulthok.cpp" }, { 2, "ErunakGhursha.cpp" }, { 3, "Ozumat.cpp" }
    };
    std::regex const declaration(R"((SPELL_\w+)\s*=\s*(\d+))");
    std::regex const selfCast(R"(DoCastSelf\((SPELL_\w+))");
    std::string problems;
    for (auto const& [boss, file] : bosses)
    {
        std::ifstream in(std::string(LEEROY_SOURCE "/Dungeons/ThroneOfTheTides/") + file);
        std::string const text{std::istreambuf_iterator<char>(in), {}};
        CHECK(!text.empty());
        std::map<std::string, std::uint32_t> declared;
        for (std::sregex_iterator it(text.begin(), text.end(), declaration), end; it != end; ++it)
            declared[(*it)[1].str()] = static_cast<std::uint32_t>(std::stoul((*it)[2].str()));
        std::set<std::uint32_t> ids, onSelf;
        for (auto const& [name, id] : declared)
            ids.insert(id);
        for (std::sregex_iterator it(text.begin(), text.end(), selfCast), end; it != end; ++it)
            if (auto found = declared.find((*it)[1].str()); found != declared.end())
                onSelf.insert(found->second);
        CHECK(!PlayerAuras(boss).empty());
        for (std::uint32_t aura : PlayerAuras(boss))
        {
            if (!ids.count(aura))
                problems += std::string(file) + " does not declare " + std::to_string(aura) + "; ";
            if (onSelf.count(aura))
                problems += std::string(file) + " casts " + std::to_string(aura) + " on its own creature; ";
        }
    }
    CHECK_EQ(problems, std::string());

    auto has = [](std::uint32_t boss, std::uint32_t aura)
    {
        std::vector<std::uint32_t> const& auras = PlayerAuras(boss);
        return std::find(auras.begin(), auras.end(), aura) != auras.end();
    };
    CHECK(has(1, 76026)); // Squeeze's stun
    CHECK(has(2, 76207)); // Enslave's charm
    CHECK(has(2, 76213)); // and its strength
    CHECK(has(3, 76155)); // Tidal Surge
    CHECK(PlayerAuras(4).empty());
    CHECK(PlayerAuras(99).empty());
}

// What Enslave leaves on a player, which the instance takes off whoever comes in or goes out: the charm and its
// strength, both among Ghur'sha's auras.
LEEROY_TEST(TottPolicy_EnslaveAurasAreTheCharmAndItsStrength)
{
    CHECK(EnslaveAuras() == std::vector<std::uint32_t>({ 76207, 76213 }));
    std::vector<std::uint32_t> const& ghursha = PlayerAuras(2);
    for (std::uint32_t aura : EnslaveAuras())
        CHECK(std::find(ghursha.begin(), ghursha.end(), aura) != ghursha.end());
}

// A player logging in anywhere but Throne of the Tides (map 643) can be no one's slave: a logout saved Enslave's
// strength with them, and it goes. In the dungeon the instance decides, by who Ghur'sha holds.
LEEROY_TEST(TottPolicy_EnslaveGoesAtALoginElsewhere)
{
    CHECK(EnslaveLeftTheFight(0));
    CHECK(EnslaveLeftTheFight(571));
    CHECK(EnslaveLeftTheFight(644));
    CHECK(!EnslaveLeftTheFight(643));
}
