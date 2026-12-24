// Patch 0105: Corla's beam posts held in turns, compiled from the applied module's BRCBeamTurns.h and run against a
// simulated fight with the boss's own rates (mod-leeroy's Corla): a stack of Evolution every 0.4 s to whoever stands
// nearest the beam's source, within 1.5 yd of its line and 7 yd of the zealot, else to the zealot; gone 15 s after the
// last stack. A bot decides nothing during a cast. Every failing check prints; the run fails if any did.
#include "BRCBeamTurns.h"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

namespace
{
int failures = 0;

void check(bool pass, std::string const& what)
{
    if (pass)
        return;
    std::cerr << "brc beam turns regression: " << what << "\n";
    ++failures;
}

bool same(float a, float b) { return std::fabs(a - b) < 0.05f; }

using namespace BrcRules;

constexpr std::uint64_t HEALER = 9;
constexpr int TICK_MS = 100;
constexpr int FEED_MS = 400;
constexpr int AURA_MS = 15000;
constexpr float RUN = 7.0f;
constexpr float C4_S = 15.0f;       // the gate's bar on a zealot fed without a break
constexpr float EVOLVES_S = 40.0f;  // 100 stacks

// Corla's two zealots on normal, where her script summons them, each beam from a stalker 78 yd south.
std::vector<BeamLine> Beams()
{
    return { { 0, { 585.03f, 904.9f }, { 585.03f, 982.9f }, 0 }, { 1, { 561.96f, 905.0f }, { 561.96f, 983.0f }, 0 } };
}

struct Body
{
    BeamMember bot;
    bool alive = true;
    int lastFed = -1000000;
    int nextThought = 0;
    bool moving = false;
    Point goal{ 0.0f, 0.0f };
    int peak = 0;
};

struct Death
{
    std::uint64_t guid;
    int atMs;
};

struct Fight
{
    float worstFed = 0.0f;  // the longest a zealot was fed without a break, in seconds
    int overC4 = 0;         // how many such stretches passed 15 s
    int dealerPeak = 0;
    int healerPeak = 0;
    int postTurns = 0;    // turns of 50 stacks or more
    int turnsAway = 0;    // of those, how many ended more than 3 yd from the post
    int earlyReliefs = 0;  // a relief called before its holder neared its limit
    int unsettled = 0;     // the same moment read twice gave two answers
    int idleMoves = 0;     // a bot with no duty, outside the beams, was sent somewhere
    int healerDuties = 0;
    int cuts = 0;
    int needlessCuts = 0;  // a cast cut for a bot that neither had to leave nor was a called damage dealer
};

// Who the boss's beam feeds: nearest its source, inside its line and reach.
Body* Fed(BeamLine const& beam, std::vector<Body>& party)
{
    Body* fed = nullptr;
    for (Body& body : party)
    {
        float const along = body.bot.at.y - beam.source.y;
        bool const inside = body.alive && along > 0.0f && body.bot.at.y < beam.zealot.y &&
                            std::fabs(body.bot.at.x - beam.zealot.x) <= 1.5f && beam.zealot.y - body.bot.at.y <= 7.0f;
        if (inside && (!fed || body.bot.at.y < fed->bot.at.y))
            fed = &body;
    }
    return fed;
}

bool SameOrder(BeamOrder const& a, BeamOrder const& b)
{
    return a.duty == b.duty && a.rotates == b.rotates && a.spot == b.spot && same(a.stand.x, b.stand.x) &&
           same(a.stand.y, b.stand.y);
}

// `seconds` of her fight. A bot decides every `reactMs`, each at its own moment; one with nowhere to walk casts for
// `castMs` first, unless its cast is cut.
Fight Run(int dealers, int seconds, int reactMs, int castMs, std::vector<Death> const& deaths = {}, bool cutting = true)
{
    std::vector<Body> party;
    for (int i = 0; i < dealers; ++i)
        party.push_back({ { std::uint64_t(i + 1), i == 0, false, 0, { 571.0f + 2.0f * float(i), 1000.0f } } });
    party.push_back({ { HEALER, true, true, 0, { 580.0f, 1005.0f } } });
    for (std::size_t i = 0; i < party.size(); ++i)
        party[i].nextThought = int(i) * reactMs / int(party.size());

    std::vector<BeamLine> beams = Beams();
    std::vector<int> zealotFed(beams.size(), -1000000);
    std::vector<int> stretch(beams.size(), 0);
    BeamTurns turns;
    Fight fight;
    for (int now = 0; now < seconds * 1000; now += TICK_MS)
    {
        for (Death const& death : deaths)
            for (Body& body : party)
                if (death.atMs == now && body.bot.guid == death.guid)
                    body.alive = false;
        for (Body& body : party)
            if (now - body.lastFed > AURA_MS)
                body.bot.stacks = 0;
        for (std::size_t z = 0; z < beams.size(); ++z)
            if (now - zealotFed[z] > AURA_MS)
                beams[z].zealotStacks = 0;

        std::vector<BeamMember> members;
        for (Body const& body : party)
            if (body.alive)
                members.push_back(body.bot);
        for (Body& body : party)
        {
            if (!body.alive)
                continue;
            if (now >= body.nextThought)
            {
                turns.Update(beams, members);
                BeamOrder const order = turns.Of(body.bot.guid);
                turns.Update(beams, members);
                fight.unsettled += !SameOrder(order, turns.Of(body.bot.guid));
                fight.healerDuties += body.bot.healer && order.duty != BeamDuty::None;
                for (Body const& holder : party)
                {
                    BeamOrder const held = turns.Of(holder.bot.guid);
                    if (order.duty == BeamDuty::Relief && holder.alive && held.duty == BeamDuty::Holder &&
                        held.spot == order.spot && holder.bot.stacks < 30)
                        ++fight.earlyReliefs;
                }

                body.moving = false;
                bool inBeam = false;
                for (BeamLine const& beam : beams)
                {
                    if (!InBeam(beam, body.bot.at))
                        continue;
                    inBeam = true;
                    if (LeavesBeam(order, body.bot.stacks))
                    {
                        body.moving = true;
                        body.goal = BeamEscapes(beam.source, beam.zealot, body.bot.at)[0];
                    }
                }
                if (order.duty != BeamDuty::None)
                {
                    body.moving = true;
                    body.goal = order.stand;
                }
                fight.idleMoves += order.duty == BeamDuty::None && !inBeam && body.moving;
                bool const walks = body.moving && Distance(body.bot.at, body.goal) > 0.1f;
                body.nextThought = now + (walks ? reactMs : std::max(reactMs, castMs));
            }
            if (body.moving)
            {
                float const left = Distance(body.bot.at, body.goal);
                float const step = RUN * float(TICK_MS) / 1000.0f;
                if (left <= step)
                    body.bot.at = body.goal;
                else
                    body.bot.at = { body.bot.at.x + (body.goal.x - body.bot.at.x) / left * step,
                                    body.bot.at.y + (body.goal.y - body.bot.at.y) / left * step };
            }
        }

        if (now % FEED_MS != 0)
            continue;
        for (std::size_t z = 0; z < beams.size(); ++z)
        {
            Body* const fed = Fed(beams[z], party);
            if (fed)
            {
                stretch[z] = 0;
                fed->lastFed = now;
                fed->bot.stacks = std::min(fed->bot.stacks + 1, 100);
                fed->peak = std::max(fed->peak, fed->bot.stacks);
                if (fed->bot.stacks == 50)
                    ++fight.postTurns;
                Point const post = BeamSpot(beams[z], BEAM_POST_DISTANCE);
                if (fed->bot.stacks >= 50 && Distance(fed->bot.at, post) > 3.0f)
                    ++fight.turnsAway;
            }
            else
            {
                zealotFed[z] = now;
                beams[z].zealotStacks = std::min(beams[z].zealotStacks + 1, 100);
                ++stretch[z];
                float const fedFor = float(stretch[z] * FEED_MS) / 1000.0f;
                fight.worstFed = std::max(fight.worstFed, fedFor);
                fight.overC4 += fedFor > C4_S && fedFor <= C4_S + float(FEED_MS) / 1000.0f;
            }
            if (!cutting)
                continue;
            // As the game does at each stack: whose cast is cut now?
            members.clear();
            for (Body const& body : party)
                if (body.alive)
                    members.push_back(body.bot);
            turns.Update(beams, members);
            for (Body& body : party)
            {
                if (!body.alive || !turns.TakeCut(body.bot.guid, &body == fed))
                    continue;
                BeamOrder const order = turns.Of(body.bot.guid);
                bool const called = order.duty == BeamDuty::Relief && !body.bot.healer;
                fight.needlessCuts += !called && !(&body == fed && LeavesBeam(order, body.bot.stacks));
                ++fight.cuts;
                body.nextThought = std::min(body.nextThought, now + reactMs);
            }
        }
    }
    for (Body const& body : party)
        (body.bot.healer ? fight.healerPeak : fight.dealerPeak) =
            std::max(body.bot.healer ? fight.healerPeak : fight.dealerPeak, body.peak);
    return fight;
}

std::string Said(char const* what, Fight const& fight)
{
    return std::string(what) + " (worst fed " + std::to_string(fight.worstFed) + " s, over 15 s " +
           std::to_string(fight.overC4) + ", peaks " + std::to_string(fight.dealerPeak) + "/" +
           std::to_string(fight.healerPeak) + ", turns " + std::to_string(fight.postTurns) + ")";
}

BeamMember Bot(std::uint64_t guid, int stacks, Point at, bool healer = false)
{
    return { guid, false, healer, stacks, at };
}
}  // namespace

int main()
{
    for (int castMs : { 0, 3000 })
        for (int reactMs : { 300, 500, 1000 })
        {
            std::string const at = ", deciding each " + std::to_string(reactMs) + " ms, cast " + std::to_string(castMs);
            auto claim = [&at](bool pass, char const* what, Fight const& fight)
            { check(pass, Said(what, fight) + at); };

            // Three damage dealers and two zealots, as on normal.
            Fight const three = Run(3, 300, reactMs, castMs);
            claim(three.worstFed > 0.0f && three.worstFed <= 5.0f, "three dealers: no zealot fed for 5 s", three);
            claim(three.dealerPeak >= 60 && three.dealerPeak <= 85, "three dealers: past 60, never past 85", three);
            claim(three.healerDuties == 0 && three.postTurns > 0, "three dealers: the healer only heals", three);
            claim(three.postTurns >= 10 && three.turnsAway == 0, "long turns are held within 3 yd of the post", three);

            // Two, so the healer takes turns. With every bot a full second late the model goes over 15 s now and then.
            Fight const two = Run(2, 300, reactMs, castMs);
            float const bar = reactMs < 1000 ? C4_S : 20.0f;
            claim(two.worstFed > 0.0f && two.worstFed <= bar, "two dealers and the healer: no long gap", two);
            claim(two.dealerPeak >= 60 && two.dealerPeak <= 85, "two dealers: past 60, never past 85", two);
            claim(two.healerPeak >= 50 && two.healerPeak <= 60, "the healer takes turns, never past 60", two);

            // One: gaps past 15 s can't be avoided, an evolved zealot can.
            Fight const one = Run(1, 300, reactMs, castMs);
            claim(one.overC4 > 0 && one.worstFed < 30.0f, "one dealer and the healer: gaps, none near 40 s", one);
            claim(one.dealerPeak >= 60 && one.dealerPeak <= 85, "one dealer: past 60, never past 85", one);
            claim(one.healerPeak >= 50 && one.healerPeak <= 60, "one dealer: the healer never past 60", one);

            for (Fight const& fight : { three, two, one })
            {
                claim(fight.postTurns > 0 && fight.unsettled == 0, "one moment read twice gives one answer", fight);
                claim(fight.postTurns > 0 && fight.earlyReliefs == 0, "no relief for a holder under 30 stacks", fight);
                claim(fight.postTurns > 0 && fight.idleMoves == 0, "a bot with no duty stays put", fight);
                claim(fight.cuts > 0 && fight.needlessCuts == 0, "only a leaver or a called dealer is cut", fight);
            }

            // A dealer dies at some moment of the first cycles: no zealot comes near evolving, nobody passes a limit.
            Fight worst;
            worst.dealerPeak = 100;
            int highest = 0;
            for (int second = 8; second <= 90; second += 2)
                for (std::uint64_t dead : { 1, 2, 3 })
                {
                    Fight const fight = Run(3, 180, reactMs, castMs, { { dead, second * 1000 } });
                    worst.worstFed = std::max(worst.worstFed, fight.worstFed);
                    worst.dealerPeak = std::min(worst.dealerPeak, fight.dealerPeak);
                    worst.healerPeak = std::max(worst.healerPeak, fight.healerPeak);
                    highest = std::max(highest, fight.dealerPeak);
                }
            claim(worst.worstFed > 0.0f && worst.worstFed < 25.0f, "a death: no zealot near evolving", worst);
            claim(worst.dealerPeak >= 60 && highest <= 85, "a death: the dealers keep their limit", worst);
            claim(worst.healerPeak >= 50 && worst.healerPeak <= 60, "a death: the healer helps, never past 60", worst);
        }

    // Why the casts are cut: 3 s casts left to finish carry both past their limits.
    Fight const uncut = Run(2, 300, 500, 3000, {}, false);
    Fight const cut = Run(2, 300, 500, 3000);
    check(uncut.dealerPeak > 85 && uncut.healerPeak > 60 && cut.dealerPeak <= 85 && cut.healerPeak <= 60,
          Said("without the cuts both limits break", uncut) + Said(", with them", cut));

    // Every dealer dead: the healer heals, and no post is held.
    {
        BeamTurns turns;
        std::vector<BeamMember> const healer = { Bot(HEALER, 0, { 580.0f, 1005.0f }, true) };
        turns.Update(Beams(), healer);
        BeamOrder const order = turns.Of(HEALER);
        check(order.duty == BeamDuty::None && !order.rotates, "with no dealer alive the healer has no duty");
    }

    // No zealot alive, or nobody known: no duties. A bot the rule never saw has none.
    {
        BeamTurns turns;
        turns.Update({}, { Bot(1, 0, { 571.0f, 1000.0f }), Bot(2, 0, { 573.0f, 1000.0f }) });
        check(turns.Of(1).duty == BeamDuty::None && turns.Of(2).duty == BeamDuty::None, "no beam, no duty");
        check(turns.Of(77).duty == BeamDuty::None && !turns.Of(77).rotates, "a bot outside the party has no duty");
    }

    // One hand-off, step by step: a holder at its post, its relief on the way, there, and the holder gone.
    {
        std::vector<BeamLine> const one = { Beams()[0] };
        Point const post = { 585.03f, 979.9f };
        Point const relief = { 585.03f, 977.9f };
        BeamTurns turns;
        BeamMember const second = Bot(2, 0, { 573.0f, 1000.0f });
        BeamMember const third = Bot(3, 0, { 575.0f, 1000.0f });
        turns.Update(one, { Bot(1, 0, { 571.0f, 1000.0f }), second, third });
        check(turns.Of(1).duty == BeamDuty::Relief && same(turns.Of(1).stand.y, relief.y),
              "the first dealer walks to the relief spot, 5 yd from the zealot");
        turns.Update(one, { Bot(1, 1, relief), second, third });
        check(turns.Of(1).duty == BeamDuty::Holder && same(turns.Of(1).stand.y, post.y),
              "once the beam feeds it, it holds the post, 3 yd from the zealot");
        turns.Update(one, { Bot(1, 40, post), second, third });
        check(!LeavesBeam(turns.Of(1), 40) && turns.Of(1).duty == BeamDuty::Holder, "at 40 stacks it stays (Stay)");
        turns.Update(one, { Bot(1, 60, post), second, third });
        check(turns.Of(2).duty == BeamDuty::Relief && turns.Of(3).duty == BeamDuty::None,
              "at 60 stacks one relief is called, and only one");
        check(turns.Of(1).duty == BeamDuty::Holder && !LeavesBeam(turns.Of(1), 60),
              "the holder stays until its relief has the beam (Stay)");
        // The relief's cast is cut once for this call, and it starts none before it is there. Nobody else's is.
        check(turns.TakeCut(2, false) && !turns.TakeCut(2, false), "a called dealer's cast is cut, once");
        check(turns.HoldsCasts(2) && !turns.HoldsCasts(1) && !turns.HoldsCasts(3), "it walks before it casts again");
        check(turns.Of(3).duty == BeamDuty::None && !turns.TakeCut(3, false) && !turns.TakeCut(1, true),
              "a dealer nobody called and a holder that may stay keep their casts");
        turns.Update(one, { Bot(1, 65, post), Bot(2, 1, relief), Bot(3, 0, { 575.0f, 1000.0f }) });
        check(turns.Of(2).duty == BeamDuty::Holder && same(turns.Of(2).stand.y, relief.y),
              "the relief has the beam, and keeps its spot while the old holder is still in it");
        check(turns.Of(2).duty == BeamDuty::Holder && !turns.HoldsCasts(2), "there, it casts again");
        check(turns.Of(1).duty == BeamDuty::None && LeavesBeam(turns.Of(1), 65), "the old holder leaves (Go)");
        Point const aside = { 589.03f, 979.9f };
        turns.Update(one, { Bot(1, 65, aside), Bot(2, 3, relief), Bot(3, 0, { 575.0f, 1000.0f }) });
        check(!InBeam(one[0], aside) && InBeam(one[0], post) && InBeam(one[0], relief), "4 yd aside is out of it");
        check(turns.Of(2).duty == BeamDuty::Holder && same(turns.Of(2).stand.y, post.y), "the new holder steps up");
        // A holder thrown off its post is still its holder.
        turns.Update(one, { Bot(1, 0, aside), Bot(2, 20, { 575.0f, 985.0f }), Bot(3, 0, { 575.0f, 1000.0f }) });
        check(turns.Of(2).duty == BeamDuty::Holder, "a holder knocked away walks back");
        // Nobody free: it holds to 82, then leaves without a relief.
        BeamMember const tired = Bot(3, 9, { 575.0f, 1000.0f });
        turns.Update(one, { Bot(1, 5, aside), Bot(2, 81, post), tired });
        bool const cutAt81 = turns.TakeCut(2, true);
        check(turns.Of(2).duty == BeamDuty::Holder && !LeavesBeam(turns.Of(2), 81), "no relief free: it holds at 81");
        turns.Update(one, { Bot(1, 5, aside), Bot(2, 82, post), tired });
        check(turns.Of(2).duty == BeamDuty::None && LeavesBeam(turns.Of(2), 82), "at 82 it leaves all the same (Go)");
        check(!cutAt81 && turns.TakeCut(2, true), "a cast begun before 82 is cut at 82, and not at 81");
    }

    // Outside the rotation (the tank, or the healer while three dealers live): out of a beam at 70 stacks, as before.
    check(!LeavesBeam(BeamOrder{}, 69) && LeavesBeam(BeamOrder{}, 70), "a bot that takes no turns leaves at 70");

    // The healer as relief finishes its heal; as a holder it leaves at 57, in the middle of one if need be.
    {
        std::vector<BeamLine> const one = { Beams()[0] };
        Point const post = { 585.03f, 979.9f };
        Point const relief = { 585.03f, 977.9f };
        Point const away = { 575.0f, 1000.0f };
        BeamTurns turns;
        turns.Update(one, { Bot(1, 0, relief), Bot(2, 9, away), Bot(HEALER, 0, away, true) });
        turns.Update(one, { Bot(1, 1, relief), Bot(2, 9, away), Bot(HEALER, 0, away, true) });
        turns.Update(one, { Bot(1, 60, post), Bot(2, 9, away), Bot(HEALER, 0, away, true) });
        check(turns.Of(HEALER).duty == BeamDuty::Relief && same(turns.Of(HEALER).stand.y, relief.y) &&
                  !turns.TakeCut(HEALER, false) && !turns.HoldsCasts(HEALER),
              "the healer called as relief finishes its heal");
        turns.Update(one, { Bot(1, 62, post), Bot(2, 9, away), Bot(HEALER, 1, relief, true) });
        turns.Update(one, { Bot(1, 62, away), Bot(2, 9, away), Bot(HEALER, 56, post, true) });
        bool const cutAt56 = turns.TakeCut(HEALER, true);
        turns.Update(one, { Bot(1, 62, away), Bot(2, 9, away), Bot(HEALER, 57, post, true) });
        check(!cutAt56 && turns.TakeCut(HEALER, true) && LeavesBeam(turns.Of(HEALER), 57),
              "the healer's heal is cut at 57, and not at 56");
    }

    // The first hand-offs are spread over the posts, so one relief can serve them all.
    {
        BeamTurns turns;
        std::vector<BeamLine> const both = Beams();
        Point const west = { 561.96f, 978.0f };
        Point const east = { 585.03f, 977.9f };
        turns.Update(both, { Bot(1, 0, east), Bot(2, 0, west), Bot(3, 0, { 573.0f, 1000.0f }) });
        turns.Update(both, { Bot(1, 1, east), Bot(2, 1, west), Bot(3, 0, { 573.0f, 1000.0f }) });
        turns.Update(both, { Bot(1, 29, east), Bot(2, 29, west), Bot(3, 0, { 573.0f, 1000.0f }) });
        BeamDuty const at29 = turns.Of(3).duty;
        turns.Update(both, { Bot(1, 30, east), Bot(2, 30, west), Bot(3, 0, { 573.0f, 1000.0f }) });
        check(at29 == BeamDuty::None && turns.Of(3).duty == BeamDuty::Relief && turns.Of(3).spot == 0,
              "the first post's first relief comes at 30 stacks");
    }

    // Heroic: a zealot on each of the three spots, named in any order. One that evolves empties its own post only.
    {
        BeamLine const middle = { 2, { 573.48f, 900.5f }, { 573.48f, 978.59f }, 0 };
        std::vector<BeamLine> const shuffled = { middle, Beams()[1], Beams()[0] };
        Point const away = { 573.0f, 1000.0f };
        BeamTurns turns;
        turns.Update(shuffled, { { 3, false, false, 0, away }, { 1, false, false, 0, away },
                                 { 2, true, false, 0, away } });
        check(turns.Of(2).spot == 0 && turns.Of(1).spot == 1 && turns.Of(3).spot == 2 &&
                  turns.Of(3).duty == BeamDuty::Relief && same(turns.Of(3).stand.y, 973.59f),
              "ranged first, then by guid, whatever order the beams and the party come in; the third takes the middle");
        std::vector<BeamMember> const fed = { { 1, false, false, 1, { 561.96f, 978.0f } },
                                              { 2, true, false, 1, { 585.03f, 977.9f } },
                                              { 3, false, false, 1, { 573.48f, 973.59f } } };
        turns.Update(shuffled, fed);
        bool const held = turns.Of(2).duty == BeamDuty::Holder;
        turns.Update({ middle, Beams()[1] }, fed);
        check(held && turns.Of(2).duty == BeamDuty::None, "its zealot evolved: the holder has no post");
        check(turns.Of(1).duty == BeamDuty::Holder && turns.Of(1).spot == 1 &&
                  turns.Of(3).duty == BeamDuty::Holder && turns.Of(3).spot == 2,
              "and the other two keep theirs");
    }

    if (failures)
    {
        std::cerr << "brc beam turns: " << failures << " failed\n";
        return 1;
    }
    std::cout << "brc beam turns: ok\n";
    return 0;
}
