// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The capture's Naz'jar case's pure parts (DojoTottNazjar.h): each shield timed from the aura hooks, her adds tracked
// by guid (a death or a despawn, each named once, with its own wave), the party's deaths, a kick paired with its
// kicker, the hooks' gate, the ruled re-run's hold and the case's end. Its lines are in the shared golden fixture
// (TestTottDiag.cpp).

#include "DojoTottNazjar.h"
#include "TestHarness.h"

#include <string>
#include <vector>

using namespace Dojo::TottR8;

DOJO_TEST(TottNazjarShieldClockTimesEachShieldFromItsAuraHooks)
{
    ShieldClock c;
    CHECK(!c.Up());
    CHECK_EQ(c.Raised(), 0u);
    std::optional<uint32_t> const first = c.Applied(31500);
    CHECK(first && *first == 1u);
    CHECK(c.Up());
    CHECK(!c.Applied(31550).has_value());  // the apply hook again for the same aura (a refresh): still shield 1
    CHECK_EQ(c.LastUpMs(), uint64_t(31500));
    std::optional<ShieldClock::Drop> const down = c.Removed(91510);
    CHECK(down && down->shield == 1u && down->heldMs == uint64_t(60010));
    CHECK(!c.Up());
    CHECK(!c.Removed(91520).has_value());  // nothing up: no drop
    CHECK_EQ(c.Done(), 1u);
    std::optional<uint32_t> const second = c.Applied(125240);
    CHECK(second && *second == 2u);
    CHECK_EQ(c.Raised(), 2u);
    CHECK_EQ(c.Done(), 1u);
    CHECK_EQ(c.LastUpMs(), uint64_t(125240));
    std::optional<uint64_t> const firstUp = c.UpMs(1), secondUp = c.UpMs(2);  // each shield's own, for its wave's adds
    CHECK(firstUp && *firstUp == uint64_t(31500));
    CHECK(secondUp && *secondUp == uint64_t(125240));
    CHECK(!c.UpMs(0).has_value());
    CHECK(!c.UpMs(3).has_value());
}

DOJO_TEST(TottNazjarAddWatchTracksEachAddByGuidAndNamesADespawnNeverADeath)
{
    // C1: her evade despawns her adds alive, and an add that vanished alive is despawned, never dead. Each keeps the
    // wave it was first seen in (her raises so far).
    using C = AddWatch::Change;
    AddWatch w;
    CHECK(w.Tick({ { 901, 40633, true }, { 902, 44404, true }, { 903, 44404, true } }, 1).empty());
    CHECK_EQ(w.Alive(), 3u);
    CHECK_EQ(w.AliveIn(1), 3u);
    CHECK_EQ(w.Living().size(), std::size_t(3));
    // 903 seen twice (by guid and around her): once
    std::vector<AddWatch::Event> e =
        w.Tick({ { 901, 40633, true }, { 902, 44404, false }, { 903, 44404, true }, { 903, 44404, true } }, 1);
    CHECK_EQ(e.size(), std::size_t(1));
    CHECK(!e.empty() && e[0].change == C::Died && e[0].add == 902 && e[0].entry == 44404u && e[0].wave == 1u);
    CHECK_EQ(w.Alive(), 2u);
    CHECK(w.Tick({ { 901, 40633, true }, { 902, 44404, false }, { 903, 44404, true } }, 1).empty());  // a corpse: once
    // 902's corpse gone; wave 2's first add
    CHECK(w.Tick({ { 901, 40633, true }, { 903, 44404, true }, { 904, 40633, true } }, 2).empty());
    CHECK_EQ(w.AliveIn(1), 2u);
    CHECK_EQ(w.AliveIn(2), 1u);
    e = w.Tick({ { 904, 40633, false } }, 2);  // 904 dead; 901 and 903 gone alive (her evade's despawn)
    CHECK_EQ(e.size(), std::size_t(3));
    CHECK(e.size() == 3 && e[0].change == C::Died && e[0].add == 904 && e[0].wave == 2u);
    CHECK(e.size() == 3 && e[1].change == C::Despawned && e[1].add == 901 && e[1].entry == 40633u && e[1].wave == 1u);
    CHECK(e.size() == 3 && e[2].change == C::Despawned && e[2].add == 903 && e[2].wave == 1u);
    CHECK_EQ(w.Alive(), 0u);
    CHECK(w.Living().empty());
    CHECK(w.Tick({ { 901, 40633, true } }, 2).empty());  // gone is gone: never tracked again
    CHECK_EQ(w.Alive(), 0u);
    e = w.Tick({ { 905, 44404, false } }, 3);  // first seen dead: a death, of the wave it was seen in
    CHECK(e.size() == 1 && e[0].change == C::Died && e[0].wave == 3u);
}

DOJO_TEST(TottNazjarDeathsAreNamedOnceEach)
{
    Deaths d;
    CHECK(!d.Tick(4101, true));
    CHECK(d.Tick(4101, false));
    CHECK(!d.Tick(4101, false));
    CHECK(d.Tick(4102, false));  // first seen dead
    CHECK(!d.Tick(4101, true));  // alive again
    CHECK(d.Tick(4101, false));  // and dead again: a second death
}

DOJO_TEST(TottNazjarKickPairingNamesTheKickerInEitherOrderWithinItsTick)
{
    KickPairing k;
    CHECK(!k.Cancelled(16000).has_value());  // the kick's own order: the cancel, then the kicker's cast hook
    std::optional<KickPairing::Kick> named = k.Interrupter(4104, 16000);
    CHECK(named && named->ms == uint64_t(16000) && named->by == uint64_t(4104));
    CHECK(!k.Flush(16050).has_value());
    CHECK(!k.Interrupter(4103, 31000).has_value());  // a hit that lands after its cast hook: the cancel second
    named = k.Cancelled(31000);
    CHECK(named && named->ms == uint64_t(31000) && named->by == uint64_t(4103));
    CHECK(!k.Cancelled(47000).has_value());  // nobody named in its tick
    std::optional<KickPairing::Kick> const unnamed = k.Flush(47050);
    CHECK(unnamed && unnamed->ms == uint64_t(47000) && unnamed->by == 0);
    CHECK(!k.Flush(47100).has_value());
    CHECK(!k.Interrupter(4104, 60000).has_value());  // an interrupt that cut nothing...
    CHECK(!k.Flush(60050).has_value());
    CHECK(!k.Cancelled(60100).has_value());  // ... names no later tick's cancel
    std::optional<KickPairing::Kick> const later = k.Flush(60150);
    CHECK(later && later->by == 0);
}

DOJO_TEST(TottNazjarAKickIsHerCancelledCastsOwnSchoolLocked)
{
    // The PM's check: a school lock lasts seconds and outlasts its kick, so a cancel counts only when one of the
    // cancelled cast's own schools is locked at it. Masks as the core's SpellSchoolMask: 8 nature, 16 frost.
    CHECK(!CutByKick(0, 8));              // nothing locked: her shield's interrupt, an evade or a death
    CHECK(!CutByKick(16, 8));             // an earlier lock on another school, still running: no kick
    CHECK(!CutByKick(127u & ~8u, 8));     // every other school locked: still no kick
    CHECK(CutByKick(8, 8));               // its own school locked at the cancel: a kick
    CHECK(CutByKick(16 | 8, 8));          // its own among others
    CHECK(CutByKick(8, 16 | 8));          // one of a multi-school cast's schools, as IsSchoolLocked reads a mask
}

DOJO_TEST(TottNazjarHooksListenOnlyToAnOpenNazjarWatch)
{
    // The PM's condition: inert without a capture, in Ghur'sha's case, or outside its watch (the map and instance
    // come after, in DojoTottDiag.cpp's Hears).
    for (int mask = 0; mask < 8; ++mask)
        CHECK_EQ(Listens(mask & 1, mask & 2, mask & 4), mask == 7);
}

DOJO_TEST(TottNazjarHoldsOnlyInTheRulingsRerunUntilTheSecondShieldEnds)
{
    CHECK(!NazjarHolds(false, 0));
    CHECK(!NazjarHolds(false, 1));
    CHECK(NazjarHolds(true, 0));
    CHECK(NazjarHolds(true, 1));
    CHECK(!NazjarHolds(true, 2));
    CHECK(!NazjarHolds(true, 3));
}

DOJO_TEST(TottNazjarEndsAtTheWipeHerKillHerResetOrItsWatch)
{
    // C1: NazjarEndOf(her boss state DONE, her in her fight, wiped, ms). The wipe first (her evade follows it, in the
    // same tick when she evades in her own update); a kill only with DONE; her absence (the evade's despawn), a corpse
    // without DONE or her out of her fight is her reset; then the watch's end.
    CHECK(NazjarEndOf(false, false, true, 1000) == Ending::Wipe);
    CHECK(NazjarEndOf(false, true, true, 1000) == Ending::Wipe);
    CHECK(NazjarEndOf(true, false, true, 1000) == Ending::Wipe);
    CHECK(NazjarEndOf(true, false, false, 1000) == Ending::Killed);
    CHECK(NazjarEndOf(false, false, false, 1000) == Ending::Reset);
    CHECK(NazjarEndOf(false, false, false, NazjarWatchMs) == Ending::Reset);
    CHECK(NazjarEndOf(false, true, false, NazjarWatchMs) == Ending::Deadline);
    CHECK(NazjarEndOf(false, true, false, NazjarWatchMs - 1) == Ending::None);
    CHECK_EQ(std::string(EndingName(Ending::Wipe)), std::string("wipe"));
    static_assert(NazjarWatchMs == 420000, "the design's 420 s");
}
