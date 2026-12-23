// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoTottDiag.h"
#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// The R8 capture (dojo/leeroy_dojo/realm/tott_diag.py; diagnostic only, no gate): why no bot hit the member Ghur'sha
// holds under Enslave in the sets' run 1. The human fixture, Dojomaster, a GM for the fight (never an Enslave
// candidate, never attacked), leads four level-80 playerbots grouped under him the way S6 groups its four, in a
// normal instance of map 643, driven from the world thread one tick at a time:
//   login, enter   the fixture and the four logged in, the fixture in through the portal's area trigger;
//   mgr, party     his PlayerbotMgr, the group with him as the bots' master, him a GM, beside Erunak;
//   bring          the four teleported to him (the leader's bind takes them into his instance);
//   pull           the bots pull Erunak (forced on the tank after 3 s), then S3's blow with the tank as attacker;
//   let_go         Ghur'sha in his fight: the clock starts;
//   watch          every tick, first the end of a hold is read (the freed member's health, before anything heals
//                  it, with the damage on it by source from a hook inert anywhere else), then the hold keeps every
//                  living member not under Enslave whole (its health set, no spell, heal, threat or combat event; the
//                  enslaved member never touched), and every 200 ms the sampler writes one party line and one line
//                  per bot through the playerbots logger, in order with the engine's own per-action trace in
//                  Playerbots.log. Ends at his death or reset, three closed Enslave windows, or 120 s.
// Then everyone goes home to map 0 unbound from map 643, the fixture stops being a GM there, the four log out, and
// the fixture logs in once more to prove his PlayerbotMgr went with his logout and his GM flag with the fight.

#include "DojoHuman.h"
#include "DojoRaid.h"
#include "DojoRuntime.h"
#include "DojoTott.h"
#include "DojoTottR8.h"
#include "DojoTottStim.h"
#include "TOTTTriggers.h"
#include "ThroneOfTheTides.h"
#include "AccountMgr.h"
#include "AiObjectContext.h"
#include "CharacterCache.h"
#include "Chat.h"
#include "CommandScript.h"
#include "Creature.h"
#include "Group.h"
#include "GroupMgr.h"
#include "InstanceMapScript.h"
#include "InstanceSaveMgr.h"
#include "InstanceScript.h"
#include "Log.h"
#include "Map.h"
#include "ObjectAccessor.h"
#include "ObjectMgr.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "PlayerbotAIConfig.h"
#include "PlayerbotMgr.h"
#include "Playerbots.h"
#include "ScriptMgr.h"
#include "UnitScript.h"
#include "WorldScript.h"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <array>
#include <mutex>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace
{
using nlohmann::json;
using namespace Acore::ChatCommands;
namespace S = Dojo::TottR8;
namespace P = Dojo::TottStim;  // the party's logout steps, S6's
namespace T = Dojo::Tott;
namespace L = Leeroy::Tott;

constexpr char const* FixtureName = "Dojomaster";
constexpr uint32 FixtureLevel = 80;
constexpr uint32 TrialMs = 300000;      // the capture, cleanup aside: logins, entry, the pull and 120 s of watch
constexpr uint32 EnterMs = 30000;       // the far teleport into map 643
constexpr uint32 PartyMs = 30000;       // the four logged in, and later teleported in
constexpr uint32 ForceAfterMs = 3000;   // a pull nobody answered by proximity is forced on the tank
constexpr uint32 EngageWaitMs = 10000;  // Erunak in his fight after the pull
constexpr uint32 ReleaseMs = 5000;      // Ghur'sha in his fight once Erunak is let go at his next update
constexpr uint32 HomeMs = 30000;        // the far teleport home
constexpr uint32 ReloginMs = 30000;     // the fixture logged in again, for the mgr check
constexpr float PartyYards = 12.0f;     // the fixture, then the four, from Erunak: inside his reach, so they pull him
constexpr float Pi = 3.14159265f;
constexpr uint32 EntranceTrigger = 6201;
Position const HomePoint(-8833.0f, 626.0f, 94.0f, 0.f);  // map 0: where the fixture's preparation leaves him
// S6's shape, the sets' roles: a prot paladin (the tank: the forced pull's), a holy priest, a fire mage, a combat
// rogue.
constexpr std::array<char const*, 4> PartyNames = { "Dojotank", "Dojohealb", "Dojodpsa", "Dojodpsd" };

using SpawnRef = std::pair<ObjectGuid::LowType, CreatureData const*>;

// Erunak's spawns in map 643, read once: the world database's spawns do not change while the world runs.
std::vector<SpawnRef> const& ErunakSpawns()
{
    static std::vector<SpawnRef> const spawns = [] {
        std::vector<SpawnRef> found;
        for (auto const& [spawnId, data] : sObjectMgr->GetAllCreatureData())
            if (data.mapid == L::MapId && data.id == L::NPC_ERUNAK_STONESPEAKER)
                found.emplace_back(spawnId, &data);
        return found;
    }();
    return spawns;
}

// Why the world cannot hold the capture: map 643's instance script, its entrance and Erunak's one spawn.
std::string DataRefusal()
{
    InstanceTemplate const* instance = sObjectMgr->GetInstanceTemplate(L::MapId);
    if (!instance || !instance->ScriptId || sObjectMgr->GetScriptName(instance->ScriptId) != L::ScriptName ||
        !ScriptRegistry<InstanceMapScript>::GetScriptById(instance->ScriptId))
        return "tott_script_unresolved";
    AreaTriggerTeleport const* entrance = sObjectMgr->GetAreaTriggerTeleport(EntranceTrigger);
    if (!entrance || entrance->target_mapId != L::MapId)
        return "tott_entrance_missing";
    if (ErunakSpawns().size() != 1)
        return "tott_spawns_missing";
    return {};
}

Creature* Spawned(Map* map, ObjectGuid::LowType spawnId)
{
    auto const range = map->GetCreatureBySpawnIdStore().equal_range(spawnId);
    return range.first == range.second ? nullptr : range.first->second;
}

// Erunak in this instance, his grid loaded first if it is not there yet.
Creature* ErunakIn(Map* map)
{
    SpawnRef const& spawn = ErunakSpawns().front();
    if (Creature* c = Spawned(map, spawn.first))
        return c;
    map->LoadGrid(spawn.second->posX, spawn.second->posY);
    return Spawned(map, spawn.first);
}

Creature* GhurshaIn(Map* map)
{
    InstanceMap* instance = map ? map->ToInstanceMap() : nullptr;
    InstanceScript* script = instance ? instance->GetInstanceScript() : nullptr;
    return script ? script->GetCreature(L::DATA_MINDBENDER_GHURSHA) : nullptr;
}

// Ghur'sha in his fight: Erunak's engage already sets the encounter in progress, so his own counts only once he is
// selectable and engaged. He stays selectable while he holds a member.
bool InFight(Creature* ghursha)
{
    return ghursha && ghursha->IsAlive() && !ghursha->IsInEvadeMode() && ghursha->IsEngaged() &&
        !ghursha->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
}

uint64 RawOf(Unit const* unit) { return unit ? unit->GetGUID().GetRawValue() : 0; }

struct Trial
{
    S::Start start;
    std::string state = "idle", failure;
    std::vector<std::string> notes;
    json facts = json::object();
    uint32 elapsed = 0, phaseMs = 0, instance = 0;
    bool active = false, cleanup = false, entered = false, forced = false, mgrAdded = false, partyRefused = false;
    std::vector<ObjectGuid> party;
    ObjectGuid partyGroup;
    uint32 releasedAt = 0;
    std::optional<uint64> lastSampleMs;
    uint32 samples = 0;
    S::Windows windows;
    S::EnslaveClock clock;
    S::Tally tally;
    std::mutex tallyMutex;  // the damage hook runs in map updates; kept whole if they ever run on worker threads

    Player* Human() const { return Dojo::HumanFixture(start.token); }
    bool IsParty(ObjectGuid guid) const { return std::find(party.begin(), party.end(), guid) != party.end(); }
    Player* Member(std::size_t i) const
    {
        Player* p = i < party.size() ? ObjectAccessor::FindConnectedPlayer(party[i]) : nullptr;
        return p && p->IsInWorld() && GET_PLAYERBOT_AI(p) ? p : nullptr;
    }
    // The first tick of a phase, once.
    bool First()
    {
        if (entered)
            return false;
        entered = true;
        return true;
    }
    void Phase(std::string const& next) { state = next; phaseMs = 0; entered = false; }
    void Fail(std::string_view why) { failure = std::string(why); Phase("cleanup"); }
    void Note(std::string const& note)
    {
        if (std::find(notes.begin(), notes.end(), note) == notes.end())
            notes.push_back(note);
    }

    std::string Start(std::string const& args)
    {
        if (active || state == "cleanup_failed")
            return "fixture_busy";
        S::Parsed parsed = S::ParseStart(args);
        if (!parsed.start)
            return parsed.refusal;
        if (Dojo::State().plan.state != Dojo::RuntimeState::Armed || Dojo::State().manifest)
            return "fixture_not_armed";
        if (std::string why = DataRefusal(); !why.empty())
            return why;
        // The capture is the engine's trace: without it there is nothing to read.
        if (!sLog->ShouldLog("playerbots", LOG_LEVEL_DEBUG) || sPlayerbotAIConfig.LogInGroupOnly)
            return "engine_trace_off";
        ObjectGuid const owner = sCharacterCache->GetCharacterGuidByName(FixtureName);
        if (!owner)
            return "fixture_missing";
        // The fixture's PlayerbotMgr logs in with him (PlayerbotMgr::OnPlayerLogin): above SelfBotLevel 2 it makes him
        // a bot (`self`), and with BotAutologin it logs his account's characters in.
        if (sPlayerbotAIConfig.SelfBotLevel > 2 || sPlayerbotAIConfig.BotAutologin)
            return "fixture_playerbot_mgr_unsafe";
        uint32 const account = AccountMgr::GetId("RNDBOTDOJO");
        std::vector<ObjectGuid> members;
        for (char const* name : PartyNames)
        {
            ObjectGuid const guid = sCharacterCache->GetCharacterGuidByName(name);
            if (!account || !guid || sCharacterCache->GetCharacterAccountIdByGuid(guid) != account)
                return "fixture_account_mismatch";
            if (Player* p = ObjectAccessor::FindConnectedPlayer(guid); p && p->GetGroup())
                return "fixture_group_busy";
            members.push_back(guid);
        }
        if (std::string why = Dojo::BeginHumanFixture(parsed.start->token); !why.empty())
            return why;
        start = *parsed.start;
        failure.clear(); notes.clear();
        facts = json::object();
        elapsed = instance = releasedAt = samples = 0;
        cleanup = forced = mgrAdded = false;
        lastSampleMs.reset();
        windows = S::Windows();
        clock = S::EnslaveClock();
        {
            std::lock_guard<std::mutex> lock(tallyMutex);
            tally.Reset();
        }
        party = members;
        partyGroup.Clear();
        partyRefused = false;
        for (ObjectGuid guid : party)
            partyRefused = !Dojo::LoginRaidFixture(guid) || partyRefused;
        active = true;
        Phase("login");
        return "started";
    }

    void Update(uint32 diff)
    {
        if (!active)
            return;
        elapsed += diff;
        phaseMs += diff;
        if (state == "cleanup") { Cleanup(); return; }
        if (state == "home") { Home(); return; }
        if (state == "logout") { Logout(); return; }
        if (state == "relogin") { Relogin(); return; }
        if (elapsed > TrialMs) { Fail("tott_deadline"); return; }
        if (state == "login") { Login(); return; }
        Player* player = Human();
        if (!player) { Fail("tott_body_changed"); return; }
        if (player->IsBeingTeleported())
            return;
        if (state == "enter") { Enter(player); return; }
        Map* map = player->GetMap();
        if (map->GetId() != L::MapId || map->GetInstanceId() != instance) { Fail("tott_left_instance"); return; }
        if (state == "mgr") Mgr(player);
        else if (state == "party") Party(player);
        else if (state == "bring") Bring(player);
        else if (state == "party_in") PartyIn(player);
        else if (state == "pull") Pull(player, map);
        else if (state == "let_go") LetGo(map);
        else if (state == "watch") Watch(map);
    }

    bool PartyReady() const
    {
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* p = Member(i); !p || p->IsBeingTeleported())
                return false;
        return true;
    }

    void Login()
    {
        if (std::string why = Dojo::HumanFixtureError(start.token); !why.empty()) { Fail(why); return; }
        if (partyRefused) { Fail("party_login_refused"); return; }
        Player* player = Human();
        if (!player || player->IsBeingTeleported())
            return;
        if (!PartyReady())
        {
            if (phaseMs >= PartyMs)
                Fail("party_login_timeout");
            return;
        }
        // A GM at the start is one an earlier run left: the run sets it only for the fight.
        if (player->GetGroup() || player->GetLevel() != FixtureLevel || !player->IsAlive() || player->IsGameMaster())
        { Fail("unclean_tott_fixture"); return; }
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* p = Member(i); p->GetGroup() || p->GetLevel() != FixtureLevel || !p->IsAlive())
            { Fail("unclean_party"); return; }
        if (player->GetMap()->GetId() == L::MapId) { Fail("unclean_tott_fixture"); return; }
        if (sInstanceSaveMgr->PlayerGetBoundInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL))
        {
            sInstanceSaveMgr->PlayerUnbindInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL, true,
                player);
            Note("unbound_old_instance");
        }
        // The world's own way in: the portal's area trigger.
        AreaTriggerTeleport const* entrance = sObjectMgr->GetAreaTriggerTeleport(EntranceTrigger);
        if (!entrance || entrance->target_mapId != L::MapId) { Fail("tott_entrance_missing"); return; }
        if (!player->TeleportTo(L::MapId, entrance->target_X, entrance->target_Y, entrance->target_Z,
            entrance->target_Orientation))
        { Fail("entry_refused"); return; }
        Phase("enter");
    }

    void Enter(Player* player)
    {
        Map* map = player->GetMap();
        if (map->GetId() != L::MapId)
        {
            if (phaseMs >= EnterMs)
                Fail("entry_timeout");
            return;
        }
        instance = map->GetInstanceId();
        facts["instance"] = instance;
        // The instance runs mod-leeroy's script; a map without it would make every reading meaningless.
        InstanceMap* instanceMap = map->ToInstanceMap();
        if (!instanceMap || !instanceMap->GetInstanceScript() || instanceMap->GetScriptName() != L::ScriptName)
        { Fail("tott_script_missing"); return; }
        Phase("mgr");
    }

    void Mgr(Player* player)
    {
        PlayerbotsMgr::instance().AddPlayerbotData(player, false);
        mgrAdded = true;
        Note("fixture_playerbot_mgr_added");
        if (!GET_PLAYERBOT_MGR(player) || GET_PLAYERBOT_AI(player)) { Fail("fixture_playerbot_mgr_failed"); return; }
        Phase("party");
    }

    // The four grouped under him, with him as their master (RandomPlayerbotMgr's way for a real player), a roster line
    // each, then him a GM beside Erunak: SetGameMaster's flag on his player session keeps him out of Enslave's pick
    // and out of every attack, and changes no faction, visibility or security.
    void Party(Player* player)
    {
        Creature* erunak = ErunakIn(player->GetMap());
        if (!erunak || !erunak->IsAlive()) { Fail("erunak_missing"); return; }
        auto* group = new Group();
        if (!group->Create(player)) { delete group; Fail("party_group_creation"); return; }
        sGroupMgr->AddGroup(group);
        partyGroup = group->GetGUID();
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || !group->AddMember(bot)) { Fail("party_group_join"); return; }
            PlayerbotAI* ai = GET_PLAYERBOT_AI(bot);
            ai->SetMaster(player);
            ai->ResetStrategies();
            LOG_INFO("playerbots", "{}", S::RosterLine({ RawOf(bot), bot->GetName(),
                S::RoleOf(PlayerbotAI::IsTank(bot), PlayerbotAI::IsHeal(bot)) }));
        }
        facts["party_grouped"] = party.size();
        player->SetGameMaster(true);
        facts["fixture_gm"] = player->IsGameMaster();
        float x, y, z;
        erunak->GetNearPoint(player, x, y, z, player->GetCombatReach(), PartyYards, erunak->GetOrientation());
        player->NearTeleportTo(x, y, z, erunak->GetAngle(x, y) + Pi);
        Phase("bring");
    }

    void Bring(Player* player)
    {
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || !bot->TeleportTo(L::MapId, player->GetPositionX(), player->GetPositionY(),
                player->GetPositionZ(), player->GetOrientation()))
            { Fail("party_entry_refused"); return; }
        }
        Phase("party_in");
    }

    void PartyIn(Player* /*player*/)
    {
        bool in = true;
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || bot->IsBeingTeleported() || bot->GetMapId() != L::MapId)
            {
                in = false;
                continue;
            }
            if (bot->GetInstanceId() != instance) { Fail("party_instance_split"); return; }
        }
        if (in) { Phase("pull"); return; }
        if (phaseMs >= PartyMs)
            Fail("party_entry_timeout");
    }

    // The bots pull Erunak; one nobody pulled by proximity in 3 s is forced on the tank. Once he is in his fight, S3's
    // blow with the tank as attacker brings him to his release floor.
    void Pull(Player* /*player*/, Map* map)
    {
        Hold(map);
        Creature* erunak = ErunakIn(map);
        Player* tank = Member(0);
        if (!erunak || !erunak->IsAlive()) { Fail("erunak_missing"); return; }
        if (!tank) { Fail("tank_missing"); return; }
        if (!erunak->IsEngaged())
        {
            if (!forced && phaseMs >= ForceAfterMs)
            {
                forced = true;
                facts["forced_erunak_pull"] = true;
                if (erunak->IsAIEnabled)
                    erunak->AI()->AttackStart(tank);
            }
            if (phaseMs >= EngageWaitMs)
                Fail("erunak_no_pull");
            return;
        }
        Unit::DealDamage(tank, erunak, erunak->GetHealth());
        facts["erunak_pct_after_blow"] = uint32(erunak->GetHealthPct());
        Phase("let_go");
    }

    void LetGo(Map* map)
    {
        Hold(map);
        if (!InFight(GhurshaIn(map)))
        {
            if (phaseMs >= ReleaseMs)
                Fail("ghursha_not_released");
            return;
        }
        facts["release_ms"] = phaseMs;
        releasedAt = elapsed;
        Phase("watch");
    }

    void Watch(Map* map)
    {
        uint64 const since = elapsed - releasedAt;
        Released(map, since);
        Hold(map);
        if (!lastSampleMs || since >= *lastSampleMs + S::SampleMs)
        {
            Sample(map);
            lastSampleMs = since;
        }
        Creature* ghursha = GhurshaIn(map);
        S::Ending const ending = S::EndOf(ghursha && !ghursha->IsAlive(), InFight(ghursha), windows.Closed(), since);
        if (ending == S::Ending::None)
            return;
        facts["hold_cut"] = clock.Open();
        Cut(since);
        json closed = json::array();
        for (S::Windows::Window const& w : windows.All())
            closed.push_back(json{ { "enslaved", ObjectGuid(w.enslaved).GetCounter() }, { "from_ms", w.fromMs },
                { "to_ms", w.toMs } });
        facts["windows"] = closed;
        facts["window_open"] = windows.Open();
        facts["ending"] = S::EndingName(ending);
        facts["samples"] = samples;
        facts["watch_ms"] = since;
        Phase("cleanup");
    }

    // C1: a hold that ended, read on the world tick the capture first sees it, before the hold heals anyone: Ghur'sha
    // freed the member in the map update that just ran, so its health now is the health that freed it.
    void Released(Map* map, uint64 since)
    {
        Player* held = nullptr;
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* bot = Member(i); bot && bot->GetMap() == map && bot->HasAura(T::Id::Enslave))
                held = bot;
        if (std::optional<S::EnslaveClock::Ended> const ended = clock.Tick(RawOf(held), since))
            WriteRelease(*ended, since, false);
    }

    // At the capture's end, a member still held: its window was cut short, never a full one.
    void Cut(uint64 since)
    {
        if (std::optional<S::EnslaveClock::Ended> const ended = clock.Cut(since))
            WriteRelease(*ended, since, true);
    }

    // The release line, then one damage line per source, through the playerbots logger in order with the trace.
    void WriteRelease(S::EnslaveClock::Ended const& ended, uint64 since, bool cut)
    {
        Player* member = nullptr;
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* bot = Member(i); bot && RawOf(bot) == ended.enslaved)
                member = bot;
        std::lock_guard<std::mutex> lock(tallyMutex);
        S::Release const release{ since, ended.enslaved, ended.toMs - ended.fromMs,
            member ? double(member->GetHealthPct()) : 0.0, member ? uint64(member->GetMaxHealth()) : 0,
            member && member->IsAlive(), tally.CrossedBy(),
            tally.CrossedRole(), cut };
        LOG_INFO("playerbots", "{}", S::ReleaseLine(release));
        for (S::Tally::Source const& s : tally.Sources())
            LOG_INFO("playerbots", "{}", S::DamageLine({ since, ended.enslaved, s.by, s.role, s.amount, s.hits }));
        tally.Reset();
    }

    // I3: the damage on the member Ghur'sha holds, by source, for its release line. Inert unless the capture watches,
    // in its own instance, one of its party under 76207 (S::Counts); a pet's or totem's hit counts as its owner's.
    void OnDamage(Unit* attacker, Unit* victim, uint32 damage)
    {
        if (!active)
            return;
        Player* member = victim ? victim->ToPlayer() : nullptr;
        bool const sameInstance = member && member->GetMapId() == L::MapId && member->GetInstanceId() == instance;
        if (!S::Counts(state == "watch", sameInstance, sameInstance && IsParty(member->GetGUID()),
                       sameInstance && member->HasAura(T::Id::Enslave)))
            return;
        Player* owner = attacker ? attacker->GetCharmerOrOwnerPlayerOrPlayerItself() : nullptr;
        bool const fromParty = owner && owner != member && IsParty(owner->GetGUID());
        uint64 const by = fromParty ? RawOf(owner) : RawOf(attacker);
        char const role = fromParty ? S::RoleOf(PlayerbotAI::IsTank(owner), PlayerbotAI::IsHeal(owner)) : 'x';
        std::lock_guard<std::mutex> lock(tallyMutex);
        tally.Hit(by, role, damage, member->GetHealth(), member->GetMaxHealth());
    }

    // Every living member not under Enslave whole: its health written directly, so nothing casts, heals, makes threat
    // or a combat event. The member Ghur'sha holds is never touched, so the bots' damage on it is the reading.
    void Hold(Map* map)
    {
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || bot->GetMap() != map)
                continue;
            bool const enslaved = bot->HasAura(T::Id::Enslave) || bot->IsCharmed();
            if (S::HoldsWhole(bot->IsAlive(), enslaved) && bot->GetHealth() < bot->GetMaxHealth())
                bot->SetHealth(bot->GetMaxHealth());
        }
    }

    // One party line and one line per bot, through the playerbots logger so they land in order with the engine's
    // trace: R8's own values (TottForcedTarget, TottEngaged, the bot's "current target") and what the core says.
    void Sample(Map* map)
    {
        uint64 const ms = elapsed - releasedAt;
        Player* enslaved = nullptr;
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* bot = Member(i); bot && bot->GetMap() == map && bot->HasAura(T::Id::Enslave))
                enslaved = bot;
        Creature* ghursha = GhurshaIn(map);
        S::PartySample const now{ ms, RawOf(enslaved), enslaved && enslaved->IsCharmed(),
            enslaved ? double(enslaved->GetHealthPct()) : 0.0, ghursha ? double(ghursha->GetHealthPct()) : 0.0 };
        LOG_INFO("playerbots", "{}", S::PartyLine(now));
        windows.Sample(now.enslaved, ms);
        ++samples;
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || bot->GetMap() != map)
                continue;
            PlayerbotAI* ai = GET_PLAYERBOT_AI(bot);
            Unit* current = ai->GetAiObjectContext()->GetValue<Unit*>("current target")->Get();
            S::BotSample s;
            s.ms = ms;
            s.bot = RawOf(bot);
            s.role = S::RoleOf(PlayerbotAI::IsTank(bot), PlayerbotAI::IsHeal(bot));
            s.alive = bot->IsAlive();
            s.engine = S::EngineOf(uint8(ai->GetState()));
            s.ctarget = RawOf(current);
            s.victim = RawOf(bot->GetVictim());
            s.forced = RawOf(TottForcedTarget(bot));
            s.engaged = TottEngaged(bot, T::Id::Ghursha) != nullptr;
            bool const other = enslaved && enslaved != bot;
            s.hostile = other && !bot->IsFriendlyTo(enslaved) && bot->IsValidAttackTarget(enslaved);
            // I1: R8's own reasons to refuse the member (EnslavedMember, Attackable), read the way they read them.
            s.range = other && bot->IsWithinDistInMap(enslaved, S::TargetRangeYards);
            s.los = other && bot->IsWithinLOSInMap(enslaved);
            s.sel = other && !enslaved->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE);
            LOG_INFO("playerbots", "{}", S::BotLine(s));
        }
    }

    void Cleanup()
    {
        Player* player = Human();
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* bot = Member(i))
            {
                GET_PLAYERBOT_AI(bot)->SetMaster(nullptr);
                if (bot->GetGroup() && bot->GetGroup()->GetGUID() == partyGroup)
                    bot->GetGroup()->Disband();
                bot->RemoveCharmAuras();
                bot->RemoveAurasDueToSpell(T::Id::Enslave);
                bot->RemoveAurasDueToSpell(S::EnslaveBuff);
                if (!bot->IsAlive())
                {
                    bot->ResurrectPlayer(1.0f);
                    bot->SpawnCorpseBones();
                }
                bot->CombatStop(true);
                if (bot->GetMapId() == L::MapId && !bot->IsBeingTeleported())
                    bot->TeleportTo(0, HomePoint.GetPositionX(), HomePoint.GetPositionY(), HomePoint.GetPositionZ(),
                        0.f);
            }
        if (player && player->GetGroup() && player->GetGroup()->GetGUID() == partyGroup)
            player->GetGroup()->Disband();
        if (!player)
        {
            Release();
            return;
        }
        player->AttackStop();
        player->RemoveCharmAuras();
        player->RemoveAurasDueToSpell(S::EnslaveBuff);
        if (!player->IsAlive())
        {
            player->ResurrectPlayer(1.0f);
            player->SpawnCorpseBones();
        }
        player->CombatStop(true);
        if (player->GetMapId() == L::MapId && !player->IsBeingTeleported())
            player->TeleportTo(0, HomePoint.GetPositionX(), HomePoint.GetPositionY(), HomePoint.GetPositionZ(), 0.f);
        Phase("home");
    }

    // Home on map 0, then unbound from map 643 so the next run enters a fresh instance.
    void Home()
    {
        Player* player = Human();
        bool const home = player && !player->IsBeingTeleported() && player->GetMapId() == 0;
        if (!home && player && phaseMs < HomeMs)
            return;
        if (player && !home)
            failure += failure.empty() ? "home_unfinished" : "; home_unfinished";
        // M4: a GM until here, on map 0 after the fight (or once the far teleport had its time), before the logout
        // saves him.
        if (player && player->IsGameMaster())
            player->SetGameMaster(false);
        if (player && home &&
            sInstanceSaveMgr->PlayerGetBoundInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL))
            sInstanceSaveMgr->PlayerUnbindInstance(player->GetGUID(), L::MapId, DUNGEON_DIFFICULTY_NORMAL, true,
                player);
        Release();
    }

    void Release()
    {
        cleanup = Dojo::EndHumanFixture(start.token);
        if (!cleanup)
            failure += failure.empty() ? "human_cleanup_failed" : "; human_cleanup_failed";
        Phase("logout");
    }

    // Each tick, whoever of the four is online goes home to map 0, is unbound from map 643 there and logged out, a
    // login still in flight at an abort included (S6's P::PartyLogoutState). Then, if the fixture had his mgr, him
    // logged in again to prove it went with his logout.
    void Logout()
    {
        bool online = false;
        for (ObjectGuid guid : party)
        {
            Player* bot = ObjectAccessor::FindConnectedPlayer(guid);
            if (!bot)
                continue;
            online = true;
            bool const bound =
                sInstanceSaveMgr->PlayerGetBoundInstance(guid, L::MapId, DUNGEON_DIFFICULTY_NORMAL) != nullptr;
            switch (P::PartyStepOf(bot->IsInWorld(), bot->IsBeingTeleported(), bot->GetMapId() == 0, bound))
            {
                case P::PartyStep::Skip:
                    break;
                case P::PartyStep::Home:
                    bot->TeleportTo(0, HomePoint.GetPositionX(), HomePoint.GetPositionY(), HomePoint.GetPositionZ(),
                                    0.f);
                    break;
                case P::PartyStep::UnbindAndLogout:
                    sInstanceSaveMgr->PlayerUnbindInstance(guid, L::MapId, DUNGEON_DIFFICULTY_NORMAL, true, bot);
                    [[fallthrough]];
                case P::PartyStep::Logout:
                    Dojo::LogoutRaidFixture(guid);
                    break;
            }
        }
        switch (P::PartyLogoutState(online, elapsed, phaseMs))
        {
            case P::PartyLogout::Wait:
                return;
            case P::PartyLogout::Failed:
                Finish("party_cleanup_failed");
                return;
            case P::PartyLogout::Done:
                break;
        }
        if (!mgrAdded || !cleanup) { Finish({}); return; }
        if (std::string why = Dojo::BeginHumanFixture(start.token); !why.empty()) { Finish(why); return; }
        Phase("relogin");
    }

    void Relogin()
    {
        Player* player = Human();
        if (!player)
        {
            std::string const why = Dojo::HumanFixtureError(start.token);
            if (why.empty() && phaseMs < ReloginMs)
                return;
            Dojo::EndHumanFixture(start.token);
            Finish(why.empty() ? "relogin_timeout" : why);
            return;
        }
        bool const gone = GET_PLAYERBOT_MGR(player) == nullptr;
        bool const gm = player->IsGameMaster();  // M3: saved with him if the run lost him while he was one
        facts["fixture_playerbot_mgr_gone"] = gone;
        facts["fixture_gm_after"] = gm;
        bool const ended = Dojo::EndHumanFixture(start.token);
        Finish(!gone ? "fixture_playerbot_mgr_left" : gm ? "fixture_gm_left" : ended ? "" : "human_cleanup_failed");
    }

    void Finish(std::string_view why)
    {
        if (!why.empty())
        {
            failure += failure.empty() ? std::string(why) : "; " + std::string(why);
            cleanup = false;
        }
        active = false;
        Phase(cleanup ? "done" : "cleanup_failed");
    }

    bool CleaningUp() const
    {
        return state == "cleanup" || state == "home" || state == "logout" || state == "relogin";
    }

    json Status() const
    {
        return { { "kind", "dojo-tottdiag" }, { "format", 1 }, { "case", S::CaseName(start.kind) },
            { "token", start.token }, { "state", state }, { "failure", failure }, { "notes", notes },
            { "lines", json::array() }, { "facts", facts }, { "elapsed_ms", elapsed }, { "cleanup", cleanup } };
    }
};
Trial trial;

class Commands : public CommandScript
{
public:
    Commands() : CommandScript("DojoTottDiagCommands") { }
    ChatCommandTable GetCommands() const override
    {
        static ChatCommandTable commands{ { "start", Start, SEC_CONSOLE, Console::Yes },
            { "status", Status, SEC_CONSOLE, Console::Yes }, { "abort", Abort, SEC_CONSOLE, Console::Yes } };
        static ChatCommandTable dojo{ { "tottdiag", commands } };
        return { { "dojo", dojo } };
    }
    static bool Start(ChatHandler* h, Tail args)
    {
        h->SendSysMessage("dojo tottdiag: " + trial.Start(std::string(args)));
        return true;
    }
    static bool Status(ChatHandler* h)
    {
        h->SendSysMessage("dojo-tottdiag " + trial.Status().dump());
        return true;
    }
    static bool Abort(ChatHandler* h)
    {
        if (trial.active && !trial.CleaningUp())
            trial.Fail("aborted");
        h->SendSysMessage("dojo tottdiag: cleanup requested");
        return true;
    }
};

class EnslavedDamage : public UnitScript
{
public:
    EnslavedDamage() : UnitScript("DojoTottDiagDamage", true, { UNITHOOK_ON_DAMAGE }) { }
    void OnDamage(Unit* attacker, Unit* victim, uint32& damage) override { trial.OnDamage(attacker, victim, damage); }
};

class Ticks : public WorldScript
{
public:
    Ticks() : WorldScript("DojoTottDiagTicks", { WORLDHOOK_ON_UPDATE }) { }
    void OnUpdate(uint32 diff) override { trial.Update(diff); }
};
}  // namespace

void AddSC_dojo_tott_diag()
{
    new Commands();
    new EnslavedDamage();
    new Ticks();
}
#else
void AddSC_dojo_tott_diag() { }
#endif
#else
void AddSC_dojo_tott_diag() { }
#endif
