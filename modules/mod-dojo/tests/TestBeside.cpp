// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The cases of a raise beside the owner (src/Lib/DojoBeside.h).

#include "TestHarness.h"
#include "DojoBeside.h"

#include <string>
#include <vector>

using namespace Dojo::Beside;

namespace
{
std::string Joined(std::vector<std::string> const& lines)
{
    std::string all;
    for (std::string const& line : lines)
        all += (all.empty() ? "" : "|") + line;
    return all;
}

Plan const Any{ Case::Beside, "beside", { "a", "b", "c", "d" }, 390000 };
Member Dead(uint32_t guid) { return { guid, false, false, true, 645, 0, 0, 20.0f, 0.0f }; }
Member Ghost(uint32_t guid) { return { guid, false, true, true, 0, 0, 0, 0.0f, 0.0f }; }
Member Up(uint32_t guid, bool landed = true) { return { guid, true, false, landed, 645, 50, 49, 2.5f, -0.25f }; }
}

DOJO_TEST(BesideStartNamesACaseAndAToken)
{
    for (char const* word : { "told", "beside", "off", "boss", "ankh", "wipe" })
    {
        std::optional<Start> const start = ParseStart(std::string(word) + " abc-1");
        CHECK(start && start->plan && std::string(start->plan->word) == word && start->token == "abc-1");
    }
    for (char const* bad : { "", "told", "told ", " told abc", "told abc def", "told ABC", "other abc", "told abc ",
                             "told a_c" })
        CHECK(!ParseStart(bad));
    CHECK(!ParseStart("told " + std::string(65, 'a')));
    CHECK(ParseStart("told " + std::string(64, 'a')).has_value());
}

DOJO_TEST(BesideOnlyTheSecondCanRaise)
{
    for (char const* word : { "told", "beside", "off", "boss", "ankh", "wipe" })
    {
        Plan const* plan = PlanOf(word);
        CHECK(plan != nullptr);
        if (!plan)
            continue;
        CHECK_EQ(std::string(plan->party[1]), std::string(plan->which == Case::Ankh ? "Dojohealc" : "Dojohealb"));
        CHECK_EQ(std::string(plan->party[0]), std::string("Dojoguard"));
        CHECK_EQ(std::string(plan->party[2]), std::string("Dojodpsa"));
        CHECK_EQ(std::string(plan->party[3]), std::string("Dojodpsd"));
    }
}

DOJO_TEST(BesideWatchesAsLongAsTheRuleAsks)
{
    auto const watched = [](char const* word) { return PlanOf(word) ? PlanOf(word)->watchMs : 0u; };
    CHECK_EQ(watched("told"), 720000u);
    CHECK_EQ(watched("beside"), 390000u);  // 75 s for the line, then 5 min for a second one
    CHECK_EQ(watched("boss"), 390000u);
    CHECK_EQ(watched("off"), 310000u);
    CHECK_EQ(watched("ankh"), 200000u);
    CHECK_EQ(watched("wipe"), 310000u);
}

DOJO_TEST(BesideTheClockStartsWhenTheConditionIsMet)
{
    Watch watch(Any);
    CHECK_EQ(Joined(watch.Read(0, false, { Dead(7) })), std::string());
    CHECK(!watch.Done(900000));
    CHECK_EQ(Joined(watch.Read(5000, true, { Dead(7) })), std::string("dojo_beside met ms=5000"));
    CHECK_EQ(Joined(watch.Read(5050, true, { Dead(7) })), std::string());
    CHECK_EQ(Joined(watch.Read(6000, false, { Dead(7) })), std::string("dojo_beside broken ms=6000"));
    CHECK_EQ(Joined(watch.Read(7000, true, { Dead(7) })), std::string("dojo_beside met ms=7000"));
    CHECK(!watch.Done(396999));
    CHECK(watch.Done(397000));
}

DOJO_TEST(BesideARaiseIsWrittenOnItsTickAndReadWhereItLands)
{
    Watch watch(Any);
    watch.Read(0, true, { Dead(7), Dead(8) });
    CHECK_EQ(Joined(watch.Read(61000, true, { Up(7, false), Dead(8) })),
             std::string("dojo_beside up guid=7 ms=61000 map=645 ghost=0"));
    CHECK_EQ(Joined(watch.Read(61050, true, { Up(7), Dead(8) })),
             std::string("dojo_beside stands guid=7 ms=61050 map=645 dist=2.50 above=-0.25 hp=50 mp=49"));
    CHECK_EQ(Joined(watch.Read(61100, true, { Up(7), Dead(8) })), std::string());
    CHECK_EQ(Joined(watch.Read(62100, true, { Up(7), Up(8) })),
             std::string("dojo_beside up guid=8 ms=62100 map=645 ghost=0|"
                         "dojo_beside stands guid=8 ms=62100 map=645 dist=2.50 above=-0.25 hp=50 mp=49"));
    CHECK_EQ(Joined(watch.Read(70000, true, { Dead(7), Up(8) })),
             std::string("dojo_beside down guid=7 ms=70000 map=645"));
    CHECK_EQ(Joined(watch.Read(80000, true, { Up(7), Up(8) })),
             std::string("dojo_beside up guid=7 ms=80000 map=645 ghost=0|"
                         "dojo_beside stands guid=7 ms=80000 map=645 dist=2.50 above=-0.25 hp=50 mp=49"));
}

DOJO_TEST(BesideAReleaseIsWrittenAndTheRaiseSaysItWasAGhost)
{
    Watch watch(Any);
    watch.Read(0, true, { Dead(7) });
    CHECK_EQ(Joined(watch.Read(3000, true, { Ghost(7) })), std::string("dojo_beside released guid=7 ms=3000 map=0"));
    CHECK_EQ(Joined(watch.Read(3050, true, { Ghost(7) })), std::string());
    CHECK_EQ(Joined(watch.Read(60500, true, { Up(7) })),
             std::string("dojo_beside up guid=7 ms=60500 map=645 ghost=1|"
                         "dojo_beside stands guid=7 ms=60500 map=645 dist=2.50 above=-0.25 hp=50 mp=49"));
}

DOJO_TEST(BesideTheEndSaysWhereEachOneIs)
{
    Watch watch(Any);
    watch.Read(0, true, { Dead(7), Dead(8), Up(9) });
    watch.Read(1000, true, { Up(7), Ghost(8), Up(9) });
    CHECK_EQ(Joined(watch.Last(310000)), std::string("dojo_beside last guid=7 ms=310000 alive=1 map=645|"
                                                     "dojo_beside last guid=8 ms=310000 alive=0 map=0|"
                                                     "dojo_beside last guid=9 ms=310000 alive=1 map=645"));
}

DOJO_TEST(BesideOneWhoNeverDiedHasNoLine)
{
    Watch watch(Any);
    CHECK_EQ(Joined(watch.Read(0, false, { Up(9), Dead(7) })), std::string());
    CHECK_EQ(Joined(watch.Read(50, false, { Up(9), Dead(7) })), std::string());
}

DOJO_TEST(BesideAWalkToAnotherMapIsWritten)
{
    Watch watch(Any);
    Member there = Up(7);
    there.map = 0;
    watch.Read(0, true, { Ghost(7) });
    watch.Read(1000, true, { there });
    CHECK_EQ(Joined(watch.Read(2000, true, { Up(7, false) })), std::string());
    CHECK_EQ(Joined(watch.Read(3000, true, { there })), std::string());
}

DOJO_TEST(BesideAWalkBackIntoTheDungeonIsWrittenOnceItLands)
{
    Watch watch(Any);
    Member outside = Up(7);
    outside.map = 0;
    watch.Read(0, true, { Ghost(7) });
    watch.Read(1000, true, { outside });
    CHECK_EQ(Joined(watch.Read(2000, true, { Up(7, false) })), std::string());
    CHECK_EQ(Joined(watch.Read(2050, true, { Up(7) })), std::string("dojo_beside moved guid=7 ms=2050 map=645"));
    CHECK_EQ(Joined(watch.Read(2100, true, { Up(7) })), std::string());
}
