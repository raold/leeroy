// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_HUMANIZER_JOB_H
#define MOD_LEEROY_HUMANIZER_JOB_H
#include "LeeroyHumanizer.h"
#include <chrono>
#include <cstdint>
#include <optional>
#include <utility>
#include <vector>
class Player;
class PlayerbotAI;
namespace Leeroy::Guild
{
// Leeroy.Humanizer.* (pure policy LeeroyHumanizer): the owner's group's cast bots, and the bodies the mechanic
// responder moves, depart a little from machine precision the way he moves (H1 personal space, H2 reaction delays,
// H3 standing facing nudges), each member by its own skill profile (Leeroy.Humanizer.Profiles), and a minute's
// counters measure it (humanizer_minute, and humanizer_member every 10 minutes for the spread between members).
// Leeroy.Humanizer.Enable = 0 changes nothing a bot does.
void ReloadHumanizer();
// World thread: every 250 ms the facing clocks of his group's cast bots, once a second the minute's sample.
void TickHumanizer(std::uint32_t diffMs);
void FlushHumanizerSummary();

// Any thread: whether a knob acts now (Leeroy.Humanizer.Enable and its own switch).
bool HumanizerSpaceOn();
bool HumanizerDelayOn();

// World thread, from the play-style table (PlayStyle.cpp): each cast member's skill hint as the mind derived it from
// her persona (Humanizer::Hint), replacing the last table's whole; a member left out has none. A member's profile is
// drawn again when its hint changes. The hints outlast the table's connection: a persona's skill does not change
// with the mind, and the next table replaces them.
void HumanizerHints(std::vector<std::pair<std::uint32_t, Humanizer::Hint>> const& hints);

// Map threads, from the hazard and mechanic jobs, for one member.
// H1: `candidates` (best first) reordered for the member's personal space against `others` (other members' positions
// and the spots they walk to); nothing while the knob is off or for a tank. A spot it makes from the first (turned
// round the bot when every one is crowded, or, with a profile, its precision's copy a little off it) is put in front
// only where `keeps` (the margins the job made its spots with) still holds. `leaving`: the bot's position when it
// leaves an area it stands in, as each job reads it (Humanizer::SpaceOrder); a site that cannot tell passes it.
void HumanizerSpace(std::uint32_t guid, Humanizer::Role role, HazardPoint from, std::optional<HazardPoint> toward,
    std::optional<HazardPoint> leaving, std::vector<HazardPoint>& candidates, std::vector<HazardPoint> const& others,
    Humanizer::SpotCheck const& keeps = {});
// H2 urgent: a fresh draw of the member's delay (its profile's, a lapse included), anchored at the exposure's onset
// when the job knows it (Humanizer::UrgentWaitFor): what is left of it after the jobs' own latency, 0 when nothing is
// left or when setting out after the rest would miss the deadline. No onset: the whole draw from now.
std::uint32_t HumanizerUrgentDelayMs(std::uint32_t guid, std::uint64_t nowMs, std::optional<std::uint64_t> onsetMs,
    std::optional<std::uint64_t> deadlineMs, std::uint32_t travelMs);
// H2 normal, on follow. HumanizerFollowing: the knob is on and the bot follows the last pass's master (a cheap first
// question for every bot that follows). HumanizerFollowHolds: true while a member of the last pass waits out its start
// from rest; `walking`: its own movement runs; `away`: its follow goal lies beyond where follow stops.
bool HumanizerFollowing(PlayerbotAI* ai);
bool HumanizerFollowHolds(Player* bot, PlayerbotAI* ai, bool walking, bool away);
// The member's role as the last pass read it (none for a body it has not seen).
std::optional<Humanizer::Role> HumanizerRoleOf(std::uint32_t guid);
// World thread, from the hazard and mechanic jobs' ticks, for a bot in an urgent wait: interrupts (through playerbots,
// on its next update) a cast it began during the wait that would outlast it (Humanizer::InterruptForHold). True when
// it did.
bool HumanizerInterruptHeldCast(Player* bot, Humanizer::Hold const& hold);

// World thread: times the humanizer's own work there (its pass, the hazard and mechanic jobs' held-cast scans, the
// member lines and persona hints) into the minute's world_us, which playerbots' pmon does not see. Two steady clock
// reads; nothing allocated.
class HumanizerWorldTimer
{
public:
    HumanizerWorldTimer() : _start(std::chrono::steady_clock::now()) { }
    ~HumanizerWorldTimer();
    HumanizerWorldTimer(HumanizerWorldTimer const&) = delete;
    HumanizerWorldTimer& operator=(HumanizerWorldTimer const&) = delete;

private:
    std::chrono::steady_clock::time_point _start;
};
}
#endif
