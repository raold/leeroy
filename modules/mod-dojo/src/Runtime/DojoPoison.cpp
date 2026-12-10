// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoPoison.h"
#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
#include "DojoHuman.h"
#include "DojoRaid.h"
#include "DojoRuntime.h"
#include "Ai/Dungeon/DungeonClear/Util/DcRun.h"
#include "AccountMgr.h"
#include "CharacterCache.h"
#include "Chat.h"
#include "CommandScript.h"
#include "Corpse.h"
#include "Creature.h"
#include "Engine.h"
#include "Event.h"
#include "Group.h"
#include "GroupMgr.h"
#include "InstanceScript.h"
#include "Map.h"
#include "ObjectAccessor.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "AiObjectContext.h"
#include "PlayerScript.h"
#include "PlayerbotAIConfig.h"
#include "Spell.h"
#include "SpellInfo.h"
#include "UnitScript.h"
#include "WorldScript.h"
#include <algorithm>
#include <array>
#include <map>
#include <cmath>
#include <mutex>
#include <sstream>
#include <vector>

using nlohmann::json;
using namespace Acore::ChatCommands;
namespace
{
// The Naxxramas Construct Quarter's hall. The core's own lane table (instance_naxxramas.cpp, LivingPoisonDataList)
// summons Living Poison (16027) every 5 s at three points on the north wall, (3128.6,-3118.8), (3154.3,-3125.7) and
// (3175.4,-3134.9), and walks each south at 2.5 yards a second to (3130.3,-3156.5), (3144.8,-3158.4) and
// (3158.8,-3164.2), gone after about 15 s: the strip in front of Patchwerk's door that a clear walks through and
// parks in before it pulls him, the owner's live failure. The prerequisites before Patchwerk are set DONE, never
// earned, so the next boss is his. `cross` starts between the first two lane heads, so the clear walks the lanes' whole length;
// `rest` and `rez` start halfway down it, where the party parks.
constexpr float CrossX = 3141.f, CrossY = -3121.f, CrossZ = 293.4f;  // between the first two lane heads, 8+ yards from both
constexpr float DoorX = 3149.f, DoorY = -3142.f, DoorZ = 293.4f;
constexpr float LaneEndY = -3162.f;
constexpr std::array<char const*, 9> Names{"Dojotank", "Dojoguard", "Dojoheala", "Dojohealb", "Dojohealc",
    "Dojodpsa", "Dojodpsb", "Dojodpsd", "Dojodpse"};
// Case actions: the rest case wounds this member so Smart Rest latches the party where it stands; the rez case
// kills this one, so its body lies in the lane with the group's rezzers alive.
constexpr std::size_t Wounded = 5, Victim = 7;
constexpr uint32 LivingPoison = 16027;
constexpr uint32 ActionDelayMs = 1500, SetupDeadlineMs = 240000;

struct Death
{
    std::size_t slot;
    uint32 killer, atMs;
};
struct RezCast
{
    std::size_t caster, target;
    uint32 atMs;
    float slimeYards;
};

struct Trial
{
    std::recursive_mutex mutex;
    std::array<ObjectGuid, Names.size()> actors{};
    ObjectGuid group;
    std::string token, scenario, state = "idle", failure;
    uint32 elapsed = 0, phaseMs = 0, observeMs = 0, samples = 0, maxGap = 0, instance = 0;
    uint32 poisonHits = 0, exposure = 0, slimeSeen = 0, parkSamples = 0, inParkSamples = 0, crossMs = 0;
    uint64 poisonDamage = 0;
    float maxSpread = 0.f, parkX = 0.f, parkY = 0.f, minSlime = 1000.f;
    bool active = false, ready = false, cleanup = false, humanGone = false, acted = false, crossed = false;
    bool wasDead[Names.size()]{};
    std::array<uint32, Names.size()> hitsBySlot{}, raisedBySlot{};
    std::vector<Death> deaths;
    std::vector<RezCast> rezCasts;
    uint32 raised = 0, rezInLane = 0, raisedMs = 0, nextTrailMs = 0, wipedMs = 0, corridorCleared = 0;
    std::vector<std::array<float, 3>> trail;
    std::map<uint32, std::pair<uint32, uint64>> damageBy;  // attacker entry (0: not a creature) -> hits, damage

    Player* Actor(std::size_t i) const
    {
        auto* p = ObjectAccessor::FindConnectedPlayer(actors[i]);
        return p && p->IsInWorld() && !p->IsDuringRemoveFromWorld() && GET_PLAYERBOT_AI(p) ? p : nullptr;
    }
    int Slot(ObjectGuid guid) const
    {
        auto found = std::find(actors.begin(), actors.end(), guid);
        return found == actors.end() ? -1 : int(found - actors.begin());
    }
    void Phase(std::string const& next) { state = next; phaseMs = 0; }
    void Fail(std::string const& why) { if (failure.empty()) failure = why; Phase("cleanup"); }

    std::string Start(std::string const& id, std::string const& how)
    {
        std::lock_guard<std::recursive_mutex> lock(mutex);
        if (active || state == "cleanup_failed") return "fixture_busy";
        if (Dojo::State().plan.state != Dojo::RuntimeState::Armed || Dojo::State().manifest) return "fixture_not_armed";
        if (id.empty() || id.size() > 64 || id.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789-") != std::string::npos)
            return "invalid_token";
        if (how != "cross" && how != "rest" && how != "rez") return "invalid_case";
        uint32 const account = AccountMgr::GetId("RNDBOTDOJO");
        for (std::size_t i = 0; i < actors.size(); ++i)
        {
            actors[i] = sCharacterCache->GetCharacterGuidByName(Names[i]);
            if (!account || !actors[i] || sCharacterCache->GetCharacterAccountIdByGuid(actors[i]) != account)
                return "fixture_account_mismatch";
            if (ObjectAccessor::FindConnectedPlayer(actors[i])) return "fixture_already_online";
        }
        auto why = Dojo::BeginHumanFixture(id);
        if (!why.empty()) return why;
        token = id; scenario = how; failure.clear(); group.Clear();
        elapsed = phaseMs = observeMs = samples = maxGap = instance = 0;
        poisonHits = exposure = slimeSeen = parkSamples = inParkSamples = crossMs = raised = rezInLane = raisedMs = 0;
        poisonDamage = 0; corridorCleared = 0; damageBy.clear(); nextTrailMs = wipedMs = 0; trail.clear(); maxSpread = parkX = parkY = 0.f; minSlime = 1000.f;
        ready = cleanup = humanGone = acted = crossed = false;
        std::fill(std::begin(wasDead), std::end(wasDead), false);
        hitsBySlot = {}; raisedBySlot = {}; deaths.clear(); rezCasts.clear();
        active = true;
        for (auto guid : actors) Dojo::LoginRaidFixture(guid);
        Phase("login");
        return "started";
    }

    bool Arrived(Player* human) const
    {
        if (!human || human->IsBeingTeleported() || human->GetMapId() != 533) return false;
        for (std::size_t i = 0; i < actors.size(); ++i)
        {
            auto* p = Actor(i);
            if (!p || p->IsBeingTeleported() || p->GetMap() != human->GetMap()) return false;
        }
        return true;
    }

    // What mod-leeroy gives a bot it fills a raid with (OfflineRaidJob's ApplyRaidHabits).
    static void RaidHabits(Player* p)
    {
        PlayerbotAI* ai = GET_PLAYERBOT_AI(p);
        ai->ResetStrategies();
        ai->ChangeStrategy("-follow", BOT_STATE_NON_COMBAT);
        ai->ChangeStrategy("-follow", BOT_STATE_COMBAT);
        if (!PlayerbotAI::IsTank(p, true) && !PlayerbotAI::IsHeal(p, true))
        {
            ai->ChangeStrategy("+wait for attack", BOT_STATE_COMBAT);
            ai->GetAiObjectContext()->GetValue<uint8>("wait for attack time")->Set(4);
        }
        if (sPlayerbotAIConfig.AutoAvoidAoe) ai->ChangeStrategy("+avoid aoe", BOT_STATE_COMBAT);
        // The live install runs Playerbots.BotCheats = "food,taxi,raid"; the isolated config keeps stock rules, so the
        // fixture gives its bots the two cheats that matter here: a bot never waits on a drink, and a taunt holds.
        ai->SetCheat(BotCheatMask(uint32(BotCheatMask::raid) | uint32(BotCheatMask::food)));
    }

    // The same message party chat sends: every member hears it, the elected tank leads.
    void DungeonClear(Player* human, bool on)
    {
        for (std::size_t i = 0; i < actors.size(); ++i)
            if (auto* p = Actor(i))
                GET_PLAYERBOT_AI(p)->DoSpecificAction(on ? "dc on" : "dc off", Event("dc", "", human), true);
    }

    Player* Leader() const
    {
        for (std::size_t i = 0; i < actors.size(); ++i)
            if (auto* p = Actor(i); p && DcRun::Of(GET_PLAYERBOT_AI(p)).enabled) return p;
        return nullptr;
    }

    void WorldUpdate(uint32 diff)
    {
        std::lock_guard<std::recursive_mutex> lock(mutex);
        if (!active) return;
        elapsed += diff; phaseMs += diff;
        if (state != "cleanup" && state != "logout" && elapsed > SetupDeadlineMs + 330000) Fail("poison_fixture_deadline");
        auto* human = Dojo::HumanFixture(token);
        if (state == "login")
        {
            auto why = Dojo::HumanFixtureError(token);
            if (!why.empty()) { Fail(why); return; }
            if (!human) return;
            for (std::size_t i = 0; i < actors.size(); ++i) if (!Actor(i)) return;
            if (human->GetGroup() || human->GetLevel() != 80 || !human->IsAlive()) { Fail("unclean_human_fixture"); return; }
            for (std::size_t i = 0; i < actors.size(); ++i)
                if (Actor(i)->GetGroup() || Actor(i)->GetLevel() != 80 || !Actor(i)->IsAlive())
                { Fail("unclean_poison_fixture"); return; }
            auto* party = new Group();
            if (!party->Create(human)) { delete party; Fail("fixture_group_creation"); return; }
            sGroupMgr->AddGroup(party); party->ConvertToRaid(); group = party->GetGUID();
            party->SetRaidDifficulty(RAID_DIFFICULTY_10MAN_NORMAL);
            human->SetRaidDifficulty(RAID_DIFFICULTY_10MAN_NORMAL);
            for (std::size_t i = 0; i < actors.size(); ++i)
            {
                auto* p = Actor(i);
                if (!party->AddMember(p)) { Fail("fixture_group_join"); return; }
                GET_PLAYERBOT_AI(p)->SetMaster(human);
                RaidHabits(p);
                p->SetRaidDifficulty(RAID_DIFFICULTY_10MAN_NORMAL);
                p->SetFullHealth();
                if (p->getPowerType() == POWER_MANA) p->SetPower(POWER_MANA, p->GetMaxPower(POWER_MANA));
            }
            // The raid's main tank is the leader the clear elects, as the offline job designates it.
            party->SetGroupMemberFlag(actors[0], true, MEMBER_FLAG_MAINTANK);
            float const startX = scenario == "cross" ? CrossX : DoorX, startY = scenario == "cross" ? CrossY : DoorY;
            float const startZ = scenario == "cross" ? CrossZ : DoorZ;
            parkX = startX; parkY = startY;
            for (std::size_t i = 0; i < actors.size(); ++i)
                if (!Actor(i)->TeleportTo(533, startX + float(i % 3) * 2.5f, startY - float(i / 3) * 2.5f, startZ, 0.f))
                { Fail("fixture_teleport_refused"); return; }
            // The owner stands with his party, as he does live; he is a real player, so he is made unkillable here
            // and never counted: the finding is about his bots.
            human->SetMaxHealth(1000000); human->SetFullHealth();
            if (!human->TeleportTo(533, startX - 3.f, startY, startZ, 0.f)) { Fail("human_teleport_refused"); return; }
            Phase("arrive");
        }
        else if (state == "arrive")
        {
            if (!Arrived(human)) { if (phaseMs > 60000) Fail("poison_arrival_timeout"); return; }
            auto* instanceScript = human->GetInstanceScript();
            if (!instanceScript || instanceScript->GetEncounterCount() != 15) { Fail("naxx_instance_missing"); return; }
            // Setup, never earned kills: Patchwerk and every encounter before the Construct Quarter's second half are
            // DONE, so the clear's next boss is past the hall.
            for (uint32 boss : {3u, 4u, 5u, 6u, 7u, 8u, 9u, 10u}) instanceScript->SetBossState(boss, DONE);
            // The clear reads the completed-encounter mask, in DBC order: Anub'Rekhan..Razuvious and Gothik.
            instanceScript->SetCompletedEncountersMask(0xff, false);
            ClearCorridor(human->GetMap());
            instance = human->GetInstanceId();
            for (std::size_t i = 0; i < actors.size(); ++i)
            {
                auto* p = Actor(i);
                if (p->GetInstanceId() != instance) { Fail("fixture_instance_mismatch"); return; }
            }
            if (phaseMs < 3000) return;  // let the grid, the hall's slimes and the members' own AI settle
            // A bot that fell a few yards in or buffed itself below Smart Rest's triggers would latch the party at once.
            for (std::size_t i = 0; i < actors.size(); ++i)
                if (auto* p = Actor(i))
                {
                    p->SetFullHealth();
                    if (p->getPowerType() == POWER_MANA) p->SetPower(POWER_MANA, p->GetMaxPower(POWER_MANA));
                }
            DungeonClear(human, true);
            Phase("primed");
        }
        else if (state == "primed")
        {
            if (!Leader()) { if (phaseMs > 5000) Fail("dungeon_clear_leader_missing"); return; }
            if (phaseMs < ActionDelayMs) return;
            // The case's stimulus comes after dc is leading, as it does when a member is hurt or dies on the road.
            if (scenario == "rest")
            {
                // Four members hurt and every caster dry, so Smart Rest holds the party in the lane for minutes.
                for (std::size_t i : {Wounded, std::size_t(1), std::size_t(3), std::size_t(6)})
                    if (auto* p = Actor(i)) p->SetHealth(std::max<uint32>(1, p->GetMaxHealth() * 3 / 10));
                for (std::size_t i = 0; i < actors.size(); ++i)
                    if (auto* p = Actor(i); p && p->getPowerType() == POWER_MANA) p->SetPower(POWER_MANA, p->GetMaxPower(POWER_MANA) / 20);
            }
            else if (scenario == "rez")
            {
                auto* p = Actor(Victim);
                if (p) { wasDead[Victim] = false; p->KillPlayer(); }
            }
            ready = true; acted = true; observeMs = 0;
            Phase("observe");
        }
        else if (state == "observe") { FollowOwner(human); Observe(human, diff); }
        else if (state == "cleanup")
        {
            if (human) DungeonClear(human, false);
            for (std::size_t i = 0; i < actors.size(); ++i)
                if (auto* p = Actor(i))
                {
                    p->CombatStop(true);
                    GET_PLAYERBOT_AI(p)->SetMaster(nullptr);
                    GET_PLAYERBOT_AI(p)->ChangeStrategy("+passive,+stay", BOT_STATE_NON_COMBAT);
                    if (Group* g = p->GetGroup()) g->Disband();
                    if (!p->IsAlive()) { p->ResurrectPlayer(1.f); p->SpawnCorpseBones(); }
                    p->TeleportTo(0, -8949.95f, -132.493f, 83.5312f, 0.f);
                }
            if (human)
            {
                human->CombatStop(true);
                if (!human->IsAlive()) { human->ResurrectPlayer(1.f); human->SpawnCorpseBones(); }
                human->TeleportTo(0, -8949.95f, -132.493f, 83.5312f, 0.f);
            }
            Phase("logout");
        }
        else if (state == "logout")
        {
            bool online = false;
            for (std::size_t i = 0; i < actors.size(); ++i)
                if (ObjectAccessor::FindConnectedPlayer(actors[i]))
                {
                    online = true;
                    auto* p = Actor(i);
                    if (p && !p->IsBeingTeleported() && p->GetMapId() == 0) Dojo::LogoutRaidFixture(actors[i]);
                }
            if (!humanGone && human && !human->IsBeingTeleported() && human->GetMapId() == 0)
                humanGone = Dojo::EndHumanFixture(token);
            if (!online && humanGone) { cleanup = true; active = false; Phase("done"); }
            else if (phaseMs >= 90000) { failure += "; fixture_cleanup_failed"; active = false; Phase("cleanup_failed"); }
        }
    }

    // The corridor from the south end to Patchwerk's door is what a live clear has already fought through when it
    // reaches the door; the party stands in it unarmed by nothing else here. Setup deaths, never credit.
    void ClearCorridor(Map* map)
    {
        for (float x = 3090.f; x <= 3220.f; x += 40.f)
            for (float y = -3320.f; y <= -3080.f; y += 40.f) map->LoadGrid(x, y);
        for (auto const& [spawnId, creature] : map->GetCreatureBySpawnIdStore())
            if (creature && creature->IsAlive() && creature->GetEntry() != LivingPoison && creature->GetEntry() != 16028
                && !creature->IsPet() && !creature->IsTotem() && !creature->IsTrigger()
                && !creature->HasUnitFlag(UNIT_FLAG_NOT_SELECTABLE)  // the hall's spawner of the slimes is one && creature->GetPositionX() >= 3085.f && creature->GetPositionX() <= 3225.f
                && creature->GetPositionY() >= -3330.f && creature->GetPositionY() <= -3080.f && creature->IsHostileToPlayers())
            {
                Unit::Kill(creature, creature, false);
                ++corridorCleared;
            }
    }

    // The owner walks with his party; the fixture's player has no client, so he is set down beside the leader.
    void FollowOwner(Player* human)
    {
        auto* leader = Leader();
        if (!human || !leader || human->IsBeingTeleported() || leader->IsBeingTeleported()) return;
        if (human->GetExactDist2d(leader) > 30.f)
            human->NearTeleportTo(leader->GetPositionX() - 2.f, leader->GetPositionY(), leader->GetPositionZ(), 0.f);
    }

    void Observe(Player* human, uint32 diff)
    {
        // A map change recalculates his health; the real player in this fixture is never what is measured.
        if (human && human->IsAlive() && human->GetMaxHealth() < 1000000) { human->SetMaxHealth(1000000); human->SetFullHealth(); }
        if (!human || !human->IsAlive()) { Fail("owner_lost"); return; }
        observeMs += diff; ++samples; maxGap = std::max(maxGap, diff);
        std::vector<Player*> living;
        for (std::size_t i = 0; i < actors.size(); ++i)
        {
            auto* p = Actor(i);
            if (!p) { Fail("fixture_disconnected"); return; }
            bool const dead = !p->IsAlive();
            if (wasDead[i] && !dead) { ++raised; ++raisedBySlot[i]; raisedMs = observeMs; }
            wasDead[i] = dead;
            if (!dead) living.push_back(p);
            if (p->GetMapId() != 533 || p->GetInstanceId() != instance) { if (!dead) { Fail("fixture_left_instance"); return; } }
            if (!dead && p->FindNearestCreature(LivingPoison, 5.f)) ++exposure;
            if (!dead) if (Creature* seen = p->FindNearestCreature(LivingPoison, 70.f))
            {
                ++slimeSeen;
                minSlime = std::min(minSlime, p->GetExactDist2d(seen));
            }
        }
        if (living.empty() && !wipedMs) wipedMs = observeMs;
        if (wipedMs && observeMs >= wipedMs + 20000) { Phase("cleanup"); return; }
        auto* leader = Leader();
        if (leader)
        {
            for (Player* p : living) maxSpread = std::max(maxSpread, p->GetExactDist2d(leader));
            if (!crossed && leader->GetPositionY() <= LaneEndY && leader->GetPositionX() > 3100.f) { crossed = true; crossMs = observeMs; }
            if (observeMs >= nextTrailMs && trail.size() < 160)
            {
                nextTrailMs = observeMs + 5000;
                trail.push_back({float(observeMs), leader->GetPositionX(), leader->GetPositionY()});
            }
        }
        for (Player* p : living)
        {
            ++parkSamples;
            if (std::hypot(p->GetPositionX() - parkX, p->GetPositionY() - parkY) <= 12.f) ++inParkSamples;
        }
        // Each case ends on its own evidence, then on a deadline.
        if (scenario == "cross" && (crossed ? observeMs >= crossMs + 20000 : observeMs >= 300000)) Phase("cleanup");
        else if (scenario == "rest" && observeMs >= 120000) Phase("cleanup");
        else if (scenario == "rez" && (observeMs >= 200000 || (raised && observeMs > raisedMs + 8000
                && std::none_of(wasDead, wasDead + Names.size(), [](bool d) { return d; })))) Phase("cleanup");
    }

    json Status()
    {
        std::lock_guard<std::recursive_mutex> lock(mutex);
        json bodies = json::array(), killed = json::array(), rez = json::array();
        for (std::size_t i = 0; i < actors.size(); ++i)
            if (auto* p = ObjectAccessor::FindConnectedPlayer(actors[i]))
            {
                bodies.push_back({{"slot", i}, {"name", Names[i]}, {"map", p->GetMapId()}, {"instance", p->GetInstanceId()},
                    {"alive", p->IsAlive()}, {"x", p->GetPositionX()}, {"y", p->GetPositionY()}, {"z", p->GetPositionZ()},
                    {"health_pct", p->GetHealthPct()}, {"mana_pct", p->getPowerType() == POWER_MANA ? p->GetPowerPct(POWER_MANA) : -1.f},
                    {"combat", p->IsInCombat()},
                    {"poison_hits", hitsBySlot[i]}, {"raised", raisedBySlot[i]}});
                if (PlayerbotAI* ai = GET_PLAYERBOT_AI(p); ai && p->IsInWorld())
                {
                    json& row = bodies.back();
                    row["dc_enabled"] = DcRun::Of(ai).enabled;
                    row["stall"] = ai->GetAiObjectContext()->GetValue<std::string&>(DcKey::StallReason)->Get();
                    row["phase"] = ai->GetAiObjectContext()->GetValue<std::string&>(DcKey::Phase)->Get();
                    row["last_action"] = ai->GetCurrentEngine() ? std::string(ai->GetCurrentEngine()->GetLastAction()).substr(0, 80) : std::string();
                    row["moving"] = p->isMoving();
                    row["master"] = ai->GetMaster() ? ai->GetMaster()->GetName() : std::string("-");
                }
            }
        for (auto const& d : deaths)
            killed.push_back({{"slot", d.slot}, {"killer_entry", d.killer}, {"at_ms", d.atMs},
                {"by_living_poison", d.killer == LivingPoison}});
        for (auto const& c : rezCasts)
            rez.push_back({{"caster", c.caster}, {"target", c.target}, {"at_ms", c.atMs}, {"slime_yards", c.slimeYards}});
        json damageJson = json::array();
        for (auto const& [entry, hit] : damageBy) damageJson.push_back({{"entry", entry}, {"hits", hit.first}, {"damage", hit.second}});
        return {{"kind", "dojo-poison-observation"}, {"format", 1}, {"token", token}, {"state", state},
            {"case", scenario}, {"failure", failure}, {"ready", ready}, {"cleanup", cleanup}, {"acted", acted},
            {"elapsed_ms", elapsed}, {"observe_ms", observeMs}, {"samples", samples}, {"max_gap_ms", maxGap},
            {"instance", instance}, {"poison_hit_events", poisonHits}, {"poison_damage", poisonDamage},
            {"exposure_samples", exposure}, {"slime_seen_samples", slimeSeen}, {"min_slime_yards", minSlime},
            {"crossed", crossed}, {"cross_ms", crossMs}, {"corridor_cleared", corridorCleared}, {"trail", trail}, {"damage_by_entry", damageJson}, {"wiped_ms", wipedMs}, {"max_spread", maxSpread},
            {"park", {parkX, parkY}}, {"park_samples", parkSamples}, {"in_park_samples", inParkSamples},
            {"raised", raised}, {"rez_casts_in_lane", rezInLane}, {"rez_casts", rez}, {"deaths", killed},
            {"bodies", bodies}};
    }
};
Trial trial;
class Commands : public CommandScript
{
public:
    Commands() : CommandScript("DojoPoisonCommands") { }
    ChatCommandTable GetCommands() const override
    {
        static ChatCommandTable commands{{"start", Start, SEC_CONSOLE, Console::Yes},
            {"status", Status, SEC_CONSOLE, Console::Yes}, {"abort", Abort, SEC_CONSOLE, Console::Yes}};
        static ChatCommandTable dojo{{"poison", commands}};
        return {{"dojo", dojo}};
    }
    static bool Start(ChatHandler* h, Tail args)
    {
        std::istringstream in{std::string(args)};
        std::string token, how, extra; in >> token >> how >> extra;
        if (!extra.empty()) h->SendSysMessage("dojo poison: expected token cross|rest|rez");
        else h->SendSysMessage("dojo poison: " + trial.Start(token, how));
        return true;
    }
    static bool Status(ChatHandler* h) { h->SendSysMessage("dojo-poison " + trial.Status().dump()); return true; }
    static bool Abort(ChatHandler* h)
    {
        std::lock_guard<std::recursive_mutex> lock(trial.mutex);
        if (trial.active) trial.Fail("aborted");
        h->SendSysMessage("dojo poison: cleanup requested");
        return true;
    }
};
class Ticks : public WorldScript
{
public:
    Ticks() : WorldScript("DojoPoisonTicks", {WORLDHOOK_ON_UPDATE}) { }
    void OnUpdate(uint32 diff) override { trial.WorldUpdate(diff); }
};
class Effects : public UnitScript
{
public:
    Effects() : UnitScript("DojoPoisonEffects", true, {UNITHOOK_ON_DAMAGE, UNITHOOK_ON_UNIT_DEATH}) { }
    void OnDamage(Unit* attacker, Unit* victim, uint32& damage) override
    {
        std::lock_guard<std::recursive_mutex> lock(trial.mutex);
        if (trial.state != "observe" || !attacker || !victim || !damage) return;
        int const slot = trial.Slot(victim->GetGUID());
        if (slot < 0) return;
        auto& other = trial.damageBy[attacker->IsCreature() ? attacker->GetEntry() : 0u];
        ++other.first; other.second += damage;
        if (!attacker->IsCreature() || attacker->GetEntry() != LivingPoison) return;
        ++trial.poisonHits; trial.poisonDamage += damage; ++trial.hitsBySlot[slot];
    }
    void OnUnitDeath(Unit* unit, Unit* killer) override
    {
        std::lock_guard<std::recursive_mutex> lock(trial.mutex);
        if (trial.state != "observe" || !unit) return;
        int const slot = trial.Slot(unit->GetGUID());
        if (slot < 0) return;
        trial.deaths.push_back({std::size_t(slot), killer && killer->IsCreature() ? killer->GetEntry() : 0u, trial.observeMs});
    }
};
class Casts : public PlayerScript
{
public:
    Casts() : PlayerScript("DojoPoisonCasts", {PLAYERHOOK_ON_SPELL_CAST}) { }
    void OnPlayerSpellCast(Player* player, Spell* spell, bool) override
    {
        std::lock_guard<std::recursive_mutex> lock(trial.mutex);
        if (trial.state != "observe" || !player || !spell || !(spell->GetSpellInfo()->HasEffect(SPELL_EFFECT_RESURRECT) || spell->GetSpellInfo()->HasEffect(SPELL_EFFECT_RESURRECT_NEW))) return;
        int const caster = trial.Slot(player->GetGUID());
        if (caster < 0) return;
        ObjectGuid targetGuid;
        if (Unit* unit = spell->m_targets.GetUnitTarget()) targetGuid = unit->GetGUID();
        else if (Corpse* corpse = spell->m_targets.GetCorpseTarget()) targetGuid = corpse->GetOwnerGUID();
        int const target = trial.Slot(targetGuid);
        if (target < 0) return;
        float yards = 1000.f;
        if (Player* body = trial.Actor(std::size_t(target)))
            if (Creature* slime = body->FindNearestCreature(LivingPoison, 8.f)) yards = body->GetExactDist2d(slime);
        trial.rezCasts.push_back({std::size_t(caster), std::size_t(target), trial.observeMs, yards});
        if (yards <= 6.f) ++trial.rezInLane;
    }
};
}
void AddSC_dojo_poison() { new Commands(); new Ticks(); new Effects(); new Casts(); }
#else
void AddSC_dojo_poison() { }
#endif
#else
void AddSC_dojo_poison() { }
#endif
