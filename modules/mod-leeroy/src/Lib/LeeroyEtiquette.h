// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_ETIQUETTE_H
#define MOD_LEEROY_ETIQUETTE_H

// Raid etiquette: the main tank's skull and cross, pull timers (his DBM bar, and a bot leader's own that his DBM
// shows) and ready checks answered at a human pace. Pure policy, no core types: GUIDs travel as raw uint64, times as
// milliseconds of one steady clock.

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace Leeroy::Etiquette
{
// Leeroy.Etiquette.Enable and its three rituals, each off when Enable is.
struct Switches
{
    bool enable = true;
    bool marks = true;
    bool pullTimer = true;
    bool readyCheck = true;

    bool Marks() const { return enable && marks; }
    bool PullTimer() const { return enable && pullTimer; }
    bool ReadyCheck() const { return enable && readyCheck; }
    bool Any() const { return Marks() || PullTimer() || ReadyCheck(); }
};

// ---------------------------------------------------------------------------------------------------------------
// Pull timers.
//
// The addon message prefix DBM's /dbm pull sends to the raid (or party), read from the owner's installed DBM-Warmane
// as an interop fact: body "<seconds>[\t<map id>[\t<target name>]]". Seconds 0 cancel a running bar; DBM refuses 1
// and 2, and shows a bar only from the raid leader or an assistant. The server sees the message as one text,
// "<prefix>\t<body>".
inline constexpr std::string_view kDbmPullPrefix = "DBMv4-PT";
inline constexpr std::uint32_t kMinPullSeconds = 3;
inline constexpr std::uint32_t kMaxPullSeconds = 120;    // a longer bar of his holds this long, no longer
inline constexpr std::uint32_t kBotPullSeconds = 10;
// After his bar runs out, a boss pull the bots reach within this long goes ahead at once: he has counted it down.
inline constexpr std::uint64_t kHisTimerGraceMs = 30000;

struct PullSignal
{
    std::uint32_t seconds = 0;   // 0 cancels
};

// A DBM pull timer from the addon text, or nullopt for anything else: another prefix, a missing, signed or
// non-numeric count, more than nine digits, a count DBM itself refuses (between 0 and 3), or trailing junk in it.
// Any count from 3 up is his bar; the hold is capped at kMaxPullSeconds.
std::optional<PullSignal> ParseDbmPullTimer(std::string_view addonText);

// The addon text a bot leader sends: "DBMv4-PT\t<seconds>" (no map id, so every DBM shows it; no target name).
std::string DbmPullTimerText(std::uint32_t seconds);

// His own raid or party line "pull in 10", "pull 8", "pulling in 5 sec", and DBM's own raid-warning countdown line
// (the same words with a parenthesised note after them): the seconds, from kMinPullSeconds up and capped at
// kMaxPullSeconds, or nullopt. Minutes, "pull now" and anything else are not a timer.
std::optional<std::uint32_t> ParsePullText(std::string_view line);

// The one raid warning line a bot raid leader says with its bar.
std::string BotPullLine(std::uint32_t seconds);

// The one raid chat line the dungeon-clear tank says before a boss pull in a raid a human leads, where no bot puts
// up a bar: short, and one of a few wordings picked by `roll`.
std::string CountdownLine(std::uint32_t seconds, std::uint32_t roll);

// His cancel (/dbm pull 0) holds a pending pull this long, unless he starts a new bar or a fight starts first.
inline constexpr std::uint64_t kHisCancelHoldMs = 60000;

// His bar for his group.
struct HisTimer
{
    std::uint64_t endMs = 0;         // 0: none running
    std::uint64_t endedMs = 0;       // when the bar ran out (a cancel is not an end); cleared by a new bar or a cancel
    std::uint64_t cancelledMs = 0;   // when he last cancelled; cleared by a new bar or a fight (FightSpendsCancel)
    std::uint32_t seconds = 0;
};

enum class TimerChange : std::uint8_t
{
    None,
    Started,     // a new bar, or a restart
    Cancelled,   // his cancel, whether or not a bar of his was running (it also stops a bot's)
};

TimerChange ApplyPullSignal(HisTimer& timer, PullSignal signal, std::uint64_t nowMs);
bool TimerRunning(HisTimer const& timer, std::uint64_t nowMs);
// True once, on the first call at or after the bar's end; the bar is then over.
bool TimerRanOut(HisTimer& timer, std::uint64_t nowMs);
bool TimerEndedRecently(HisTimer const& timer, std::uint64_t nowMs);
// His cancel still holds pulls (kHisCancelHoldMs, no bar of his running).
bool HisCancelHolds(HisTimer const& timer, std::uint64_t nowMs);
// Either holds a pull: his bar running, or his recent cancel.
bool HisBarHolds(HisTimer const& timer, std::uint64_t nowMs);

// Who the tank pulls when his bar runs out (outside dungeon-clear, which pulls by itself): his skull, else his
// hostile selection, else the nearest boss. Each candidate must be alive, attackable and out of combat.
enum class PullPick : std::uint8_t
{
    None,
    Skull,
    Selection,
    NearestBoss,
};
PullPick PickPullTarget(bool skullOk, bool selectionOk, bool bossOk);

// ---------------------------------------------------------------------------------------------------------------
// Ready checks.
inline constexpr std::uint64_t kReadyWindowMs = 35000;        // the client's own ready check window
inline constexpr std::uint64_t kNotReadyGraceMs = 20000;      // his "not ready" holds a bot-led pull this long
inline constexpr std::uint32_t kAnswerQuickMinMs = 350;
inline constexpr std::uint32_t kAnswerQuickMaxMs = 2000;
inline constexpr std::uint32_t kAnswerTailMaxMs = 6000;
inline constexpr std::uint32_t kAnswerTailPct = 20;           // of answers in the slow tail
inline constexpr std::uint32_t kAnswerMinGapMs = 60;          // never two on the same tick
inline constexpr std::uint32_t kAnswerMinSpreadMs = 1500;     // first to last, from two answers up
inline constexpr float kNotReadyManaPct = 30.0f;
inline constexpr float kReadyRangeYards = 80.0f;

// Delays from the check's start for `count` answers, in answer order of the bots given (not sorted): most within
// kAnswerQuickMaxMs, a tail to kAnswerTailMaxMs, at least kAnswerMinGapMs apart and spread over kAnswerMinSpreadMs.
// The same seed gives the same delays.
std::vector<std::uint32_t> AnswerDelaysMs(std::size_t count, std::uint64_t seed);

enum class NotReady : std::uint8_t
{
    None,       // ready
    Dead,
    Drinking,   // below kNotReadyManaPct mana while drinking
    Far,        // another map, or beyond kReadyRangeYards of whoever started the check
};

struct ReadyFacts
{
    bool alive = true;
    bool usesMana = false;
    float manaPct = 100.0f;
    bool drinking = false;
    bool nearInitiator = true;
};

NotReady ReadyVerdict(ReadyFacts const& facts);
char const* NotReadyCode(NotReady verdict);   // "ready", "dead", "drinking", "far"

// One short line from one not-ready bot, at most one a check and none within kReadyLineGapMs of the last in its
// group; `roll` (0..99) must fall under kReadyLineChancePct. ReadyLineText is the line, empty for a ready answer.
inline constexpr std::uint64_t kReadyLineGapMs = 10 * 60 * 1000;
inline constexpr std::uint32_t kReadyLineChancePct = 50;
bool SayReadyLine(NotReady verdict, bool saidThisCheck, std::uint64_t nowMs, std::uint64_t lastLineMs,
    std::uint32_t roll);
std::string_view ReadyLineText(NotReady verdict);

// ---------------------------------------------------------------------------------------------------------------
// A dungeon-clear boss pull (its engage, through its pull gate), only with him in the group to see it:
// - a raid a bot leads: a ready check at most once per boss attempt (his "not ready" waits kNotReadyGraceMs, and
//   nobody waits for him beyond the check's window), then a kBotPullSeconds DBM bar with one raid warning;
// - a raid a human leads: no ready check and no bar, never waiting on him: the tank says one countdown line and
//   holds kBotPullSeconds;
// - a party: only his own bar holds;
// - no human in the group (an offline raid): nothing.
// Then the pull. His bar replaces the bot's countdown; his cancel holds the pull (kHisCancelHoldMs).
enum class Stage : std::uint8_t
{
    Start,
    ReadyCheck,
    Grace,
    BotTimer,    // the bot's countdown: its DBM bar, or the tank's line
    HisTimer,
    HisCancel,
    Done,        // the pull goes ahead
};

struct Ritual
{
    Stage stage = Stage::Start;
    std::uint64_t sinceMs = 0;      // this stage's start
    std::uint64_t timerEndMs = 0;   // the bot's countdown
    bool readyCheckSent = false;    // this attempt; never a second
    bool timerSent = false;         // the bot's DBM bar is up (cancel it if the pull is called off)
    bool doneByFight = false;       // released because a fight started (it may not have been the boss's)
};

struct RitualInputs
{
    std::uint64_t nowMs = 0;
    bool readyCheck = true;            // switches (the ready check also needs the playerbots hook)
    bool pullTimer = true;
    bool boss = true;                  // the pull is a boss's
    bool raid = true;                  // a raid group: a party's pull only waits for his bar
    bool humanPresent = true;          // he is online in the group: without him there is nobody to see a ritual
    bool humanLeads = false;           // a human leads the raid: no bot ready check, no bot bar
    bool fighting = false;             // the leader or the boss is in combat
    bool botsAnswered = false;         // every bot of the check has answered
    std::optional<bool> humanReady;    // his answer, once given
    bool hisTimerRunning = false;
    bool hisTimerEndedRecently = false;
    bool hisCancelHolding = false;
};

struct RitualActions
{
    bool startReadyCheck = false;
    bool finishReadyCheck = false;
    bool startTimer = false;    // the bot raid leader's DBM bar and raid warning
    bool cancelTimer = false;   // take that bar down
    bool sayLine = false;       // the tank's countdown line (a raid a human leads)
};

RitualActions Step(Ritual& ritual, RitualInputs const& in);
inline bool Holds(Ritual const& ritual) { return ritual.stage != Stage::Done; }
// The gate stopped asking (the run paused, moved on, or the leader went): close what is open. A later ask for the
// same attempt starts over, without a second ready check.
RitualActions Abandon(Ritual& ritual);
// The boss was engaged and is out of combat again, alive: a new attempt, which earns a new ready check.
void NewAttempt(Ritual& ritual);
// Released by a fight the boss never joined (a patrol, an add) and the leader is out of combat again: the pull is
// still to come, so the ritual starts over, without a second ready check. True when it did.
bool RearmAfterFight(Ritual& ritual, bool bossEngaged, bool leaderFighting);
// After a Step from `before`: a fight that released the ritual on that step spends his cancel with it (the cancel
// holds "unless he starts a new bar or a fight starts first"), so the pull RearmAfterFight brings back gets its
// normal countdown. True when it cleared a cancel.
bool FightSpendsCancel(Stage before, Ritual const& ritual, HisTimer& timer);
char const* StageCode(Stage stage);

// ---------------------------------------------------------------------------------------------------------------
// Marks: skull on the main tank's kill target, cross on the next, on trash packs of two or more and on a boss
// fought alone. Anyone else's mark (his, or a raid strategy's) stands the marks down for the fight, untouched.
inline constexpr std::size_t kIcons = 8;
inline constexpr std::size_t kSkull = 7;   // the client's icon ids: 0 star .. 6 cross, 7 skull
inline constexpr std::size_t kCross = 6;
inline constexpr std::uint64_t kHisMarkHoldMs = 120000;   // his own mark keeps ours off this long, in or out of a fight

struct MarkEnemy
{
    std::uint64_t guid = 0;
    bool boss = false;
    bool crowdControlled = false;
    float healthPct = 100.0f;
    float distance = 0.0f;   // to the main tank
};

struct MarkFacts
{
    std::vector<MarkEnemy> enemies;                  // living hostiles the group fights near its main tank
    std::uint64_t tankTarget = 0;                    // the main tank's victim, else its selection
    std::array<std::uint64_t, kIcons> icons{};       // each icon's unit, 0 when empty, dead or gone
    bool hisMark = false;                            // he set or cleared an icon lately
};

struct MarkMemory
{
    std::uint64_t skull = 0;   // what we set last, kept between fights so our own mark is never someone else's
    std::uint64_t cross = 0;
    bool marking = false;      // this fight: we began marking a pack
    bool standDown = false;    // this fight: hands off
};

struct MarkPlan
{
    std::optional<std::uint64_t> skull;   // set (0 clears), when present
    std::optional<std::uint64_t> cross;
    char const* reason = "none";          // pack, boss, adds (our boss skull taken off), others, his
};

// Plans this fight's marks and records the result in `memory`. Never plans a change to an icon someone else set.
MarkPlan PlanMarks(MarkFacts const& facts, MarkMemory& memory);
// The fight is over: hands back on for the next one; the record of our last marks is kept.
void EndFight(MarkMemory& memory);

// An icon's unit for MarkFacts::icons: 0 when the icon is empty or its unit known dead. A unit the tank cannot see
// (another map, out of range, a despawned corpse) keeps its GUID for kUnseenIconMs from when it was first unseen, so
// it counts as whoever set it; after that it is free, so a stale icon never stands the marks down for good.
inline constexpr std::uint64_t kUnseenIconMs = 120000;
std::uint64_t IconUnit(std::uint64_t guid, bool resolved, bool alive, std::uint64_t unseenMs);

// A body counts as a bot when it has a playerbots AI and is not his character: his self-bot is still him.
bool CountsAsBot(bool hasBotAi, std::uint32_t guid, std::uint32_t humanGuid);

// Whether the tank may put the skull on its pull target when his bar runs out. Never over his marks: not when he
// marked lately, not on a target that carries another icon (the core would clear it), and not over a skull on a
// living or unseen unit that is not ours.
struct SkullFacts
{
    std::uint64_t target = 0;
    std::uint64_t skull = 0;           // the skull icon's GUID, 0 for none
    bool skullResolved = false;        // its unit was found
    bool skullAlive = false;
    std::uint64_t skullUnseenMs = 0;   // how long its unit has been out of the tank's sight (kUnseenIconMs frees it)
    std::uint64_t ours = 0;            // the skull we set last
    bool targetHasOtherIcon = false;   // any icon but the skull is on the target
    bool hisMarkRecent = false;
};
bool SkullFree(SkullFacts const& facts);
}

#endif
