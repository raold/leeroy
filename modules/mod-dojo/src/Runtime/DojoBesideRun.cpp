// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoBesideRun.h"
#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
// The running-world cases for a dead bot raised beside its owner (Lib/DojoBeside.h has them, beside.py judges them).
// Dojomaster, logged in by the core without a bot's AI, is the owner; four fixed bots are his group in a fresh normal
// copy of Blackrock Caverns. The case's deaths are the harness's own (Unit::Kill); every raise, release and walk after
// them is what the server does by itself. Two ways are teleports to the entrance's target, the one the world's area
// trigger makes: the wipe's way back in, and that of the living out of Rom'ogg's room. `done` is logged before the
// cleanup, whose own raises are no evidence.
#include "DojoBeside.h"
#include "DojoHuman.h"
#include "DojoRaid.h"
#include "DojoRuntime.h"
#include "AccountMgr.h"
#include "CharacterCache.h"
#include "Chat.h"
#include "CombatManager.h"
#include "CommandScript.h"
#include "Creature.h"
#include "CreatureAI.h"
#include "Group.h"
#include "GroupMgr.h"
#include "Guild.h"
#include "GuildMgr.h"
#include "InstanceSaveMgr.h"
#include "InstanceScript.h"
#include "LeeroyModule.h"
#include "Log.h"
#include "Map.h"
#include "ObjectAccessor.h"
#include "ObjectMgr.h"
#include "Opcodes.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "PlayerbotMgr.h"
#include "Playerbots.h"
#include "ScriptMgr.h"
#include "SpellHistory.h"
#include "WorldPacket.h"
#include "WorldScript.h"
#include "WorldSession.h"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <array>
#include <cmath>
#include <optional>
#include <string>
#include <vector>

using nlohmann::json;
using namespace Acore::ChatCommands;
namespace B = Dojo::Beside;

namespace
{
constexpr uint32 MapId = 645, Romogg = 39665;
constexpr uint32 Ankh = 17030, Reincarnation = 20608, ReincarnationCooldown = 21169, SpiritOfRedemption = 20711;
constexpr uint32 LoginMs = 120000, EnterMs = 60000, SettleMs = 10000, FightWaitMs = 30000, FightMs = 90000;
constexpr uint32 LeaveMs = 30000, ReleaseAfterMs = 5000, OutsideMs = 180000, HomeMs = 60000, LogoutMs = 60000;
constexpr uint32 WatchLimitMs = 1100000;  // from the deaths on, whatever the clock of the case says
constexpr float OtherMap = 9999.0f, PullYards = 20.0f, EntranceYards = 15.0f;
Position const HomePoint(-8833.0f, 626.0f, 94.0f, 0.0f);

struct Run
{
    std::array<ObjectGuid, B::PartySize> party{};
    ObjectGuid human, group, boss;
    std::optional<B::Watch> watch;
    B::Plan plan{};
    std::string token, state = "idle", failure;
    json notes = json::array();
    uint32 phaseMs = 0, deadMs = 0, maxGap = 0, instance = 0;
    bool active = false, cleanup = false, logged = false, struck = false, told = false, fighting = false;
    bool leaving = false, released = false, outside = false, back = false;

    // `end` tells a whole line from one whose last number was cut.
    void Line(std::string const& line) const { LOG_INFO("module.dojo", "{} end", line); }
    void Note(std::string const& note) { notes.push_back(note); }
    void Phase(std::string const& next) { state = next; phaseMs = 0; }
    void Close()
    {
        if (logged)
            Line("dojo_beside done token=" + token);
        logged = false;
    }
    void Fail(std::string const& why)
    {
        failure += (failure.empty() ? "" : "; ") + why;
        Close();
        Phase("cleanup");
    }

    Player* Human() const { return Dojo::HumanFixture(token); }
    Player* Member(std::size_t i) const
    {
        Player* p = ObjectAccessor::FindConnectedPlayer(party[i]);
        return p && p->IsInWorld() && GET_PLAYERBOT_AI(p) ? p : nullptr;
    }
    bool InCopy(Player const* p) const
    {
        return p && p->IsInWorld() && !p->IsBeingTeleported() && p->GetMapId() == MapId &&
               p->GetInstanceId() == instance;
    }
    static void Unbind(Player* p)
    {
        if (sInstanceSaveMgr->PlayerGetBoundInstance(p->GetGUID(), MapId, DUNGEON_DIFFICULTY_NORMAL))
            sInstanceSaveMgr->PlayerUnbindInstance(p->GetGUID(), MapId, DUNGEON_DIFFICULTY_NORMAL, true, p);
    }
    static bool ToEntrance(Player* p)
    {
        AreaTriggerTeleport const* entrance = sObjectMgr->GetMapEntranceTrigger(MapId);
        return entrance && p->TeleportTo(MapId, entrance->target_X, entrance->target_Y, entrance->target_Z,
                                         entrance->target_Orientation);
    }
    static bool ToHome(Player* p)
    {
        return p->TeleportTo(0, HomePoint.GetPositionX(), HomePoint.GetPositionY(), HomePoint.GetPositionZ(), 0.0f);
    }

    std::string Start(std::string const& args)
    {
        if (active || state == "cleanup_failed")
            return "fixture_busy";
        if (Dojo::State().plan.state != Dojo::RuntimeState::Armed || Dojo::State().manifest)
            return "fixture_not_armed";
        std::optional<B::Start> const start = B::ParseStart(args);
        if (!start)
            return "invalid_case_or_token";
        Guild* guild = sGuildMgr->GetGuildByName("Dojo Acceptance");
        human = sCharacterCache->GetCharacterGuidByName("Dojomaster");
        LeeroyModule& module = LeeroyModule::Instance();
        if (!guild || !human || guild->GetLeaderGUID() != human || !module.Enabled() ||
            module.GuildId() != guild->GetId() || module.HumanGuid() != human.GetCounter())
            return "fixture_guild_identity_mismatch";
        uint32 const account = AccountMgr::GetId("RNDBOTDOJO");
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            party[i] = sCharacterCache->GetCharacterGuidByName(start->plan->party[i]);
            if (!account || !party[i] || sCharacterCache->GetCharacterAccountIdByGuid(party[i]) != account)
                return "fixture_account_mismatch";
            if (Player* p = ObjectAccessor::FindConnectedPlayer(party[i]); p && p->GetGroup())
                return "fixture_group_busy";
        }
        if (std::string const why = Dojo::BeginHumanFixture(start->token); !why.empty())
            return why;
        plan = *start->plan;
        token = start->token;
        watch.emplace(plan);
        failure.clear();
        notes = json::array();
        group.Clear();
        boss.Clear();
        deadMs = maxGap = instance = 0;
        cleanup = struck = told = fighting = leaving = released = outside = back = false;
        active = logged = true;
        Line("dojo_beside start token=" + token + " case=" + plan.word);
        for (ObjectGuid guid : party)
            Dojo::LoginRaidFixture(guid);
        Phase("login");
        return "started";
    }

    void Login()
    {
        if (std::string const why = Dojo::HumanFixtureError(token); !why.empty()) { Fail(why); return; }
        Player* owner = Human();
        bool ready = owner && !owner->IsBeingTeleported();
        for (std::size_t i = 0; i < party.size(); ++i)
            ready = ready && Member(i) && !Member(i)->IsBeingTeleported();
        if (!ready)
        {
            if (phaseMs >= LoginMs)
                Fail("login_timeout");
            return;
        }
        std::array<Player*, B::PartySize + 1> const all{ owner, Member(0), Member(1), Member(2), Member(3) };
        for (Player* p : all)
        {
            if (p->GetGroup() || p->GetLevel() != 80 || !p->IsAlive() || p->GetMapId() == MapId)
            { Fail("unclean_fixture"); return; }
            Unbind(p);
        }
        owner->SetGameMaster(false);
        // Playerbots gives a manager only to a session with a socket; without one his packets reach no bot of his.
        PlayerbotsMgr::instance().AddPlayerbotData(owner, false);
        if (!GET_PLAYERBOT_MGR(owner) || GET_PLAYERBOT_AI(owner)) { Fail("fixture_playerbot_mgr_failed"); return; }
        Group* made = new Group();
        if (!made->Create(owner)) { delete made; Fail("fixture_group_creation"); return; }
        sGroupMgr->AddGroup(made);
        group = made->GetGUID();
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            if (!made->AddMember(Member(i))) { Fail("fixture_group_join"); return; }
            PlayerbotAI* ai = GET_PLAYERBOT_AI(Member(i));
            ai->SetMaster(owner);
            ai->ResetStrategies();
        }
        if (!ToEntrance(owner)) { Fail("entry_refused"); return; }
        Phase("enter");
    }

    void Enter()
    {
        Player* owner = Human();
        if (phaseMs >= EnterMs) { Fail("entry_timeout"); return; }
        if (!owner || owner->IsBeingTeleported() || owner->GetMapId() != MapId)
            return;
        if (!instance)
        {
            instance = owner->GetInstanceId();
            for (std::size_t i = 0; i < party.size(); ++i)
                if (!Member(i) || !ToEntrance(Member(i))) { Fail("party_entry_refused"); return; }
            return;
        }
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* p = Member(i);
            if (p && !p->IsBeingTeleported() && p->GetMapId() == MapId && p->GetInstanceId() != instance)
            { Fail("party_in_another_copy"); return; }
            if (!InCopy(p))
                return;
        }
        Phase("settle");
    }

    void Settle()
    {
        if (phaseMs < SettleMs)
            return;
        Player* owner = Human();
        bool ready = InCopy(owner) && owner->IsAlive() && !owner->IsInCombat();
        for (std::size_t i = 0; i < party.size(); ++i)
            ready = ready && InCopy(Member(i)) && Member(i)->IsAlive() && !Member(i)->IsInCombat();
        if (!ready)
        {
            if (phaseMs >= EnterMs)
                Fail("never_calm_at_the_entrance");
            return;
        }
        owner->SetFullHealth();
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Member(i)->SetFullHealth();
            Member(i)->SetPower(POWER_MANA, Member(i)->GetMaxPower(POWER_MANA));
        }
        if (plan.which == B::Case::Ankh)
        {
            Player* shaman = Member(1);
            if (!shaman->HasItemCount(Ankh) && shaman->StoreNewItemInBestSlots(Ankh, 1))
                Note("ankh_given");
            shaman->GetSpellHistory()->ResetCooldown(Reincarnation, true);
            shaman->GetSpellHistory()->ResetCooldown(ReincarnationCooldown, true);
        }
        if (plan.which == B::Case::Boss)
            Pull(owner);
        else
            Strike();
    }

    // All five to Rom'ogg, and nobody can lose health while he fights. His part of the map loads once they are there,
    // and he walks a round: from his spawn they go on to where he is.
    void Pull(Player* owner)
    {
        CreatureData const* spawn = nullptr;
        for (auto const& [spawnId, data] : sObjectMgr->GetAllCreatureData())
            if (data.mapid == MapId && data.id == Romogg)
                spawn = &data;
        if (!spawn) { Fail("boss_missing"); return; }
        AllTo(owner, Position(spawn->posX, spawn->posY, spawn->posZ, 0.0f));
        for (Player* p : { owner, Member(0), Member(1), Member(2), Member(3) })
            p->SetCommandStatusOn(CHEAT_GOD);
        Phase("pull");
    }
    // The living: near teleports keep them in combat.
    void AllTo(Player* owner, Position const& to)
    {
        for (Player* p : { owner, Member(0), Member(1), Member(2), Member(3) })
            if (p && p->IsAlive())
                p->NearTeleportTo(to.GetPositionX(), to.GetPositionY(), to.GetPositionZ(), 0.0f);
    }

    void Pulling()
    {
        if (phaseMs >= FightWaitMs) { Fail("the_boss_did_not_fight"); return; }
        Player* owner = Human();
        if (!InCopy(owner) || !InCopy(Member(1)))
            return;
        for (auto const& [spawnId, creature] : owner->GetMap()->GetCreatureBySpawnIdStore())
            if (creature && creature->GetEntry() == Romogg && creature->IsAlive())
                boss = creature->GetGUID();
        Creature* romogg = owner->GetMap()->GetCreature(boss);
        if (!romogg || !romogg->IsAIEnabled)
            return;
        if (romogg->GetExactDist(owner) > PullYards || romogg->GetExactDist(Member(1)) > PullYards)
        {
            AllTo(owner, romogg->GetPosition());
            return;
        }
        InstanceScript* script = romogg->GetInstanceScript();
        if (script && script->IsEncounterInProgress())
        {
            fighting = true;
            Line("dojo_beside fight on");
            Strike();
        }
        else if (!romogg->IsInCombat())
            romogg->AI()->AttackStart(owner);
    }

    // The first `struck` line of a command must say dead=1. Spirit of Redemption would keep a holy priest alive for
    // another 15 s, and then the run has shown nothing.
    void Strike()
    {
        std::vector<Player*> dying{ Member(1) };
        if (plan.which == B::Case::Wipe)
            for (Player* p : { Member(0), Member(2), Member(3), Human() })
                dying.push_back(p);
        for (Player* p : dying)
        {
            p->RemoveAurasDueToSpell(SpiritOfRedemption);
            Unit::Kill(nullptr, p, false);
            Line("dojo_beside struck guid=" + std::to_string(p->GetGUID().GetCounter()) +
                 " dead=" + (p->IsAlive() ? "0" : "1") +
                 " self_res=" + std::to_string(p->GetUInt32Value(PLAYER_SELF_RES_SPELL)));
            if (p->IsAlive()) { Fail("struck_and_alive"); return; }
        }
        struck = true;
        deadMs = 0;
        Phase("watch");
    }

    // The owner and the living go back to the entrance, and the body stays in his room. He is killed once they all
    // stand there: until then it's a fight, so the minute of quiet begins there and not on the way.
    void LeaveFight(Player* owner)
    {
        AreaTriggerTeleport const* entrance = sObjectMgr->GetMapEntranceTrigger(MapId);
        if (!entrance) { Fail("no_entrance"); return; }
        Position const at(entrance->target_X, entrance->target_Y, entrance->target_Z, 0.0f);
        if (!leaving)
        {
            leaving = true;
            AllTo(owner, at);
            return;
        }
        if (deadMs >= FightMs + LeaveMs) { Fail("never_back_at_the_entrance"); return; }
        for (Player* p : { owner, Member(0), Member(2), Member(3) })
            if (!InCopy(p) || p->GetExactDist(at) > EntranceYards)
                return;
        EndFight(owner);
    }
    void EndFight(Player* owner)
    {
        std::vector<Creature*> foes;
        for (Player* p : { owner, Member(0), Member(1), Member(2), Member(3) })
            if (p)
                for (auto const& [guid, ref] : p->GetCombatManager().GetPvECombatRefs())
                    if (Creature* foe = ref->GetOther(p)->ToCreature(); foe && foe->IsAlive() &&
                        std::find(foes.begin(), foes.end(), foe) == foes.end())
                        foes.push_back(foe);
        for (Creature* foe : foes)
            if (foe->IsInWorld() && foe->IsAlive())  // his own death takes what he summoned out of the world
                Unit::Kill(owner, foe, false);
        NoCheats();
        fighting = false;
        Player* body = Member(1);
        Line("dojo_beside fight off ms=" + std::to_string(deadMs) +
             " body=" + std::to_string(InCopy(body) ? std::lround(body->GetExactDist(owner)) : 0L));
    }
    void NoCheats()
    {
        for (Player* p : { Human(), Member(0), Member(1), Member(2), Member(3) })
            if (p)
                p->SetCommandStatusOff(CHEAT_GOD);
    }

    // The client's release, as WorldSession::Update handles a packet: first the scripts, where playerbots hands it to
    // the bots whose master he is, then the handler.
    bool ReleaseOwner(Player* owner)
    {
        WorldPacket packet(CMSG_REPOP_REQUEST, 1);
        packet << uint8(0);
        if (!sScriptMgr->CanPacketReceive(owner->GetSession(), packet))
            return false;
        owner->GetSession()->HandleRepopRequestOpcode(packet);
        return true;
    }

    void WipeSteps(Player* owner)
    {
        if (!released)
        {
            if (deadMs < ReleaseAfterMs || !owner)
                return;
            if (!ReleaseOwner(owner)) { Fail("owner_release_refused"); return; }
            released = true;
            return;
        }
        if (!owner || owner->IsBeingTeleported())
            return;
        if (!outside && !owner->IsAlive() && owner->GetMapId() != MapId)
        {
            outside = true;
            Line("dojo_beside owner released map=" + std::to_string(owner->GetMapId()));
        }
        if (!outside || back)
            return;
        if (InCopy(owner) && owner->IsAlive())
        {
            back = true;
            Line("dojo_beside owner back map=" + std::to_string(owner->GetMapId()) + " hp=" +
                 std::to_string(uint32(std::lround(owner->GetHealthPct()))));
            return;
        }
        if (owner->GetMapId() == MapId)
            return;
        bool all = true;
        for (std::size_t i = 0; i < party.size(); ++i)
            all = all && Member(i) && !Member(i)->IsBeingTeleported() && Member(i)->GetMapId() != MapId;
        if (all)
        {
            if (!ToEntrance(owner))
                Fail("owner_entry_refused");
        }
        else if (deadMs >= OutsideMs)
            Fail("a_bot_never_released");
    }

    bool Met(Player* owner) const
    {
        if (plan.which == B::Case::Told)
            return told;
        if (!InCopy(owner) || !owner->IsAlive() || owner->IsInCombat())
            return false;
        if (InstanceScript* script = owner->GetInstanceScript(); script && script->IsEncounterInProgress())
            return false;
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* p = Member(i); p && p->IsAlive() && p->IsInCombat())
                return false;
        return true;
    }

    std::vector<B::Member> Read(Player* owner) const
    {
        std::vector<B::Member> members;
        for (std::size_t i = 0; i < party.size(); ++i)
        {
            Player* p = Member(i);
            if (!p)  // between two maps
                continue;
            B::Member m;
            m.guid = p->GetGUID().GetCounter();
            m.alive = p->IsAlive();
            m.ghost = p->HasPlayerFlag(PLAYER_FLAGS_GHOST);
            m.landed = !p->IsBeingTeleported();
            m.map = p->GetMapId();
            m.healthPct = uint32(std::lround(p->GetHealthPct()));
            m.manaPct = p->GetMaxPower(POWER_MANA) ? p->GetPower(POWER_MANA) * 100 / p->GetMaxPower(POWER_MANA) : 0;
            bool const together = owner && owner->IsInWorld() && owner->GetMap() == p->GetMap();
            m.distance = together ? p->GetExactDist2d(owner) : OtherMap;
            m.above = together ? p->GetPositionZ() - owner->GetPositionZ() : OtherMap;
            members.push_back(m);
        }
        return members;
    }

    void Watching(uint32 diff)
    {
        deadMs += diff;
        maxGap = std::max(maxGap, diff);
        Player* owner = Human();
        if (plan.which == B::Case::Told && !told)
        {
            Player* dead = Member(1);
            if (!dead || !owner) { Fail("nobody_to_tell"); return; }
            GET_PLAYERBOT_AI(dead)->HandleCommand(CHAT_MSG_WHISPER, "release", owner);
            told = true;
            Line("dojo_beside told guid=" + std::to_string(dead->GetGUID().GetCounter()));
        }
        if (fighting)
        {
            Player* body = Member(1);  // it stays in his room, also while the others leave
            Creature* romogg = InCopy(body) ? body->GetMap()->GetCreature(boss) : nullptr;
            if (!romogg || !romogg->IsAlive()) { Fail("the_boss_was_lost"); return; }
            romogg->SetFullHealth();
            if (!romogg->IsInCombat()) { Fail("the_boss_stopped_fighting"); return; }
            if (deadMs >= FightMs)
                LeaveFight(owner);
            if (state != "watch")
                return;
        }
        if (plan.which == B::Case::Wipe)
        {
            WipeSteps(owner);
            if (state != "watch")
                return;
        }
        for (std::string const& line : watch->Read(deadMs, Met(owner), Read(owner)))
            Line(line);
        if (!watch->Done(deadMs) && deadMs < WatchLimitMs)
            return;
        for (std::string const& line : watch->Last(deadMs))
            Line(line);
        Close();
        Phase("cleanup");
    }

    void Cleanup()
    {
        NoCheats();
        Player* owner = Human();
        for (std::size_t i = 0; i < party.size(); ++i)
            if (Player* p = Member(i))
                GET_PLAYERBOT_AI(p)->SetMaster(nullptr);
        for (Player* p : { owner, Member(0), Member(1), Member(2), Member(3) })
            if (p && p->GetGroup() && p->GetGroup()->GetGUID() == group)
            {
                p->GetGroup()->Disband();
                break;
            }
        Phase("home");
    }

    // Everybody alive, home and unbound, or the next case finds an unclean fixture; whoever is between two maps waits.
    void Home()
    {
        bool all = true;
        for (Player* p : { Human(), Member(0), Member(1), Member(2), Member(3) })
        {
            if (!p || p->IsBeingTeleported())
            {
                all = false;
                continue;
            }
            if (!p->IsAlive())
            {
                p->ResurrectPlayer(1.0f);
                p->SpawnCorpseBones();
            }
            p->CombatStop(true);
            p->SetFullHealth();
            if (p->GetMapId() == MapId)
            {
                ToHome(p);
                all = false;
            }
            else
                Unbind(p);
        }
        if (!all && phaseMs < HomeMs)
            return;
        if (!all)
            failure += failure.empty() ? "home_unfinished" : "; home_unfinished";
        for (ObjectGuid guid : party)
            Dojo::LogoutRaidFixture(guid);
        if (!Dojo::EndHumanFixture(token))
            failure += failure.empty() ? "human_cleanup_failed" : "; human_cleanup_failed";
        Phase("logout");
    }

    void Logout()
    {
        bool online = false;
        for (ObjectGuid guid : party)
            online = online || ObjectAccessor::FindConnectedPlayer(guid);
        if (!online)
        {
            cleanup = true;
            active = false;
            Phase("done");
        }
        else if (phaseMs >= LogoutMs)
        {
            failure += failure.empty() ? "bot_cleanup_failed" : "; bot_cleanup_failed";
            active = false;
            Phase("cleanup_failed");
        }
    }

    void Update(uint32 diff)
    {
        if (!active)
            return;
        phaseMs += diff;
        if (state == "login") Login();
        else if (state == "enter") Enter();
        else if (state == "settle") Settle();
        else if (state == "pull") Pulling();
        else if (state == "watch") Watching(diff);
        else if (state == "cleanup") Cleanup();
        else if (state == "home") Home();
        else if (state == "logout") Logout();
    }

    json Status() const
    {
        return { { "kind", "dojo-beside" }, { "format", 1 }, { "token", token }, { "case", plan.word ? plan.word : "" },
                 { "state", state }, { "failure", failure }, { "cleanup", cleanup }, { "max_gap_ms", maxGap },
                 { "instance", instance }, { "struck", struck }, { "dead_ms", deadMs }, { "notes", notes } };
    }
};
Run run;

class Commands : public CommandScript
{
public:
    Commands() : CommandScript("DojoBesideCommands") { }
    ChatCommandTable GetCommands() const override
    {
        static ChatCommandTable commands{ { "start", Start, SEC_CONSOLE, Console::Yes },
                                          { "status", Status, SEC_CONSOLE, Console::Yes },
                                          { "abort", Abort, SEC_CONSOLE, Console::Yes } };
        static ChatCommandTable dojo{ { "beside", commands } };
        return { { "dojo", dojo } };
    }
    static bool Start(ChatHandler* handler, Tail args)
    {
        handler->SendSysMessage("dojo beside: " + run.Start(std::string(args)));
        return true;
    }
    static bool Status(ChatHandler* handler)
    {
        handler->SendSysMessage("dojo-beside " + run.Status().dump());
        return true;
    }
    static bool Abort(ChatHandler* handler)
    {
        if (run.active && run.state != "cleanup" && run.state != "home" && run.state != "logout")
            run.Fail("aborted");
        handler->SendSysMessage("dojo beside: cleanup requested");
        return true;
    }
};

class Ticks : public WorldScript
{
public:
    Ticks() : WorldScript("DojoBesideTicks", { WORLDHOOK_ON_UPDATE }) { }
    void OnUpdate(uint32 diff) override { run.Update(diff); }
};
}  // namespace

void AddSC_dojo_beside() { new Commands(); new Ticks(); }
#else
void AddSC_dojo_beside() { }
#endif
#else
void AddSC_dojo_beside() { }
#endif
