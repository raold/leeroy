// Patch 0119: a bot left below its leader goes up before it eats or drinks, for as long as it gets anywhere.
// TottRestsAbove, TottMayClimb, TottRestMultiplier and the strategy's part come from the applied module; the elevator's
// trigger, the leader, the creatures and the clock are game boundaries.
#include <algorithm>
#include <cstdint>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>

#include "TOTTRules.h"

using uint32 = std::uint32_t;
using uint64 = std::uint64_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "tott rest regression: " << what << "\n";
    throw std::runtime_error(what);
}
}  // namespace

struct ObjectGuid
{
    uint64 raw = 0;
};
using GuidVector = std::vector<ObjectGuid>;

struct PlayerbotAI;
struct Player
{
    TottRules::Point at{};
    float facing = 0.0f;
    bool moving = false;
    bool alive = true;
    bool inCombat = false;
    PlayerbotAI* ai = nullptr;
    bool IsAlive() const { return alive; }
    bool IsInCombat() const { return inCombat; }
    bool isMoving() const { return moving; }
    float GetOrientation() const { return facing; }
};

struct Creature
{
    TottRules::Point at{};
    bool alive = true;
    bool trigger = false;
    bool attacks = true;
    bool IsAlive() const { return alive; }
    bool IsTrigger() const { return trigger; }
    bool IsValidAttackTarget(Player const* /*target*/) const { return attacks; }
};
template <class Object>
TottRules::Point PointOf(Object const* object)
{
    return object->at;
}

// What stands about, by guid. The bot's value names the hostile ones it can see.
std::map<uint64, Creature> creatures;
namespace ObjectAccessor
{
Creature* GetCreature(Player const& /*source*/, ObjectGuid guid)
{
    auto const found = creatures.find(guid.raw);
    return found == creatures.end() ? nullptr : &found->second;
}
}  // namespace ObjectAccessor

template <class T>
struct Value
{
    T value;
    T Get() const { return value; }
};
struct AiObjectContext
{
    Value<GuidVector> hostile;
    template <class T>
    Value<T>* GetValue(std::string const& name)
    {
        check(name == "nearest hostile npcs", "only the hostile creatures it can see are asked for");
        return &hostile;
    }
};
struct PlayerbotAI
{
    Player* bot = nullptr;
    Player* leader = nullptr;
    AiObjectContext context;
    Player* GetBot() { return bot; }
    Player* GetGroupLeader() { return leader; }
    AiObjectContext* GetAiObjectContext() { return &context; }
};
#define GET_PLAYERBOT_AI(object) ((object)->ai)

struct AreaTrigger
{
    float x;
    float y;
    float z;
};
struct ObjectMgr
{
    std::map<uint32, AreaTrigger> triggers;
    AreaTrigger const* GetAreaTrigger(uint32 id) const
    {
        auto const found = triggers.find(id);
        return found == triggers.end() ? nullptr : &found->second;
    }
};
ObjectMgr objectMgr;
#define sObjectMgr (&objectMgr)

// R13's own choice (tests/TottElevator.cpp).
uint32 elevator = 0;
uint32 TottElevatorFor(Player* /*bot*/) { return elevator; }

uint32 nowMs = 1000;
uint32 getMSTime() { return nowMs; }

#include "TottMayClimb.inc"
#include "TottRestsAbove.inc"

class Action
{
public:
    virtual ~Action() = default;
};
class MovementAction : public Action {};
class UseItemAction : public Action {};
class DrinkAction : public UseItemAction {};
class EatAction : public UseItemAction {};

class TottRestMultiplier
{
public:
    TottRestMultiplier(Player* player, TottRules::Climb& climb) : bot(player), climb(climb) {}
    float GetValue(Action* action);

private:
    Player* bot;
    TottRules::Climb& climb;
};
#include "TottRestMultiplier.inc"

class CataDungeonTottStrategy
{
public:
    explicit CataDungeonTottStrategy(PlayerbotAI* ai) : botAI(ai) {}
    bool EndsRest();
    TottRules::Climb climb;

private:
    PlayerbotAI* botAI;
};
#include "TottEndsRest.inc"

int main()
{
    objectMgr.triggers = {{AREATRIGGER_TOTT_ELEVATOR_UP, {-215.3f, 806.2f, 264.4f}},
                          {AREATRIGGER_TOTT_ELEVATOR_DOWN, {-190.0f, 806.2f, 799.6f}}};
    Player bot;
    Player leader;
    PlayerbotAI ai;
    bot.ai = &ai;
    ai.bot = &bot;
    ai.leader = &leader;
    CataDungeonTottStrategy strategy(&ai);
    TottRestMultiplier multiplier(&bot, strategy.climb);
    DrinkAction drink;
    EatAction eat;
    UseItemAction potion;
    MovementAction move;
    // Whether it goes up first: no rest below, and one it already takes ends.
    auto const goesUp = [&]
    {
        bool const drinks = multiplier.GetValue(&drink) == 1.0f;
        check((multiplier.GetValue(&eat) == 1.0f) == drinks, "R13: food and drink are held alike");
        check(strategy.EndsRest() == !drinks, "R13: a rest ends exactly when no new one may begin");
        check(multiplier.GetValue(&potion) == 1.0f && multiplier.GetValue(&move) == 1.0f,
              "R13: nothing but food and drink is held");
        return !drinks;
    };

    // Forty yards short of the platform, its leader just arrived above and walking off.
    bot.at = {-255.3f, 806.2f, 258.0f};
    leader.at = {-160.0f, 802.0f, 796.8f};
    leader.moving = true;
    elevator = AREATRIGGER_TOTT_ELEVATOR_UP;
    check(goesUp(), "R13: left below its leader, a bot goes up before it rests");
    leader.moving = false;
    check(goesUp(), "R13: and so while the leader waits above");
    elevator = 0;
    check(!goesUp(), "R13: on its leader's floor, or told to stay, it rests where it is");
    elevator = AREATRIGGER_TOTT_ELEVATOR_DOWN;
    check(!goesUp(), "R13: left above, it rests above");
    elevator = AREATRIGGER_TOTT_ELEVATOR_UP;
    bot.inCombat = true;
    check(!goesUp(), "R13: nothing changes in combat");
    bot.inCombat = false;
    leader.alive = false;
    check(!goesUp(), "R13: nobody goes up tired to a dead leader");
    leader.alive = true;

    // The leader comes down: the elevator down stands 30 yd west of where one arrives above.
    leader.facing = TottRules::HALF_TURN;
    leader.moving = true;
    check(!goesUp(), "R13: with the leader on the way down, it stays below");
    leader.moving = false;
    check(goesUp(), "R13: a leader that only looks that way is not on it");
    leader.facing = 0.0f;

    // What stands in the way, and what doesn't.
    ai.context.hostile.value = {{1}};
    creatures[1].at = {-235.0f, 816.0f, 258.0f};
    check(!goesUp(), "R13: not past a hostile creature");
    creatures[1].alive = false;
    check(goesUp(), "R13: a dead one is in nobody's way");
    creatures[1].alive = true;
    creatures[1].trigger = true;
    check(goesUp(), "R13: nor is one of the hall's invisible triggers");
    creatures[1].trigger = false;
    creatures[1].attacks = false;
    check(goesUp(), "R13: nor one that can't attack it");
    creatures[1].attacks = true;
    creatures[1].at = {-235.0f, 846.0f, 258.0f};
    check(goesUp(), "R13: nor one 40 yd beside the way");
    ai.context.hostile.value = {{2}, {1}};
    check(goesUp(), "R13: nor one that is gone");
    creatures[1].at = {-215.3f, 790.0f, 258.0f};
    check(!goesUp(), "R13: one by the platform is");
    ai.context.hostile.value.clear();

    // It ends by itself. The milliseconds until the bot rests, asked twice a second for a minute, 0 if it never does;
    // `step` moves the world on before each question.
    auto const restsAfter = [&](auto const& step) -> uint32
    {
        nowMs += 60000;  // nobody has asked for a while
        bot.at = {-255.3f, 806.2f, 258.0f};
        check(goesUp(), "R13: each way up begins as a new one");
        for (uint32 ms = 500; ms <= 60000; ms += 500)
        {
            nowMs += 500;
            step(ms);
            if (!goesUp())
                return ms;
        }
        return 0;
    };
    check(restsAfter([](uint32) {}) == 10000, "R13: with no path, or held fast, it rests where it is after 10 s");
    for (uint32 ms = 500; ms <= 30000; ms += 500)
    {
        nowMs += 500;
        check(!goesUp(), "R13: and doesn't get up again while it rests there");
    }
    auto const comesDown = [&](bool down)
    {
        leader.moving = down;
        leader.facing = down ? TottRules::HALF_TURN : 0.0f;
    };
    // The way briefly not free: it would swing between going up and drinking if that began a new way up.
    nowMs += 500;
    comesDown(true);
    check(!goesUp(), "R13: nor does it with its leader on the way down");
    nowMs += 500;
    comesDown(false);
    check(!goesUp(), "R13: given up, it rests on when its leader only paced about above");
    ai.context.hostile.value = {{1}};
    nowMs += 500;
    check(!goesUp(), "R13: nor does it with a hostile creature in the way");
    ai.context.hostile.value.clear();
    nowMs += 500;
    check(!goesUp(), "R13: and it rests on when that one has only walked by");
    nowMs += 10500;
    check(goesUp(), "R13: once it has rested, its next way up is a new one");
    check(restsAfter([](uint32) {}) == 10000, "R13: which ends as the first did");
    elevator = 0;
    check(!goesUp(), "R13: with its leader on its floor again it rests there");
    elevator = AREATRIGGER_TOTT_ELEVATOR_UP;
    check(goesUp(), "R13: and goes up when the leader does so once more");
    // Held fast under a leader who paces about: each stretch in which the way is free is too short to give up in.
    nowMs += 60000;
    bot.at = {-255.3f, 806.2f, 258.0f};
    uint32 lastUp = 0;
    for (uint32 ms = 500; ms <= 60000; ms += 500)
    {
        nowMs += 500;
        comesDown(ms / 4000 % 2 == 1);
        if (goesUp())
            lastUp = ms;
    }
    comesDown(false);
    check(lastUp > 10000 && lastUp <= 20000, "R13: it gives up all the same, after 10 s in all of a free way");
    check(restsAfter([&](uint32 ms) { leader.alive = ms < 4000; }) == 4000, "R13: it rests as the leader above dies");
    leader.alive = true;
    check(restsAfter(
              [&](uint32 ms)
              {
                  leader.moving = ms >= 4000;
                  leader.facing = ms >= 4000 ? TottRules::HALF_TURN : 0.0f;
              }) == 4000,
          "R13: and as the leader sets out down");
    leader.moving = false;
    leader.facing = 0.0f;
    // A yard a second: 40 s to the platform, whose trigger then doesn't take it up.
    uint32 const slowly = restsAfter([&](uint32) { bot.at.x = std::min(bot.at.x + 0.5f, -215.3f); });
    check(slowly > 40000, "R13: however slowly it goes, it goes on as long as it comes nearer");
    check(slowly <= 50000, "R13: and rests by an elevator that doesn't take it up");

    std::cout << "tott rest: ok\n";
    return 0;
}
