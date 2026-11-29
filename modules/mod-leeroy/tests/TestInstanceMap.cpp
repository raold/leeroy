// This file is part of leeroy, released under the GNU GPL v2. See LICENSE.
#include "LeeroyInstanceMapPolicy.h"
#include "TestHarness.h"
#include <clocale>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <map>
#include <mutex>
#include <optional>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

using namespace Leeroy::InstanceMap;

namespace
{
std::vector<std::string> Split(std::string const& text, char by)
{
    std::vector<std::string> parts;
    std::string part;
    std::istringstream in(text);
    while (std::getline(in, part, by))
        parts.push_back(part);
    return parts;
}

Where Inside(std::uint64_t session, std::uint32_t mapId, std::uint32_t instanceId, std::uint64_t map = 1)
{
    Where w;
    w.session = session;
    w.guid = 1;
    w.active = true;
    w.map = map;
    w.mapId = mapId;
    w.instanceId = instanceId;
    return w;
}

Where Outside(std::uint64_t session)
{
    Where w;
    w.session = session;
    w.guid = 1;
    return w;
}
}

LEEROY_TEST(InstanceMap_IntervalClampsTo200Through5000)
{
    CHECK_EQ(ClampIntervalMs(0), 200u);
    CHECK_EQ(ClampIntervalMs(199), 200u);
    CHECK_EQ(ClampIntervalMs(200), 200u);
    CHECK_EQ(ClampIntervalMs(kDefaultIntervalMs), 500u);
    CHECK_EQ(ClampIntervalMs(5000), 5000u);
    CHECK_EQ(ClampIntervalMs(5001), 5000u);
    CHECK_EQ(ClampIntervalMs(std::numeric_limits<std::uint32_t>::max()), 5000u);
}

LEEROY_TEST(InstanceMap_DueOverUnevenTicksKeepsTheRateAndNeverBursts)
{
    std::uint32_t acc = 0;
    struct Case { std::uint32_t elapsed; bool due; std::uint32_t left; };
    Case const cases[] = {
        {120, false, 120}, {130, false, 250}, {260, true, 10}, {40, false, 50}, {600, true, 150},
        {10, false, 160}, {490, true, 150}, {5000, true, 150}, {0, false, 150}, {349, false, 499}, {1, true, 0},
    };
    for (Case const& c : cases)
    {
        CHECK_EQ(Due(acc, c.elapsed, 500), c.due);
        CHECK_EQ(acc, c.left);
    }
    std::uint32_t big = 400;
    CHECK(Due(big, std::numeric_limits<std::uint32_t>::max(), 500)); // no overflow
    CHECK(big < 500u);
    std::uint32_t none = 0;
    CHECK(Due(none, 1, 0)); // a zero interval never divides by zero
    CHECK_EQ(none, 0u);
}

LEEROY_TEST(InstanceMap_NumbersHaveOneDecimalRoundedHalfAwayFromZero)
{
    CHECK_EQ(FormatNumber(0.0), std::string("0.0"));
    CHECK_EQ(FormatNumber(-0.0), std::string("0.0"));
    CHECK_EQ(FormatNumber(0.04), std::string("0.0"));
    CHECK_EQ(FormatNumber(-0.04), std::string("0.0"));
    CHECK_EQ(FormatNumber(0.05), std::string("0.1"));
    CHECK_EQ(FormatNumber(-0.05), std::string("-0.1"));          // pinned: half away from zero
    CHECK_EQ(FormatNumber(double(-0.05f)), std::string("-0.1"));
    CHECK_EQ(FormatNumber(0.25), std::string("0.3"));
    CHECK_EQ(FormatNumber(-0.25), std::string("-0.3"));
    CHECK_EQ(FormatNumber(1.25), std::string("1.3"));
    CHECK_EQ(FormatNumber(-1.25), std::string("-1.3"));
    CHECK_EQ(FormatNumber(-0.75), std::string("-0.8"));
    CHECK_EQ(FormatNumber(3.0), std::string("3.0"));
    CHECK_EQ(FormatNumber(-102.0), std::string("-102.0"));
    CHECK_EQ(FormatNumber(1234.56), std::string("1234.6"));
    CHECK_EQ(FormatNumber(-17066.66), std::string("-17066.7"));
    CHECK_EQ(FormatNumber(4294967295.0), std::string("4294967295.0"));
    CHECK_EQ(FormatNumber(std::nan("")), std::string("0.0"));
    CHECK_EQ(FormatNumber(std::numeric_limits<double>::infinity()), std::string("0.0"));
    CHECK_EQ(FormatNumber(-std::numeric_limits<double>::infinity()), std::string("0.0"));
}

LEEROY_TEST(InstanceMap_NumbersIgnoreACommaDecimalLocale)
{
    std::string const saved = std::setlocale(LC_ALL, nullptr);
    bool switched = false;
    for (char const* name : {"de-DE", "de_DE.UTF-8", "de_DE.utf8", "de_DE", "German_Germany.1252", "fr_FR.UTF-8"})
        if (std::setlocale(LC_ALL, name))
        {
            switched = true;
            break;
        }
    if (switched)
    {
        std::ostringstream probe;
        std::lconv const* conv = std::localeconv();
        probe << (conv && conv->decimal_point ? conv->decimal_point : ".");
        CHECK_EQ(probe.str(), std::string(",")); // the probe really is a comma locale
    }
    CHECK_EQ(FormatNumber(-1.5), std::string("-1.5"));
    CHECK_EQ(FormatSelf(2, 409, 1073.25f, -488.75f, 12.5f), std::string("P 2 409 1073.3 -488.8 12.5"));
    std::setlocale(LC_ALL, saved.c_str());
}

LEEROY_TEST(InstanceMap_SelfMessage)
{
    CHECK_EQ(FormatSelf(7, 409, 1073.25f, -488.75f, -102.0f), std::string("P 7 409 1073.3 -488.8 -102.0"));
    CHECK_EQ(FormatSelf(0xFFFFFFFFu, 189, 0.0f, -0.0f, -0.04f), std::string("P 4294967295 189 0.0 0.0 0.0"));
    CHECK_EQ(AddonText("P 1 409 0.0 0.0 0.0"), std::string("LIM1\tP 1 409 0.0 0.0 0.0"));
    CHECK(AddonText(FormatSelf(0xFFFFFFFFu, 0xFFFFFFFFu, -17066.66f, -17066.66f, -17066.66f)).size() <= kMaxTextBytes);
}

LEEROY_TEST(InstanceMap_GroupEmptyGivesNoMessage)
{
    CHECK(FormatGroup(5, {}).empty());
}

LEEROY_TEST(InstanceMap_GroupEntries)
{
    std::vector<GroupEntry> const members = {{12, 1.0f, -2.0f, false}, {13, -0.04f, 0.25f, true}};
    auto const bodies = FormatGroup(3, members);
    CHECK_EQ(bodies.size(), std::size_t(1));
    if (!bodies.empty())
        CHECK_EQ(bodies[0], std::string("G 3 12,1.0,-2.0,0;13,0.0,0.3,1"));
}

LEEROY_TEST(InstanceMap_GroupFillsABodyToExactly254Bytes)
{
    // Each entry is 40 bytes ("1000000000,-1234567936.0,-1234567936.0,0", exact in a float). Six with their five
    // separators and "G 1 " make a 249-byte body, 254 with "LIM1\t": the limit itself. A seventh starts a new body.
    std::vector<GroupEntry> members;
    for (std::uint32_t i = 0; i < 7; ++i)
        members.push_back({1000000000u + i, -1234567936.0f, -1234567936.0f, false});
    auto const bodies = FormatGroup(1, members);
    CHECK_EQ(bodies.size(), std::size_t(2));
    if (bodies.size() != 2)
        return;
    CHECK_EQ(AddonText(bodies[0]).size(), kMaxTextBytes);
    CHECK_EQ(Split(bodies[0].substr(4), ';').size(), std::size_t(6));
    CHECK_EQ(bodies[1], std::string("G 1 1000000006,-1234567936.0,-1234567936.0,0"));
}

LEEROY_TEST(InstanceMap_FortyMembersPackGreedilyWithEveryGuidOnce)
{
    std::vector<GroupEntry> members;
    for (std::uint32_t i = 0; i < 40; ++i)
        members.push_back({4294967295u - i, -17066.66f, -17066.66f + float(i), i % 3 == 0});
    std::uint32_t const tick = 4294967295u;
    auto const bodies = FormatGroup(tick, members);
    CHECK(bodies.size() > 1u);
    std::string const header = "G 4294967295 ";
    std::map<std::uint32_t, int> seen;
    for (std::size_t b = 0; b < bodies.size(); ++b)
    {
        std::string const& body = bodies[b];
        CHECK(AddonText(body).size() <= kMaxTextBytes);
        CHECK(body.rfind(header, 0) == 0);
        auto const entries = Split(body.substr(header.size()), ';');
        CHECK(!entries.empty());
        for (std::string const& entry : entries)
        {
            auto const fields = Split(entry, ',');
            CHECK_EQ(fields.size(), std::size_t(4)); // never split across bodies
            if (fields.size() != 4)
                continue;
            std::uint32_t const guid = std::uint32_t(std::stoul(fields[0]));
            ++seen[guid];
            CHECK_EQ(fields[1], std::string("-17066.7"));
            CHECK_EQ(fields[3], std::string((4294967295u - guid) % 3 == 0 ? "1" : "0"));
        }
        // Greedy: the next body's first entry would not have fitted in this one.
        if (b + 1 < bodies.size())
        {
            std::string const next = Split(bodies[b + 1].substr(header.size()), ';').front();
            CHECK(AddonText(body).size() + 1 + next.size() > kMaxTextBytes);
        }
    }
    CHECK_EQ(seen.size(), std::size_t(40));
    for (auto const& [guid, count] : seen)
    {
        CHECK(guid > 4294967295u - 40u);
        CHECK_EQ(count, 1);
    }
}

LEEROY_TEST(InstanceMap_StepSendsAtOnceOnEnteringThenEachInterval)
{
    FeedState s;
    CHECK(!Step(s, Outside(9), 100, 500));
    CHECK_EQ(Step(s, Inside(9, 409, 4), 0, 500).value_or(0), 1u);   // at once, whatever elapsed
    CHECK(!Step(s, Inside(9, 409, 4), 120, 500));
    CHECK(!Step(s, Inside(9, 409, 4), 300, 500));
    CHECK_EQ(Step(s, Inside(9, 409, 4), 90, 500).value_or(0), 2u);   // 510: 10 carries
    CHECK(!Step(s, Inside(9, 409, 4), 489, 500));
    CHECK_EQ(Step(s, Inside(9, 409, 4), 3000, 500).value_or(0), 3u);
    CHECK(!Step(s, Inside(9, 409, 4), 0, 500));                      // a stall sends once
    CHECK_EQ(s.accumulatedMs, 499u);
    CHECK_EQ(Step(s, Inside(9, 409, 4), 1, 500).value_or(0), 4u);
}

LEEROY_TEST(InstanceMap_StepLeavingResetsTheInstanceButNotTheTick)
{
    FeedState s;
    CHECK_EQ(Step(s, Inside(9, 409, 4), 0, 500).value_or(0), 1u);
    CHECK(!Step(s, Inside(9, 409, 4), 400, 500));
    CHECK(!Step(s, Outside(9), 400, 500));
    CHECK(!s.inside);
    CHECK_EQ(s.accumulatedMs, 0u);
    CHECK_EQ(Step(s, Inside(9, 409, 4), 0, 500).value_or(0), 2u);   // the same instance again: at once
    CHECK(!Step(s, Inside(9, 409, 4), 499, 500));
}

LEEROY_TEST(InstanceMap_StepAnotherInstanceSendsAtOnce)
{
    FeedState s;
    CHECK_EQ(Step(s, Inside(9, 409, 4), 0, 500).value_or(0), 1u);
    CHECK_EQ(Step(s, Inside(9, 409, 5), 10, 500).value_or(0), 2u);   // another instance of the map
    CHECK_EQ(Step(s, Inside(9, 249, 5), 10, 500).value_or(0), 3u);   // another map
    CHECK_EQ(Step(s, Inside(9, 249, 5, 2), 10, 500).value_or(0), 4u); // another Map object, ids reused
    CHECK(!Step(s, Inside(9, 249, 5, 2), 10, 500));
}

LEEROY_TEST(InstanceMap_StepNewLoginStartsOver)
{
    FeedState s;
    CHECK_EQ(Step(s, Inside(9, 409, 4), 0, 500).value_or(0), 1u);
    CHECK_EQ(Step(s, Inside(9, 409, 4), 500, 500).value_or(0), 2u);
    CHECK_EQ(Step(s, Inside(10, 409, 4), 0, 500).value_or(0), 1u);  // a new session: tick and timer from scratch
    Where other = Inside(10, 409, 4);
    other.guid = 2;
    CHECK_EQ(Step(s, other, 0, 500).value_or(0), 1u);               // another character
}

LEEROY_TEST(InstanceMap_StepTickWraps)
{
    FeedState s;
    s.session = 9;
    s.guid = 1;
    s.tick = 0xFFFFFFFEu;
    CHECK_EQ(Step(s, Inside(9, 409, 4), 0, 500).value_or(0), 0xFFFFFFFFu);
    auto const wrapped = Step(s, Inside(9, 409, 4), 500, 500);
    CHECK(wrapped.has_value());
    CHECK_EQ(wrapped.value_or(7), 0u);
}

// The script itself, compiled against strict fakes of the core.
namespace InstanceMapTest
{
using uint8 = std::uint8_t;
using uint16 = std::uint16_t;
using uint32 = std::uint32_t;
enum ChatMsg { CHAT_MSG_SAY = 0x01, CHAT_MSG_WHISPER = 0x07 };
enum Language : std::uint32_t { LANG_UNIVERSAL = 0, LANG_ADDON = 0xFFFFFFFF };
enum PlayerHook { PLAYERHOOK_ON_LEVEL_CHANGED = 3, PLAYERHOOK_ON_UPDATE = 17 };
enum Opcode { NULL_OPCODE = 0, SMSG_MESSAGECHAT = 0x096, SMSG_GM_MESSAGECHAT = 0x3B3 };
enum class Overload { None, Guid, Object };

struct WorldObject
{
    virtual ~WorldObject() = default;
};
struct ObjectGuid
{
    uint32 low = 0;
    uint32 GetCounter() const { return low; }
};
struct WorldPacket
{
    Opcode opcode = NULL_OPCODE;
    Overload overload = Overload::None;
    ChatMsg type = CHAT_MSG_SAY;
    Language language = LANG_UNIVERSAL;
    uint32 senderGuid = 0;
    uint32 receiverGuid = 0;
    std::string senderName;
    std::string receiverName;
    uint8 chatTag = 0xFF;
    bool gm = true;
    std::string text;
};
// Both of the core's overloads (Chat.h): the object one flags a sender with GM chat permission, as Chat.cpp does.
struct ChatHandler
{
    static std::size_t BuildChatPacket(WorldPacket& data, ChatMsg chatType, Language language, ObjectGuid senderGUID,
        ObjectGuid receiverGUID, std::string_view message, uint8 chatTag, std::string const& senderName = "",
        std::string const& receiverName = "", uint32 = 0, bool gmMessage = false, std::string const& = "")
    {
        data.opcode = gmMessage ? SMSG_GM_MESSAGECHAT : SMSG_MESSAGECHAT;
        data.overload = Overload::Guid;
        data.type = chatType;
        data.language = language;
        data.senderGuid = senderGUID.GetCounter();
        data.receiverGuid = receiverGUID.GetCounter();
        data.senderName = senderName;
        data.receiverName = receiverName;
        data.chatTag = chatTag;
        data.gm = gmMessage;
        data.text = std::string(message);
        return 0;
    }
    static std::size_t BuildChatPacket(WorldPacket& data, ChatMsg chatType, Language language,
        WorldObject const* sender, WorldObject const* receiver, std::string_view message, uint32 = 0,
        std::string const& = "", int = 0);
};
struct WorldSession { int unused = 0; };
struct Map
{
    uint32 id = 409;
    uint32 instance = 4;
    bool dungeon = true;
    uint32 GetId() const { return id; }
    uint32 GetInstanceId() const { return instance; }
    bool IsDungeon() const { return dungeon; }
};
Map const* updating = nullptr; // the map whose thread runs the update
struct Player;
struct GroupReference
{
    Player* source = nullptr;
    GroupReference* following = nullptr;
    GroupReference* next() { return following; }
    Player* GetSource() const { return source; }
};
struct Group
{
    std::vector<GroupReference> refs;
    GroupReference* GetFirstMember() { return refs.empty() ? nullptr : &refs.front(); }
};
struct Player : WorldObject
{
    uint32 guid = 0;
    WorldSession* session = nullptr;
    Map* map = nullptr;
    bool inWorld = true;
    bool alive = true;
    float x = 0, y = 0, z = 0;
    Group* group = nullptr;
    std::string name = "Leeroy";
    bool gmChat = true; // the owner is a GM
    mutable std::vector<WorldPacket> received;

    // Only a player on the updating map may be read: another map's thread owns the rest.
    void Owned() const { CHECK(inWorld && map && map == updating); }
    ObjectGuid GetGUID() const { return {guid}; }
    std::string const& GetName() const { return name; }
    WorldSession* GetSession() const { return session; }
    bool IsInWorld() const { return inWorld; }
    Map* FindMap() const { return map; }
    Map* GetMap() const { CHECK(map != nullptr); return map; }
    float GetPositionX() const { Owned(); return x; }
    float GetPositionY() const { Owned(); return y; }
    float GetPositionZ() const { Owned(); return z; }
    bool IsAlive() const { Owned(); return alive; }
    Group* GetGroup() { return group; }
    void SendDirectMessage(WorldPacket const* data) const { received.push_back(*data); }
};
std::size_t ChatHandler::BuildChatPacket(WorldPacket& data, ChatMsg chatType, Language language,
    WorldObject const* sender, WorldObject const* receiver, std::string_view message, uint32, std::string const&, int)
{
    auto const* from = dynamic_cast<Player const*>(sender);
    auto const* to = dynamic_cast<Player const*>(receiver);
    BuildChatPacket(data, chatType, language, from ? from->GetGUID() : ObjectGuid{}, to ? to->GetGUID() : ObjectGuid{},
        message, 0, from ? from->name : "", to ? to->name : "", 0, from && from->gmChat);
    data.overload = Overload::Object;
    return 0;
}
struct PlayerScript
{
    PlayerScript(char const*, std::vector<uint16> hooks)
    {
        CHECK(hooks == std::vector<uint16>{PLAYERHOOK_ON_UPDATE});
    }
    virtual ~PlayerScript() = default;
    virtual void OnPlayerUpdate(Player*, uint32) { }
};
struct LeeroyModule
{
    bool enabled = true;
    bool mapEnabled = true;
    uint32 human = 1;
    uint32 interval = 500;
    static LeeroyModule& Instance()
    {
        static LeeroyModule module;
        return module;
    }
    bool Enabled() const { return enabled; }
    uint32 HumanGuid() const { return human; }
    bool InstanceMapEnabled() const { return mapEnabled; }
    uint32 InstanceMapIntervalMs() const { return interval; }
};

using namespace ::Leeroy::InstanceMap;
#include "InstanceMap.inc"

struct Rig
{
    WorldSession session;
    Map mc;            // Molten Core, instance 4
    Map otherMc;       // another Molten Core instance
    Map city;
    Player him, healer, tank, away, loading;
    Group group;
    Leeroy::InstanceMap::FeedScript hook;

    Rig() : hook()
    {
        LeeroyModule::Instance() = LeeroyModule{};
        otherMc.instance = 5;
        city.id = 0;
        city.instance = 0;
        city.dungeon = false;
        him.guid = 1;
        him.session = &session;
        him.map = &mc;
        him.x = 1073.25f; him.y = -488.75f; him.z = -102.0f;
        healer.guid = 77; healer.map = &mc; healer.x = 1070.0f; healer.y = -490.04f;
        tank.guid = 78; tank.map = &mc; tank.x = 1100.0f; tank.y = -500.0f; tank.alive = false;
        away.guid = 79; away.map = &otherMc;
        loading.guid = 80; loading.map = &mc; loading.inWorld = false;
        for (Player* p : {&him, &healer, &away, &tank, &loading})
        {
            p->group = &group;
            group.refs.push_back({p, nullptr});
        }
        for (std::size_t i = 0; i + 1 < group.refs.size(); ++i)
            group.refs[i].following = &group.refs[i + 1];
    }
    void Update(Player& who, uint32 diff)
    {
        updating = who.map;
        hook.OnPlayerUpdate(&who, diff);
        updating = nullptr;
    }
    std::vector<std::string> Texts() const
    {
        std::vector<std::string> texts;
        for (WorldPacket const& p : him.received)
            texts.push_back(p.text);
        return texts;
    }
};
}

LEEROY_TEST(InstanceMapScript_SendsHimHisPositionThenHisGroupOnThisMapOnly)
{
    using namespace InstanceMapTest;
    Rig rig;
    rig.Update(rig.him, 16);
    auto const texts = rig.Texts();
    CHECK_EQ(texts.size(), std::size_t(2));
    if (texts.size() != 2)
        return;
    CHECK_EQ(texts[0], std::string("LIM1\tP 1 409 1073.3 -488.8 -102.0"));
    CHECK_EQ(texts[1], std::string("LIM1\tG 1 77,1070.0,-490.0,0;78,1100.0,-500.0,1"));
    for (WorldPacket const& p : rig.him.received)
    {
        CHECK(p.type == CHAT_MSG_WHISPER);
        CHECK(p.language == LANG_ADDON);
        CHECK_EQ(p.senderGuid, 1u);
        CHECK_EQ(p.receiverGuid, 1u);
    }
    CHECK(rig.healer.received.empty());
}

LEEROY_TEST(InstanceMapScript_AGmOwnerStillGetsPlainChatPackets)
{
    using namespace InstanceMapTest;
    Rig rig;
    CHECK(rig.him.gmChat);
    // The fake's object overload behaves as the core's: his GM permission would make it a GM message.
    WorldPacket probe;
    ChatHandler::BuildChatPacket(probe, CHAT_MSG_WHISPER, LANG_ADDON, &rig.him, &rig.him, "x");
    CHECK(probe.opcode == SMSG_GM_MESSAGECHAT);

    rig.Update(rig.him, 16);
    CHECK_EQ(rig.him.received.size(), std::size_t(2));
    for (WorldPacket const& p : rig.him.received)
    {
        CHECK(p.overload == Overload::Guid);
        CHECK(p.opcode == SMSG_MESSAGECHAT);
        CHECK(!p.gm);
        CHECK_EQ(int(p.chatTag), 0);
        CHECK_EQ(p.senderName, std::string("Leeroy"));
        CHECK_EQ(p.receiverName, std::string("Leeroy"));
    }
}

LEEROY_TEST(InstanceMapScript_FollowsTheIntervalFromTheModule)
{
    using namespace InstanceMapTest;
    Rig rig;
    LeeroyModule::Instance().interval = 1000;
    rig.Update(rig.him, 16);
    rig.him.received.clear();
    rig.Update(rig.him, 600);
    CHECK(rig.him.received.empty());
    rig.Update(rig.him, 400);
    auto const texts = rig.Texts();
    CHECK_EQ(texts.size(), std::size_t(2));
    if (!texts.empty())
        CHECK_EQ(texts[0], std::string("LIM1\tP 2 409 1073.3 -488.8 -102.0"));
}

LEEROY_TEST(InstanceMapScript_NoGroupSendsOnlyHisPosition)
{
    using namespace InstanceMapTest;
    Rig rig;
    rig.him.group = nullptr;
    rig.Update(rig.him, 16);
    CHECK_EQ(rig.Texts().size(), std::size_t(1));
}

LEEROY_TEST(InstanceMapScript_AloneOnTheMapSendsNoGroupMessage)
{
    using namespace InstanceMapTest;
    Rig rig;
    rig.healer.map = &rig.otherMc;
    rig.tank.map = &rig.city;
    rig.Update(rig.him, 16);
    auto const texts = rig.Texts();
    CHECK_EQ(texts.size(), std::size_t(1));
    if (!texts.empty())
        CHECK(texts[0].rfind("LIM1\tP 1 ", 0) == 0);
}

LEEROY_TEST(InstanceMapScript_OnlyHeIsFed)
{
    using namespace InstanceMapTest;
    Rig rig;
    rig.Update(rig.healer, 16);
    rig.Update(rig.tank, 16);
    CHECK(rig.healer.received.empty());
    CHECK(rig.tank.received.empty());
    CHECK(rig.him.received.empty());
}

LEEROY_TEST(InstanceMapScript_NothingOutsideDungeonsOrWithTheSwitchesOff)
{
    using namespace InstanceMapTest;
    {
        Rig rig;
        rig.him.map = &rig.city;
        rig.Update(rig.him, 16);
        CHECK(rig.him.received.empty());
    }
    {
        Rig rig;
        LeeroyModule::Instance().mapEnabled = false;
        rig.Update(rig.him, 16);
        rig.Update(rig.him, 5000);
        CHECK(rig.him.received.empty());
    }
    {
        Rig rig;
        LeeroyModule::Instance().enabled = false;
        rig.Update(rig.him, 16);
        CHECK(rig.him.received.empty());
    }
    {
        Rig rig;
        rig.him.inWorld = false;
        rig.Update(rig.him, 16);
        CHECK(rig.him.received.empty());
    }
}

LEEROY_TEST(InstanceMapScript_LeavingStopsAndEnteringAnotherInstanceStartsAtOnce)
{
    using namespace InstanceMapTest;
    Rig rig;
    rig.Update(rig.him, 16);
    rig.him.map = &rig.city;
    rig.him.received.clear();
    rig.Update(rig.him, 5000);
    CHECK(rig.him.received.empty());
    rig.him.map = &rig.otherMc; // the away member's instance
    rig.Update(rig.him, 16);
    auto const texts = rig.Texts();
    CHECK_EQ(texts.size(), std::size_t(2));
    if (texts.size() == 2)
    {
        CHECK(texts[0].rfind("LIM1\tP 2 409 ", 0) == 0);
        CHECK_EQ(texts[1], std::string("LIM1\tG 2 79,0.0,0.0,0"));
    }
}
