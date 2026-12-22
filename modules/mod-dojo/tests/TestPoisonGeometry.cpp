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

DOJO_TEST(the_follow_walk_stays_beyond_the_hazard_scan_of_every_lane)
{
    // A slime in a member's snapshot walks, and the follow hold stands down for any walking zone (HazardJob's
    // FollowWaits), so the walk keeps the scan (70 yards) and the formation behind him clear of every lane.
    static_assert(WalkClearYards >= 80.f && WalkLegs == 8);
    for (WalkPoint const& point : WalkPoints)
        for (std::size_t lane = 0; lane < LaneHeads.size(); ++lane)
            CHECK(LaneYards(point.x, point.y, LaneHeads[lane], LaneEnds[lane]) >= WalkClearYards);
    // The rule measures to the lane's walk, not only its ends.
    CHECK(LaneYards(3149.55f, -3142.05f, LaneHeads[1], LaneEnds[1]) < 0.1f);
    CHECK(std::fabs(LaneYards(3158.8f, -3174.2f, LaneHeads[2], LaneEnds[2]) - 10.f) < 0.01f);
}

DOJO_TEST(the_party_starts_in_a_row_on_the_floor_west_of_the_trench_and_he_stands_across_it)
{
    // One row 1.5 yards apart on the hall's floor, west of the trench (its edge runs near y -3156 there), from which
    // the core's clamp toward him stops on the trench's ledge; he stands on the floor east of it, within 45 yards in a
    // straight line of every start, while the walk round through the trench's south end is about 120 yards.
    for (std::size_t i = 0; i < LedgeStarts.size(); ++i)
    {
        CHECK(LedgeStarts[i].y == LedgeStarts[0].y);
        CHECK(LedgeStarts[i].y > -3155.f);
        if (i)
            CHECK(std::fabs(LedgeStarts[i].x - LedgeStarts[i - 1].x - 1.5f) < 0.01f);
        CHECK(std::hypot(LedgeOwner.x - LedgeStarts[i].x, LedgeOwner.y - LedgeStarts[i].y) < 45.f);
    }
    CHECK(LedgeOwner.y < -3177.f);
    // He stands there at least 10 s before he walks (the ruling for the reworked case).
    static_assert(LeadStandMs >= 10000);
    // His stop: the hazard job's scan (70 yards) holds no slime there, so the party ends out of every lane's reach.
    for (std::size_t lane = 0; lane < LaneHeads.size(); ++lane)
        CHECK(LaneYards(LedgeStop.x, LedgeStop.y, LaneHeads[lane], LaneEnds[lane]) >= 70.f);
}

// The clamps the dojo's navmesh gives for LedgeStarts toward LedgeOwner (a raycast as the core's, 2026-12-20).
static constexpr std::array<WalkPoint, 9> LedgeClamps{{{3113.30f, -3162.31f, 293.71f}, {3114.30f, -3162.09f, 293.71f},
    {3115.31f, -3161.89f, 293.71f}, {3116.35f, -3161.70f, 293.71f}, {3117.39f, -3161.50f, 293.71f},
    {3118.46f, -3161.30f, 293.71f}, {3119.54f, -3161.10f, 293.71f}, {3120.64f, -3160.89f, 293.71f},
    {3121.75f, -3160.68f, 293.71f}}};

DOJO_TEST(a_clamp_is_kept_only_in_reach_of_a_lane_and_off_every_walk)
{
    // 9.5 to 18 yards from lane 1's walk, so its slimes engage the filter's moving leg (20 yards) and none blows up
    // on a member (1.5 yards; the blast is 5).
    for (WalkPoint const& c : LedgeClamps)
        CHECK(LedgeClampOk(c.x, c.y));
    CHECK(!LedgeClampOk(3112.f, -3175.f));   // no lane within 20 yards: no moving leg, no hold to measure
    CHECK(!LedgeClampOk(3126.f, -3157.f));   // 4.3 yards from lane 1's end
    CHECK(!LedgeClampOk(3146.f, -3162.f));   // 3.8 yards from lane 2's end
    // Past lane 1's end along its walk: 7.2 yards is kept, 6.8 is not.
    float const ux = (LaneEnds[0].x - LaneHeads[0].x) / 37.74f, uy = (LaneEnds[0].y - LaneHeads[0].y) / 37.74f;
    CHECK(LedgeClampOk(LaneEnds[0].x + 7.2f * ux, LaneEnds[0].y + 7.2f * uy));
    CHECK(!LedgeClampOk(LaneEnds[0].x + 6.8f * ux, LaneEnds[0].y + 6.8f * uy));
}

// A point `along` yards down lane `lane`'s walk from its head, `off` yards to its right.
static WalkPoint OnLane(std::size_t lane, float along, float off = 0.f)
{
    float const length = LaneLength(lane);
    float const ux = (LaneEnds[lane].x - LaneHeads[lane].x) / length;
    float const uy = (LaneEnds[lane].y - LaneHeads[lane].y) / length;
    return {LaneHeads[lane].x + ux * along - uy * off, LaneHeads[lane].y + uy * along + ux * off, 0.f};
}

DOJO_TEST(a_point_is_read_as_yards_down_a_lane_s_walk_and_yards_off_it)
{
    CHECK(std::fabs(LaneLength(0) - 37.74f) < 0.05f);
    LaneSpot const head = LaneAt(LaneHeads[0].x, LaneHeads[0].y, 0);
    CHECK(std::fabs(head.along) < 0.01f && head.off < 0.01f);
    LaneSpot const end = LaneAt(LaneEnds[0].x, LaneEnds[0].y, 0);
    CHECK(std::fabs(end.along - LaneLength(0)) < 0.01f && end.off < 0.01f);
    WalkPoint const aside = OnLane(0, 12.f, 4.f);
    LaneSpot const spot = LaneAt(aside.x, aside.y, 0);
    CHECK(std::fabs(spot.along - 12.f) < 0.01f && std::fabs(spot.off - 4.f) < 0.01f);
    WalkPoint const other = OnLane(0, 12.f, -4.f);
    CHECK(std::fabs(LaneAt(other.x, other.y, 0).off - 4.f) < 0.01f);     // either side
    WalkPoint const behind = OnLane(0, -5.f);
    CHECK(std::fabs(LaneAt(behind.x, behind.y, 0).along + 5.f) < 0.01f); // before its head, unclamped
}

DOJO_TEST(a_slime_s_lane_is_the_walk_it_stands_on)
{
    for (std::size_t lane = 0; lane < LaneHeads.size(); ++lane)
    {
        for (float along : {0.f, 10.f, LaneLength(lane)})
        {
            WalkPoint const at = OnLane(lane, along, 2.5f);
            CHECK(SlimeLane(at.x, at.y) == int(lane));
        }
        WalkPoint const off = OnLane(lane, 10.f, SlimeLaneOffYards + 0.5f);
        CHECK(SlimeLane(off.x, off.y) == -1);
        WalkPoint const past = OnLane(lane, LaneLength(lane) + SlimeLaneOffYards + 0.5f);
        CHECK(SlimeLane(past.x, past.y) == -1);
    }
    for (WalkPoint const& c : LedgeClamps)
        CHECK(SlimeLane(c.x, c.y) == -1);
}

DOJO_TEST(the_lead_is_set_down_once_a_slime_walks_lane_1_into_the_clamps_reach)
{
    // A fresh instance's spawner sends its first slimes 5 s after it loads and they walk 2.5 yards a second, so a lead
    // begun after the setup's 3 s met no slime near the clamps (2026-12-20: 21 to 25 yards). The party is set down
    // while a slime walks lane 1 between LedgeSlimeFromYards and LedgeSlimeToYards from its head.
    static_assert(LedgeSlimeFromYards < LedgeSlimeToYards);
    auto const reached = [](float along)
    {
        WalkPoint const slime = OnLane(0, along);
        std::size_t count = 0;
        for (WalkPoint const& c : LedgeClamps)
            count += std::hypot(slime.x - c.x, slime.y - c.y) <= LedgeLaneReachYards ? 1 : 0;
        return count;
    };
    // From the window's start it is within the moving leg's 20 yards of at least 7 of the 9 clamps, by its end of every
    // one, and it still has a second and a half of its walk left there.
    CHECK(reached(LedgeSlimeFromYards) >= 7);
    CHECK(reached(LedgeSlimeToYards) == LedgeClamps.size());
    CHECK((LaneLength(0) - LedgeSlimeToYards) / 2.5f >= 1.5f);
    float const middle = (LedgeSlimeFromYards + LedgeSlimeToYards) / 2.f;
    for (float along : {LedgeSlimeFromYards + 0.05f, middle, LedgeSlimeToYards - 0.05f})
    {
        WalkPoint const due = OnLane(0, along, 2.f);
        CHECK(LedgeSlimeDue(due.x, due.y));
    }
    WalkPoint const early = OnLane(0, LedgeSlimeFromYards - 0.5f), late = OnLane(0, LedgeSlimeToYards + 0.5f),
        aside = OnLane(0, LedgeSlimeFromYards + 1.f, SlimeLaneOffYards + 0.5f);
    CHECK(!LedgeSlimeDue(early.x, early.y) && !LedgeSlimeDue(late.x, late.y) && !LedgeSlimeDue(aside.x, aside.y));
    // Only lane 1's slimes: the same stretch of lane 2 is out of every clamp's reach.
    WalkPoint const lane2 = OnLane(1, middle);
    CHECK(!LedgeSlimeDue(lane2.x, lane2.y));
}

DOJO_TEST(a_hold_runs_from_its_first_still_tick_and_any_move_or_busy_tick_ends_it)
{
    CHECK(LeadHeld(false, true, 0));
    CHECK(!LeadHeld(true, true, 0));                   // moving
    CHECK(!LeadHeld(false, false, 0));                 // at its formation spot: nothing to follow
    CHECK(!LeadHeld(false, true, BusyCasting));        // a cast keeps it, not the filter
    LeadHold hold;
    CHECK(LeadSample(hold, true, 100));                // begins
    CHECK(!LeadSample(hold, true, 120));
    CHECK(hold.runMs == 220 && hold.maxMs == 220);
    CHECK(!LeadSample(hold, false, 100));              // a move ends it
    CHECK(hold.runMs == 0 && hold.maxMs == 220);
    CHECK(LeadSample(hold, true, 100));                // a new hold
    for (int i = 0; i < 30; ++i)
        LeadSample(hold, true, 100);
    CHECK(hold.runMs == 3100 && hold.maxMs == 3100 && hold.maxMs > LeadHoldLimitMs);
    LeadSample(hold, false, 100);
    LeadSample(hold, true, 50);
    CHECK(hold.runMs == 50 && hold.maxMs == 3100);     // the longest stays
}

DOJO_TEST(a_member_is_near_him_from_its_first_tick_within_ten_yards_after_his_stop)
{
    std::int32_t nearMs = -1;
    LeadNear(nearMs, 0, 25.f);
    LeadNear(nearMs, 4000, 10.5f);
    CHECK(nearMs == -1);
    LeadNear(nearMs, 6200, 9.9f);
    CHECK(nearMs == 6200);
    LeadNear(nearMs, 9000, 3.f);                       // the first time stays
    CHECK(nearMs == 6200);
    std::int32_t already = -1;
    LeadNear(already, 0, LeadNearYards);               // with him when he stops
    CHECK(already == 0 && std::uint32_t(already) <= LeadNearWithinMs);
}

DOJO_TEST(the_walk_goes_out_to_the_last_point_and_back_in_legs_of_about_fifteen_yards)
{
    std::array<std::size_t, WalkLegs> targets{};
    for (std::uint32_t leg = 0; leg < WalkLegs; ++leg)
        targets[leg] = WalkTarget(leg);
    CHECK((targets == std::array<std::size_t, WalkLegs>{1, 2, 3, 4, 3, 2, 1, 0}));
    CHECK(WalkTarget(WalkLegs) == 1);
    std::size_t from = 0;
    for (std::uint32_t leg = 0; leg < WalkLegs; ++leg)
    {
        WalkPoint const& a = WalkPoints[from];
        WalkPoint const& b = WalkPoints[WalkTarget(leg)];
        float const yards = std::hypot(b.x - a.x, b.y - a.y);
        CHECK(yards > 12.f && yards < 18.f);
        from = WalkTarget(leg);
    }
    CHECK(from == 0);
}

namespace
{
// One world tick of the follow case: whether it sees the member move, stock follow's own test (its spot beyond the
// stop), what keeps it busy and the cast or channel under way.
FollowTick Tick(bool moved, bool away, std::uint8_t busy = 0, std::uint32_t spell = 0)
{
    return FollowTick{moved, away, busy, spell};
}
}

DOJO_TEST(a_follow_start_is_timed_from_his_first_step_to_the_member_s_first_move)
{
    // At rest when he sets out; still for three ticks; its follow spline appears on the fourth: 400 ms.
    CHECK(FollowAtRest(false, 0.f));
    FollowLeg leg = FollowBegin(true);
    for (int i = 0; i < 3; ++i)
        FollowSample(leg, Tick(false, true), 100);
    CHECK(leg.open && !leg.moved && leg.moveMs == 300);
    FollowSample(leg, Tick(true, true), 100);
    CHECK(leg.moved && leg.moveMs == 400);
    FollowSample(leg, Tick(false, false), 100); // later ticks change nothing
    CHECK(leg.moved && leg.moveMs == 400);
    CHECK(FollowEnd(leg, false) == FollowMove::Moved && !leg.open);
    FollowSample(leg, Tick(true, true), 100);
    CHECK(leg.moveMs == 400);
    // Never moved before the next leg with its spot still beyond the stop: Still; died during it: Lost, whatever it
    // did.
    FollowLeg still = FollowBegin(true);
    for (int i = 0; i < 80; ++i)
        FollowSample(still, Tick(false, true), 100);
    CHECK(still.moveMs == 8000 && FollowEnd(still, false) == FollowMove::Still);
    FollowLeg died = FollowBegin(true);
    FollowSample(died, Tick(true, true), 100);
    CHECK(FollowEnd(died, true) == FollowMove::Lost);
}

DOJO_TEST(a_start_is_timed_from_the_member_s_own_fall_behind_on_a_straight_leg)
{
    // His set-out at 0; the member's spot passes the stop at 450 ms (stock follow's own test turns true), and its
    // follow spline appears at 600: 600 from his set-out, 150 from its own fall-behind.
    FollowLeg leg = FollowBegin(true);
    CHECK(leg.fallMs == -1 && FollowOwnMs(leg) == -1);
    for (std::uint32_t t = 50; t <= 600; t += 50)
        FollowSample(leg, Tick(t == 600, t >= 450), 50);
    CHECK(leg.moved && leg.moveMs == 600 && leg.fallMs == 450 && FollowOwnMs(leg) == 150);
    CHECK(FollowEnd(leg, false) == FollowMove::Moved);
    // Already beyond the stop when he set out (it stood off its spot): its fall-behind is the set-out, and its gate
    // armed in the last leg (FollowCarried's case below).
    FollowLeg off = FollowBegin(true, true);
    FollowSample(off, Tick(false, true), 50);
    FollowSample(off, Tick(true, true), 50);
    CHECK(off.fallMs == 0 && FollowOwnMs(off) == 100 && off.carried);
    // A move on the very tick that sees it fall behind: 0 from its fall-behind (one world tick of resolution).
    FollowLeg same = FollowBegin(true);
    FollowSample(same, Tick(false, false), 50);
    FollowSample(same, Tick(true, true), 50);
    CHECK(same.fallMs == 100 && FollowOwnMs(same) == 0);
    // A move with its spot never beyond the stop: not a follow start, so nothing to time it from.
    FollowLeg early = FollowBegin(true);
    FollowSample(early, Tick(true, false), 50);
    CHECK(early.moved && early.fallMs == -1 && FollowOwnMs(early) == -1);
    CHECK(FollowEnd(early, false) == FollowMove::Moved);
}

DOJO_TEST(the_turnaround_re_arms_and_is_timed_from_the_last_fall_behind)
{
    // Leg 5: his facing reverses, so a healer's spot jumps to his far side (beyond the stop from his set-out), walks
    // back through the member (inside from 1200 ms) and out again (from 2050). The humanizer's gate resets on arriving
    // and draws again: the start is timed from the last fall-behind. A conjure begun in the first hold and ended
    // before the second is not a cast begun in the hold that timed the start.
    FollowLeg leg = FollowBegin(true, true);
    CHECK(leg.fallMs == 0);
    for (std::uint32_t t = 50; t <= 2300; t += 50)
    {
        bool const away = t < 1200 || t >= 2050;
        std::uint32_t const spell = t >= 500 && t < 1000 ? 6201u : 0u;
        FollowSample(leg, Tick(t == 2300, away, spell ? BusyCasting : std::uint8_t(0), spell), 50);
    }
    CHECK(leg.moved && leg.moveMs == 2300 && leg.fallMs == 2050 && FollowOwnMs(leg) == 250);
    // The conjure belonged to the first hold: the last one is neither busy nor holds a cast. Away at his set-out, but
    // its spot came back inside this leg, so its gate re-armed here: not carried over.
    CHECK(leg.castCount == 0 && leg.busyFall == 0 && leg.busyHold == 0 && leg.busyLastMs == -1 && !leg.carried);
    CHECK(FollowEnd(leg, false) == FollowMove::Moved);
}

DOJO_TEST(a_spot_that_comes_back_inside_the_stop_and_stays_is_arrived_not_still)
{
    // Out at 430, back inside from 1300 to the leg's close, no move: its spot came to it. Arrived, and not timed.
    FollowLeg arrived = FollowBegin(true);
    for (std::uint32_t t = 10; t <= 10000; t += 10)
        FollowSample(arrived, Tick(false, t >= 430 && t < 1300), 10);
    CHECK(arrived.fallMs == -1 && !arrived.away);  // its spot came back: no fall-behind stands
    CHECK(FollowEnd(arrived, false) == FollowMove::Arrived);
    // Never beyond the stop and never moved: nothing to follow, also Arrived.
    FollowLeg never = FollowBegin(true);
    for (int i = 0; i < 100; ++i)
        FollowSample(never, Tick(false, false), 100);
    CHECK(never.fallMs == -1 && FollowEnd(never, false) == FollowMove::Arrived);
    // Back inside but out again before the close: it was left behind, Still, timed to the close from 2050.
    FollowLeg left = FollowBegin(true);
    for (std::uint32_t t = 50; t <= 10000; t += 50)
        FollowSample(left, Tick(false, (t >= 430 && t < 1300) || t >= 2050), 50);
    CHECK(left.fallMs == 2050 && left.moveMs == 10000 && FollowOwnMs(left) == 7950);
    CHECK(FollowEnd(left, false) == FollowMove::Still);
}

DOJO_TEST(a_start_records_what_kept_the_member_busy_and_the_casts_begun_in_its_hold)
{
    // The kinds are bits: any of them makes a start busy.
    CHECK(FollowBusy(false, false, false, false) == 0);
    CHECK(FollowBusy(true, false, false, false) == BusySeated);
    CHECK(FollowBusy(false, true, false, false) == BusyDrinking);
    CHECK(FollowBusy(false, false, true, false) == BusyCasting);
    CHECK(FollowBusy(false, false, false, true) == BusyChannelling);
    CHECK(FollowBusy(true, true, false, false) == (BusySeated | BusyDrinking));
    // What a world tick can see: a busy member is busy on the ticks before its first move and free on the tick that
    // sees it (moving clears a seat, and a cast-time spell is never cast while moving). The tank drinks across his
    // set-out (seated, drinking) until 2000, casts a blessing from 2200 to 2350, and moves at 2400: busy at its
    // fall-behind (450) and in its hold, the kinds seen there gathered, its last busy tick 2350.
    FollowLeg tank = FollowBegin(true, false, FollowBusy(true, true, false, false));
    for (std::uint32_t t = 50; t <= 2400; t += 50)
    {
        std::uint8_t const busy = t < 2000 ? FollowBusy(true, true, false, false)
            : t >= 2200 && t < 2400 ? FollowBusy(false, false, true, false) : std::uint8_t(0);
        FollowSample(tank, Tick(t == 2400, t >= 450, busy, t >= 2200 && t < 2400 ? 48932u : 0u), 50);
    }
    CHECK(tank.fallMs == 450 && tank.busyFall == (BusySeated | BusyDrinking));
    CHECK(tank.busyHold == (BusySeated | BusyDrinking | BusyCasting) && tank.busyLastMs == 2350);
    CHECK(tank.castCount == 1 && tank.casts[0].spell == 48932u && tank.casts[0].atMs == 2200);
    // Free at its fall-behind, busy in its hold and free again well before its move: still a busy start.
    FollowLeg mage = FollowBegin(true);
    for (std::uint32_t t = 50; t <= 3000; t += 50)
        FollowSample(mage, Tick(t == 3000, t >= 450, t >= 600 && t < 1100 ? BusyCasting : std::uint8_t(0)), 50);
    CHECK(mage.busyFall == 0 && mage.busyHold == BusyCasting && mage.busyLastMs == 1050);
    // Busy only before its fall-behind, or only on the tick that sees its move: not busy.
    FollowLeg rested = FollowBegin(true, false, BusySeated);
    for (std::uint32_t t = 50; t <= 900; t += 50)
        FollowSample(rested, Tick(t == 900, t >= 450, t < 400 ? BusySeated : std::uint8_t(0)), 50);
    CHECK(rested.busyFall == 0 && rested.busyHold == 0 && rested.busyLastMs == -1);
    FollowLeg onMove = FollowBegin(true);
    for (std::uint32_t t = 50; t <= 900; t += 50)
        FollowSample(onMove, Tick(t == 900, t >= 450, t == 900 ? BusyCasting : std::uint8_t(0)), 50);
    CHECK(onMove.busyHold == 0 && onMove.busyLastMs == -1);
    // The warlock: free at its fall-behind (440), conjures from 600 (create healthstone) and then from 3700 (create
    // soulstone), never moves. Both casts began in its hold, which runs to the leg's close.
    FollowLeg lock = FollowBegin(true);
    for (std::uint32_t t = 20; t <= 9700; t += 20)
    {
        std::uint32_t const spell = t >= 600 && t < 3600 ? 47878u : t >= 3700 && t < 6700 ? 47884u : 0u;
        FollowSample(lock, Tick(false, t >= 440, spell ? BusyCasting : std::uint8_t(0), spell), 20);
    }
    CHECK(lock.fallMs == 440 && lock.busyFall == 0 && lock.busyHold == BusyCasting && lock.busyLastMs == 6680);
    CHECK(lock.castCount == 2 && lock.casts[0].spell == 47878u && lock.casts[0].atMs == 600
        && lock.casts[1].spell == 47884u && lock.casts[1].atMs == 3700);
    CHECK(FollowEnd(lock, false) == FollowMove::Still);
    // A cast under way at its fall-behind did not begin in the hold (busy at its fall-behind says it); casts past
    // FollowCastsKept are counted, not kept.
    FollowLeg busy = FollowBegin(true, false, BusyChannelling, 7);
    FollowSample(busy, Tick(false, true, BusyChannelling, 7), 50);
    CHECK(busy.busyFall == BusyChannelling && busy.busyHold == BusyChannelling && busy.busyLastMs == 50
        && busy.castCount == 0);
    for (std::uint32_t spell = 1; spell <= FollowCastsKept + 2; ++spell)
        FollowSample(busy, Tick(false, true, BusyCasting, 100 + spell), 50);
    CHECK(busy.castCount == FollowCastsKept + 2 && busy.casts[FollowCastsKept - 1].spell == 100 + FollowCastsKept);
}

DOJO_TEST(a_start_still_away_when_he_sets_out_is_carried_over_from_the_last_leg)
{
    // It never reached its spot in the last leg (seated drinking off it, or held up): still beyond the stop at his
    // set-out, its gate armed in that leg. Carried, whether it then moves or not; its busy state reads from the
    // set-out.
    FollowLeg moved = FollowBegin(true, true, BusySeated);
    CHECK(moved.carried && moved.fallMs == 0 && moved.busyFall == BusySeated && moved.busyLastMs == 0);
    for (std::uint32_t t = 50; t <= 1500; t += 50)
        FollowSample(moved, Tick(t == 1500, true, t < 1000 ? BusySeated : std::uint8_t(0)), 50);
    CHECK(moved.carried && FollowEnd(moved, false) == FollowMove::Moved && moved.busyLastMs == 950);
    FollowLeg still = FollowBegin(true, true);
    for (int i = 0; i < 100; ++i)
        FollowSample(still, Tick(false, true), 100);
    CHECK(still.carried && FollowEnd(still, false) == FollowMove::Still);
    // Still walking in is no start at all (Moving), never carried; and a spot that comes back inside ends the carry:
    // a later fall-behind arms in this leg.
    FollowLeg walking = FollowBegin(false, true);
    CHECK(!walking.carried && FollowEnd(walking, false) == FollowMove::Moving);
    FollowLeg back = FollowBegin(true, true);
    for (std::uint32_t t = 50; t <= 2000; t += 50)
        FollowSample(back, Tick(t == 2000, t < 300 || t >= 1500), 50);
    CHECK(!back.carried && back.fallMs == 1500 && FollowOwnMs(back) == 500);
    // The move's own tick reads the world after the move: a carried member whose first step lands it inside the stop
    // was still carried when it set off.
    FollowLeg landed = FollowBegin(true, true);
    for (std::uint32_t t = 50; t <= 1000; t += 50)
        FollowSample(landed, Tick(t == 1000, t < 1000), 50);
    CHECK(landed.moved && landed.carried && landed.fallMs == 0);
    CHECK(FollowEnd(landed, false) == FollowMove::Moved);
}

DOJO_TEST(a_move_with_the_spot_back_inside_the_stop_has_no_fall_behind)
{
    // The turnaround: the healer's spot swings out (from 50 ms), sweeps back inside the stop at 1250 and stays there;
    // at 1800 the member moves for something else (no new fall-behind since its spot came inside). That move is no
    // follow start: no fall-behind to time it from, so it is untimed (its outcome still counts as moved).
    FollowLeg leg = FollowBegin(true);
    for (std::uint32_t t = 50; t <= 1800; t += 50)
        FollowSample(leg, Tick(t == 1800, t < 1250, t >= 600 && t < 1000 ? BusyCasting : std::uint8_t(0)), 50);
    CHECK(leg.moved && leg.moveMs == 1800 && leg.fallMs == -1 && FollowOwnMs(leg) == -1);
    // The hold it left ended with it: nothing of it stays on the start.
    CHECK(leg.busyFall == 0 && leg.busyHold == 0 && leg.busyLastMs == -1 && leg.castCount == 0);
    CHECK(FollowEnd(leg, false) == FollowMove::Moved);
    // The move's own tick does not void a fall-behind: a member whose first step lands it inside the stop is timed.
    FollowLeg step = FollowBegin(true);
    for (std::uint32_t t = 50; t <= 900; t += 50)
        FollowSample(step, Tick(t == 900, t >= 450 && t < 900), 50);
    CHECK(step.fallMs == 450 && FollowOwnMs(step) == 450);
}

DOJO_TEST(the_last_action_readout_is_the_tail_of_the_buffer_in_whole_entries)
{
    // Playerbots appends `|entry` to a rolling buffer: the newest entries are at its end.
    CHECK(LastActionTail("", 80).empty());
    CHECK(LastActionTail("|follow|drink", 80) == "|follow|drink");
    CHECK(LastActionTail("|a|bb|ccc", 6) == "|ccc");          // whole entries only
    CHECK(LastActionTail("|a|bb|ccc", 7) == "|bb|ccc");
    CHECK(LastActionTail("|abcdefghij", 4) == "ghij");        // one entry longer than the tail: its end
}

DOJO_TEST(a_member_still_walking_in_is_not_timed_and_a_facing_turn_is_no_move)
{
    // Still walking in from the last leg (a spline that ends 3 yards away): no start to time.
    CHECK(!FollowAtRest(true, 3.f));
    FollowLeg walking = FollowBegin(false);
    FollowSample(walking, Tick(true, true), 100);
    CHECK(!walking.moved && walking.moveMs == 0);
    CHECK(FollowEnd(walking, false) == FollowMove::Moving);
    // A facing turn (the humanizer's own nudge): a spline that ends where the member stands is rest, and no move.
    CHECK(FollowAtRest(true, 0.f));
    CHECK(!FollowMoves(true, 0.f, 0.f));
    CHECK(!FollowMoves(true, MoveYards, 0.2f));
    CHECK(FollowMoves(true, 6.f, 0.f));    // its follow spline toward the new spot
    CHECK(FollowMoves(false, 0.f, 0.6f));  // or a displacement past half a yard
    CHECK(!FollowMoves(false, 6.f, 0.f)); // an old spline is no new start
}

DOJO_TEST(the_lead_route_band_holds_the_trash_his_own_path_and_his_stop_reach)
{
    // 2026-12-22: 05b95829's lead-cross 0/3 was a fight with trash the lead crossed off the straight line from
    // LedgeOwner to LedgeStop. His own path, as gate run poisongate-lead-cross-ed6fddab recorded it (run 1, slot 0's
    // track 15-26 s, following him round the trench's south end), from his stand to his stop:
    std::array<PlanePoint, 10> const walked{{{3116.f, -3188.f}, {3100.6f, -3207.4f}, {3087.1f, -3214.6f},
        {3079.3f, -3216.4f}, {3075.7f, -3211.4f}, {3075.4f, -3203.4f}, {3073.7f, -3187.3f}, {3070.1f, -3171.8f},
        {3062.5f, -3157.7f}, {3050.f, -3136.f}}};
    std::span<PlanePoint const> const none;
    // Surgical Assistant 128098 (10-player: spawnMask 3), standing 26 yards off the segment and off his stop, 9.9 from
    // where his party stood round it: in by the stop's 40 yards, path or not.
    PlanePoint const assistant{3026.32f, -3146.59f};
    CHECK(SegmentYards(assistant, Plane(LedgeOwner), Plane(LedgeStop)) > LeadRouteClearYards);
    CHECK(std::hypot(assistant.x - LedgeStop.x, assistant.y - LedgeStop.y) > LeadRouteClearYards);
    CHECK(InLeadBand(assistant, none));
    CHECK(InLeadBand(assistant, walked));
    // Sludge Belcher 128136 (spawnMask 3) spawns inside the cleared corridor and patrols out of it: its waypoint 4
    // lies 42 yards off the segment, beside his own path. Only the path and the waypoint together hold it.
    PlanePoint const spawn{3118.06f, -3238.51f}, waypoint4{3088.78f, -3219.72f};
    CHECK(!InLeadBand(waypoint4, none));
    CHECK(InLeadBand(waypoint4, walked));
    CHECK(!InLeadBand(spawn, walked));
    std::array<PlanePoint, 2> const belcher{spawn, waypoint4};
    CHECK(AnyInLeadBand(belcher, walked));
    CHECK(!AnyInLeadBand(std::span<PlanePoint const>(belcher).first(1), walked));
    // The band's own edges: 25 yards round the segment, 40 round his stop, nothing beyond.
    CHECK(InLeadBand({3067.65f, -3181.48f}, none));   // 24.8 yards off the segment's middle, 48.8 from his stop
    CHECK(!InLeadBand({3067.40f, -3181.79f}, none));  // 25.2 off it on that side
    CHECK(!InLeadBand({3098.60f, -3142.21f}, none));  // and 25.2 off it on the other
    CHECK(InLeadBand({3050.f - 39.9f, -3136.f}, none));
    CHECK(!InLeadBand({3050.f - 40.1f, -3136.f}, none));
    CHECK(SegmentYards({3200.f, -3188.f}, Plane(LedgeOwner), Plane(LedgeStop)) == 84.f);  // past an end: the end
}

DOJO_TEST(the_lead_route_kills_trash_of_any_place_but_never_a_boss_or_a_slime)
{
    CHECK(KillableOnRoute(16022, false));          // Surgical Assistant, wherever it stands
    CHECK(KillableOnRoute(16029, false));          // Sludge Belcher
    CHECK(!KillableOnRoute(16022, true));          // the core's own boss flag
    CHECK(!KillableOnRoute(LivingPoison, false));  // the slimes are what the case is about
    CHECK(!KillableOnRoute(Patchwerk, false) && !KillableOnRoute(Grobbulus, false) && !KillableOnRoute(Gluth, false));
    // The corridor's own rule is the route's within its bounds.
    CHECK(KillableAsTrash(16022, false, 3141.f, -3237.f) == KillableOnRoute(16022, false));
    CHECK(!KillableAsTrash(LivingPoison, false, 3141.f, -3237.f));
}
