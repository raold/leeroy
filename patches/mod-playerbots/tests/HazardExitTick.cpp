// Game boundaries only. AvoidAoeAction::AvoidFilteredHazard comes from the applied module.
#include <cmath>
#include <cstdint>
#include <iostream>
#include <stdexcept>

using uint32 = std::uint32_t;

void check(bool pass) { if (!pass) throw std::runtime_error("hazard exit tick regression"); }
enum MovementGeneratorType { IDLE_MOTION_TYPE, FOLLOW_MOTION_TYPE, POINT_MOTION_TYPE, ESCORT_MOTION_TYPE };
enum class MovementPriority { MOVEMENT_IDLE, MOVEMENT_NORMAL, MOVEMENT_COMBAT, MOVEMENT_FORCED };
struct MotionMaster
{
    MovementGeneratorType type = IDLE_MOTION_TYPE;
    MovementGeneratorType GetCurrentMovementGeneratorType() const { return type; }
};
struct Player
{
    uint32 map = 533;
    bool moving = false;
    MotionMaster motion;
    uint32 GetMapId() const { return map; }
    bool isMoving() const { return moving; }
    MotionMaster* GetMotionMaster() { return &motion; }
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
// MovementAction::MoveTo and IsWaitingForLastMove as far as the exit meets them: a new spot is refused while the
// last combat walk's own wait runs, and the same spot as the last one is refused as a duplicate.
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
        if (waiting || duplicate)
            return false;
        lastMovement.lastMoveShort = {mapId, x, y};
        bot->moving = true;
        bot->motion.type = POINT_MOTION_TYPE;
        waiting = true;
        return true;
    }
    bool IsWaitingForLastMove(MovementPriority priority)
    {
        check(priority == MovementPriority::MOVEMENT_COMBAT);
        return waiting;
    }
    Player* bot = nullptr;
    LastMovement lastMovement;
    bool waiting = false; // the last walk's own wait still runs
    int moves = 0;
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
    // A fresh pass plans another spot while the first walk's wait runs: that walk still owns the tick.
    filter.x += 3.0f;
    check(action.AvoidFilteredHazard());
    // Its wait over, the new spot sets out.
    action.waiting = false;
    int const moves = action.moves;
    check(action.AvoidFilteredHazard() && action.moves == moves + 1);
    check(action.lastMovement.lastMoveShort.GetExactDist2d(filter.x, filter.y) < 0.01f);
    // Another mover took the bot elsewhere: the tick goes on to the other actions, as before...
    action.waiting = true;
    bot.motion.type = FOLLOW_MOTION_TYPE;
    filter.x += 3.0f;
    check(!action.AvoidFilteredHazard());
    bot.moving = false;
    bot.motion.type = IDLE_MOTION_TYPE;
    check(!action.AvoidFilteredHazard());
    // ...but the spot of an exit walked before is no duplicate once its wait is over: it sets out again.
    filter.x -= 3.0f;
    action.waiting = false;
    check(action.AvoidFilteredHazard() && bot.moving && bot.motion.type == POINT_MOTION_TYPE);
    std::cout << "hazard exit tick production-method regressions passed\n";
}
