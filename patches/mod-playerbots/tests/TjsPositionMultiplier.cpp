// Patch 0097: TjsPositionMultiplier::GetValue comes from the applied module. The actions (with playerbots' real class
// tree) and Temple of the Jade Serpent's holds are game boundaries.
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
    std::cerr << "tjs position multiplier regression: " << what << "\n";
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
class TjsMovementAction : public MovementAction {};
class SummonAction : public MovementAction {};
class CastSpellAction : public Action {};
class CastReachTargetSpellAction : public CastSpellAction {};

constexpr uint32 TJS_MAP_ID = 960;
struct Player
{
    uint32 map = TJS_MAP_ID;
    uint32 GetMapId() const { return map; }
};

// What each of the strategy's triggers says this tick.
struct Holds
{
    bool hydrolance = false;
    bool residue = false;
    bool pool = false;
    bool fire = false;
};
Holds holds;
bool TjsInHydrolance(Player*) { return holds.hydrolance; }
bool TjsInShaResidue(Player*) { return holds.residue; }
bool TjsLeavesPool(Player*) { return holds.pool; }
bool TjsInJadeFire(Player*) { return holds.fire; }

class TjsPositionMultiplier
{
public:
    explicit TjsPositionMultiplier(Player* player) : bot(player) {}
    float GetValue(Action* action);

private:
    Player* bot;
};

#include "TjsPositionMultiplier.inc"

int main()
{
    Player bot;
    TjsPositionMultiplier multiplier(&bot);
    FollowAction follow;
    ReachTargetAction reach;
    CastReachTargetSpellAction closeToCast;
    TjsMovementAction own;
    AttackAction attack;
    DpsAssistAction assist;
    AvoidAoeAction avoid;
    CastSpellAction cast;
    SummonAction summon;

    check(multiplier.GetValue(&follow) == 1.0f, "nothing holds the bot: stock movement runs");

    // R2: a bot leaving a Hydrolance volley's zones: every stock move and closing to cast wait, so nothing walks it
    // back in before the volley lands.
    holds.hydrolance = true;
    check(multiplier.GetValue(&follow) == 0.0f, "R2: leaving a volley holds following");
    check(multiplier.GetValue(&reach) == 0.0f, "R2: and reaching a target");
    check(multiplier.GetValue(&closeToCast) == 0.0f, "R2: and closing to cast");
    // Its own steps, picking a target and stepping out of fire still run, and so does anything that is not a move.
    check(multiplier.GetValue(&own) == 1.0f, "the strategy's own steps still run");
    check(multiplier.GetValue(&attack) == 1.0f && multiplier.GetValue(&assist) == 1.0f, "picking a target still runs");
    check(multiplier.GetValue(&avoid) == 1.0f, "stepping out of fire still runs");
    check(multiplier.GetValue(&cast) == 1.0f, "a cast that is not a move still runs");
    bot.map = 0;
    check(multiplier.GetValue(&follow) == 1.0f, "no hold outside the Temple of the Jade Serpent");
    bot.map = TJS_MAP_ID;
    holds = {};

    // Each other hold does the same.
    holds.residue = true;
    check(multiplier.GetValue(&follow) == 0.0f && multiplier.GetValue(&reach) == 0.0f,
          "R3: a bot leaving Sha Residue holds stock movement");
    holds = {};
    // R4 keys on Wash Away 106331 on Mari, never on a channel: the trigger behind this hold reads her aura.
    holds.pool = true;
    check(multiplier.GetValue(&follow) == 0.0f && multiplier.GetValue(&closeToCast) == 0.0f,
          "R4: a bot climbing out of the pool under Wash Away holds stock movement");
    check(multiplier.GetValue(&own) == 1.0f, "R4: its climb to the walkway still runs");
    holds = {};
    holds.fire = true;
    check(multiplier.GetValue(&follow) == 0.0f && multiplier.GetValue(&reach) == 0.0f,
          "R7: a bot leaving Jade Fire or a wave's path holds stock movement");
    holds = {};

    // A summon (the leader's, or a meeting stone's) puts the bot where it should be at once: no hold waits it out.
    holds.hydrolance = true;
    holds.pool = true;
    check(multiplier.GetValue(&summon) == 1.0f, "a summon from the leader still runs under every hold");
    holds = {};
    check(multiplier.GetValue(&follow) == 1.0f, "every hold released: stock movement runs again");

    std::cout << "tjs position multiplier: ok\n";
    return 0;
}
