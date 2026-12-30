// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
// Vanilla PvP ranks by standing (Leeroy.PvpStanding.Enable): the honor each character really earns and its honorable
// kills go into a ledger, every faction is ranked on its last WindowDays days before today plus today so far, once a
// day and at start (Lib/LeeroyPvpStandingPolicy; a random-bot account's honor counts at BotHonorPercent), and each
// character gets its rank title, lifetime rank byte and, off random-bot accounts, the hidden rank quests
// (Lib/LeeroyPvpStandingService).
#include "LeeroyConfigSwitch.h"
#include "LeeroyModule.h"
#include "LeeroyPvpStandingPolicy.h"
#include "LeeroyPvpStandingService.h"
#include "Realm/RealmPorts.h"
#include "DatabaseEnv.h"
#include "DBCStores.h"
#include "GameTime.h"
#include "Log.h"
#include "ObjectAccessor.h"
#include "ObjectMgr.h"
#include "Player.h"
#include "QueryCallback.h"
#include "QueryResult.h"
#include "QuestDef.h"
#include "ScriptMgr.h"
#include "Transaction.h"
#include <algorithm>
#include <atomic>
#include <chrono>
#include <deque>
#include <memory>
#include <mutex>
#include <optional>
#include <set>
#include <shared_mutex>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace
{
// The core boundary that tests/TestPvpStandingScript.cpp replaces; everything after it compiles there too.
enum class Presence { Gone, Away, Here };

Player* FindForApply(std::uint32_t guid, Presence& presence)
{
    Player* player = ObjectAccessor::FindConnectedPlayer(ObjectGuid::Create<HighGuid::Player>(guid));
    presence = !player ? Presence::Gone
        : player->IsInWorld() && !player->IsDuringRemoveFromWorld() && player->GetSession() ? Presence::Here
        : Presence::Away;
    return presence == Presence::Here ? player : nullptr;
}

std::vector<std::uint32_t> OnlineGuids()
{
    std::vector<std::uint32_t> guids;
    std::shared_lock<std::shared_mutex> lock(*HashMapHolder<Player>::GetLock());
    for (auto const& [guid, player] : ObjectAccessor::GetPlayers())
        if (player)
            guids.push_back(guid.GetCounter());
    return guids;
}

std::uint64_t NowMs()
{
    return std::uint64_t(std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count());
}

bool OnBotAccount(std::uint32_t guid)
{
    return Leeroy::Realm::IsOnRandomBotAccount(guid);
}

// mod-individual-progression's kill-count rank titles (its local patch's switch, on by default; an unreadable value is
// off there too). Its own read logs a missing or unreadable key, so this one stays quiet.
bool IndividualProgressionRanksOn()
{
    return Leeroy::BoolSwitch("IndividualProgression.VanillaPvpRanks.Enable", true).on;
}
}

namespace Leeroy::Guild
{
namespace
{
using namespace Leeroy::PvpStanding;

constexpr std::uint32_t FlushIntervalMs = 60000;
constexpr std::uint64_t RetryMs = 300000;
constexpr std::size_t PlayersPerTick = 25;
constexpr std::uint32_t QuestsPerTick = 25;

struct Settings
{
    bool on = false;
    std::uint32_t minKills = 15;
    std::uint32_t windowDays = 7;
    int resetHour = 6;
    std::uint32_t botHonorPercent = kDefaultBotHonorPercent;
};

Settings ReadSettings()
{
    LeeroyModule& module = LeeroyModule::Instance();
    auto const& cfg = module.Config();
    Settings read;
    read.on = module.Enabled() && cfg.pvpStandingEnable;
    read.minKills = cfg.pvpStandingMinKills;
    read.windowDays = cfg.pvpStandingWindowDays;
    read.resetHour = int(cfg.pvpStandingResetHour);
    read.botHonorPercent = ClampBotHonorPercent(cfg.pvpStandingBotHonorPercent);
    return read;
}

std::int64_t Now()
{
    return std::int64_t(GameTime::GetGameTime().count());
}

// Shared with the map threads (the kill hooks) and the login and logout hooks.
PendingLedger pending;
std::mutex sampleLock;             // each character's last honor sample since its login
std::unordered_map<std::uint32_t, HonorSample> samples;
std::atomic<bool> active{false};  // started and switched on: record, show ranks, apply
std::atomic<bool> cacheReady{false}; // the cache holds a finished recompute
std::atomic<int> resetHour{6};
std::mutex cacheLock;              // the world thread writes the cache under it; it reads it without
std::unordered_map<std::uint32_t, Standing> cache;
std::mutex queueLock;
std::deque<std::uint32_t> queueOrder;
std::unordered_set<std::uint32_t> queued;

// World thread only.
Settings settings;
bool started = false;
bool storeFailed = false; // on at start, but the tables could not be opened: off until a restart
bool warnedRestart = false;
RecomputeClock recomputeClock;
enum class Stage { Idle, Flushing, Reading, Writing };
Stage stage = Stage::Idle;
bool recomputeFlushed = false;
std::uint32_t recomputeDay = 0;
std::uint32_t flushTimer = 0;
std::set<std::uint32_t> missingQuests;
struct Applied
{
    std::uint32_t players = 0;
    std::uint32_t titles = 0;
    std::uint32_t quests = 0;
    std::uint32_t raised = 0;
} applied;

// Async database work, polled on the world thread; the callbacks keep no game object.
struct WriteIo
{
    std::optional<bool> committed;
    std::unique_ptr<TransactionCallback> callback;
    std::size_t rows = 0;
};
struct ReadIo
{
    bool ready = false;
    QueryResult rows;
    std::unique_ptr<QueryCallback> callback;
};
std::shared_ptr<WriteIo> flushIo;
std::shared_ptr<WriteIo> rankIo;
std::shared_ptr<ReadIo> readIo;

std::shared_ptr<WriteIo> Commit(std::vector<std::string> const& statements, std::size_t rows)
{
    CharacterDatabaseTransaction transaction = CharacterDatabase.BeginTransaction();
    for (std::string const& sql : statements)
        transaction->Append(sql);
    auto io = std::make_shared<WriteIo>();
    io->rows = rows;
    io->callback = std::make_unique<TransactionCallback>(CharacterDatabase.AsyncCommitTransaction(transaction));
    io->callback->AfterComplete([weak = std::weak_ptr<WriteIo>(io)](bool committed)
    {
        if (auto state = weak.lock())
            state->committed = committed;
    });
    return io;
}

// One flush writes at a time; true while one is writing. A failed write is not run again: a COMMIT lost on the
// way may have been written, and running it again would count that honor twice.
bool Flush()
{
    if (flushIo)
        return true;
    std::vector<LedgerRow> const rows = pending.Take();
    if (rows.empty())
        return false;
    flushIo = Commit(LedgerStatements(rows), rows.size());
    return true;
}

void PollIo()
{
    if (flushIo && !flushIo->committed)
        flushIo->callback->InvokeIfReady();
    if (flushIo && flushIo->committed)
    {
        if (!*flushIo->committed)
            LOG_ERROR("module.leeroy", "pvp_standing_flush_failed cells={}", flushIo->rows);
        flushIo.reset();
    }
    if (readIo && !readIo->ready)
        readIo->callback->InvokeIfReady();
    if (rankIo && !rankIo->committed)
        rankIo->callback->InvokeIfReady();
}

// The world thread, or the character's own login or logout hook. Forcing the core's honor-field update first makes
// a UTC day rollover since the last sample visible (today's value moved into yesterday's).
HonorSample ReadHonor(Player* player, std::uint32_t& yesterday)
{
    player->UpdateHonorFields();
    yesterday = player->GetUInt32Value(PLAYER_FIELD_YESTERDAY_CONTRIBUTION);
    return {player->GetUInt32Value(PLAYER_FIELD_TODAY_CONTRIBUTION), UtcDay(Now())};
}

// At login: whatever the field holds now was counted already, by the seed (the first start, when nobody was online)
// or by the samples of the session that earned it (the last one at its logout), so it is only the baseline.
void Baseline(Player* player)
{
    std::uint32_t yesterday = 0;
    HonorSample const sample = ReadHonor(player, yesterday);
    std::lock_guard<std::mutex> guard(sampleLock);
    samples[player->GetGUID().GetCounter()] = sample;
}

// The honor earned since the last sample goes on today's day key. A character with no sample yet (the feature was
// off at its login) gets its baseline.
void Sample(Player* player, bool leaving)
{
    std::uint32_t const guid = player->GetGUID().GetCounter();
    std::uint32_t yesterday = 0;
    HonorSample const now = ReadHonor(player, yesterday);
    std::uint32_t earned = 0;
    {
        std::lock_guard<std::mutex> guard(sampleLock);
        auto const [found, fresh] = samples.try_emplace(guid, now);
        if (!fresh)
        {
            earned = HonorEarned(found->second, now.today, yesterday, now.utcDay);
            found->second = now;
        }
        if (leaving)
            samples.erase(found);
    }
    if (earned)
        pending.Add(guid, DayKey(Now(), resetHour.load()), double(earned), 0);
}

// World thread: everyone in the world (one being teleported is sampled next time, nothing is lost).
void SampleAll()
{
    for (std::uint32_t guid : OnlineGuids())
    {
        Presence presence = Presence::Gone;
        if (Player* player = FindForApply(guid, presence))
            Sample(player, false);
    }
}

void Mark(std::uint32_t guid)
{
    std::lock_guard<std::mutex> guard(queueLock);
    if (queued.insert(guid).second)
        queueOrder.push_back(guid);
}

void MarkAllOnline()
{
    for (std::uint32_t guid : OnlineGuids())
        Mark(guid);
}

void StartRead()
{
    readIo = std::make_shared<ReadIo>();
    readIo->callback = std::make_unique<QueryCallback>(
        CharacterDatabase.AsyncQuery(StandingQuery(recomputeDay, settings.windowDays)));
    readIo->callback->WithCallback([weak = std::weak_ptr<ReadIo>(readIo)](QueryResult rows)
    {
        if (auto state = weak.lock())
        {
            state->rows = std::move(rows);
            state->ready = true;
        }
    });
}

std::uint32_t Narrow(std::uint64_t value, std::uint64_t high)
{
    return std::uint32_t(std::min(value, high));
}

// The read is back: rank (the ledger keeps raw honor; a random-bot account's counts at the percent from here), swap
// the cache, queue every online character and write the ranks.
void FinishRead()
{
    QueryResult rows = std::move(readIo->rows);
    readIo.reset();
    if (!rows)
    {
        LOG_ERROR("module.leeroy", "pvp_standing_recompute_failed stage=read retry_s={}", RetryMs / 1000);
        recomputeClock.Failed(NowMs(), RetryMs);
        stage = Stage::Idle;
        return;
    }
    std::vector<StandingRow> found;
    do
    {
        Field* fields = rows->Fetch();
        std::uint32_t const guid = Narrow(fields[0].Get<uint64>(), 0xFFFFFFFFu);
        found.push_back({guid, std::uint8_t(Narrow(fields[1].Get<uint64>(), 255)), double(fields[2].Get<uint64>()),
            Narrow(fields[3].Get<uint64>(), 0xFFFFFFFFu), std::uint8_t(Narrow(fields[4].Get<uint64>(), kMaxRank)),
            guid && OnBotAccount(guid)});
    } while (rows->NextRow());

    Recomputed result = Recompute(found, cache, settings.minKills, settings.botHonorPercent);
    {
        std::lock_guard<std::mutex> guard(cacheLock);
        cache.swap(result.standings);
    }
    cacheReady.store(true);
    recomputeClock.Done(recomputeDay);
    MarkAllOnline();
    LOG_INFO("module.leeroy",
        "pvp_standing_recomputed alliance_ranked={} horde_ranked={} unranked={} top14={} bot_honor_pct={}",
        result.allianceRanked, result.hordeRanked, result.unranked, result.top14, settings.botHonorPercent);

    std::vector<std::string> statements = RankStatements(result.rows, std::uint32_t(Now()));
    if (std::string prune = PruneStatement(recomputeDay, settings.windowDays); !prune.empty())
        statements.push_back(std::move(prune));
    if (statements.empty())
    {
        stage = Stage::Idle;
        return;
    }
    rankIo = Commit(statements, result.rows.size());
    stage = Stage::Writing;
}

void Advance(std::uint32_t today)
{
    switch (stage)
    {
        case Stage::Idle:
            if (!recomputeClock.Due(today, NowMs()))
                return;
            stage = Stage::Flushing;
            recomputeDay = today;
            recomputeFlushed = false;
            [[fallthrough]];
        case Stage::Flushing:
            // Honor first: wait for a flush already writing, then flush what is pending now.
            if (flushIo)
                return;
            if (!recomputeFlushed)
            {
                recomputeFlushed = true;
                SampleAll();
                if (Flush())
                    return;
            }
            StartRead();
            stage = Stage::Reading;
            return;
        case Stage::Reading:
            if (readIo->ready)
                FinishRead();
            return;
        case Stage::Writing:
            if (!rankIo->committed)
                return;
            if (!*rankIo->committed)
                LOG_ERROR("module.leeroy", "pvp_standing_recompute_failed stage=write rows={}", rankIo->rows);
            rankIo.reset();
            stage = Stage::Idle;
            return;
    }
}

CharTitlesEntry const* TitleEntry(std::uint32_t id)
{
    return id ? sCharTitlesStore.LookupEntry(id) : nullptr;
}

PlayerRanks ReadRanks(Player* player, std::uint8_t team)
{
    PlayerRanks ranks;
    ranks.team = team;
    ranks.botAccount = OnBotAccount(player->GetGUID().GetCounter());
    for (std::uint32_t id = 1; id <= kRankTitles; ++id)
        if (CharTitlesEntry const* entry = TitleEntry(id))
            ranks.knownTitle[id] = player->HasTitle(entry);
    // PLAYER_CHOSEN_TITLE holds a CharTitles bit index, not an ID. For the rank titles 1..28 the two are equal
    // (checked against the live CharTitles.dbc); any other chosen title is only kept, so it is never looked up.
    ranks.chosenTitle = player->GetUInt32Value(PLAYER_CHOSEN_TITLE);
    for (std::uint8_t rank = 1; rank <= kMaxRank; ++rank)
        ranks.rankQuest[rank] = player->GetQuestStatus(kRankQuestBase + rank) == QUEST_STATUS_REWARDED;
    ranks.lifetimeByte = player->GetByteValue(PLAYER_FIELD_BYTES, PLAYER_FIELD_BYTES_OFFSET_LIFETIME_MAX_PVP_RANK);
    return ranks;
}

// World thread. False when quests are still owed after this tick's quest budget ran out.
bool ApplyTo(Player* player, std::uint32_t& questBudget)
{
    TeamId const teamId = player->GetTeamId(true);
    if (teamId != TEAM_ALLIANCE && teamId != TEAM_HORDE)
        return true;
    std::uint32_t const guid = player->GetGUID().GetCounter();
    PlayerRanks const ranks = ReadRanks(player, teamId == TEAM_HORDE ? 1 : 0);
    Standing standing{ranks.team, 0, 0};
    if (auto const found = cache.find(guid); found != cache.end())
        standing = found->second;
    ApplyPlan const plan = PlanApply(ranks, standing.rank, standing.highest);

    // The new title first, so the rank achievements are credited while it is known; then the others go.
    if (CharTitlesEntry const* entry = TitleEntry(plan.grantTitle))
        player->SetTitle(entry);
    for (std::uint32_t id : plan.removeTitles)
        if (CharTitlesEntry const* entry = TitleEntry(id))
            player->SetTitle(entry, true);
    if (plan.TitlesChange())
    {
        player->UpdateAchievementCriteria(ACHIEVEMENT_CRITERIA_TYPE_OWN_RANK);
        ++applied.titles;
    }
    // Removing the chosen title clears it, so compare with what the character shows now. The field is a bit index
    // and plan.chosenTitle an ID: equal for the rank titles 1..28, and a kept title compares its own bit index.
    if (player->GetUInt32Value(PLAYER_CHOSEN_TITLE) != plan.chosenTitle)
    {
        if (!plan.chosenTitle)
            player->SetCurrentTitle(nullptr, true);
        else if (CharTitlesEntry const* entry = TitleEntry(plan.chosenTitle))
            player->SetCurrentTitle(entry);
    }
    if (plan.setLifetimeByte)
        player->SetByteValue(PLAYER_FIELD_BYTES, PLAYER_FIELD_BYTES_OFFSET_LIFETIME_MAX_PVP_RANK, plan.lifetimeByte);

    bool done = true;
    for (std::uint32_t questId : plan.rewardQuests)
    {
        Quest const* quest = sObjectMgr->GetQuestTemplate(questId);
        if (!quest)
        {
            if (missingQuests.insert(questId).second)
                LOG_ERROR("module.leeroy", "pvp_standing_rank_quest_missing quest={}", questId);
            continue;
        }
        if (!questBudget)
        {
            done = false;
            break;
        }
        --questBudget;
        // As mod-individual-progression rewards them. The quests are tracking quests, which CompleteQuest
        // already rewards; reward it here only if that did not happen.
        player->AddQuest(quest, nullptr);
        player->CompleteQuest(questId);
        if (player->GetQuestStatus(questId) != QUEST_STATUS_REWARDED)
            player->RewardQuest(quest, 0, player, false, false);
        ++applied.quests;
    }

    if (plan.highest > standing.highest)
    {
        standing.team = ranks.team;
        standing.highest = plan.highest;
        {
            std::lock_guard<std::mutex> guard(cacheLock);
            cache[guid] = standing;
        }
        CharacterDatabase.Execute(RaiseHighestStatement(guid, standing, std::uint32_t(Now())));
        ++applied.raised;
    }
    ++applied.players;
    return done;
}

void ApplyQueued()
{
    if (!cacheReady.load())
        return;
    std::vector<std::uint32_t> batch;
    {
        std::lock_guard<std::mutex> guard(queueLock);
        while (!queueOrder.empty() && batch.size() < PlayersPerTick)
        {
            batch.push_back(queueOrder.front());
            queued.erase(queueOrder.front());
            queueOrder.pop_front();
        }
    }
    std::uint32_t questBudget = QuestsPerTick;
    for (std::uint32_t guid : batch)
    {
        Presence presence = Presence::Gone;
        Player* player = FindForApply(guid, presence);
        if (presence == Presence::Away)
            Mark(guid); // teleporting: later
        else if (player && !ApplyTo(player, questBudget))
            Mark(guid); // more quests owed
    }
}

void LogApplied()
{
    if (!applied.players)
        return;
    LOG_INFO("module.leeroy", "pvp_standing_applied players={} titles={} quests={} highest_raised={}",
        applied.players, applied.titles, applied.quests, applied.raised);
    applied = {};
}

void Seed()
{
    QueryResult rows = CharacterDatabase.Query(kSeedQuery);
    if (!rows)
    {
        LOG_ERROR("module.leeroy", "pvp_standing_seed_failed");
        return;
    }
    std::vector<CharacterHonor> characters;
    do
    {
        Field* fields = rows->Fetch();
        CharacterHonor honor;
        honor.guid = Narrow(fields[0].Get<uint64>(), 0xFFFFFFFFu);
        honor.todayHonor = Narrow(fields[1].Get<uint64>(), 0xFFFFFFFFu);
        honor.yesterdayHonor = Narrow(fields[2].Get<uint64>(), 0xFFFFFFFFu);
        honor.todayKills = Narrow(fields[3].Get<uint64>(), 0xFFFFFFFFu);
        honor.yesterdayKills = Narrow(fields[4].Get<uint64>(), 0xFFFFFFFFu);
        honor.logoutTime = std::int64_t(Narrow(fields[5].Get<uint64>(), 0xFFFFFFFFu));
        if (honor.guid)
            characters.push_back(honor);
    } while (rows->NextRow());

    std::int64_t const now = Now();
    std::vector<LedgerRow> const ledger = SeedRows(characters, now, DayKey(now, settings.resetHour));
    if (!ledger.empty())
    {
        CharacterDatabaseTransaction transaction = CharacterDatabase.BeginTransaction();
        for (std::string const& sql : LedgerStatements(ledger))
            transaction->Append(sql);
        CharacterDatabase.DirectCommitTransaction(transaction);
    }
    LOG_INFO("module.leeroy", "pvp_standing_seeded characters={} rows={}", characters.size(), ledger.size());
}

// Startup, world thread: the only synchronous database use. Never reads a table it has not seen exist (a
// missing table stops the core).
bool OpenStore()
{
    CharacterDatabase.DirectExecute(kCreateHonorTable);
    CharacterDatabase.DirectExecute(kCreateRankTable);
    QueryResult tables = CharacterDatabase.Query(kTablesQuery);
    if (!tables || tables->Fetch()[0].Get<uint64>() != 2)
    {
        LOG_ERROR("module.leeroy", "pvp_standing_unavailable reason=tables");
        return false;
    }
    QueryResult counts = CharacterDatabase.Query(kCountsQuery);
    if (!counts)
    {
        LOG_ERROR("module.leeroy", "pvp_standing_unavailable reason=counts");
        return false;
    }
    // Seeded once: before the first recompute ever wrote a rank row.
    if (counts->Fetch()[0].Get<uint64>() == 0 && counts->Fetch()[1].Get<uint64>() == 0)
        Seed();
    return true;
}

void Start()
{
    settings = ReadSettings();
    resetHour.store(settings.resetHour);
    if (!settings.on)
    {
        LOG_INFO("module.leeroy", "pvp_standing off");
        return;
    }
    if (!OpenStore())
    {
        storeFailed = true;
        return;
    }
    // Both would write the rank titles and the lifetime byte: its live conf needs the key at 0.
    if (IndividualProgressionRanksOn())
        LOG_WARN("module.leeroy", "pvp_standing_ipp_ranks_still_on");
    started = true;
    active.store(true);
}

void Sync()
{
    Settings const next = ReadSettings();
    bool const wasOn = settings.on;
    settings = next;
    resetHour.store(next.resetHour);
    if (!started)
    {
        if (next.on && !warnedRestart && !storeFailed)
        {
            warnedRestart = true;
            LOG_WARN("module.leeroy", "pvp_standing_needs_restart");
        }
        return;
    }
    active.store(next.on);
    if (!next.on && wasOn)
    {
        // Off records nothing: whoever is online when it comes back starts from a new baseline.
        std::lock_guard<std::mutex> guard(sampleLock);
        samples.clear();
    }
    if (next.on && !wasOn && cacheReady.load())
        MarkAllOnline();
}

void Tick(std::uint32_t diff)
{
    PollIo();
    Sync();
    if (!started)
        return;
    if ((flushTimer += diff) >= FlushIntervalMs)
    {
        flushTimer = 0;
        if (settings.on)
            SampleAll();
        Flush();
        LogApplied();
    }
    if (!settings.on)
        return;
    Advance(DayKey(Now(), settings.resetHour));
    ApplyQueued();
}

// Shutdown (the world has stopped, everyone is still logged in): the last samples and whatever is pending are queued
// behind any flush still writing; the pool drains it before closing.
void Stop()
{
    if (!started)
        return;
    if (settings.on)
        SampleAll();
    std::vector<LedgerRow> const rows = pending.Take();
    if (rows.empty())
        return;
    CharacterDatabaseTransaction transaction = CharacterDatabase.BeginTransaction();
    for (std::string const& sql : LedgerStatements(rows))
        transaction->Append(sql);
    CharacterDatabase.CommitTransaction(transaction);
}

// Map threads: the killer's honorable kill (its honor comes with the samples), and the victim's current rank for
// the "HK: <rank>" line.
void Record(Player* killer)
{
    if (killer && active.load())
        pending.Add(killer->GetGUID().GetCounter(), DayKey(Now(), resetHour.load()), 0.0, 1);
}

void ShowRank(Player* victim, int32& victimRank)
{
    if (!victim || !active.load() || !cacheReady.load())
        return;
    std::uint8_t rank = 0;
    {
        std::lock_guard<std::mutex> guard(cacheLock);
        if (auto const found = cache.find(victim->GetGUID().GetCounter()); found != cache.end())
            rank = found->second.rank;
    }
    victimRank = int32(LifetimeRankByte(rank));
}

class PvpStandingWorldScript : public WorldScript
{
public:
    PvpStandingWorldScript() : WorldScript("LeeroyPvpStandingWorldScript",
        {WORLDHOOK_ON_STARTUP, WORLDHOOK_ON_UPDATE, WORLDHOOK_ON_SHUTDOWN}) { }

    void OnStartup() override { Start(); }
    void OnUpdate(uint32 diff) override { Tick(diff); }
    void OnShutdown() override { Stop(); }
};

class PvpStandingPlayerScript : public PlayerScript
{
public:
    PvpStandingPlayerScript() : PlayerScript("LeeroyPvpStandingPlayerScript",
        {PLAYERHOOK_ON_LOGIN, PLAYERHOOK_ON_LOGOUT, PLAYERHOOK_ON_VICTIM_REWARD_BEFORE,
         PLAYERHOOK_ON_VICTIM_REWARD_AFTER}) { }

    void OnPlayerLogin(Player* player) override
    {
        if (!player || !active.load())
            return;
        Baseline(player);
        Mark(player->GetGUID().GetCounter());
    }

    // Before the session goes: what was earned since the last sample.
    void OnPlayerLogout(Player* player) override
    {
        if (!player)
            return;
        if (active.load())
            Sample(player, true);
        else
        {
            std::lock_guard<std::mutex> guard(sampleLock);
            samples.erase(player->GetGUID().GetCounter());
        }
    }

    void OnPlayerVictimRewardBefore(Player* /*killer*/, Player* victim, uint32& /*killerTitle*/,
        int32& victimRank) override
    {
        ShowRank(victim, victimRank);
    }

    void OnPlayerVictimRewardAfter(Player* killer, Player* /*victim*/, uint32& /*killerTitle*/,
        int32& /*victimRank*/, float& /*honor*/) override
    {
        Record(killer);
    }
};
}
}

void AddSC_leeroy_pvp_standing()
{
    new Leeroy::Guild::PvpStandingWorldScript();
    new Leeroy::Guild::PvpStandingPlayerScript();
}
