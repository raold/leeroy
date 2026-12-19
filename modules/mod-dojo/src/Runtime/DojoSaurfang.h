// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_DOJO_SAURFANG_H
#define MOD_DOJO_SAURFANG_H

#include "Creature.h"
#include "Event.h"
#include "GameObject.h"
#include "InstanceScript.h"
#include "Map.h"
#include "ObjectAccessor.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "Playerbots.h"
#include "RandomPlayerbotMgr.h"
#include "SpellMgr.h"
#include "Guild/OfflineRaidJob.h"
#include "Ai/Dungeon/DungeonClear/Util/DcRun.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <vector>

// The ICC Saurfang intro gate (dc patch 0010). Setup kills Lord Marrowgar and
// Lady Deathwhisper without player credit, sets the Gunship Battle DONE the way
// a saved instance holds it (no ship victory, armory or encounter credit) and
// places the raid on Deathbringer's Rise at the stock teleporter's point. Then
// ordinary strategies and the real driver resume. From then on the fixture only
// observes: the captain's gossip, the boss's immunity and combat, the door and
// the leader's position. The control latches the candidate's intro refused (or
// runs a candidate without dc 0010), so the ordinary door hold must end it.
struct DojoSaurfang
{
    static constexpr uint32 IccMap = 631, Marrowgar = 0, Deathwhisper = 1, Gunship = 2, Saurfang = 3;
    static constexpr uint32 CaptainData = 13, BossData = 3;  // ICC GetGuidData ids (icecrown_citadel.h).
    static constexpr uint32 MarrowgarEntry = 36612, DeathwhisperEntry = 36855, BossEntry = 37813, DoorEntry = 201825;
    static constexpr uint32 RiseSpell = 70858;                // Deathbringer's Rise teleport; EFFECT_1 is the point.
    static constexpr float RiseX = -549.073f, RiseY = 2211.29f, RiseZ = 539.223f, RiseO = 0.523333f;
    static constexpr uint32 EngageBoundMs = 300000;           // From measurement start: walk, click, ~46 s intro, pull.
    static constexpr float HoldBoundYards = 10.f;             // The leader's drift while the intro holds him.

    std::string state = "none";
    bool control = false, candidateIntro = false, latched = false, captainRestored = false;
    bool captainReady = false, clicked = false, introDone = false, engaged = false;
    bool engagedDuringIntro = false, doorOpened = false;
    uint32 setupMs = 0, measuredMs = 0, samples = 0, maxGap = 0, setupMask = 0;
    uint32 clickMs = 0, introDoneMs = 0, engageMs = 0, holdSamples = 0;
    float holdMaxDisplacement = 0.f, clickX = 0.f, clickY = 0.f, clickZ = 0.f;
    float destX = RiseX, destY = RiseY, destZ = RiseZ;
    uint32 instanceId = 0;
    std::vector<uint32> setupDeaths;
    ObjectGuid captainGuid, bossGuid;
    std::array<bool, 10> held{};
    std::array<std::array<std::array<bool, 3>, 2>, 10> strategies{};

    // dc 0010 adds the per-run intro record; an older candidate has none.
    template <class Run> static bool HasIntro(Run& run)
    {
        if constexpr (requires { run.iccIntro.refused; }) { (void)run; return true; }
        else { (void)run; return false; }
    }
    template <class Run> static bool LatchRefused(Run& run)
    {
        if constexpr (requires { run.iccIntro.refused; }) { run.iccIntro.refused = true; return true; }
        else { (void)run; return false; }
    }

    static Creature* Resolve(Player* leader, InstanceScript* instance, uint32 data)
    {
        return ObjectAccessor::GetCreature(*leader, instance->GetGuidData(data));
    }

    bool Release(std::array<Player*, 10> const& actors)
    {
        for (std::size_t i = 0; i < actors.size(); ++i)
            if (held[i])
            {
                bool restored = actors[i] != nullptr;
                if (actors[i])
                    for (std::size_t s = 0; s < 2; ++s)
                    {
                        auto* ai = GET_PLAYERBOT_AI(actors[i]);
                        auto const engine = s ? BOT_STATE_NON_COMBAT : BOT_STATE_COMBAT;
                        std::array<char const*, 3> const names{"stay", "passive", "follow"};
                        for (std::size_t f = 0; f < names.size(); ++f)
                        {
                            bool const want = strategies[i][s][f];
                            ai->ChangeStrategy(std::string(want ? "+" : "-") + names[f], engine);
                            restored = restored && ai->HasStrategy(names[f], engine) == want;
                        }
                    }
                held[i] = !restored;
            }
        return std::none_of(held.begin(), held.end(), [](bool value) { return value; });
    }

    // Kills the two earlier bosses without player credit. Setting DONE alone
    // would leave them alive, and a later grid load resets a living boss's AI,
    // which sets its state back to NOT_STARTED.
    bool PrepareDeaths(Map* map, std::string& error)
    {
        struct Spawn { uint32 entry; float x, y; };
        static constexpr std::array<Spawn, 2> spawns{{{MarrowgarEntry, -401.37f, 2211.14f},
            {DeathwhisperEntry, -634.691f, 2211.39f}}};
        std::array<Creature*, 2> bosses{};
        for (auto const& spawn : spawns) map->LoadGrid(spawn.x, spawn.y);
        for (std::size_t i = 0; i < spawns.size(); ++i)
        {
            for (auto const& [spawnId, creature] : map->GetCreatureBySpawnIdStore())
                if (creature && creature->GetEntry() == spawns[i].entry)
                {
                    if (bosses[i]) { error = "saurfang_intro_duplicate_prerequisite"; return false; }
                    bosses[i] = creature;
                }
            if (!bosses[i] || !bosses[i]->IsAlive()) { error = "saurfang_intro_prerequisite_not_fresh"; return false; }
        }
        for (auto* boss : bosses)
        {
            Unit::Kill(boss, boss, false); // Setup, without player kill or loot credit.
            if (boss->IsAlive()) { error = "saurfang_intro_prerequisite_survived"; return false; }
            setupDeaths.push_back(boss->GetEntry());
        }
        return true;
    }

    void Tick(std::array<Player*, 10> const& actors, nlohmann::json const& native,
        std::string const& token, std::string& error, uint32 diff)
    {
        if (state == "none" || !error.empty()) { if (!error.empty()) Release(actors); return; }
        if (!native.value("active", false) || native.value("stage", "") == "tearing_down") { Release(actors); return; }
        if (native.value("stage", "") != "running") return;
        auto* leader = actors[0];
        auto* instance = leader ? leader->GetInstanceScript() : nullptr;
        if (!leader || leader->GetMapId() != IccMap || !instance) return;
        auto* ai = GET_PLAYERBOT_AI(leader);
        if (state == "ready")
        {
            measuredMs += diff; ++samples; maxGap = std::max(maxGap, diff);
            for (uint32 slot : {Marrowgar, Deathwhisper, Gunship})
                if (instance->GetBossState(slot) != DONE) { error = "saurfang_intro_prerequisite_reactivated"; return; }
            auto* captain = leader->GetMap()->GetCreature(captainGuid);
            auto* boss = leader->GetMap()->GetCreature(bossGuid);
            if (!captain || !boss) { error = "saurfang_intro_actor_lost"; return; }
            bool const immune = boss->IsImmuneToPC();
            bool const gossip = captain->HasNpcFlag(UNIT_NPC_FLAG_GOSSIP);
            if (!clicked && !gossip)
            {
                clicked = true; clickMs = measuredMs;
                clickX = leader->GetPositionX(); clickY = leader->GetPositionY(); clickZ = leader->GetPositionZ();
            }
            if (clicked && !introDone)
            {
                if (immune)
                {
                    ++holdSamples;
                    holdMaxDisplacement = std::max(holdMaxDisplacement, std::sqrt(
                        (leader->GetPositionX() - clickX) * (leader->GetPositionX() - clickX)
                        + (leader->GetPositionY() - clickY) * (leader->GetPositionY() - clickY)
                        + (leader->GetPositionZ() - clickZ) * (leader->GetPositionZ() - clickZ)));
                    if (auto* door = leader->FindNearestGameObject(DoorEntry, 200.f); door && door->GetGoState() == GO_STATE_ACTIVE)
                        doorOpened = true;
                }
                else { introDone = true; introDoneMs = measuredMs; }
            }
            if (immune && (boss->IsInCombat() || instance->GetBossState(Saurfang) == IN_PROGRESS))
                engagedDuringIntro = true;
            if (!engaged && !immune && boss->IsAlive() && boss->IsInCombat() && instance->GetBossState(Saurfang) == IN_PROGRESS)
            { engaged = true; engageMs = measuredMs; }
            if (!control && !engaged && measuredMs > EngageBoundMs) error = "saurfang_intro_engage_timeout";
            if (control && (clicked || engaged)) error = "saurfang_intro_control_not_refused";
            return;
        }
        setupMs += diff;
        if (setupMs > 15000) { error = "saurfang_intro_setup_timeout"; Release(actors); return; }
        for (auto* p : actors)
            if (!p || !p->IsAlive() || p->IsBeingTeleported() || p->GetMap() != leader->GetMap()
                || !Leeroy::Guild::OfflineRaidOwns(p->GetGUID().GetCounter())
                || !sRandomPlayerbotMgr.IsPinned(p->GetGUID().GetCounter())) return;
        for (auto* p : actors)
            if (p->IsInCombat()) { error = "saurfang_intro_setup_in_combat"; Release(actors); return; }
        auto* driver = ai->GetMaster();
        if (!driver) { error = "saurfang_intro_driver_missing"; Release(actors); return; }
        if (state == "pending")
        {
            candidateIntro = HasIntro(DcRun::Of(ai));
            if (!control && !candidateIntro) { error = "saurfang_intro_candidate_missing"; return; }
            if (native.value("stage_ms", 0u) > 2000 || instance->GetCompletedEncounterMask() || instance->IsEncounterInProgress())
            { error = "saurfang_intro_not_fresh"; return; }
            for (uint32 slot = 0; slot < instance->GetEncounterCount(); ++slot)
                if (instance->GetBossState(slot) == DONE || instance->GetBossState(slot) == IN_PROGRESS)
                { error = "saurfang_intro_already_started"; return; }
            ai->DoSpecificAction("dc off", Event("dc", "", driver), true);
            if (DcRun::Of(ai).enabled) { error = "saurfang_intro_driver_not_stopped"; return; }
            for (std::size_t i = 0; i < actors.size(); ++i)
            {
                auto* memberAI = GET_PLAYERBOT_AI(actors[i]);
                for (std::size_t s = 0; s < 2; ++s)
                {
                    auto const engine = s ? BOT_STATE_NON_COMBAT : BOT_STATE_COMBAT;
                    std::array<char const*, 3> const names{"stay", "passive", "follow"};
                    for (std::size_t f = 0; f < names.size(); ++f)
                        strategies[i][s][f] = memberAI->HasStrategy(names[f], engine);
                    memberAI->ChangeStrategy("+stay,+passive,-follow", engine);
                }
                held[i] = true;
                actors[i]->StopMoving();
            }
            if (!PrepareDeaths(leader->GetMap(), error)) { Release(actors); return; }
            // The base setter, as a saved instance loads it: no ship victory, armory or encounter credit.
            instance->InstanceScript::SetBossState(Gunship, DONE);
            for (uint32 slot : {Marrowgar, Deathwhisper, Gunship})
                if (instance->GetBossState(slot) != DONE) { error = "saurfang_intro_prerequisite_refused"; Release(actors); return; }
            setupMask = instance->GetCompletedEncounterMask();
            if (setupMask != 0) { error = "saurfang_intro_awarded_setup_credit"; Release(actors); return; }
            if (!Leeroy::Guild::DojoPrimeIccStates(token)) { error = "saurfang_intro_prerequisites_refused"; Release(actors); return; }
            SpellTargetPosition const* rise = sSpellMgr->GetSpellTargetPosition(RiseSpell, EFFECT_1);
            bool const stock = rise && rise->target_mapId == IccMap;
            destX = stock ? rise->target_X : RiseX; destY = stock ? rise->target_Y : RiseY;
            destZ = stock ? rise->target_Z : RiseZ;
            float const o = stock ? rise->target_Orientation : RiseO;
            leader->GetMap()->LoadGrid(destX, destY);
            for (std::size_t i = 0; i < actors.size(); ++i)
            {
                actors[i]->GetMotionMaster()->Clear();
                actors[i]->NearTeleportTo(destX + float(i % 3), destY + float(i / 3) - 1.f, destZ, o);
            }
            state = "arriving"; setupMs = 0;
            return;
        }
        if (setupMs < 1000) return;
        for (auto* p : actors)
            if (std::abs(p->GetPositionZ() - destZ) > 8.f || std::hypot(p->GetPositionX() - destX, p->GetPositionY() - destY) > 20.f) return;
        auto* captain = Resolve(leader, instance, CaptainData);
        if (captain && captain->IsAlive() && !captain->IsVisible() && !captainRestored)
        {
            // A captain created before the setup is still hidden: replay the
            // script's saved-instance entry recovery, as a raid zoning in would.
            instance->OnPlayerEnter(leader);
            captainRestored = true;
            return;
        }
        auto* boss = Resolve(leader, instance, BossData);
        if (!captain || !captain->IsAlive() || !captain->IsVisible() || !captain->HasNpcFlag(UNIT_NPC_FLAG_GOSSIP))
        { error = "saurfang_intro_captain_not_ready"; Release(actors); return; }
        if (!boss || boss->GetEntry() != BossEntry || !boss->IsAlive() || !boss->IsImmuneToPC() || boss->IsInCombat()
            || instance->GetBossState(Saurfang) == IN_PROGRESS || instance->GetBossState(Saurfang) == DONE)
        { error = "saurfang_intro_boss_not_ready"; Release(actors); return; }
        captainGuid = captain->GetGUID(); bossGuid = boss->GetGUID(); captainReady = true;
        instanceId = leader->GetInstanceId();
        if (!Release(actors)) { error = "saurfang_intro_strategies_not_restored"; return; }
        ai->DoSpecificAction("dc on", Event("dc", "", driver), true);
        if (!DcRun::Of(ai).enabled) { error = "saurfang_intro_driver_not_resumed"; return; }
        // The negative control: the candidate's own refused latch, never a changed rule or timer.
        if (control && candidateIntro) latched = LatchRefused(DcRun::Of(ai));
        state = "ready"; setupMs = 0;
    }

    nlohmann::json Snapshot() const
    {
        return {{"state", state}, {"control", control}, {"candidate_intro", candidateIntro},
            {"latched_refused", latched}, {"setup_ms", setupMs}, {"measured_ms", measuredMs},
            {"samples", samples}, {"max_gap_ms", maxGap}, {"setup_bosses", {Marrowgar, Deathwhisper, Gunship}},
            {"setup_boss_deaths", setupDeaths}, {"setup_completed_mask", setupMask},
            {"setup_location", "deathbringers_rise"}, {"setup_captain_restored", captainRestored},
            {"captain_ready", captainReady}, {"clicked", clicked}, {"click_ms", clickMs},
            {"intro_done", introDone}, {"intro_done_ms", introDoneMs}, {"door_opened", doorOpened},
            {"hold_samples", holdSamples}, {"hold_max_displacement", holdMaxDisplacement},
            {"engaged_during_intro", engagedDuringIntro}, {"engaged", engaged}, {"engage_ms", engageMs},
            {"engage_bound_ms", EngageBoundMs}, {"hold_bound_yards", HoldBoundYards}, {"instance", instanceId},
            {"strategies_restored", std::none_of(held.begin(), held.end(), [](bool value) { return value; })}};
    }
};
#endif
