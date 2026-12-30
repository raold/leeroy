// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// What Ozumat's fight does to the party (DojoTottOzumat.h): the lines a lost pull leaves behind.

#include "DojoTottOzumat.h"
#include "DojoTott.h"
#include "TestHarness.h"

#include <string>
#include <vector>

using namespace Dojo::Tott;

namespace
{
using Lines = std::vector<std::string>;
constexpr uint32_t Inst = 77;
constexpr uint64_t Healer = 4101, Tank = 4102, Dealer = 4103;
constexpr uint64_t SapperA = 901, SapperB = 902, SapperC = 903;
constexpr uint64_t BeastA = 911, BeastB = 912;
constexpr uint32_t Invader = 44658, Puddle = 44801;

std::string HurtOf(int phase, uint64_t player, uint32_t from, std::string const& spell, uint32_t hits, uint64_t damage,
                   uint32_t hitMax, uint32_t pull = 1)
{
    return "dojo_tott_hurt instance=77 pull=" + std::to_string(pull) + " phase=" + std::to_string(phase) +
           " player=" + std::to_string(player) + " from=" + std::to_string(from) + " spell=" + spell +
           " hits=" + std::to_string(hits) + " damage=" + std::to_string(damage) + " hit_max=" + std::to_string(hitMax);
}

std::string SapperOf(uint32_t number, std::string const& event, std::string const& pct, uint64_t ms, uint32_t pull = 1)
{
    return "dojo_tott_sapper instance=77 pull=" + std::to_string(pull) + " sapper=" + std::to_string(number) +
           " event=" + event + " pct=" + pct + " ms=" + std::to_string(ms);
}

std::string BeastOf(uint32_t number, std::string const& event, std::string const& after, uint32_t alive, uint64_t ms)
{
    return "dojo_tott_beast instance=77 pull=1 beast=" + std::to_string(number) + " event=" + event +
           " after=" + after + " alive=" + std::to_string(alive) + " ms=" + std::to_string(ms);
}

std::string DealtOf(int phase, uint64_t player, uint32_t to, uint32_t hits, uint64_t damage, uint32_t hitMax)
{
    return "dojo_tott_dealt instance=77 pull=1 phase=" + std::to_string(phase) + " player=" + std::to_string(player) +
           " to=" + std::to_string(to) + " hits=" + std::to_string(hits) + " damage=" + std::to_string(damage) +
           " hit_max=" + std::to_string(hitMax);
}

std::string PaceOf(uint64_t player, uint32_t seconds, uint32_t moving, uint32_t idle)
{
    return "dojo_tott_pace instance=77 pull=1 player=" + std::to_string(player) + " s=" + std::to_string(seconds) +
           " moving=" + std::to_string(moving) + " idle=" + std::to_string(idle);
}

After Player(uint64_t guid) { return { AfterKind::Player, guid }; }

std::string DeathOf(int phase, uint64_t player, uint64_t ms, uint32_t pull = 1)
{
    return "dojo_tott_death instance=77 pull=" + std::to_string(pull) + " phase=" + std::to_string(phase) +
           " player=" + std::to_string(player) + " ms=" + std::to_string(ms);
}

OzumatNow Phase2()
{
    OzumatNow now;
    now.there = true;
    return now;
}

void Hit(OzumatWatch& watch, uint64_t player, uint64_t attacker, uint32_t from, uint32_t spell, uint32_t damage,
         uint32_t health, uint64_t ms)
{
    watch.Struck(player, attacker, spell, ms);
    watch.Hurt(player, attacker, from, damage, health, ms);
}
}  // namespace

DOJO_TEST(TottOzumatTalliesWhatEachMemberTookFromWhatInEachPhase)
{
    OzumatWatch watch(Inst);
    CHECK(watch.Read(true, {}, 1000).empty());
    Hit(watch, Tank, 700, Invader, 0, 900, 20000, 5000);
    Hit(watch, Tank, 701, Invader, 0, 1100, 19100, 5000);  // two of a kind are one source
    watch.Read(true, Phase2(), 100000);
    Hit(watch, Healer, BeastA, Id::BlightBeast, 0, 6000, 15000, 101000);
    Hit(watch, Healer, 720, Puddle, Id::BlightPuddle, 500, 9000, 101500);
    Hit(watch, Tank, 700, Invader, 0, 800, 18000, 102000);  // the same source in another phase
    OzumatNow three = Phase2();
    three.attackable = true;
    watch.Read(true, three, 110000);
    Hit(watch, Dealer, 721, 44834, 83608, 300, 9000, 111000);
    CHECK(watch.Read(false, {}, 120000) ==
          (Lines{ HurtOf(1, Tank, Invader, "0", 2, 2000, 1100), HurtOf(2, Healer, Puddle, "83561", 1, 500, 500),
                  HurtOf(2, Healer, Id::BlightBeast, "0", 1, 6000, 6000), HurtOf(2, Tank, Invader, "0", 1, 800, 800),
                  HurtOf(3, Dealer, 44834, "83608", 1, 300, 300) }));
}

DOJO_TEST(TottOzumatCountsAKillingBlowUpToTheHealthLeftButKeepsHowHardItWas)
{
    OzumatWatch watch(Inst);
    watch.Read(true, Phase2(), 1000);
    Hit(watch, Healer, BeastA, Id::BlightBeast, 0, 9000, 4000, 2000);
    CHECK(watch.Close(3000) == Lines{ HurtOf(2, Healer, Id::BlightBeast, "0", 1, 4000, 9000) });
}

DOJO_TEST(TottOzumatNamesAHitsSpellOnlyFromTheSameAttackerInTheSameTick)
{
    OzumatWatch watch(Inst);
    watch.Read(true, {}, 1000);
    watch.Struck(Tank, 700, 83915, 2000);
    watch.Hurt(Tank, 701, Invader, 100, 9000, 2000);  // somebody else's
    watch.Hurt(Tank, 700, Invader, 100, 9000, 2000);  // the note went with the damage before
    watch.Struck(Tank, 700, 83915, 3000);
    watch.Hurt(Tank, 700, Invader, 100, 9000, 3050);  // another tick
    watch.Struck(Tank, 700, 83915, 4000);
    watch.Hurt(Tank, 700, Invader, 0, 9000, 4000);    // absorbed: the note is gone and nothing counts
    watch.Hurt(Tank, 700, Invader, 100, 9000, 4000);
    watch.Hurt(Tank, 0, 0, 50, 9000, 5000);           // a fall: nobody and no spell
    CHECK(watch.Read(false, {}, 6000) ==
          (Lines{ HurtOf(1, Tank, 0, "na", 1, 50, 50), HurtOf(1, Tank, Invader, "na", 4, 400, 100) }));
}

DOJO_TEST(TottOzumatCountsNothingOutsideAPullAndEachPullAfresh)
{
    OzumatWatch watch(Inst);
    Hit(watch, Tank, 700, Invader, 0, 900, 20000, 500);
    CHECK(watch.Died(SapperA, Id::Sapper, 600).empty());
    CHECK(watch.Read(false, Phase2(), 1000).empty());
    CHECK(watch.Close(1500).empty());
    watch.Read(true, {}, 2000);
    Hit(watch, Tank, 700, Invader, 0, 100, 20000, 2500);
    CHECK(watch.Read(false, {}, 3000) == Lines{ HurtOf(1, Tank, Invader, "0", 1, 100, 100) });
    CHECK(watch.Read(false, {}, 4000).empty());
    watch.Read(true, {}, 5000);
    Hit(watch, Tank, 700, Invader, 0, 200, 20000, 5500);
    CHECK(watch.Close(6000) == Lines{ HurtOf(1, Tank, Invader, "0", 1, 200, 200, 2) });
    CHECK(watch.Close(7000).empty());
}

DOJO_TEST(TottOzumatWritesEachSappersDeathAndWhatTheLivingHadLeft)
{
    OzumatWatch watch(Inst);
    watch.Read(true, {}, 1000);
    OzumatNow now = Phase2();
    now.sappers = { { SapperA, 100.0 }, { SapperB, 100.0 }, { SapperC, 100.0 } };
    CHECK(watch.Read(true, now, 101000).empty());
    now.sappers = { { SapperA, 100.0 }, { SapperB, 12.5 }, { SapperC, 100.0 } };
    watch.Read(true, now, 130000);
    CHECK(watch.Died(SapperB, Id::Sapper, 131000) == Lines{ SapperOf(2, "died", "0.00", 130000) });
    CHECK(watch.Died(SapperB, Id::Sapper, 131000).empty());
    now.sappers = { { SapperA, 40.25 }, { SapperC, 100.0 } };
    watch.Read(true, now, 140000);
    CHECK(watch.Read(false, {}, 141000) ==  // they go with the wipe, so their last reading stands
          (Lines{ SapperOf(1, "alive", "40.25", 140000), SapperOf(3, "alive", "100.00", 140000) }));
}

DOJO_TEST(TottOzumatWritesASapperThatDiedBeforeItWasRead)
{
    OzumatWatch watch(Inst);
    watch.Read(true, Phase2(), 1000);
    CHECK(watch.Died(SapperC, Id::Sapper, 1500) == Lines{ SapperOf(1, "died", "0.00", 500) });
    CHECK(watch.Close(2000).empty());
}

DOJO_TEST(TottOzumatTellsWhomEachBeastIsAfter)
{
    OzumatWatch watch(Inst);
    watch.Read(true, {}, 1000);
    OzumatNow now = Phase2();
    now.beasts = { { BeastA, {} }, { BeastB, {} } };
    CHECK(watch.Read(true, now, 111000) ==
          (Lines{ BeastOf(1, "comes", "na", 2, 110000), BeastOf(2, "comes", "na", 2, 110000) }));
    now.beasts = { { BeastA, Player(Healer) }, { BeastB, {} } };
    CHECK(watch.Read(true, now, 112000) == Lines{ BeastOf(1, "turns", "4101", 2, 111000) });
    CHECK(watch.Read(true, now, 113000).empty());  // still after the same one
    now.beasts = { { BeastA, Player(Tank) }, { BeastB, Player(Healer) } };
    CHECK(watch.Read(true, now, 114000) ==
          (Lines{ BeastOf(1, "turns", "4102", 2, 113000), BeastOf(2, "turns", "4101", 2, 113000) }));
    CHECK(watch.Died(BeastA, Id::BlightBeast, 114500) == Lines{ BeastOf(1, "died", "4102", 1, 113500) });
    CHECK(watch.Died(BeastA, Id::BlightBeast, 114500).empty());
    now.beasts = {};
    CHECK(watch.Read(true, now, 115000) == Lines{ BeastOf(2, "gone", "4101", 0, 114000) });
}

DOJO_TEST(TottOzumatTellsABeastOnAPetOrANpcFromOneOnNobody)
{
    OzumatWatch watch(Inst);
    OzumatNow now = Phase2();
    now.beasts = { { BeastA, { AfterKind::Pet, 0 } }, { BeastB, { AfterKind::Npc, 0 } } };
    CHECK(watch.Read(true, now, 1000) ==
          (Lines{ BeastOf(1, "comes", "pet", 2, 0), BeastOf(2, "comes", "npc", 2, 0) }));
    now.beasts = { { BeastA, {} }, { BeastB, { AfterKind::Npc, 0 } } };
    CHECK(watch.Read(true, now, 2000) == Lines{ BeastOf(1, "turns", "na", 2, 1000) });
}

DOJO_TEST(TottOzumatWritesEachMembersDeathAsItComes)
{
    OzumatWatch watch(Inst);
    CHECK(watch.MemberDied(Healer, 500).empty());  // before the pull
    watch.Read(true, {}, 1000);
    CHECK(watch.MemberDied(Dealer, 61000) == Lines{ DeathOf(1, Dealer, 60000) });
    watch.Read(true, Phase2(), 100000);
    CHECK(watch.MemberDied(Healer, 140500) == Lines{ DeathOf(2, Healer, 139500) });
    CHECK(watch.MemberDied(Healer, 150500) == Lines{ DeathOf(2, Healer, 149500) });  // raised, and dead again
    CHECK(watch.Read(false, {}, 151000).empty());
    CHECK(watch.MemberDied(Tank, 151500).empty());
}

DOJO_TEST(TottOzumatCountsTheNextPartysPullsAfresh)
{
    OzumatWatch watch(Inst);
    watch.Read(true, {}, 1000);
    Hit(watch, Tank, 700, Invader, 0, 100, 20000, 1500);
    CHECK(watch.Close(2000) == Lines{ HurtOf(1, Tank, Invader, "0", 1, 100, 100) });
    watch.Read(true, {}, 60000);
    Hit(watch, Tank, 700, Invader, 0, 200, 20000, 60500);
    CHECK(watch.Read(false, {}, 61000) == Lines{ HurtOf(1, Tank, Invader, "0", 1, 200, 200) });
}

DOJO_TEST(TottOzumatSaysNothingOfTheBeastsThatGoWithThePull)
{
    OzumatWatch watch(Inst);
    OzumatNow now = Phase2();
    now.beasts = { { BeastA, Player(Healer) } };
    CHECK(watch.Read(true, now, 1000) == Lines{ BeastOf(1, "comes", "4101", 1, 0) });
    CHECK(watch.Read(false, {}, 2000).empty());
    CHECK(watch.Died(BeastA, Id::BlightBeast, 2500).empty());
}

DOJO_TEST(TottOzumatIgnoresEveryOtherDeath)
{
    OzumatWatch watch(Inst);
    watch.Read(true, Phase2(), 1000);
    CHECK(watch.Died(700, Invader, 2000).empty());
    CHECK(watch.Died(Healer, 0, 2000).empty());
}

DOJO_TEST(TottOzumatCountsTheSecondsEachMemberStoodInABlight)
{
    OzumatWatch watch(Inst);
    OzumatNow now = Phase2();
    now.inBlight = { Healer };
    watch.Read(true, now, 1000);
    now.inBlight = { Healer, Dealer };
    watch.Read(true, now, 2000);
    now.inBlight = {};
    watch.Read(true, now, 3000);
    now.inBlight = { Healer };
    watch.Read(true, now, 4000);
    CHECK(watch.Close(5000) == (Lines{ "dojo_tott_puddle instance=77 pull=1 player=4101 s=3",
                                       "dojo_tott_puddle instance=77 pull=1 player=4103 s=1" }));
}

DOJO_TEST(TottOzumatTakesABlightForStoodInOnlyAsItHits)
{
    CHECK(FreshFromBlight(6000, 6000));
    CHECK(FreshFromBlight(6000, 5500));   // the next one is due
    CHECK(FreshFromBlight(6000, 5400));   // and comes with the map's next update
    CHECK(!FreshFromBlight(6000, 5399));  // it didn't come: they have walked out
    CHECK(!FreshFromBlight(6000, 0));
    CHECK(!FreshFromBlight(-1, -1));
}

DOJO_TEST(TottOzumatTalliesWhatEachMemberDealtToWhatInEachPhase)
{
    OzumatWatch watch(Inst);
    watch.Dealt(Dealer, Invader, 900, 5000);  // before the pull
    watch.Read(true, {}, 1000);
    watch.Dealt(Dealer, Invader, 900, 5000);
    watch.Dealt(Dealer, Invader, 1300, 4100);
    watch.Read(true, Phase2(), 100000);
    watch.Dealt(Dealer, Id::Sapper, 2500, 200000);
    watch.Dealt(Dealer, Id::Sapper, 0, 197500);  // absorbed or immune
    watch.Dealt(Tank, Id::BlightBeast, 800, 300);  // the killing blow, up to the health left
    watch.Dealt(Tank, Id::Sapper, 700, 197500);
    CHECK(watch.Read(false, {}, 120000) ==
          (Lines{ DealtOf(1, Dealer, Invader, 2, 2200, 1300), DealtOf(2, Tank, Id::Sapper, 1, 700, 700),
                  DealtOf(2, Tank, Id::BlightBeast, 1, 300, 800), DealtOf(2, Dealer, Id::Sapper, 1, 2500, 2500) }));
    watch.Dealt(Dealer, Invader, 900, 5000);
    CHECK(watch.Close(130000).empty());
}

DOJO_TEST(TottOzumatCountsEachMembersSecondsOnTheMoveAndWithNothingDone)
{
    OzumatWatch watch(Inst);
    OzumatNow one;
    one.members = { { Healer, { true, false, false } }, { Dealer, { false, false, false } } };
    watch.Read(true, one, 1000);  // phase 1 counts nothing
    OzumatNow now = Phase2();
    now.members = { { Healer, { true, false, false } }, { Dealer, { false, true, false } } };
    watch.Read(true, now, 2000);   // the healer runs and does nothing, the dealer is casting
    watch.Acted(Healer);
    now.members = { { Healer, { true, false, false } }, { Dealer, { true, false, false } } };
    watch.Read(true, now, 3000);   // a swing on the run; the dealer runs, and was casting as this second began
    watch.Read(true, now, 4000);   // that swing was the second before's
    now.members = { { Dealer, { false, false, false } } };
    watch.Acted(Dealer);
    watch.Acted(Dealer);
    watch.Read(true, now, 5000);   // the healer is dead
    now.attackable = true;
    watch.Read(true, now, 6000);   // phase 3 counts nothing
    CHECK(watch.Close(7000) == (Lines{ PaceOf(Healer, 3, 3, 2), PaceOf(Dealer, 4, 2, 1) }));
}

namespace
{
// The healer's phase 2 with an instant at each of `acts`, its global cooldown 1.5 s, and a reading a second.
std::vector<std::string> Instants(std::vector<uint64_t> const& acts, uint64_t seconds)
{
    OzumatWatch watch(Inst);
    watch.Read(true, {}, 0);
    for (uint64_t now = 1000; now <= seconds * 1000; now += 1000)
    {
        MemberNow healer;
        for (uint64_t const act : acts)
        {
            if (act > now - 1000 && act <= now)
                watch.Acted(Healer);
            healer.recovering = healer.recovering || (act <= now && now < act + 1500);
        }
        OzumatNow read = Phase2();
        read.members = { { Healer, healer } };
        watch.Read(true, read, now);
    }
    return watch.Close(seconds * 1000 + 500);
}
}  // namespace

DOJO_TEST(TottOzumatHoldsNobodyForIdleWhoActsAtEveryGlobalCooldown)
{
    CHECK(Instants({ 100, 1600, 3100, 4600, 6100, 7600 }, 8) == Lines{ PaceOf(Healer, 8, 0, 0) });
    // Some 0.6 s to react: the readings at 2, 4 and 6 s find the cooldown over and nothing begun.
    CHECK(Instants({ 100, 2200, 4300, 6100 }, 7) == Lines{ PaceOf(Healer, 7, 0, 0) });
    // One, and then nothing: its cooldown ends at 2 s, so the third second is the first idle one.
    CHECK(Instants({ 500 }, 6) == Lines{ PaceOf(Healer, 6, 0, 4) });
}

DOJO_TEST(TottOzumatWritesEachLivingSappersHealthEveryTenSeconds)
{
    OzumatWatch watch(Inst);
    watch.Read(true, {}, 1000);
    OzumatNow now = Phase2();
    now.sappers = { { SapperA, 100.0 }, { SapperB, 100.0 } };
    CHECK(watch.Read(true, now, 101000).empty());
    now.sappers = { { SapperA, 100.0 }, { SapperB, 61.5 } };
    CHECK(watch.Read(true, now, 110000).empty());
    CHECK(watch.Read(true, now, 111000) ==
          (Lines{ SapperOf(1, "alive", "100.00", 110000), SapperOf(2, "alive", "61.50", 110000) }));
    CHECK(watch.Read(true, now, 112000).empty());
    watch.Died(SapperB, Id::Sapper, 115000);
    now.sappers = { { SapperA, 80.0 } };
    CHECK(watch.Read(true, now, 121400) == Lines{ SapperOf(1, "alive", "80.00", 120400) });
    CHECK(watch.Read(true, now, 131000).empty());  // 9.6 s after the last
    CHECK(watch.Read(true, now, 131400) == Lines{ SapperOf(1, "alive", "80.00", 130400) });
}

DOJO_TEST(TottOzumatPhaseNeverGoesBack)
{
    OzumatWatch watch(Inst);
    OzumatNow three = Phase2();
    three.attackable = true;
    watch.Read(true, three, 1000);
    watch.Read(true, {}, 2000);  // a reading that found no Ozumat
    Hit(watch, Dealer, 721, 44834, 83608, 300, 9000, 2500);
    CHECK(watch.Close(3000) == Lines{ HurtOf(3, Dealer, 44834, "83608", 1, 300, 300) });
}
