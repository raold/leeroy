// Patch 0101: VpPositionMultiplier::GetValue and the stock move's end it predicts come from the applied module. The
// actions (with playerbots' real class tree), the live hazards, the group leader and the targets are game boundaries.
// Every failing check prints; the run fails if any did.
#include <cstdint>
#include <iostream>
#include <map>
#include <string>

#include "VORTEXPINNACLERules.h"

using uint32 = std::uint32_t;

namespace
{
int failures = 0;

void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "vortex pinnacle position multiplier regression: " << what << "\n";
    ++failures;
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
class AvoidAoeAction : public MovementAction {};
class VpMovementAction : public MovementAction {};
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
    uint32 map = VP_MAP_ID;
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

// What the strategy's scan says this tick, and where a follow ends (VpFollowEnd: the formation's unit or spot).
VortexPinnacleRules::Hazards live;
Unit* leader = nullptr;
VortexPinnacleRules::Hazards VpHazardsNow(Player*) { return live; }
bool VpFollowEnd(Player*, VortexPinnacleRules::Point& end)
{
    if (!leader)
        return false;
    end = {leader->x, leader->y, leader->z};
    return true;
}

#include "VpMoveEnd.inc"

class VpPositionMultiplier
{
public:
    VpPositionMultiplier(PlayerbotAI* ai, Player* player) : botAI(ai), bot(player) {}
    float GetValue(Action* action);

private:
    PlayerbotAI* botAI;
    Player* bot;
};

#include "VpPositionMultiplier.inc"

int main()
{
    using VortexPinnacleRules::Round;
    PlayerbotAI ai;
    Player bot;
    VpPositionMultiplier multiplier(&ai, &bot);
    FollowAction follow;
    ReachMeleeAction reachMelee;
    ReachSpellAction reachSpell;
    ReachPartyMemberToHealAction reachHeal;
    CastReachTargetSpellAction charge;
    VpMovementAction own;
    AttackAction attack;
    DpsAssistAction assist;
    AvoidAoeAction avoid;
    CastSpellAction cast;
    SummonAction summon;
    Unit lead;
    leader = &lead;

    lead.x = 30.0f;
    check(multiplier.GetValue(&follow) == 1.0f && multiplier.GetValue(&reachMelee) == 1.0f,
          "nothing live: stock movement runs");

    // R1 (entry 6): a bot inside a vortex's sweep holds every stock move; the strategy's own step takes it.
    live = {};
    live.zones.push_back(VortexPinnacleRules::Sweep({-2.0f, 0.0f, 0.0f}, {1.0f, 0.0f, 0.0f}, 4.0f, 0));
    check(multiplier.GetValue(&follow) == 0.0f, "R1: in a vortex's sweep, following waits");
    check(multiplier.GetValue(&reachMelee) == 0.0f && multiplier.GetValue(&charge) == 0.0f,
          "R1: and reaching a target, and closing to cast");
    check(multiplier.GetValue(&own) == 1.0f, "the strategy's own steps still run");
    check(multiplier.GetValue(&attack) == 1.0f && multiplier.GetValue(&assist) == 1.0f, "picking a target still runs");
    check(multiplier.GetValue(&avoid) == 1.0f, "stepping out of fire still runs");
    check(multiplier.GetValue(&cast) == 1.0f, "a cast that is not a move still runs");
    check(multiplier.GetValue(&summon) == 1.0f, "a summon from the leader still runs");
    bot.map = 0;
    check(multiplier.GetValue(&follow) == 1.0f, "no hold outside The Vortex Pinnacle");
    bot.map = VP_MAP_ID;

    // R1: no stock reach leaves Ertan's 25 yd (the keep-in 24 yd round him, flat), nor ends in the knockback ring.
    Unit ertan;
    ertan.reach = 3.0f;
    targets["current target"] = &ertan;
    live = {};
    live.rings.push_back(VortexPinnacleRules::ErtanRing({0.0f, 0.0f, 0.0f}, 25.0f));
    bot.x = 20.0f;
    Unit add;
    add.x = 60.0f;
    targets["current target"] = &add;
    check(multiplier.GetValue(&reachMelee) == 0.0f, "R1: a melee reach to an add 60 yd out would leave 25 yd: it waits");
    check(multiplier.GetValue(&reachSpell) == 0.0f, "R1: and a spell reach that ends 27 yd out");
    add.x = 40.0f;
    check(multiplier.GetValue(&reachSpell) == 1.0f, "R1: a spell reach already in range ends where the bot stands");
    targets["current target"] = &ertan;
    live.zones.push_back(VortexPinnacleRules::KnockbackZone({0.0f, 0.0f, 0.0f}, 5.0f));
    bot.x = 10.0f;
    check(multiplier.GetValue(&reachMelee) == 0.0f, "R1: a melee reach ends 5.25 yd from him, in the 6 yd ring: it waits");
    check(multiplier.GetValue(&reachSpell) == 1.0f, "R1: a spell reach from 10 yd runs");

    // Entry 6 and R5: a stock move whose straight walk crosses a keep-out waits; one that goes round it runs.
    live = {};
    live.zones.push_back(Round({0.0f, 0.0f, 0.0f}, 4.0f, false, 0));
    bot.x = -10.0f;
    bot.y = 0.5f;
    lead.x = 10.0f;
    lead.y = 0.5f;
    check(multiplier.GetValue(&follow) == 0.0f, "entry 6: following through a vortex waits");
    lead.y = 8.0f;
    lead.x = -10.0f;
    check(multiplier.GetValue(&follow) == 1.0f, "entry 6: following clear of it runs");
    live = {};
    live.zones.push_back(Round({0.0f, 0.0f, 0.0f}, 19.0f, true, 0));
    bot.x = -25.0f;
    bot.y = 0.0f;
    lead.x = 25.0f;
    lead.y = 0.0f;
    check(multiplier.GetValue(&follow) == 0.0f, "R5: no bot follows its leader into a strong gale's 19 yd");
    lead.x = -25.0f;
    lead.y = 30.0f;
    check(multiplier.GetValue(&follow) == 1.0f, "R5: a follow that passes outside it runs");
    lead.x = 25.0f;
    lead.y = 0.0f;
    live = {};
    check(multiplier.GetValue(&follow) == 1.0f, "R5: a quiet gale keeps nothing out");
    leader = nullptr;
    live.zones.push_back(Round({0.0f, 0.0f, 0.0f}, 19.0f, true, 0));
    check(multiplier.GetValue(&follow) == 1.0f, "no leader: no follow end, nothing held");
    leader = &lead;

    // R2: no stock reach leaves Safe Area (3D round the stalker 10 yd up); a bot in the breath's cone holds.
    live = {};
    live.rings.push_back(VortexPinnacleRules::SafeAreaRing({0.0f, 0.0f, 10.0f}, 50.0f, 0.4f));
    bot.x = 30.0f;
    bot.y = 0.0f;
    Unit member;
    member.x = 60.0f;
    targets["party member to heal"] = &member;
    check(multiplier.GetValue(&reachHeal) == 1.0f, "R2: a heal reach already in range runs");
    member.x = 100.0f;
    check(multiplier.GetValue(&reachHeal) == 0.0f, "R2: a heal reach that would end 57 yd out, past Safe Area, waits");
    live.cones.push_back({{0.0f, 0.0f, 0.0f}, 0.0f, 120.0f, 80.9f, 0});
    check(multiplier.GetValue(&follow) == 0.0f, "R2: in Chilling Breath's cone, following waits");

    // R3: outside the trio's triangle every stock move waits; inside it, no follow leaves it.
    live = {};
    live.triangles.push_back(
        VortexPinnacleRules::StormTriangle({0.0f, 0.0f, 0.0f}, {30.0f, 0.0f, 0.0f}, {0.0f, 30.0f, 0.0f}));
    bot.x = 40.0f;
    bot.y = 40.0f;
    check(multiplier.GetValue(&follow) == 0.0f && multiplier.GetValue(&reachMelee) == 0.0f,
          "R3: outside the triangle, nothing but the strategy's own step");
    bot.x = 5.0f;
    bot.y = 5.0f;
    lead.x = 40.0f;
    lead.y = 40.0f;
    check(multiplier.GetValue(&follow) == 0.0f, "R3: inside it, following a leader out of it waits");
    lead.x = 8.0f;
    lead.y = 8.0f;
    check(multiplier.GetValue(&follow) == 1.0f, "R3: following within it runs");

    targets.clear();
    live = {};
    live.zones.push_back(Round({0.0f, 0.0f, 0.0f}, 6.0f, false, 0));
    bot.x = 20.0f;
    bot.y = 0.0f;
    check(multiplier.GetValue(&reachMelee) == 1.0f, "no target: no reach end, nothing held");

    if (failures)
    {
        std::cerr << "vortex pinnacle position multiplier: " << failures << " failed\n";
        return 1;
    }
    std::cout << "vortex pinnacle position multiplier: ok\n";
    return 0;
}
