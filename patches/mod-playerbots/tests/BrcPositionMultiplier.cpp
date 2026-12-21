// Patch 0092: BrcPositionMultiplier::GetValue comes from the applied module. The actions (with playerbots' real class
// tree) and Blackrock Caverns' holds are game boundaries.
#include <cstdint>
#include <iostream>
#include <stdexcept>

using uint32 = std::uint32_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "brc position multiplier regression: " << what << "\n";
    throw std::runtime_error(what);
}
}  // namespace

class Action
{
public:
    virtual ~Action() = default;
};
class MovementAction : public Action {};
class AttackAction : public MovementAction {};
class DpsAssistAction : public AttackAction {};
class FollowAction : public MovementAction {};
class ReachTargetAction : public MovementAction {};
class AvoidAoeAction : public MovementAction {};
class BrcMovementAction : public MovementAction {};
class CastSpellAction : public Action {};
class CastReachTargetSpellAction : public CastSpellAction {};

constexpr uint32 BRC_MAP_ID = 645;
struct Player
{
    uint32 map = BRC_MAP_ID;
    uint32 GetMapId() const { return map; }
};

// What each of the strategy's triggers says this tick.
struct Holds
{
    bool skullcracker = false;
    bool beamPost = false;
    bool waitsOut = false;
    bool karsh = false;
};
Holds holds;
bool BrcSkullcrackerComing(Player*) { return holds.skullcracker; }
bool BrcHoldsBeamPost(Player*) { return holds.beamPost; }
bool BrcWaitsOutEvolution(Player*) { return holds.waitsOut; }
bool BrcHoldsKarsh(Player*) { return holds.karsh; }

class BrcPositionMultiplier
{
public:
    explicit BrcPositionMultiplier(Player* player) : bot(player) {}
    float GetValue(Action* action);

private:
    Player* bot;
};

#include "BrcPositionMultiplier.inc"

int main()
{
    Player bot;
    BrcPositionMultiplier multiplier(&bot);
    FollowAction follow;
    ReachTargetAction reach;
    CastReachTargetSpellAction closeToCast;
    BrcMovementAction own;
    AttackAction attack;
    DpsAssistAction assist;
    AvoidAoeAction avoid;
    CastSpellAction cast;

    check(multiplier.GetValue(&follow) == 1.0f, "nothing holds the bot: stock movement runs");

    // A bot waiting out Evolution: every stock move and closing to cast wait, so nothing walks it back through a beam.
    holds.waitsOut = true;
    check(multiplier.GetValue(&follow) == 0.0f, "waiting out Evolution holds following");
    check(multiplier.GetValue(&reach) == 0.0f, "and reaching a target");
    check(multiplier.GetValue(&closeToCast) == 0.0f, "and closing to cast");
    // Its own steps, picking a target and stepping out of fire still run, and so does anything that is not a move.
    check(multiplier.GetValue(&own) == 1.0f, "the strategy's own steps still run");
    check(multiplier.GetValue(&attack) == 1.0f && multiplier.GetValue(&assist) == 1.0f, "picking a target still runs");
    check(multiplier.GetValue(&avoid) == 1.0f, "stepping out of fire still runs");
    check(multiplier.GetValue(&cast) == 1.0f, "a cast that is not a move still runs");
    bot.map = 0;
    check(multiplier.GetValue(&follow) == 1.0f, "no hold outside Blackrock Caverns");
    bot.map = BRC_MAP_ID;
    holds.waitsOut = false;

    // Each other hold does the same.
    holds.skullcracker = true;
    check(multiplier.GetValue(&follow) == 0.0f, "The Skullcracker coming holds stock movement");
    holds = {};
    holds.beamPost = true;
    check(multiplier.GetValue(&follow) == 0.0f, "a bot on its beam post holds stock movement");
    holds = {};
    holds.karsh = true;
    check(multiplier.GetValue(&follow) == 0.0f, "Karsh's tank holds stock movement");
    holds = {};
    check(multiplier.GetValue(&follow) == 1.0f, "every hold released: stock movement runs again");

    std::cout << "brc position multiplier: ok\n";
    return 0;
}
