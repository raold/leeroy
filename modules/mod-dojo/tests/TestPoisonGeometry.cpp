// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoPoisonGeometry.h"
#include "TestHarness.h"

using namespace Dojo::Poison;

DOJO_TEST(the_corridor_clear_is_bounded_on_both_axes)
{
    // The X bounds were once commented out by a trailing comment; each edge is pinned.
    CHECK(InCorridor(3141.f, -3237.f));
    CHECK(InCorridor(CorridorMinX, CorridorMinY) && InCorridor(CorridorMaxX, CorridorMaxY));
    CHECK(!InCorridor(CorridorMinX - 1.f, -3237.f));
    CHECK(!InCorridor(CorridorMaxX + 1.f, -3237.f));
    CHECK(!InCorridor(3141.f, CorridorMinY - 1.f));
    CHECK(!InCorridor(3141.f, CorridorMaxY + 1.f));
    CHECK(KillableAsTrash(16024, false, 3141.f, -3237.f));
    CHECK(!KillableAsTrash(16024, false, 3300.f, -3237.f));
    CHECK(!KillableAsTrash(16024, false, 2900.f, -3237.f));
}

DOJO_TEST(no_boss_is_ever_trash_even_inside_the_corridor)
{
    CHECK(!KillableAsTrash(Patchwerk, false, 3141.f, -3237.f));
    CHECK(!KillableAsTrash(Grobbulus, false, 3141.f, -3237.f));
    CHECK(!KillableAsTrash(Gluth, false, 3141.f, -3237.f));
    CHECK(!KillableAsTrash(LivingPoison, false, 3141.f, -3237.f));
    CHECK(!KillableAsTrash(99999, true, 3141.f, -3237.f));
    // Grobbulus and Gluth stand outside the corridor as well.
    CHECK(!InCorridor(3227.58f, -3378.3f));
    CHECK(!InCorridor(3293.f, -3142.f));
}

DOJO_TEST(a_slime_on_its_way_threatens_a_cast_it_reaches_before_the_cast_ends)
{
    // Lane 2: head (3154.3,-3125.7) to end (3144.8,-3158.4), 2.5 yd/s. A body halfway down it.
    auto const t = Threat(3149.5f, -3142.f, 3154.3f, -3125.7f, 3144.8f, -3158.4f, 2.5f, 10000, 5.f, 2000);
    CHECK(t.reaches);
    CHECK(t.yards < 1.f);
    CHECK(t.arrivalMs > 5000 && t.arrivalMs < 8000);
    // The same slime, 3 yd from the body when the cast starts, reaches it long before a 10 s cast ends.
    CHECK(Threat(3149.5f, -3142.f, 3149.5f, -3139.f, 3144.8f, -3158.4f, 2.5f, 10000, 5.f, 2000).reaches);
}

DOJO_TEST(a_slime_that_cannot_arrive_in_time_or_passes_wide_does_not_threaten)
{
    // Too far along for a 3 s cast.
    CHECK(!Threat(3149.5f, -3142.f, 3154.3f, -3125.7f, 3144.8f, -3158.4f, 2.5f, 3000, 5.f, 2000).reaches);
    // Passes 20 yd to the side.
    CHECK(!Threat(3170.f, -3142.f, 3154.3f, -3125.7f, 3144.8f, -3158.4f, 2.5f, 10000, 5.f, 2000).reaches);
    // Already past the spot: the closest point is the slime itself, behind the walk.
    CHECK(!Threat(3154.3f, -3110.f, 3154.3f, -3125.7f, 3144.8f, -3158.4f, 2.5f, 10000, 5.f, 2000).reaches);
}

DOJO_TEST(a_standing_slime_threatens_only_a_spot_within_the_blast)
{
    CHECK(Threat(3100.f, -3100.f, 3102.f, -3100.f, 3102.f, -3100.f, 2.5f, 10000, 5.f, 2000).reaches);
    CHECK(!Threat(3100.f, -3100.f, 3110.f, -3100.f, 3110.f, -3100.f, 2.5f, 10000, 5.f, 2000).reaches);
}
