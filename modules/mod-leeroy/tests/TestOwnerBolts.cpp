// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include <cstddef>
#include <cstdint>
#include <set>
#include <string_view>
#include <utility>
#include <vector>
// The worldserver includes windows.h before this header; its macros must not break it.
#define near
#define far
#define small char
#define IN
#define OUT
#define OPTIONAL
#define ERROR 0
#define DELETE (0x00010000L)
#define interface struct
#include "LeeroyOwnerBolts.h"
#undef near
#undef far
#undef small
#undef IN
#undef OUT
#undef OPTIONAL
#undef ERROR
#undef DELETE
#undef interface
#include "TestHarness.h"

using namespace Leeroy::Guild;

namespace
{
struct Row
{
    std::uint32_t id;
    std::uint32_t family;
    SpellFamilyFlags flags;
};

// SpellFamilyName and SpellFamilyFlags as the 3.3.5a Spell.dbc ships them.
std::vector<Row> Bolts()
{
    return {
        {133, 3, {0x00000001, 0x00000000, 0x00000008}},      // Fireball 1
        {42833, 3, {0x00000001, 0x00000000, 0x00000008}},    // Fireball 16
        {116, 3, {0x00000020, 0x00000000, 0x00000000}},      // Frostbolt 1
        {42842, 3, {0x00000020, 0x00000000, 0x00000000}},    // Frostbolt 16
        {44614, 3, {0x00000000, 0x00001000, 0x00000008}},    // Frostfire Bolt 1
        {47610, 3, {0x00000000, 0x00001000, 0x00000008}},    // Frostfire Bolt 2
    };
}

// What else he, his Water Elemental and his Mirror Images cast, and a warlock bolt on Fireball's bit.
std::vector<Row> Others()
{
    return {
        {42891, 3, {0x00400000, 0x00000000, 0x00000008}},    // Pyroblast 12 (Hot Streak's)
        {42897, 3, {0x20000000, 0x00000000, 0x00000000}},    // Arcane Blast 4
        {42846, 3, {0x00000800, 0x00000000, 0x00000000}},    // Arcane Missiles 13
        {42859, 3, {0x00000010, 0x00000000, 0x00000000}},    // Scorch 11
        {42873, 3, {0x00000002, 0x00000000, 0x00000000}},    // Fire Blast 11
        {42914, 3, {0x00020000, 0x00000000, 0x00000000}},    // Ice Lance 3
        {42940, 3, {0x00080080, 0x00000000, 0x00000000}},    // Blizzard 9
        {42926, 3, {0x00000004, 0x00000000, 0x00000000}},    // Flamestrike 9
        {42917, 3, {0x00000040, 0x00000000, 0x00000000}},    // Frost Nova 6
        {42931, 3, {0x00000200, 0x00000000, 0x00000000}},    // Cone of Cold 8
        {12826, 3, {0x01000000, 0x00000000, 0x00000000}},    // Polymorph 4
        {55360, 3, {0x00000000, 0x00020000, 0x00000008}},    // Living Bomb 3
        {44572, 3, {0x00000000, 0x00100000, 0x00000000}},    // Deep Freeze
        {42921, 3, {0x00001000, 0x00000000, 0x00000000}},    // Arcane Explosion 10
        {44781, 3, {0x00000000, 0x00008000, 0x00000000}},    // Arcane Barrage 3
        {42950, 3, {0x00800000, 0x00000000, 0x00000000}},    // Dragon's Breath 6
        {12051, 3, {0x04000000, 0x00000000, 0x00000008}},    // Evocation
        {12043, 3, {0x00000000, 0x00000020, 0x00000008}},    // Presence of Mind
        {31687, 3, {0x00000000, 0x00000800, 0x00000000}},    // Summon Water Elemental
        {43039, 3, {0x00000000, 0x00000001, 0x00000008}},    // Ice Barrier 8
        {31707, 5, {0x00001000, 0x00000000, 0x00000000}},    // Waterbolt (his Water Elemental)
        {59638, 0, {0x00000000, 0x00000000, 0x00000000}},    // Frostbolt (his Mirror Images)
        {59637, 3, {0x00020002, 0x00000000, 0x00000000}},    // Fire Blast (his Mirror Images)
        {47809, 5, {0x00000001, 0x00000000, 0x00000000}},    // Shadow Bolt 13: Fireball's bit, warlock family
    };
}

// 45365 as Spell.dbc ships it.
CarrierFacts Stock()
{
    CarrierFacts facts;
    facts.found = true;
    facts.passive = true;
    facts.permanent = true;
    facts.family = 3;
    facts.effects = 1;
    facts.effect = 6;
    facts.aura = 108;
    facts.target = 1;
    return facts;
}

OwnerAuraState Free()
{
    OwnerAuraState state;
    state.online = true;
    state.alive = true;
    return state;
}

bool Same(InstantBoltsPlan const& plan, InstantBoltsStep step, std::string_view reason)
{
    return plan.step == step && plan.reason == reason;
}

// What the owner-aura check makes of each id, the instant-bolts carrier reserved.
OwnerAuraSpell Lookup(std::uint32_t spell)
{
    return ReserveInstantBoltsCarrier(spell, spell == 1 ? OwnerAuraSpell::Unknown : OwnerAuraSpell::Ok);
}
}

LEEROY_TEST(OwnerBolts_KnowsEveryRankOfTheThreeBolts)
{
    std::set<std::uint32_t> const distinct(kInstantBoltSpells.begin(), kInstantBoltSpells.end());
    CHECK_EQ(distinct.size(), std::size_t{34});
    for (Row const& row : Bolts())
        CHECK(IsInstantBolt(row.id));
    for (Row const& row : Others())
        CHECK(!IsInstantBolt(row.id));
    CHECK(!IsInstantBolt(0));
    CHECK(!IsInstantBolt(kInstantBoltsCarrier));
    CHECK(!IsInstantBolt(49512));   // an npc "Fireball" on Fireball's bit; no mage learns it
}

LEEROY_TEST(OwnerBolts_TheModifierReachesEveryBolt)
{
    for (Row const& row : Bolts())
        CHECK(InstantBoltsReach(row.family, row.flags));
}

LEEROY_TEST(OwnerBolts_TheModifierSparesEverythingElseHeCasts)
{
    for (Row const& row : Others())
        CHECK(!InstantBoltsReach(row.family, row.flags));
    // The third word's 0x8, which Fireball and Frostfire Bolt share with half his spellbook, is not in the mask.
    static_assert(kInstantBoltsMask[2] == 0);
    CHECK(!InstantBoltsReach(3, {0, 0, 0x8}));
    // The core's IsAffected reads a mod with no family as every spell's; the carrier's family is never 0.
    CHECK(!InstantBoltsReach(0, {0x1, 0, 0}));
    CHECK(!InstantBoltsReach(3, {0, 0, 0}));
}

// The modifier: SPELL_AURA_ADD_PCT_MODIFIER on SPELLMOD_CASTING_TIME, -100 once the die is rolled.
static_assert(kInstantBoltsBasePoints + kInstantBoltsDieSides == -100);
static_assert(kSpellModCastingTime == 10 && kAuraAddPctModifier == 108);

LEEROY_TEST(OwnerBolts_TheCarrierMustBeAPassivePermanentMageModifier)
{
    CHECK(InstantBoltsCarrierProblem(Stock()).empty());

    CarrierFacts missing;
    CHECK(InstantBoltsCarrierProblem(missing) == "no_carrier");
    CarrierFacts facts = Stock();
    facts.passive = false;
    CHECK(InstantBoltsCarrierProblem(facts) == "not_passive");
    facts = Stock();
    facts.permanent = false;
    CHECK(InstantBoltsCarrierProblem(facts) == "not_permanent");
    facts = Stock();
    facts.family = 0;
    CHECK(InstantBoltsCarrierProblem(facts) == "not_mage");
    facts = Stock();
    facts.effects = 2;
    CHECK(InstantBoltsCarrierProblem(facts) == "not_one_modifier");
    facts = Stock();
    facts.aura = 107;
    CHECK(InstantBoltsCarrierProblem(facts) == "not_one_modifier");
    facts = Stock();
    facts.effect = 35;   // an area aura reaches others
    CHECK(InstantBoltsCarrierProblem(facts) == "not_one_modifier");
    facts = Stock();
    facts.target = 21;   // a single target of the caster's choosing
    CHECK(InstantBoltsCarrierProblem(facts) == "not_one_modifier");
    facts = Stock();
    facts.charges = 1;
    CHECK(InstantBoltsCarrierProblem(facts) == "procs");
    facts = Stock();
    facts.procFlags = 0x10000;
    CHECK(InstantBoltsCarrierProblem(facts) == "procs");
}

LEEROY_TEST(OwnerBolts_OnlyHisCharacterIsHis)
{
    CHECK(IsOwnerCharacter(true, 1, 1));
    CHECK(!IsOwnerCharacter(false, 1, 1));   // a creature whose counter happens to match
    CHECK(!IsOwnerCharacter(true, 2, 1));    // a bot
    CHECK(!IsOwnerCharacter(true, 0, 0));    // no Leeroy.HumanGuid names nobody
    CHECK(!IsOwnerCharacter(true, 5, 0));
    CHECK(!IsOwnerCharacter(true, (std::uint64_t{1} << 32) | 1u, 1));
}

LEEROY_TEST(OwnerBolts_PutsTheCarrierOnHimWhenNothingBlocks)
{
    CHECK(Same(InstantBoltsNext(true, Free(), true, true, false), InstantBoltsStep::Apply, ""));
    CHECK(Same(InstantBoltsNext(true, Free(), true, true, true), InstantBoltsStep::None, ""));

    OwnerAuraState state = Free();
    state.alive = false;
    CHECK(Same(InstantBoltsNext(true, state, true, true, false), InstantBoltsStep::None, "dead"));
    state = Free();
    state.taxi = true;
    CHECK(Same(InstantBoltsNext(true, state, true, true, false), InstantBoltsStep::None, "taxi"));
    state = Free();
    state.battleground = true;
    CHECK(Same(InstantBoltsNext(true, state, true, true, false), InstantBoltsStep::None, "battleground"));
    state = Free();
    state.bot = true;
    CHECK(Same(InstantBoltsNext(true, state, true, true, false), InstantBoltsStep::None, "bot"));
    CHECK(Same(InstantBoltsNext(true, OwnerAuraState{}, false, true, false), InstantBoltsStep::None, "offline"));
    // Not a mage: his client would read the mage bits as other spells of his own class.
    CHECK(Same(InstantBoltsNext(true, Free(), true, false, false), InstantBoltsStep::None, ""));
}

LEEROY_TEST(OwnerBolts_TakesTheCarrierOffWhenOffOrNotAMage)
{
    CHECK(Same(InstantBoltsNext(false, Free(), true, true, true), InstantBoltsStep::Remove, "off"));
    CHECK(Same(InstantBoltsNext(true, Free(), true, false, true), InstantBoltsStep::Remove, "not_mage"));
    CHECK(Same(InstantBoltsNext(false, Free(), true, false, true), InstantBoltsStep::Remove, "off"));
    // Taking it off never waits for him.
    OwnerAuraState state = Free();
    state.alive = false;
    state.ghost = true;
    state.battleground = true;
    CHECK(Same(InstantBoltsNext(false, state, true, true, true), InstantBoltsStep::Remove, "off"));
    // Off and without it: nothing to do.
    CHECK(Same(InstantBoltsNext(false, Free(), true, true, false), InstantBoltsStep::None, ""));
    CHECK(Same(InstantBoltsNext(false, OwnerAuraState{}, false, true, true), InstantBoltsStep::None, "offline"));
}

LEEROY_TEST(OwnerBolts_ASwitchOffSweepWaitsOutALoadingScreen)
{
    // Off with the carrier while he is on a loading screen (connected, out of the world): nothing to do yet, and the
    // sweep is not done, since the carrier survives the map change.
    InstantBoltsPlan plan = InstantBoltsNext(false, OwnerAuraState{}, true, true, true);
    CHECK(Same(plan, InstantBoltsStep::None, "offline"));
    CHECK(!plan.settled);
    // Back in the world, the next pass takes it off and settles the sweep.
    plan = InstantBoltsNext(false, Free(), true, true, true);
    CHECK(Same(plan, InstantBoltsStep::Remove, "off"));
    CHECK(plan.settled);
    // Blocked in the world still settles: taking it off never waits.
    OwnerAuraState state = Free();
    state.teleporting = true;
    plan = InstantBoltsNext(false, state, true, true, true);
    CHECK(plan.step == InstantBoltsStep::Remove && plan.settled);
    // Logged out: the passive aura went with the character.
    plan = InstantBoltsNext(false, OwnerAuraState{}, false, true, false);
    CHECK(plan.step == InstantBoltsStep::None && plan.settled);
    // In the world without it: settled too.
    CHECK(InstantBoltsNext(false, Free(), true, true, false).settled);
    CHECK(InstantBoltsNext(true, Free(), true, true, false).settled);
}

LEEROY_TEST(OwnerBolts_AStrayKeepsItsPlaceThroughALoadingScreen)
{
    CHECK(InstantBoltsStrayStep(true, true, false, true) == InstantBoltsStray::Remove);
    CHECK(InstantBoltsStrayStep(true, false, false, false) == InstantBoltsStray::Wait);
    CHECK(InstantBoltsStrayStep(false, false, false, false) == InstantBoltsStray::Drop);   // logged out
    CHECK(InstantBoltsStrayStep(true, true, true, true) == InstantBoltsStray::Drop);      // him
    CHECK(InstantBoltsStrayStep(true, false, true, false) == InstantBoltsStray::Drop);
    CHECK(InstantBoltsStrayStep(true, true, false, false) == InstantBoltsStray::Drop);    // already gone
}

LEEROY_TEST(OwnerBolts_TheOwnerAuraListsNeverKeepTheCarrier)
{
    OwnerAuraChecked const checked = CheckOwnerAuras({6560, kInstantBoltsCarrier, 1}, Lookup);
    CHECK(checked.spells == std::vector<std::uint32_t>{6560});
    CHECK_EQ(checked.invalid.size(), std::size_t{2});
    CHECK(checked.invalid[0] == std::make_pair(kInstantBoltsCarrier, OwnerAuraSpell::Reserved));
    CHECK(std::string_view(OwnerAuraSpellName(checked.invalid[0].second)) == "reserved");
    CHECK(checked.invalid[1] == std::make_pair(std::uint32_t{1}, OwnerAuraSpell::Unknown));
    // Whatever the spell store says of it.
    CHECK(ReserveInstantBoltsCarrier(kInstantBoltsCarrier, OwnerAuraSpell::Ok) == OwnerAuraSpell::Reserved);
    CHECK(ReserveInstantBoltsCarrier(6560, OwnerAuraSpell::NotAnAura) == OwnerAuraSpell::NotAnAura);
}
