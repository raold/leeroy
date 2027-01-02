// Patch 0132: a strategy can keep a bot from a walk that ends in a hazard. PlayerbotAI::RefusesWalkTo and the end of a
// follow come from the applied module; the bot, its leader and the engines are game boundaries.
#include <cmath>
#include <cstdint>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>

using uint32 = std::uint32_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "walk refused regression: " << what << "\n";
    throw std::runtime_error(what);
}
}  // namespace

// Keeps the bot from every spot within `reach` of (x, y, z).
struct Strategy
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    float reach = -1.0f;
    int asked = 0;
    bool RefusesWalkTo(float px, float py, float pz)
    {
        ++asked;
        return std::hypot(std::hypot(px - x, py - y), pz - z) <= reach;
    }
};
struct Engine
{
    bool may = true;
    std::map<std::string, Strategy> strategies;
    bool MayRefuseWalks() const { return may; }
    std::vector<std::string> GetStrategies() const
    {
        std::vector<std::string> names{"gone"};
        for (auto const& pair : strategies)
            names.push_back(pair.first);
        return names;
    }
    Strategy* GetStrategy(std::string const& name)
    {
        auto const found = strategies.find(name);
        return found == strategies.end() ? nullptr : &found->second;
    }
};
struct Unit
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    float o = 0.0f;
    float reach = 1.5f;
    bool inCombat = false;
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
    float GetCombatReach() const { return reach; }
    float ToAbsoluteAngle(float relative) const { return relative + o; }
    bool IsInCombat() const { return inCombat; }
};
using Player = Unit;
enum BotState
{
    BOT_STATE_COMBAT = 0,
    BOT_STATE_NON_COMBAT = 1,
    BOT_STATE_MAX = 2
};

class PlayerbotAI
{
public:
    Player* bot = nullptr;
    Engine* engines[BOT_STATE_MAX] = {};
    bool RefusesWalkTo(float x, float y, float z);
};

#include "RefusesWalkTo.inc"
#include "FollowEndRefused.inc"

namespace
{
constexpr float HALF_TURN = 3.14159265f;

struct Scene
{
    Player bot;
    Player leader;
    Engine combat;
    Engine rest;
    PlayerbotAI ai;
    Scene()
    {
        ai.bot = &bot;
        ai.engines[BOT_STATE_COMBAT] = &combat;
        ai.engines[BOT_STATE_NON_COMBAT] = &rest;
        // A pool of 7 yd round (20, 0) for one strategy; the other knows none.
        rest.strategies["food"];
        rest.strategies["tjs"].x = 20.0f;
        rest.strategies["tjs"].reach = 7.0f;
        combat.strategies["tjs"] = rest.strategies["tjs"];
    }
    int Asked() { return rest.strategies["tjs"].asked + combat.strategies["tjs"].asked; }
};

void OneStrategyIsEnough()
{
    Scene s;
    check(s.ai.RefusesWalkTo(20.0f, 3.0f, 0.0f), "a walk into the pool");
    check(s.combat.strategies["tjs"].asked == 0, "only the non-combat strategies are asked");
}

void OtherSpotsStayOpen()
{
    Scene s;
    check(!s.ai.RefusesWalkTo(20.0f, 8.0f, 0.0f), "beside the pool");
    check(!s.ai.RefusesWalkTo(20.0f, 0.0f, 20.0f), "on the floor above it");
}

// In a fight the strategy's own rules hold the bot; a tank has to get to its target.
void InAFightNobodyIsAsked()
{
    Scene s;
    s.bot.inCombat = true;
    check(!s.ai.RefusesWalkTo(20.0f, 0.0f, 0.0f) && s.Asked() == 0, "in combat");
}

void WithoutTheFlagNobodyIsAsked()
{
    Scene s;
    s.rest.may = false;
    check(!s.ai.RefusesWalkTo(20.0f, 0.0f, 0.0f) && s.Asked() == 0, "no strategy of the bot refuses walks");
    s.ai.engines[BOT_STATE_NON_COMBAT] = nullptr;
    check(!s.ai.RefusesWalkTo(20.0f, 0.0f, 0.0f), "and a bot without that engine is left alone");
}

// The core's follow generator: the follower's own reach and the distance, at the angle from where the leader faces.
void AFollowIsJudgedWhereItEnds()
{
    Scene s;
    s.leader.x = 23.0f;
    s.leader.o = HALF_TURN / 2.0f;  // north
    check(FollowEndRefused(&s.ai, &s.bot, &s.leader, 2.0f, HALF_TURN), "behind a leader at the pool's edge, still in it");
    s.leader.x = 29.0f;
    check(FollowEndRefused(&s.ai, &s.bot, &s.leader, 2.0f, HALF_TURN / 2.0f),
          "on the pool's side of a leader that stands outside it");
    check(!FollowEndRefused(&s.ai, &s.bot, &s.leader, 2.0f, -HALF_TURN / 2.0f), "on the leader's other side");
    s.leader.x = 26.0f;
    check(!FollowEndRefused(&s.ai, &s.bot, &s.leader, 2.0f, -HALF_TURN / 2.0f),
          "a leader in the pool whose follower's place is dry");
    s.leader.x = 20.0f;
    s.leader.z = 20.0f;
    check(!FollowEndRefused(&s.ai, &s.bot, &s.leader, 2.0f, HALF_TURN), "a leader on the floor above");
}
}  // namespace

int main()
{
    int failed = 0;
    for (void (*test)() : {
             &OneStrategyIsEnough,
             &OtherSpotsStayOpen,
             &InAFightNobodyIsAsked,
             &WithoutTheFlagNobodyIsAsked,
             &AFollowIsJudgedWhereItEnds,
         })
    {
        try
        {
            test();
        }
        catch (std::runtime_error const&)
        {
            ++failed;
        }
    }
    if (failed)
        return 1;
    std::cout << "walk refused: ok\n";
    return 0;
}
