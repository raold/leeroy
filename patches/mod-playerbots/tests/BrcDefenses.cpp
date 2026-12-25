// Patch 0111: what a member uses against Rom'ogg's The Skullcracker when it cannot get out of its reach. The rules that
// need no game objects: who is hit, when a bot acts, for whom, and with what. Every case is read before the program
// fails.
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <set>
#include <string>
#include <vector>

#include "BRCDefenses.h"
#include "BRCRules.h"

using namespace BrcRules;

namespace
{
int failed = 0;
void check(bool pass, std::string const& what)
{
    if (pass)
        return;
    std::cerr << "brc defenses regression: " << what << "\n";
    ++failed;
}

bool same(float a, float b) { return std::fabs(a - b) < 0.01f; }

float const RUN = 7.0f;

// What the classes have, as their spell data says.
Defense const BLINK{ 1953, DefenseKind::Leap, false, 0 };
Defense const ICE_BLOCK{ 45438, DefenseKind::Immune, false, 0 };
Defense const DIVINE_SHIELD{ 642, DefenseKind::Immune, false, 0 };
Defense const PROTECTION{ 10278, DefenseKind::Immune, true, 0 };
Defense const DIVINE_PROTECTION{ 498, DefenseKind::Reduce, false, 50 };
Defense const DETERRENCE{ 19263, DefenseKind::Deflect, false, 0 };
Defense const DISPERSION{ 47585, DefenseKind::Reduce, false, 90 };
Defense const SPIRIT{ GUARDIAN_SPIRIT, DefenseKind::Spirit, true, 0 };
Defense const SUPPRESSION{ 33206, DefenseKind::Reduce, true, 40 };
Defense const BARKSKIN{ 22812, DefenseKind::Reduce, false, 20 };

// Someone the blow lands on: it takes 40,000 from a member with 25,000 left, unless a case says otherwise.
DefenseMember Hit(ChainRole role, bool self = false)
{
    DefenseMember member;
    member.role = role;
    member.self = self;
    member.blow = 40000.0f;
    member.health = 25000.0f;
    return member;
}

// Whether it has something itself, when the game would let it use all of these but the refused.
bool Has(std::vector<Defense> const& ready, DefenseMember const& member, std::set<std::uint32_t> const& refused = {})
{
    return HasOwnDefense(ready, member,
                         [&refused](Defense const& defense) { return refused.count(defense.spell) == 0; });
}

DefenseChoice Choose(std::vector<Defense> const& ready, std::vector<DefenseMember> const& members, int leftMs,
                     std::set<std::uint32_t> const& refused = {})
{
    return ChooseDefense(ready, members, leftMs,
                         [&refused](Defense const& defense, int) { return refused.count(defense.spell) == 0; });
}
}  // namespace

int main()
{
    // The first question about this patch: 0108's run is never cut off by one of these while there is time for it. The
    // way out is at least the straight one to the blow's edge, so a free member with that much time left is not lost,
    // however late in the cast it is.
    bool runs = true;
    bool lost = true;
    for (int tenth = 0; tenth <= 120; ++tenth)
    {
        float const distance = static_cast<float>(tenth) / 10.0f;
        int const needs = static_cast<int>(std::ceil((SKULLCRACKER_REACH - distance) / RUN * 1000.0f));
        for (int left : { needs + 1, needs + 200, 2500, 12000 })
            if (left > needs)
                runs = runs && !CannotGetOut(false, distance, RUN, left);
        for (int left : { needs - 2, needs / 2, 1 })
            if (left > 0 && left < needs - 1)
                lost = lost && CannotGetOut(false, distance, RUN, left);
    }
    check(runs, "a free member with time to run out is not one that cannot get out, however late");
    check(lost, "one without that time is");
    check(CannotGetOut(false, 5.0f, 7.0f, 999) && !CannotGetOut(false, 5.0f, 7.0f, 1001) &&
              !CannotGetOut(false, 5.0f, 9.8f, 999),
          "5 yd out it is a second's run, less for one that runs faster");
    check(CannotGetOut(true, 5.0f, RUN, 12000) && CannotGetOut(true, 12.9f, RUN, 1),
          "a rooted one in his zone cannot, with any time left");
    check(!CannotGetOut(true, 13.0f, RUN, 1) && !CannotGetOut(false, 13.0f, RUN, 1),
          "from 13 yd on nobody is hit, rooted or not");

    // Late in the cast, not before: a chain that dies in time has cost nothing. A global cooldown and one of the bot's
    // updates fit in what is left.
    std::vector<DefenseMember> const mage{ Hit(ChainRole::Damage, true) };
    check(DEFENSE_LATE_MS == 2500, "2.5 s: a global cooldown, an update of 0.7 s, and 0.3 s to spare");
    check(Choose({ ICE_BLOCK }, mage, 2501).spell == 0, "not a moment before 2.5 s are left");
    check(Choose({ ICE_BLOCK }, mage, 2500).spell == 45438 && Choose({ ICE_BLOCK }, mage, 1).spell == 45438,
          "from then on, to the end");
    check(Choose({ ICE_BLOCK }, mage, 0).spell == 0 && Choose({ ICE_BLOCK }, mage, -100).spell == 0,
          "nothing once the cast is over");
    check(Choose({}, mage, 1000).spell == 0 && Choose({ ICE_BLOCK }, {}, 1000).spell == 0,
          "nothing ready, or nobody hit: nothing");

    // A mage leaps out before it freezes itself, and freezes when the leap does not work.
    DefenseChoice choice = Choose({ ICE_BLOCK, BLINK }, mage, 2000);
    check(choice.spell == 1953 && choice.kind == DefenseKind::Leap && choice.member == 0, "Blink before Ice Block");
    check(Choose({ BLINK, ICE_BLOCK }, mage, 2000).spell == 1953, "whichever comes first in its spells");
    check(Choose({ ICE_BLOCK, BLINK }, mage, 2000, { 1953 }).spell == 45438, "with no room to leap: Ice Block");
    check(Choose({ ICE_BLOCK, BLINK }, mage, 2000, { 1953, 45438 }).spell == 0, "neither works: nothing");

    // The healer first, then the bot itself, then the others, the tank last.
    DefenseMember const healer = Hit(ChainRole::Healer);
    DefenseMember const damage = Hit(ChainRole::Damage);
    DefenseMember const tank = Hit(ChainRole::Tank);
    DefenseMember const self = Hit(ChainRole::Damage, true);
    choice = Choose({ PROTECTION, DIVINE_SHIELD }, { tank, damage, self, healer }, 2000);
    check(choice.spell == 10278 && choice.member == 3, "a paladin's Hand of Protection goes to the healer first");
    choice = Choose({ PROTECTION, DIVINE_SHIELD }, { tank, damage, self, healer }, 2000, { 10278 });
    check(choice.spell == 642 && choice.member == 2, "when that is refused, Divine Shield on itself");
    choice = Choose({ PROTECTION, DIVINE_SHIELD }, { tank, damage, self }, 2000);
    check(choice.spell == 642 && choice.member == 2,
          "with no healer hit, itself, and with what no other member could use");
    choice = Choose({ PROTECTION }, { tank, damage, self }, 2000);
    check(choice.spell == 10278 && choice.member == 2, "its Hand of Protection on itself when that is all it has");
    choice = Choose({ PROTECTION }, { tank, damage }, 2000);
    check(choice.spell == 10278 && choice.member == 1, "itself out of his reach: another damage dealer");

    // Two to save take two global cooldowns, so it starts one earlier; alone it does not.
    check(Choose({ PROTECTION, DIVINE_SHIELD }, { self, healer }, 4000).spell == 10278,
          "the healer and itself: from 4 s on");
    check(Choose({ PROTECTION, DIVINE_SHIELD }, { self, healer }, 4001).spell == 0, "not before");
    check(Choose({ PROTECTION, DIVINE_SHIELD }, { self }, 2501).spell == 0 &&
              Choose({ PROTECTION }, { self, healer }, 2501).spell == 0,
          "one spell to use, or one to save: 2.5 s");

    // Nobody's own is spent on one that has something itself, or needs nothing.
    DefenseMember owns = healer;
    owns.ownDefense = true;
    choice = Choose({ PROTECTION, DIVINE_SHIELD }, { self, owns }, 2000);
    check(choice.spell == 642 && choice.member == 0, "a healer with its own needs none: the paladin saves itself");
    check(Choose({ PROTECTION, DIVINE_SHIELD }, { self, owns }, 2501).spell == 0, "and starts no earlier for it");
    DefenseMember fine = healer;
    fine.safe = true;
    DefenseMember fineSelf = self;
    fineSelf.safe = true;
    check(Choose({ PROTECTION, DIVINE_SHIELD }, { fineSelf, fine }, 2000).spell == 0,
          "one that outlives the blow anyway needs nothing");
    DefenseMember ownSelf = self;
    ownSelf.ownDefense = true;
    check(Choose({ ICE_BLOCK }, { ownSelf }, 2000).spell == 45438, "having its own never keeps a bot from using it");

    // Nothing that makes the tank lose him: no immunity on the tank, neither its own nor another's, and no leap.
    DefenseMember tankSelf = Hit(ChainRole::Tank, true);
    check(Choose({ DIVINE_SHIELD, PROTECTION }, { tankSelf }, 2000).spell == 0,
          "a tank uses neither Divine Shield nor Hand of Protection on itself");
    check(Choose({ PROTECTION }, { tank }, 2000).spell == 0, "nor does another paladin on the tank");
    check(Choose({ BLINK }, { tankSelf }, 2000).spell == 0, "and it does not leap away");
    check(Choose({ DIVINE_SHIELD, DIVINE_PROTECTION }, { tankSelf }, 2000).spell == 498,
          "Divine Protection halves the blow and keeps him on it");
    check(Choose({ SPIRIT }, { tank }, 2000).spell == GUARDIAN_SPIRIT, "Guardian Spirit may go on the tank");

    // Less damage only when that is enough, by the member's health now, never a figure from old runs.
    check(Outlives(40000.0f, 25000.0f, 50) && !Outlives(40000.0f, 20000.0f, 50) && Outlives(40000.0f, 20001.0f, 50),
          "it must leave it some health");
    check(!Outlives(40000.0f, 40000.0f) && Outlives(39999.0f, 40000.0f), "the blow as it is, the same");
    check(Choose({ BARKSKIN }, mage, 2000).spell == 0, "20% less is not enough here: kept");
    DefenseMember healthy = self;
    healthy.health = 32001.0f;
    check(Choose({ BARKSKIN }, { healthy }, 2000).spell == 22812, "with 32,001 health it is");
    check(Choose({ DISPERSION }, { self }, 2000).spell == 47585, "90% less");
    check(Choose({ SUPPRESSION }, { healer }, 2000).spell == 33206 &&
              Choose({ SUPPRESSION }, { tank }, 2000).member == 0,
          "Pain Suppression on the healer or the tank, when 40% less is enough");
    check(Choose({ SUPPRESSION }, { tank, damage }, 2000).member == 1, "the tank last, also for what may go on it");
    DefenseMember weak = healer;
    weak.health = 24000.0f;
    check(Choose({ SUPPRESSION }, { weak }, 2000).spell == 0, "not when it is not");
    check(Choose({ DIVINE_PROTECTION, DIVINE_SHIELD }, { self }, 2000).spell == 642,
          "what lets nothing through comes before less damage");

    // Deterrence turns the blow aside by the core's code, but no world has shown it: it is used, and counts for nobody
    // as safety.
    check(Choose({ DETERRENCE }, mage, 2000).spell == 19263 && Choose({ DETERRENCE }, mage, 2000).member == 0,
          "a hunter uses Deterrence");
    check(!Has({ DETERRENCE }, damage), "having it does not count as its own means");
    DefenseMember hunter = damage;
    hunter.deflects = true;
    choice = Choose({ PROTECTION }, { hunter, damage }, 2000);
    check(choice.spell == 10278 && choice.member == 1, "Hand of Protection goes to one with nothing before a hunter");
    choice = Choose({ PROTECTION }, { hunter }, 2000);
    check(choice.spell == 10278 && choice.member == 0, "and to the hunter when there is nobody else");
    choice = Choose({ PROTECTION }, { hunter, tank, healer }, 2000);
    check(choice.member == 2, "the healer still before both");

    // Whether a member has something itself, by the same rules.
    check(Has({ ICE_BLOCK }, damage) && Has({ BLINK }, damage) && Has({ SPIRIT }, healer),
          "an immunity, a leap, Guardian Spirit");
    check(Has({ DIVINE_PROTECTION }, tank) && !Has({ DIVINE_SHIELD, PROTECTION }, tank),
          "a tank's Divine Protection, not its Divine Shield");
    check(!Has({ BARKSKIN }, healer) && !Has({}, healer), "nothing, or not enough: none");
    check(!Has({ DIVINE_SHIELD }, damage, { 642 }) && !Has({ DIVINE_SHIELD, PROTECTION }, damage, { 642, 10278 }),
          "ready, but the game refuses it: none");
    check(Has({ DIVINE_SHIELD, ICE_BLOCK }, damage, { 642 }), "one that is refused does not hide another");
    int asked = 0;
    HasOwnDefense({ BARKSKIN, DETERRENCE }, damage, [&asked](Defense const&) { return ++asked > 0; });
    check(asked == 0, "the game is asked only about what would save it");

    // The leap's bearings: straight away from him first, then ever further round, all as far as the spell goes.
    Point const him{ 100.0f, 200.0f };
    Point const from{ 105.0f, 200.0f };
    std::vector<Point> const spots = LeapSpots(him, from, 20.0f);
    check(spots.size() == 16, "16 bearings");
    if (spots.size() == 16)
    {
        check(same(spots[0].x, 125.0f) && same(spots[0].y, 200.0f), "straight away from him first");
        check(same(spots[15].x, 85.0f) && same(spots[15].y, 200.0f), "over his head last");
        bool far = true;
        bool order = true;
        for (std::size_t i = 0; i < spots.size(); ++i)
        {
            far = far && same(Distance(from, spots[i]), 20.0f);
            order = order && (i == 0 || Distance(him, spots[i]) <= Distance(him, spots[i - 1]) + 0.01f);
        }
        check(far, "each 20 yd from the bot");
        check(order, "never one that ends nearer him before one that ends farther");
        check(!same(spots[1].y, spots[2].y) && same(spots[1].x, spots[2].x), "both sides in turn");
    }
    check(LeapsClear(him, { 113.01f, 200.0f }) && !LeapsClear(him, { 112.9f, 200.0f }),
          "a leap must end out of his zone");

    // What was used is kept for the cast, by Rom'ogg, until the blow lands.
    DefenseUses uses;
    Caster const first{ 7, 1001 };
    Caster const second{ 8, 1001 };
    uses.Used(first, 3, { 11, 12, 10278, DefenseKind::Immune });
    uses.Used(second, 3, { 21, 21, 45438, DefenseKind::Immune });
    uses.Used(first, 3, { 11, 11, 642, DefenseKind::Immune });
    std::vector<DefenseUse> taken = uses.Take(first, 3);
    check(taken.size() == 2 && taken[0].target == 12 && taken[1].spell == 642, "both of one cast, in order");
    check(uses.Take(first, 3).empty(), "once");
    check(uses.Take(second, 3).size() == 1, "another instance's Rom'ogg has his own");
    uses.Used(first, 4, { 11, 11, 642, DefenseKind::Immune });
    uses.Used(first, 5, { 12, 12, 498, DefenseKind::Reduce });
    taken = uses.Take(first, 5);
    check(taken.size() == 1 && taken[0].spell == 498, "what a cast left behind that never landed is forgotten");
    uses.Used(first, 6, { 11, 11, 642, DefenseKind::Immune });
    check(uses.Take(first, 7).empty(), "and never read for the next");

    // How long a bot stood after its root dropped: from there to the last look that found it where it stood, since each
    // of its updates looks at it before its AI decides.
    {
        FirstSteps steps;
        Point const at{ 105.0f, 200.0f };
        auto const is = [&steps](std::uint64_t bot, Caster romogg, std::uint32_t cast, int left, int step)
        {
            FirstStep const found = steps.Of(bot, romogg, cast);
            return found.freedLeftMs == left && found.stepMs == step;
        };
        check(is(11, first, 3, -1, -1), "never rooted: neither time");
        check(!steps.Look(11, 1000, true, at), "and nobody looks at it");
        check(steps.Freed(11, first, 3, 1000, 5000, at), "its root drops: timed from here");
        check(is(11, first, 3, 5000, -1), "no step yet");
        check(steps.Look(11, 1050, false, at) && steps.Look(11, 1100, false, { 105.3f, 200.0f }),
              "it stands: look again, and a shuffle is no step");
        check(!steps.Look(11, 1150, true, at), "it runs: no other look");
        check(is(11, first, 3, 5000, 100), "it set off in the update of the last look before");
        check(!steps.Freed(11, first, 3, 2000, 4000, at) && is(11, first, 3, 5000, 100),
              "a second root in the same cast changes nothing");
        check(is(11, first, 4, -1, -1) && is(11, second, 3, -1, -1), "nothing for another cast or another Rom'ogg");
        check(steps.Freed(12, first, 3, 1000, 5000, at) && !steps.Look(12, 1050, true, at) && is(12, first, 3, 5000, 0),
              "off in the very update its root dropped in: 0");
        check(steps.Freed(13, first, 3, 1000, 5000, at) && steps.Look(13, 1050, false, at) &&
                  !steps.Look(13, 1100, false, { 125.0f, 200.0f }) && is(13, first, 3, 5000, 50),
              "a leap leaves no moving flag, and is a way out too");
        check(steps.Freed(14, first, 3, 1000, 100, at) && steps.Look(14, 1050, false, at) &&
                  !steps.Look(14, 1100, false, at) && is(14, first, 3, 100, -1),
              "it stood until the cast was over: no step, and no other look");
        check(steps.Freed(11, first, 4, 36000, 3000, at) && is(11, first, 4, 3000, -1), "the next cast starts anew");
        check(Shown(0) == "0" && Shown(150) == "150" && Shown(-1) == "na", "na where there is none");

        // What the cast had left when the last of his chains died in it.
        check(steps.ChainLeft(first, 4) == -1, "no chain died");
        steps.ChainDied(first, 4, 6100);
        check(steps.ChainLeft(first, 4) == 6100, "one did");
        steps.ChainDied(first, 4, 3200);
        check(steps.ChainLeft(first, 4) == 3200, "the last one counts");
        check(steps.ChainLeft(first, 5) == -1 && steps.ChainLeft(second, 4) == -1,
              "for this cast and this Rom'ogg only");
        steps.ChainDied(second, 4, 900);
        check(steps.ChainLeft(first, 4) == 3200 && steps.ChainLeft(second, 4) == 900, "each Rom'ogg has its own");
    }

    // One counter per kind: the names the log gives them.
    check(NameOf(DefenseKind::Leap) == std::string("leap") && NameOf(DefenseKind::Deflect) == std::string("deflect") &&
              NameOf(DefenseKind::Immune) == std::string("immune") &&
              NameOf(DefenseKind::Spirit) == std::string("spirit") &&
              NameOf(DefenseKind::Reduce) == std::string("reduce") && NameOf(DefenseKind::None) == std::string("none"),
          "each kind has its name");

    if (failed)
        return 1;
    std::cout << "brc defenses: ok\n";
    return 0;
}
