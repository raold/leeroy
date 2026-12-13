// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoPoisonGeometry.h"
#include "TestHarness.h"

// The clouds case summons the real creatures and reads the real auras by these entries.
static_assert(Dojo::Poison::Cloud == 16363u && Dojo::Poison::CloudAura == 28158u && Dojo::Poison::CloudPoison == 28241u
    && Dojo::Poison::TrainingDummy == 31146u);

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

DOJO_TEST(a_ten_second_rez_is_unsafe_when_a_slime_arrives_six_seconds_in)
{
    // A body 15 yd down lane 2's walk from a slime at its head: it arrives 6 s into a 10 s rez.
    float const length = std::hypot(3144.8f - 3154.3f, -3158.4f + 3125.7f);
    float const px = 3154.3f + (3144.8f - 3154.3f) * 15.f / length, py = -3125.7f + (-3158.4f + 3125.7f) * 15.f / length;
    auto const ten = Threat(px, py, 3154.3f, -3125.7f, 3144.8f, -3158.4f, 2.5f, 10000, 5.f, 2000);
    CHECK(ten.arrivalMs >= 5900 && ten.arrivalMs <= 6100);
    CHECK(ten.reaches);
    // Judged with the cast time a prepare hook reads from the spell itself (0: not computed yet), only the 2 s grace
    // counts and the same slime is missed.
    CHECK(!Threat(px, py, 3154.3f, -3125.7f, 3144.8f, -3158.4f, 2.5f, 0, 5.f, 2000).reaches);
}

// poison.py's finished_in_window runs the same cases (test_finish_snapshot_rule_matches_the_native_one).
DOJO_TEST(a_member_finishes_a_crossing_only_within_the_window_after_the_leader)
{
    static_assert(CrossWindowMs == 45000u);
    CHECK(FinishedInWindow(40000, 40000));         // with the leader
    CHECK(FinishedInWindow(10000, 40000));         // ahead of him
    CHECK(FinishedInWindow(85000, 40000));         // the window's last moment
    CHECK(!FinishedInWindow(85001, 40000));        // a moment late
    CHECK(!FinishedInWindow(-1, 40000));           // never reached the lanes' end
    CHECK(FinishedInWindow(0, 0));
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

DOJO_TEST(a_cloud_exposure_counts_from_its_poison_to_the_first_step_out)
{
    // The cloud appears under the member; its poison starts a second later; the member leaves 600 ms after that.
    CloudExposure e;
    CHECK(!CloudSample(e, false, true, false, false, 100)); // no poison yet: nothing counts
    CHECK(!e.started && e.insideMs == 0);
    for (int i = 0; i < 6; ++i)
        CHECK(!CloudSample(e, true, true, false, false, 100));
    CHECK(e.started && !e.left && e.insideMs == 600 && e.leaveMs == 600);
    CHECK(CloudSample(e, true, false, true, false, 100)); // it steps out: the answer is 600 ms
    CHECK(e.left && e.leaveMs == 600);
    // Walking back in counts as time inside, never as a second answer.
    CHECK(!CloudSample(e, true, true, false, false, 100));
    CHECK(!CloudSample(e, true, false, true, false, 100));
    CHECK(e.insideMs == 700 && e.leaveMs == 600 && e.entries == 1 && e.startedInside);
    CHECK(CloudEnd(e, CloudClose::Expired) == CloudOutcome::Answered);
    CHECK(!CloudSample(e, true, true, false, false, 100));
    CHECK(e.insideMs == 700);
}

DOJO_TEST(a_member_already_out_is_clear_and_one_that_never_leaves_stays)
{
    CloudExposure out;
    CHECK(CloudSample(out, true, false, false, false, 100));
    CHECK(out.left && out.leaveMs == 0 && out.insideMs == 0 && !out.startedInside);
    // Out at the start, then it walks in: time inside and an entry, never an answer of its own.
    CHECK(!CloudSample(out, true, true, true, false, 100));
    CHECK(!CloudSample(out, true, false, false, false, 100));
    CHECK(out.insideMs == 100 && out.entries == 1 && out.leaveMs == 0);
    CHECK(CloudEnd(out, CloudClose::Expired) == CloudOutcome::Clear); // no answer of 0 for the judge's quantiles
    CloudExposure stuck;
    for (int i = 0; i < 70; ++i)
        CloudSample(stuck, true, true, false, false, 100);
    CHECK(stuck.started && !stuck.left && stuck.leaveMs == 7000 && stuck.insideMs == 7000 && stuck.entries == 0);
    CHECK(CloudEnd(stuck, CloudClose::Expired) == CloudOutcome::Stayed);
}

DOJO_TEST(the_first_movement_is_timed_apart_from_the_exit)
{
    // Still for 400 ms, moving from the 5th tick, out of the reach after 900 ms: a reaction of 400, an exit of 900.
    CloudExposure e;
    for (int i = 0; i < 4; ++i)
        CHECK(!CloudSample(e, true, true, false, false, 100));
    for (int i = 0; i < 5; ++i)
        CHECK(!CloudSample(e, true, true, true, false, 100));
    CHECK(CloudSample(e, true, false, true, false, 100));
    CHECK(e.moveMs == 400 && e.leaveMs == 900 && e.moved && !e.movingAtStart);
    CHECK(CloudMoveOf(e) == CloudMove::Moved);
    // Moving when the poison began: no reaction to time. Never moving: Still.
    CloudExposure walking;
    CloudSample(walking, true, true, false, true, 100);
    CHECK(walking.movingAtStart && CloudMoveOf(walking) == CloudMove::Moving);
    CloudExposure still;
    for (int i = 0; i < 70; ++i)
        CloudSample(still, true, true, false, false, 100);
    CHECK(still.moveMs == 7000 && CloudMoveOf(still) == CloudMove::Still);
    // The poison not yet on counts nothing.
    CloudExposure early;
    CHECK(!CloudSample(early, false, true, true, true, 100));
    CHECK(!early.started && early.moveMs == 0 && !early.moved);
}

DOJO_TEST(only_a_move_out_of_the_cloud_is_a_reaction)
{
    // Reach 2.5 yd, the member 0.4 yd from the centre. At 300 ms it chases the dummy: a new spline to a point inside
    // the reach, closing in. At 1200 ms the hazard exit: a new spline to a point outside. Out of the reach at 1600 ms.
    float const reach = 2.5f, start = 0.4f;
    CHECK(!MovesOut(start, 0.3f, true, 1.0f, reach));    // the chase: inside, closer
    CHECK(!MovesOut(start, 0.8f, false, 0.f, reach));    // drifting 0.4 yd farther: under MoveYards
    CHECK(MovesOut(start, 0.4f, true, 4.0f, reach));     // a new spline that ends outside
    CHECK(MovesOut(start, 1.0f, false, 0.f, reach));     // 0.6 yd farther from the centre
    CHECK(MovingOut(true, 3.0f, reach) && !MovingOut(true, 1.0f, reach) && !MovingOut(false, 3.0f, reach));
    CloudExposure e;
    std::uint32_t ms = 0;
    while (ms < 1600)
    {
        bool const chasing = ms >= 300 && ms < 1200;
        bool const out = ms >= 1200;
        bool const moved = out ? MovesOut(start, 0.4f, true, 4.0f, reach)
                               : MovesOut(start, chasing ? 0.3f : start, chasing, 1.0f, reach);
        CHECK(!CloudSample(e, true, true, moved, false, 100));
        ms += 100;
    }
    CHECK(CloudSample(e, true, false, true, false, 100));
    CHECK(e.moveMs == 1200 && e.leaveMs == 1600); // the reaction is the move out, not the chase at 300 ms
}

DOJO_TEST(time_inside_is_judged_over_the_exposures_begun_inside)
{
    CloudExposure clear;
    CloudSample(clear, true, false, false, false, 100);
    CloudSample(clear, true, true, false, false, 100); // it walks in later: time inside, but not a judged exposure
    CHECK(clear.insideMs == 100);
    CHECK(!CloudJudged(clear, CloudEnd(clear, CloudClose::Expired)));
    CloudExposure lost;
    CloudSample(lost, true, true, false, false, 100);
    CHECK(!CloudJudged(lost, CloudEnd(lost, CloudClose::CloudGone)));
    CloudExposure stayed;
    CloudSample(stayed, true, true, false, false, 100);
    CHECK(CloudJudged(stayed, CloudEnd(stayed, CloudClose::Expired)));
    CloudExposure never;
    CHECK(!CloudJudged(never, CloudEnd(never, CloudClose::Expired)));
}

DOJO_TEST(how_a_cloud_exposure_closes_sets_its_outcome)
{
    auto inside = [] {
        CloudExposure e;
        CloudSample(e, true, true, false, false, 100);
        return e;
    };
    CloudExposure a = inside();
    CHECK(CloudEnd(a, CloudClose::CloudGone) == CloudOutcome::Lost);   // the cloud died early: no verdict
    CloudExposure b = inside();
    CHECK(CloudEnd(b, CloudClose::MemberDied) == CloudOutcome::Died);
    CloudExposure c = inside();
    CHECK(CloudEnd(c, CloudClose::Expired) == CloudOutcome::Stayed);
    CloudExposure never;
    CHECK(CloudEnd(never, CloudClose::Expired) == CloudOutcome::Unstarted);
    CloudExposure clear;
    CloudSample(clear, true, false, false, false, 100);
    CHECK(CloudEnd(clear, CloudClose::MemberDied) == CloudOutcome::Clear);
    CloudExposure answered = inside();
    CloudSample(answered, true, false, true, false, 100);
    CHECK(CloudEnd(answered, CloudClose::MemberDied) == CloudOutcome::Answered); // it had left before it died
}
