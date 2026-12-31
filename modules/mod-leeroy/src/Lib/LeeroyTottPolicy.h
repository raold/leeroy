// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_TOTT_POLICY_H
#define MOD_LEEROY_TOTT_POLICY_H

#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

// Throne of the Tides (map 643): the decisions of its scripts that need no game objects.
namespace Leeroy::Tott
{
// "tott_encounter boss=<boss> event=<event> ms=<since the pull> alive=<players> deaths=<players since the pull>"
std::string EncounterLine(std::string_view boss, std::string_view event, std::uint32_t ms, unsigned alive,
    unsigned deaths);

// How far the opening events have gone, by CPP's numbers, which the instance saves.
enum class Progress : std::uint32_t
{
    None = 0,
    FirstInvaders = 1,
    Gauntlet = 2,
    DefenseSystem = 3,
    UlthokArrived = 4,
    NeptulonIntro = 5
};

// A saved number past the last event reads as none.
Progress ProgressOf(std::uint32_t saved);

// What the instance saves beside its boss states, in this order.
inline constexpr std::uint32_t SavedProgressAt = 0;
inline constexpr std::uint32_t SavedSentriesAt = 1;
inline constexpr std::uint32_t SavedCount = 2;

// The instance saves only through these, with itself as the store (its InstanceScript's persistent data), so the
// tests can round-trip the same calls on a store that behaves like the core's.
template <typename Store>
void DeclareSave(Store& store)
{
    store.SetPersistentDataCount(SavedCount);
}

template <typename Store>
Progress SavedProgress(Store const& store)
{
    return ProgressOf(store.GetPersistentData(SavedProgressAt));
}

template <typename Store>
void SaveProgress(Store& store, Progress progress)
{
    store.StorePersistentData(SavedProgressAt, static_cast<std::uint32_t>(progress));
}

template <typename Store>
std::uint32_t SavedSentriesDead(Store const& store)
{
    return store.GetPersistentData(SavedSentriesAt);
}

template <typename Store>
void SaveSentriesDead(Store& store, std::uint32_t dead)
{
    store.StorePersistentData(SavedSentriesAt, dead);
}

// Each event only moves the progress forward, and Ulthok arrives only right after the defense system.
bool ProgressMayMove(Progress from, Progress to);

// Ulthok comes through the ceiling at his trigger once Naz'jar is dead and the defense system was used.
bool CanSummonUlthok(bool nazjarDone, Progress progress);

// The dead Tainted Sentries, counted to four.
std::uint32_t SentryDied(std::uint32_t dead);

// Door 4, to Neptulon, opens on the fourth sentry's death.
bool DoorFourOpen(std::uint32_t sentriesDead);

// What a restarted instance puts back, from its save.
struct Layout
{
    bool defenseUsable = false; // the console, once Naz'jar is dead and until it is used
    bool corridorOpen = false;  // the invisible doors open and the tentacles gone
    bool coralBroken = false;   // the ceiling Ulthok came through
    bool ulthokAtHome = false;  // Ulthok came and is still alive
    bool wingSpawned = false;   // the Unstable Corruptions and the sentries
    bool doorFourOpen = false;
};

Layout Restart(Progress progress, bool nazjarDone, bool ulthokDone, bool ozumatDone, std::uint32_t sentriesDead);

// The health percent at which Naz'jar's next shield comes up, after `done` of them; 0 once both have.
std::uint32_t NazjarShieldAt(std::uint32_t done);

// Naz'jar can't die before both shields, nor while one is up.
bool NazjarMayDie(std::uint32_t shieldsDone, bool shielded);

// A hit's damage, cut so that health stays at `keep` at least; nothing once health is there.
std::uint32_t CappedDamage(std::uint32_t health, std::uint32_t keep, std::uint32_t damage);

// Half of Erunak's health, rounded up: what Ghur'sha's hold leaves him.
std::uint32_t ErunakFloor(std::uint32_t maxHealth);

// Ghur'sha lets Erunak go once Erunak is down to half his health.
bool ErunakReleased(std::uint32_t health, std::uint32_t maxHealth);

// A player near a boss, as the boss's targeting sees them.
struct Member
{
    bool tank = false;    // the boss's current victim
    bool alive = true;
    bool charmed = false;
    bool engaged = true;  // on the boss's threat list
};

// Who Squeeze may take: an engaged member, alive and not charmed, who is not the tank. Places in `members`.
std::vector<std::size_t> SqueezeCandidates(std::vector<Member> const& members);

// Who Enslave may take: as Squeeze, and only while another member would stay free (alive and not charmed).
std::vector<std::size_t> EnslaveCandidates(std::vector<Member> const& members);

// An enslaved member goes free after twenty seconds, or once down to half health.
bool EnslaveEnds(std::uint32_t elapsedMs, float healthPct);

// Why an Enslave ended. Only Half can be the party's doing, and it isn't for a member Ghur'sha took at or below half
// health: they go free in his next update, whoever hit them (EnslaveLine has the health they were taken with).
enum class EnslaveEnd
{
    None,        // it goes on
    Half,        // the member came down to half health before the time was up
    Timer,       // twenty seconds
    Died,        // the member died
    Left,        // the member is gone from the map
    CharmGone,   // the charm came off some other way
    GhurshaDead,
    Reset        // Ghur'sha evaded: a wipe, or everyone out of his reach
};

// The enslaved member, as Ghur'sha finds them in an update.
struct Held
{
    bool here = true;
    bool alive = true;
    bool charmed = true;
    float healthPct = 100.0f;
};

EnslaveEnd EnslaveEndOf(std::uint32_t elapsedMs, Held const& member);

// "tott_enslave player=<id> hp=<percent>": the member and the health Ghur'sha took them with.
std::string EnslaveLine(std::uint32_t player, float healthPct);

// "tott_enslave_end player=<id> ms=<held> hp=<percent> why=<half|timer|died|left|charm_gone|ghursha_dead|reset>", with
// hp=- for a member who is gone: their health is unknown, not nothing.
std::string EnslaveEndLine(std::uint32_t player, std::uint32_t ms, Held const& member, EnslaveEnd why);

// What Absorb Magic takes from a hit, and heals Ghur'sha by: all of it when it has any magic in it.
std::uint32_t AbsorbMagicHeal(std::uint32_t damage, std::uint32_t schoolMask);

// The blow that would kill Ozumat ends the fight instead.
bool OzumatBeaten(std::uint32_t health, std::uint32_t damage);

// The encounter fails once Neptulon is dead or no player is alive.
bool OzumatFails(bool neptulonAlive, unsigned livingPlayers);

// How often a Blight of Ozumat in phase 2 marks whoever stands in it.
inline constexpr std::uint32_t BlightPulseMs = 500;

// What a Blight's pulse does to a member in it.
enum class BlightPulse
{
    Marks,     // the first mark, or one more on this Blight's own
    LeavesOut, // another Blight marks this member: nothing
    TakesOver  // the mark goes on as this Blight's
};

// The core lets no two Blights' marks stand on one member: a new one throws the other off before its first tick, so two
// Blights together would hurt nobody. The Blight whose mark a member has goes on alone; another takes over once a pulse
// of that one is missing. Whether two of Blizzard's hurt twice isn't known; here they hurt as one.
BlightPulse BlightPulseOn(bool marked, bool own, std::uint32_t sinceMs);

struct Point
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
};

// O1: Ozumat where CPP's vehicle held him, and the floor where Neptulon stands.
inline constexpr Point OzumatO1{ -111.39f, 933.09f, 273.88f };
inline constexpr Point NeptulonFloor{ -146.87f, 981.53f, 230.48f };

// The combat reach O1 gives Ozumat, so the floor can reach him.
inline constexpr float OzumatReach = 80.0f;

float Distance(Point a, Point b);

// How far a player's melee reaches a creature with this combat reach: both reaches and 4/3, as our core measures it.
float MeleeRangeTo(float reach);

// The auras a boss can leave on players, to take off when the fight ends. By the boss's number in the instance.
std::vector<std::uint32_t> const& PlayerAuras(std::uint32_t boss);

// What Enslave leaves on a player: the charm and its strength.
std::vector<std::uint32_t> const& EnslaveAuras();

// Whether a player logging in on this map has left Ghur'sha's fight: anywhere but Throne of the Tides.
bool EnslaveLeftTheFight(std::uint32_t mapId);
}

#endif
