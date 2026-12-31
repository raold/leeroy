// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_TJS_POLICY_H
#define MOD_LEEROY_TJS_POLICY_H

#include <cstddef>
#include <cstdint>
#include <ctime>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

// Temple of the Jade Serpent (map 960): the decisions of its scripts that need no game objects. Only our own
// constants live here; pandaria's positions and spell sets stay in the ported files.
namespace Leeroy::TjsPolicy
{
// "tjs_encounter boss=<boss> event=<event> ms=<since the pull> alive=<players> deaths=<players since the pull>", with
// " reason=<reason>" when there is one.
std::string EncounterLine(std::string_view boss, std::string_view event, std::uint32_t ms, unsigned alive,
    unsigned deaths, std::string_view reason = {});

// "tjs_engaged boss=<boss> by=player|pet|creature entry=<the creature's, 0 for a player>": who a boss's fight started
// with. A line of its own, since the dojo's judge takes only the events it knows from tjs_encounter.
std::string EngagedLine(std::string_view boss, bool player, bool playersOwn, std::uint32_t entry);

// The save, after the core's header and boss states: the courtyard kills and whether Liu was summoned. "T J S B", so a
// pandaria save ("T J S" then its door and Liu numbers) is refused at its fourth character and loads nothing. The core
// keeps only a header's letters, so the fourth is a letter: B, the second format.
inline constexpr char const* SaveHeader = "TJSB";
inline constexpr std::uint32_t SavedCourtyardAt = 0;
inline constexpr std::uint32_t SavedLiuSummonedAt = 1;
inline constexpr std::uint32_t SavedCount = 2;

// The instance saves only through these, with itself as the store (its InstanceScript's persistent data), so the
// tests can round-trip the same calls on a store that behaves like the core's.
template <typename Store>
void DeclareSave(Store& store)
{
    store.SetPersistentDataCount(SavedCount);
}

template <typename Store>
std::uint32_t SavedCourtyardKills(Store const& store)
{
    return store.GetPersistentData(SavedCourtyardAt);
}

template <typename Store>
void SaveCourtyardKills(Store& store, std::uint32_t kills)
{
    store.StorePersistentData(SavedCourtyardAt, kills);
}

template <typename Store>
bool SavedLiuSummoned(Store const& store)
{
    return store.GetPersistentData(SavedLiuSummonedAt) != 0;
}

template <typename Store>
void SaveLiuSummoned(Store& store)
{
    store.StorePersistentData(SavedLiuSummonedAt, 1);
}

// Liu comes at the 17th courtyard kill (the Minions of Doubt and the Lesser Sha before her).
inline constexpr std::uint32_t LiuAfterKills = 17;
bool LiuDue(std::uint32_t courtyardKills);

// Liu is a summon, so a restart loses her: summon her again once the map is up when she was summoned and is not
// beaten. Never before her summons, never after her death.
bool ResummonLiu(bool liuSummoned, bool liuDone);

// Whether a Serpent Warrior sets off now, sent or by its own evade: once, and only alive.
bool WarriorLeaves(bool alive, bool leaving);

// A trial foe takes up Intensity once a fight, at the first hit of a player or a pet on it or its partner. Triggered,
// since the core's DoCast refuses any other cast while Agony is being cast, and nothing would try again; an instant
// triggered cast leaves Agony running.
template <typename Ai>
void TakeUpIntensity(Ai& ai, std::uint32_t spell, bool& fighting, bool hasIntensity)
{
    if (fighting || hasIntensity)
        return;

    fighting = true;
    ai.DoCastSelf(spell, true);
}

// The doors, as the instance's DoorData rows give them (the core ANDs every row of a door: a room door shuts while its
// boss fights, a passage opens once its boss is done). The twin dragons door 213544 opens once Mari and Lorewalker are
// done, and shuts while Liu fights.
bool TwinDoorOpen(bool mariDone, bool loreDone, bool liuInProgress);
// The two exits, 213549 and 213550, once Mari and Lorewalker are done.
bool ExitsOpen(bool mariDone, bool loreDone);
// The Sha's door 213548 once Liu is done, shut while the Sha fights.
bool ShaDoorOpen(bool liuDone, bool shaInProgress);
// Mari's door 213545, shut while she fights.
bool MariDoorOpen(bool mariInProgress);

// pandaria's IsWipe(): no living player who is not a game master on the map.
bool IsWipe(unsigned livingNonGmPlayers);

// Lorewalker's two stories. The instance's forced variant (set only by mod-dojo) wins over the roll.
enum class Variant : std::uint32_t
{
    Suns = 0,
    Trial = 1
};

enum class ForcedVariant : std::uint32_t
{
    None = 0,
    Suns = 1,
    Trial = 2
};

// roll is urand(0, 1), pandaria's draw: 0 the suns, 1 the trial.
Variant PickVariant(std::uint32_t roll, std::uint32_t forced);

// M6: the story told, for the observer, in ForcedVariant's numbers, so a forced run reads its own forcing back.
std::uint32_t ToldVariant(Variant variant);

// The point d yards along orientation o from (x, y), with no combat reach: pandaria's
// GetPositionWithDistInOrientation.
std::pair<float, float> Ahead(float x, float y, float o, float d);

// Hydrolance's volleys in pandaria's order: bottom, then left, then right, then bottom again.
enum class HydroPhase : std::uint32_t
{
    Bottom = 1,
    Left = 2,
    Right = 3
};

// Where Mari faces for a volley; any other number reads as the bottom's.
float HydroFacing(std::uint32_t phase);
HydroPhase NextHydroPhase(std::uint32_t phase);

// Whether a Bubble Burst that was refused or cut is cast again. Its end is the only way into phase two, so she would
// stay in her bubble without it: always, but not once she is dead, out of her fight, beaten or already washing.
bool BurstAgain(bool alive, bool engaged, bool beaten, bool washing);

// A scripted kill's killer, as raw guids: the loot recipient while alive in the instance, else the first living
// member, else nobody (0), when there is no kill and the encounter resets.
std::uint64_t Killer(std::uint64_t lootRecipient, std::vector<std::uint64_t> const& livingMembers);

// One figment for each living member.
std::uint32_t FigmentCount(std::vector<bool> const& membersAlive);

// One Bounds of Reality and its figments. The spell (117665) is channeled, so its aura goes up in the Sha's update after
// the cast, while its figments are made in the cast's own call: they can all be dead before the aura is there. AuraUp()
// and FigmentDied() say whether the Bounds end now, by their figments. AuraGone() ends them with their aura, and says
// whether they were still open: then it ran out, or something took it off.
class BoundsWave
{
public:
    // The cast, with the figments it makes. Their number is Generation() from here on.
    void Begin(std::uint32_t figmentsMade);
    bool AuraUp();
    // One left from an earlier Bounds counts for nothing.
    bool FigmentDied(std::uint32_t generation);
    bool AuraGone();
    // The Sha died or evaded. The generation goes on, so no figment of an earlier pull shares the next one's.
    void Clear();
    std::uint32_t Generation() const;

private:
    bool EndsNow();

    std::uint32_t current = 0;
    std::uint32_t made = 0;
    std::uint32_t dead = 0;
    bool open = false;
    bool up = false;
};

// Finding 11's floors: the wading pool at 174.16-174.17, the lower pool at 170.19-170.21, the dry walkway at 174.698.
// Wash Away spares anyone above the wading pool.
bool OutOfPool(float z);
// Corrupted Waters in the wading pool: pandaria's reach (20 yd in front of the room's centre, 14 behind it), our band.
bool InWadingPool(float z, float distance, bool inFrontArc);
// And in the lower pool, within 30 yd of the room's centre.
bool InLowerPool(float z, float distance);

struct Point
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
};

// Where a Corrupt Living Water lands: the foot of the fountain nearest (x, y), 8 yd from it toward the room's centre,
// on the wading floor (Task 4's navcheck).
Point WaterFoot(float x, float y);

// Mari's combat reach and bounding radius, kept through her display and scale changes.
inline constexpr float MariReach = 16.5f;

// F-K: the Scroll starts Lorewalker's story, and a restart brings it back dead with its 2 h respawn. The instance
// respawns it only before the story: Lorewalker not started (0) or failed (2), never in progress (1), where a grid
// reload would offer a second start, nor done (3).
bool ScrollComesBack(bool scrollDead, std::uint32_t loreState);

// C1 (re-review r2 N2): each return of the Scroll is logged once, "tjs_scroll_back path=<object|spawn_id>": its dead
// object respawned, or (its corpse decayed and took the object) the map respawning its spawn id.
// GetData(DATA_SCROLL_BACK_PATH) reads the last one's path in these numbers.
enum class ScrollBack : std::uint32_t
{
    None = 0,
    Object = 1,
    SpawnId = 2
};
std::string ScrollBackLine(ScrollBack path);

// No creature of these spawns comes back for `seconds`: not one that lives and leaves now, not one already dead. Both
// times count. The map brings a spawn back at its saved time unless a living object of it stands. But a corpse saves
// its creature's own time again as it decays, and a creature loaded dead also rises at its own time.
template <typename Map, typename SpawnIds>
void KeepAway(Map& map, SpawnIds const& spawnIds, std::time_t now, std::uint32_t seconds)
{
    for (auto const spawnId : spawnIds)
    {
        std::time_t back = now + seconds; // the core takes it by reference and may write it
        map.SaveCreatureRespawnTime(spawnId, back);

        auto const [first, last] = map.GetCreatureBySpawnIdStore().equal_range(spawnId);
        for (auto it = first; it != last; ++it)
        {
            it->second->SetRespawnDelay(seconds);
            if (!it->second->IsAlive())
                it->second->SetRespawnTime(seconds);
        }
    }
}

// The fifth Haunting Sha's death corrupts Zao.
bool ZaoCorruptsAt(std::uint32_t sunsDefeated);

// The trial foes: the first to die drops nothing, so the other one holds Lorewalker's loot.
inline constexpr std::uint32_t StrifeEntry = 59051;
inline constexpr std::uint32_t PerilEntry = 59726;
std::uint32_t TrialLootHolder(std::uint32_t firstDeadEntry);

// The bosses' numbers in the instance.
inline constexpr std::uint32_t BossMari = 0;
inline constexpr std::uint32_t BossLorewalker = 1;
inline constexpr std::uint32_t BossLiu = 2;
inline constexpr std::uint32_t BossSha = 3;

// The auras a boss's spells and its summons' spells put on players, to take off at its beaten blow. Never a DoneBuff.
std::vector<std::uint32_t> const& PlayerAuras(std::uint32_t boss);

// The buffs the encounters give on purpose: Lorewalkers' Alacrity, Mari's Blessing and Purified Water.
std::vector<std::uint32_t> const& DoneBuffs();
}

#endif
