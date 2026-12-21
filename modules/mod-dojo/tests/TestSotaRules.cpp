// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoSotaRules.h"
#include "TestHarness.h"

using namespace Dojo::SotaRules;

DOJO_TEST(sota_a_fallback_from_a_docked_deck_counts_like_one_from_the_sea)
{
    // #593 review r2 N3 and Codex P2: a docked boat lies at x 1603-1620, west of AtSeaX, and the jump's own fallback
    // (JumpAshore -> TeleportAshore) leaves from its deck.
    CHECK(FallbackTeleport(true, true, 1610.f, 1590.f));
    CHECK(FallbackTeleport(true, true, 2600.f, 1590.f));    // from a boat at sea
    CHECK(FallbackTeleport(true, false, 1900.f, 1590.f));   // R9: from the water
    CHECK(!FallbackTeleport(false, true, 1610.f, 1590.f));  // the dead: spirit release, graveyard
    CHECK(!FallbackTeleport(true, false, 1610.f, 1590.f));  // shore to shore
    CHECK(!FallbackTeleport(true, false, 1200.f, 2600.f));  // a round's boat placement: shore to sea
    CHECK(!FallbackTeleport(true, true, 1610.f, 2600.f));   // deck to a boat at sea
}

DOJO_TEST(sota_a_teleport_counts_for_the_round_whose_clock_it_fell_in)
{
    // #593 review r2 N7: the open round's only while the battleground is live (read at the teleport), the observer has
    // opened that round and its attackers are known.
    CHECK(TeleportCredit(true, true, true) == Credit::Open);
    // The tick that ends round 1 and resets the match (STATUS_WAIT_JOIN, TeleportPlayers) comes before the observer's
    // next sample clears inRound: that teleport is round 2's warmup, never round 1's.
    CHECK(TeleportCredit(false, true, true) == Credit::Next);
    CHECK(TeleportCredit(false, false, false) == Credit::Next);  // a warmup
    CHECK(TeleportCredit(true, false, false) == Credit::Next);   // live before the observer opens the round
    CHECK(TeleportCredit(true, true, false) == Credit::Next);    // opened, its attackers not yet read
}

DOJO_TEST(sota_warmup_fallbacks_are_carried_into_the_round_their_side_attacks)
{
    // Fixtures 0-1 Alliance, 2-3 Horde. Round 1: the Alliance attacks.
    std::vector<std::uint8_t> pending(4, NoSide);
    std::vector<bool> round1(4, false), round2(4, false);
    pending[0] = Alliance;  // Codex P2: a fallback in round 1's warmup
    CHECK(FoldPending(pending, round1, Alliance) == 1u);
    CHECK(round1[0] && !round1[1] && !round1[2] && !round1[3]);
    CHECK(pending[0] == NoSide);
    // N7's boundary: round 1 ends, and the reset carries Alliance fixture 1 from the sea to the defenders' spawn before
    // the next sample; in round 2's warmup a Horde attacker's jump falls back from the dock.
    pending[1] = Alliance;
    pending[2] = Horde;
    CHECK(FoldPending(pending, round2, Horde) == 1u);
    CHECK(!round1[1] && !round2[1] && round2[2]);
    CHECK(pending[1] == NoSide && pending[2] == NoSide);
    // Each fixture once per round.
    pending[2] = Horde;
    CHECK(FoldPending(pending, round2, Horde) == 0u);
    CHECK(pending[2] == NoSide);
}

DOJO_TEST(sota_the_round_reset_s_revive_and_carry_never_counts)
{
    // #593 review r3, M5: BattlegroundSA::ResetObjs sets STATUS_WAIT_JOIN, then TeleportPlayers resurrects every dead
    // player and carries it to its side's start; Attackers has already swapped. An old attacker that lay dead at sea is
    // alive at the hook and goes ashore to the defenders' spawn, so by its shape it is a fallback...
    CHECK(FallbackTeleport(true, false, 2000.f, 1209.7f));
    // ...but the match is not live, so it waits with its side, round 1's attackers, which round 2 never folds.
    CHECK(TeleportCredit(false, true, true) == Credit::Next);
    std::vector<std::uint8_t> pending(2, NoSide);
    std::vector<bool> round2(2, false);
    pending[0] = Alliance;
    CHECK(FoldPending(pending, round2, Horde) == 0u);
    CHECK(!round2[0] && pending[0] == NoSide);
}

DOJO_TEST(sota_a_party_a_killed_case_left_dojomaster_in_is_left_before_the_led_case)
{
    // #593 review r2 N9: the checkpoint keeps the characters database as prepared, so a party that a killed poison,
    // lead or vehicle run left him in comes back with every restore. He leaves it, as his level, health and deserter
    // are reset; a battleground, its party or its queue is still unclean.
    CHECK(CheckHuman(false, false, false, false) == HumanStart::Clean);
    CHECK(CheckHuman(true, false, false, false) == HumanStart::LeaveParty);
    CHECK(CheckHuman(true, true, false, false) == HumanStart::Unclean);
    CHECK(CheckHuman(true, false, true, false) == HumanStart::Unclean);
    CHECK(CheckHuman(false, false, true, false) == HumanStart::Unclean);
    CHECK(CheckHuman(false, false, false, true) == HumanStart::Unclean);
    CHECK(CheckHuman(true, false, false, true) == HumanStart::Unclean);
}
