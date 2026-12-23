// Patch 0099: ScPositionMultiplier::GetValue and the reach move's end it predicts come from the applied module. The
// actions (with playerbots' real class tree), the Stonecore's live hazards and holds, and the targets are game
// boundaries.
#include <cstdint>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>

#include "STONECORERules.h"

using uint32 = std::uint32_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "stonecore position multiplier regression: " << what << "\n";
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
// Review r1 (M12): a reach move's range is the one its constructor gave it, read back with GetDistance().
class ReachTargetAction : public MovementAction
{
public:
    explicit ReachTargetAction(float range) : distance(range) {}
    virtual std::string const GetTargetName() { return "current target"; }
    float GetDistance() const { return distance; }

protected:
    float distance;
};
class ReachMeleeAction : public ReachTargetAction
{
public:
    ReachMeleeAction() : ReachTargetAction(0.75f) {}
};
class ReachSpellAction : public ReachTargetAction
{
public:
    ReachSpellAction() : ReachTargetAction(30.0f) {}
};
class ReachPartyMemberToHealAction : public ReachTargetAction
{
public:
    ReachPartyMemberToHealAction() : ReachTargetAction(40.0f) {}
    std::string const GetTargetName() override { return "party member to heal"; }
};
class ReachCustomAction : public ReachTargetAction
{
public:
    ReachCustomAction() : ReachTargetAction(12.0f) {}
};
class AvoidAoeAction : public MovementAction {};
class ScMovementAction : public MovementAction {};
class SummonAction : public MovementAction {};
class CastSpellAction : public Action {};
class CastReachTargetSpellAction : public CastSpellAction {};

struct Unit
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    float reach = 1.5f;
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
    float GetCombatReach() const { return reach; }
};
struct Player : Unit
{
    uint32 map = STONECORE_MAP_ID;
    uint32 GetMapId() const { return map; }
};

// The bot's targets by name, as its context's values give them.
std::map<std::string, Unit*> targets;
struct UnitValue
{
    Unit* unit = nullptr;
    Unit* Get() const { return unit; }
};
struct AiObjectContext
{
    UnitValue answer;
    template <class T>
    UnitValue* GetValue(std::string const& name)
    {
        auto const found = targets.find(name);
        answer.unit = found == targets.end() ? nullptr : found->second;
        return &answer;
    }
};
struct PlayerbotAI
{
    AiObjectContext context;
    AiObjectContext* GetAiObjectContext() { return &context; }
};

// What the strategy's scans say this tick: the live keep-outs, and whether this melee waits under Slabhide.
StonecoreRules::Hazards live;
bool waits = false;
StonecoreRules::Hazards ScHazardsNow(Player*) { return live; }
bool ScWaitsUnderSlabhide(Player*) { return waits; }

#include "ScReachEnd.inc"

class ScPositionMultiplier
{
public:
    ScPositionMultiplier(PlayerbotAI* ai, Player* player) : botAI(ai), bot(player) {}
    float GetValue(Action* action);

private:
    PlayerbotAI* botAI;
    Player* bot;
};

#include "ScPositionMultiplier.inc"

int main()
{
    PlayerbotAI ai;
    Player bot;
    ScPositionMultiplier multiplier(&ai, &bot);
    FollowAction follow;
    ReachMeleeAction reachMelee;
    ReachSpellAction reachSpell;
    ReachPartyMemberToHealAction reachHeal;
    CastReachTargetSpellAction charge;
    ScMovementAction own;
    AttackAction attack;
    DpsAssistAction assist;
    AvoidAoeAction avoid;
    CastSpellAction cast;
    SummonAction summon;

    check(multiplier.GetValue(&follow) == 1.0f && multiplier.GetValue(&reachMelee) == 1.0f,
          "nothing live: stock movement runs");

    // A bot inside a keep-out: every stock move and closing to cast wait, so nothing walks it back in.
    live = {{{{0.0f, 0.0f, 0.0f}, 6.0f, false}}, {}};
    check(multiplier.GetValue(&follow) == 0.0f, "in a keep-out, following waits");
    check(multiplier.GetValue(&reachMelee) == 0.0f && multiplier.GetValue(&charge) == 0.0f,
          "and reaching a target, and closing to cast");
    check(multiplier.GetValue(&own) == 1.0f, "the strategy's own steps still run");
    check(multiplier.GetValue(&attack) == 1.0f && multiplier.GetValue(&assist) == 1.0f, "picking a target still runs");
    check(multiplier.GetValue(&avoid) == 1.0f, "stepping out of fire still runs");
    check(multiplier.GetValue(&cast) == 1.0f, "a cast that is not a move still runs");
    check(multiplier.GetValue(&summon) == 1.0f, "a summon from the leader still runs");
    bot.map = 0;
    check(multiplier.GetValue(&follow) == 1.0f, "no hold outside the Stonecore");
    bot.map = STONECORE_MAP_ID;
    // A keep-out measured on the ground (a stalactite 55 yd up) holds a bot under it.
    live = {{{{0.0f, 0.0f, 55.0f}, 3.0f, true}}, {}};
    check(multiplier.GetValue(&follow) == 0.0f, "R2: under a stalactite, following waits");
    // A bot in a cone (a Thrashing Charge, Sand Blast) is held the same way.
    live = {{}, {{{-10.0f, 0.0f, 0.0f}, 0.0f, 30.0f, 40.9f}}};
    check(multiplier.GetValue(&follow) == 0.0f, "R1: in the charge, following waits");
    live = {};

    // R2: in the air phase a melee waits under Slabhide's landing spot; only its own walk there runs.
    waits = true;
    check(multiplier.GetValue(&follow) == 0.0f && multiplier.GetValue(&reachMelee) == 0.0f,
          "R2: a waiting melee neither follows nor reaches");
    check(multiplier.GetValue(&own) == 1.0f && multiplier.GetValue(&summon) == 1.0f,
          "R2: its own walk and a summon still run");
    waits = false;

    // R3: outside Shatter's ring no stock reach move walks back into it. Ozruk at the origin, the ring 17 yd.
    Unit ozruk;
    ozruk.reach = 3.0f;
    targets["current target"] = &ozruk;
    live = {{{{0.0f, 0.0f, 0.0f}, 17.0f, false}}, {}};
    bot.x = 20.0f;
    check(multiplier.GetValue(&reachMelee) == 0.0f, "R3: a melee reach would end inside Shatter's ring: it waits");
    check(multiplier.GetValue(&charge) == 0.0f, "R3: and a charge, which ends at his edge");
    check(multiplier.GetValue(&follow) == 1.0f, "R3: a move that is not toward a target still runs");
    bot.x = 40.0f;
    check(multiplier.GetValue(&reachSpell) == 1.0f, "R3: a spell reach ends 34.5 yd out, clear of the ring: it runs");
    // M12: a reach the strategy does not know by name ends at its own range: 12 yd + both reaches is 16.5 yd, inside.
    ReachCustomAction reachCustom;
    check(multiplier.GetValue(&reachCustom) == 0.0f, "M12: any reach ends at the range it was built with");
    Unit healTarget;
    healTarget.x = 60.0f;
    targets["party member to heal"] = &healTarget;
    check(multiplier.GetValue(&reachHeal) == 1.0f, "R3: a reach toward a member away from him runs");
    targets.clear();
    bot.x = 20.0f;
    check(multiplier.GetValue(&reachMelee) == 1.0f, "no target: no reach end, nothing held");
    live = {};

    std::cout << "stonecore position multiplier: ok\n";
    return 0;
}
