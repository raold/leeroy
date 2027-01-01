// Patches 0094 and 0122: TottPositionMultiplier::GetValue comes from the applied module. The actions (with playerbots'
// real class tree), who fights the party and Throne of the Tides' holds are game boundaries.
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <vector>

using uint32 = std::uint32_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "tott position multiplier regression: " << what << "\n";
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
class TottMovementAction : public MovementAction {};
class SummonAction : public MovementAction {};
class CastSpellAction : public Action {};
class CastReachTargetSpellAction : public CastSpellAction {};

constexpr uint32 TOTT_MAP_ID = 643;
struct Player
{
    uint32 map = TOTT_MAP_ID;
    uint32 GetMapId() const { return map; }
};

// What each of the strategy's triggers says this tick.
struct Holds
{
    bool hazard = false;
    bool cone = false;
    bool neptulon = false;
    bool tankWaits = false;  // phase 2's tank, as long as nobody fights the party
    bool elevator = false;
};
Holds holds;
bool TottInHazard(Player*) { return holds.hazard; }
bool TottInMagmaSplash(Player*) { return holds.cone; }
bool TottHoldsByNeptulon(Player*, bool nobodyToHold) { return holds.neptulon || (holds.tankWaits && nobodyToHold); }
bool TottTakesElevator(Player*) { return holds.elevator; }

// Who fights the party.
using GuidVector = std::vector<std::uint64_t>;
GuidVector attackers;
#define AI_VALUE_REF(type, name) attackers

class TottPositionMultiplier
{
public:
    explicit TottPositionMultiplier(Player* player) : bot(player) {}
    float GetValue(Action* action);

private:
    Player* bot;
};

#include "TottPositionMultiplier.inc"

int main()
{
    Player bot;
    TottPositionMultiplier multiplier(&bot);
    FollowAction follow;
    ReachTargetAction reach;
    CastReachTargetSpellAction closeToCast;
    TottMovementAction own;
    AttackAction attack;
    DpsAssistAction assist;
    AvoidAoeAction avoid;
    CastSpellAction cast;
    SummonAction summon;

    check(multiplier.GetValue(&follow) == 1.0f, "nothing holds the bot: stock movement runs");

    // A bot leaving a keep-out (R1, R3, R5, R7, R12): every stock move and closing to cast wait, so nothing walks it
    // back in.
    holds.hazard = true;
    check(multiplier.GetValue(&follow) == 0.0f, "leaving a hazard holds following");
    check(multiplier.GetValue(&reach) == 0.0f, "and reaching a target");
    check(multiplier.GetValue(&closeToCast) == 0.0f, "and closing to cast");
    // Its own steps, picking a target and stepping out of fire still run, and so does anything that is not a move.
    check(multiplier.GetValue(&own) == 1.0f, "the strategy's own steps still run");
    check(multiplier.GetValue(&attack) == 1.0f && multiplier.GetValue(&assist) == 1.0f, "picking a target still runs");
    check(multiplier.GetValue(&avoid) == 1.0f, "stepping out of fire still runs");
    check(multiplier.GetValue(&cast) == 1.0f, "a cast that is not a move still runs");
    bot.map = 0;
    check(multiplier.GetValue(&follow) == 1.0f, "no hold outside Throne of the Tides");
    bot.map = TOTT_MAP_ID;
    holds = {};

    // Each other hold does the same.
    holds.cone = true;
    check(multiplier.GetValue(&follow) == 0.0f && multiplier.GetValue(&reach) == 0.0f,
          "R4: a non-tank leaving Magma Splash's cone holds stock movement");
    holds = {};
    holds.neptulon = true;
    check(multiplier.GetValue(&reach) == 0.0f, "R11: in phase 3 nobody paths to Ozumat");
    check(multiplier.GetValue(&closeToCast) == 0.0f, "R11: nor closes on him to cast");
    check(multiplier.GetValue(&attack) == 1.0f && multiplier.GetValue(&cast) == 1.0f,
          "R11: everyone still attacks him from where they stand");
    holds = {};
    holds.tankWaits = true;
    check(multiplier.GetValue(&follow) == 0.0f, "R10: the waiting tank follows nobody away from Neptulon");
    attackers = {1};
    check(multiplier.GetValue(&reach) == 1.0f && multiplier.GetValue(&follow) == 1.0f,
          "R10: with somebody to hold it is free to go");
    attackers.clear();
    holds = {};
    holds.elevator = true;
    check(multiplier.GetValue(&follow) == 0.0f,
          "R13: a bot walking to the elevator does not follow from the other floor");
    // A summon (the leader's, or a meeting stone's) puts the bot where it should be at once: no hold waits it out.
    check(multiplier.GetValue(&summon) == 1.0f, "R13: a summon from the leader still runs");
    holds = {};
    holds.neptulon = true;
    holds.hazard = true;
    check(multiplier.GetValue(&summon) == 1.0f, "and under every other hold");
    holds = {};
    check(multiplier.GetValue(&follow) == 1.0f, "every hold released: stock movement runs again");

    std::cout << "tott position multiplier: ok\n";
    return 0;
}
