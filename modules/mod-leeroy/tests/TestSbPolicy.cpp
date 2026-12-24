/*
* This file is part of the Pandaria 5.4.8 Project. See THANKS file for Copyright information
*
* This program is free software; you can redistribute it and/or modify it
* under the terms of the GNU General Public License as published by the
* Free Software Foundation; either version 2 of the License, or (at your
* option) any later version.
*
* This program is distributed in the hope that it will be useful, but WITHOUT
* ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or
* FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for
* more details.
*
* You should have received a copy of the GNU General Public License along
* with this program. If not, see <http://www.gnu.org/licenses/>.
*/

// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
// Modified 2026-12 for leeroy from alexkulya/pandaria_5.4.8 e6b18fd2: the points and rules of instance_stormstout_brewery.cpp, stormstout_brewery.h, boss_ook_ook.cpp, boss_hoptallus.cpp and boss_yanzhu_the_uncasked.cpp, and its world database's spawns.
// The THANKS file above is THANKS.md of alexkulya/pandaria_5.4.8 at e6b18fd2.

#include "TestHarness.h"

#include <array>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <optional>
#include <span>
#include <sstream>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

// The worldserver includes windows.h before this header; its macros must not break it.
#define near
#define far
#define small char
#define IN
#define OUT
#define OPTIONAL
#define ERROR 0
#define DELETE (0x00010000L)
#define interface struct
#include "LeeroySbPolicy.h"
#undef near
#undef far
#undef small
#undef IN
#undef OUT
#undef OPTIONAL
#undef ERROR
#undef DELETE
#undef interface

using namespace Leeroy::Sb;

namespace
{
struct Point
{
    float x, y, z;
};

// pandaria's points (ookJumpPos, hoptallusHopPos, Yan-Zhu's summon, ookOokDoorPos) and spawns, and the arrival 7705
// gives.
Point const Arrival{ -732.115f, 1266.13f, 116.108f };
Point const OokFloor{ -755.68f, 1351.83f, 146.92f };
Point const HoptallusLanding{ -698.62f, 1259.4f, 162.79f };
Point const Keg{ -728.195f, 1250.16f, 164.714f };            // the shaking keg 211138
Point const Gao{ -682.304f, 1191.69f, 166.716f };
Point const YanZhuSpot{ -703.44f, 1162.43f, 166.22f };
Point const OokExitDoor{ -789.584f, 1278.99f, 146.674f };    // 211132
Point const BarrelDoor{ -766.863f, 1391.67f, 146.739f };     // 211127
Point const HoptallusDoor{ -702.914f, 1284.83f, 162.75f };   // 211133
Point const CarrotDoor{ -678.101f, 1251.45f, 162.037f };     // 211126
Point const YanZhuDoor{ -669.697f, 1138.03f, 166.725f };     // 211136

bool In(Region const& region, Point p)
{
    return InRegion(region, p.x, p.y, p.z);
}

Point Along(Point from, Point to, float share)
{
    return Point{ from.x + (to.x - from.x) * share, from.y + (to.y - from.y) * share, from.z + (to.z - from.z) * share };
}

Point Toward(Point from, Point to, float beyond)
{
    float const dx = to.x - from.x;
    float const dy = to.y - from.y;
    float const length = std::sqrt(dx * dx + dy * dy);
    return Point{ to.x + dx / length * beyond, to.y + dy / length * beyond, to.z };
}

Who Living(Point p)
{
    return Who{ false, true, false, p.x, p.y, p.z, true };
}

// The core's save as it writes it and reads it back (InstanceScript.cpp: SetHeaders, Load, GetSaveData): each header
// letter, each boss state, then each persistent number, all followed by a space. A header that differs refuses the
// whole save; a boss caught in progress, failing or special loads as not started.
struct CoreSave
{
    std::string headers;
    std::array<std::uint32_t, ENCOUNTER_COUNT> bosses{};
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
            if (got == 1 || got == 2 || got == 4)
                got = 0;
            if (got < 5)
                state = got;
        }

        for (std::uint32_t& value : data)
            in >> value;
        return true;
    }

    // BossAI's reset, as every boss runs it before OnAppear: not started unless done.
    void ResetBosses()
    {
        for (std::uint32_t& state : bosses)
            if (state != 3)
                state = 0;
    }

    Encounter State(std::uint32_t boss) const { return static_cast<Encounter>(bosses[boss]); }
};

CoreSave Fresh()
{
    CoreSave save;
    save.SetHeaders(SaveHeader);
    DeclareSave(save);
    return save;
}

// A world restart in one of the gate's S5 cases: the save the instance wrote, then what the next map reads.
struct Restart
{
    char const* name;
    std::array<std::uint32_t, ENCOUNTER_COUNT> states;
    std::uint32_t slain;
    std::uint8_t waves;
    bool intro;
};

std::array<Restart, 6> const S5 = { {
    { "a: 30 hozen counted", { 0, 0, 0 }, 30, 0, false },
    { "b: Hoptallus done", { 3, 3, 0 }, 52, 0, true },
    { "c: Gao's second wave done", { 3, 3, 0 }, 52, 2, true },
    { "d: the waves done, Yan-Zhu unengaged", { 3, 3, 0 }, 52, 3, true },
    { "e: 20 s into an Ook-Ook pull", { 1, 0, 0 }, 41, 0, false },
    { "f: 20 s into a Hoptallus pull, after his intro", { 3, 1, 0 }, 52, 0, true },
} };

std::string Written(Restart const& restart)
{
    CoreSave save = Fresh();
    save.bosses = restart.states;
    SaveHozenSlain(save, restart.slain);
    SaveGaoWaves(save, restart.waves);
    if (restart.intro)
        SaveHoptallusIntro(save);
    return save.Write();
}

struct CoreGuid
{
    std::uint32_t id = 0;

    bool IsEmpty() const { return !id; }
    bool operator==(CoreGuid const&) const = default;
};

// A unit and its auras as the core has them (Unit.cpp): an aura is asked for by its caster, or by an empty GUID for
// anybody's. A unit that casts one of the endless illusions on itself channels it from then on, and neither moves nor
// swings; an aura put on it starts no channel.
struct CoreUnit
{
    CoreGuid guid;
    bool alive = true;
    bool fighting = true;
    bool channels = false;
    std::vector<std::pair<std::uint32_t, CoreGuid>> auras{};

    bool IsAlive() const { return alive; }
    bool IsEngaged() const { return fighting; }

    bool HasAura(std::uint32_t spell, CoreGuid caster = {}) const
    {
        for (auto const& [id, by] : auras)
            if (id == spell && (caster.IsEmpty() || by == caster))
                return true;
        return false;
    }

    void AddAura(std::uint32_t spell, CoreUnit* target) { target->auras.emplace_back(spell, guid); }

    void CastSpell(CoreUnit* target, std::uint32_t spell, bool /*triggered*/)
    {
        AddAura(spell, target);
        channels = channels || target == this;
    }
};

Encounters Loaded(std::array<std::uint32_t, ENCOUNTER_COUNT> const& states)
{
    Encounters loaded{};
    for (std::size_t i = 0; i < states.size(); ++i)
        loaded[i] = static_cast<Encounter>(states[i] == 1 || states[i] == 2 || states[i] == 4 ? 0 : states[i]);
    return loaded;
}
}

LEEROY_TEST(SbPolicy_HozenGateAtForty)
{
    CHECK(kHozenGate == 40);
    for (std::uint32_t entry : { 57097u, 59684u, 56927u, 56862u, 56863u, 56924u, 59605u })
        CHECK(IsCountedHozen(entry));
    // the bosses, the hollerers, the bouncers, the Hozen Clinger, the waves' alementals: never counted
    for (std::uint32_t entry : { 0u, 56637u, 56717u, 59479u, 56783u, 56849u, 60276u, 59520u, 59521u, 59518u })
        CHECK(!IsCountedHozen(entry));
    CHECK(!HozenGateOpen(0));
    CHECK(!HozenGateOpen(39));
    CHECK(HozenGateOpen(40));
    CHECK(HozenGateOpen(52));
}

LEEROY_TEST(SbPolicy_OokOnAppear)
{
    CHECK(OokOnAppear(0, Encounter::NotStarted) == OokPlace::Balcony);
    CHECK(OokOnAppear(39, Encounter::NotStarted) == OokPlace::Balcony);
    CHECK(OokOnAppear(40, Encounter::NotStarted) == OokPlace::Floor);
    CHECK(OokOnAppear(52, Encounter::NotStarted) == OokPlace::Floor);
    CHECK(OokOnAppear(0, Encounter::Done) == OokPlace::Dead);
    CHECK(OokOnAppear(52, Encounter::Done) == OokPlace::Dead);
}

LEEROY_TEST(SbPolicy_HoptallusOnAppear)
{
    CHECK(HoptallusOnAppear(false, Encounter::NotStarted) == HoptallusPlace::Keg);
    CHECK(HoptallusOnAppear(true, Encounter::NotStarted) == HoptallusPlace::Landing);
    CHECK(HoptallusOnAppear(false, Encounter::Done) == HoptallusPlace::Dead);
    CHECK(HoptallusOnAppear(true, Encounter::Done) == HoptallusPlace::Dead);
}

LEEROY_TEST(SbPolicy_YanZhuOnAppear)
{
    for (std::uint8_t waves = 0; waves < 3; ++waves)
        CHECK(YanZhuOnAppear(waves, Encounter::NotStarted) == YanZhuState::Inert);
    CHECK(YanZhuOnAppear(3, Encounter::NotStarted) == YanZhuState::Attackable);
    CHECK(YanZhuOnAppear(0, Encounter::Done) == YanZhuState::Dead);
    CHECK(YanZhuOnAppear(3, Encounter::Done) == YanZhuState::Dead);
}

// r1 C1: placement reads the save as the core loads it and as BossAI then resets it, never a boss state the reset
// rewrites. Both mid-fight restarts give the fighting start with no intro.
LEEROY_TEST(SbPolicy_PlacementSurvivesTheCoreOrder)
{
    for (Restart const& restart : S5)
    {
        CoreSave next = Fresh();
        CHECK(next.Read(Written(restart)));
        next.ResetBosses();

        OokPlace const ook = OokOnAppear(SavedHozenSlain(next), next.State(DATA_OOK_OOK));
        HoptallusPlace const hoptallus = HoptallusOnAppear(SavedHoptallusIntro(next), next.State(DATA_HOPTALLUS));
        YanZhuState const yanZhu = YanZhuOnAppear(SavedGaoWaves(next), next.State(DATA_YAN_ZHU));

        std::string const name = restart.name;
        if (name[0] == 'a')
            CHECK(ook == OokPlace::Balcony && hoptallus == HoptallusPlace::Keg && yanZhu == YanZhuState::Inert);
        if (name[0] == 'b')
            CHECK(ook == OokPlace::Dead && hoptallus == HoptallusPlace::Dead && yanZhu == YanZhuState::Inert
                && CarrotDoorOpen(next.State(DATA_HOPTALLUS)));
        if (name[0] == 'c')
            CHECK(yanZhu == YanZhuState::Inert && GaoNext(SavedGaoWaves(next), 0, true) == GaoStep::Summon
                && GaoWave(SavedGaoWaves(next)) == Wave({ 59518, 2 }));
        if (name[0] == 'd')
            CHECK(yanZhu == YanZhuState::Attackable && GaoNext(SavedGaoWaves(next), 0, true) == GaoStep::Done);
        if (name[0] == 'e')
            CHECK(ook == OokPlace::Floor);
        if (name[0] == 'f')
            CHECK(ook == OokPlace::Dead && hoptallus == HoptallusPlace::Landing);
    }
}

// Gate audit, sb-1: dungeon-clear's hooks and the dojo ask the instance for the count, the waves and the intro by these
// ids, never by the save's slots, whose numbers are the bosses'. S5a reads the count after a restart.
LEEROY_TEST(SbPolicy_SavedDataByItsId)
{
    CoreSave save = Fresh();
    SaveHozenSlain(save, 30);
    SaveGaoWaves(save, 2);
    CHECK_EQ(SavedData(save, DATA_HOPTALLUS_INTRO), 0u);
    SaveHoptallusIntro(save);

    CoreSave next = Fresh();
    CHECK(next.Read(save.Write()) && SavedData(next, DATA_HOZEN_SLAIN) == 30);
    CHECK_EQ(SavedData(next, DATA_GAO_WAVES), 2u);
    CHECK_EQ(SavedData(next, DATA_HOPTALLUS_INTRO), 1u);
    for (std::uint32_t boss = 0; boss < ENCOUNTER_COUNT; ++boss)
        CHECK_EQ(SavedData(next, boss), 0u);
}

// r1 M7: the save round-trips every count, wave and intro, and every S5 case; a pandaria save loads nothing.
LEEROY_TEST(SbPolicy_SaveRoundTrips)
{
    for (std::uint32_t slain = 0; slain <= 52; ++slain)
        for (std::uint8_t waves = 0; waves <= 3; ++waves)
            for (bool intro : { false, true })
            {
                Restart const restart{ "round trip", { 3, 0, 0 }, slain, waves, intro };
                std::optional<Saved> const parsed = ParseSave(Written(restart));
                CHECK(parsed == Saved({ Loaded(restart.states), slain, waves, intro ? 1u : 0u }));

                CoreSave next = Fresh();
                CHECK(next.Read(Written(restart)));
                CHECK(SavedHozenSlain(next) == slain && SavedGaoWaves(next) == waves
                    && SavedHoptallusIntro(next) == intro);
            }

    for (Restart const& restart : S5)
        CHECK(ParseSave(Written(restart)) == Saved({ Loaded(restart.states), restart.slain, restart.waves,
            restart.intro ? 1u : 0u }));

    // a fight in progress, lost or special loads as not started; a number past the core's states as undecided
    CHECK(ParseSave("S S B B 1 2 4 10 1 0 ") == Saved({ { Encounter::NotStarted, Encounter::NotStarted,
        Encounter::NotStarted }, 10, 1, 0 }));
    CHECK(ParseSave("S S B B 3 7 0 40 0 1 ") == Saved({ { Encounter::Done, Encounter::ToBeDecided,
        Encounter::NotStarted }, 40, 0, 1 }));
    CHECK(ParseSave("SSBB 3 0 0 40 0 0") == Saved({ { Encounter::Done, Encounter::NotStarted,
        Encounter::NotStarted }, 40, 0, 0 }));  // the core skips spaces before each header letter

    std::string const pandaria = "S S B 3 3 0 52 1 0 ";
    CHECK(!ParseSave(pandaria));
    CoreSave next = Fresh();
    CHECK(!next.Read(pandaria));
    CHECK(!ParseSave("V P 3 3 3 "));
}

// A short save is refused: the core would leave the missing numbers at what the stream gives, so the instance refuses
// it before the core reads it.
LEEROY_TEST(SbPolicy_ShortSaveRefused)
{
    CHECK(!ParseSave(""));
    CHECK(!ParseSave("S S B B "));
    CHECK(!ParseSave("S S B B 3 3 "));
    CHECK(!ParseSave("S S B B 3 3 0 "));
    CHECK(!ParseSave("S S B B 3 3 0 52 "));
    CHECK(!ParseSave("S S B B 3 3 0 52 3 "));
    CHECK(!ParseSave("S S B B 3 x 0 52 3 1 "));
    CHECK(ParseSave("S S B B 3 3 0 52 3 1 ") == Saved({ { Encounter::Done, Encounter::Done, Encounter::NotStarted },
        52, 3, 1 }));
    // what the core ignores past the persistent numbers, this ignores too
    CHECK(ParseSave("S S B B 3 3 0 52 3 1 9 ") == Saved({ { Encounter::Done, Encounter::Done, Encounter::NotStarted },
        52, 3, 1 }));
}

// r1 I4: the specs 4/9/2, and a restart resumes the unfinished wave.
LEEROY_TEST(SbPolicy_GaoWavesResume)
{
    CHECK(GaoWave(0) == Wave({ 59520, 4 }));
    CHECK(GaoWave(1) == Wave({ 59521, 9 }));
    CHECK(GaoWave(2) == Wave({ 59518, 2 }));
    CHECK(GaoWave(3) == Wave({ 0, 0 }));
    CHECK(kGaoWaves == 3);

    CHECK(GaoNext(0, 0, false) == GaoStep::Wait);
    CHECK(GaoNext(0, 0, true) == GaoStep::Summon);
    CHECK(GaoNext(1, 0, true) == GaoStep::Summon);
    // a restart after wave 2 has lost nothing but summons: the next start summons wave 3 (index 2)
    CHECK(GaoNext(2, 0, false) == GaoStep::Wait);
    CHECK(GaoNext(2, 0, true) == GaoStep::Summon);
    CHECK(GaoNext(3, 0, true) == GaoStep::Done);
    CHECK(GaoNext(3, 0, false) == GaoStep::Done);
}

// r1 I4: a wipe keeps the survivors; a start fights them and summons nothing until they are dead. One copy of each
// wave.
LEEROY_TEST(SbPolicy_GaoSurvivorsAdopted)
{
    std::uint8_t waves = 0;
    std::uint8_t alive = 0;
    std::array<int, 3> summoned{};
    std::vector<GaoStep> steps;

    auto poll = [&](bool start)
    {
        GaoStep const step = GaoNext(waves, alive, start);
        steps.push_back(step);
        if (step == GaoStep::Summon && waves < 3)
        {
            ++summoned[waves];
            alive = GaoWave(waves).count;
        }
    };
    auto killAll = [&]()
    {
        alive = 0;
        ++waves;
    };

    poll(true);         // wave 1
    killAll();
    poll(true);         // wave 2
    alive = 3;          // the party wipes with three of wave 2 alive
    poll(false);
    CHECK(steps.back() == GaoStep::Wait);
    poll(true);         // they come back: the survivors are fought, nothing is summoned
    CHECK(steps.back() == GaoStep::FightSurvivors);
    CHECK(summoned[2] == 0);
    killAll();
    poll(true);         // wave 3
    CHECK(steps.back() == GaoStep::Summon);
    killAll();
    poll(true);
    CHECK(steps.back() == GaoStep::Done);
    CHECK(summoned == (std::array<int, 3>{ 1, 1, 1 }));
}

LEEROY_TEST(SbPolicy_HazardsOnlyInTheirFight)
{
    CHECK(HazardsLive(Encounter::InProgress));
    for (Encounter state : { Encounter::NotStarted, Encounter::Fail, Encounter::Done, Encounter::Special,
        Encounter::ToBeDecided })
        CHECK(!HazardsLive(state));
}

// r1 I3: the keg box holds pandaria's strip and the landing, not the keg's west side; Gao's cylinder is 30 yd plus both
// reaches (his 1.5 and a player's 1.5) and starts above z 160.
LEEROY_TEST(SbPolicy_StartsInRegion)
{
    CHECK(In(kKegRegion, HoptallusLanding));
    // pandaria's strip: x past -705 and within 20 yd of Hoptallus's spawn once the reaches (3 yd) come off; these lie
    // 22.0-22.1 yd from it
    for (Point strip : { Point{ -704.0f, 1245.0f, 163.5f }, Point{ -703.0f, 1251.4f, 163.5f },
        Point{ -704.0f, 1258.0f, 163.5f } })
        CHECK(In(kKegRegion, strip));
    CHECK(!In(kKegRegion, Keg));
    CHECK(!In(kKegRegion, Point{ Keg.x, Keg.y + 12.0f, Keg.z }));        // the keg's west side
    CHECK(!In(kKegRegion, Point{ -712.0f, 1250.0f, 164.0f }));           // short of the strip, x below -705
    // on the way in from 211133 the box starts 13 yd short of the landing
    CHECK(!In(kKegRegion, Along(HoptallusDoor, HoptallusLanding, 0.4f)));
    CHECK(In(kKegRegion, Along(HoptallusDoor, HoptallusLanding, 0.6f)));
    CHECK(!In(kKegRegion, Point{ HoptallusLanding.x, HoptallusLanding.y, 150.0f }));

    CHECK(In(kGaoRegion, Gao));
    CHECK(In(kGaoRegion, Point{ Gao.x + 32.9f, Gao.y, Gao.z }));
    CHECK(!In(kGaoRegion, Point{ Gao.x + 33.1f, Gao.y, Gao.z }));
    CHECK(!In(kGaoRegion, Point{ Gao.x, Gao.y, 159.0f }));
    CHECK(In(kGaoRegion, Point{ Gao.x, Gao.y, 160.5f }));
    CHECK(!In(kGaoRegion, Point{ Gao.x, Gao.y, 181.0f }));
}

// r1 I3, I4; r2 N4; r3 N4 nit: a start waits for the living, then 30 full seconds.
LEEROY_TEST(SbPolicy_StartWaitsForTheLiving)
{
    Who const inside = Living(HoptallusLanding);
    Who const elsewhere = Living(OokFloor);
    std::uint32_t const ready = kStartGraceS + 1;

    Who dead = inside;
    dead.alive = false;
    Who spirit = inside;
    spirit.spirit = true;
    Who gm = inside;
    gm.gm = true;
    Who partyDown = inside;
    partyDown.partyAllAlive = false;
    Who deadElsewhere = elsewhere;
    deadElsewhere.alive = false;
    Who deadGmElsewhere = deadElsewhere;
    deadGmElsewhere.gm = true;

    CHECK(!StartFires(kKegRegion, std::vector<Who>{ dead }, ready));
    CHECK(!StartFires(kKegRegion, std::vector<Who>{ spirit }, ready));
    CHECK(!StartFires(kKegRegion, std::vector<Who>{ gm }, ready));
    CHECK(!StartFires(kKegRegion, std::vector<Who>{ partyDown }, ready));
    CHECK(!StartFires(kKegRegion, std::vector<Who>{ inside, deadElsewhere }, ready));
    CHECK(!StartFires(kKegRegion, std::vector<Who>{ elsewhere }, ready));
    CHECK(!StartFires(kKegRegion, std::vector<Who>{}, ready));
    CHECK(StartFires(kKegRegion, std::vector<Who>{ inside }, ready));
    CHECK(StartFires(kKegRegion, std::vector<Who>{ inside, deadGmElsewhere }, ready));

    // 31 polls of everyone alive: the first comes up to 1 s after the rise, so 30 more make 30 full seconds
    std::uint32_t allAlive = 0;
    for (int poll = 0; poll < 30; ++poll)
        allAlive = AllAliveNext(allAlive, false);
    CHECK(!StartFires(kKegRegion, std::vector<Who>{ inside }, allAlive));
    allAlive = AllAliveNext(allAlive, false);
    CHECK(StartFires(kKegRegion, std::vector<Who>{ inside }, allAlive));
}

LEEROY_TEST(SbPolicy_AllAliveCounts)
{
    Who const living = Living(HoptallusLanding);
    Who dead = living;
    dead.alive = false;
    Who spirit = living;
    spirit.spirit = true;
    Who deadGm = dead;
    deadGm.gm = true;
    Who partyDown = living;
    partyDown.partyAllAlive = false;

    CHECK(!AnyDown(std::vector<Who>{}));
    CHECK(!AnyDown(std::vector<Who>{ living }));
    CHECK(AnyDown(std::vector<Who>{ living, dead }));
    CHECK(AnyDown(std::vector<Who>{ spirit }));
    CHECK(AnyDown(std::vector<Who>{ partyDown }));
    CHECK(!AnyDown(std::vector<Who>{ living, deadGm }));

    CHECK(AllAliveNext(0, false) == 1);
    CHECK(AllAliveNext(5, false) == 6);
    CHECK(AllAliveNext(5, true) == 0);
    CHECK(AllAliveNext(0, true) == 0);

    // Capped at kStartGraceS + 1 (PM ruling 2026-12-24, option (a), in the plan's addendum): the plan named a cap
    // without a value, and 31 is the first count past which StartFires (allAliveS > kStartGraceS) cannot change.
    std::uint32_t allAlive = 0;
    for (int poll = 0; poll < 1000; ++poll)
        allAlive = AllAliveNext(allAlive, false);
    CHECK(allAlive == kStartGraceS + 1);
    CHECK(AllAliveNext(kStartGraceS + 1, false) == kStartGraceS + 1);
    CHECK(AllAliveNext(kStartGraceS + 1, true) == 0);
}

// r1 C2; r2 N1; r3 m-r3-5: each boundary holds his fighting start and his fight, and not the arrival, the other
// bosses' rooms or the route outside his doors; the keg box lies inside Hoptallus's; Yan-Zhu's holds the 30 yd circle
// round his spot. Red until Task 3's navcheck: the ranged spots round Ook-Ook's and Hoptallus's fight spots are its
// measurement, and the lists below stay empty until then.
LEEROY_TEST(SbPolicy_BoundariesHoldTheFights)
{
    CHECK(In(kOokBoundary, OokFloor));
    CHECK(In(kHoptallusBoundary, HoptallusLanding));
    CHECK(In(kHoptallusBoundary, Keg));
    CHECK(In(kYanZhuBoundary, YanZhuSpot));

    for (Region const* boundary : { &kOokBoundary, &kHoptallusBoundary, &kYanZhuBoundary })
        CHECK(!In(*boundary, Arrival));
    CHECK(!In(kOokBoundary, HoptallusLanding) && !In(kOokBoundary, YanZhuSpot));
    CHECK(!In(kHoptallusBoundary, OokFloor) && !In(kHoptallusBoundary, YanZhuSpot));
    CHECK(!In(kYanZhuBoundary, OokFloor) && !In(kYanZhuBoundary, HoptallusLanding));

    // the route outside his doors: 5 yd past each door, away from his fight
    CHECK(!In(kOokBoundary, Toward(OokFloor, OokExitDoor, 5.0f)));
    CHECK(!In(kOokBoundary, Toward(OokFloor, BarrelDoor, 5.0f)));
    CHECK(!In(kHoptallusBoundary, Toward(HoptallusLanding, HoptallusDoor, 5.0f)));
    CHECK(!In(kHoptallusBoundary, Toward(HoptallusLanding, CarrotDoor, 5.0f)));
    CHECK(!In(kYanZhuBoundary, Toward(YanZhuSpot, YanZhuDoor, 5.0f)));

    // the keg box, every corner
    for (float x : { kKegRegion.x0, kKegRegion.x1 })
        for (float y : { kKegRegion.y0, kKegRegion.y1 })
            for (float z : { kKegRegion.minZ, kKegRegion.maxZ })
                CHECK(In(kHoptallusBoundary, Point{ x, y, z }));

    // Yan-Zhu's 30 yd circle: the bubble disc (20 + 3 yd) and the ranged ring (Playerbots.SpellDistance 28.5 + 1.5)
    for (int step = 0; step < 16; ++step)
    {
        float const angle = static_cast<float>(step) * 3.14159265f / 8.0f;
        CHECK(In(kYanZhuBoundary, Point{ YanZhuSpot.x + 30.0f * std::cos(angle),
            YanZhuSpot.y + 30.0f * std::sin(angle), YanZhuSpot.z }));
    }

    // Task 3's navcheck: navmesh points within 30 yd of each fight spot in line of sight.
    std::vector<Point> const ookRanged = {};
    std::vector<Point> const hoptallusRanged = {};
    CHECK(!ookRanged.empty());
    CHECK(!hoptallusRanged.empty());
    for (Point p : ookRanged)
        CHECK(In(kOokBoundary, p));
    for (Point p : hoptallusRanged)
        CHECK(In(kHoptallusBoundary, p));
}

// r2 N1: five empty polls in a row evade; a living member inside starts the count again; the dead, spirits and GMs
// don't count.
LEEROY_TEST(SbPolicy_RoomEmptyEvades)
{
    RoomWatch watch;
    for (int poll = 0; poll < 4; ++poll)
        CHECK(!RoomEmptyNext(watch, false));
    CHECK(RoomEmptyNext(watch, false));

    RoomWatch again;
    for (int poll = 0; poll < 3; ++poll)
        CHECK(!RoomEmptyNext(again, false));
    CHECK(!RoomEmptyNext(again, true));
    CHECK(again.emptyS == 0);
    for (int poll = 0; poll < 4; ++poll)
        CHECK(!RoomEmptyNext(again, false));
    CHECK(RoomEmptyNext(again, false));
    CHECK(kRoomEmptyS == 5);

    Who const living = Living(OokFloor);
    Who dead = living;
    dead.alive = false;
    Who spirit = living;
    spirit.spirit = true;
    Who gm = living;
    gm.gm = true;
    CHECK(CountsForRoom(living));
    CHECK(!CountsForRoom(dead));
    CHECK(!CountsForRoom(spirit));
    CHECK(!CountsForRoom(gm));
}

// Review of #758, M2: the watch counts its own seconds from every update, so an 18 s Carrot Breath doesn't stop it.
// What is left of a second is kept, and a long update is one reading, never five.
LEEROY_TEST(SbPolicy_RoomPollsEverySecond)
{
    for (std::uint32_t const diffMs : { 50u, 300u, 1000u })
    {
        RoomWatch watch;
        int polls = 0;
        for (std::uint32_t ms = 0; ms < 18000; ms += diffMs)
            polls += RoomPollDue(watch, diffMs) ? 1 : 0;
        CHECK_EQ(polls, 18);
    }

    RoomWatch slow;
    CHECK(RoomPollDue(slow, 5300));
    CHECK(!RoomPollDue(slow, 600));
    CHECK(RoomPollDue(slow, 100));

    // Everybody walks out as a breath begins: five polls later he has evaded, the breath still running.
    RoomWatch empty;
    std::uint32_t goneMs = 0;
    for (std::uint32_t ms = 100; ms <= 18000 && !goneMs; ms += 100)
        if (RoomPollDue(empty, 100) && RoomEmptyNext(empty, false))
            goneMs = ms;
    CHECK_EQ(goneMs, 5000u);
}

// Review of #758, I1: 107044 and 107175 are channels without an end. A brawler who casts his own channels it for good
// and stands there; put on him as an aura it leaves him free.
LEEROY_TEST(SbPolicy_ABrawlerIsFreeWithHisIllusion)
{
    for (std::uint32_t const illusion : { 107044u, 107175u })
    {
        CoreUnit dancer{ { 1 } };
        CoreUnit brawler{ { 2 } };
        dancer.CastSpell(&brawler, illusion, true);
        CHECK(brawler.HasAura(illusion) && !brawler.channels);

        brawler.auras.clear();
        KeepIllusion(brawler, illusion);
        CHECK(brawler.HasAura(illusion));
        CHECK(!brawler.channels);

        KeepIllusion(brawler, illusion);
        CHECK_EQ(brawler.auras.size(), std::size_t(1));
    }

    CoreUnit plain{ { 3 } };
    KeepIllusion(plain, 0);
    CHECK(plain.auras.empty() && !plain.channels);
}

// Review of #758, I2: Gao's third wave is two Bloated Alementals. The second one's Bloat takes the first one's place on
// a member and brings two sprays; the first two go. A spray nobody summoned stays for nobody's Bloat.
LEEROY_TEST(SbPolicy_SpraysGoWithTheirOwnBloat)
{
    constexpr std::uint32_t bloat = 106546;
    CoreUnit first{ { 1 } };
    CoreUnit second{ { 2 } };
    CoreUnit host{ { 3 } };

    first.AddAura(bloat, &host);
    CHECK(SprayStays(&host, bloat, first.guid));

    host.auras.clear();
    second.AddAura(bloat, &host);
    CHECK(!SprayStays(&host, bloat, first.guid));
    CHECK(SprayStays(&host, bloat, second.guid));
    CHECK(!SprayStays(&host, bloat, CoreGuid{}));

    host.auras.clear();
    CHECK(!SprayStays(&host, bloat, second.guid));
    CHECK(!SprayStays(static_cast<CoreUnit const*>(nullptr), bloat, second.guid));
}

// Review of #758, I3: a Bloat or a Blackout Brew flies at 10 yd/s, a Brew Bolt at 30. While its caster lives, one that
// lands stays as the source has it. One that lands after the caster's death ends at once; the corpse is still there to
// ask, so that he exists is not enough.
LEEROY_TEST(SbPolicy_ABrewEndsWithItsCaster)
{
    CoreUnit caster{ { 1 } };
    CHECK(BrewHolds(&caster));
    caster.alive = false;
    CHECK(!BrewHolds(&caster));
}

// A wipe with a brew in the air (PM, 2026-12-24). The core lets an evaded boss wait for his respawn as a dead body the
// map still finds, or takes him off the map (Creature::ForcedDespawn, RemoveCorpse); his brews end either way. Back at
// his post he brews again.
LEEROY_TEST(SbPolicy_AWipeEndsTheBrewsInTheAir)
{
    CoreUnit boss{ { 1 } };
    boss.alive = false;
    CHECK(!BrewHolds(&boss));
    CHECK(!BrewHolds(static_cast<CoreUnit const*>(nullptr)));
    boss.alive = true;
    CHECK(BrewHolds(&boss));
}

// The Bloated and Stout Alementals throw the same brews, and evade alive: they walk home, and what is in the air still
// lands (Unit::CombatStop leaves it). It ends there, or its sprays would come after the reset that sweeps them.
LEEROY_TEST(SbPolicy_AnEvadeEndsTheBrewsInTheAir)
{
    CoreUnit alemental{ { 1 } };
    CHECK(BrewHolds(&alemental));
    alemental.fighting = false;
    CHECK(!BrewHolds(&alemental));
}

// An alemental killed in a normal fight with a brew in the air: the brew does nothing. That is decided, not a fault
// (PM, 2026-12-24), and the same rule as Yan-Zhu's.
LEEROY_TEST(SbPolicy_AnAlementalsDeathEndsTheBrewsInTheAir)
{
    CoreUnit alemental{ { 1 } };
    alemental.alive = false;
    alemental.fighting = false;
    CHECK(!BrewHolds(&alemental));
}

// r1 I2: pandaria's spell_blackout_brew, with movement read as BlackoutMoving.
LEEROY_TEST(SbPolicy_BlackoutStacks)
{
    CHECK(BlackoutNext(0, false) == BlackoutStep({ 1, false }));
    CHECK(BlackoutNext(8, false) == BlackoutStep({ 9, false }));
    CHECK(BlackoutNext(9, false) == BlackoutStep({ 0, true }));
    CHECK(BlackoutNext(5, true) == BlackoutStep({ 4, false }));
    CHECK(BlackoutNext(1, true) == BlackoutStep({ 0, false }));
    CHECK(kBlackoutDrunkAt == 10);

    CHECK(!BlackoutMoving(false, false, 0.0f));
    CHECK(!BlackoutMoving(false, false, 0.49f));
    CHECK(BlackoutMoving(false, false, 0.5f));
    CHECK(BlackoutMoving(true, false, 0.0f));
    CHECK(BlackoutMoving(false, true, 0.0f));
}

LEEROY_TEST(SbPolicy_CarrotDoorFollowsHoptallus)
{
    CHECK(CarrotDoorOpen(Encounter::Done));
    for (Encounter state : { Encounter::NotStarted, Encounter::InProgress, Encounter::Fail, Encounter::Special })
        CHECK(!CarrotDoorOpen(state));
}
