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
//                  Playerbots.log. A freed member is left alone for 15 s, no hold healing it, and then gets a line:
//                  alive or not, its lowest health, and what the party did to it. Ends at his death or reset, three
//                  closed Enslave windows, or 120 s; the last two wait for a freed member's 15 s.
// Then everyone goes home to map 0 unbound from map 643, the fixture stops being a GM there, the four log out, and
// the fixture logs in once more to prove his PlayerbotMgr went with his logout and his GM flag with the fight.
//
// Naz'jar's case (`start nazjar`; .superpowers nazjar-capture-design.md, corrected before any data) puts the same four
// 25 yd from her spawn along its facing, outside her aggro at level 80, and records her fight with no hold:
//   nz_pull        forced on the tank after 3 s and 3 world ticks unless she engaged first (the pull line says which,
//                  with the nearest living bot's distance, na with none); when she is first seen engaged, every bot's
//                  health and power set full, once;
//   watch_nz       every tick, first the events (the spell hooks' lines: her raises, Shock Blast's with every cancel
//                  and each kick paired with its kicker; a cast whose bar emptied with no hook; her adds by guid, each
//                  death or despawn with its own wave; her shield's lines from what the aura hooks left, each down line
//                  with the core's removal mode and the adds alive after this tick's; then the party's deaths), then
//                  the end, then every 200 ms the sampler: her line, one per member, one per living add of hers, one
//                  per bot. Ends at the wipe, her kill (her boss state DONE), her reset (her evade despawns her) or
//                  420 s. The hooks are inert outside this watch's instance.
// The ruled re-run (`start nazjar <token> held`) holds the party whole, as Ghur'sha's case does, until her second
// shield ends. Each case opens with its own line before its roster, so the cases of one boot share Playerbots.log.

#include "DojoHuman.h"
#include "DojoRaid.h"
#include "DojoRuntime.h"
#include "DojoTott.h"
#include "DojoTottNazjar.h"
#include "DojoTottR8.h"
#include "DojoTottStim.h"
#include "TOTTTriggers.h"
#include "ThroneOfTheTides.h"
#include "AccountMgr.h"
#include "AiObjectContext.h"
#include "AllSpellScript.h"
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
#include "Spell.h"
#include "SpellAuras.h"
#include "SpellHistory.h"
#include "SpellInfo.h"
#include "TemporarySummon.h"
#include "UnitScript.h"
#include "WorldScript.h"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <array>
#include <list>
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
// The capture, cleanup aside: logins, entry, the pull and 120 s of watch, or 135 s when a freed member is still being
// read at its end.
constexpr uint32 TrialMs = 300000;
constexpr uint32 NazjarTrialMs = 600000;  // Naz'jar's case, cleanup aside: logins, entry, the pull and 420 s of watch
constexpr float NazjarYards = 25.0f;      // the four from her spawn along its facing: her aggro at 80 is about 22 yd
constexpr float AddYards = 60.0f;         // her room, where her adds come through the windows
constexpr uint32 EnterMs = 30000;       // the far teleport into map 643
constexpr uint32 PartyMs = 30000;       // the four logged in, and later teleported in
constexpr uint32 ForceAfterMs = 3000;   // a pull nobody answered by proximity is forced on the tank
constexpr uint32 EngageWaitMs = 10000;  // Erunak in his fight after the pull
// Naz'jar's waits count world ticks too: one long tick (a teleport or a grid load) is never a pull nobody answered.
// After a long tick her dungeon's next full update can come on the 4th world tick (MapMgr's 4-step cycle, creatures
// at its step 2), so the forced pull waits 5, one spare: she has had a full update in which to engage by herself.
constexpr uint32 ForceAfterTicks = 5;
constexpr uint32 EngageWaitTicks = 10;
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

// Naz'jar's spawns in map 643, read once the same way.
std::vector<SpawnRef> const& NazjarSpawns()
{
    static std::vector<SpawnRef> const spawns = [] {
        std::vector<SpawnRef> found;
        for (auto const& [spawnId, data] : sObjectMgr->GetAllCreatureData())
            if (data.mapid == L::MapId && data.id == L::BOSS_LADY_NAZJAR)
                found.emplace_back(spawnId, &data);
        return found;
    }();
    return spawns;
}

// Why the world cannot hold the case: map 643's instance script, its entrance and the case's boss's one spawn.
std::string DataRefusal(S::Case kind)
{
    InstanceTemplate const* instance = sObjectMgr->GetInstanceTemplate(L::MapId);
    if (!instance || !instance->ScriptId || sObjectMgr->GetScriptName(instance->ScriptId) != L::ScriptName ||
        !ScriptRegistry<InstanceMapScript>::GetScriptById(instance->ScriptId))
        return "tott_script_unresolved";
    AreaTriggerTeleport const* entrance = sObjectMgr->GetAreaTriggerTeleport(EntranceTrigger);
    if (!entrance || entrance->target_mapId != L::MapId)
        return "tott_entrance_missing";
    if (kind == S::Case::Nazjar ? NazjarSpawns().size() != 1 : ErunakSpawns().size() != 1)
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

// Naz'jar in this instance, her grid loaded first if it is not there yet.
Creature* NazjarIn(Map* map)
{
    SpawnRef const& spawn = NazjarSpawns().front();
    if (Creature* c = Spawned(map, spawn.first))
        return c;
    map->LoadGrid(spawn.second->posX, spawn.second->posY);
    return Spawned(map, spawn.first);
}

// Her fight: her AI's engagement holds through each shield (passive, at the centre) and ends at her evade.
bool NazjarInFight(Creature* nazjar)
{
    return nazjar && nazjar->IsAlive() && !nazjar->IsInEvadeMode() && nazjar->IsEngaged();
}

// Her kill: her boss state DONE (BossAI::_JustDied). Her evade sets it back to NOT_STARTED.
bool NazjarDone(Map* map)
{
    InstanceMap* instance = map ? map->ToInstanceMap() : nullptr;
    InstanceScript* script = instance ? instance->GetInstanceScript() : nullptr;
    return script && script->GetBossState(L::DATA_LADY_NAZJAR) == DONE;
}

// Her adds, living or not (a corpse stays 4 s): the Honor Guard and Tempest Witches she summoned.
std::vector<Creature*> HerAdds(Creature* nazjar)
{
    std::vector<Creature*> out;
    for (uint32 entry : { uint32(L::NPC_NAZJAR_HONOR_GUARD), uint32(L::NPC_NAZJAR_TEMPEST_WITCH) })
    {
        std::list<Creature*> found;
        nazjar->GetCreatureListWithEntryInGrid(found, entry, AddYards);
        for (Creature* c : found)
            if (TempSummon const* summon = c->ToTempSummon(); summon && summon->GetSummonerGUID() == nazjar->GetGUID())
                out.push_back(c);
    }
    return out;
}

// The core's AuraRemoveMode, by the name the shield_down line carries.
char const* ModeName(AuraRemoveMode mode)
{
    switch (mode)
    {
        case AURA_REMOVE_NONE: return "none";
        case AURA_REMOVE_BY_DEFAULT: return "default";
        case AURA_REMOVE_BY_CANCEL: return "cancel";
        case AURA_REMOVE_BY_ENEMY_SPELL: return "enemy_spell";
        case AURA_REMOVE_BY_EXPIRE: return "expire";
        case AURA_REMOVE_BY_DEATH: return "death";
    }
    return "none";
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
    uint32 elapsed = 0, phaseMs = 0, phaseTicks = 0, instance = 0;
    bool active = false, cleanup = false, entered = false, forced = false, mgrAdded = false, partyRefused = false;
    std::vector<ObjectGuid> party;
    ObjectGuid partyGroup;
    uint32 releasedAt = 0;
    std::optional<uint64> lastSampleMs;
    uint32 samples = 0;
    S::Windows windows;
    S::EnslaveClock clock;
    S::Tally tally;
    S::AfterWatch after;    // each freed member's 15 s
    std::mutex tallyMutex;  // both: the damage hook runs in map updates, kept whole if they ever run on worker threads
    // Naz'jar's case: her shields, her adds and the party's deaths, read each tick, and what her hooks leave for it.
    struct ShieldEvent
    {
        uint64 ms;
        bool applied;
        AuraRemoveMode mode;
    };
    uint32 pulledAt = 0;
    S::ShieldClock shields;
    S::AddWatch adds;
    S::Deaths deaths;
    std::vector<ShieldEvent> nzShield;
    std::vector<std::string> nzLines;
    S::KickPairing kicks;
    uint32 nzRaises = 0;              // her shield casts begun: the wave each summons
    std::optional<uint64> shockOpen;  // her Shock Blast begun and not yet done, cut or failed: its victim
    std::mutex nzMutex;  // her hooks run in map updates; kept whole if they ever run on worker threads
    double nazjarHp = 100.0;  // her health when last seen, for the party's deaths once she is gone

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
    void Phase(std::string const& next) { state = next; phaseMs = 0; phaseTicks = 0; entered = false; }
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
        if (std::string why = DataRefusal(parsed.start->kind); !why.empty())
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
            after = S::AfterWatch();
        }
        pulledAt = 0;
        shields = S::ShieldClock();
        adds = S::AddWatch();
        deaths = S::Deaths();
        nazjarHp = 100.0;
        {
            std::lock_guard<std::mutex> lock(nzMutex);
            nzShield.clear();
            nzLines.clear();
            kicks = S::KickPairing();
            nzRaises = 0;
            shockOpen.reset();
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
        ++phaseTicks;
        if (state == "cleanup") { Cleanup(); return; }
        if (state == "home") { Home(); return; }
        if (state == "logout") { Logout(); return; }
        if (state == "relogin") { Relogin(); return; }
        if (elapsed > (start.kind == S::Case::Nazjar ? NazjarTrialMs : TrialMs)) { Fail("tott_deadline"); return; }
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
        else if (state == "nz_pull") PullNazjar(map);
        else if (state == "watch_nz") WatchNazjar(map);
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
        LOG_INFO("playerbots", "{}", S::CaseLine(start.kind, start.held));
        bool const nazjarCase = start.kind == S::Case::Nazjar;
        Creature* boss = nazjarCase ? NazjarIn(player->GetMap()) : ErunakIn(player->GetMap());
        if (!boss || !boss->IsAlive()) { Fail(nazjarCase ? "nazjar_missing" : "erunak_missing"); return; }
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
        boss->GetNearPoint(player, x, y, z, player->GetCombatReach(), nazjarCase ? NazjarYards : PartyYards,
            boss->GetOrientation());
        player->NearTeleportTo(x, y, z, boss->GetAngle(x, y) + Pi);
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
        if (in) { Phase(start.kind == S::Case::Nazjar ? "nz_pull" : "pull"); return; }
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
        After(map, since);
        Hold(map);
        if (!lastSampleMs || since >= *lastSampleMs + S::SampleMs)
        {
            Sample(map);
            lastSampleMs = since;
        }
        bool afterOpen = false;
        {
            std::lock_guard<std::mutex> lock(tallyMutex);
            afterOpen = after.Open();
        }
        Creature* ghursha = GhurshaIn(map);
        S::Ending const ending = S::EndOf(ghursha && !ghursha->IsAlive(), InFight(ghursha), windows.Closed(), since,
            afterOpen);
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
    // freed the member in the map update that just ran, so its health now is the health that freed it. Its 15 s start.
    void Released(Map* map, uint64 since)
    {
        Player* held = nullptr;
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* bot = Member(i); bot && bot->GetMap() == map && bot->HasAura(T::Id::Enslave))
                held = bot;
        std::optional<S::EnslaveClock::Ended> const ended = clock.Tick(RawOf(held), since);
        if (ended)
            WriteRelease(*ended, since, false);
        std::lock_guard<std::mutex> lock(tallyMutex);
        if (ended)
            after.Freed(ended->enslaved, since);
        if (held)
            if (std::optional<S::Aftermath> const again = after.Held(RawOf(held), since))
                LOG_INFO("playerbots", "{}", S::AfterLine(*again));
    }

    // Each freed member's reading, from the tick of its release: its line once it is dead or its 15 s are over.
    void After(Map* map, uint64 since)
    {
        std::lock_guard<std::mutex> lock(tallyMutex);
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || bot->GetMap() != map)
                continue;
            if (std::optional<S::Aftermath> const read =
                    after.See(RawOf(bot), since, bot->IsAlive(), bot->GetHealthPct()))
                LOG_INFO("playerbots", "{}", S::AfterLine(*read));
        }
    }

    // At the capture's end, a member still held: its window was cut short, never a full one. So is the reading of one
    // freed less than 15 s ago.
    void Cut(uint64 since)
    {
        if (std::optional<S::EnslaveClock::Ended> const ended = clock.Cut(since))
            WriteRelease(*ended, since, true);
        std::lock_guard<std::mutex> lock(tallyMutex);
        for (S::Aftermath const& read : after.Cut(since))
            LOG_INFO("playerbots", "{}", S::AfterLine(read));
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

    // I3: the damage on the member Ghur'sha holds, by source, for its release line, and apart from it the damage on one
    // he let go, for its 15 s. Inert unless the capture watches, in its own instance, one of its party, under 76207 or
    // not (S::Counts); a pet's or totem's hit counts as its owner's.
    void OnDamage(Unit* attacker, Unit* victim, uint32 damage)
    {
        if (!active)
            return;
        Player* member = victim ? victim->ToPlayer() : nullptr;
        bool const sameInstance = member && member->GetMapId() == L::MapId && member->GetInstanceId() == instance;
        bool const watching = state == "watch";
        bool const ours = sameInstance && IsParty(member->GetGUID());
        bool const enslaved = sameInstance && member->HasAura(T::Id::Enslave);
        bool const held = S::Counts(watching, sameInstance, ours, enslaved);
        if (!held && !S::Counts(watching, sameInstance, ours, !enslaved))
            return;
        Player* owner = attacker ? attacker->GetCharmerOrOwnerPlayerOrPlayerItself() : nullptr;
        bool const fromParty = owner && owner != member && IsParty(owner->GetGUID());
        uint64 const by = fromParty ? RawOf(owner) : RawOf(attacker);
        char const role = fromParty ? S::RoleOf(PlayerbotAI::IsTank(owner), PlayerbotAI::IsHeal(owner)) : 'x';
        std::lock_guard<std::mutex> lock(tallyMutex);
        if (held)
            tally.Hit(by, role, damage, member->GetHealth(), member->GetMaxHealth());
        else
            after.Hit(RawOf(member), fromParty, damage, member->GetHealth(), member->GetMaxHealth());
    }

    // Every living member not under Enslave whole: its health written directly, so nothing casts, heals, makes threat
    // or a combat event. The member Ghur'sha holds is never touched, so the bots' damage on it is the reading; nor is
    // one he let go less than 15 s ago, or nobody could die of what the party still does to it.
    void Hold(Map* map)
    {
        std::lock_guard<std::mutex> lock(tallyMutex);
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || bot->GetMap() != map)
                continue;
            bool const enslaved = bot->HasAura(T::Id::Enslave) || bot->IsCharmed();
            if (S::HoldsWhole(bot->IsAlive(), enslaved, after.Watches(RawOf(bot))) &&
                bot->GetHealth() < bot->GetMaxHealth())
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

    // Naz'jar pulled: by a bot that walked into her reach, else forced on the tank after 3 s and 3 world ticks (given
    // up after 10 s and 10 ticks). When she is first seen engaged, every bot's health and power set full once, directly
    // (no spell, heal or threat), and the watch's clock starts. Only the ruled re-run holds.
    void PullNazjar(Map* map)
    {
        if (S::NazjarHolds(start.held, 0))
            Hold(map);
        Creature* nazjar = NazjarIn(map);
        Player* tank = Member(0);
        if (!nazjar || !nazjar->IsAlive()) { Fail("nazjar_missing"); return; }
        if (!tank) { Fail("tank_missing"); return; }
        if (!nazjar->IsEngaged())
        {
            if (!forced && phaseMs >= ForceAfterMs && phaseTicks >= ForceAfterTicks)
            {
                forced = true;
                facts["forced_nazjar_pull"] = true;
                if (nazjar->IsAIEnabled)
                    nazjar->AI()->AttackStart(tank);
            }
            if (phaseMs >= EngageWaitMs && phaseTicks >= EngageWaitTicks)
                Fail("nazjar_no_pull");
            return;
        }
        std::optional<float> nearest;
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || bot->GetMap() != map || !bot->IsAlive())
                continue;
            bot->SetHealth(bot->GetMaxHealth());
            bot->SetPower(bot->getPowerType(), bot->GetMaxPower(bot->getPowerType()));
            float const yards = bot->GetExactDist(nazjar);
            if (!nearest || yards < *nearest)
                nearest = yards;
        }
        pulledAt = elapsed;
        nazjarHp = double(nazjar->GetHealthPct());
        LOG_INFO("playerbots", "{}", S::PullLine(0, !forced,
            nearest ? std::optional<double>(*nearest) : std::optional<double>()));
        facts["pulled_early"] = !forced;
        Phase("watch_nz");
    }

    // Naz'jar's watch, every tick: the events first; then the end (the wipe; her kill, with her boss state DONE; her
    // reset, which her absence is: her evade despawns her, under dynamic respawn in the map update before this; or
    // 420 s from the pull); then the re-run's hold (only until her second shield ends) and every 200 ms the sampler. A
    // dead bot never releases mid-fight (its master, the fixture, is a real player in the same dungeon), so a member
    // gone is a native failure.
    void WatchNazjar(Map* map)
    {
        uint64 const since = NowMs();
        Creature* nazjar = NazjarIn(map);
        Events(map, nazjar, since);
        bool wiped = true;
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot) { Fail("party_member_lost"); return; }
            wiped = wiped && !bot->IsAlive();
        }
        S::Ending const ending = S::NazjarEndOf(NazjarDone(map), nazjar && NazjarInFight(nazjar), wiped, since);
        if (ending != S::Ending::None)
        {
            LOG_INFO("playerbots", "{}", S::EndLine(since, ending));
            facts["ending"] = S::EndingName(ending);
            facts["shields_up"] = shields.Raised();
            facts["shields_done"] = shields.Done();
            facts["shield_up_at_end"] = shields.Up();
            facts["samples"] = samples;
            facts["watch_ms"] = since;
            Phase("cleanup");
            return;
        }
        if (S::NazjarHolds(start.held, shields.Done()))
            Hold(map);
        if (!lastSampleMs || since >= *lastSampleMs + S::SampleMs)  // she fights: NazjarEndOf ends the case otherwise
        {
            SampleNazjar(map, nazjar, since);
            lastSampleMs = since;
        }
    }

    // The events, each tick before anything else. First what the spell hooks left, in their order (stamped a tick
    // before this tick's reads, so written first): a kick nobody named by now, her raises, Shock Blast's lines with
    // every cancel. Then a cast whose bar emptied with neither its cast nor its cancel hook (its check failed at
    // completion, Spell::_cast), her adds by guid (each death or despawn with its own wave: her raises when first
    // seen), her shield's lines from what the aura hooks left (the counts after this tick's adds), then the party's
    // deaths with her last seen health. She may be gone (her evade despawns her in the map update before this): every
    // read of her is guarded.
    void Events(Map* map, Creature* nazjar, uint64 since)
    {
        std::vector<ShieldEvent> shieldEvents;
        std::vector<std::string> lines;
        std::optional<uint64> open;
        uint32 raises = 0;
        {
            std::lock_guard<std::mutex> lock(nzMutex);
            if (std::optional<S::KickPairing::Kick> const unnamed = kicks.Flush(since))
                nzLines.push_back(S::ShockLine(S::Shock::Kicked, unnamed->ms, unnamed->by));
            shieldEvents.swap(nzShield);
            lines.swap(nzLines);
            open = shockOpen;
            raises = nzRaises;
        }
        for (std::string const& line : lines)
            LOG_INFO("playerbots", "{}", line);
        Spell const* bar = nazjar ? nazjar->GetCurrentSpell(CURRENT_GENERIC_SPELL) : nullptr;
        if (nazjar && open && !(bar && bar->GetSpellInfo()->Id == T::Id::ShockBlast))
        {
            LOG_INFO("playerbots", "{}", S::ShockLine(S::Shock::Failed, since, *open));
            std::lock_guard<std::mutex> lock(nzMutex);
            shockOpen.reset();
        }
        if (nazjar)
            nazjarHp = double(nazjar->GetHealthPct());
        std::vector<S::AddWatch::Seen> seen;
        for (uint64 add : adds.Living())
            if (Creature const* c = map->GetCreature(ObjectGuid(add)))
                seen.push_back(S::AddWatch::Seen{ add, c->GetEntry(), c->IsAlive() });
        if (nazjar)
            for (Creature* add : HerAdds(nazjar))
                seen.push_back(S::AddWatch::Seen{ RawOf(add), add->GetEntry(), add->IsAlive() });
        for (S::AddWatch::Event const& e : adds.Tick(seen, raises))
        {
            if (e.change == S::AddWatch::Change::Despawned)
            {
                LOG_INFO("playerbots", "{}", S::AddDespawnedLine(since, e.add, e.entry, e.wave));
                continue;
            }
            std::optional<uint64_t> const up = shields.UpMs(e.wave);
            LOG_INFO("playerbots", "{}", S::AddDiedLine(since, e.add, e.entry, e.wave,
                up && since >= *up ? since - *up : 0));
        }
        for (ShieldEvent const& e : shieldEvents)
        {
            if (e.applied)
            {
                if (std::optional<uint32> const shield = shields.Applied(e.ms))
                    LOG_INFO("playerbots", "{}", S::ShieldUpLine(e.ms, *shield));
            }
            else if (std::optional<S::ShieldClock::Drop> const drop = shields.Removed(e.ms))
                LOG_INFO("playerbots", "{}", S::ShieldDownLine(e.ms, drop->shield, adds.Alive(),
                    adds.AliveIn(drop->shield), drop->heldMs, ModeName(e.mode)));
        }
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* bot = Member(i); bot && deaths.Tick(RawOf(bot), bot->IsAlive()))
                LOG_INFO("playerbots", "{}", S::DeathLine(since, RawOf(bot), nazjarHp));
    }

    // Her line (her cast bar: her generic slot, else her channel, the shield's), one per member, one per add of hers
    // still alive (on: the living members whose victim it is) and one per bot (#728's, with TottEngaged on her),
    // through the playerbots logger in order with the engine's trace. Every value is a read.
    void SampleNazjar(Map* map, Creature* nazjar, uint64 ms)
    {
        Spell const* casting = nazjar->GetCurrentSpell(CURRENT_GENERIC_SPELL);
        if (!casting)
            casting = nazjar->GetCurrentSpell(CURRENT_CHANNELED_SPELL);
        LOG_INFO("playerbots", "{}", S::BossLine({ ms, double(nazjar->GetHealthPct()),
            nazjar->HasAura(T::Id::WaterspoutShield), casting ? casting->GetSpellInfo()->Id : 0u }));
        ++samples;
        std::vector<std::pair<Player*, Unit*>> bots;  // each bot in her map, with its "current target"
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* bot = Member(i);
            if (!bot || bot->GetMap() != map)
                continue;
            Unit* current = GET_PLAYERBOT_AI(bot)->GetAiObjectContext()->GetValue<Unit*>("current target")->Get();
            bots.emplace_back(bot, current);
            Powers const power = bot->getPowerType();
            LOG_INFO("playerbots", "{}", S::MemberLine({ ms, RawOf(bot),
                S::RoleOf(PlayerbotAI::IsTank(bot), PlayerbotAI::IsHeal(bot)), double(bot->GetHealthPct()),
                double(bot->GetPowerPct(power)), bot->IsAlive() }));
        }
        for (Creature* add : HerAdds(nazjar))
        {
            if (!add->IsAlive())
                continue;
            uint32 on = 0;
            for (std::pair<Player*, Unit*> const& entry : bots)
            {
                Player const* bot = entry.first;
                if (bot->IsAlive() && bot->GetVictim() == add)
                    ++on;
            }
            LOG_INFO("playerbots", "{}", S::AddLine({ ms, RawOf(add), add->GetEntry(), double(add->GetHealthPct()),
                RawOf(add->GetVictim()), on }));
        }
        for (auto const& [bot, current] : bots)
        {
            PlayerbotAI* ai = GET_PLAYERBOT_AI(bot);
            S::BotSample s{};
            s.ms = ms;
            s.bot = RawOf(bot);
            s.role = S::RoleOf(PlayerbotAI::IsTank(bot), PlayerbotAI::IsHeal(bot));
            s.alive = bot->IsAlive();
            s.engine = S::EngineOf(uint8(ai->GetState()));
            s.ctarget = RawOf(current);
            s.victim = RawOf(bot->GetVictim());
            s.forced = RawOf(TottForcedTarget(bot));
            s.engaged = TottEngaged(bot, T::Id::Nazjar) != nullptr;
            // R8's checks on the member Ghur'sha holds: no such member in her fight.
            s.hostile = s.range = s.los = s.sel = false;
            LOG_INFO("playerbots", "{}", S::BotLine(s));
        }
    }

    uint64 NowMs() const { return uint64(elapsed - pulledAt); }

    // Her hooks' gate: an active capture, in Naz'jar's case, while it watches her fight, then the unit in its own
    // instance. Every Naz'jar hook returns on it first.
    bool Hears(Unit const* unit) const
    {
        return S::Listens(active, start.kind == S::Case::Nazjar, state == "watch_nz") && unit &&
            unit->GetMapId() == L::MapId && unit->GetInstanceId() == instance;
    }

    // Her shield's aura applied (a refresh is not a new one: ShieldClock) or removed, with the core's removal mode.
    void OnShield(Unit* unit, uint32 spellId, bool applied, AuraRemoveMode mode)
    {
        if (spellId != T::Id::WaterspoutShield || !unit->IsCreature() || unit->GetEntry() != T::Id::Nazjar)
            return;
        std::lock_guard<std::mutex> lock(nzMutex);
        nzShield.push_back(ShieldEvent{ NowMs(), applied, mode });
    }

    // Her shield cast begun (the prepare hook comes at the end of Spell::prepare, so only for a cast that started): her
    // raise, where RaiseShield restarts her add counter, and the wave it summons. 75683 cannot be kicked (no silence
    // prevention), so every raise has its line.
    void OnRaise(Unit* caster, SpellInfo const* info)
    {
        if (!info || info->Id != T::Id::WaterspoutShield || !caster->IsCreature() ||
            caster->GetEntry() != T::Id::Nazjar)
            return;
        std::lock_guard<std::mutex> lock(nzMutex);
        nzLines.push_back(S::ShieldRaiseLine(NowMs(), ++nzRaises));
    }

    // Her Shock Blast begun, in her cast bar: its victim, as the spell targets it.
    void OnShockPrepare(Spell* spell, Unit* caster, SpellInfo const* info)
    {
        if (!spell || !info || info->Id != T::Id::ShockBlast || !caster->IsCreature() ||
            caster->GetEntry() != T::Id::Nazjar)
            return;
        uint64 const victim = spell->m_targets.GetUnitTargetGUID().GetRawValue();
        std::lock_guard<std::mutex> lock(nzMutex);
        shockOpen = victim;
        nzLines.push_back(S::ShockLine(S::Shock::Cast, NowMs(), victim));
    }

    // Her Shock Blast done (its victim); or a party member's interrupt, or its pet's, landed on her: the kicker, paired
    // with the cast it cut in the same tick (an instant kick's cast hook comes after her cast's cancel).
    void OnShockCast(Spell* spell, Unit* caster, SpellInfo const* info)
    {
        if (!spell || !info)
            return;
        if (caster->IsCreature() && caster->GetEntry() == T::Id::Nazjar)
        {
            if (info->Id == T::Id::ShockBlast)
            {
                uint64 const victim = spell->m_targets.GetUnitTargetGUID().GetRawValue();
                std::lock_guard<std::mutex> lock(nzMutex);
                shockOpen.reset();
                nzLines.push_back(S::ShockLine(S::Shock::Done, NowMs(), victim));
            }
            return;
        }
        Player* owner = caster->GetCharmerOrOwnerPlayerOrPlayerItself();
        if (!owner || !IsParty(owner->GetGUID()) || !info->HasEffect(SPELL_EFFECT_INTERRUPT_CAST))
            return;
        bool landed = false;
        for (TargetInfo const& target : *spell->GetUniqueTargetInfo())
            if (target.missCondition == SPELL_MISS_NONE && target.targetGUID.IsCreature() &&
                target.targetGUID.GetEntry() == T::Id::Nazjar)
                landed = true;
        if (!landed)
            return;
        std::lock_guard<std::mutex> lock(nzMutex);
        if (std::optional<S::KickPairing::Kick> const kick = kicks.Interrupter(RawOf(owner), NowMs()))
            nzLines.push_back(S::ShockLine(S::Shock::Kicked, kick->ms, kick->by));
    }

    // Her Shock Blast cancelled (Spell::cancel, every way but a check failing at completion): each cancel has its line,
    // kick=1 when its own school is locked, a kick (an interrupt locks the school before it cancels the cast,
    // Spell::EffectInterruptCast), never her own shield's interruption, an evade or a death. A lock outlasts its kick,
    // so the locked schools are read one at a time and only the cancelled cast's own count (S::CutByKick).
    void OnShockCancel(Unit* caster, SpellInfo const* info)
    {
        if (!info || info->Id != T::Id::ShockBlast || !caster->IsCreature() || caster->GetEntry() != T::Id::Nazjar)
            return;
        uint32 locked = 0;
        for (uint32 school = SPELL_SCHOOL_NORMAL; school < MAX_SPELL_SCHOOL; ++school)
            if (caster->GetSpellHistory()->IsSchoolLocked(SpellSchoolMask(1u << school)))
                locked |= 1u << school;
        bool const kick = S::CutByKick(locked, info->GetSchoolMask());
        std::lock_guard<std::mutex> lock(nzMutex);
        shockOpen.reset();
        nzLines.push_back(S::ShockCutLine(NowMs(), kick));
        if (!kick)
            return;
        if (std::optional<S::KickPairing::Kick> const named = kicks.Cancelled(NowMs()))
            nzLines.push_back(S::ShockLine(S::Shock::Kicked, named->ms, named->by));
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
            { "held", start.held }, { "token", start.token }, { "state", state }, { "failure", failure },
            { "notes", notes }, { "lines", json::array() }, { "facts", facts }, { "elapsed_ms", elapsed },
            { "cleanup", cleanup } };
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

// Naz'jar's case's spell hooks: her shield cast begun (her raise), Shock Blast begun, done or cancelled, and a party
// member's interrupt landing on her. Each returns at once unless the capture's open Naz'jar watch holds the caster's
// instance (Trial::Hears). CALL_ENABLED_HOOKS runs only the hooks listed here.
class NazjarSpells : public AllSpellScript
{
public:
    NazjarSpells() : AllSpellScript("DojoTottDiagNazjarSpells", { ALLSPELLHOOK_ON_PREPARE, ALLSPELLHOOK_ON_CAST,
        ALLSPELLHOOK_ON_CAST_CANCEL }) { }
    void OnSpellPrepare(Spell* spell, Unit* caster, SpellInfo const* info) override
    {
        if (!trial.Hears(caster))
            return;
        trial.OnRaise(caster, info);
        trial.OnShockPrepare(spell, caster, info);
    }
    void OnSpellCast(Spell* spell, Unit* caster, SpellInfo const* info, bool /*skipCheck*/) override
    {
        if (!trial.Hears(caster))
            return;
        trial.OnShockCast(spell, caster, info);
    }
    void OnSpellCastCancel(Spell* /*spell*/, Unit* caster, SpellInfo const* info, bool /*bySelf*/) override
    {
        if (!trial.Hears(caster))
            return;
        trial.OnShockCancel(caster, info);
    }
};

// Her shield's aura hooks, inert the same way: the apply hook names a shield, the remove hook ends it with its mode.
class NazjarShield : public UnitScript
{
public:
    NazjarShield()
        : UnitScript("DojoTottDiagNazjarShield", true, { UNITHOOK_ON_AURA_APPLY, UNITHOOK_ON_AURA_REMOVE }) { }
    void OnAuraApply(Unit* unit, Aura* aura) override
    {
        if (!trial.Hears(unit))
            return;
        if (aura)
            trial.OnShield(unit, aura->GetId(), true, AURA_REMOVE_NONE);
    }
    void OnAuraRemove(Unit* unit, AuraApplication* application, AuraRemoveMode mode) override
    {
        if (!trial.Hears(unit))
            return;
        if (application && application->GetBase())
            trial.OnShield(unit, application->GetBase()->GetId(), false, mode);
    }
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
    new NazjarSpells();
    new NazjarShield();
    new Ticks();
}
#else
void AddSC_dojo_tott_diag() { }
#endif
#else
void AddSC_dojo_tott_diag() { }
#endif
