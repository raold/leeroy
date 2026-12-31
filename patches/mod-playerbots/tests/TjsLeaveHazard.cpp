// Patch 0097: TjsLeaveHazardAction::Execute and StepLeastBad, with the hazard tags and keys they log by, come from the
// applied module. A step a wall cuts short can end inside a hazard (Codex P2 on #697): the end of the walk is what must
// be clear, and the least-bad step weighs those ends. The world (the hazards, the ring spots, where each walk ends) and
// the log are game boundaries.
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <iostream>
#include <stdexcept>
#include <string>
#include <unordered_set>
#include <vector>

#include "TJSRules.h"

using uint16 = std::uint16_t;
using int16 = std::int16_t;
using uint32 = std::uint32_t;
using uint64 = std::uint64_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "tjs leave hazard regression: " << what << "\n";
    throw std::runtime_error(what);
}

bool same(TjsRules::Point a, TjsRules::Point b) { return TjsRules::Distance(a, b) < 0.01f; }
}  // namespace

struct Event
{
};
struct ObjectGuid
{
    uint32 counter = 0;
    uint32 GetCounter() const { return counter; }
};
struct Player
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
    ObjectGuid GetGUID() const { return {42}; }
};

struct Position
{
    Position(float px, float py, float pz) : x(px), y(py), z(pz) {}
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
    float x;
    float y;
    float z;
};

#include "TjsHazardTag.inc"
;
#include "TjsHazardsStruct.inc"
;
#include "TjsTagOf.inc"
#include "TjsHazardKey.inc"

// The log: each line's format and arguments.
struct LogLine
{
    std::string format;
    uint32 bot;
    uint32 source;
    uint32 guid;
    float from;
    float to;
};
std::vector<LogLine> logged;
void Log(char const* format, uint32 bot, uint32 source, uint32 guid, float from, float to)
{
    logged.push_back({format, bot, source, guid, from, to});
}
#define LOG_INFO(filter, format, ...) Log(format, __VA_ARGS__)
std::size_t const LOGGED_HAZARDS_CAP = 256;

// The live hazards, the ring spots the bot weighs, and where a walk toward each ring spot ends.
TjsHazards world;
std::vector<Position> ring;
std::vector<TjsRules::Point> ends;

TjsHazards TjsLiveHazards(Player*) { return world; }
std::vector<Position> TjsStepSpots(Player*, TjsHazards const&) { return ring; }
bool TjsClearOf(TjsHazards const& hazards, TjsRules::Point spot)
{
    return TjsRules::NearestEdge(spot, hazards.zones, hazards.waves).clearance >= 0.0f;
}

TjsRules::Point EndOf(Position const& to)
{
    for (std::size_t i = 0; i < ring.size(); ++i)
        if (same({ring[i].x, ring[i].y, ring[i].z}, {to.x, to.y, to.z}))
            return ends[i];
    return {to.x, to.y, to.z};
}

// The bot, where it stands.
Player me;

// Patch 0123: whether a step ends on a floor below the bot's, how often that was asked, and the tries that ended with a
// refused spot and no step at all.
struct StepAway
{
    bool refused = false;
};
std::function<bool(float, float)> lowerFloor = [](float, float) { return false; };
int floorsAsked = 0;
int stays = 0;

class TjsLeaveHazardAction
{
public:
    bool Execute(Event event);
    bool StepLeastBad(TjsHazards const& hazards, std::vector<TjsRules::Point> const& reachable);

    std::vector<TjsRules::Point> walked;  // where each move ended

private:
    Player* bot = &me;
    std::unordered_set<uint64> _loggedHazards;

    bool WalkEnd(Position const& to, TjsRules::Point& end)
    {
        end = EndOf(to);
        return true;
    }
    bool MovePathed(Position const& to)
    {
        walked.push_back({to.x, to.y, to.z});
        return true;
    }
    bool KeepsTheFloor(float x, float y, float /*z*/, StepAway& step)
    {
        ++floorsAsked;
        if (!lowerFloor(x, y))
            return true;
        step.refused = true;
        return false;
    }
    bool NoStepLeft(StepAway const& step)
    {
        stays += step.refused ? 1 : 0;
        return false;
    }
};

#include "TjsLeaveHazardExecute.inc"
#include "TjsStepLeastBad.inc"

int main()
{
    // One 10 yd keep-out at the bot's feet, a Sha Residue pool's, and two ring spots 12 yd out.
    world.zones = {{{0.0f, 0.0f, 0.0f}, 10.0f}};
    world.zoneTags = {{SPELL_SHA_RESIDUE, 0}};
    ring = {Position(12.0f, 0.0f, 0.0f), Position(0.0f, 12.0f, 0.0f)};

    // No wall: the first ring spot, clear, is where the bot goes.
    ends = {{12.0f, 0.0f, 0.0f}, {0.0f, 12.0f, 0.0f}};
    {
        TjsLeaveHazardAction action;
        check(action.Execute(Event()) && action.walked.size() == 1 && same(action.walked[0], ends[0]),
              "an open step is taken");
    }

    // A wall cuts the first step short at 8 yd, inside the keep-out: the second, clear, is taken instead.
    ends = {{8.0f, 0.0f, 0.0f}, {0.0f, 12.0f, 0.0f}};
    {
        TjsLeaveHazardAction action;
        check(action.Execute(Event()), "a clear step is taken");
        check(action.walked.size() == 1 && same(action.walked[0], ends[1]),
              "a step a wall cuts short inside the keep-out is not taken");
    }

    // Both cut short inside: the least-bad step weighs where the walks end, not the ring spots, and takes the one
    // farthest from the nearest edge: 9 yd out, 1 yd inside it. It logs that once per hazard.
    ends = {{8.0f, 0.0f, 0.0f}, {0.0f, 9.0f, 0.0f}};
    {
        TjsLeaveHazardAction action;
        check(action.Execute(Event()), "no step ends clear: the least-bad one is taken");
        check(action.walked.size() == 1 && same(action.walked[0], ends[1]),
              "the least-bad step weighs the ends of the walks, not the ring spots");
        check(logged.size() == 1 && logged[0].format.rfind("tjs_hazard_step reason=least_bad", 0) == 0 &&
                  logged[0].bot == 42 && logged[0].source == SPELL_SHA_RESIDUE && logged[0].guid == 0 &&
                  std::fabs(logged[0].from + 10.0f) < 0.01f && std::fabs(logged[0].to + 1.0f) < 0.01f,
              "it logs the bot, the hazard and the yards outside its edge, from and to");
        action.Execute(Event());
        check(action.walked.size() == 2 && logged.size() == 1, "the same hazard again: it steps, and logs nothing");
        TjsLeaveHazardAction other;
        other.Execute(Event());
        check(logged.size() == 2, "each bot logs a hazard once");
    }

    // Patch 0123: a spot on a lower floor is no step, neither as the first clear one nor as the least bad.
    {
        ends = {{12.0f, 0.0f, 0.0f}, {0.0f, 12.0f, 0.0f}};
        lowerFloor = [](float x, float) { return x > 1.0f; };
        TjsLeaveHazardAction action;
        check(action.Execute(Event()) && action.walked.size() == 1 && same(action.walked[0], ends[1]) && stays == 0,
              "the clear spot on its own floor is taken");
        ends = {{8.0f, 0.0f, 0.0f}, {0.0f, 9.0f, 0.0f}};
        lowerFloor = [](float, float y) { return y > 1.0f; };
        check(action.Execute(Event()) && action.walked.size() == 2 && same(action.walked[1], ends[0]) && stays == 0,
              "the least bad of those on its own floor is taken");
        lowerFloor = [](float, float) { return true; };
        check(!action.Execute(Event()) && action.walked.size() == 2 && stays == 1,
              "with nothing on its own floor it stays, and that is said");
        lowerFloor = [](float, float) { return false; };
    }

    // A least-bad end deeper in than where the bot stands is no step.
    logged.clear();
    {
        me.x = 8.0f;
        TjsLeaveHazardAction action;
        check(!action.StepLeastBad(world, {{2.0f, 0.0f, 0.0f}}) && action.walked.empty() && logged.empty(),
              "an end deeper in the keep-out is not taken");
        me.x = 0.0f;
    }

    // The logged hazards stay under 256 a bot: the 257th clears them, so the first logs again.
    {
        TjsLeaveHazardAction action;
        TjsHazards pools;
        pools.zoneTags = {{SPELL_SHA_RESIDUE, 0}};
        for (int i = 0; i <= 256; ++i)
        {
            pools.zones = {{{20.0f * float(i), 0.0f, 0.0f}, 10.0f}};
            me.x = 20.0f * float(i);
            action.StepLeastBad(pools, {{me.x, 9.0f, 0.0f}});
        }
        check(logged.size() == 257, "257 pools: each logged once");
        pools.zones = {{{0.0f, 0.0f, 0.0f}, 10.0f}};
        me.x = 0.0f;
        action.StepLeastBad(pools, {{0.0f, 9.0f, 0.0f}});
        check(logged.size() == 258, "the cap cleared the logged hazards: the first pool logs again");
    }

    std::cout << "tjs leave hazard: ok\n";
    return 0;
}
