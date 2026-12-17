// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "Etiquette.h"
#include "GuildPorts.h"
#include "LeeroyEtiquette.h"
#include "LeeroyEtiquetteInbox.h"
#include "LeeroySwitch.h"
#include "CellImpl.h"
#include "Chat.h"
#include "CombatManager.h"
#include "Config.h"
#include "Creature.h"
#include "Event.h"
#include "GridNotifiers.h"
#include "Group.h"
#include "GroupMgr.h"
#include "Log.h"
#include "Map.h"
#include "MapMgr.h"
#include "ObjectAccessor.h"
#include "Opcodes.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "Random.h"
#include "ScriptMgr.h"
#include "SpellAuraEffects.h"
#include "SpellInfo.h"
#include "WorldPacket.h"
#include "WorldSession.h"
#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <iterator>
#include <mutex>
#include <optional>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#if __has_include("PlayerbotReadyCheckHook.h")
#include "PlayerbotReadyCheckHook.h"
#define LEEROY_ETIQUETTE_READY_HOOK 1
#else
#define LEEROY_ETIQUETTE_READY_HOOK 0
#endif

#if !defined(LEEROY_HAS_DUNGEON_CLEAR)
#error "LEEROY_HAS_DUNGEON_CLEAR comes from mod-leeroy.cmake; re-run cmake"
#endif
#if LEEROY_HAS_DUNGEON_CLEAR
#include "Ai/Dungeon/DungeonClear/DcRunState.h"
#include "Ai/Dungeon/DungeonClear/DcValueKeys.h"
#if __has_include("Ai/Dungeon/DungeonClear/Util/DcPullGate.h")
#include "Ai/Dungeon/DungeonClear/Util/DcPullGate.h"
#define LEEROY_ETIQUETTE_PULL_GATE 1
#endif
#endif
#if !defined(LEEROY_ETIQUETTE_PULL_GATE)
#define LEEROY_ETIQUETTE_PULL_GATE 0
#endif

namespace Leeroy::Guild
{
namespace
{
namespace Et = Leeroy::Etiquette;

constexpr std::uint64_t kMarksEveryMs = 500;
constexpr std::uint64_t kLeadGroupsEveryMs = 2000;
constexpr std::uint64_t kGateStaleMs = 10000;         // the pull gate stopped asking: the run moved on
constexpr std::uint64_t kAnsweringMs = 125000;        // stock's force rebuff window (2 min) and a margin
constexpr std::uint64_t kHisCheckMs = Et::kReadyWindowMs + 5000;
constexpr float kEnemyYards = 50.0f;                  // a fight the main tank marks for
constexpr float kMemberYards = 100.0f;                // members whose fights count
constexpr float kPullYards = 100.0f;                  // his skull or target, from the tank
constexpr float kBossYards = 60.0f;                   // the nearest boss, from the tank

std::uint64_t NowMs()
{
    return std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}

std::uint32_t Low(ObjectGuid guid) { return guid.GetCounter(); }
std::uint32_t Low(Player const* player) { return player->GetGUID().GetCounter(); }

// Switches: written on the world thread at reload, read by map threads in the hook and the gate.
std::atomic<bool> swEnable{true};
std::atomic<bool> swMarks{true};
std::atomic<bool> swPull{true};
std::atomic<bool> swReady{true};
std::atomic<bool> readyHookInstalled{false};

Et::Switches Current()
{
    Et::Switches s;
    // Leeroy.Enable = 0 stops etiquette too, as it does the lead and the strings.
    s.enable = swEnable.load(std::memory_order_relaxed) && LeeroyModule::Instance().Enabled();
    s.marks = swMarks.load(std::memory_order_relaxed);
    s.pullTimer = swPull.load(std::memory_order_relaxed);
    s.readyCheck = swReady.load(std::memory_order_relaxed);
    return s;
}

// At most kLogBurst lines a minute per ritual; the next line says how many were dropped.
constexpr std::uint32_t kLogBurst = 30;
struct LogGate
{
    std::uint64_t windowMs = 0;
    std::uint32_t lines = 0;
    std::uint32_t dropped = 0;

    // The dropped count to append, or nullopt when this line is dropped.
    std::optional<std::uint32_t> Allow(std::uint64_t now)
    {
        if (now - windowMs >= 60000)
        {
            windowMs = now;
            lines = 0;
        }
        if (lines >= kLogBurst)
        {
            ++dropped;
            return std::nullopt;
        }
        ++lines;
        std::uint32_t const was = dropped;
        dropped = 0;
        return was;
    }
};
LogGate markLog;
LogGate pullLog;
LogGate readyLog;

// Threads. Every entry point here and the thread it runs on:
// - TickEtiquette: WorldScript::OnUpdate, called by World::Update after sMapMgr->Update (World.cpp: MapMgr::Update
//   waits for its map threads, then sScriptMgr->OnWorldUpdate). The world thread owns everything below marked as
//   world-thread state, and nothing else touches it.
// - ReloadEtiquette (OnAfterConfigLoad: start and .reload config), InstallEtiquetteHooks and AddEtiquetteScripts
//   (OnStartup): world thread.
// - The packet hook (ServerScript::CanPacketReceive) runs wherever WorldSession::Update dispatches the packet. The
//   opcodes it keeps (MSG_RAID_READY_CHECK, MSG_RAID_READY_CHECK_FINISHED, MSG_RAID_TARGET_UPDATE) and
//   CMSG_MESSAGECHAT, behind the chat hook, are PROCESS_THREADUNSAFE (Opcodes.cpp), which MapSessionFilter
//   refuses and WorldSessionFilter takes in World::UpdateSessions, so today that is the world thread; the hook is
//   still called for every other opcode on map threads. Either way both hooks only push an immutable Event to
//   `inbox` (its own mutex) and return: they read no player, group, check or mark state. The world tick drains it.
// - The playerbots ready check hook (AnswersFor) and the dungeon-clear pull gate (GateHolds) run inside a bot's AI
//   update: PlayerbotsPlayerScript::OnPlayerAfterUpdate (Playerbots.cpp) from Player::Update, which Map::Update runs
//   on the map threads (MapUpdater). They read only atomics, the bot's or boss's own GUID (fixed for the object's
//   life), the inbox (its mutex) and the state below under `shared`, which the world tick publishes.

// ---- Shared with map threads (the hook, the gate), under `shared`. ----
std::mutex shared;
std::unordered_map<std::uint32_t, std::uint64_t> answering;   // bot -> until: stock sends none of its confirms
struct GateRequest
{
    std::uint64_t boss = 0;
    std::uint32_t leader = 0;
    std::uint64_t lastAskMs = 0;
    bool hold = true;
};
std::unordered_map<std::uint32_t, GateRequest> gates;   // group -> the boss pull its leader holds
std::uint32_t hisBarGroup = 0;
Et::HisTimer hisBar;
std::uint32_t humanGroupLow = 0;   // his group, as the last world tick saw it: no ritual runs for any other
bool humanGroupRaid = false;
std::unordered_set<std::uint32_t> humanMembers;   // that group's members (every slot), same tick
std::atomic<std::uintptr_t> humanSession{0};      // his session, as the last world tick saw it (identity only)

// His client's packets and chat lines, captured by the hooks; drained by the world tick. Small: he is one player.
constexpr std::size_t kInboxCapacity = 64;
Et::Inbox inbox{kInboxCapacity};

// ---- World thread only. ----
struct Answer
{
    std::uint32_t bot = 0;
    std::uint64_t dueMs = 0;
    bool sent = false;
    Et::NotReady verdict = Et::NotReady::None;
};
struct Check
{
    ObjectGuid initiator;
    bool botLed = false;
    std::uint64_t startMs = 0;
    std::vector<Answer> answers;
    std::optional<bool> humanReady;
    bool finishedSeen = false;   // a FINISHED went out (his client's, or ours)
    bool lineSaid = false;
    bool logged = false;
    std::uint64_t firstSentMs = 0;
    std::uint64_t lastSentMs = 0;
    std::uint64_t planSpreadMs = 0;   // first to last planned answer
};
std::unordered_map<std::uint32_t, Check> checks;            // group -> its ready check
std::unordered_map<std::uint32_t, std::uint64_t> lastLine;  // group -> its last not-ready line
struct RitualRecord
{
    std::uint64_t boss = 0;
    std::uint32_t bossEntry = 0;
    std::uint32_t leader = 0;
    std::uint32_t mapId = 0;
    std::uint32_t instanceId = 0;
    Et::Ritual ritual;
    bool engaged = false;
};
std::unordered_map<std::uint32_t, RitualRecord> rituals;   // group -> its boss pull
struct MarkRecord
{
    Et::MarkMemory memory;
    bool fighting = false;
};
std::unordered_map<std::uint32_t, MarkRecord> marks;   // group -> its marks
struct Unseen
{
    std::uint64_t guid = 0;
    std::uint64_t sinceMs = 0;
};
std::unordered_map<std::uint32_t, std::array<Unseen, Et::kIcons>> unseenIcons;   // group -> when each went unseen
std::uint64_t othersStandDowns = 0;   // fights the marks stood down for someone else's mark, since start
Et::Switches lastSwitches;            // as the last tick applied them
std::uint64_t hisMarkMs = 0;
std::uint32_t hisMarkGroup = 0;
std::vector<std::uint32_t> leadGroups;   // raids a cast bot leads (offline raids)
std::uint64_t untilMarksMs = 0;
std::uint64_t untilLeadGroupsMs = 0;

// A bot body that is not his: his self-bot is still him (Et::CountsAsBot).
bool IsBot(Player* player)
{
    return player && Et::CountsAsBot(GET_PLAYERBOT_AI(player) != nullptr, Low(player), HumanGuid());
}

// How long the unit of a group's icon has been out of the tank's sight; 0 while it is seen or the icon is empty.
std::uint64_t UnseenForMs(std::uint32_t groupLow, std::size_t icon, std::uint64_t guid, bool resolved,
    std::uint64_t now)
{
    Unseen& slot = unseenIcons[groupLow][icon];
    if (!guid || resolved)
    {
        slot = {};
        return 0;
    }
    if (slot.guid != guid)
        slot = {guid, now};
    return now - slot.sinceMs;
}

bool OrdinaryGroup(Group const* group)
{
    return group && !group->isBGGroup() && !group->isBFGroup() && !GroupHasRealmOwner(group);
}

// Online bodies of the group's members, in world.
std::vector<Player*> Members(Group* group)
{
    std::vector<Player*> members;
    for (GroupReference* ref = group->GetFirstMember(); ref; ref = ref->next())
        if (Player* member = ref->GetSource(); member && member->IsInWorld() && !member->IsDuringRemoveFromWorld()
            && member->GetSession())
            members.push_back(member);
    return members;
}

bool IsBossCreature(Creature const* creature)
{
    return creature->IsDungeonBoss() || creature->isWorldBoss();
}

// A living hostile the tank could attack, out of any fight.
bool Pullable(Player* tank, Creature* creature)
{
    return creature && creature->IsInWorld() && creature->IsAlive() && creature->GetMap() == tank->GetMap()
        && !creature->IsInCombat() && !creature->IsInEvadeMode() && tank->IsValidAttackTarget(creature)
        && tank->IsWithinDistInMap(creature, kPullYards);
}

#if LEEROY_HAS_DUNGEON_CLEAR
bool DcRunning(Player* bot)
{
    PlayerbotAI* ai = GET_PLAYERBOT_AI(bot);
    if (!ai)
        return false;
    auto* value = ai->GetAiObjectContext()->GetValue<DcRunState&>(DcKey::RunState);
    return value && value->Get().enabled;
}
#else
bool DcRunning(Player*) { return false; }
#endif

// Dungeon-clear leads this group's pulls: its own pull gate holds the boss pull, not us.
bool DcLeads(Group* group)
{
    for (Player* member : Members(group))
        if (IsBot(member) && DcRunning(member))
            return true;
    return false;
}

// A human leads the group: him (a self-bot of his included), another player, or a leader not online. Then no bot
// starts a ready check or puts up a bar, and none is ever promoted to do it.
bool HumanLeads(Group* group)
{
    std::uint32_t const head = Low(group->GetLeaderGUID());
    return head == HumanGuid() || !IsBot(FindOnline(head));
}

// Who speaks for a pull a bot raid leader leads: that leader (DBM shows a bar from the raid leader); else, in a raid
// a human leads, the dungeon-clear tank, who only says its line.
Player* Speaker(Group* group, Player* leader)
{
    if (Player* head = FindOnline(Low(group->GetLeaderGUID())); IsBot(head) && head->GetGroup() == group)
        return head;
    return leader;
}

ChatMsg GroupChat(Group const* group) { return group->isRaidGroup() ? CHAT_MSG_RAID : CHAT_MSG_PARTY; }

// Raid (or party) chat from `speaker` as the group sees it, without the chat hooks: no mind, no ollama replies.
void SayToGroup(Group* group, Player* speaker, ChatMsg type, Language language, std::string const& text)
{
    WorldPacket data;
    ChatHandler::BuildChatPacket(data, type, language, speaker, nullptr, text);
    group->BroadcastPacket(&data, false);
}

void SendBar(Group* group, Player* speaker, std::uint32_t seconds)
{
    SayToGroup(group, speaker, GroupChat(group), LANG_ADDON, Et::DbmPullTimerText(seconds));
    if (seconds)
        SayToGroup(group, speaker, group->isRaidGroup() ? CHAT_MSG_RAID_WARNING : CHAT_MSG_PARTY, LANG_UNIVERSAL,
            Et::BotPullLine(seconds));
}

// ---------------------------------------------------------------------------------------------------------------
// Ready checks.

bool Drinking(Player* bot)
{
    if (!bot->IsSitState())
        return false;
    for (AuraEffect const* effect : bot->GetAuraEffectsByType(SPELL_AURA_MOD_POWER_REGEN))
        if (effect && effect->GetMiscValue() == POWER_MANA
            && (effect->GetSpellInfo()->AuraInterruptFlags & AURA_INTERRUPT_FLAG_NOT_SEATED))
            return true;
    return false;
}

// Schedules the bots' answers (everyone but the initiator) and, through the playerbots hook, keeps stock's own
// confirm and readiness whisper off them. Only ever called with the hook installed.
void Schedule(Check& check, Group* group, std::uint64_t now)
{
    std::vector<Player*> bots;
    for (Player* member : Members(group))
        if (IsBot(member) && member->GetGUID() != check.initiator)
            bots.push_back(member);
    std::vector<std::uint32_t> const delays =
        Et::AnswerDelaysMs(bots.size(), now ^ (static_cast<std::uint64_t>(Low(group->GetGUID())) << 32));
    if (!delays.empty())
        check.planSpreadMs = *std::max_element(delays.begin(), delays.end())
            - *std::min_element(delays.begin(), delays.end());
    std::lock_guard guard(shared);
    for (std::size_t i = 0; i < bots.size(); ++i)
    {
        check.answers.push_back({Low(bots[i]), now + delays[i]});
        answering[Low(bots[i])] = now + kAnsweringMs;
    }
}

void LogCheck(std::uint32_t groupLow, Check& check)
{
    if (check.logged || check.answers.empty())
        return;
    check.logged = true;
    std::size_t notReady = 0;
    std::size_t sent = 0;
    for (Answer const& answer : check.answers)
    {
        sent += answer.sent ? 1 : 0;
        notReady += answer.sent && answer.verdict != Et::NotReady::None ? 1 : 0;
    }
    if (auto const dropped = readyLog.Allow(NowMs()))
        LOG_INFO("module.leeroy", "etiquette_ready group={} source={} bots={} answered={} not_ready={} spread_ms={} "
            "plan_ms={} his={} line={} dropped={}", groupLow, check.botLed ? "bot" : "his", check.answers.size(), sent,
            notReady, check.lastSentMs - check.firstSentMs, check.planSpreadMs,
            !check.humanReady ? "none" : *check.humanReady ? "ready" : "not_ready", check.lineSaid ? 1 : 0, *dropped);
}

void HisReadyCheck(Player* human, std::uint64_t atMs)
{
    Group* group = human->GetGroup();
    if (!Current().ReadyCheck() || !readyHookInstalled.load(std::memory_order_relaxed) || !OrdinaryGroup(group)
        || !(group->IsLeader(human->GetGUID()) || group->IsAssistant(human->GetGUID())))
        return;   // stock answers, as before
    std::uint32_t const groupLow = Low(group->GetGUID());
    if (auto old = checks.find(groupLow); old != checks.end())
        LogCheck(groupLow, old->second);
    Check check;
    check.initiator = human->GetGUID();
    check.startMs = atMs;
    Schedule(check, group, check.startMs);
    checks[groupLow] = std::move(check);
}

void StartBotReadyCheck(Group* group, Player* initiator)
{
    std::uint32_t const groupLow = Low(group->GetGUID());
    if (auto old = checks.find(groupLow); old != checks.end())
        LogCheck(groupLow, old->second);
    Check check;
    check.initiator = initiator->GetGUID();
    check.botLed = true;
    check.startMs = NowMs();
    Schedule(check, group, check.startMs);   // before the broadcast, so stock never answers first
    checks[groupLow] = std::move(check);
    // As the core's own handler does for a leader's or assistant's request; the dungeon-clear leader may be neither
    // in a raid he leads, and his client shows the check all the same.
    WorldPacket data(MSG_RAID_READY_CHECK, 8);
    data << initiator->GetGUID();
    group->BroadcastPacket(&data, false, -1);
    group->OfflineReadyCheck();
}

void FinishBotReadyCheck(Group* group)
{
    std::uint32_t const groupLow = Low(group->GetGUID());
    auto it = checks.find(groupLow);
    if (it == checks.end() || !it->second.botLed)
        return;
    if (!it->second.finishedSeen)
    {
        WorldPacket data(MSG_RAID_READY_CHECK_FINISHED);
        group->BroadcastPacket(&data, true, -1);
    }
    LogCheck(groupLow, it->second);
    checks.erase(it);
}

void SendAnswer(std::uint32_t groupLow, Check& check, Answer& answer, std::uint64_t now)
{
    answer.sent = true;
    Player* bot = FindOnline(answer.bot);
    Group* group = bot ? bot->GetGroup() : nullptr;
    if (!group || Low(group->GetGUID()) != groupLow)
        return;
    Player* initiator = ObjectAccessor::FindConnectedPlayer(check.initiator);
    Et::ReadyFacts facts;
    facts.alive = bot->IsAlive();
    facts.usesMana = bot->GetMaxPower(POWER_MANA) > 0;
    facts.manaPct = facts.usesMana ? bot->GetPowerPct(POWER_MANA) : 100.0f;
    facts.drinking = facts.usesMana && Drinking(bot);
    facts.nearInitiator = initiator && initiator->IsInWorld() && initiator->GetMap() == bot->GetMap()
        && bot->IsWithinDistInMap(initiator, Et::kReadyRangeYards);
    answer.verdict = Et::ReadyVerdict(facts);
    WorldPacket packet(MSG_RAID_READY_CHECK, 1);
    packet << uint8(answer.verdict == Et::NotReady::None ? 1 : 0);
    bot->GetSession()->HandleRaidReadyCheckOpcode(packet);
    if (!check.firstSentMs)
        check.firstSentMs = now;
    check.lastSentMs = now;

    std::uint64_t& last = lastLine[groupLow];
    if (Et::SayReadyLine(answer.verdict, check.lineSaid, now, last, urand(0, 99)))
    {
        SayToGroup(group, bot, GroupChat(group), LANG_UNIVERSAL, std::string(Et::ReadyLineText(answer.verdict)));
        check.lineSaid = true;
        last = now;
    }
}

bool AllAnswered(Check const& check)
{
    return std::all_of(check.answers.begin(), check.answers.end(), [](Answer const& a) { return a.sent; });
}

void TickChecks(std::uint64_t now)
{
    for (auto it = checks.begin(); it != checks.end();)
    {
        Check& check = it->second;
        // Every answer due by now, in planned order: the plan keeps them at least kAnswerMinGapMs apart, so on a
        // normal tick that is one, and a slow tick does not stretch the rest of the plan.
        if (!check.finishedSeen)
        {
            std::vector<Answer*> due;
            for (Answer& answer : check.answers)
                if (!answer.sent && answer.dueMs <= now)
                    due.push_back(&answer);
            std::sort(due.begin(), due.end(), [](Answer const* a, Answer const* b) { return a->dueMs < b->dueMs; });
            for (Answer* answer : due)
                SendAnswer(it->first, check, *answer, now);
        }
        bool const over = check.finishedSeen || AllAnswered(check);
        // A bot-led check ends with its ritual (FinishBotReadyCheck), which waits for his answer too; his own ends
        // once it is answered or his client ends it.
        bool const ended = check.botLed ? now - check.startMs >= kAnsweringMs   // a ritual that never came back
                                        : over || now - check.startMs >= kHisCheckMs;
        if (ended)
        {
            LogCheck(it->first, check);
            it = checks.erase(it);
        }
        else
            ++it;
    }
    std::lock_guard guard(shared);
    for (auto it = answering.begin(); it != answering.end();)
        it = it->second <= now ? answering.erase(it) : std::next(it);
}

// ---------------------------------------------------------------------------------------------------------------
// Pull timers.

void LogPull(std::uint32_t groupLow, char const* source, std::uint32_t seconds, char const* event,
    std::uint32_t entry = 0, char const* how = "none")
{
    if (auto const dropped = pullLog.Allow(NowMs()))
        LOG_INFO("module.leeroy", "etiquette_pull_timer group={} source={} secs={} event={} entry={} how={} dropped={}",
            groupLow, source, seconds, event, entry, how, *dropped);
}

void HisSignal(Player* human, Et::PullSignal signal, char const* source, std::uint64_t atMs)
{
    Group* group = human->GetGroup();
    if (!OrdinaryGroup(group))
        return;
    std::uint32_t const groupLow = Low(group->GetGUID());
    Et::TimerChange change;
    {
        std::lock_guard guard(shared);
        if (hisBarGroup != groupLow)
            hisBar = {};
        hisBarGroup = groupLow;
        change = Et::ApplyPullSignal(hisBar, signal, atMs);
    }
    if (change != Et::TimerChange::None)
        LogPull(groupLow, source, signal.seconds, change == Et::TimerChange::Started ? "start" : "cancel");
}

// The nearest living boss out of combat within kBossYards of the tank.
struct BossScanner
{
    Player* tank;
    Creature* best = nullptr;
    float bestDistance = 0.0f;

    void Visit(CreatureMapType& m)
    {
        for (auto itr = m.begin(); itr != m.end(); ++itr)
        {
            Creature* creature = itr->GetSource();
            if (!creature || !IsBossCreature(creature) || !(creature->GetPhaseMask() & tank->GetPhaseMask())
                || !Pullable(tank, creature))
                continue;
            float const distance = tank->GetExactDist(creature);
            if (distance <= kBossYards && (!best || distance < bestDistance))
            {
                best = creature;
                bestDistance = distance;
            }
        }
    }

    template <class NotInterested>
    void Visit(GridRefMgr<NotInterested>&)
    {
    }
};

// Skull a pull target for the tank, never over his marks (Et::SkullFree): the skull empty, ours or on a dead unit,
// no other icon on the target, and no mark of his lately.
bool SkullFor(Group* group, Player* tank, Creature* target)
{
    if (!Current().Marks())
        return false;
    std::uint32_t const groupLow = Low(group->GetGUID());
    MarkRecord& record = marks[groupLow];
    Et::SkullFacts facts;
    facts.target = target->GetGUID().GetRawValue();
    ObjectGuid const skull = group->GetTargetIcon(Et::kSkull);
    Unit* holder = skull ? ObjectAccessor::GetUnit(*tank, skull) : nullptr;
    facts.skull = skull.GetRawValue();
    facts.skullResolved = holder != nullptr;
    facts.skullAlive = holder && holder->IsAlive();
    std::uint64_t const now = NowMs();
    facts.skullUnseenMs = UnseenForMs(groupLow, Et::kSkull, facts.skull, facts.skullResolved, now);
    facts.ours = record.memory.skull;
    for (std::size_t i = 0; i < Et::kIcons; ++i)
        if (i != Et::kSkull && group->GetTargetIcon(static_cast<uint8>(i)) == target->GetGUID())
            facts.targetHasOtherIcon = true;
    facts.hisMarkRecent = hisMarkMs && hisMarkGroup == groupLow && now - hisMarkMs < Et::kHisMarkHoldMs;
    if (!Et::SkullFree(facts))
        return false;
    if (skull != target->GetGUID())
        group->SetTargetIcon(Et::kSkull, tank->GetGUID(), target->GetGUID());
    record.memory.skull = facts.target;
    return true;
}

bool RtiIsSkull(PlayerbotAI* ai)
{
    auto* rti = ai->GetAiObjectContext()->GetValue<std::string>("rti");
    return rti && rti->Get() == "skull";
}

// His bar ran out: outside dungeon-clear (whose gate pulls by itself) the main tank pulls.
void PullAtZero(std::uint32_t groupLow, std::uint32_t seconds)
{
    Player* human = FindOnline(HumanGuid());
    Group* group = human ? human->GetGroup() : nullptr;
    if (!group || Low(group->GetGUID()) != groupLow || !OrdinaryGroup(group))
        return LogPull(groupLow, "his", seconds, "end", 0, "no_group");
    if (DcLeads(group))
        return LogPull(groupLow, "his", seconds, "end", 0, "dc");
    for (Player* member : Members(group))
        if (member->IsInCombat() && member->GetMap() == human->GetMap())
            return LogPull(groupLow, "his", seconds, "end", 0, "fighting");
    Player* tank = FindOnline(Low(PlayerbotAI::GetMainTankGuid(group)));
    PlayerbotAI* ai = IsBot(tank) ? GET_PLAYERBOT_AI(tank) : nullptr;
    if (!ai || !tank->IsAlive() || tank->GetGroup() != group || tank->GetMap() != human->GetMap()
        || Realm::RealmOwns(Low(tank)))
        return LogPull(groupLow, "his", seconds, "end", 0, "no_tank");

    Creature* skull = ObjectAccessor::GetCreature(*tank, group->GetTargetIcon(Et::kSkull));
    Creature* selection = human->GetSelectedUnit() ? human->GetSelectedUnit()->ToCreature() : nullptr;
    BossScanner scanner{tank};
    Cell::VisitObjects(tank->GetPositionX(), tank->GetPositionY(), tank->GetMap(), scanner, kBossYards);
    Et::PullPick const pick = Et::PickPullTarget(Pullable(tank, skull), Pullable(tank, selection),
        scanner.best != nullptr);
    Creature* target = pick == Et::PullPick::Skull ? skull : pick == Et::PullPick::Selection ? selection
        : scanner.best;
    if (!target)
        return LogPull(groupLow, "his", seconds, "end", 0, "no_target");

    bool pulled = false;
    char const* how = "none";
    if (pick == Et::PullPick::Selection && ai->GetMaster() == human)
    {
        pulled = ai->DoSpecificAction("attack my target", Event("leeroy"), true);
        how = "his_target";
    }
    else if (RtiIsSkull(ai)
        && (pick == Et::PullPick::Skull || SkullFor(group, tank, target)))
    {
        pulled = ai->DoSpecificAction("attack rti target", Event("leeroy"), true);
        how = pick == Et::PullPick::Skull ? "skull" : pick == Et::PullPick::Selection ? "his_target_skull" : "boss";
    }
    LogPull(groupLow, "his", seconds, pulled ? "pull" : "end", target->GetEntry(), pulled ? how : "refused");
}

void TickHisBar(std::uint64_t now)
{
    bool ranOut = false;
    std::uint32_t groupLow = 0;
    std::uint32_t seconds = 0;
    {
        std::lock_guard guard(shared);
        ranOut = Et::TimerRanOut(hisBar, now);
        groupLow = hisBarGroup;
        seconds = hisBar.seconds;
    }
    if (ranOut)
        PullAtZero(groupLow, seconds);
}

// ---------------------------------------------------------------------------------------------------------------
// A bot leader's boss pull, through dungeon-clear's pull gate.

// Asked by dungeon-clear's pull gate, on the leader's map thread: atomics, the leader's and boss's GUIDs and the
// state under `shared` only (his group as the world tick last published it), never the leader's group.
[[maybe_unused]] bool GateHolds(Player* leader, Creature* boss)
{
    Et::Switches const sw = Current();
    if (!sw.PullTimer() && !sw.ReadyCheck())
        return false;
    if (!leader || !boss)
        return false;
    std::uint32_t const leaderLow = Low(leader);
    std::uint64_t const bossRaw = boss->GetGUID().GetRawValue();
    std::uint64_t const now = NowMs();
    std::lock_guard guard(shared);
    if (!humanGroupLow || !humanMembers.count(leaderLow))
        return false;   // the leader is not in his group (an offline raid): nobody to see a ritual
    std::uint32_t const groupLow = humanGroupLow;
    bool const hisRunning = sw.PullTimer() && hisBarGroup == groupLow && Et::HisBarHolds(hisBar, now);
    if (!humanGroupRaid && !hisRunning)
        return false;   // a party's pull waits only for his bar or his cancel
    GateRequest& request = gates[groupLow];
    if (request.boss != bossRaw)
    {
        request = {bossRaw, leaderLow, now, true};
        return true;
    }
    request.leader = leaderLow;
    request.lastAskMs = now;
    return request.hold || hisRunning;
}

void Perform(Et::RitualActions const& actions, Group* group, Player* leader, RitualRecord const& record,
    std::uint32_t groupLow)
{
    Player* speaker = Speaker(group, leader);
    if (!speaker)
        return;
    if (actions.finishReadyCheck)
        FinishBotReadyCheck(group);
    if (actions.cancelTimer)
    {
        SendBar(group, speaker, 0);
        LogPull(groupLow, "bot", 0, "cancel", record.bossEntry);
    }
    if (actions.startReadyCheck)
        StartBotReadyCheck(group, speaker);
    if (actions.sayLine && leader)
    {
        // A raid a human leads: the tank says one line, no bar and no warning.
        SayToGroup(group, leader, GroupChat(group), LANG_UNIVERSAL, Et::CountdownLine(Et::kBotPullSeconds,
            urand(0, 99)));
        LogPull(groupLow, "bot", Et::kBotPullSeconds, "start", record.bossEntry, "line");
    }
    if (actions.startTimer)
    {
        SendBar(group, speaker, Et::kBotPullSeconds);
        LogPull(groupLow, "bot", Et::kBotPullSeconds, "start", record.bossEntry,
            group->IsLeader(speaker->GetGUID()) ? "leader" : group->IsAssistant(speaker->GetGUID()) ? "assistant"
            : "member");
    }
}

void TickRituals(std::uint64_t now, Et::Switches const& sw)
{
    std::vector<std::pair<std::uint32_t, GateRequest>> asks;
    std::uint32_t barGroup = 0;
    Et::HisTimer bar;
    {
        std::lock_guard guard(shared);
        asks.assign(gates.begin(), gates.end());
        barGroup = hisBarGroup;
        bar = hisBar;
    }
    Player* human = FindOnline(HumanGuid());
    bool const off = !sw.PullTimer() && !sw.ReadyCheck();
    for (auto const& [groupLow, ask] : asks)
    {
        Group* group = sGroupMgr->GetGroupByGUID(groupLow);
        Player* leader = FindOnline(ask.leader);
        Creature* boss = leader && leader->IsInWorld()
            ? ObjectAccessor::GetCreature(*leader, ObjectGuid(ask.boss)) : nullptr;
        RitualRecord& record = rituals[groupLow];
        if (record.boss != ask.boss)
        {
            if (group && leader && record.boss && Et::Holds(record.ritual))
                Perform(Et::Abandon(record.ritual), group, leader, record, groupLow);
            record = {};
            record.boss = ask.boss;
            record.bossEntry = boss ? boss->GetEntry() : 0;
        }
        record.leader = ask.leader;
        if (off || now - ask.lastAskMs > kGateStaleMs)
        {
            // Nobody asks any more: close what is open and forget the ask (a new one starts over).
            if (group && leader && Et::Holds(record.ritual))
                Perform(Et::Abandon(record.ritual), group, leader, record, groupLow);
            std::lock_guard guard(shared);
            if (auto it = gates.find(groupLow); it != gates.end() && it->second.boss == ask.boss
                && (off || it->second.lastAskMs == ask.lastAskMs))
                gates.erase(it);
            continue;
        }
        if (!group || !leader || leader->GetGroup() != group || !boss || !boss->IsAlive() || !OrdinaryGroup(group))
        {
            // Still asked, but not a pull we run (a Realm group, a leader between groups, a boss we cannot see):
            // let it go, and keep the ask so the gate answers false until it moves on.
            if (group && leader && Et::Holds(record.ritual))
                Perform(Et::Abandon(record.ritual), group, leader, record, groupLow);
            record.ritual.stage = Et::Stage::Done;
            std::lock_guard guard(shared);
            if (auto it = gates.find(groupLow); it != gates.end() && it->second.boss == ask.boss)
                it->second.hold = false;
            continue;
        }
        record.mapId = leader->GetMapId();
        record.instanceId = leader->GetInstanceId();
        Et::RitualInputs in;
        in.nowMs = now;
        // A bot's ready check needs the hook: without it his bots would answer at once and whisper him.
        in.readyCheck = sw.ReadyCheck() && readyHookInstalled.load(std::memory_order_relaxed);
        in.pullTimer = sw.PullTimer();
        in.boss = true;   // the gate is asked for dungeon-clear's boss anchors only
        in.raid = group->isRaidGroup();
        in.fighting = leader->IsInCombat() || boss->IsInCombat();
        auto const check = checks.find(groupLow);
        in.botsAnswered = check == checks.end() || AllAnswered(check->second);
        in.humanPresent = human && human->GetGroup() == group;
        in.humanLeads = HumanLeads(group);
        in.humanReady = check != checks.end() ? check->second.humanReady : std::nullopt;
        in.hisTimerRunning = barGroup == groupLow && Et::TimerRunning(bar, now);
        in.hisTimerEndedRecently = barGroup == groupLow && Et::TimerEndedRecently(bar, now);
        in.hisCancelHolding = barGroup == groupLow && Et::HisCancelHolds(bar, now);
        Et::Stage const before = record.ritual.stage;
        Perform(Et::Step(record.ritual, in), group, leader, record, groupLow);
        if (record.ritual.stage == Et::Stage::Done && before != Et::Stage::Done)
            LogPull(groupLow, in.hisTimerEndedRecently ? "his" : "bot", 0, "release", record.bossEntry,
                Et::StageCode(before));
        if (barGroup == groupLow)
        {
            std::uint64_t const cancelled = bar.cancelledMs;
            if (Et::FightSpendsCancel(before, record.ritual, bar))
            {
                // Unless he cancelled again since this tick read his bar.
                std::lock_guard guard(shared);
                if (hisBarGroup == groupLow && hisBar.cancelledMs == cancelled)
                    hisBar.cancelledMs = 0;
            }
        }
        bool const hold = Et::Holds(record.ritual)
            || (sw.PullTimer() && in.humanPresent && (in.hisTimerRunning || in.hisCancelHolding));
        std::lock_guard guard(shared);
        if (auto it = gates.find(groupLow); it != gates.end() && it->second.boss == ask.boss)
            it->second.hold = hold;
    }

    // Attempts: a boss engaged and out of combat again, alive, earns a new ready check; a dead one is forgotten.
    for (auto it = rituals.begin(); it != rituals.end();)
    {
        RitualRecord& record = it->second;
        Map* map = sMapMgr->FindMap(record.mapId, record.instanceId);
        Creature* boss = map ? map->GetCreature(ObjectGuid(record.boss)) : nullptr;
        if (!boss || !boss->IsAlive())
        {
            it = rituals.erase(it);
            continue;
        }
        bool rearmed = false;
        if (boss->IsInCombat())
            record.engaged = true;
        else if (record.engaged)
        {
            Et::NewAttempt(record.ritual);
            record.engaged = false;
            rearmed = true;
        }
        else
        {
            // Released by a fight the boss never joined (a patrol): once the leader is out of it, the pull is
            // still to come and gets its countdown (no second ready check).
            Player* leader = FindOnline(record.leader);
            rearmed = Et::RearmAfterFight(record.ritual, false, leader && leader->IsInCombat());
        }
        if (rearmed)
        {
            std::lock_guard guard(shared);
            if (auto gate = gates.find(it->first); gate != gates.end() && gate->second.boss == record.boss)
                gate->second.hold = true;
        }
        ++it;
    }
}

// ---------------------------------------------------------------------------------------------------------------
// Marks.

std::vector<Et::MarkEnemy> EnemiesNear(Group* group, Player* tank)
{
    std::vector<Et::MarkEnemy> enemies;
    std::unordered_set<ObjectGuid> seen;
    for (Player* member : Members(group))
    {
        if (member->GetMap() != tank->GetMap() || !member->IsAlive() || !tank->IsWithinDistInMap(member, kMemberYards))
            continue;
        for (auto const& entry : member->GetCombatManager().GetPvECombatRefs())
        {
            CombatReference const* ref = entry.second;
            if (ref->IsSuppressedFor(member))
                continue;
            Creature* creature = ref->GetOther(member) ? ref->GetOther(member)->ToCreature() : nullptr;
            if (!creature || !creature->IsInWorld() || !creature->IsAlive() || creature->GetMap() != tank->GetMap()
                || creature->IsInEvadeMode() || creature->IsPet() || creature->IsTotem() || creature->IsCritter()
                || creature->GetOwnerGUID().IsPlayer() || !tank->IsWithinDistInMap(creature, kEnemyYards)
                || !seen.insert(creature->GetGUID()).second)
                continue;
            Et::MarkEnemy enemy;
            enemy.guid = creature->GetGUID().GetRawValue();
            enemy.boss = IsBossCreature(creature);
            enemy.crowdControlled = creature->HasBreakableByDamageCrowdControlAura();
            enemy.healthPct = creature->GetHealthPct();
            enemy.distance = tank->GetExactDist(creature);
            enemies.push_back(enemy);
        }
    }
    return enemies;
}

std::string MarkText(std::optional<std::uint64_t> const& unit)
{
    if (!unit)
        return "keep";
    return *unit ? std::to_string(ObjectGuid(*unit).GetEntry()) + ":" + std::to_string(ObjectGuid(*unit).GetCounter())
        : "clear";
}

void MarkGroup(Group* group, std::uint64_t now)
{
    std::uint32_t const groupLow = Low(group->GetGUID());
    Player* tank = FindOnline(Low(PlayerbotAI::GetMainTankGuid(group)));
    MarkRecord& record = marks[groupLow];
    std::vector<Et::MarkEnemy> enemies;
    // Dungeons and raids only: questing in the open world gets no marks.
    if (IsBot(tank) && tank->IsAlive() && tank->GetGroup() == group && tank->IsInCombat() && tank->GetMap()
        && tank->GetMap()->IsDungeon())
        enemies = EnemiesNear(group, tank);
    if (enemies.empty())
    {
        if (record.fighting)
            Et::EndFight(record.memory);
        record.fighting = false;
        return;
    }
    record.fighting = true;

    Et::MarkFacts facts;
    facts.enemies = std::move(enemies);
    Unit* victim = tank->GetVictim();
    facts.tankTarget = victim ? victim->GetGUID().GetRawValue() : tank->GetTarget().GetRawValue();
    for (std::size_t i = 0; i < Et::kIcons; ++i)
    {
        ObjectGuid const guid = group->GetTargetIcon(static_cast<uint8>(i));
        Unit* unit = guid ? ObjectAccessor::GetUnit(*tank, guid) : nullptr;
        std::uint64_t const unseen = UnseenForMs(groupLow, i, guid.GetRawValue(), unit != nullptr, now);
        facts.icons[i] = Et::IconUnit(guid.GetRawValue(), unit != nullptr, unit && unit->IsAlive(), unseen);
    }
    facts.hisMark = hisMarkMs && hisMarkGroup == groupLow && now - hisMarkMs < Et::kHisMarkHoldMs;
    bool const wasDown = record.memory.standDown;
    Et::MarkPlan const plan = Et::PlanMarks(facts, record.memory);
    if (plan.skull)
        group->SetTargetIcon(Et::kSkull, tank->GetGUID(), ObjectGuid(*plan.skull));
    if (plan.cross)
        group->SetTargetIcon(Et::kCross, tank->GetGUID(), ObjectGuid(*plan.cross));
    bool const stoodDown = record.memory.standDown && !wasDown;
    if (stoodDown && std::string_view(plan.reason) == "others")
        ++othersStandDowns;
    if (plan.skull || plan.cross || stoodDown)
        if (auto const dropped = markLog.Allow(now))
            LOG_INFO("module.leeroy", "etiquette_mark group={} tank={} skull={} cross={} enemies={} reason={} "
                "others_total={} dropped={}", groupLow, Low(tank), MarkText(plan.skull), MarkText(plan.cross),
                facts.enemies.size(), plan.reason, othersStandDowns, *dropped);
}

void RefreshLeadGroups()
{
    leadGroups.clear();
    std::unordered_set<std::uint32_t> seen;
    for (std::uint32_t guid : CastMembers())
    {
        Player* member = FindOnline(guid);
        Group* group = member ? member->GetGroup() : nullptr;
        if (!group || !group->isRaidGroup() || !OrdinaryGroup(group) || !IsCast(Low(group->GetLeaderGUID())))
            continue;
        Player* head = FindOnline(Low(group->GetLeaderGUID()));
        if (IsBot(head) && seen.insert(Low(group->GetGUID())).second)
            leadGroups.push_back(Low(group->GetGUID()));
    }
}

void TickMarks(std::uint64_t now)
{
    if (now >= untilLeadGroupsMs)
    {
        untilLeadGroupsMs = now + kLeadGroupsEveryMs;
        RefreshLeadGroups();
    }
    std::unordered_set<std::uint32_t> done;
    if (Player* human = FindOnline(HumanGuid()); human && OrdinaryGroup(human->GetGroup()))
    {
        MarkGroup(human->GetGroup(), now);
        done.insert(Low(human->GetGroup()->GetGUID()));
    }
    for (std::uint32_t groupLow : leadGroups)
        if (done.insert(groupLow).second)
            if (Group* group = sGroupMgr->GetGroupByGUID(groupLow); OrdinaryGroup(group))
                MarkGroup(group, now);
    for (auto it = marks.begin(); it != marks.end();)
        it = done.count(it->first) ? std::next(it) : marks.erase(it);
    for (auto it = unseenIcons.begin(); it != unseenIcons.end();)
        it = done.count(it->first) ? std::next(it) : unseenIcons.erase(it);
}

// ---------------------------------------------------------------------------------------------------------------
// Hooks.

#if LEEROY_ETIQUETTE_READY_HOOK
class ReadyHook final : public PlayerbotReadyCheckHook
{
public:
    // On the bot's map thread: atomics, the bot's GUID, `shared` and the inbox only.
    bool AnswersFor(Player* bot) override
    {
        if (!bot || !Current().ReadyCheck())
            return false;   // switched off: stock answers again at once
        std::uint32_t const botLow = Low(bot);
        bool member = false;
        {
            std::lock_guard guard(shared);
            if (auto const it = answering.find(botLow); it != answering.end() && it->second > NowMs())
                return true;
            member = humanMembers.count(botLow) != 0;
        }
        // His ready check started but the world tick has not taken it yet (the core broadcast it in this very
        // world update): his group's bots wait for the paced answer all the same.
        return member && inbox.Pending(Et::EventKind::ReadyStart);
    }
};
ReadyHook readyHook;
#endif

#if LEEROY_ETIQUETTE_PULL_GATE
class PullGate final : public DcPullGate
{
public:
    bool Holds(Player* leader, Creature* boss) override { return GateHolds(leader, boss); }
};
PullGate pullGate;
#endif

// His DBM bar (the addon message) and his own "pull in 10" line, in party or raid chat. Captures an Event and
// returns; the world tick applies it (see Threads above). Reads only his GUID (fixed) and the line itself.
class EtiquettePlayerScript final : public PlayerScript
{
public:
    EtiquettePlayerScript() : PlayerScript("LeeroyEtiquettePlayerScript", {PLAYERHOOK_CAN_PLAYER_USE_GROUP_CHAT}) { }

    using PlayerScript::OnPlayerCanUseChat;

    bool OnPlayerCanUseChat(Player* player, uint32 type, uint32 language, std::string& msg, Group* /*group*/) override
    {
        if (!player || Low(player) != HumanGuid() || !Current().PullTimer())
            return true;
        if (language == static_cast<uint32>(LANG_ADDON))
        {
            if (type == CHAT_MSG_PARTY || type == CHAT_MSG_RAID)
                if (auto const signal = Et::ParseDbmPullTimer(msg))
                    inbox.Push({Et::EventKind::DbmPull, signal->seconds, 0, NowMs()});
            return true;
        }
        if (type != CHAT_MSG_PARTY && type != CHAT_MSG_PARTY_LEADER && type != CHAT_MSG_RAID
            && type != CHAT_MSG_RAID_LEADER && type != CHAT_MSG_RAID_WARNING)
            return true;
        if (auto const seconds = Et::ParsePullText(msg))   // taken only while no bar of his runs (world tick)
            inbox.Push({Et::EventKind::TextPull, *seconds, 0, NowMs()});
        return true;
    }
};

// His ready checks, his answers to a bot's, his client's end of a check, and his marks. Captures an Event and
// returns; the world tick applies it (see Threads above). Recognises his session by identity only (the pointer the
// world tick published) and reads nothing but the packet's bytes.
class EtiquetteServerScript final : public ServerScript
{
public:
    EtiquetteServerScript() : ServerScript("LeeroyEtiquettePackets", {SERVERHOOK_CAN_PACKET_RECEIVE}) { }

    bool CanPacketReceive(WorldSession* session, WorldPacket const& packet) override
    {
        uint16 const opcode = packet.GetOpcode();
        if (opcode != MSG_RAID_READY_CHECK && opcode != MSG_RAID_READY_CHECK_FINISHED
            && opcode != MSG_RAID_TARGET_UPDATE)
            return true;
        std::uintptr_t const his = humanSession.load(std::memory_order_relaxed);
        if (!session || !his || reinterpret_cast<std::uintptr_t>(session) != his || !Current().Any())
            return true;
        std::uint64_t const now = NowMs();
        if (opcode == MSG_RAID_TARGET_UPDATE)
        {
            if (!packet.empty() && packet.read<uint8>(0) != 0xFF)   // 0xFF asks for the icon list
                inbox.Push({Et::EventKind::Mark, 0, packet.read<uint8>(0), now});
        }
        else if (opcode == MSG_RAID_READY_CHECK_FINISHED)
            inbox.Push({Et::EventKind::ReadyFinished, 0, 0, now});
        else if (packet.empty())
            inbox.Push({Et::EventKind::ReadyStart, 0, 0, now});
        else
            inbox.Push({Et::EventKind::ReadyAnswer, 0, static_cast<std::uint8_t>(packet.read<uint8>(0) != 0), now});
        return true;
    }
};

// World tick: his group as it is now, for the map-thread hook and gate (under `shared`), and his session's
// identity for the packet hook.
void PublishHisGroup()
{
    Player* human = FindOnline(HumanGuid());
    Group* group = human ? human->GetGroup() : nullptr;
    bool const ordinary = OrdinaryGroup(group);
    std::unordered_set<std::uint32_t> members;
    if (ordinary)
        for (auto const& slot : group->GetMemberSlots())
            members.insert(slot.guid.GetCounter());
    humanSession.store(human ? reinterpret_cast<std::uintptr_t>(human->GetSession()) : 0, std::memory_order_relaxed);
    std::lock_guard guard(shared);
    humanGroupLow = ordinary ? Low(group->GetGUID()) : 0;
    humanGroupRaid = ordinary && group->isRaidGroup();
    humanMembers.swap(members);
}

// World tick: applies what the hooks captured, in the order he did it.
void DrainInbox(Et::Switches const& sw)
{
    Et::Inbox::Drained drained = inbox.Drain();
    if (drained.dropped)
        LOG_WARN("module.leeroy", "etiquette_inbox_dropped count={}", drained.dropped);
    if (drained.events.empty())
        return;
    Player* human = FindOnline(HumanGuid());
    Group* group = human ? human->GetGroup() : nullptr;
    if (!human || !OrdinaryGroup(group))
        return;   // he left the world or the group since: nothing of it applies any more
    std::uint32_t const groupLow = Low(group->GetGUID());
    for (Et::Event const& event : drained.events)
        switch (event.kind)
        {
            case Et::EventKind::DbmPull:
                if (sw.PullTimer())
                    HisSignal(human, {event.seconds}, "his_dbm", event.atMs);
                break;
            case Et::EventKind::TextPull:
            {
                bool running = false;
                {
                    std::lock_guard guard(shared);
                    running = Et::TimerRunning(hisBar, event.atMs);
                }
                if (sw.PullTimer() && !running)   // DBM's own countdown lines follow its bar
                    HisSignal(human, {event.seconds}, "his_text", event.atMs);
                break;
            }
            case Et::EventKind::ReadyStart:
                HisReadyCheck(human, event.atMs);
                break;
            case Et::EventKind::ReadyAnswer:
                if (auto it = checks.find(groupLow); it != checks.end() && it->second.botLed)
                    it->second.humanReady = event.value != 0;
                break;
            case Et::EventKind::ReadyFinished:
                if (auto it = checks.find(groupLow); it != checks.end())
                    it->second.finishedSeen = true;
                break;
            case Et::EventKind::Mark:
                hisMarkMs = event.atMs;
                hisMarkGroup = groupLow;
                break;
        }
}

// Gives the stock behaviour back for every ritual switched off since the last call: by a reload, or by
// Leeroy.Enable (read by Current() as it changes). World thread.
void ApplySwitches(Et::Switches const& sw)
{
    bool const readyOff = lastSwitches.ReadyCheck() && !sw.ReadyCheck();
    bool const pullOff = lastSwitches.PullTimer() && !sw.PullTimer();
    bool const marksOff = lastSwitches.Marks() && !sw.Marks();
    lastSwitches = sw;
    if (readyOff)
    {
        // An open bot-led check goes out finished first, so his client's ready check frame closes now.
        for (auto& [groupLow, check] : checks)
            if (check.botLed && !check.finishedSeen)
                if (Group* group = sGroupMgr->GetGroupByGUID(groupLow))
                {
                    WorldPacket data(MSG_RAID_READY_CHECK_FINISHED);
                    group->BroadcastPacket(&data, true, -1);
                    check.finishedSeen = true;
                }
        checks.clear();
    }
    std::lock_guard guard(shared);
    if (readyOff)
        answering.clear();   // stock answers again at once
    if (pullOff)
        hisBar = {};
    if ((readyOff || pullOff) && !sw.PullTimer() && !sw.ReadyCheck())
        for (auto& gate : gates)
            gate.second.hold = false;
    if (marksOff)
    {
        marks.clear();   // the icons themselves are left as they are
        unseenIcons.clear();
    }
}

Leeroy::SwitchValue BoolSwitch(char const* key, bool def)
{
    static std::string const unset = "\n";
    std::string const raw = sConfigMgr->GetOption<std::string>(key, unset, false);
    return Leeroy::ReadSwitch(raw == unset ? std::nullopt : std::optional<std::string_view>(raw), def);
}
}

void ReloadEtiquette()
{
    auto store = [](char const* key, Leeroy::SwitchValue value, std::atomic<bool>& to)
    {
        if (value.invalid)
            LOG_WARN("module.leeroy", "etiquette_switch_invalid key={} reason=switch_not_boolean", key);
        to.store(value.on, std::memory_order_relaxed);
    };
    store("Leeroy.Etiquette.Enable", BoolSwitch("Leeroy.Etiquette.Enable", true), swEnable);
    store("Leeroy.Etiquette.Marks", BoolSwitch("Leeroy.Etiquette.Marks", true), swMarks);
    store("Leeroy.Etiquette.PullTimer", BoolSwitch("Leeroy.Etiquette.PullTimer", true), swPull);
    store("Leeroy.Etiquette.ReadyCheck", BoolSwitch("Leeroy.Etiquette.ReadyCheck", true), swReady);
    Et::Switches const sw = Current();
    ApplySwitches(sw);
    LOG_INFO("module.leeroy", "mod-leeroy: etiquette enable={} marks={} pull_timer={} ready_check={}",
        sw.enable ? 1 : 0, sw.Marks() ? 1 : 0, sw.PullTimer() ? 1 : 0, sw.ReadyCheck() ? 1 : 0);
}

void InstallEtiquetteHooks()
{
#if LEEROY_ETIQUETTE_READY_HOOK
    PlayerbotReadyCheckHook::Set(&readyHook);
    readyHookInstalled.store(true, std::memory_order_relaxed);
    LOG_INFO("module.leeroy", "mod-leeroy: ready check hook installed");
#else
    LOG_INFO("module.leeroy", "mod-leeroy: ready check hook unavailable: playerbots lacks PlayerbotReadyCheckHook");
#endif
#if LEEROY_ETIQUETTE_PULL_GATE
    DcPullGate::Set(&pullGate);
    LOG_INFO("module.leeroy", "mod-leeroy: pull gate installed");
#else
    LOG_INFO("module.leeroy", "mod-leeroy: pull gate unavailable: dungeon-clear lacks DcPullGate");
#endif
}

void TickEtiquette(std::uint32_t /*diffMs*/)
{
    Et::Switches const sw = Current();
    ApplySwitches(sw);
    PublishHisGroup();
    DrainInbox(sw);
    std::uint64_t const now = NowMs();
    if (sw.PullTimer())
        TickHisBar(now);
    TickRituals(now, sw);
    TickChecks(now);
    if (sw.Marks() && now >= untilMarksMs)
    {
        untilMarksMs = now + kMarksEveryMs;
        TickMarks(now);
    }
}

void AddEtiquetteScripts()
{
    new EtiquettePlayerScript();
    new EtiquetteServerScript();
}
}
