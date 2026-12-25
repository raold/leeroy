// Patch 0103: "invalid target" yields to the unit an encounter's rule holds the bot on, and to no other. A charmed
// teammate is off limits otherwise: InvalidTargetValue and AttackersValue refuse one, each for its own reasons, and a
// bot that drops the unit and is put back on it every tick never lands its attacks.
#include "InvalidTargetFakes.h"

namespace
{
Unit* forced = nullptr;

bool Invalid(Player& bot, char const* qualifier = "current target")
{
    return InvalidTargetValue(&bot, qualifier).Calculate();
}

// A member Ghur'sha holds, whom no rule refuses for any reason but the one a case switches on: of the other faction,
// flagged, in a zone where players may fight.
Player Member()
{
    Player member;
    member.charmed = true;
    member.team = TEAM_HORDE;
    member.pvp = true;
    return member;
}
}  // namespace

int main()
{
    Player bot;
    PlayerbotAI ai(&bot);
    theAI = &ai;
    ai.forces = true;  // a dungeon's strategy that can force a target, whether or not it does right now
    encounterForcedTarget = [] { return forced; };

    // The base case: none of the clauses below is live, so whatever a case refuses, its own clause refuses.
    Player open = Member();
    currentTarget = &open;
    check(!Invalid(bot), "base: a charmed enemy player none of the clauses names is a valid target");

    // 1 and 2. Each clause that refuses a charmed member, on its own. Not forced: refused. Forced: the rule yields.
    Player own = Member();
    own.team = TEAM_ALLIANCE;
    currentTarget = &own;
    forced = nullptr;
    check(Invalid(bot), "own-team charm: a charmed teammate no rule forces stays off limits");
    forced = &own;
    check(!Invalid(bot), "own-team charm (InvalidTargetValue) yields to the encounter's forced target");

    Player unflagged = Member();
    unflagged.pvp = false;
    currentTarget = &unflagged;
    forced = nullptr;
    check(Invalid(bot), "unflagged player: a charmed player without a PvP flag stays off limits when not forced");
    forced = &unflagged;
    check(!Invalid(bot), "unflagged player (IsPossibleTarget) yields to the encounter's forced target");

    Player prohibited = Member();
    currentTarget = &prohibited;
    sPlayerbotAIConfig.prohibited = true;
    forced = nullptr;
    check(Invalid(bot), "prohibited zone: a charmed player stays off limits there when not forced");
    forced = &prohibited;
    check(!Invalid(bot), "PvP-prohibited zone (IsPossibleTarget) yields to the encounter's forced target");
    sPlayerbotAIConfig.prohibited = false;

    // A teammate Enslave holds, as the capture saw them: two clauses at once.
    Player member = Member();
    member.team = TEAM_ALLIANCE;
    member.pvp = false;
    currentTarget = &member;
    forced = nullptr;
    check(Invalid(bot), "an unflagged charmed teammate stays off limits when not forced");
    forced = &member;
    check(!Invalid(bot), "an unflagged charmed teammate is a valid target while the encounter forces them");

    // A polymorphed or feared member stays the target. The two clauses spare a unit somebody controls, but the member
    // has to reach half health before the enslave runs out, and hits are what gets them there. The encounter's rule
    // would name them again on the next tick anyway: refusing them here would only bring the tug-of-war back. A rule
    // that wants to spare such a member does not name them.
    member.polymorphed = true;
    forced = nullptr;
    check(Invalid(bot), "a polymorphed teammate stays off limits when not forced");
    forced = &member;
    check(!Invalid(bot), "a polymorphed member stays the target while the encounter forces them");
    member.polymorphed = false;
    member.feared = true;
    forced = nullptr;
    check(Invalid(bot), "a feared teammate stays off limits when not forced");
    forced = &member;
    check(!Invalid(bot), "a feared member stays the target while the encounter forces them");
    member.feared = false;

    // The same goes for the last two clauses a member of the party can meet: Cyclone or Banish, and full immunity.
    member.isolated = true;
    forced = nullptr;
    check(Invalid(bot), "a teammate in Cyclone or Banish stays off limits when not forced");
    forced = &member;
    check(!Invalid(bot), "a member in Cyclone or Banish stays the target while the encounter forces them");
    member.isolated = false;
    member.immune = true;
    forced = nullptr;
    check(Invalid(bot), "a teammate immune to all damage stays off limits when not forced");
    forced = &member;
    check(!Invalid(bot), "a member immune to all damage stays the target while the encounter forces them");
    member.immune = false;

    // The target pickers' own check knows nothing of it: nobody finds the member by looking for enemies.
    check(!AttackersValue::IsPossibleTarget(&member, &bot), "AttackersValue still refuses the forced member");

    // 3. The enslave has ended. The member is a friend again, or somebody else still holds them and no rule names
    // them: either way the bot lets go on this very read, whatever the last one said.
    member.charmed = false;
    member.friendly = true;
    check(Invalid(bot), "a freed member is refused at once, even if the forced target still named them");
    forced = nullptr;
    check(Invalid(bot), "a freed member is refused at once");
    member.charmed = true;
    member.friendly = false;
    check(Invalid(bot), "a member still charmed is refused on the read the encounter lets go of them");

    // 4. Only that exact unit.
    Player other = Member();
    other.team = TEAM_ALLIANCE;
    forced = &other;
    check(Invalid(bot), "another forced unit does not open a charmed teammate");
    Creature boss;
    currentTarget = &boss;
    check(!Invalid(bot), "a forced member does not make the boss an invalid target");
    forced = nullptr;
    check(!Invalid(bot), "without a forced target the boss is valid as before");

    // 5. Forced, but nothing the bot could hit.
    auto const refused = [&](char const* what, auto change)
    {
        Player gone = Member();
        gone.team = TEAM_ALLIANCE;
        change(gone);
        currentTarget = &gone;
        forced = &gone;
        check(Invalid(bot), what);
    };
    refused("a dead forced member is refused", [](Player& p) { p.alive = false; });
    refused("a forced member's ghost is refused", [](Player& p) { p.ghost = true; });
    refused("a forced member out of the world is refused", [](Player& p) { p.inWorld = false; });
    refused("a forced member on another map is refused",
            [](Player& p)
            {
                p.map = &elsewhere;
                p.mapId = 1;
            });
    refused("an invisible forced member is refused", [](Player& p) { p.visible = false; });
    refused("a friendly forced unit is refused", [](Player& p) { p.friendly = true; });
    refused("a forced member who can't be selected is refused",
            [](Player& p) { p.flags = UNIT_FLAG_NOT_SELECTABLE; });
    refused("a forced member who can't be attacked is refused",
            [](Player& p) { p.flags = UNIT_FLAG_NON_ATTACKABLE; });

    // 6. Any other target is judged as before, and never asks the encounter.
    member.charmed = true;
    rtiTarget = &member;
    currentTarget = nullptr;
    forcedReads = 0;
    forced = nullptr;
    bool const before = Invalid(bot, "rti target");
    forced = &member;
    check(Invalid(bot, "rti target") == before && !forcedReads, "a target other than the current one is unchanged");
    check(Invalid(bot), "no current target is still an invalid one");

    // 7. Outside such a dungeon a bot pays one bool: the value isn't looked up.
    ai.forces = false;
    currentTarget = &member;
    forcedReads = 0;
    check(Invalid(bot) && !forcedReads, "no strategy forces a target: the value is not read for a teammate");
    currentTarget = &boss;
    check(!Invalid(bot) && !forcedReads, "no strategy forces a target: the value is not read for a boss");

    if (failures)
        return 1;
    std::cout << "invalid target, forced: ok\n";
    return 0;
}
