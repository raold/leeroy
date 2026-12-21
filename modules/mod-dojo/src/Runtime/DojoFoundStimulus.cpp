// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoFoundStimulus.h"
#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
#include "DojoFound.h"
#include "DojoHuman.h"
#include "DojoRaid.h"
#include "DojoRuntime.h"
#include "AccountMgr.h"
#include "ArenaTeam.h"
#include "ArenaTeamMgr.h"
#include "Battleground.h"
#include "BattlegroundMgr.h"
#include "BattlegroundQueue.h"
#include "CharacterCache.h"
#include "Chat.h"
#include "CommandScript.h"
#include "DatabaseEnv.h"
#include "Group.h"
#include "GroupMgr.h"
#include "Guild.h"
#include "GuildMgr.h"
#include "Item.h"
#include "Mail.h"
#include "ObjectAccessor.h"
#include "ObjectMgr.h"
#include "Opcodes.h"
#include "PetitionMgr.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "PlayerbotAIConfig.h"
#include "Playerbots.h"
#include "ScriptMgr.h"
#include "ServerScript.h"
#include "StringConvert.h"
#include "TemporarySummon.h"
#include "World.h"
#include "WorldPacket.h"
#include "WorldScript.h"
#include "WorldSession.h"
#include "LeeroyModule.h"
#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <sstream>
#include <vector>

using nlohmann::json;
using namespace Acore::ChatCommands;
namespace
{
namespace F = Dojo::Found;

constexpr uint32 kFixtureLevel = 80, kHighLevel = 85, kLowLevel = 79, kRegearLevel = 81, kCap = 90;
constexpr uint32 kRequiredLevel = 85; // F6: the test item's RequiredLevel
constexpr std::array<uint32, 2> kRegenLevels{83, 84};
constexpr uint32 kLiftMap = 645; // Blackrock Caverns, in Leeroy.LevelFollow.Maps' default
Position const LiftPoint(209.9f, 1133.0f, 205.6f, 0.f); // its arrival point
Position const HomePoint(-8833.0f, 626.0f, 94.0f, 0.f);  // map 0: where the fixture's preparation leaves its bodies
constexpr uint32 kTrialMs = 180000, kLiftMs = 30000, kBotSignMs = 15000, kReadyMs = 120000, kLogoutMs = 60000;
// F7's after shot waits this long past the lift: playerbots answers a level-up with its upkeep (talents, gear, a
// teleport for the level) on a later AI update, and a far teleport holds the AI 2-5 s first.
constexpr uint32 kLiftSettleMs = 15000, kHomeMs = 30000;
constexpr uint32 kFriendlyToAll = 35;
char const* const kTeamName = "Dojofoundtwo";
char const* const kSecondName = "Dojofoundthree";
char const* const kLowName = "Dojofoundlow";

enum class Kind { Regen, Equip, Lift, Regear, Arena, Charter };
struct Spec
{
    char const* name;
    Kind kind;
    bool human;                       // Dojomaster, the fixture's human, takes part
    std::vector<char const*> members; // RNDBOTDOJO bots
};
// Charter roles: the client signer, the bot signer, the offered, the invited, the one at 79. No other check uses
// Dojobencha: at 79 the core takes back her talents (71 spent, 70 allowed), and only the checkpoint gives them back.
std::array<Spec, 6> const Specs{{
    {"regen", Kind::Regen, false, {"Dojodpsa"}},
    {"equip", Kind::Equip, false, {"Dojodpsb"}},
    {"lift", Kind::Lift, true, {"Dojotank"}},
    {"regear", Kind::Regear, false, {"Dojoguard"}},
    {"arena", Kind::Arena, false, {"Dojodpsc", "Dojodpsd"}},
    {"charter", Kind::Charter, true, {"Dojoheala", "Dojohealb", "Dojohealc", "Dojodpse", "Dojobencha"}},
}};

// What the core sends while a charter packet is handled. Armed only from the world thread while no map thread runs,
// except across the bot signature's ticks, where map threads read it and set only the atomic flags.
struct Watch
{
    std::atomic<bool> armed{false};
    WorldSession const* sender = nullptr; // the core sends its command results to the packet's own session
    WorldSession const* shownTo = nullptr;
    uint64 petition = 0;
    std::atomic<bool> tooLow{false}, shown{false};

    void Arm(WorldSession const* from, WorldSession const* to = nullptr, uint64 charter = 0)
    {
        armed = false;
        sender = from; shownTo = to; petition = charter;
        tooLow = false; shown = false;
        armed = true;
    }
    void Disarm() { armed = false; }
};
Watch watch;

class Packets final : public ServerScript
{
public:
    Packets() : ServerScript("DojoFoundPackets", {SERVERHOOK_ON_PACKET_SENT}) { }
    void OnPacketSent(WorldSession* session, WorldPacket const& packet) override
    {
        if (!watch.armed)
            return;
        if (packet.GetOpcode() == SMSG_ARENA_TEAM_COMMAND_RESULT && session == watch.sender)
        {
            WorldPacket copy(packet);
            copy.rpos(0);
            try
            {
                uint32 action = 0, error = 0;
                std::string team, player;
                copy >> action >> team >> player >> error;
                if (error == ERR_ARENA_TEAM_TARGET_TOO_LOW_S)
                    watch.tooLow = true;
            }
            catch (ByteBufferException const&) { }
        }
        else if (packet.GetOpcode() == SMSG_PETITION_SHOW_SIGNATURES && session == watch.shownTo && packet.size() >= 8 &&
                 packet.read<uint64>(0) == watch.petition)
            watch.shown = true;
    }
};

WorldPacket ClientPacket(uint16 opcode, F::Bytes const& bytes)
{
    WorldPacket packet(opcode, bytes.size());
    if (!bytes.empty())
        packet.append(bytes.data(), bytes.size());
    return packet;
}

// The way WorldSession::Update hands a logged-in client's packet over: the packet scripts, then the core's handler,
// whose read past the packet's end it catches rather than let it leave the world's update. False when it did.
bool AsClient(WorldSession* session, WorldPacket packet)
{
    auto const* handler = opcodeTable[static_cast<OpcodeClient>(packet.GetOpcode())];
    if (!handler || !sScriptMgr->CanPacketReceive(session, packet))
        return true;
    try
    {
        handler->Call(session, packet);
    }
    catch (ByteBufferException const&)
    {
        return false;
    }
    return true;
}

uint32 Cap() { return sWorld->getIntConfig(CONFIG_MAX_PLAYER_LEVEL); }

// The lowest creature entry with the flag and none of `without` that no script runs, so it does nothing of its own.
uint32 HelperEntry(uint32 flag, uint32 without)
{
    uint32 best = 0;
    for (auto const& [entry, info] : *sObjectMgr->GetCreatureTemplates())
        if ((info.npcflag & flag) && !(info.npcflag & without) && !info.ScriptID && info.AIName.empty() &&
            (!best || entry < best))
            best = entry;
    return best;
}

TempSummon* SummonHelper(Player* p, uint32 entry)
{
    auto* helper = p->SummonCreature(entry, p->GetPositionX() + 1.f, p->GetPositionY(), p->GetPositionZ(), 0.f,
        TEMPSUMMON_MANUAL_DESPAWN);
    if (helper)
        helper->SetFaction(kFriendlyToAll); // the core refuses a petitioner unfriendly to the buyer
    return helper;
}

std::vector<uint64_t> EquippedItems(Player* p)
{
    std::vector<uint64_t> out;
    for (uint8 slot = EQUIPMENT_SLOT_START; slot < EQUIPMENT_SLOT_END; ++slot)
        if (Item* item = p->GetItemByPos(INVENTORY_SLOT_BAG_0, slot))
            out.push_back(item->GetGUID().GetCounter());
    return out;
}

F::LiftSnapshot LiftShot(Player* p)
{
    F::LiftSnapshot shot{};
    shot.level = p->GetLevel();
    shot.items = EquippedItems(p);
    for (auto const& [spell, talent] : p->GetTalentMap())
        if (talent && talent->State != PLAYERSPELL_REMOVED && talent->IsInSpec(p->GetActiveSpec()))
            shot.talents.push_back(spell);
    shot.guild = p->GetGuildId();
    shot.map = p->GetMapId();
    shot.x = p->GetPositionX(); shot.y = p->GetPositionY(); shot.z = p->GetPositionZ();
    return shot;
}

F::RegearSnapshot RegearShot(Player* p)
{
    F::RegearSnapshot shot;
    shot.items = EquippedItems(p);
    for (Mail const* mail : p->GetMails())
        if (mail)
            shot.mail.push_back(mail->messageID);
    return shot;
}

uint64 NowUnixMs()
{
    return uint64(std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::system_clock::now().time_since_epoch()).count());
}

struct Trial
{
    Spec const* spec = nullptr;
    std::vector<ObjectGuid> members;
    ObjectGuid human, group, charterA, charterB;
    std::string token, state = "idle", failure;
    std::vector<std::string> lines, notes;
    uint32 elapsed = 0, phaseMs = 0, item = 0, money = 0;
    uint64 startedMs = 0;
    bool active = false, loggedIn = false, cleanup = false, moneySet = false, addedStay = false, addedPassive = false;
    F::LiftSnapshot before{};
    F::RegearSnapshot regearBefore;

    Player* Member(std::size_t i) const
    {
        auto* p = i < members.size() ? ObjectAccessor::FindConnectedPlayer(members[i]) : nullptr;
        return p && p->IsInWorld() && GET_PLAYERBOT_AI(p) ? p : nullptr;
    }
    Player* Human() const { return spec && spec->human ? Dojo::HumanFixture(token) : nullptr; }
    std::vector<Player*> Present() const
    {
        std::vector<Player*> out;
        if (auto* h = Human())
            out.push_back(h);
        for (std::size_t i = 0; i < members.size(); ++i)
            if (auto* p = Member(i))
                out.push_back(p);
        return out;
    }
    bool AllPresent() const { return Present().size() == members.size() + (spec->human ? 1 : 0); }
    void Phase(std::string const& next) { state = next; phaseMs = 0; }
    void Fail(std::string const& why) { failure = why; Phase("cleanup"); }
    void Line(std::string const& line)
    {
        lines.push_back(line);
        LOG_INFO("module.dojo", "{}", line);
    }
    void Client(WorldSession* session, uint16 opcode, F::Bytes const& bytes)
    {
        if (!AsClient(session, ClientPacket(opcode, bytes)))
            notes.push_back("packet_parse");
    }

    std::string Start(std::string const& args)
    {
        if (active || state == "cleanup_failed") return "fixture_busy";
        std::istringstream in(args);
        std::string name, id, extra, rest;
        in >> name >> id >> extra >> rest;
        auto found = std::find_if(Specs.begin(), Specs.end(), [&](Spec const& s) { return name == s.name; });
        if (found == Specs.end()) return "unknown_stimulus";
        if (!rest.empty() || (found->kind != Kind::Equip && !extra.empty())) return "invalid_arguments";
        if (Dojo::State().plan.state != Dojo::RuntimeState::Armed || Dojo::State().manifest)
            return "fixture_not_armed";
        if (id.empty() || id.size() > 64 || id.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789-") != std::string::npos)
            return "invalid_token";
        if (sPlayerbotAIConfig.ResetBotLevelEnabled) return "bot_level_reset_enabled";
        if (Cap() != kCap) return "cap_not_90";
        auto* guild = sGuildMgr->GetGuildByName("Dojo Acceptance");
        ObjectGuid const owner = sCharacterCache->GetCharacterGuidByName("Dojomaster");
        auto& module = LeeroyModule::Instance();
        if (!guild || !owner || guild->GetLeaderGUID() != owner || !module.Enabled() ||
            module.GuildId() != guild->GetId() || module.HumanGuid() != owner.GetCounter())
            return "fixture_guild_identity_mismatch";
        uint32 entry = 0;
        if (found->kind == Kind::Equip)
        {
            Optional<uint32> parsed = Acore::StringTo<uint32>(extra);
            ItemTemplate const* proto = parsed ? sObjectMgr->GetItemTemplate(*parsed) : nullptr;
            if (!proto) return "unknown_item";
            if (proto->RequiredLevel != kRequiredLevel) return "item_not_required_85";
            if (proto->InventoryType != INVTYPE_NECK && proto->InventoryType != INVTYPE_FINGER &&
                proto->InventoryType != INVTYPE_TRINKET)
                return "item_slot_refused";
            entry = *parsed;
        }
        if (found->kind == Kind::Regear && ObjectAccessor::FindConnectedPlayer(owner))
            return "fixture_human_online"; // a regear is refused outright while he is online
        uint32 const account = AccountMgr::GetId("RNDBOTDOJO");
        std::vector<ObjectGuid> chosen;
        for (char const* member : found->members)
        {
            ObjectGuid const guid = sCharacterCache->GetCharacterGuidByName(member);
            if (!account || !guid || sCharacterCache->GetCharacterAccountIdByGuid(guid) != account)
                return "fixture_account_mismatch";
            if (auto* p = ObjectAccessor::FindConnectedPlayer(guid); p && p->GetGroup()) return "fixture_group_busy";
            chosen.push_back(guid);
        }
        if (found->human)
        {
            auto why = Dojo::BeginHumanFixture(id);
            if (!why.empty()) return why;
        }
        spec = &*found; members = chosen; human = owner; item = entry; token = id;
        failure.clear(); lines.clear(); notes.clear();
        group.Clear(); charterA.Clear(); charterB.Clear();
        elapsed = money = 0; startedMs = NowUnixMs();
        loggedIn = cleanup = moneySet = addedStay = addedPassive = false; active = true;
        for (auto guid : members) Dojo::LoginRaidFixture(guid);
        Phase("login");
        return "started";
    }

    std::string Finish(std::string const& id)
    {
        if (!active || id != token) return "no_such_trial";
        if (state != "ready") return "not_ready";
        Phase("regear_finish");
        return "finishing";
    }

    void Update(uint32 diff)
    {
        if (!active) return;
        elapsed += diff; phaseMs += diff;
        if (state == "cleanup") { Cleanup(); return; }
        if (state == "logout") { Logout(); return; }
        if (state == "lift_home") { LiftHome(); return; }
        if (elapsed > kTrialMs && state != "ready") { Fail("found_deadline"); return; }
        if (state == "login") { Login(); return; }
        if (!AllPresent()) { Fail("found_body_changed"); return; }
        switch (spec->kind)
        {
            case Kind::Regen: Regen(); break;
            case Kind::Equip: Equip(); break;
            case Kind::Lift: Lift(); break;
            case Kind::Regear: Regear(); break;
            case Kind::Arena: Arena(); break;
            case Kind::Charter: Charter(); break;
        }
    }

    void Login()
    {
        if (spec->human)
        {
            auto why = Dojo::HumanFixtureError(token);
            if (!why.empty()) { Fail(why); return; }
        }
        if (!AllPresent()) return;
        for (auto* p : Present())
            if (p->IsBeingTeleported()) return;
        for (auto* p : Present())
            if (p->GetGroup() || p->GetLevel() != kFixtureLevel || !p->IsAlive() || p->InBattlegroundQueue())
            { Fail("unclean_found_fixture"); return; }
        loggedIn = true;
        Phase("run");
    }

    // F4: Spirit's mana regen at 83 and 84, read in one tick.
    void Regen()
    {
        auto* p = Member(0);
        for (uint32 level : kRegenLevels)
        {
            p->GiveLevel(uint8(level));
            p->UpdateManaRegen();
            int32 const pct = std::clamp(p->GetTotalAuraModifier(SPELL_AURA_MOD_MANA_REGEN_INTERRUPT), 0, 100);
            Line(F::FormatRegen(p->GetGUID().GetCounter(), p->getClass(), p->GetLevel(), p->GetStat(STAT_SPIRIT),
                p->GetStat(STAT_INTELLECT),
                p->GetFloatValue(UNIT_FIELD_POWER_REGEN_FLAT_MODIFIER + POWER_MANA),
                p->GetFloatValue(UNIT_FIELD_POWER_REGEN_INTERRUPTED_FLAT_MODIFIER + POWER_MANA), uint32(pct)));
        }
        Phase("cleanup");
    }

    // F6: the RequiredLevel 85 item put on through the core's own swap at 80 and at 85; the worn item goes back.
    void Equip()
    {
        auto* p = Member(0);
        ItemTemplate const* proto = sObjectMgr->GetItemTemplate(item);
        for (uint32 level : {kFixtureLevel, kHighLevel})
        {
            if (p->GetLevel() != level)
                p->GiveLevel(uint8(level));
            uint8 const slot = p->FindEquipSlot(proto, NULL_SLOT, true);
            if (slot >= EQUIPMENT_SLOT_END) { Fail("equip_no_slot"); return; }
            Item* old = p->GetItemByPos(INVENTORY_SLOT_BAG_0, slot);
            ObjectGuid const oldGuid = old ? old->GetGUID() : ObjectGuid::Empty;
            ItemPosCountVec dest;
            if (p->CanStoreNewItem(NULL_BAG, NULL_SLOT, dest, item, 1) != EQUIP_ERR_OK) { Fail("equip_no_bag_space"); return; }
            Item* test = p->StoreNewItem(dest, item, true);
            if (!test) { Fail("equip_item_not_created"); return; }
            uint16 const bagPos = test->GetPos();
            uint16 const equipPos = uint16(INVENTORY_SLOT_BAG_0) << 8 | slot;
            uint16 equipDest = 0;
            InventoryResult const error = p->CanEquipItem(slot, equipDest, test, true);
            p->SwapItem(bagPos, equipPos);
            Item* worn = p->GetItemByPos(INVENTORY_SLOT_BAG_0, slot);
            bool const equipped = worn && worn->GetEntry() == item;
            if (equipped)
                p->SwapItem(equipPos, bagPos);
            p->DestroyItemCount(item, 1, true);
            Line(F::FormatEquip(p->GetGUID().GetCounter(), p->GetLevel(), item, proto->RequiredLevel, uint32(error),
                equipped));
            Item* back = p->GetItemByPos(INVENTORY_SLOT_BAG_0, slot);
            if ((back ? back->GetGUID() : ObjectGuid::Empty) != oldGuid) { Fail("equip_old_item_not_back"); return; }
        }
        Phase("cleanup");
    }

    // F7: his level reaches her through the follow rule on its own map, with nothing else of hers changed.
    void Lift()
    {
        auto* h = Human();
        auto* p = Member(0);
        if (state == "run")
        {
            auto* party = new Group();
            if (!party->Create(h)) { delete party; Fail("fixture_group_creation"); return; }
            sGroupMgr->AddGroup(party);
            group = party->GetGUID();
            if (!party->AddMember(p)) { Fail("fixture_group_join"); return; }
            auto* ai = GET_PLAYERBOT_AI(p);
            ai->SetMaster(h);
            // She stays where she stands, so any move of hers is the lift's.
            addedStay = !ai->HasStrategy("stay", BOT_STATE_NON_COMBAT);
            addedPassive = !ai->HasStrategy("passive", BOT_STATE_NON_COMBAT);
            ai->ChangeStrategy("+stay,+passive", BOT_STATE_NON_COMBAT);
            for (auto* body : {h, p})
                if (!body->TeleportTo(kLiftMap, LiftPoint.GetPositionX(), LiftPoint.GetPositionY(), LiftPoint.GetPositionZ(), 0.f))
                { Fail("fixture_teleport_refused"); return; }
            Phase("lift_arrive");
        }
        else if (state == "lift_arrive")
        {
            if (h->IsBeingTeleported() || p->IsBeingTeleported()) return;
            if (h->GetMapId() != kLiftMap || p->GetMap() != h->GetMap()) { Fail("lift_destination_mismatch"); return; }
            // The teleport's ack reset her AI: Reset(true) builds each engine again from the strategies it has, and
            // ApplyInstanceStrategies takes off only instance strategies, so both should be on still. Set again all
            // the same, so a move of hers is never one she was free to make.
            GET_PLAYERBOT_AI(p)->ChangeStrategy("+stay,+passive", BOT_STATE_NON_COMBAT);
            before = LiftShot(p);
            h->GiveLevel(uint8(kHighLevel));
            Phase("lift_observe");
        }
        else if (state == "lift_observe")
        {
            if (p->IsBeingTeleported() || !InLiftGroup(p)) { Fail("lift_body_changed"); return; }
            if (p->GetLevel() == kFixtureLevel)
            {
                before = LiftShot(p);
                if (phaseMs >= kLiftMs) Fail("no_lift");
                return;
            }
            Phase("lift_settle");
        }
        else if (state == "lift_settle")
        {
            if (!InLiftGroup(p)) { Fail("lift_body_changed"); return; }
            if (phaseMs < kLiftSettleMs || p->IsBeingTeleported()) return;
            if (p->GetLevel() != kHighLevel) { Fail("lift_level_changed"); return; }
            F::LiftSnapshot const after = LiftShot(p);
            bool journal = false;
            if (QueryResult row = CharacterDatabase.Query(
                    "SELECT `old_level`, `new_level`, `lifted_ts` FROM `leeroy_level_journal` WHERE `guid` = {}",
                    p->GetGUID().GetCounter()))
            {
                Field* fields = row->Fetch();
                journal = fields[0].Get<uint8>() == kFixtureLevel && fields[1].Get<uint8>() == after.level &&
                    fields[2].Get<uint64>() >= startedMs;
            }
            Line(F::FormatLift(p->GetGUID().GetCounter(), journal, before, after));
            Phase("cleanup");
        }
    }

    bool InLiftGroup(Player* p) const { return p->GetGroup() && p->GetGroup()->GetGUID() == group; }

    // F8: a regear asked for at 81 by the fake mind; the before and after of what she wears and her mail.
    void Regear()
    {
        auto* p = Member(0);
        if (state == "run")
        {
            p->GiveLevel(uint8(kRegearLevel));
            regearBefore = RegearShot(p);
            Phase("ready");
        }
        else if (state == "ready")
        {
            if (phaseMs >= kReadyMs) Fail("regear_never_finished");
        }
        else if (state == "regear_finish")
        {
            Line(F::FormatRegear(p->GetGUID().GetCounter(), p->GetLevel(), regearBefore, RegearShot(p)));
            Phase("cleanup");
        }
    }

    // F9: an 80 and an 85 queued for each arena type, the way a client's join is handled.
    void Arena()
    {
        if (state == "run")
        {
            Member(1)->GiveLevel(uint8(kHighLevel));
            Phase("arena_queue");
            return;
        }
        uint32 const entry = HelperEntry(UNIT_NPC_FLAG_BATTLEMASTER, 0);
        Battleground* arenas = sBattlegroundMgr->GetBattlegroundTemplate(BATTLEGROUND_AA);
        if (!entry || !arenas) { Fail("arena_no_battlemaster"); return; }
        for (std::size_t i = 0; i < 2; ++i)
        {
            auto* p = Member(i);
            TempSummon* master = SummonHelper(p, entry);
            if (!master) { Fail("arena_summon_refused"); return; }
            for (uint8 slot = 0; slot < 3; ++slot)
            {
                uint8 const type = slot == 0 ? ARENA_TYPE_2v2 : slot == 1 ? ARENA_TYPE_3v3 : ARENA_TYPE_5v5;
                Client(p->GetSession(), CMSG_BATTLEMASTER_JOIN_ARENA,
                    F::JoinArena(master->GetGUID().GetRawValue(), slot));
                BattlegroundQueueTypeId const queueType = BattlegroundMgr::BGQueueTypeId(arenas->GetBgTypeID(), type);
                BattlegroundQueue& queue = sBattlegroundMgr->GetBattlegroundQueue(queueType);
                bool const queued = p->GetBattlegroundQueueIndex(queueType) < PLAYER_MAX_BATTLEGROUND_QUEUES;
                GroupQueueInfo info{};
                bool const known = queued && queue.GetPlayerGroupInfoData(p->GetGUID(), &info);
                if (queued)
                {
                    queue.RemovePlayer(p->GetGUID(), false);
                    p->RemoveBattlegroundQueueId(queueType);
                }
                Line(F::FormatArena(p->GetLevel(), type, known, known ? info.BracketId : 0));
            }
            master->DespawnOrUnsummon();
        }
        Phase("cleanup");
    }

    // F10: the four charter packets at 85, a buy at 79, and a bot's own signature, with the cap read after each.
    void Charter()
    {
        auto* h = Human();
        if (state == "run")
        {
            for (auto* p : Present())
                if (p->GetArenaTeamId(0) || p->GetArenaTeamId(1) || p->GetArenaTeamIdInvited())
                { Fail("charter_unclean_fixture"); return; }
            for (ObjectGuid owner : {h->GetGUID(), members[4]})
                for (uint8 type : {uint8(ARENA_TEAM_CHARTER_2v2_TYPE), uint8(ARENA_TEAM_CHARTER_3v3_TYPE)})
                    if (sPetitionMgr->GetPetitionByOwnerWithType(owner, type)) { Fail("charter_unclean_fixture"); return; }
            for (char const* name : {kTeamName, kSecondName, kLowName})
                if (sArenaTeamMgr->GetArenaTeamByName(name)) { Fail("charter_name_taken"); return; }
            if (h->GetFreeInventorySpace() < 2) { Fail("charter_no_bag_space"); return; }
            money = h->GetMoney(); moneySet = true;
            uint32 const cost = sWorld->getIntConfig(CONFIG_CHARTER_COST_ARENA_2v2) +
                sWorld->getIntConfig(CONFIG_CHARTER_COST_ARENA_3v3);
            if (money < cost)
                h->ModifyMoney(int32(cost - money));
            h->GiveLevel(uint8(kHighLevel));
            for (std::size_t i = 0; i < 4; ++i)
                Member(i)->GiveLevel(uint8(kHighLevel));
            Member(4)->GiveLevel(uint8(kLowLevel));
            Phase("charter_act"); // the handlers run a tick after the levels change
            return;
        }
        if (state == "charter_act")
        {
            CharterAct(h);
            return;
        }
        if (state == "charter_bot")
        {
            auto* y = Member(1);
            Signatures const* signs = sPetitionMgr->GetSignature(charterB);
            bool const effect = signs && signs->signatureMap.count(y->GetGUID());
            if (effect || watch.tooLow || phaseMs >= kBotSignMs)
            {
                Line(F::FormatCharter(F::CharterStep::Sign, true, y->GetLevel(), effect, watch.tooLow, Cap()));
                watch.Disarm();
                Phase("cleanup");
            }
        }
    }

    void CharterAct(Player* h)
    {
        auto* x = Member(0); auto* z = Member(2); auto* w = Member(3); auto* v = Member(4);
        uint32 const entry = HelperEntry(UNIT_NPC_FLAG_PETITIONER, UNIT_NPC_FLAG_TABARDDESIGNER);
        if (!entry) { Fail("charter_no_petitioner"); return; }
        TempSummon* npc = SummonHelper(h, entry);
        if (!npc) { Fail("charter_summon_refused"); return; }

        watch.Arm(h->GetSession());
        Client(h->GetSession(), CMSG_PETITION_BUY, F::PetitionBuy(npc->GetGUID().GetRawValue(), kTeamName, 1));
        Petition const* a = sPetitionMgr->GetPetitionByOwnerWithType(h->GetGUID(), ARENA_TEAM_CHARTER_2v2_TYPE);
        charterA = a ? a->petitionGuid : ObjectGuid::Empty;
        Line(F::FormatCharter(F::CharterStep::Buy, false, h->GetLevel(), bool(charterA), watch.tooLow, Cap()));
        watch.Disarm();
        // The bot signs a second charter: signatures are kept by account, and every bot here shares one.
        Client(h->GetSession(), CMSG_PETITION_BUY, F::PetitionBuy(npc->GetGUID().GetRawValue(), kSecondName, 2));
        Petition const* b = sPetitionMgr->GetPetitionByOwnerWithType(h->GetGUID(), ARENA_TEAM_CHARTER_3v3_TYPE);
        charterB = b ? b->petitionGuid : ObjectGuid::Empty;
        npc->DespawnOrUnsummon();

        if (charterA)
        {
            watch.Arm(x->GetSession());
            Client(x->GetSession(), CMSG_PETITION_SIGN, F::PetitionSign(charterA.GetRawValue()));
            Signatures const* signs = sPetitionMgr->GetSignature(charterA);
            bool const signedA = signs && signs->signatureMap.count(x->GetGUID());
            Line(F::FormatCharter(F::CharterStep::Sign, false, x->GetLevel(), signedA, watch.tooLow, Cap()));
            watch.Disarm();

            // Her account has signed A already, so the signature her AI sends of its own is refused.
            watch.Arm(h->GetSession(), z->GetSession(), charterA.GetRawValue());
            Client(h->GetSession(), CMSG_OFFER_PETITION,
                F::OfferPetition(charterA.GetRawValue(), z->GetGUID().GetRawValue()));
            Line(F::FormatCharter(F::CharterStep::Offer, false, z->GetLevel(), watch.shown, watch.tooLow, Cap()));
            watch.Disarm();

            Client(h->GetSession(), CMSG_TURN_IN_PETITION, F::TurnInArenaPetition(charterA.GetRawValue()));
            if (uint32 const team = h->GetArenaTeamId(0))
            {
                watch.Arm(h->GetSession());
                Client(h->GetSession(), CMSG_ARENA_TEAM_INVITE, F::ArenaTeamInvite(team, w->GetName()));
                Line(F::FormatCharter(F::CharterStep::Invite, false, w->GetLevel(), w->GetArenaTeamIdInvited() == team,
                    watch.tooLow, Cap()));
                watch.Disarm();
            }
            else
                notes.push_back("turn_in_refused");
        }
        else
            notes.push_back("no_first_charter");

        TempSummon* low = SummonHelper(v, entry);
        if (low)
        {
            watch.Arm(v->GetSession());
            Client(v->GetSession(), CMSG_PETITION_BUY, F::PetitionBuy(low->GetGUID().GetRawValue(), kLowName, 1));
            bool const owned = sPetitionMgr->GetPetitionByOwnerWithType(v->GetGUID(), ARENA_TEAM_CHARTER_2v2_TYPE) != nullptr;
            Line(F::FormatCharter(F::CharterStep::Buy, false, v->GetLevel(), owned, watch.tooLow, Cap()));
            watch.Disarm();
            low->DespawnOrUnsummon();
        }
        else
            notes.push_back("low_summon_refused");

        if (!charterB) { notes.push_back("no_second_charter"); Phase("cleanup"); return; }
        auto* y = Member(1);
        watch.Arm(y->GetSession());
        // run by playerbots, past 0091's scripts
        y->GetSession()->QueuePacket(
            new WorldPacket(ClientPacket(CMSG_PETITION_SIGN, F::PetitionSign(charterB.GetRawValue()))));
        Phase("charter_bot");
    }

    void Cleanup()
    {
        watch.Disarm();
        auto* h = Human();
        if (spec->kind == Kind::Charter)
        {
            if (h)
            {
                if (ArenaTeam* team = sArenaTeamMgr->GetArenaTeamById(h->GetArenaTeamId(0)); team && team->GetName() == kTeamName)
                {
                    team->Disband();
                    delete team;
                }
                for (uint32 type : {uint32(ARENA_TEAM_CHARTER_2v2_TYPE), uint32(ARENA_TEAM_CHARTER_3v3_TYPE)})
                    Player::RemovePetitionsAndSigns(h->GetGUID(), type);
                h->DestroyItemCount(ARENA_TEAM_CHARTER_2v2, 9, true);
                h->DestroyItemCount(ARENA_TEAM_CHARTER_3v3, 9, true);
                if (moneySet)
                    h->SetMoney(money);
            }
            Player::RemovePetitionsAndSigns(members[4], ARENA_TEAM_CHARTER_2v2_TYPE);
            if (auto* v = Member(4))
                v->DestroyItemCount(ARENA_TEAM_CHARTER_2v2, 9, true);
            for (auto* p : Present())
                if (p->GetArenaTeamIdInvited())
                    p->SetArenaTeamIdInvited(0);
        }
        if (spec->kind == Kind::Equip)
            if (auto* p = Member(0))
                p->DestroyItemCount(item, 9, true);
        if (spec->kind == Kind::Lift)
        {
            if (auto* p = Member(0))
            {
                auto* ai = GET_PLAYERBOT_AI(p);
                if (addedStay) ai->ChangeStrategy("-stay", BOT_STATE_NON_COMBAT);
                if (addedPassive) ai->ChangeStrategy("-passive", BOT_STATE_NON_COMBAT);
                ai->SetMaster(nullptr);
            }
            // The group goes first: while she is with him at 85, the follow rule would lift her again.
            for (auto* p : Present())
                if (p->GetGroup() && p->GetGroup()->GetGUID() == group) { p->GetGroup()->Disband(); break; }
        }
        if (loggedIn)
            for (auto* p : Present())
                if (p->GetLevel() != kFixtureLevel)
                    p->GiveLevel(uint8(kFixtureLevel));
        if (spec->kind == Kind::Lift)
        {
            // Neither is saved in Blackrock Caverns, where he would log in to the next stimulus alone in a 645 instance.
            float offset = 0.f;
            for (auto* p : Present())
            {
                if (!p->IsBeingTeleported() && p->GetMapId() != 0)
                    p->TeleportTo(0, HomePoint.GetPositionX() + offset, HomePoint.GetPositionY(),
                        HomePoint.GetPositionZ(), 0.f);
                offset += 1.f;
            }
            Phase("lift_home");
            return;
        }
        Release();
    }

    // The lift's bodies log out once both are back on map 0, or after kHomeMs with a note.
    void LiftHome()
    {
        bool home = true;
        for (ObjectGuid guid : {human, members[0]})
            if (auto* p = ObjectAccessor::FindConnectedPlayer(guid))
                home = home && !p->IsBeingTeleported() && p->GetMapId() == 0;
        if (!home && phaseMs < kHomeMs) return;
        if (!home) notes.push_back("lift_home_unfinished");
        Release();
    }

    void Release()
    {
        for (auto guid : members) Dojo::LogoutRaidFixture(guid);
        if (spec->human && !Dojo::EndHumanFixture(token)) failure += "; human_cleanup_failed";
        Phase("logout");
    }

    void Logout()
    {
        bool online = false;
        for (auto guid : members) online = online || ObjectAccessor::FindConnectedPlayer(guid) != nullptr;
        if (!online) { cleanup = true; active = false; Phase("done"); }
        else if (phaseMs >= kLogoutMs) { failure += "; bot_cleanup_failed"; active = false; Phase("cleanup_failed"); }
    }

    json Status() const
    {
        return {{"kind", "dojo-found"}, {"format", 1}, {"stimulus", spec ? spec->name : ""}, {"token", token},
            {"state", state}, {"failure", failure}, {"notes", notes}, {"lines", lines},
            {"guid", spec && spec->kind == Kind::Regear && !members.empty() ? members[0].GetCounter() : 0},
            {"elapsed_ms", elapsed}, {"cleanup", cleanup}};
    }
};
Trial trial;

class Commands : public CommandScript
{
public:
    Commands() : CommandScript("DojoFoundCommands") { }
    ChatCommandTable GetCommands() const override
    {
        static ChatCommandTable commands{{"start", Start, SEC_CONSOLE, Console::Yes},
            {"finish", Finish, SEC_CONSOLE, Console::Yes}, {"status", Status, SEC_CONSOLE, Console::Yes},
            {"abort", Abort, SEC_CONSOLE, Console::Yes}};
        static ChatCommandTable dojo{{"found", commands}};
        return {{"dojo", dojo}};
    }
    static bool Start(ChatHandler* h, Tail args) { h->SendSysMessage("dojo found: " + trial.Start(std::string(args))); return true; }
    static bool Finish(ChatHandler* h, Tail args) { h->SendSysMessage("dojo found: " + trial.Finish(std::string(args))); return true; }
    static bool Status(ChatHandler* h) { h->SendSysMessage("dojo-found " + trial.Status().dump()); return true; }
    static bool Abort(ChatHandler* h)
    {
        if (trial.active && trial.state != "cleanup" && trial.state != "logout") trial.Fail("aborted");
        h->SendSysMessage("dojo found: cleanup requested");
        return true;
    }
};
class Ticks : public WorldScript
{
public:
    Ticks() : WorldScript("DojoFoundTicks", {WORLDHOOK_ON_UPDATE}) { }
    void OnUpdate(uint32 diff) override { trial.Update(diff); }
};
}
void AddSC_dojo_found_stimulus() { new Commands(); new Ticks(); new Packets(); }
#else
void AddSC_dojo_found_stimulus() { }
#endif
#else
void AddSC_dojo_found_stimulus() { }
#endif
