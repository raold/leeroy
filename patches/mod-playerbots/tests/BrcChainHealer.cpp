// Patch 0110: whether a rooted healer hits Rom'ogg's chain, with what, and what is kept of it for the log. Pure rules
// (BRCChainHealerRules.h). Every case is read before the program fails.
#include <algorithm>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

#include "BRCChainHealerRules.h"

namespace
{
int failed = 0;
void check(bool pass, std::string const& what)
{
    if (pass)
        return;
    std::cerr << "brc chain healer regression: " << what << "\n";
    ++failed;
}
}  // namespace

int main()
{
    using BrcRules::ChainHealer;
    using BrcRules::ChainHealerDoes;
    using BrcRules::ClassId;

    // Nobody attacks the group. Stock's rule says no to the first three: 40% mana, 85% health.
    check(ChainHealerDoes(false, 100, 35, false, 100) == ChainHealer::Hits, "everybody whole and 35% mana: it hits");
    check(ChainHealerDoes(false, 80, 100, false, 100) == ChainHealer::Hits, "one member at 80%: it hits");
    check(ChainHealerDoes(false, 80, 35, false, 100) == ChainHealer::Hits, "both at once: it hits");
    check(ChainHealerDoes(false, 70, 25, false, 1) == ChainHealer::Hits, "at both limits and to the last: it hits");
    check(ChainHealerDoes(false, 69, 100, false, 100) == ChainHealer::HealsFirst,
          "somebody at 69%: healing goes first");
    check(ChainHealerDoes(false, 100, 24, false, 100) == ChainHealer::SavesMana, "24% mana: it saves them");
    check(ChainHealerDoes(false, 69, 24, true, 1) == ChainHealer::HealsFirst,
          "of several reasons not to, the wounded one is named");
    // Of 30 members who died while a chain held, but for the blow, 28 had other mobs on them.
    check(ChainHealerDoes(true, 100, 100, false, 100) == ChainHealer::Attacked,
          "the group is attacked: stock's rule");
    check(ChainHealerDoes(true, 69, 24, true, 1) == ChainHealer::Attacked, "whatever else holds");
    // A druid's way back into its tree costs it a turn: not for a chain the group is through with in 2 s anyway.
    check(ChainHealerDoes(false, 100, 100, true, 26) == ChainHealer::Hits, "a druid leaves its tree at 26%");
    check(ChainHealerDoes(false, 100, 100, true, 25) == ChainHealer::StaysInTree, "not for one at 25%");
    check(ChainHealerDoes(false, 100, 100, false, 25) == ChainHealer::Hits, "out of its tree already, it goes on");
    check(ChainHealerDoes(false, 100, 24, true, 25) == ChainHealer::SavesMana, "its mana is asked first");

    // The limit against what it was read from. With nobody attacking, nobody lost more than 15 points within a second
    // in the 21 chains of the last batch; 0098's guard takes the healer off the chain below 50%.
    check(BrcRules::CHAIN_HEALER_HEALTH - 15 > BrcRules::HEAL_BREAK_ANY,
          "the worst fall on record from the limit ends above the guard's own");
    check(BrcRules::CHAIN_HEALER_HEALTH <= BrcRules::HEAL_BACK_ALL,
          "a healer its guard lets go back to the chain hits it");

    // What each healer hits it with: nothing it stands in for longer than 2.5 s, nothing it would have to aim.
    for (ClassId healer : { ClassId::Paladin, ClassId::Priest, ClassId::Shaman, ClassId::Druid })
    {
        std::vector<char const*> const shots = BrcRules::ChainHealerShots(std::uint8_t(healer));
        auto has = [&shots](std::string const& name)
        { return std::any_of(shots.begin(), shots.end(), [&name](char const* shot) { return name == shot; }); };
        check(shots.size() >= 2, "class " + std::to_string(int(healer)) + " has something to hit with");
        check(!has("starfire") && !has("consecration") && !has("mind sear"),
              "class " + std::to_string(int(healer)) + " leaves out the slow, the aimed and the channelled");
    }
    // Of a paladin's five, one needs a chain under 20% and one melee reach.
    for (std::string const always : { "holy shock", "judgement of light" })
    {
        std::vector<char const*> const shots = BrcRules::ChainHealerShots(std::uint8_t(ClassId::Paladin));
        check(std::any_of(shots.begin(), shots.end(), [&always](char const* shot) { return always == shot; }),
              "a paladin has " + always + " for a chain near full health");
    }
    for (ClassId other : { ClassId::Warrior, ClassId::Hunter, ClassId::Rogue, ClassId::DeathKnight, ClassId::Mage,
                           ClassId::Warlock })
        check(BrcRules::ChainHealerShots(std::uint8_t(other)).empty(),
              "class " + std::to_string(int(other)) + " heals nobody");

    // What is kept of one chain, healer by healer.
    std::uint64_t const healer = 7;
    std::uint64_t const second = 8;
    BrcRules::ChainHealerLog log;
    log.Look(healer, 1, ChainHealer::Attacked, 90, 60);
    log.Look(healer, 1, ChainHealer::HealsFirst, 55, 50);
    log.Look(healer, 1, ChainHealer::Hits, 88, 45);
    log.Cast(healer);
    log.Hit(healer, 1);
    log.Look(healer, 1, ChainHealer::Hits, 92, 41);
    log.Cast(healer);
    log.Look(healer, 1, ChainHealer::SavesMana, 95, 24);
    log.Look(healer, 1, ChainHealer::StaysInTree, 95, 24);
    log.Look(second, 1, ChainHealer::Hits, 100, 99);
    BrcRules::ChainHealerRecord const kept = log.Take(healer);
    check(kept.looks == 6 && kept.attacked == 1 && kept.healsFirst == 1 && kept.savesMana == 1 && kept.inTree == 1,
          "each look is counted with its answer");
    check(kept.own == 2 && kept.hits == 1, "its casts and what hit are counted apart");
    check(kept.manaFirst == 60 && kept.manaLast == 24, "its mana at the first look and at the last");
    check(kept.lowest == 55, "the lowest anybody was");
    check(log.Take(healer).looks == 0, "taken once");
    check(log.Take(second).looks == 1, "the other healer's is its own");
    check(log.Take(99).looks == 0 && log.Take(99).manaFirst == -1 && log.Take(99).lowest == -1,
          "one that never looked has nothing, and no false zeros");

    // Another chain begins its own count: what was seen of the last one after the blow isn't told with it.
    log.Look(healer, 1, ChainHealer::Attacked, 40, 80);
    log.Look(healer, 2, ChainHealer::Hits, 100, 70);
    BrcRules::ChainHealerRecord const next = log.Take(healer);
    check(next.looks == 1 && next.attacked == 0 && next.lowest == 100 && next.manaFirst == 70,
          "the next chain starts from nothing");
    log.Look(healer, 2, ChainHealer::Hits, 100, 70);
    log.Hit(healer, 3);
    check(log.Take(healer).hits == 1, "a hit on a chain it never looked at is counted, too");

    // Only a cast this patch began may be cut, once, and only until the healer decides again.
    check(!log.Cuts(healer), "no cast of its own, nothing to cut");
    log.Look(healer, 4, ChainHealer::Hits, 100, 70);
    check(!log.Cuts(healer), "a look is no cast");
    log.Cast(healer);
    check(log.Cuts(healer) && !log.Cuts(healer), "one under way is cut once");
    log.Look(healer, 4, ChainHealer::Hits, 100, 66);
    log.Cast(healer);
    log.Look(healer, 4, ChainHealer::Attacked, 100, 66);
    check(!log.Cuts(healer), "a healer that decides is through with its cast: what stock casts next isn't cut");
    check(log.Take(healer).cut == 1, "the cut ones are counted");

    if (failed)
        return 1;
    std::cout << "brc chain healer: ok\n";
    return 0;
}
