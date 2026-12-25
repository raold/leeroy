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
// Modified 2026-12 for leeroy from alexkulya/pandaria_5.4.8 e6b18fd2: the points and rules of instance_stormstout_brewery.cpp, stormstout_brewery.h, boss_ook_ook.cpp, boss_hoptallus.cpp and boss_yanzhu_the_uncasked.cpp.
// The THANKS file above is THANKS.md of alexkulya/pandaria_5.4.8 at e6b18fd2.

#ifndef MOD_LEEROY_SB_POLICY_H
#define MOD_LEEROY_SB_POLICY_H

#include <array>
#include <cstdint>
#include <optional>
#include <span>
#include <string_view>
#include <vector>

// Stormstout Brewery (map 961): the decisions of its scripts that need no game objects.
namespace Leeroy::Sb
{
// The instance's boss ids, in save order, then its other data.
enum : std::uint32_t
{
    DATA_OOK_OOK = 0,
    DATA_HOPTALLUS = 1,
    DATA_YAN_ZHU = 2,
    ENCOUNTER_COUNT = 3,
    DATA_HOZEN_SLAIN = 3,
    DATA_GAO_WAVES = 4,
    DATA_HOPTALLUS_INTRO = 5
};

// A boss's state as the core numbers it (InstanceScript.h).
enum class Encounter : std::uint8_t
{
    NotStarted = 0,
    InProgress = 1,
    Fail = 2,
    Done = 3,
    Special = 4,
    ToBeDecided = 5
};

using Encounters = std::array<Encounter, ENCOUNTER_COUNT>;

// The save is the core's own (InstanceScript::GetSaveData): each header letter and a space, each boss's state and a
// space, then each persistent number and a space. "S S B B", so a pandaria save ("S S B" then its numbers) is refused
// at the fourth letter and loads nothing.
inline constexpr char const* SaveHeader = "SSBB";
inline constexpr std::uint32_t SavedSlainAt = 0;
inline constexpr std::uint32_t SavedWavesAt = 1;
inline constexpr std::uint32_t SavedIntroAt = 2;
inline constexpr std::uint32_t SavedCount = 3;

// The instance saves only through these, with itself as the store (its InstanceScript's persistent data), so the
// tests can round-trip the same calls on a store that behaves like the core's.
template <typename Store>
void DeclareSave(Store& store)
{
    store.SetPersistentDataCount(SavedCount);
}

template <typename Store>
std::uint32_t SavedHozenSlain(Store const& store)
{
    return store.GetPersistentData(SavedSlainAt);
}

template <typename Store>
void SaveHozenSlain(Store& store, std::uint32_t slain)
{
    store.StorePersistentData(SavedSlainAt, slain);
}

template <typename Store>
std::uint8_t SavedGaoWaves(Store const& store)
{
    return static_cast<std::uint8_t>(store.GetPersistentData(SavedWavesAt));
}

template <typename Store>
void SaveGaoWaves(Store& store, std::uint8_t waves)
{
    store.StorePersistentData(SavedWavesAt, waves);
}

template <typename Store>
bool SavedHoptallusIntro(Store const& store)
{
    return store.GetPersistentData(SavedIntroAt) != 0;
}

template <typename Store>
void SaveHoptallusIntro(Store& store)
{
    store.StorePersistentData(SavedIntroAt, 1);
}

// What the instance's GetData answers for its other data, by id: the save's slots have numbers of their own.
template <typename Store>
std::uint32_t SavedData(Store const& store, std::uint32_t type)
{
    switch (type)
    {
        case DATA_HOZEN_SLAIN:
            return SavedHozenSlain(store);
        case DATA_GAO_WAVES:
            return SavedGaoWaves(store);
        case DATA_HOPTALLUS_INTRO:
            return SavedHoptallusIntro(store) ? 1 : 0;
        default:
            return 0;
    }
}

// A save as InstanceScript::Load would read it: the three states (a fight in progress, lost or special as not started,
// a number past the core's states as undecided, as the core loads them) and the three persistent numbers.
struct Saved
{
    Encounters states{};
    std::uint32_t slain = 0;
    std::uint32_t waves = 0;
    std::uint32_t intro = 0;

    bool operator==(Saved const&) const = default;
};

// The save, or nothing for one the core would misread: a wrong header, a missing state or a missing persistent number
// (a short save) is refused. The instance refuses what this refuses before the core reads it.
std::optional<Saved> ParseSave(std::string_view text);

// The 40-hozen gate (decision 8): the seven hozen entries count, 52 spawns between them.
inline constexpr std::uint32_t kHozenGate = 40;
bool IsCountedHozen(std::uint32_t entry);
bool HozenGateOpen(std::uint32_t slain);

// Where each boss stands when he appears (decision 4), from persistent data only. One who is done never appears: the
// core keeps him down.
enum class OokPlace : std::uint8_t
{
    Balcony,
    Floor
};
OokPlace OokOnAppear(std::uint32_t slain);

enum class HoptallusPlace : std::uint8_t
{
    Keg,
    Landing
};
HoptallusPlace HoptallusOnAppear(bool introDone);

enum class YanZhuState : std::uint8_t
{
    Inert,
    Attackable
};
YanZhuState YanZhuOnAppear(std::uint8_t wavesDone);

// Uncle Gao's three waves, the instance's: wave 0, 1 and 2; past them, no wave.
struct Wave
{
    std::uint32_t entry;
    std::uint8_t count;

    bool operator==(Wave const&) const = default;
};
inline constexpr std::uint8_t kGaoWaves = 3;
Wave GaoWave(std::uint8_t wave);

// What the waves do on a poll: wait for a start; at a start, engage the adds still alive and summon nothing; with none
// alive, summon the next wave; after the third, nothing more.
enum class GaoStep : std::uint8_t
{
    Wait,
    FightSurvivors,
    Summon,
    Done
};
GaoStep GaoNext(std::uint8_t wavesDone, std::uint8_t survivorsAlive, bool startFires);

// The hollerers' barrels and the Screech's waves only during their boss's fight (decision 7).
bool HazardsLive(Encounter boss);

// A region a scripted start or a fight is judged in: a box, or a cylinder (a centre, a 2D radius and a z range).
enum class Shape : std::uint8_t
{
    Box,
    Cylinder
};

struct Region
{
    Shape shape = Shape::Box;
    float x0 = 0, y0 = 0;  // a box's low corner; a cylinder's centre
    float x1 = 0, y1 = 0;  // a box's high corner; a cylinder's radius in x1
    float minZ = 0, maxZ = 0;
};

bool InRegion(Region const& region, float x, float y, float z);

// The keg's start and Gao's (decision 10). Provisional until Task 3's navcheck checks them against the floor.
// The keg's: a box on the landing approach that holds pandaria's strip (x past -705 within 20 yd of Hoptallus once both
// reaches come off) and the landing, and starts 13 yd short of the landing on the way in from 211133.
inline constexpr Region kKegRegion{ Shape::Box, -705.0f, 1240.0f, -690.0f, 1272.0f, 158.0f, 168.0f };
// Gao's: pandaria's 30 yd round him plus both reaches (his 1.5, a player's 1.5), above the floor below his terrace.
inline constexpr Region kGaoRegion{ Shape::Cylinder, -682.3f, 1191.7f, 33.0f, 0.0f, 160.0f, 180.0f };

// Each boss's room, for LoadBossBoundaries (decision 9). Provisional until Task 3's navcheck: it measures the ranged
// spots round Ook-Ook's and Hoptallus's fights, which their rooms must hold.
// Ook-Ook's courtyard, between 211132 and the Barrel Door 211127, below his balcony.
inline constexpr Region kOokBoundary{ Shape::Box, -795.0f, 1295.0f, -718.0f, 1394.5f, 140.0f, 158.0f };
// Hoptallus's hall, the keg's start within it, between 211133 and the Carrot Door 211126, high above the arrival.
inline constexpr Region kHoptallusBoundary{ Shape::Box, -735.0f, 1232.0f, -677.0f, 1285.0f, 155.0f, 175.0f };
// Yan-Zhu's: 31 yd round his spot, so the bubble disc (20 + 3 yd) and the ranged ring (28.5 + 1.5 yd) are inside.
inline constexpr Region kYanZhuBoundary{ Shape::Cylinder, -703.44f, 1162.43f, 31.0f, 0.0f, 160.0f, 180.0f };

// What the scripted starts and the room watch know of a player in the map.
struct Who
{
    bool gm;
    bool alive;
    bool spirit;
    float x, y, z;
    bool partyAllAlive;
};

// The scripted starts wait for the living (decision 10): no start while any non-GM in the map, or in a present player's
// group, is dead or a spirit, and none until everyone has been alive for 30 s more. The count of polls with everyone
// alive stops at kStartGraceS + 2, the first at which a start may fire: the first poll comes up to 1 s after the rise
// and a late one is caught up by the next, so one fewer could fall short of the 30 s.
inline constexpr std::uint32_t kStartGraceS = 30;
bool AnyDown(std::span<Who const> mapPlayers);
std::uint32_t AllAliveNext(std::uint32_t allAliveS, bool anyDown);
bool StartFires(Region const& region, std::span<Who const> mapPlayers, std::uint32_t allAliveS);

// The room watch (decision 9): a boss whose room holds no living, non-GM player who isn't a spirit for 5 polls in a
// row evades.
struct RoomWatch
{
    std::uint8_t emptyS = 0;
    std::uint32_t sinceMs = 0;
};
inline constexpr std::uint8_t kRoomEmptyS = 5;
inline constexpr std::uint32_t kRoomPollMs = 1000;
bool CountsForRoom(Who const& who);

// The watch's own clock, fed by every update of a fight, his casts included: whether a poll is due. A long update is
// one reading, so it gives one poll.
bool RoomPollDue(RoomWatch& watch, std::uint32_t diffMs);
bool RoomEmptyNext(RoomWatch& watch, bool livingMemberInside);

// Blackout Brew's tick: a stack more standing still, one less moving; the tenth gives Blackout Drunk and ends the brew,
// as does the last stack lost. Moving is any of the movement flags, falling, or 0.5 yd or more in 2D since the last
// tick, so a member moved by splines counts.
struct BlackoutStep
{
    int stacks;
    bool drunk;

    bool operator==(BlackoutStep const&) const = default;
};
inline constexpr int kBlackoutDrunkAt = 10;
inline constexpr float kBlackoutMovedYd = 0.5f;
BlackoutStep BlackoutNext(int stacks, bool moving);
bool BlackoutMoving(bool flagMoving, bool falling, float movedYd);

// A brew lasts while its caster lives and fights. Bloat, Blackout Brew and Brew Bolt fly, so one can land after its
// caster's death has taken the others off. A corpse is still there to ask, and an alemental that evades walks home
// alive.
template <typename Caster>
bool BrewHolds(Caster const* caster)
{
    return caster && caster->IsAlive() && caster->IsEngaged();
}

// A Bloat's spray stays while its host carries the Bloat of whoever summoned it: a second caster's takes the first
// one's place, and brings sprays of its own. The core takes an empty GUID for anybody's Bloat, so none stays for it.
template <typename Host, typename Guid>
bool SprayStays(Host const* host, std::uint32_t bloat, Guid const& summoner)
{
    return host && !summoner.IsEmpty() && host->HasAura(bloat, summoner);
}

// An evade strips a brawler's illusion, and he takes it back as an aura alone. The illusions are channels without an
// end: one he cast on himself he would channel for good, and neither chase nor swing.
template <typename Brawler>
void KeepIllusion(Brawler& brawler, std::uint32_t illusion)
{
    if (illusion && !brawler.HasAura(illusion))
        brawler.AddAura(illusion, &brawler);
}

// The Carrot Door's aura comes off once Hoptallus is done.
bool CarrotDoorOpen(Encounter hoptallus);

// The auras a boss's fight leaves on a member, his creatures' among them. The instance takes them off as it ends.
std::vector<std::uint32_t> const& PlayerAuras(std::uint32_t boss);

// A spot on the floor: the fights measure in 2D.
struct Spot
{
    float x = 0;
    float y = 0;
};

// Ook-Ook goes bananas under 90, 60 and 30% health, a stack each time.
bool BananasDue(float healthPct, std::uint32_t stacks);

// Hoptallus's Tracking Carrot circles him at 10 yd, a sixteenth of a half turn a step, either way round.
inline constexpr float kCarrotYd = 10.0f;
Spot CarrotSpot(Spot const& boss, std::uint32_t step, bool clockwise);

// Yan-Zhu's eight bubble shields stand 3 yd round him, an eighth of a turn apart.
inline constexpr std::uint8_t kBubbleShields = 8;
inline constexpr float kShieldYd = 3.0f;
Spot ShieldSpot(Spot const& boss, std::uint8_t shield);

// Bloat's two stalkers spray in front of their host and behind: the first faces as the host does, the second away.
inline constexpr std::uint8_t kBloatStalkers = 2;
float StalkerFacing(float host, std::uint8_t stalker);

// Carbonation spares whoever stands within 3 yd of a living bubble. The first of the six is the melee bubble, 8 yd from
// Yan-Zhu toward his victim, so whoever it shelters is still in his melee reach.
inline constexpr std::uint8_t kFizzyBubbles = 6;
inline constexpr float kShelterYd = 3.0f;
inline constexpr float kMeleeBubbleYd = 8.0f;
Spot MeleeBubble(Spot const& boss, Spot const& victim);
bool Sheltered(Spot const& member, std::span<Spot const> bubbles);
}

#endif
