// Patch 0092: BrcPositionMultiplier::GetValue comes from the applied module. The actions (with playerbots' real class
// tree) and Blackrock Caverns' holds are game boundaries. Patch 0098 adds the chain and burst multipliers; patch 0126
// has the burst's keep the Army of the Dead out of the boss fights.
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <string>
#include <utility>

#include "BRCRules.h"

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
    explicit Action(std::string actionName = "") : name(std::move(actionName)) {}
    virtual ~Action() = default;
    std::string const getName() { return name; }

private:
    std::string name;
};
class MovementAction : public Action {};
class AttackAction : public MovementAction {};
class DpsAssistAction : public AttackAction {};
class TankAssistAction : public AttackAction {};
class FollowAction : public MovementAction {};
class ReachTargetAction : public MovementAction {};
class AvoidAoeAction : public MovementAction {};
class BrcMovementAction : public MovementAction {};
class CastSpellAction : public Action
{
public:
    using Action::Action;
    std::string const getSpell() { return getName(); }
};
class CastReachTargetSpellAction : public CastSpellAction {};

constexpr uint32 BRC_MAP_ID = 645;
constexpr uint32 NPC_ROMOGG_BONECRUSHER = 39665;
constexpr uint32 NPC_CORLA_HERALD_OF_TWILIGHT = 39679;
constexpr uint32 NPC_KARSH_STEELBENDER = 39698;
constexpr uint32 NPC_BEAUTY = 39700;
constexpr uint32 NPC_ASCENDANT_LORD_OBSIDIUS = 39705;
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

// Patch 0108: the one spell the rule holds, by its name; the rule itself is tested in BrcEscapeWiring.cpp.
std::string heldCharge;
bool BrcHoldsCharge(Player*, std::string const& name) { return !heldCharge.empty() && name == heldCharge; }

// Patch 0098: whether the bot has a chain to kill, and whether the burst waits for one.
struct Unit {};
Unit chainOfWoe;
bool chainToKill = false;
bool burstWaits = false;
Unit* BrcChainToKill(Player*) { return chainToKill ? &chainOfWoe : nullptr; }
bool BrcHoldsBurst(Player*) { return burstWaits; }
// Patch 0104: whether he is engaged. BrcHoldsBurst says so too, but only while no chain is up.
struct Creature : Unit {};
Creature boss;
bool romoggEngaged = false;
uint32 alsoEngaged = 0;  // patch 0126: a boss by its entry, 0 for none
Creature* BrcEngagedBoss(Player*, uint32 entry)
{
    bool const engaged = (romoggEngaged && entry == NPC_ROMOGG_BONECRUSHER) || (alsoEngaged && entry == alsoEngaged);
    return engaged ? &boss : nullptr;
}

class BrcPositionMultiplier
{
public:
    explicit BrcPositionMultiplier(Player* player) : bot(player) {}
    float GetValue(Action* action);

private:
    Player* bot;
};

#include "BrcPositionMultiplier.inc"

class BrcChainsOfWoeMultiplier
{
public:
    explicit BrcChainsOfWoeMultiplier(Player* player) : bot(player) {}
    float GetValue(Action* action);

private:
    Player* bot;
};

#include "BrcChainsOfWoeMultiplier.inc"

class BrcBurstMultiplier
{
public:
    explicit BrcBurstMultiplier(Player* player) : bot(player) {}
    float GetValue(Action* action);

private:
    Player* bot;
};

#include "BrcBurstMultiplier.inc"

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

    // Patch 0108: a cast that would take the bot to its target is no move to playerbots (Demon Charge is a plain cast),
    // so the hold on stock moves lets it through. The rule says which one is held; every other cast still runs.
    CastSpellAction demonCharge("demon charge");
    CastSpellAction shadowBolt("shadow bolt");
    check(multiplier.GetValue(&demonCharge) == 1.0f, "nothing held: a charge runs");
    heldCharge = "demon charge";
    check(multiplier.GetValue(&demonCharge) == 0.0f, "the charge the rule holds waits");
    check(multiplier.GetValue(&shadowBolt) == 1.0f && multiplier.GetValue(&follow) == 1.0f,
          "and nothing else does");
    heldCharge.clear();

    // Patch 0098: while a bot has a chain to kill, neither the damage dealers' nor the tank's own target pick takes it
    // back to Rom'ogg. Anything else still runs, and with no chain to kill nothing is held.
    BrcChainsOfWoeMultiplier chains(&bot);
    TankAssistAction tankAssist;
    chainToKill = true;
    check(chains.GetValue(&assist) == 0.0f, "a chain to kill holds the damage dealers' target pick");
    check(chains.GetValue(&tankAssist) == 0.0f, "and the tank's");
    check(chains.GetValue(&attack) == 1.0f && chains.GetValue(&follow) == 1.0f && chains.GetValue(&cast) == 1.0f,
          "anything else still runs");
    chainToKill = false;
    check(chains.GetValue(&assist) == 1.0f && chains.GetValue(&tankAssist) == 1.0f, "no chain to kill: nothing held");

    // The burst: a boost or trinket on the list waits while the bot's burst waits for a chain; nothing else ever does.
    BrcBurstMultiplier burst(&bot);
    CastSpellAction lust("bloodlust");
    CastSpellAction veins("icy veins");
    Action trinket("use trinket");
    CastSpellAction bolt("frostbolt");
    CastSpellAction spree("killing spree");
    burstWaits = true;
    check(burst.GetValue(&lust) == 0.0f && burst.GetValue(&veins) == 0.0f && burst.GetValue(&trinket) == 0.0f,
          "waiting for a chain: Bloodlust, a class boost and the trinkets wait");
    check(burst.GetValue(&bolt) == 1.0f && burst.GetValue(&spree) == 1.0f && burst.GetValue(&follow) == 1.0f,
          "anything not on the list runs");
    burstWaits = false;
    check(burst.GetValue(&lust) == 1.0f && burst.GetValue(&veins) == 1.0f && burst.GetValue(&trinket) == 1.0f,
          "a chain up, or no Rom'ogg: the boosts go");

    // Patch 0104: what the Fire Elemental Totem and Summon Gargoyle call attacks Rom'ogg, never a chain. So for these two
    // the hold is the other way round: they wait while a chain is up and are free when none is. The other 24 wait for a
    // chain as before, the ones that call others included.
    CastSpellAction totem("fire elemental totem");
    CastSpellAction gargoyle("summon gargoyle");
    for (char const* name : BrcRules::ChainBurstNames())
    {
        CastSpellAction boost(name);
        bool const idle = boost.getName() == totem.getName() || boost.getName() == gargoyle.getName();
        romoggEngaged = true;
        burstWaits = false;
        check(burst.GetValue(&boost) == (idle ? 0.0f : 1.0f),
              idle ? "a chain up: the Fire Elemental and the Gargoyle wait" : "a chain up: the other boosts go");
        burstWaits = true;
        check(burst.GetValue(&boost) == (idle ? 1.0f : 0.0f),
              idle ? "no chain up: the Fire Elemental and the Gargoyle are free on Rom'ogg"
                   : "no chain up: the other boosts wait for one");
        romoggEngaged = false;
        burstWaits = false;
        check(burst.GetValue(&boost) == 1.0f, "Rom'ogg not engaged: every boost goes");
    }
    romoggEngaged = true;
    check(burst.GetValue(&bolt) == 1.0f && burst.GetValue(&spree) == 1.0f, "nothing off the list waits out a chain");
    romoggEngaged = false;

    // Patch 0126: the army's ghouls taunt whatever isn't flagged as a boss, and none of the five is. So no bot calls
    // them while one of the five fights, whoever it is and whatever the chain does; on trash they stay allowed.
    CastSpellAction army("army of the dead");
    check(burst.GetValue(&army) == 1.0f, "no boss in the fight: the army may come");
    for (uint32 five : { NPC_ROMOGG_BONECRUSHER, NPC_CORLA_HERALD_OF_TWILIGHT, NPC_KARSH_STEELBENDER, NPC_BEAUTY,
                         NPC_ASCENDANT_LORD_OBSIDIUS })
    {
        alsoEngaged = five;
        for (bool const waits : { false, true })
        {
            burstWaits = waits;
            check(burst.GetValue(&army) == 0.0f, "a boss in the fight: no army");
            check(burst.GetValue(&bolt) == 1.0f && burst.GetValue(&spree) == 1.0f && burst.GetValue(&follow) == 1.0f,
                  "and it holds nothing else");
            check(burst.GetValue(&lust) == (waits ? 0.0f : 1.0f), "and the boosts go as before");
        }
    }
    alsoEngaged = 39994;  // a Conflagration, his company but no boss
    burstWaits = false;
    check(burst.GetValue(&army) == 1.0f, "trash in the fight: the army may come");
    alsoEngaged = 0;

    std::cout << "brc position multiplier: ok\n";
    return 0;
}
