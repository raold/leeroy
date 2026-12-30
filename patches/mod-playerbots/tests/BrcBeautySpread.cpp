// Patch 0114: where a ranged bot or a healer steps at Beauty while somebody is within 8 yd of it, without game objects.
// The places of seeds 4 and 5 are the ones recorded in the dojo on 2026-12-25, a reading every 2 s. Every failing check
// prints.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <map>
#include <optional>
#include <string>
#include <utility>
#include <vector>

#include "BRCBeautySpread.h"

using namespace BrcRules;

namespace
{
int failed = 0;
void check(bool pass, std::string const& what)
{
    if (pass)
        return;
    std::cerr << "brc beauty spread regression: " << what << "\n";
    ++failed;
}
bool same(float a, float b) { return std::fabs(a - b) < 0.06f; }
bool same(Point a, Point b) { return same(a.x, b.x) && same(a.y, b.y); }

enum class Role
{
    Healer,
    Dealer,  // a bot that deals damage from range
    Person,  // the same, but a person
    Melee,
    Tank,
    HiddenTank  // behind a wall, for the bot
};

constexpr std::uint64_t HEALER = 1, HUNTER = 2, WARLOCK = 3, MAGE = 4, WARRIOR = 5, TANK = 9;

struct Placed
{
    std::uint64_t guid;
    Role role;
    Point at;
};
using Party = std::vector<Placed>;

SpreadMember Known(Placed const& who)
{
    return { who.at,
             who.guid,
             who.role == Role::Healer,
             who.role == Role::Tank || who.role == Role::HiddenTank,
             who.role == Role::Dealer,
             who.role != Role::HiddenTank };
}

SpreadScene Seen(Party const& party, std::uint64_t guid, std::optional<Point> beauty = std::nullopt)
{
    SpreadScene scene;
    scene.beauty = beauty;
    scene.healRange = 38.5f;
    for (Placed const& who : party)
        if (who.guid == guid)
            scene.bot = Known(who);
        else
            scene.others.push_back(Known(who));
    return scene;
}

float Gap(Point at, SpreadScene const& scene)
{
    float gap = 1000.0f;
    for (SpreadMember const& other : scene.others)
        gap = (std::min)(gap, Distance(at, other.at));
    return gap;
}

// Whether any spot is offered, and all of them pass.
template <typename Passes>
bool Every(std::vector<SpreadSpot> const& spots, Passes passes)
{
    return !spots.empty() && std::all_of(spots.begin(), spots.end(), passes);
}

bool Goes(Party const& party, std::uint64_t guid, Point to)
{
    std::vector<SpreadSpot> const spots = BeautySpots(Seen(party, guid));
    return !spots.empty() && same(spots.front().at, to);
}

// Everyone who can step does, all at once.
void Turn(Party& party)
{
    Party const before = party;
    for (Placed& who : party)
    {
        if (who.role != Role::Healer && who.role != Role::Dealer)
            continue;
        std::vector<SpreadSpot> const spots = BeautySpots(Seen(before, who.guid));
        if (!spots.empty())
            who.at = spots.front().at;
    }
}

Point PlaceOf(Party const& party, std::uint64_t guid)
{
    for (Placed const& who : party)
        if (who.guid == guid)
            return who.at;
    return { 0.0f, 0.0f };
}

float HealerToTank(Party const& party) { return Distance(PlaceOf(party, HEALER), PlaceOf(party, TANK)); }

// The smallest distance between two of those that spread.
float Closest(Party const& party)
{
    float closest = 1000.0f;
    for (Placed const& one : party)
        for (Placed const& other : party)
            if (one.guid < other.guid && (one.role == Role::Healer || one.role == Role::Dealer) &&
                (other.role == Role::Healer || other.role == Role::Dealer))
                closest = (std::min)(closest, Distance(one.at, other.at));
    return closest;
}

// A row of the recording, seed 5: second, tank, healer, hunter, warlock, warrior.
struct Row
{
    int second;
    Point tank, healer, hunter, warlock, warrior;
};
std::vector<Row> const SEED5 = {
    { 858, { 122.4f, 580.6f }, { 156.9f, 584.4f }, { 145.5f, 584.3f }, { 145.5f, 584.3f }, { 124.4f, 579.7f } },
    { 860, { 120.3f, 579.5f }, { 156.9f, 584.4f }, { 145.5f, 584.3f }, { 151.5f, 585.9f }, { 121.1f, 577.1f } },
    { 862, { 112.7f, 578.1f }, { 169.4f, 586.1f }, { 145.5f, 584.3f }, { 163.8f, 589.9f }, { 121.6f, 575.3f } },
    { 864, { 110.1f, 582.0f }, { 158.9f, 585.4f }, { 148.6f, 585.6f }, { 166.5f, 591.2f }, { 124.9f, 577.8f } },
    { 866, { 110.1f, 582.0f }, { 148.4f, 584.7f }, { 151.8f, 586.2f }, { 158.3f, 589.4f }, { 126.2f, 576.9f } },
    { 868, { 110.1f, 582.0f }, { 159.3f, 585.5f }, { 165.1f, 588.7f }, { 165.9f, 591.9f }, { 128.3f, 575.6f } },
    { 870, { 110.1f, 582.0f }, { 167.4f, 586.0f }, { 176.2f, 591.0f }, { 153.6f, 589.5f }, { 128.3f, 575.6f } },
    { 872, { 104.3f, 581.7f }, { 157.2f, 585.3f }, { 160.9f, 588.8f }, { 148.3f, 588.5f }, { 128.3f, 575.6f } },
    { 874, { 101.8f, 581.9f }, { 149.3f, 584.7f }, { 163.3f, 589.7f }, { 154.5f, 591.1f }, { 121.3f, 578.5f } },
    { 916, { 72.3f, 590.7f }, { 113.8f, 580.3f }, { 120.9f, 582.1f }, { 110.8f, 595.7f }, { 80.8f, 591.0f } },
    { 918, { 67.3f, 590.7f }, { 108.8f, 581.9f }, { 116.6f, 582.9f }, { 110.8f, 595.7f }, { 76.8f, 589.9f } },
    { 920, { 67.3f, 590.7f }, { 111.2f, 580.6f }, { 108.4f, 584.6f }, { 110.8f, 595.7f }, { 73.4f, 589.9f } },
    { 922, { 67.3f, 590.7f }, { 123.4f, 575.0f }, { 122.5f, 581.0f }, { 110.7f, 595.7f }, { 73.4f, 589.9f } },
    { 924, { 67.3f, 590.7f }, { 135.0f, 569.6f }, { 134.9f, 578.3f }, { 102.5f, 594.4f }, { 73.4f, 589.9f } },
    { 926, { 67.3f, 590.7f }, { 123.0f, 574.8f }, { 119.8f, 581.8f }, { 102.5f, 594.4f }, { 73.4f, 589.9f } },
    { 928, { 78.8f, 594.7f }, { 130.8f, 567.9f }, { 124.5f, 591.2f }, { 114.4f, 595.2f }, { 81.9f, 590.0f } },
    { 930, { 74.7f, 598.1f }, { 137.9f, 568.4f }, { 128.6f, 596.4f }, { 113.9f, 601.4f }, { 77.8f, 591.5f } },
    { 932, { 75.8f, 598.9f }, { 128.0f, 576.0f }, { 116.9f, 593.0f }, { 113.9f, 601.8f }, { 80.0f, 595.5f } },
    { 934, { 75.8f, 598.9f }, { 115.3f, 581.5f }, { 107.6f, 592.9f }, { 113.9f, 601.8f }, { 80.0f, 595.5f } }
};
Party PartyOf(Row const& row)
{
    return { { TANK, Role::Tank, row.tank },          { HEALER, Role::Healer, row.healer },
             { HUNTER, Role::Dealer, row.hunter },    { WARLOCK, Role::Dealer, row.warlock },
             { WARRIOR, Role::Melee, row.warrior } };
}
}  // namespace

int main()
{
    // Seed 4 as she was pulled: healer, warlock and mage within 4 yd of each other, the tank running in. Today's rule
    // sent all three the same way, and 4 s later the healer was 45 yd from the tank.
    {
        Party party = { { TANK, Role::Tank, { 137.2f, 586.6f } },
                        { HEALER, Role::Healer, { 143.8f, 586.6f } },
                        { WARLOCK, Role::Dealer, { 144.0f, 588.5f } },
                        { HUNTER, Role::Dealer, { 136.3f, 584.6f } },
                        { MAGE, Role::Dealer, { 145.7f, 584.5f } } };
        Turn(party);
        check(Closest(party) >= SPREAD_GAP, "seed 4: one step opens every gap");
        check(HealerToTank(party) <= 28.0f, "seed 4: the healer stays near the tank");
        party.front().at = { 127.1f, 585.8f };
        Party const apart = party;
        Turn(party);
        check(HealerToTank(party) <= 28.0f, "seed 4: and 2 s later, the tank further in");
        party.front().at = { 116.9f, 591.4f };
        Turn(party);
        bool stood = true;
        for (std::uint64_t guid : { HEALER, WARLOCK, HUNTER, MAGE })
            stood = stood && same(PlaceOf(party, guid), PlaceOf(apart, guid));
        check(stood, "seed 4: once they are apart nobody goes on");
    }

    // Seed 4 from 444 to 460 s: healer and warlock 0.45 yd apart in a corner, 35 yd from the tank, until both were down
    // to 57 and 41 % health.
    {
        Party const party = { { TANK, Role::Tank, { 113.9f, 590.0f } },
                              { HEALER, Role::Healer, { 147.4f, 598.7f } },
                              { WARLOCK, Role::Dealer, { 147.8f, 598.5f } },
                              { HUNTER, Role::Dealer, { 132.9f, 577.9f } },
                              { MAGE, Role::Dealer, { 141.8f, 580.3f } } };
        check(BeautySpots(Seen(party, HEALER)).empty(), "seed 4's corner: the healer stays");
        check(Goes(party, WARLOCK, { 147.2f, 590.0f }), "seed 4's corner: the warlock leaves it, nearer to the tank");
    }

    // Seed 5's two stretches with the healer out of reach. In every reading: nobody is sent farther from the tank than
    // 28 yd or than it is, every spot opens the gap, and the healer stays, since a bot from range stands beside it.
    {
        int crowded = 0;
        int without = 0;
        for (Row const& row : SEED5)
        {
            Party const party = PartyOf(row);
            std::string const at = " at " + std::to_string(row.second) + " s";
            for (std::uint64_t guid : { HEALER, HUNTER, WARLOCK })
            {
                SpreadScene const scene = Seen(party, guid);
                float const gap = Gap(scene.bot.at, scene);
                std::vector<SpreadSpot> const spots = BeautySpots(scene);
                if (gap >= SPREAD_GAP)
                {
                    check(spots.empty(), "seed 5: one with room stays" + at);
                    continue;
                }
                ++crowded;
                if (guid == HEALER)
                {
                    check(spots.empty(), "seed 5: the healer stays" + at);
                    continue;
                }
                without += spots.empty();
                float const most = (std::max)(28.0f, Distance(scene.bot.at, row.tank)) + 0.01f;
                for (SpreadSpot const& spot : spots)
                {
                    check(Distance(spot.at, row.tank) <= most, "seed 5: nobody is sent farther out" + at);
                    check(Gap(spot.at, scene) > gap, "seed 5: every spot opens the gap" + at);
                }
            }
        }
        check(crowded == 25 && without == 0, "seed 5: 25 readings of somebody crowded, and a spot for each that goes");
        Party party = PartyOf(SEED5.front());
        Turn(party);
        check(same(Distance(PlaceOf(party, HUNTER), PlaceOf(party, WARLOCK)), 18.0f),
              "seed 5: hunter and warlock on one spot part to two sides");
    }

    // The way, and how far.
    {
        Party const party = { { TANK, Role::Tank, { 0.0f, 0.0f } },
                              { WARRIOR, Role::Melee, { 1.0f, 0.0f } },
                              { HUNTER, Role::Dealer, { 20.0f, 0.0f } },
                              { HEALER, Role::Healer, { 22.0f, 0.0f } } };
        check(Goes(party, HUNTER, { 13.0f, 0.0f }), "away from the nearest member, not the group's middle, to 9 yd");
        std::vector<SpreadSpot> const spots = BeautySpots(Seen(party, HUNTER));
        check(!spots.empty() && same(spots.front().gap, 9.0f) && same(spots.front().tankYd, 13.0f),
              "a spot knows its distance to the nearest member and to the tank");
        check(spots.size() > 8, "and there are more, if a wall is in the way");
    }
    check(BeautySpots(Seen({ { TANK, Role::Tank, { 0.0f, 0.0f } },
                             { HUNTER, Role::Dealer, { 20.0f, 0.0f } },
                             { MAGE, Role::Dealer, { 28.0f, 0.0f } } },
                           HUNTER))
              .empty(),
          "8 yd is room enough");
    {
        // 2 yd from one, 8 yd from the next on the other side: straight away would end a yard from that one.
        SpreadScene const scene = Seen({ { TANK, Role::Tank, { 0.0f, 0.0f } },
                                         { WARLOCK, Role::Dealer, { 18.0f, 0.0f } },
                                         { HUNTER, Role::Dealer, { 20.0f, 0.0f } },
                                         { MAGE, Role::Dealer, { 28.0f, 0.0f } } },
                                       HUNTER);
        std::vector<SpreadSpot> const spots = BeautySpots(scene);
        check(!spots.empty() && same(spots.front().gap, 7.98f), "with no spot clear of everyone, the widest gap first");
        check(Every(spots, [&](SpreadSpot const& spot) { return same(spot.gap, Gap(spot.at, scene)); }),
              "the gap is the one to whoever is nearest there");
    }
    {
        // Straight out it ends 8.5 yd from the mage, further round 8.8 yd from the warlock.
        Party const party = { { TANK, Role::Tank, { 0.0f, 0.0f } },
                              { HUNTER, Role::Dealer, { 20.0f, 0.0f } },
                              { WARLOCK, Role::Dealer, { 17.0f, 0.0f } },
                              { MAGE, Role::Dealer, { 34.5f, 0.0f } } };
        check(Goes(party, HUNTER, { 26.0f, 0.0f }), "the straightest way that is clear, though another opens more");
    }

    // The tank's 28 yd.
    {
        Party const party = { { TANK, Role::Tank, { 0.0f, 0.0f } },
                              { WARLOCK, Role::Dealer, { 24.0f, 0.0f } },
                              { HUNTER, Role::Dealer, { 27.0f, 0.0f } } };
        std::vector<SpreadSpot> const spots = BeautySpots(Seen(party, HUNTER));
        check(Every(spots, [](SpreadSpot const& spot) { return Distance(spot.at, { 0.0f, 0.0f }) <= 28.0f; }),
              "no spot is more than 28 yd from the tank");
        check(!spots.empty() && same(spots.front().gap, 6.71f), "it goes sideways instead");
    }
    {
        Party const party = { { TANK, Role::Tank, { 0.0f, 0.0f } },
                              { MAGE, Role::Person, { 24.0f, 0.0f } },
                              { HEALER, Role::Healer, { 27.0f, 0.0f } } };
        check(Every(BeautySpots(Seen(party, HEALER)),
                    [](SpreadSpot const& spot) { return Distance(spot.at, { 0.0f, 0.0f }) <= 28.0f; }),
              "nor is any for a healer");
    }
    {
        Party const party = { { TANK, Role::Tank, { 0.0f, 0.0f } },
                              { WARLOCK, Role::Dealer, { 41.0f, 0.0f } },
                              { HUNTER, Role::Dealer, { 45.0f, 0.0f } } };
        check(Every(BeautySpots(Seen(party, HUNTER)),
                    [](SpreadSpot const& spot) { return Distance(spot.at, { 0.0f, 0.0f }) < 45.0f; }),
              "one that is farther out already is never taken farther");
    }
    check(BeautySpots(Seen({ { TANK, Role::Tank, { 0.0f, 0.0f } },
                             { HEALER, Role::Healer, { 31.3f, 0.0f } },
                             { HUNTER, Role::Dealer, { 37.0f, 0.0f } } },
                           HUNTER))
              .empty(),
          "nothing opens the gap without going farther out: it stays");

    // Without a tank.
    {
        Party party = { { HEALER, Role::Healer, { 0.0f, 0.0f } },
                        { WARLOCK, Role::Dealer, { 30.0f, 0.0f } },
                        { HUNTER, Role::Dealer, { 36.0f, 0.0f } } };
        check(Every(BeautySpots(Seen(party, HUNTER)),
                    [](SpreadSpot const& spot)
                    { return Distance(spot.at, { 0.0f, 0.0f }) <= 38.5f && spot.tankYd == -1.0f; }),
              "no tank: never out of the healer's range");
        party.push_back({ TANK, Role::Tank, { 20.0f, 0.0f } });
        check(Goes(party, HUNTER, { 39.0f, 0.0f }), "with a tank only the tank's distance counts");
        party.back().role = Role::HiddenTank;
        check(BeautySpots(Seen(party, HUNTER)).empty(), "out of sight, too: with no spot nearer to it the bot stays");
    }

    // With a tank it can't see, nobody goes farther out than it is, however near the tank stands.
    for (Role const role : { Role::Dealer, Role::Healer })
    {
        Party const party = { { TANK, Role::HiddenTank, { 0.0f, 0.0f } },
                              { MAGE, Role::Person, { 24.0f, 0.0f } },
                              { HUNTER, role, { 27.0f, 0.0f } } };
        std::string const who = role == Role::Healer ? "a healer" : "a dealer";
        check(Every(BeautySpots(Seen(party, HUNTER)),
                    [](SpreadSpot const& spot) { return Distance(spot.at, { 0.0f, 0.0f }) <= 27.0f; }),
              "a tank out of sight: " + who + " never goes farther out than it is");
        check(Every(BeautySpots(Seen(party, HUNTER)),
                    [](SpreadSpot const& spot) { return same(spot.tankYd, Distance(spot.at, { 0.0f, 0.0f })); }),
              "and a spot knows its distance to that tank, too, for " + who);
    }
    check(Goes({ { WARLOCK, Role::Dealer, { 30.0f, 0.0f } }, { HUNTER, Role::Dealer, { 36.0f, 0.0f } } }, HUNTER,
               { 39.0f, 0.0f }),
          "neither tank nor healer: straight away");
    {
        SpreadScene const scene =
            Seen({ { WARRIOR, Role::Melee, { 31.0f, 0.0f } }, { HEALER, Role::Healer, { 36.0f, 0.0f } } }, HEALER);
        check(Every(BeautySpots(scene), [&](SpreadSpot const& spot) { return Gap(spot.at, scene) <= 9.01f; }),
              "a healer without a tank keeps the nearest member well within reach");
    }

    // On one spot.
    {
        Party party = { { TANK, Role::Tank, { 0.0f, 0.0f } },
                        { HUNTER, Role::Dealer, { 20.0f, 0.0f } },
                        { WARLOCK, Role::Dealer, { 20.0f, 0.0f } } };
        check(Goes(party, HUNTER, { 20.0f, -9.0f }) && Goes(party, WARLOCK, { 20.0f, 9.0f }),
              "two on one spot go to two sides, across the line to the tank");
        std::swap(party[1], party[2]);
        check(Goes(party, HUNTER, { 20.0f, -9.0f }) && Goes(party, WARLOCK, { 20.0f, 9.0f }),
              "whatever the order: the GUID decides");
        party.push_back({ MAGE, Role::Dealer, { 20.0f, 0.0f } });
        Turn(party);
        check(Closest(party) > 12.0f, "three go three ways");
    }

    // Flamebreak knocks back whoever is within 12 yd of her.
    {
        Point const beauty = { 0.0f, 0.0f };
        SpreadScene scene = Seen({ { TANK, Role::Tank, { 3.0f, 0.0f } },
                                   { HUNTER, Role::Dealer, { 15.0f, 0.0f } },
                                   { WARLOCK, Role::Dealer, { 18.0f, 0.0f } } },
                                 HUNTER, beauty);
        check(Every(BeautySpots(scene), [&](SpreadSpot const& spot) { return Distance(spot.at, beauty) >= 13.0f; }),
              "no spot within 13 yd of Beauty");
        scene = Seen({ { TANK, Role::Tank, { -3.0f, 0.0f } },
                       { HUNTER, Role::Dealer, { 10.0f, 0.0f } },
                       { WARLOCK, Role::Dealer, { 13.0f, 0.0f } } },
                     HUNTER, beauty);
        check(Every(BeautySpots(scene), [&](SpreadSpot const& spot) { return Distance(spot.at, beauty) >= 9.99f; }),
              "nor nearer than it is, once it is within them");
        check(Distance(BeautySpots(scene).front().at, beauty) < 12.0f,
              "but it isn't driven out: the widest spot is to its side, still within them");
    }

    // Who goes, the healer or the one beside it.
    {
        auto const beside = [](Role role, std::uint64_t guid)
        {
            Party const party = { { TANK, Role::Tank, { 0.0f, 0.0f } },
                                  { HEALER, Role::Healer, { 20.0f, 0.0f } },
                                  { WARLOCK, role, { 20.0f, 4.0f } } };
            return !BeautySpots(Seen(party, guid)).empty();
        };
        check(!beside(Role::Dealer, HEALER) && beside(Role::Dealer, WARLOCK), "the healer stays, the dealer goes");
        check(beside(Role::Person, HEALER), "beside a person the healer goes: nobody can tell whether they will");
        check(beside(Role::Melee, HEALER), "beside a melee bot the healer goes");
        check(beside(Role::Healer, HEALER) && beside(Role::Healer, WARLOCK), "two healers both go");
        Party const party = { { TANK, Role::Tank, { 0.0f, 0.0f } },
                              { HEALER, Role::Healer, { 20.0f, 0.0f } },
                              { WARLOCK, Role::Dealer, { 20.0f, 4.0f } },
                              { WARRIOR, Role::Melee, { 20.0f, -5.0f } } };
        check(!BeautySpots(Seen(party, HEALER)).empty(), "beside both it goes, since one of them won't");
    }

    if (failed)
    {
        std::cerr << "brc beauty spread: " << failed << " failed\n";
        return 1;
    }
    std::cout << "brc beauty spread: ok\n";
    return 0;
}
