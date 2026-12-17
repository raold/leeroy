// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include <algorithm>
#include <cstdint>
#include <optional>
#include <string>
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
#include "LeeroyEtiquette.h"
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

using namespace Leeroy::Etiquette;

namespace
{
std::optional<std::uint32_t> Dbm(std::string const& text)
{
    auto const signal = ParseDbmPullTimer(text);
    return signal ? std::optional<std::uint32_t>(signal->seconds) : std::nullopt;
}

RitualInputs At(std::uint64_t nowMs)
{
    RitualInputs in;
    in.nowMs = nowMs;
    return in;
}

MarkEnemy Enemy(std::uint64_t guid, float healthPct, float distance = 5.0f, bool boss = false)
{
    MarkEnemy enemy;
    enemy.guid = guid;
    enemy.healthPct = healthPct;
    enemy.distance = distance;
    enemy.boss = boss;
    return enemy;
}

// The icons after a plan is applied the way the core does it: an icon set on a unit clears that unit's other icon.
void Apply(MarkPlan const& plan, MarkFacts& facts)
{
    auto set = [&](std::size_t icon, std::uint64_t unit)
    {
        if (unit)
            for (auto& other : facts.icons)
                if (other == unit)
                    other = 0;
        facts.icons[icon] = unit;
    };
    if (plan.skull)
        set(kSkull, *plan.skull);
    if (plan.cross)
        set(kCross, *plan.cross);
}
}

LEEROY_TEST(Etiquette_SwitchesNeedTheMasterSwitch)
{
    Switches on;
    CHECK(on.Marks() && on.PullTimer() && on.ReadyCheck() && on.Any());
    Switches off = on;
    off.enable = false;
    CHECK(!off.Marks() && !off.PullTimer() && !off.ReadyCheck() && !off.Any());
    Switches some = on;
    some.marks = false;
    some.readyCheck = false;
    CHECK(!some.Marks() && some.PullTimer() && !some.ReadyCheck() && some.Any());
}

LEEROY_TEST(Etiquette_DbmPullTimerParses)
{
    CHECK_EQ(Dbm("DBMv4-PT\t10\t604\tLord Marrowgar").value_or(999), 10u);
    CHECK_EQ(Dbm("DBMv4-PT\t10").value_or(999), 10u);
    CHECK_EQ(Dbm("DBMv4-PT\t15\t631").value_or(999), 15u);
    CHECK_EQ(Dbm("DBMv4-PT\t3").value_or(999), 3u);
    CHECK_EQ(Dbm("DBMv4-PT\t60").value_or(999), 60u);
    CHECK_EQ(Dbm("DBMv4-PT\t61").value_or(999), 61u);         // any count of his is a bar
    CHECK_EQ(Dbm("DBMv4-PT\t120").value_or(999), 120u);
    CHECK_EQ(Dbm("DBMv4-PT\t300").value_or(999), kMaxPullSeconds);   // held 120 s at most
    CHECK_EQ(Dbm("DBMv4-PT\t9999999").value_or(999), kMaxPullSeconds);
    CHECK_EQ(Dbm("DBMv4-PT\t10.5").value_or(999), 10u);
    CHECK_EQ(Dbm("DBMv4-PT\t0").value_or(999), 0u);     // a cancel
    CHECK_EQ(Dbm("DBMv4-PT\t0.0").value_or(999), 0u);
    CHECK_EQ(Dbm("DBMv4-PT\t0\t604").value_or(999), 0u);
}

LEEROY_TEST(Etiquette_DbmPullTimerRefusesMalformedText)
{
    for (std::string const text : {"", "DBMv4-PT", "DBMv4-PT\t", "DBMv4-PT\t\t604", "DBMv4-PT\tabc", "DBMv4-PT\t-5",
             "DBMv4-PT\t+5", "DBMv4-PT\t 10", "DBMv4-PT\t10 ", "DBMv4-PT\t10s", "DBMv4-PT\t10.", "DBMv4-PT\t.5",
             "DBMv4-PT\t1", "DBMv4-PT\t2", "DBMv4-PT\t2.9", "DBMv4-PT\t0.5", "DBMv4-PT\t9999999999",
             "DBMv4-PT\t1e3", "DBMv4-PTX\t10", "DBMv4-PT 10", "dbmv4-pt\t10", "DBMv4-Pizza\t10\tPull in\ttrue",
             "DBMv4-BT\t300", "BigWigs\tPull 10", "\tDBMv4-PT\t10"})
        CHECK(!ParseDbmPullTimer(text));
    std::string withNul("DBMv4-PT\t1", 10);
    withNul += '\0';
    withNul += "0";
    CHECK(!ParseDbmPullTimer(withNul));
}

LEEROY_TEST(Etiquette_BotTimerTextIsWhatHisDbmReads)
{
    CHECK_EQ(DbmPullTimerText(10), std::string("DBMv4-PT\t10"));
    CHECK_EQ(Dbm(DbmPullTimerText(kBotPullSeconds)).value_or(999), kBotPullSeconds);
    CHECK_EQ(Dbm(DbmPullTimerText(0)).value_or(999), 0u);
    CHECK_EQ(BotPullLine(10), std::string("Pulling in 10"));
}

LEEROY_TEST(Etiquette_HisPullTextParses)
{
    CHECK_EQ(ParsePullText("pull in 10").value_or(0), 10u);
    CHECK_EQ(ParsePullText("Pull in 10 sec. (from the boss mod)").value_or(0), 10u);   // a countdown line with a note
    CHECK_EQ(ParsePullText("PULL 8").value_or(0), 8u);
    CHECK_EQ(ParsePullText("pulling in 5s").value_or(0), 5u);
    CHECK_EQ(ParsePullText("  pull in 15 seconds!  ").value_or(0), 15u);
    CHECK_EQ(ParsePullText("pull 3").value_or(0), 3u);
    CHECK_EQ(ParsePullText("pull 61").value_or(0), 61u);
    CHECK_EQ(ParsePullText("pull in 100").value_or(0), 100u);
    CHECK_EQ(ParsePullText("pull in 300 sec").value_or(0), kMaxPullSeconds);
    for (char const* line : {"pull now", "pull now please", "pull in 5 min", "pull in 2", "pull in 1234567890",
             "pull in10", "pullin 10", "pull the boss in 10", "pull in 10 sec (a note", "pull in 10 and go",
             "we pull in 10", "pull", "", "pulling", "pull in -5", "{rt8} heroic pull soon {rt8}"})
        CHECK(!ParsePullText(line));
}

LEEROY_TEST(Etiquette_HisTimerRunsOutOnce)
{
    HisTimer timer;
    CHECK(ApplyPullSignal(timer, {10}, 1000) == TimerChange::Started);
    CHECK(TimerRunning(timer, 10999));
    CHECK(!TimerRanOut(timer, 10999));
    CHECK(!TimerEndedRecently(timer, 10999));
    CHECK(!TimerRunning(timer, 11000));
    CHECK(TimerEndedRecently(timer, 11000));   // before anyone asked whether it ran out
    CHECK(TimerRanOut(timer, 11000));
    CHECK(!TimerRanOut(timer, 11050));
    CHECK(TimerEndedRecently(timer, 11000 + kHisTimerGraceMs - 1));
    CHECK(!TimerEndedRecently(timer, 11000 + kHisTimerGraceMs));
    CHECK(!HisBarHolds(timer, 11000));

    HisTimer restarted;
    ApplyPullSignal(restarted, {10}, 0);
    CHECK(ApplyPullSignal(restarted, {5}, 8000) == TimerChange::Started);
    CHECK(TimerRunning(restarted, 12999));
    CHECK(!TimerRunning(restarted, 13000));
}

LEEROY_TEST(Etiquette_HisCancelHoldsAndClearsAnEarlierEnd)
{
    // A cancel with nothing of his running still counts: it stops a bot's countdown.
    HisTimer idle;
    CHECK(ApplyPullSignal(idle, {0}, 1000) == TimerChange::Cancelled);
    CHECK(HisCancelHolds(idle, 1000) && HisBarHolds(idle, 1000));
    CHECK(HisCancelHolds(idle, 1000 + kHisCancelHoldMs - 1));
    CHECK(!HisCancelHolds(idle, 1000 + kHisCancelHoldMs) && !HisBarHolds(idle, 1000 + kHisCancelHoldMs));

    HisTimer cancelled;
    ApplyPullSignal(cancelled, {10}, 0);
    CHECK(ApplyPullSignal(cancelled, {0}, 4000) == TimerChange::Cancelled);
    CHECK(!TimerRunning(cancelled, 4001));
    CHECK(!TimerEndedRecently(cancelled, 10000));   // a cancel is not an end
    CHECK(!TimerRanOut(cancelled, 20000));
    CHECK(HisCancelHolds(cancelled, 20000));

    // A bar that ran out, then his cancel: the old end no longer counts.
    HisTimer ended;
    ApplyPullSignal(ended, {10}, 0);
    CHECK(TimerRanOut(ended, 10000));
    CHECK(TimerEndedRecently(ended, 12000));
    ApplyPullSignal(ended, {0}, 12000);
    CHECK(!TimerEndedRecently(ended, 13000));
    CHECK(HisCancelHolds(ended, 13000));

    // A new bar ends the cancel's hold and any older end.
    ApplyPullSignal(ended, {8}, 20000);
    CHECK(!HisCancelHolds(ended, 20000) && TimerRunning(ended, 20000) && HisBarHolds(ended, 20000));
    CHECK(!TimerEndedRecently(ended, 20000));
}

LEEROY_TEST(Etiquette_PullTargetPrefersHisSkullThenHisTarget)
{
    CHECK(PickPullTarget(true, true, true) == PullPick::Skull);
    CHECK(PickPullTarget(false, true, true) == PullPick::Selection);
    CHECK(PickPullTarget(false, false, true) == PullPick::NearestBoss);
    CHECK(PickPullTarget(false, false, false) == PullPick::None);
}

LEEROY_TEST(Etiquette_AnswersComeAtAHumanPace)
{
    std::size_t total = 0;
    std::size_t quick = 0;
    for (std::uint64_t seed = 1; seed <= 300; ++seed)
    {
        std::vector<std::uint32_t> delays = AnswerDelaysMs(24, seed);
        CHECK_EQ(delays.size(), std::size_t{24});
        std::sort(delays.begin(), delays.end());
        CHECK(delays.front() >= kAnswerQuickMinMs);
        CHECK(delays.back() <= kAnswerTailMaxMs);
        CHECK(delays.back() - delays.front() >= kAnswerMinSpreadMs);
        for (std::size_t i = 1; i < delays.size(); ++i)
            CHECK(delays[i] - delays[i - 1] >= kAnswerMinGapMs);   // never two on one tick
        total += delays.size();
        quick += static_cast<std::size_t>(std::count_if(delays.begin(), delays.end(),
            [](std::uint32_t d) { return d <= kAnswerQuickMaxMs; }));
    }
    // Most within two seconds, a tail beyond.
    CHECK(quick * 100 >= total * 60);
    CHECK(quick < total);
}

LEEROY_TEST(Etiquette_AnswerDelaysAreSeededAndSpreadForSmallGroups)
{
    CHECK(AnswerDelaysMs(24, 7) == AnswerDelaysMs(24, 7));
    CHECK(AnswerDelaysMs(24, 7) != AnswerDelaysMs(24, 8));
    CHECK(AnswerDelaysMs(0, 1).empty());
    for (std::uint64_t seed = 1; seed <= 300; ++seed)
    {
        auto const one = AnswerDelaysMs(1, seed);
        CHECK(one.size() == 1 && one[0] >= kAnswerQuickMinMs && one[0] <= kAnswerTailMaxMs);
        for (std::size_t count : {std::size_t{2}, std::size_t{4}, std::size_t{39}})
        {
            std::vector<std::uint32_t> delays = AnswerDelaysMs(count, seed);
            std::sort(delays.begin(), delays.end());
            CHECK(delays.back() - delays.front() >= kAnswerMinSpreadMs);
            CHECK(delays.back() <= kAnswerTailMaxMs);
            for (std::size_t i = 1; i < delays.size(); ++i)
                CHECK(delays[i] - delays[i - 1] >= kAnswerMinGapMs);
        }
    }
}

LEEROY_TEST(Etiquette_NotReadyRules)
{
    ReadyFacts ready;
    CHECK(ReadyVerdict(ready) == NotReady::None);
    ReadyFacts dead;
    dead.alive = false;
    dead.nearInitiator = false;
    CHECK(ReadyVerdict(dead) == NotReady::Dead);
    ReadyFacts drinking;
    drinking.usesMana = true;
    drinking.manaPct = 29.0f;
    drinking.drinking = true;
    CHECK(ReadyVerdict(drinking) == NotReady::Drinking);
    ReadyFacts lowNotDrinking = drinking;
    lowNotDrinking.drinking = false;
    CHECK(ReadyVerdict(lowNotDrinking) == NotReady::None);
    ReadyFacts drinkingTopped = drinking;
    drinkingTopped.manaPct = 30.0f;
    CHECK(ReadyVerdict(drinkingTopped) == NotReady::None);
    ReadyFacts rage = drinking;
    rage.usesMana = false;
    CHECK(ReadyVerdict(rage) == NotReady::None);
    ReadyFacts distant;
    distant.nearInitiator = false;
    CHECK(ReadyVerdict(distant) == NotReady::Far);
    CHECK_EQ(std::string(NotReadyCode(NotReady::Drinking)), std::string("drinking"));
    CHECK_EQ(std::string(NotReadyCode(NotReady::None)), std::string("ready"));
}

LEEROY_TEST(Etiquette_ReadyLinesAreRare)
{
    CHECK(SayReadyLine(NotReady::Drinking, false, 1000, 0, 0));
    CHECK(!SayReadyLine(NotReady::None, false, 1000, 0, 0));
    CHECK(!SayReadyLine(NotReady::Drinking, true, 1000, 0, 0));
    CHECK(!SayReadyLine(NotReady::Drinking, false, 1000, 0, kReadyLineChancePct));
    CHECK(!SayReadyLine(NotReady::Dead, false, 1000 + kReadyLineGapMs - 1, 1000, 0));
    CHECK(SayReadyLine(NotReady::Dead, false, 1000 + kReadyLineGapMs, 1000, 0));
    CHECK_EQ(std::string(ReadyLineText(NotReady::Drinking)), std::string("drinking"));
    CHECK(ReadyLineText(NotReady::None).empty());
}

LEEROY_TEST(Etiquette_AllSwitchesOffHoldNothing)
{
    Ritual ritual;
    RitualInputs in = At(1000);
    in.readyCheck = false;
    in.pullTimer = false;
    in.hisTimerRunning = true;
    in.hisCancelHolding = true;
    RitualActions const a = Step(ritual, in);
    CHECK(!a.startReadyCheck && !a.startTimer && !a.sayLine && !a.finishReadyCheck && !a.cancelTimer);
    CHECK(!Holds(ritual));
}

LEEROY_TEST(Etiquette_BotRitualsAreForRaidBossesOnly)
{
    Ritual trash;
    RitualInputs in = At(1000);
    in.boss = false;
    RitualActions a = Step(trash, in);
    CHECK(!a.startReadyCheck && !a.startTimer && !a.sayLine && !Holds(trash));

    Ritual party;
    in = At(1000);
    in.raid = false;
    a = Step(party, in);
    CHECK(!a.startReadyCheck && !a.startTimer && !a.sayLine && !Holds(party));

    // A party's boss pull still waits for his own bar.
    Ritual partyHis;
    in = At(1000);
    in.raid = false;
    in.hisTimerRunning = true;
    Step(partyHis, in);
    CHECK(Holds(partyHis) && partyHis.stage == Stage::HisTimer);
    in = At(9000);
    in.raid = false;
    in.hisTimerEndedRecently = true;
    a = Step(partyHis, in);
    CHECK(!a.startTimer && !a.sayLine && !Holds(partyHis));
}

LEEROY_TEST(Etiquette_OfflineRaidsGetNoRitual)
{
    // Nobody to see a check or a bar: they would only cost time.
    Ritual ritual;
    RitualInputs in = At(1000);
    in.humanPresent = false;
    RitualActions const a = Step(ritual, in);
    CHECK(!a.startReadyCheck && !a.startTimer && !a.sayLine && !Holds(ritual));
}

LEEROY_TEST(Etiquette_RaidHeLeadsGetsOneLineAndTenSeconds)
{
    Ritual ritual;
    RitualInputs in = At(1000);
    in.humanLeads = true;
    RitualActions a = Step(ritual, in);
    CHECK(!a.startReadyCheck && !a.startTimer && a.sayLine);   // no bot check, no bot bar
    CHECK(ritual.stage == Stage::BotTimer && !ritual.timerSent);
    in.nowMs = 1000 + kBotPullSeconds * 1000 - 1;
    a = Step(ritual, in);
    CHECK(Holds(ritual) && !a.sayLine);
    in.nowMs = 1000 + kBotPullSeconds * 1000;
    a = Step(ritual, in);
    CHECK(!Holds(ritual) && !a.cancelTimer);

    // A fight first: nothing to take down, the line was only words.
    Ritual fought;
    in = At(0);
    in.humanLeads = true;
    Step(fought, in);
    in.nowMs = 3000;
    in.fighting = true;
    a = Step(fought, in);
    CHECK(!a.cancelTimer && !Holds(fought));

    // Each line is short and names the count; the wording varies.
    std::vector<std::string> lines;
    for (std::uint32_t roll = 0; roll < 10; ++roll)
    {
        std::string const line = CountdownLine(10, roll);
        CHECK(line.find("10") != std::string::npos && line.size() <= 30);
        if (std::find(lines.begin(), lines.end(), line) == lines.end())
            lines.push_back(line);
    }
    CHECK(lines.size() >= 4);
}

LEEROY_TEST(Etiquette_BotLeadsReadyCheckThenTenSecondBar)
{
    Ritual ritual;
    RitualActions a = Step(ritual, At(1000));
    CHECK(a.startReadyCheck && Holds(ritual) && ritual.stage == Stage::ReadyCheck);
    a = Step(ritual, At(3000));
    CHECK(!a.finishReadyCheck && Holds(ritual));
    RitualInputs in = At(6500);
    in.botsAnswered = true;
    in.humanReady = true;
    a = Step(ritual, in);
    CHECK(a.finishReadyCheck && a.startTimer && !a.sayLine && ritual.stage == Stage::BotTimer);
    CHECK_EQ(ritual.timerEndMs, std::uint64_t{6500 + kBotPullSeconds * 1000});
    a = Step(ritual, At(6500 + kBotPullSeconds * 1000 - 1));
    CHECK(Holds(ritual) && !a.startTimer);
    a = Step(ritual, At(6500 + kBotPullSeconds * 1000));
    CHECK(!Holds(ritual) && !a.cancelTimer);
}

LEEROY_TEST(Etiquette_ReadyCheckWaitsForHimOnlyItsWindow)
{
    Ritual ritual;
    Step(ritual, At(0));
    RitualInputs in = At(kReadyWindowMs - 1);
    in.botsAnswered = true;
    RitualActions a = Step(ritual, in);
    CHECK(!a.finishReadyCheck && ritual.stage == Stage::ReadyCheck);
    in.nowMs = kReadyWindowMs;
    a = Step(ritual, in);
    CHECK(a.finishReadyCheck && a.startTimer);   // he never answered: go on

    Ritual answered;
    Step(answered, At(0));
    in = At(4000);
    in.botsAnswered = true;
    in.humanReady = true;
    a = Step(answered, in);
    CHECK(a.finishReadyCheck && a.startTimer);
}

LEEROY_TEST(Etiquette_HisNotReadyHoldsTheBotPull)
{
    Ritual ritual;
    Step(ritual, At(0));
    RitualInputs in = At(5000);
    in.botsAnswered = true;
    in.humanReady = false;
    RitualActions a = Step(ritual, in);
    CHECK(a.finishReadyCheck && !a.startTimer && ritual.stage == Stage::Grace);
    a = Step(ritual, At(5000 + kNotReadyGraceMs - 1));
    CHECK(!a.startTimer && Holds(ritual));
    a = Step(ritual, At(5000 + kNotReadyGraceMs));
    CHECK(a.startTimer && ritual.stage == Stage::BotTimer);
}

LEEROY_TEST(Etiquette_ReadyCheckOncePerBossAttempt)
{
    Ritual ritual;
    RitualActions a = Step(ritual, At(0));
    CHECK(a.startReadyCheck);
    a = Abandon(ritual);   // the run paused mid-check
    CHECK(a.finishReadyCheck && !a.cancelTimer && ritual.stage == Stage::Start);
    a = Step(ritual, At(60000));
    CHECK(!a.startReadyCheck && a.startTimer);   // the same attempt: only the bar again
    a = Abandon(ritual);
    CHECK(a.cancelTimer);
    NewAttempt(ritual);   // a wipe and a new pull
    a = Step(ritual, At(200000));
    CHECK(a.startReadyCheck);
}

LEEROY_TEST(Etiquette_AFightCallsTheRitualOff)
{
    Ritual ritual;
    RitualInputs in = At(0);
    in.readyCheck = false;
    RitualActions a = Step(ritual, in);
    CHECK(a.startTimer && ritual.stage == Stage::BotTimer);
    in = At(4000);
    in.readyCheck = false;
    in.fighting = true;
    a = Step(ritual, in);
    CHECK(a.cancelTimer && !Holds(ritual));

    Ritual checking;
    Step(checking, At(0));
    in = At(2000);
    in.fighting = true;
    a = Step(checking, in);
    CHECK(a.finishReadyCheck && !a.cancelTimer && !Holds(checking));
}

LEEROY_TEST(Etiquette_HisBarReplacesTheBots)
{
    Ritual ritual;
    Step(ritual, At(0));
    RitualInputs in = At(2000);
    in.hisTimerRunning = true;
    RitualActions a = Step(ritual, in);
    CHECK(a.finishReadyCheck && ritual.stage == Stage::HisTimer && Holds(ritual));
    in = At(5000);
    in.hisTimerRunning = true;
    in.botsAnswered = true;
    a = Step(ritual, in);
    CHECK(!a.startTimer && Holds(ritual));
    in = At(12000);
    in.hisTimerEndedRecently = true;
    a = Step(ritual, in);
    CHECK(!a.startTimer && !Holds(ritual));   // the tank pulls at his zero

    // He counted it down before the bots got there: no check, no bar.
    Ritual counted;
    in = At(0);
    in.hisTimerEndedRecently = true;
    a = Step(counted, in);
    CHECK(!a.startReadyCheck && !a.startTimer && !Holds(counted));

    // With the pull timer switched off his bar is not waited for.
    Ritual offBar;
    in = At(0);
    in.pullTimer = false;
    in.hisTimerRunning = true;
    a = Step(offBar, in);
    CHECK(a.startReadyCheck && offBar.stage == Stage::ReadyCheck);
}

LEEROY_TEST(Etiquette_HisCancelHoldsThePull)
{
    // In a raid a bot leads: mid-check his cancel closes the check and holds; once the hold runs out the attempt
    // (whose check went out) goes on with the bar.
    Ritual raid;
    Step(raid, At(0));
    RitualInputs in = At(3000);
    in.hisCancelHolding = true;
    RitualActions a = Step(raid, in);
    CHECK(a.finishReadyCheck && raid.stage == Stage::HisCancel && Holds(raid));
    in.nowMs = 50000;
    a = Step(raid, in);
    CHECK(!a.startTimer && Holds(raid));
    a = Step(raid, At(63000));
    CHECK(!a.startReadyCheck && a.startTimer && raid.stage == Stage::BotTimer);

    // During the bot's bar: the bar comes down.
    Ritual bar;
    in = At(0);
    in.readyCheck = false;
    Step(bar, in);
    CHECK(bar.stage == Stage::BotTimer && bar.timerSent);
    in = At(4000);
    in.readyCheck = false;
    in.hisCancelHolding = true;
    a = Step(bar, in);
    CHECK(a.cancelTimer && bar.stage == Stage::HisCancel && Holds(bar));

    // During the tank's line in a raid he leads: nothing to take down, the pull holds.
    Ritual line;
    in = At(0);
    in.humanLeads = true;
    Step(line, in);
    in.nowMs = 4000;
    in.hisCancelHolding = true;
    a = Step(line, in);
    CHECK(!a.cancelTimer && line.stage == Stage::HisCancel && Holds(line));
    in.nowMs = 70000;
    in.hisCancelHolding = false;
    a = Step(line, in);
    CHECK(a.sayLine && line.stage == Stage::BotTimer);

    // In a party: his bar, then his cancel, holds; after the hold the pull goes (a party has no bot countdown).
    Ritual party;
    in = At(0);
    in.raid = false;
    in.hisTimerRunning = true;
    Step(party, in);
    in = At(3000);
    in.raid = false;
    in.hisCancelHolding = true;
    a = Step(party, in);
    CHECK(party.stage == Stage::HisCancel && Holds(party));
    in = At(63000);
    in.raid = false;
    a = Step(party, in);
    CHECK(!a.startTimer && !a.sayLine && !Holds(party));

    // A new bar of his during the hold: wait for it, and go at its zero.
    Ritual again;
    in = At(0);
    in.hisCancelHolding = true;
    a = Step(again, in);
    CHECK(!a.startReadyCheck && again.stage == Stage::HisCancel);   // his cancel came before the pull
    in = At(5000);
    in.hisTimerRunning = true;
    Step(again, in);
    CHECK(again.stage == Stage::HisTimer);
    in = At(15000);
    in.hisTimerEndedRecently = true;
    Step(again, in);
    CHECK(!Holds(again));

    // He engages: the hold ends with the fight.
    Ritual engaged;
    in = At(0);
    in.hisCancelHolding = true;
    Step(engaged, in);
    in.nowMs = 2000;
    in.fighting = true;
    Step(engaged, in);
    CHECK(!Holds(engaged));

    // Before the pull, then the hold runs out: the attempt's ready check comes first.
    Ritual early;
    in = At(0);
    in.hisCancelHolding = true;
    Step(early, in);
    a = Step(early, At(61000));
    CHECK(a.startReadyCheck && early.stage == Stage::ReadyCheck);
}

LEEROY_TEST(Etiquette_EachRitualHasItsOwnSwitch)
{
    Ritual barOnly;
    RitualInputs in = At(0);
    in.readyCheck = false;
    RitualActions a = Step(barOnly, in);
    CHECK(!a.startReadyCheck && a.startTimer);

    Ritual checkOnly;
    in = At(0);
    in.pullTimer = false;
    a = Step(checkOnly, in);
    CHECK(a.startReadyCheck && !a.startTimer);
    in = At(3000);
    in.pullTimer = false;
    in.botsAnswered = true;
    in.humanReady = true;
    a = Step(checkOnly, in);
    CHECK(a.finishReadyCheck && !a.startTimer && !Holds(checkOnly));

    Ritual lineOff;
    in = At(0);
    in.humanLeads = true;
    in.pullTimer = false;
    a = Step(lineOff, in);
    CHECK(!a.sayLine && !a.startReadyCheck && !Holds(lineOff));
}

LEEROY_TEST(Etiquette_TankMarksAPackSkullAndCross)
{
    MarkMemory memory;
    MarkFacts facts;
    facts.enemies = {Enemy(11, 100.0f, 4.0f), Enemy(12, 80.0f, 9.0f), Enemy(13, 90.0f, 3.0f)};
    facts.tankTarget = 13;
    MarkPlan plan = PlanMarks(facts, memory);
    CHECK(plan.skull && *plan.skull == 13);    // the tank's own target first
    CHECK(plan.cross && *plan.cross == 12);    // then the next to die
    CHECK_EQ(std::string(plan.reason), std::string("pack"));
    Apply(plan, facts);

    // Shown as planned: nothing to change.
    plan = PlanMarks(facts, memory);
    CHECK(!plan.skull && !plan.cross);

    // The skull dies: the cross becomes the skull, the last one the cross.
    facts.enemies = {Enemy(11, 100.0f), Enemy(12, 60.0f)};
    facts.icons[kSkull] = 0;
    facts.tankTarget = 11;
    plan = PlanMarks(facts, memory);
    CHECK(plan.skull && *plan.skull == 12);
    CHECK(plan.cross && *plan.cross == 11);
    Apply(plan, facts);
    CHECK_EQ(facts.icons[kSkull], std::uint64_t{12});
    CHECK_EQ(facts.icons[kCross], std::uint64_t{11});

    // One left: it keeps the skull, no cross.
    facts.enemies = {Enemy(11, 70.0f)};
    facts.icons[kSkull] = 0;
    plan = PlanMarks(facts, memory);
    CHECK(plan.skull && *plan.skull == 11);
    Apply(plan, facts);
    CHECK_EQ(facts.icons[kCross], std::uint64_t{0});
}

LEEROY_TEST(Etiquette_SingleTrashAndCrowdControlGetNoMarks)
{
    MarkMemory memory;
    MarkFacts facts;
    facts.enemies = {Enemy(21, 100.0f)};
    MarkPlan plan = PlanMarks(facts, memory);
    CHECK(!plan.skull && !plan.cross);

    MarkEnemy sheep = Enemy(22, 10.0f);
    sheep.crowdControlled = true;
    facts.enemies = {Enemy(21, 100.0f), sheep};
    plan = PlanMarks(facts, memory);
    CHECK(!plan.skull && !plan.cross);   // one free mob is no pack

    facts.enemies = {Enemy(21, 100.0f), sheep, Enemy(23, 50.0f)};
    plan = PlanMarks(facts, memory);
    CHECK(plan.skull && *plan.skull == 23 && plan.cross && *plan.cross == 21);   // the sheep is never marked
}

LEEROY_TEST(Etiquette_HisMarksWin)
{
    MarkMemory memory;
    MarkFacts facts;
    facts.enemies = {Enemy(31, 100.0f), Enemy(32, 90.0f)};
    facts.icons[0] = 31;   // his star
    MarkPlan plan = PlanMarks(facts, memory);
    CHECK(!plan.skull && !plan.cross && memory.standDown);
    facts.icons[0] = 0;
    plan = PlanMarks(facts, memory);
    CHECK(!plan.skull && !plan.cross);   // hands off for the rest of the fight
    EndFight(memory);

    // His skull on a mob: never moved, never cleared.
    MarkMemory fresh;
    MarkFacts his;
    his.enemies = {Enemy(31, 100.0f), Enemy(32, 20.0f)};
    his.icons[kSkull] = 31;
    plan = PlanMarks(his, fresh);
    CHECK(!plan.skull && !plan.cross);

    // He marked lately, even with every icon gone since.
    MarkMemory lately;
    MarkFacts hisLately;
    hisLately.enemies = {Enemy(31, 100.0f), Enemy(32, 20.0f)};
    hisLately.hisMark = true;
    plan = PlanMarks(hisLately, lately);
    CHECK(!plan.skull && !plan.cross);
    CHECK_EQ(std::string(plan.reason), std::string("his"));

    // He cleared our skull while its mob still fights: ours stays off.
    MarkMemory ours;
    MarkFacts cleared;
    cleared.enemies = {Enemy(41, 100.0f), Enemy(42, 90.0f)};
    cleared.tankTarget = 41;
    plan = PlanMarks(cleared, ours);
    Apply(plan, cleared);
    cleared.icons[kSkull] = 0;
    plan = PlanMarks(cleared, ours);
    CHECK(!plan.skull && !plan.cross && ours.standDown);
}

LEEROY_TEST(Etiquette_BossAloneGetsTheSkullAddsTakeItOff)
{
    MarkMemory memory;
    MarkFacts facts;
    facts.enemies = {Enemy(51, 100.0f, 5.0f, true)};
    MarkPlan plan = PlanMarks(facts, memory);
    CHECK(plan.skull && *plan.skull == 51 && !plan.cross);
    CHECK_EQ(std::string(plan.reason), std::string("boss"));
    Apply(plan, facts);

    facts.enemies.push_back(Enemy(52, 100.0f));
    plan = PlanMarks(facts, memory);
    CHECK(plan.skull && *plan.skull == 0);   // our skull comes off the boss: the raid's own targeting decides
    CHECK(memory.standDown);
    Apply(plan, facts);
    facts.enemies.pop_back();
    plan = PlanMarks(facts, memory);
    CHECK(!plan.skull && !plan.cross);   // not again this fight

    // A raid strategy's skull on an add: someone else's.
    MarkMemory strategy;
    MarkFacts council;
    council.enemies = {Enemy(51, 100.0f, 5.0f, true), Enemy(53, 100.0f)};
    council.icons[kSkull] = 53;
    plan = PlanMarks(council, strategy);
    CHECK(!plan.skull && !plan.cross && strategy.standDown);
}

LEEROY_TEST(Etiquette_OurOwnLeftoverMarkIsNotSomeoneElses)
{
    MarkMemory memory;
    MarkFacts facts;
    facts.enemies = {Enemy(61, 100.0f), Enemy(62, 90.0f)};
    facts.tankTarget = 61;
    MarkPlan plan = PlanMarks(facts, memory);
    Apply(plan, facts);
    EndFight(memory);   // the pack reset and walked home, marks still on

    facts.enemies = {Enemy(61, 100.0f), Enemy(62, 90.0f), Enemy(63, 40.0f)};
    plan = PlanMarks(facts, memory);
    CHECK(!memory.standDown);
    CHECK(!plan.skull);                           // the skull stays on its mob
    CHECK(!plan.cross);                           // and so does the cross
}

LEEROY_TEST(Etiquette_UnseenIconsAreSomeoneElses)
{
    CHECK_EQ(IconUnit(0, false, false, 0), std::uint64_t{0});
    CHECK_EQ(IconUnit(71, true, false, 0), std::uint64_t{0});    // known dead: free
    CHECK_EQ(IconUnit(71, true, true, 0), std::uint64_t{71});
    CHECK_EQ(IconUnit(71, false, false, 0), std::uint64_t{71});  // unseen: still his

    MarkMemory memory;
    MarkFacts facts;
    facts.enemies = {Enemy(72, 100.0f), Enemy(73, 90.0f)};
    facts.tankTarget = 72;
    facts.icons[kSkull] = IconUnit(79, false, false, 5000);   // his skull on a mob the tank cannot see
    MarkPlan plan = PlanMarks(facts, memory);
    CHECK(!plan.skull && !plan.cross && memory.standDown);

    // Our own skull on a mob gone out of sight is still ours.
    MarkMemory ours;
    ours.skull = 79;
    MarkFacts seen;
    seen.enemies = {Enemy(72, 100.0f), Enemy(73, 90.0f)};
    seen.tankTarget = 72;
    seen.icons[kSkull] = IconUnit(79, false, false, 5000);
    plan = PlanMarks(seen, ours);
    CHECK(!ours.standDown && plan.skull && *plan.skull == 72);
}

LEEROY_TEST(Etiquette_SkullAtHisZeroNeverOverHisMarks)
{
    SkullFacts bare;
    bare.target = 81;
    CHECK(SkullFree(bare));                       // no skull up
    SkullFacts already = bare;
    already.skull = 81;
    already.hisMarkRecent = true;
    CHECK(SkullFree(already));                    // his own skull on it: nothing to change
    SkullFacts ours = bare;
    ours.skull = 82;
    ours.ours = 82;
    ours.skullResolved = ours.skullAlive = true;
    CHECK(SkullFree(ours));
    SkullFacts dead = bare;
    dead.skull = 83;
    dead.skullResolved = true;
    CHECK(SkullFree(dead));                       // his skull on a dead mob is spent
    SkullFacts his = bare;
    his.skull = 84;
    his.skullResolved = his.skullAlive = true;
    CHECK(!SkullFree(his));
    SkullFacts unseen = bare;
    unseen.skull = 85;
    CHECK(!SkullFree(unseen));                    // a skull on a unit the tank cannot see is his
    SkullFacts marked = bare;
    marked.targetHasOtherIcon = true;             // his cross on the target: the core would clear it
    CHECK(!SkullFree(marked));
    SkullFacts lately = bare;
    lately.hisMarkRecent = true;
    CHECK(!SkullFree(lately));
    SkullFacts none;
    CHECK(!SkullFree(none));
}

LEEROY_TEST(Etiquette_UnseenIconsAreHisOnlyForAWhile)
{
    CHECK_EQ(IconUnit(71, false, false, kUnseenIconMs - 1), std::uint64_t{71});
    CHECK_EQ(IconUnit(71, false, false, kUnseenIconMs), std::uint64_t{0});   // a corpse long gone: free again

    // His stale skull out of sight for two minutes no longer stands the marks down.
    MarkMemory memory;
    MarkFacts facts;
    facts.enemies = {Enemy(72, 100.0f), Enemy(73, 90.0f)};
    facts.tankTarget = 72;
    facts.icons[kSkull] = IconUnit(79, false, false, kUnseenIconMs);
    MarkPlan const plan = PlanMarks(facts, memory);
    CHECK(!memory.standDown && plan.skull && *plan.skull == 72);

    // Nor does it refuse the skull at his zero.
    SkullFacts stale;
    stale.target = 81;
    stale.skull = 85;
    stale.skullUnseenMs = kUnseenIconMs - 1;
    CHECK(!SkullFree(stale));
    stale.skullUnseenMs = kUnseenIconMs;
    CHECK(SkullFree(stale));
}

LEEROY_TEST(Etiquette_HisSelfBotIsNotABot)
{
    CHECK(CountsAsBot(true, 5, 1));
    CHECK(!CountsAsBot(true, 1, 1));    // his own character with a self-bot AI is still him
    CHECK(!CountsAsBot(false, 5, 1));
}

LEEROY_TEST(Etiquette_APatrolFightRearmsTheBossPull)
{
    // A patrol reaches the leader during the countdown: released, but the boss never fought.
    Ritual ritual;
    Step(ritual, At(0));
    RitualInputs in = At(4000);
    in.botsAnswered = true;
    in.humanReady = true;
    Step(ritual, in);
    CHECK(ritual.stage == Stage::BotTimer);
    in = At(6000);
    in.fighting = true;
    RitualActions a = Step(ritual, in);
    CHECK(a.cancelTimer && !Holds(ritual) && ritual.doneByFight);
    CHECK(!RearmAfterFight(ritual, false, true));   // still fighting
    CHECK(RearmAfterFight(ritual, false, false));
    CHECK(ritual.stage == Stage::Start && ritual.readyCheckSent);
    a = Step(ritual, At(20000));
    CHECK(!a.startReadyCheck && a.startTimer);       // the countdown again, no second check

    // The boss joined the fight: that is an attempt, not a patrol.
    Ritual boss;
    Step(boss, At(0));
    in = At(2000);
    in.fighting = true;
    Step(boss, in);
    CHECK(!RearmAfterFight(boss, true, false));

    // A countdown that ran out is a pull that went: nothing to rearm.
    Ritual pulled;
    in = At(0);
    in.readyCheck = false;
    Step(pulled, in);
    Step(pulled, At(kBotPullSeconds * 1000));
    CHECK(!Holds(pulled) && !RearmAfterFight(pulled, false, false));
}

LEEROY_TEST(Etiquette_AFightSpendsHisCancel)
{
    // He cancels the pull, then a patrol reaches the leader: the fight releases the ritual and spends his cancel with
    // it, so once the patrol is down the boss pull gets its countdown, not his cancel's hold again.
    HisTimer timer;
    Ritual ritual;
    Step(ritual, At(0));                                // the ready check
    ApplyPullSignal(timer, {0}, 2000);                  // his /dbm pull 0
    RitualInputs in = At(3000);
    in.hisCancelHolding = HisCancelHolds(timer, in.nowMs);
    Stage before = ritual.stage;
    Step(ritual, in);
    CHECK(ritual.stage == Stage::HisCancel);
    CHECK(!FightSpendsCancel(before, ritual, timer) && HisCancelHolds(timer, 3000));   // no fight: it stands
    in = At(8000);
    in.fighting = true;
    in.hisCancelHolding = HisCancelHolds(timer, in.nowMs);
    before = ritual.stage;
    Step(ritual, in);
    CHECK(!Holds(ritual) && ritual.doneByFight);
    CHECK(FightSpendsCancel(before, ritual, timer));
    CHECK(!HisCancelHolds(timer, 8000) && !HisBarHolds(timer, 8000));
    CHECK(RearmAfterFight(ritual, false, false));
    in = At(20000);                                     // well inside kHisCancelHoldMs of his cancel
    in.hisCancelHolding = HisCancelHolds(timer, in.nowMs);
    RitualActions a = Step(ritual, in);
    CHECK(ritual.stage != Stage::HisCancel);
    CHECK(!a.startReadyCheck && a.startTimer && ritual.stage == Stage::BotTimer);

    // Only the step a fight ends spends it: not a ritual already done, not a countdown that ran out, and with no
    // cancel there is nothing to spend.
    HisTimer kept;
    ApplyPullSignal(kept, {0}, 1000);
    Ritual done;
    done.stage = Stage::Done;
    done.doneByFight = true;
    CHECK(!FightSpendsCancel(Stage::Done, done, kept) && HisCancelHolds(kept, 2000));
    Ritual ranOut;
    in = At(0);
    in.readyCheck = false;
    Step(ranOut, in);
    before = ranOut.stage;
    Step(ranOut, At(kBotPullSeconds * 1000));
    CHECK(!Holds(ranOut) && !FightSpendsCancel(before, ranOut, kept) && HisCancelHolds(kept, 2000));
    HisTimer none;
    Ritual fought;
    Step(fought, At(0));
    in = At(1000);
    in.fighting = true;
    before = fought.stage;
    Step(fought, in);
    CHECK(fought.doneByFight && !FightSpendsCancel(before, fought, none) && none.cancelledMs == 0);
}
