// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_MECHANIC_SPACING_H
#define MOD_LEEROY_MECHANIC_SPACING_H

#include "LeeroyHazardPolicy.h"
#include "LeeroyMechanicPolicy.h"

#include <cstdint>
#include <optional>
#include <vector>

// Two additions to the mechanic responder, from the Death and Decay micro-sim (X1, X2b):
// - Encounter spacing (Leeroy.Mechanics.Spacing): while a listed boss is in combat and no mechanic binds them, the
//   responder's healers and ranged keep a boss's random-target ground effect's reach from every other member, so one
//   landing catches one body. A crowded bot steps away from the members inside that distance, a few yards an answer.
//   Melee and tanks stay on the boss.
// - Stop casts (Leeroy.Mechanics.StopCasts): a bound member standing inside an area it must leave stops its cast
//   (or a channel that holds it still) to walk out: playerbots moves nobody while a cast is being prepared.
// Pure decisions and geometry; Guild/MechanicJob.cpp applies them.
namespace Leeroy::Guild
{
// A listed fight: its map, its boss's creature entry (the normal entry: every difficulty spawns under it) and the
// distance its healers and ranged keep from every other member.
struct SpacingEncounter
{
    std::uint32_t map = 0;
    std::uint32_t boss = 0;
    float yards = 0;
};
// Lady Deathwhisper: Death and Decay lands on a random member, 8 yards plus the target's 1.5-yard reach.
inline constexpr SpacingEncounter kSpacingEncounters[] = {
    {631, 36855, 9.5f},
};
// The listed fight on a map, if any.
std::optional<SpacingEncounter> SpacingEncounterOn(std::uint32_t map);

// The farthest one answer moves a bot, the least, and how far past the spacing it clears the nearest member (so a bot
// that got there is not asked again at once).
inline constexpr float kSpacingStepYards = 3.0f;
inline constexpr float kSpacingMinStepYards = 0.5f;
inline constexpr float kSpacingSlackYards = 0.5f;
// A bot takes a new step at most this often; its own AI cadence may make it rarer (0.1-0.3 s under the owner, 0.5-0.7 s
// in an offline raid).
inline constexpr std::uint32_t kSpacingIntervalMs = 250;
// Ranges a step never leaves: playerbots' own stand-offs (SpellDistance 28.5, HealDistance 38.5) less half a yard, so
// stock never walks the bot back. A ranged member stays within this of the boss and of its own target, a healer
// within this of every tank (of the boss when there is none).
inline constexpr float kSpacingRangedYards = 28.0f;
inline constexpr float kSpacingHealerYards = 38.0f;

// Who spaces: healers and ranged.
bool SpacingRole(std::uint8_t role);

// What decides whether one body spaces now.
struct SpacingFacts
{
    bool on = false;      // Leeroy.Mechanics.Spacing, with the responder on
    bool engaged = false; // its instance's listed boss is alive and in combat
    std::uint8_t role = 0;
    bool combat = false;  // the body is in combat
    bool bound = false;   // a mechanic in force binds it: it is answering that, not idle
    bool yielded = false; // the raid lead's order or a stock forced move owns it for now
    bool hazard = false;  // it stands in a known ground hazard: the hazard exit comes first
};
bool SpacingApplies(SpacingFacts const& facts);

// Never fight stock: a forced move the responder did not issue, made less than this ago (a stock raid strategy's own
// positioning, a shade's kite), owns the bot; spacing waits.
inline constexpr std::uint32_t kSpacingStockYieldMs = 3000;
bool SpacingYieldsToStock(bool lastMoveForced, bool lastMoveOurs, std::uint32_t sinceMs);

// A range a step keeps: within `yards` of `at`, or no farther than the bot already stands.
struct SpacingLeash
{
    HazardPoint at;
    float yards = 0;
};
bool SpacingKeepsLeashes(HazardPoint from, HazardPoint to, std::vector<SpacingLeash> const& leashes);

// The nearest other member on the bot's floor (kHazardHeightYards) stands nearer than `yards`.
bool SpacingCrowded(HazardPoint at, std::vector<HazardPoint> const& others, float yards);

// Steps for a crowded bot, best first: away from every member within `yards`, each weighted by how far inside it
// stands; as long as clears the nearest by kSpacingSlackYards, within kSpacingMinStepYards..kSpacingStepYards;
// straight, then turned 30, 60 and 90 degrees either way. Only steps that keep every leash and stand clear of the
// known ground hazards are offered. `fallback` (radians) is the way out when the others stand on the bot. Empty
// when it is not crowded.
std::vector<HazardPoint> SpacingSteps(HazardPoint at, std::vector<HazardPoint> const& others, float yards,
    std::vector<SpacingLeash> const& leashes, std::vector<HazardZone> const& hazards, float reach, float fallback);

// Whether to stop a bound member's cast: Leeroy.Mechanics.StopCasts on, an area to leave (avoid_ground), the member
// inside it, and a cast in progress or a channel that holds it still.
bool MechanicStopsCast(bool on, MechanicKind kind, bool inside, bool casting);
}

#endif
