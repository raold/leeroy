// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyEtiquette.h"

#include <algorithm>
#include <numeric>
#include <tuple>

namespace Leeroy::Etiquette
{
namespace
{
bool IsDigit(char c) { return c >= '0' && c <= '9'; }

char Lower(char c) { return c >= 'A' && c <= 'Z' ? static_cast<char>(c - 'A' + 'a') : c; }

std::uint64_t SplitMix(std::uint64_t& state)
{
    std::uint64_t z = (state += 0x9E3779B97F4A7C15ull);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
    return z ^ (z >> 31);
}

std::uint32_t Uniform(std::uint64_t& state, std::uint32_t low, std::uint32_t high)
{
    return low + static_cast<std::uint32_t>(SplitMix(state) % (static_cast<std::uint64_t>(high - low) + 1));
}

// A plain decimal count, at most nine digits, with an optional fraction of at most six: the integer part, and
// whether the fraction is above zero. Nothing else.
struct Count
{
    std::uint32_t whole = 0;
    bool fraction = false;
};

std::optional<Count> ReadCount(std::string_view text)
{
    std::size_t i = 0;
    Count count;
    while (i < text.size() && IsDigit(text[i]))
    {
        if (i == 9)
            return std::nullopt;
        count.whole = count.whole * 10 + static_cast<std::uint32_t>(text[i] - '0');
        ++i;
    }
    if (i == 0)
        return std::nullopt;
    if (i == text.size())
        return count;
    if (text[i] != '.' || i + 1 == text.size())
        return std::nullopt;
    for (std::size_t j = i + 1; j < text.size(); ++j)
    {
        if (!IsDigit(text[j]) || j - i > 6)
            return std::nullopt;
        if (text[j] != '0')
            count.fraction = true;
    }
    return count;
}

// A tiny cursor over a lower-cased line.
struct Cursor
{
    std::string_view text;
    std::size_t at = 0;

    void Spaces()
    {
        while (at < text.size() && text[at] == ' ')
            ++at;
    }
    bool Word(std::string_view word)
    {
        if (text.substr(at, word.size()) != word)
            return false;
        at += word.size();
        return true;
    }
    bool End() const { return at == text.size(); }
};

bool Contains(std::vector<MarkEnemy> const& pool, std::uint64_t guid)
{
    return guid && std::any_of(pool.begin(), pool.end(), [&](MarkEnemy const& e) { return e.guid == guid; });
}

// Lowest health first (the next to die), then the nearest to the tank, then the lowest GUID: always the same pick.
std::uint64_t Best(std::vector<MarkEnemy> const& pool)
{
    MarkEnemy const* best = nullptr;
    for (MarkEnemy const& e : pool)
        if (!best || std::tie(e.healthPct, e.distance, e.guid) < std::tie(best->healthPct, best->distance, best->guid))
            best = &e;
    return best ? best->guid : 0;
}
}

std::optional<PullSignal> ParseDbmPullTimer(std::string_view addonText)
{
    if (addonText.size() <= kDbmPullPrefix.size() || addonText.substr(0, kDbmPullPrefix.size()) != kDbmPullPrefix
        || addonText[kDbmPullPrefix.size()] != '\t')
        return std::nullopt;
    std::string_view body = addonText.substr(kDbmPullPrefix.size() + 1);
    std::size_t const tab = body.find('\t');
    std::optional<Count> const count = ReadCount(tab == std::string_view::npos ? body : body.substr(0, tab));
    if (!count)
        return std::nullopt;
    if (count->whole == 0)
        return count->fraction ? std::nullopt : std::optional<PullSignal>(PullSignal{0});
    if (count->whole < kMinPullSeconds)
        return std::nullopt;
    return PullSignal{std::min(count->whole, kMaxPullSeconds)};
}

std::string DbmPullTimerText(std::uint32_t seconds)
{
    return std::string(kDbmPullPrefix) + "\t" + std::to_string(seconds);
}

std::optional<std::uint32_t> ParsePullText(std::string_view line)
{
    if (line.size() > 120)
        return std::nullopt;
    std::string lowered(line);
    for (char& c : lowered)
        c = Lower(c == '\t' ? ' ' : c);
    while (!lowered.empty() && lowered.back() == ' ')
        lowered.pop_back();
    Cursor cur{lowered};
    cur.Spaces();
    if (!cur.Word("pulling") && !cur.Word("pull"))
        return std::nullopt;
    std::size_t const afterVerb = cur.at;
    cur.Spaces();
    if (cur.at == afterVerb)
        return std::nullopt;   // "pullin" and the like
    std::size_t const beforeIn = cur.at;
    if (cur.Word("in"))
    {
        std::size_t const afterIn = cur.at;
        cur.Spaces();
        if (cur.at == afterIn)
            cur.at = beforeIn;   // "in" was the start of something else
    }
    std::uint32_t seconds = 0;
    std::size_t digits = 0;
    while (!cur.End() && IsDigit(lowered[cur.at]) && digits < 10)
    {
        seconds = seconds * 10 + static_cast<std::uint32_t>(lowered[cur.at] - '0');
        ++cur.at;
        ++digits;
    }
    if (digits == 0 || digits > 9)
        return std::nullopt;
    cur.Spaces();
    for (std::string_view unit : {"seconds", "second", "secs", "sec", "s"})
        if (cur.Word(unit))
            break;
    cur.Spaces();
    if (!cur.End() && (lowered[cur.at] == '.' || lowered[cur.at] == '!'))
        ++cur.at;
    cur.Spaces();
    if (!cur.End() && lowered[cur.at] == '(')
    {
        std::size_t const close = lowered.find(')', cur.at);
        if (close == std::string::npos)
            return std::nullopt;
        cur.at = close + 1;
        cur.Spaces();
    }
    if (!cur.End() || seconds < kMinPullSeconds)
        return std::nullopt;
    return std::min(seconds, kMaxPullSeconds);
}

std::string BotPullLine(std::uint32_t seconds)
{
    return "Pulling in " + std::to_string(seconds);
}

std::string CountdownLine(std::uint32_t seconds, std::uint32_t roll)
{
    std::string const n = std::to_string(seconds);
    switch (roll % 5)
    {
        case 0:
            return "pulling in " + n;
        case 1:
            return "Pulling in " + n;
        case 2:
            return "ok, pulling in " + n;
        case 3:
            return n + "s then I pull";
        default:
            return "pull in " + n + ", get ready";
    }
}

TimerChange ApplyPullSignal(HisTimer& timer, PullSignal signal, std::uint64_t nowMs)
{
    timer.endedMs = 0;   // whatever ended before belongs to an older bar
    if (signal.seconds == 0)
    {
        timer.endMs = 0;
        timer.cancelledMs = nowMs ? nowMs : 1;
        return TimerChange::Cancelled;
    }
    timer.endMs = nowMs + static_cast<std::uint64_t>(signal.seconds) * 1000;
    timer.cancelledMs = 0;
    timer.seconds = signal.seconds;
    return TimerChange::Started;
}

bool TimerRunning(HisTimer const& timer, std::uint64_t nowMs)
{
    return timer.endMs != 0 && nowMs < timer.endMs;
}

bool TimerRanOut(HisTimer& timer, std::uint64_t nowMs)
{
    if (timer.endMs == 0 || nowMs < timer.endMs)
        return false;
    timer.endedMs = timer.endMs;
    timer.endMs = 0;
    return true;
}

bool TimerEndedRecently(HisTimer const& timer, std::uint64_t nowMs)
{
    std::uint64_t const ended = timer.endMs != 0 && nowMs >= timer.endMs ? timer.endMs : timer.endedMs;
    return ended != 0 && nowMs >= ended && nowMs - ended < kHisTimerGraceMs;
}

bool HisCancelHolds(HisTimer const& timer, std::uint64_t nowMs)
{
    return timer.cancelledMs != 0 && !TimerRunning(timer, nowMs) && nowMs >= timer.cancelledMs
        && nowMs - timer.cancelledMs < kHisCancelHoldMs;
}

bool HisBarHolds(HisTimer const& timer, std::uint64_t nowMs)
{
    return TimerRunning(timer, nowMs) || HisCancelHolds(timer, nowMs);
}

PullPick PickPullTarget(bool skullOk, bool selectionOk, bool bossOk)
{
    if (skullOk)
        return PullPick::Skull;
    if (selectionOk)
        return PullPick::Selection;
    return bossOk ? PullPick::NearestBoss : PullPick::None;
}

std::vector<std::uint32_t> AnswerDelaysMs(std::size_t count, std::uint64_t seed)
{
    std::uint64_t state = seed;
    std::vector<std::uint32_t> delays(count);
    for (std::uint32_t& delay : delays)
    {
        if (Uniform(state, 0, 99) < kAnswerTailPct)
            delay = Uniform(state, kAnswerQuickMaxMs, kAnswerTailMaxMs);
        else   // two draws averaged: most answers come in the middle of the quick window
            delay = (Uniform(state, kAnswerQuickMinMs, kAnswerQuickMaxMs)
                + Uniform(state, kAnswerQuickMinMs, kAnswerQuickMaxMs)) / 2;
    }
    if (count < 2)
        return delays;

    std::vector<std::size_t> order(count);
    std::iota(order.begin(), order.end(), std::size_t{0});
    std::stable_sort(order.begin(), order.end(), [&](std::size_t a, std::size_t b) { return delays[a] < delays[b]; });
    // Apart by the gap, then back under the tail's end, keeping the gap.
    for (std::size_t k = 1; k < count; ++k)
        delays[order[k]] = std::max(delays[order[k]], delays[order[k - 1]] + kAnswerMinGapMs);
    for (std::size_t k = count; k-- > 0;)
    {
        std::uint32_t const next = k + 1 == count ? kAnswerTailMaxMs + kAnswerMinGapMs : delays[order[k + 1]];
        std::uint32_t const limit = next > kAnswerMinGapMs ? next - kAnswerMinGapMs : 0;
        delays[order[k]] = std::min(delays[order[k]], limit);
    }
    // Spread from the first to the last.
    std::uint32_t& first = delays[order.front()];
    std::uint32_t& last = delays[order.back()];
    if (last - first < kAnswerMinSpreadMs)
    {
        if (first + kAnswerMinSpreadMs <= kAnswerTailMaxMs)
            last = first + kAnswerMinSpreadMs;
        else
            first = last - kAnswerMinSpreadMs;
    }
    return delays;
}

NotReady ReadyVerdict(ReadyFacts const& facts)
{
    if (!facts.alive)
        return NotReady::Dead;
    if (facts.usesMana && facts.manaPct < kNotReadyManaPct && facts.drinking)
        return NotReady::Drinking;
    if (!facts.nearInitiator)
        return NotReady::Far;
    return NotReady::None;
}

char const* NotReadyCode(NotReady verdict)
{
    switch (verdict)
    {
        case NotReady::Dead:
            return "dead";
        case NotReady::Drinking:
            return "drinking";
        case NotReady::Far:
            return "far";
        default:
            return "ready";
    }
}

bool SayReadyLine(NotReady verdict, bool saidThisCheck, std::uint64_t nowMs, std::uint64_t lastLineMs,
    std::uint32_t roll)
{
    if (verdict == NotReady::None || saidThisCheck || roll >= kReadyLineChancePct)
        return false;
    return lastLineMs == 0 || nowMs < lastLineMs || nowMs - lastLineMs >= kReadyLineGapMs;
}

std::string_view ReadyLineText(NotReady verdict)
{
    switch (verdict)
    {
        case NotReady::Dead:
            return "need a rez";
        case NotReady::Drinking:
            return "drinking";
        case NotReady::Far:
            return "omw";
        default:
            return {};
    }
}

namespace
{
// The bot's countdown: a bot raid leader's DBM bar, or (a raid a human leads) the tank's line.
void StartCountdown(Ritual& ritual, RitualInputs const& in, bool countdown, bool botLeads, RitualActions& actions)
{
    ritual.sinceMs = in.nowMs;
    if (!countdown)
    {
        ritual.stage = Stage::Done;
        return;
    }
    if (botLeads)
    {
        actions.startTimer = true;
        ritual.timerSent = true;
    }
    else
        actions.sayLine = true;
    ritual.timerEndMs = in.nowMs + static_cast<std::uint64_t>(kBotPullSeconds) * 1000;
    ritual.stage = Stage::BotTimer;
}

void Close(Ritual& ritual, RitualActions& actions)
{
    if (ritual.stage == Stage::ReadyCheck)
        actions.finishReadyCheck = true;
    if (ritual.stage == Stage::BotTimer && ritual.timerSent)
        actions.cancelTimer = true;
    ritual.timerSent = false;
}
}

RitualActions Step(Ritual& ritual, RitualInputs const& in)
{
    RitualActions actions;
    if (ritual.stage == Stage::Done)
        return actions;
    // Without him in the group nobody sees a ritual: it only costs time.
    bool const botRituals = in.boss && in.raid && in.humanPresent;
    bool const botLeads = botRituals && !in.humanLeads;
    bool const readyCheck = botLeads && in.readyCheck;
    bool const countdown = botRituals && in.pullTimer;
    bool const hisBar = in.pullTimer && in.humanPresent;

    if (in.fighting)
    {
        Close(ritual, actions);
        ritual.stage = Stage::Done;
        ritual.doneByFight = true;
        return actions;
    }
    if (hisBar && in.hisTimerRunning && ritual.stage != Stage::HisTimer)
    {
        // His bar replaces the bot's: DBM drops the old bar itself when a new one comes.
        if (ritual.stage == Stage::ReadyCheck)
            actions.finishReadyCheck = true;
        ritual.timerSent = false;
        ritual.stage = Stage::HisTimer;
        ritual.sinceMs = in.nowMs;
        return actions;
    }
    if (hisBar && in.hisCancelHolding && ritual.stage != Stage::HisCancel)
    {
        // His cancel means wait: whatever was counting down stops, and the pull holds.
        Close(ritual, actions);
        ritual.stage = Stage::HisCancel;
        ritual.sinceMs = in.nowMs;
        return actions;
    }

    switch (ritual.stage)
    {
        case Stage::Start:
            if (hisBar && in.hisTimerEndedRecently)
                ritual.stage = Stage::Done;
            else if (readyCheck && !ritual.readyCheckSent)
            {
                actions.startReadyCheck = true;
                ritual.readyCheckSent = true;
                ritual.stage = Stage::ReadyCheck;
                ritual.sinceMs = in.nowMs;
            }
            else
                StartCountdown(ritual, in, countdown, botLeads, actions);
            break;
        case Stage::ReadyCheck:
        {
            bool const humanDone = !in.humanPresent || in.humanReady.has_value();
            if ((in.botsAnswered && humanDone) || in.nowMs - ritual.sinceMs >= kReadyWindowMs)
            {
                actions.finishReadyCheck = true;
                if (in.humanPresent && in.humanReady == false)
                {
                    ritual.stage = Stage::Grace;
                    ritual.sinceMs = in.nowMs;
                }
                else
                    StartCountdown(ritual, in, countdown, botLeads, actions);
            }
            break;
        }
        case Stage::Grace:
            if (in.nowMs - ritual.sinceMs >= kNotReadyGraceMs)
                StartCountdown(ritual, in, countdown, botLeads, actions);
            break;
        case Stage::BotTimer:
            if (in.nowMs >= ritual.timerEndMs)
            {
                ritual.timerSent = false;
                ritual.stage = Stage::Done;
            }
            break;
        case Stage::HisTimer:
            if (!in.hisTimerRunning)
            {
                if (in.hisTimerEndedRecently)
                    ritual.stage = Stage::Done;
                else   // gone without running out or a cancel (his switch went off): the bot counts down
                    StartCountdown(ritual, in, countdown, botLeads, actions);
            }
            break;
        case Stage::HisCancel:
            if (!in.hisCancelHolding)
            {
                // He started nothing new in time: the ordinary ritual resumes from its start (the ready check,
                // if this attempt has not had one, then the countdown).
                ritual.stage = Stage::Start;
                return Step(ritual, in);
            }
            break;
        case Stage::Done:
            break;
    }
    return actions;
}

RitualActions Abandon(Ritual& ritual)
{
    RitualActions actions;
    if (ritual.stage != Stage::Done)
        Close(ritual, actions);
    ritual.stage = Stage::Start;
    ritual.sinceMs = 0;
    ritual.timerEndMs = 0;
    return actions;
}

void NewAttempt(Ritual& ritual)
{
    ritual = Ritual{};
}

bool RearmAfterFight(Ritual& ritual, bool bossEngaged, bool leaderFighting)
{
    if (ritual.stage != Stage::Done || !ritual.doneByFight || bossEngaged || leaderFighting)
        return false;
    ritual.stage = Stage::Start;
    ritual.sinceMs = 0;
    ritual.timerEndMs = 0;
    ritual.timerSent = false;
    ritual.doneByFight = false;
    return true;
}

bool FightSpendsCancel(Stage before, Ritual const& ritual, HisTimer& timer)
{
    if (before == Stage::Done || ritual.stage != Stage::Done || !ritual.doneByFight || timer.cancelledMs == 0)
        return false;
    timer.cancelledMs = 0;
    return true;
}

char const* StageCode(Stage stage)
{
    switch (stage)
    {
        case Stage::Start:
            return "start";
        case Stage::ReadyCheck:
            return "ready_check";
        case Stage::Grace:
            return "grace";
        case Stage::BotTimer:
            return "bot_timer";
        case Stage::HisTimer:
            return "his_timer";
        case Stage::HisCancel:
            return "his_cancel";
        default:
            return "done";
    }
}

MarkPlan PlanMarks(MarkFacts const& facts, MarkMemory& memory)
{
    MarkPlan plan;
    if (facts.enemies.empty() || memory.standDown)
        return plan;

    // Anyone else's mark: hands off for the fight. Ours are the skull and cross we last set; a mark of ours that
    // someone cleared or moved while its unit still fights is someone else's doing too.
    bool others = facts.hisMark;
    for (std::size_t i = 0; i < kIcons; ++i)
    {
        std::uint64_t const unit = facts.icons[i];
        if (!unit || (i == kSkull && unit == memory.skull) || (i == kCross && unit == memory.cross))
            continue;
        others = true;
    }
    if ((memory.skull && facts.icons[kSkull] != memory.skull && Contains(facts.enemies, memory.skull))
        || (memory.cross && facts.icons[kCross] != memory.cross && Contains(facts.enemies, memory.cross)))
        others = true;
    if (others)
    {
        memory.standDown = true;
        plan.reason = facts.hisMark ? "his" : "others";
        return plan;
    }

    std::uint64_t skull = 0;
    std::uint64_t cross = 0;
    auto const boss = std::find_if(facts.enemies.begin(), facts.enemies.end(),
        [](MarkEnemy const& e) { return e.boss; });
    if (boss != facts.enemies.end())
    {
        if (facts.enemies.size() > 1)
        {
            // A boss with adds, or a council: the raid's own targeting decides; take our boss skull back off.
            memory.standDown = true;
            plan.reason = "adds";
            if (memory.skull && facts.icons[kSkull] == memory.skull)
                plan.skull = 0;
            if (memory.cross && facts.icons[kCross] == memory.cross)
                plan.cross = 0;
            memory.skull = plan.skull ? 0 : memory.skull;
            memory.cross = plan.cross ? 0 : memory.cross;
            return plan;
        }
        skull = boss->guid;
        plan.reason = "boss";
    }
    else
    {
        std::vector<MarkEnemy> pool;
        for (MarkEnemy const& e : facts.enemies)
            if (!e.crowdControlled)
                pool.push_back(e);
        if (!memory.marking && pool.size() < 2)
            return plan;
        memory.marking = true;
        plan.reason = "pack";
        if (Contains(pool, memory.skull))
            skull = memory.skull;
        else if (Contains(pool, memory.cross))
            skull = memory.cross;
        else if (Contains(pool, facts.tankTarget))
            skull = facts.tankTarget;
        else
            skull = Best(pool);
        std::vector<MarkEnemy> rest;
        for (MarkEnemy const& e : pool)
            if (e.guid != skull)
                rest.push_back(e);
        cross = Contains(rest, memory.cross) ? memory.cross : Best(rest);
    }

    if (skull != facts.icons[kSkull])
        plan.skull = skull;
    // Setting the skull on our cross's unit clears that cross in the core, so the cross is planned against it.
    std::uint64_t const crossNow = skull && facts.icons[kCross] == skull ? 0 : facts.icons[kCross];
    if (cross != crossNow)
        plan.cross = cross;
    memory.skull = skull;
    memory.cross = cross;
    return plan;
}

void EndFight(MarkMemory& memory)
{
    memory.marking = false;
    memory.standDown = false;
}

std::uint64_t IconUnit(std::uint64_t guid, bool resolved, bool alive, std::uint64_t unseenMs)
{
    if (!guid)
        return 0;
    if (resolved)
        return alive ? guid : 0;
    return unseenMs < kUnseenIconMs ? guid : 0;
}

bool CountsAsBot(bool hasBotAi, std::uint32_t guid, std::uint32_t humanGuid)
{
    return hasBotAi && guid != humanGuid;
}

bool SkullFree(SkullFacts const& facts)
{
    if (!facts.target)
        return false;
    if (facts.skull == facts.target)
        return true;   // already its skull: nothing to change
    if (facts.hisMarkRecent || facts.targetHasOtherIcon)
        return false;
    if (!facts.skull || facts.skull == facts.ours)
        return true;
    if (!facts.skullResolved)
        return facts.skullUnseenMs >= kUnseenIconMs;   // unseen: his for a while, then spent
    return !facts.skullAlive;
}
}
