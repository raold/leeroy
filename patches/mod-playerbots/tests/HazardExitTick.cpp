// Game boundaries only. AvoidAoeAction::AvoidFilteredHazard comes from the applied module.
#include <cmath>
#include <cstdint>
#include <iostream>
#include <stdexcept>

using uint32 = std::uint32_t;

void check(bool pass) { if (!pass) throw std::runtime_error("hazard exit tick regression"); }
enum class MovementPriority { MOVEMENT_IDLE, MOVEMENT_NORMAL, MOVEMENT_COMBAT, MOVEMENT_FORCED };
// MotionMaster::GetDestination: the final point of the spline the bot walks, while it walks one.
struct MotionMaster
{
    bool walking = false;
    float x = 0, y = 0;
    bool GetDestination(float& ox, float& oy, float& oz)
    {
        ox = x;
        oy = y;
        oz = 0;
        return walking;
    }
};
struct Player
{
    uint32 map = 533;
    bool channelling = false; // a channel that holds it where it stands (Unit::IsMovementPreventedByCasting)
    MotionMaster motion;
    uint32 GetMapId() const { return map; }
    bool isMoving() const { return motion.walking; }
    MotionMaster* GetMotionMaster() { return &motion; }
    bool IsMovementPreventedByCasting() const { return channelling; }
    void Walk(float x, float y)
    {
        motion = {true, x, y};
    }
};
struct WorldPosition
{
    uint32 map = 0;
    float x = 0, y = 0;
    uint32 GetMapId() const { return map; }
    float GetExactDist2d(float ox, float oy) const { return std::hypot(x - ox, y - oy); }
};
struct LastMovement
{
    WorldPosition lastMoveShort;
    float lastdelayTime = 0; // above nought: the last MoveTo's own wait still runs
    void setShort(WorldPosition point) { lastMoveShort = point; }
};
class PlayerbotHazardFilter
{
public:
    bool exit = true;
    float x = 3130.0f, y = -3150.0f, z = 293.3f;
    bool HazardExit(Player*, float& ox, float& oy, float& oz)
    {
        ox = x;
        oy = y;
        oz = z;
        return exit;
    }
    static PlayerbotHazardFilter*& Slot() { static PlayerbotHazardFilter* slot = nullptr; return slot; }
    static PlayerbotHazardFilter* Get() { return Slot(); }
};
#define AI_VALUE(type, name) this->lastMovement
// MovementAction::MoveTo as the exit meets it: refused while the last move's own wait runs (IsWaitingForLastMove,
// combat priority) and for the same spot as the last move (IsDuplicateMove).
class AvoidAoeAction
{
public:
    bool AvoidFilteredHazard();
    bool MoveTo(uint32 mapId, float x, float y, float, bool, bool, bool, bool, MovementPriority priority)
    {
        check(priority == MovementPriority::MOVEMENT_COMBAT && mapId == bot->GetMapId());
        ++moves;
        bool const duplicate = lastMovement.lastMoveShort.GetMapId() == mapId
            && lastMovement.lastMoveShort.GetExactDist2d(x, y) < 0.01f;
        if (lastMovement.lastdelayTime > 0 || duplicate || refuse)
            return false;
        lastMovement.lastMoveShort = {mapId, x, y};
        lastMovement.lastdelayTime = 1000;
        bot->Walk(x, y);
        return true;
    }
    Player* bot = nullptr;
    LastMovement lastMovement;
    bool exitSet = false;
    float exitX = 0.0f;
    float exitY = 0.0f;
    int moves = 0;
    bool refuse = false; // MoveTo refuses for another reason (cannot move, no height)
};
#include "AvoidFilteredHazard.inc"

int main()
{
    Player bot;
    PlayerbotHazardFilter filter;
    AvoidAoeAction action;
    action.bot = &bot;
    check(!action.AvoidFilteredHazard() && action.moves == 0); // no filter installed
    PlayerbotHazardFilter::Slot() = &filter;
    filter.exit = false;
    check(!action.AvoidFilteredHazard() && action.moves == 0); // standing clear: nothing to leave
    filter.exit = true;
    check(action.AvoidFilteredHazard() && action.moves == 1); // the exit sets out
    // The next ticks: MoveTo refuses the same exit while the bot walks to it. The walk owns the tick, so no lower
    // mover (dungeon-clear's follow-tank installs MoveFollow or a glide directly) replaces it.
    for (int tick = 0; tick < 10; ++tick)
        check(action.AvoidFilteredHazard());
    // A fresh pass answers another spot during the exit's own walk: set out for it at once.
    filter.x += 3.0f;
    check(action.AvoidFilteredHazard());
    check(bot.motion.walking && std::fabs(bot.motion.x - filter.x) < 0.01f);
    check(action.AvoidFilteredHazard()); // and that walk owns the tick in turn
    // A mover that records no walk (a module's point move, a follow, a glide) takes the bot elsewhere while the exit's
    // own wait still runs: that wait is the exit's, so it sets out again, for the same spot or a new one.
    bot.Walk(3100.0f, -3140.0f);
    check(action.AvoidFilteredHazard() && bot.motion.walking && std::fabs(bot.motion.x - filter.x) < 0.01f);
    bot.Walk(3100.0f, -3140.0f);
    filter.x += 3.0f;
    check(action.AvoidFilteredHazard() && std::fabs(bot.motion.x - filter.x) < 0.01f);
    // ...and when it was stopped where it stands.
    bot.motion.walking = false;
    filter.x += 3.0f;
    check(action.AvoidFilteredHazard() && bot.motion.walking && std::fabs(bot.motion.x - filter.x) < 0.01f);
    // A fresh answer MoveTo refuses for another reason: the exit's own walk still keeps the tick, tick after tick.
    float const walkingTo = bot.motion.x;
    action.refuse = true;
    filter.x += 3.0f;
    for (int tick = 0; tick < 5; ++tick)
        check(action.AvoidFilteredHazard() && std::fabs(bot.motion.x - walkingTo) < 0.01f);
    action.refuse = false;
    // A channel that holds the bot where it stands stalls any move: none is sent, tick after tick, and the tick goes
    // to the other actions until the channel ends.
    bot.motion.walking = false;
    bot.channelling = true;
    int const sent = action.moves;
    for (int tick = 0; tick < 5; ++tick)
        check(!action.AvoidFilteredHazard());
    check(action.moves == sent);
    bot.channelling = false;
    check(action.AvoidFilteredHazard() && bot.motion.walking && std::fabs(bot.motion.x - filter.x) < 0.01f);
    // Another mover's recorded walk at combat priority (a rezzer walking to a body, a raid strategy's forced move):
    // MoveTo refuses the exit while that walk's wait runs, and the tick goes on to the other actions, as before.
    bot.Walk(3100.0f, -3140.0f);
    action.lastMovement.lastMoveShort = {533, 3100.0f, -3140.0f};
    action.lastMovement.lastdelayTime = 1000;
    filter.x += 3.0f;
    check(!action.AvoidFilteredHazard());
    filter.x -= 3.0f; // also for the spot it walked to before
    check(!action.AvoidFilteredHazard());
    bot.motion.walking = false; // and standing
    check(!action.AvoidFilteredHazard());
    std::cout << "hazard exit tick production-method regressions passed\n";
}
