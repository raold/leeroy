// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoSpellHits.h"
#include "TestHarness.h"

using namespace Dojo::SpellHits;

namespace
{
constexpr std::uint32_t DeathAndDecay = 71001, ShadowBolt = 71254, FelLightning = 66528, CloudPoison = 28241;
constexpr std::uint64_t AreaA = 0xF1000000000000A1ull, AreaB = 0xF1000000000000B2ull;
Caster const Deathwhisper{36855, 900, 1000, 0};

nlohmann::json Slot(nlohmann::json const& snapshot, std::size_t slot, std::uint32_t spell)
{
    for (auto const& row : snapshot["slots"])
        if (row["slot"] == slot && row["spell"] == spell)
            return row;
    return nullptr;
}

nlohmann::json Casts(nlohmann::json const& snapshot, std::uint32_t spell)
{
    for (auto const& row : snapshot["casts"])
        if (row["spell"] == spell)
            return row["casts"];
    return 0;
}
}

DOJO_TEST(the_watched_list_names_each_spell_at_every_difficulty_and_not_her_shadow_bolt)
{
    for (std::uint32_t spell : {71001u, 72108u, 72109u, 72110u, 66528u, 67029u, 67030u, 67031u, 28794u, 54099u,
                                28241u, 54363u})
        CHECK(IsWatched(spell));
    // Lady Deathwhisper's other damage (Shadow Bolt, all four difficulties), Grobbulus's cloud aura itself and 0.
    for (std::uint32_t spell : {71254u, 72008u, 72503u, 72504u, 28158u, 54362u, 0u})
        CHECK(!IsWatched(spell));
}

DOJO_TEST(a_member_slot_counts_watched_ticks_and_hits_apart_and_nothing_else)
{
    Counter counter;
    counter.Applied(3, DeathAndDecay, AreaA, Deathwhisper, 1000);
    counter.Tick(3, DeathAndDecay, AreaA);
    counter.Tick(3, DeathAndDecay, AreaA);
    counter.Hit(4, FelLightning);
    // The same caster's Shadow Bolt, as a hit and as a tick: never counted.
    counter.Hit(3, ShadowBolt);
    counter.Tick(3, ShadowBolt, 0);
    // Slot 0 is the owner and 11 a reserve: not members of the measured raid.
    counter.Hit(0, FelLightning);
    counter.Hit(11, FelLightning);
    auto const snapshot = counter.Snapshot(5000);
    CHECK_EQ(snapshot["clock_ms"], 5000u);
    CHECK_EQ(Slot(snapshot, 3, DeathAndDecay)["ticks"], 2u);
    CHECK_EQ(Slot(snapshot, 3, DeathAndDecay)["hits"], 0u);
    CHECK_EQ(Slot(snapshot, 4, FelLightning)["hits"], 1u);
    CHECK_EQ(Slot(snapshot, 4, FelLightning)["ticks"], 0u);
    CHECK(Slot(snapshot, 3, ShadowBolt).is_null());
    CHECK_EQ(snapshot["slots"].size(), 2u);
    CHECK_EQ(snapshot["unattributed_ticks"], 0u);
}

DOJO_TEST(an_area_counts_its_applications_bodies_at_landing_and_its_ticks)
{
    Counter counter;
    // The landing as this core runs it: slots 2 and 5 applied inside the cast, before its cast hook.
    counter.Applied(2, DeathAndDecay, AreaA, Deathwhisper, 1000);
    counter.Applied(5, DeathAndDecay, AreaA, Deathwhisper, 1000);
    counter.Casted(DeathAndDecay, true, AreaA, Deathwhisper, 1000);
    // Slot 7 walks in at the aura's next target update, 500 ms on: not under it at the landing. Slot 2 leaves and
    // comes back.
    counter.Applied(7, DeathAndDecay, AreaA, Deathwhisper, 1500);
    counter.Applied(2, DeathAndDecay, AreaA, Deathwhisper, 3000);
    for (int i = 0; i < 4; ++i) counter.Tick(2, DeathAndDecay, AreaA);
    counter.Tick(7, DeathAndDecay, AreaA);
    auto const snapshot = counter.Snapshot(9000);
    CHECK_EQ(snapshot["landings"].size(), 1u);
    auto const& landing = snapshot["landings"][0];
    CHECK_EQ(landing["spell"], DeathAndDecay);
    CHECK_EQ(landing["at_ms"], 1000u);
    CHECK_EQ(landing["cast"], true);
    CHECK_EQ(landing["applications"], 4u);
    CHECK_EQ(landing["bodies"], 3u);
    CHECK_EQ(landing["landed"], 2u);
    CHECK_EQ(landing["hits"], 5u);
    CHECK_EQ(landing["caster_entry"], 36855u);
    CHECK_EQ(landing["caster_health"], 900u);
    CHECK_EQ(landing["caster_max_health"], 1000u);
    CHECK_EQ(Casts(snapshot, DeathAndDecay), 1u);
    CHECK_EQ(Slot(snapshot, 2, DeathAndDecay)["ticks"], 4u);
}

DOJO_TEST(a_cast_seen_before_its_applications_still_counts_its_landing)
{
    Counter counter;
    // The other order, which the counter handles too: the cast hook first, the members under it applied within
    // LandingWindowMs after it; one more at the aura's target update 500 ms on, walking in.
    counter.Casted(DeathAndDecay, true, AreaA, Deathwhisper, 1000);
    counter.Applied(4, DeathAndDecay, AreaA, Deathwhisper, 1040);
    counter.Applied(8, DeathAndDecay, AreaA, Deathwhisper, 1250);
    counter.Applied(9, DeathAndDecay, AreaA, Deathwhisper, 1500);
    counter.Tick(4, DeathAndDecay, AreaA);
    auto const snapshot = counter.Snapshot(3000);
    CHECK_EQ(snapshot["landings"].size(), 1u);
    auto const& landing = snapshot["landings"][0];
    CHECK_EQ(landing["at_ms"], 1000u);
    CHECK_EQ(landing["cast"], true);
    CHECK_EQ(landing["landed"], 2u);
    CHECK_EQ(landing["bodies"], 3u);
    CHECK_EQ(landing["hits"], 1u);
    CHECK_EQ(snapshot["unjoined_casts"], 0u);
}

DOJO_TEST(a_landing_on_nobody_is_still_a_cast_with_no_bodies)
{
    Counter counter;
    counter.Casted(DeathAndDecay, true, AreaA, Deathwhisper, 2000);
    auto const snapshot = counter.Snapshot(2000);
    CHECK_EQ(snapshot["landings"].size(), 1u);
    CHECK_EQ(snapshot["landings"][0]["cast"], true);
    CHECK_EQ(snapshot["landings"][0]["bodies"], 0u);
    CHECK_EQ(snapshot["landings"][0]["landed"], 0u);
    CHECK_EQ(snapshot["landings"][0]["hits"], 0u);
}

DOJO_TEST(each_cast_keeps_the_caster_as_it_was_at_its_landing)
{
    Counter counter;
    Caster const late{36855, 400, 1000, 0};
    counter.Casted(DeathAndDecay, true, AreaA, Deathwhisper, 1000);
    counter.Applied(1, DeathAndDecay, AreaA, late, 1500);   // a later application does not rewrite the landing
    counter.Casted(DeathAndDecay, true, AreaB, late, 30000);
    auto const snapshot = counter.Snapshot(31000);
    CHECK_EQ(snapshot["landings"].size(), 2u);
    CHECK_EQ(snapshot["landings"][0]["caster_health"], 900u);
    CHECK_EQ(snapshot["landings"][1]["caster_health"], 400u);
    CHECK_EQ(snapshot["landings"][0]["seq"], 1u);
    CHECK_EQ(snapshot["landings"][1]["seq"], 2u);
    CHECK_EQ(Casts(snapshot, DeathAndDecay), 2u);
}

DOJO_TEST(a_cast_whose_area_cannot_be_told_apart_is_counted_but_flagged)
{
    Counter counter;
    counter.Casted(DeathAndDecay, true, AreaA, Deathwhisper, 1000);
    // A second cast while the first area still stands names the same area (the core's first match): its own area
    // is unknown, and a cast with no area at all is too.
    counter.Casted(DeathAndDecay, true, AreaA, Deathwhisper, 4000);
    counter.Casted(DeathAndDecay, true, 0, Deathwhisper, 6000);
    auto const snapshot = counter.Snapshot(7000);
    CHECK_EQ(Casts(snapshot, DeathAndDecay), 3u);
    CHECK_EQ(snapshot["landings"].size(), 3u);
    CHECK_EQ(snapshot["unjoined_casts"], 2u);
}

DOJO_TEST(a_tick_from_an_unknown_area_counts_on_the_slot_and_as_unattributed)
{
    Counter counter;
    counter.Tick(6, DeathAndDecay, AreaB);
    counter.Tick(6, DeathAndDecay, 0);
    auto const snapshot = counter.Snapshot(1000);
    CHECK_EQ(Slot(snapshot, 6, DeathAndDecay)["ticks"], 2u);
    CHECK_EQ(snapshot["unattributed_ticks"], 2u);
    CHECK(snapshot["landings"].empty());
}

DOJO_TEST(a_direct_spell_counts_casts_but_keeps_no_landing)
{
    Counter counter;
    counter.Casted(CloudPoison, false, 0, Caster{16363, 1, 1, 0}, 1000);
    counter.Casted(CloudPoison, false, 0, Caster{16363, 1, 1, 0}, 2000);
    counter.Casted(ShadowBolt, false, 0, Deathwhisper, 2000);
    auto const snapshot = counter.Snapshot(2000);
    CHECK_EQ(Casts(snapshot, CloudPoison), 2u);
    CHECK_EQ(Casts(snapshot, ShadowBolt), 0);
    CHECK(snapshot["landings"].empty());
    CHECK_EQ(snapshot["unjoined_casts"], 0u);
}

DOJO_TEST(the_landings_are_bounded_and_say_how_many_they_dropped)
{
    Counter counter;
    for (std::uint64_t i = 1; i <= MaxLandings + 3; ++i)
        counter.Casted(DeathAndDecay, true, AreaA + i, Deathwhisper, std::uint32_t(i * 1000));
    // A tick from a dropped landing can no longer be placed.
    counter.Tick(1, DeathAndDecay, AreaA + 1);
    counter.Tick(1, DeathAndDecay, AreaA + MaxLandings + 3);
    auto const snapshot = counter.Snapshot(0);
    CHECK_EQ(snapshot["landings"].size(), MaxLandings);
    CHECK_EQ(snapshot["landings_dropped"], 3u);
    CHECK_EQ(snapshot["landings"][0]["seq"], 4u);
    CHECK_EQ(snapshot["landings"][MaxLandings - 1]["hits"], 1u);
    CHECK_EQ(snapshot["unattributed_ticks"], 1u);
    CHECK_EQ(Casts(snapshot, DeathAndDecay), MaxLandings + 3);
}

DOJO_TEST(a_reset_starts_a_new_run_from_nothing)
{
    Counter counter;
    counter.Applied(2, DeathAndDecay, AreaA, Deathwhisper, 1000);
    counter.Casted(DeathAndDecay, true, AreaA, Deathwhisper, 1000);
    counter.Tick(2, DeathAndDecay, AreaA);
    counter.Tick(2, DeathAndDecay, AreaB);
    counter.Reset();
    counter.Casted(DeathAndDecay, true, AreaB, Deathwhisper, 500);
    auto const snapshot = counter.Snapshot(500);
    CHECK(snapshot["slots"].empty());
    CHECK_EQ(snapshot["landings"].size(), 1u);
    CHECK_EQ(snapshot["landings"][0]["seq"], 1u);
    CHECK_EQ(snapshot["unattributed_ticks"], 0u);
    CHECK_EQ(Casts(snapshot, DeathAndDecay), 1u);
}

DOJO_TEST(boss_rows_are_one_per_creature_per_instance_and_at_most_four)
{
    BossRows rows;
    // Two ICC copies can give her the same guid: the new instance's row is not the old one's.
    CHECK(rows.Take(1, 77));
    CHECK(rows.Take(2, 77));
    CHECK(!rows.Take(1, 77));   // the same creature seen by a second member
    CHECK(!rows.Full());
    CHECK(rows.Take(2, 88));
    CHECK(rows.Take(3, 77));
    CHECK(rows.Full());
    CHECK(!rows.Take(4, 77));   // the cap
}
