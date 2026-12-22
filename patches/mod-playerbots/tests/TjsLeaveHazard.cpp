// Patch 0097: TjsLeaveHazardAction::Execute comes from the applied module. A step a wall cuts short can end inside
// a hazard (Codex P2 on #697): the end of the walk is what must be clear, and the least-bad step weighs those ends.
// The world (the hazards, the ring spots, where each walk ends) is a game boundary.
#include <cstddef>
#include <iostream>
#include <stdexcept>
#include <vector>

#include "TJSRules.h"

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
struct Player
{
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

struct TjsHazards
{
    std::vector<TjsRules::Zone> zones;
    std::vector<TjsRules::Wave> waves;
};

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

class TjsLeaveHazardAction
{
public:
    bool Execute(Event event);

    std::vector<TjsRules::Point> walked;     // where each move ended
    std::vector<TjsRules::Point> weighed;    // what the least-bad step was given
    bool leastBad = false;

private:
    Player* bot = nullptr;

    // A step cut short where something blocks the straight line, then walked.
    bool MoveToSpot(Position const& to)
    {
        walked.push_back(EndOf(to));
        return true;
    }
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
    bool StepLeastBad(TjsHazards const&, std::vector<Position> const& spots)
    {
        leastBad = true;
        for (Position const& spot : spots)
            weighed.push_back({spot.x, spot.y, spot.z});
        return false;
    }
    bool StepLeastBad(TjsHazards const&, std::vector<TjsRules::Point> const& spots)
    {
        leastBad = true;
        weighed = spots;
        return false;
    }
};

#include "TjsLeaveHazardExecute.inc"

int main()
{
    // One 10 yd keep-out at the bot's feet, two ring spots 12 yd out.
    world.zones = {{{0.0f, 0.0f, 0.0f}, 10.0f}};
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

    // Both cut short inside: the least-bad step weighs where the walks end, not the ring spots.
    ends = {{8.0f, 0.0f, 0.0f}, {0.0f, 9.0f, 0.0f}};
    {
        TjsLeaveHazardAction action;
        action.Execute(Event());
        check(action.walked.empty(), "no step ends clear: none is walked as if it were");
        check(action.leastBad && action.weighed.size() == 2 && same(action.weighed[0], ends[0]) &&
                  same(action.weighed[1], ends[1]),
              "the least-bad step weighs the ends of the walks");
    }

    std::cout << "tjs leave hazard: ok\n";
    return 0;
}
