// Patch 0097: TjsPositionMultiplier::GetValue and the reach move's end it predicts come from the applied module. The
// actions (with playerbots' real class tree), Temple of the Jade Serpent's holds, the targets and the floor are game
// boundaries.
#include <cstdint>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>

#include "TJSRules.h"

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
class MoveToLootAction : public MovementAction {};
class DungeonClearAdvance : public MovementAction {};  // the leader's way on, in dungeon-clear
class ReachTargetAction : public MovementAction
{
public:
    virtual std::string const GetTargetName() { return "current target"; }
};
class ReachMeleeAction : public ReachTargetAction {};
class ReachSpellAction : public ReachTargetAction {};
class ReachPartyMemberToHealAction : public ReachTargetAction
{
public:
    std::string const GetTargetName() override { return "party member to heal"; }
};
class AvoidAoeAction : public MovementAction {};
class CombatFormationMoveAction : public MovementAction {};
class SetBehindTargetAction : public CombatFormationMoveAction {};
class TankFaceAction : public CombatFormationMoveAction {};
class TjsMovementAction : public MovementAction {};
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
    uint32 map = TJS_MAP_ID;
    bool tank = false;
    bool inCombat = false;
    uint32 GetMapId() const { return map; }
    bool IsInCombat() const { return inCombat; }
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
enum BotState
{
    BOT_STATE_COMBAT = 0,
    BOT_STATE_NON_COMBAT = 1
};
struct PlayerbotAI
{
    AiObjectContext context;
    BotState state = BOT_STATE_COMBAT;
    BotState GetState() const { return state; }
    static bool IsTank(Player const* player) { return player->tank; }
    AiObjectContext* GetAiObjectContext() { return &context; }
    float GetRange(std::string const& type) const { return type == "heal" ? 40.0f : type == "spell" ? 30.0f : 0.0f; }
};
struct PlayerbotAIConfig
{
    float MeleeDistance = 0.75f;
};
PlayerbotAIConfig config;
#define sPlayerbotAIConfig config

// What each of the strategy's triggers says this tick, and the wading pool: every spot west of x = 0.
struct Holds
{
    bool hydrolance = false;
    bool residue = false;
    bool besideResidue = false;
    bool pool = false;
    bool drySpot = false;
    bool fire = false;
};
Holds holds;
bool TjsInHydrolance(Player*) { return holds.hydrolance; }
bool TjsInShaResidue(Player*) { return holds.residue; }
bool TjsBesideResidue(Player*) { return holds.besideResidue; }
bool TjsLeavesPool(Player*) { return holds.pool; }
bool TjsWashAwayHolds(Player*) { return holds.drySpot; }
bool TjsInJadeFire(Player*) { return holds.fire; }
bool TjsPoolUnder(Player*, float x, float /*y*/, float& ground)
{
    ground = x < 0.0f ? 174.17f : 174.70f;
    return x < 0.0f;
}

#include "TjsReachEnd.inc"

class TjsPositionMultiplier
{
public:
    TjsPositionMultiplier(PlayerbotAI* ai, Player* player) : botAI(ai), bot(player) {}
    float GetValue(Action* action);

private:
    PlayerbotAI* botAI;
    Player* bot;
};

#include "TjsPositionMultiplier.inc"

int main()
{
    Player bot;
    PlayerbotAI botAI;
    TjsPositionMultiplier multiplier(&botAI, &bot);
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
    // Patch 0132: with no fight on, the tank that leads waits beside a pool until it has gone. Its way on may cross the
    // pool, and the step out would turn it round at the edge again and again.
    holds.besideResidue = true;
    bot.tank = true;
    botAI.state = BOT_STATE_NON_COMBAT;
    DungeonClearAdvance advance;
    MoveToLootAction loot;
    check(multiplier.GetValue(&advance) == 0.0f, "R3: the tank waits beside a pool");
    check(multiplier.GetValue(&own) == 1.0f && multiplier.GetValue(&attack) == 1.0f && multiplier.GetValue(&summon) == 1.0f,
          "R3: its steps, a target and a summon still run");
    check(multiplier.GetValue(&follow) == 1.0f && multiplier.GetValue(&loot) == 1.0f,
          "R3: following a leader and looting are judged by where they end");
    botAI.state = BOT_STATE_COMBAT;
    check(multiplier.GetValue(&advance) == 1.0f, "R3: a tank with a target does not wait");
    botAI.state = BOT_STATE_NON_COMBAT;
    bot.inCombat = true;
    check(multiplier.GetValue(&advance) == 1.0f, "R3: nor one in combat");
    bot.inCombat = false;
    bot.tank = false;
    check(multiplier.GetValue(&advance) == 1.0f, "R3: nor anybody else: their walks are judged by where they end");
    bot.tank = true;
    holds.besideResidue = false;
    check(multiplier.GetValue(&advance) == 1.0f, "R3: the pool has gone: the tank goes on");
    bot.tank = false;
    botAI.state = BOT_STATE_COMBAT;
    holds = {};
    // R4 keys on Wash Away 106331 on Mari, never on a channel: the trigger behind this hold reads her aura.
    holds.pool = true;
    holds.drySpot = true;
    check(multiplier.GetValue(&follow) == 0.0f && multiplier.GetValue(&closeToCast) == 0.0f,
          "R4: a bot climbing out of the pool under Wash Away holds stock movement");
    check(multiplier.GetValue(&own) == 1.0f, "R4: its climb to the walkway still runs");
    // I3: with no dry spot to climb to, nothing holds the bot in the pool.
    holds.drySpot = false;
    check(multiplier.GetValue(&follow) == 1.0f && multiplier.GetValue(&reach) == 1.0f,
          "I3: no dry spot: no hold, never frozen in the pool");
    holds = {};

    // I3: on dry floor under Wash Away, a stock move toward a target is refused where it would end in the pool. A
    // reach move stops at its range past both combat reaches; a charge at the target's edge.
    bot.x = 20.0f;
    Unit mari;
    mari.x = -20.0f;
    mari.reach = 16.5f;
    targets["current target"] = &mari;
    holds.drySpot = true;
    ReachMeleeAction melee;
    ReachSpellAction spellRange;
    ReachPartyMemberToHealAction toHeal;
    check(multiplier.GetValue(&melee) == 0.0f, "I3: melee reach 18.75 yd short of Mari ends in the pool: refused");
    check(multiplier.GetValue(&closeToCast) == 0.0f, "I3: a charge to Mari's edge ends in the pool: refused");
    check(multiplier.GetValue(&spellRange) == 1.0f, "I3: already within spell range: no move, it runs");
    check(multiplier.GetValue(&follow) == 1.0f, "I3: a move toward no target runs");
    mari.x = -10.0f;
    check(multiplier.GetValue(&melee) == 1.0f, "I3: a melee reach that ends on the walkway runs");
    Unit member;
    member.x = -30.0f;
    targets["party member to heal"] = &member;
    check(multiplier.GetValue(&toHeal) == 1.0f, "I3: healing range 43 yd short of the member ends dry: it runs");
    member.x = -38.0f;
    check(multiplier.GetValue(&toHeal) == 1.0f, "I3: healing range, not spell range: it ends dry 5 yd out, it runs");
    member.x = -60.0f;
    check(multiplier.GetValue(&toHeal) == 0.0f, "I3: reaching a member deep in the pool to heal: refused");
    targets.clear();
    check(multiplier.GetValue(&melee) == 1.0f, "I3: no target, no predicted end: it runs");
    // I3 (review r2): the beam turns, so a formation move buys nothing under Wash Away; set behind would walk melee
    // into the pool as she turns.
    CombatFormationMoveAction formation;
    SetBehindTargetAction behind;
    TankFaceAction face;
    check(multiplier.GetValue(&behind) == 0.0f, "I3: set behind on dry floor under Wash Away: refused");
    check(multiplier.GetValue(&face) == 0.0f, "I3: tank face on dry floor under Wash Away: refused");
    check(multiplier.GetValue(&formation) == 0.0f, "I3: a combat formation move under Wash Away: refused");
    holds.drySpot = false;
    targets["current target"] = &mari;
    mari.x = -20.0f;
    check(multiplier.GetValue(&melee) == 1.0f, "I3: no Wash Away hold: the move runs");
    check(multiplier.GetValue(&behind) == 1.0f && multiplier.GetValue(&face) == 1.0f,
          "I3: no Wash Away hold: set behind and tank face run");
    holds = {};
    targets.clear();
    bot.x = 0.0f;
    holds.fire = true;
    check(multiplier.GetValue(&follow) == 0.0f && multiplier.GetValue(&reach) == 0.0f,
          "R7: a bot leaving Jade Fire or a wave's path holds stock movement");
    holds = {};

    // A summon (the leader's, or a meeting stone's) puts the bot where it should be at once: no hold waits it out.
    holds.hydrolance = true;
    holds.pool = true;
    holds.drySpot = true;
    check(multiplier.GetValue(&summon) == 1.0f, "a summon from the leader still runs under every hold");
    holds = {};
    check(multiplier.GetValue(&follow) == 1.0f, "every hold released: stock movement runs again");

    std::cout << "tjs position multiplier: ok\n";
    return 0;
}
