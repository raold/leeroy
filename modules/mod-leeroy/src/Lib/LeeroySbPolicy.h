// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_SB_POLICY_H
#define MOD_LEEROY_SB_POLICY_H

#include <array>
#include <cstdint>
#include <optional>
#include <span>
#include <string_view>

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

// Where each boss stands when he appears (decision 4), from persistent data only. They take the states OnAppear can
// see, after BossAI's reset: not started or done.
enum class OokPlace : std::uint8_t
{
    Balcony,
    Floor,
    Dead
};
OokPlace OokOnAppear(std::uint32_t slain, Encounter ook);

enum class HoptallusPlace : std::uint8_t
{
    Keg,
    Landing,
    Dead
};
HoptallusPlace HoptallusOnAppear(bool introDone, Encounter hoptallus);

enum class YanZhuState : std::uint8_t
{
    Inert,
    Attackable,
    Dead
};
YanZhuState YanZhuOnAppear(std::uint8_t wavesDone, Encounter yanZhu);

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

// Red: the regions are empty until the rules are written; then they take provisional shapes that Task 3's navcheck
// checks against the floor.
// The keg's start and Gao's (decision 10).
inline constexpr Region kKegRegion{};
inline constexpr Region kGaoRegion{};

// Each boss's room, for LoadBossBoundaries (decision 9).
inline constexpr Region kOokBoundary{};
inline constexpr Region kHoptallusBoundary{};
inline constexpr Region kYanZhuBoundary{};

// A player in the map, as the scripted starts and the room watch see him.
struct Who
{
    bool gm;
    bool alive;
    bool spirit;
    float x, y, z;
    bool partyAllAlive;
};

// The scripted starts wait for the living (decision 10): no start while any non-GM in the map, or in a present player's
// group, is dead or a spirit, and none until everyone has been alive for 30 s more.
inline constexpr std::uint32_t kStartGraceS = 30;
bool AnyDown(std::span<Who const> mapPlayers);
std::uint32_t AllAliveNext(std::uint32_t allAliveS, bool anyDown);
bool StartFires(Region const& region, std::span<Who const> mapPlayers, std::uint32_t allAliveS);

// The room watch (decision 9): a boss whose room holds no living, non-GM player who isn't a spirit for 5 polls in a
// row evades.
struct RoomWatch
{
    std::uint8_t emptyS = 0;
};
inline constexpr std::uint8_t kRoomEmptyS = 5;
bool CountsForRoom(Who const& who);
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

// The Carrot Door's aura comes off once Hoptallus is done.
bool CarrotDoorOpen(Encounter hoptallus);
}

#endif
