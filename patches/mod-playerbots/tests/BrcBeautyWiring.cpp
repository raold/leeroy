// Patch 0114: the wiring of Beauty's spread, compiled from the applied module with fake game boundaries: who is looked
// at, which spots a wall or an earlier order rules out, the switch and the line in the log. Every failing check prints.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#include "BRCBeautySpread.h"
#include "BRCRules.h"

using uint32 = std::uint32_t;
using uint64 = std::uint64_t;

namespace
{
int failed = 0;
void check(bool pass, std::string const& what)
{
    if (pass)
        return;
    std::cerr << "brc beauty wiring regression: " << what << "\n";
    ++failed;
}
bool same(float a, float b) { return std::fabs(a - b) < 0.06f; }

std::vector<std::string> logged;
void Fill(std::ostringstream& out, std::string const& format, std::size_t at) { out << format.substr(at); }
template <typename First, typename... Rest>
void Fill(std::ostringstream& out, std::string const& format, std::size_t at, First const& first, Rest const&... rest)
{
    std::size_t const open = format.find('{', at);
    std::size_t const close = format.find('}', open);
    out << format.substr(at, open - at);
    std::ostringstream value;
    if (format.compare(open, close - open + 1, "{:.1f}") == 0)
    {
        value.setf(std::ios::fixed);
        value.precision(1);
    }
    value << first;
    out << value.str();
    Fill(out, format, close + 1, rest...);
}
template <typename... Args>
void Log(std::string const& filter, std::string const& format, Args const&... args)
{
    std::ostringstream out;
    Fill(out, format, 0, args...);
    logged.push_back(filter + ": " + out.str());
}
}  // namespace
#define LOG_INFO(filter, ...) Log(filter, __VA_ARGS__)

enum BlackrockCavernsIds : uint32
{
    BRC_MAP_ID = 645,
    NPC_BEAUTY = 39700
};
float const BEAUTY_SPREAD = 8.0f;

struct Position
{
    float x = 0.0f, y = 0.0f, z = 0.0f;
    Position() = default;
    Position(float atX, float atY, float atZ) : x(atX), y(atY), z(atZ) {}
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
};
// A one-liner in the module, so it is faked rather than extracted.
BrcRules::Point PointOf(Position const& at) { return { at.x, at.y }; }

struct ObjectGuid
{
    uint64 raw = 0;
    uint64 GetRawValue() const { return raw; }
    uint64 GetCounter() const { return raw; }
};
struct Creature
{
    Position at;
    Position const& GetPosition() const { return at; }
};
struct Player;
// Everything past x = wall is rock. The game cuts such a way short and still calls it good.
struct Map
{
    float wall = 1000.0f;
    float reach = 1000.0f;  // a ring of rock this far around the bot
    bool closed = false;    // rock on every side
    int asked = 0;
    bool CheckCollisionAndGetValidCoords(Player const* /*source*/, float fromX, float fromY, float /*fromZ*/, float& x,
                                         float& y, float& z)
    {
        ++asked;
        if (std::fabs(z - 75.0f) > 10.0f)
            return false;  // no floor near the height it is asked for
        z = 75.0f;
        // Asked again for where it ended, it ends there: MoveToSpot does ask again.
        float const way = std::hypot(x - fromX, y - fromY);
        if (way > reach)
        {
            x = fromX + (x - fromX) / way * reach;
            y = fromY + (y - fromY) / way * reach;
        }
        if (closed)
        {
            x = fromX;
            y = fromY;
            return true;
        }
        if (x <= wall)
            return true;
        y = fromY + (y - fromY) * (wall - fromX) / (x - fromX);
        x = wall;
        return true;
    }
};
struct PlayerbotAI
{
    static bool IsTank(Player* player);
    static bool IsHeal(Player* player);
    static bool IsRanged(Player* player);
};
struct Group;
enum class Role
{
    Tank,
    Healer,
    Ranged,
    Melee
};
struct Player
{
    ObjectGuid guid;
    Role role = Role::Ranged;
    Position at;
    bool alive = true;
    bool person = false;
    bool hidden = false;  // behind a wall, for everyone
    float corner = 1000.0f;  // it doesn't see a spot past y = corner
    mutable std::vector<float> askedAt;  // the heights of the spots it was asked to see
    uint32 mapId = BRC_MAP_ID;
    Map* map = nullptr;
    Group* group = nullptr;
    PlayerbotAI ai;

    bool IsAlive() const { return alive; }
    uint32 GetMapId() const { return mapId; }
    uint32 GetInstanceId() const { return 7; }
    Map* GetMap() const { return map; }
    Group* GetGroup() const { return group; }
    ObjectGuid GetGUID() const { return guid; }
    Position const& GetPosition() const { return at; }
    float GetPositionX() const { return at.x; }
    float GetPositionY() const { return at.y; }
    float GetPositionZ() const { return at.z; }
    float GetExactDist2d(Player const* other) const { return std::hypot(at.x - other->at.x, at.y - other->at.y); }
    bool IsWithinLOSInMap(Player const* other) const { return !other->hidden; }
    bool IsWithinLOS(float /*x*/, float y, float z) const
    {
        askedAt.push_back(z);
        return !hidden && y <= corner;
    }
};
bool PlayerbotAI::IsTank(Player* player) { return player->role == Role::Tank; }
bool PlayerbotAI::IsHeal(Player* player) { return player->role == Role::Healer; }
bool PlayerbotAI::IsRanged(Player* player) { return player->role == Role::Ranged || player->role == Role::Healer; }
#define GET_PLAYERBOT_AI(player) ((player)->person ? nullptr : &(player)->ai)

struct GroupReference
{
    Player* player = nullptr;
    GroupReference* after = nullptr;
    Player* GetSource() const { return player; }
    GroupReference* next() const { return after; }
};
struct Group
{
    std::vector<GroupReference> members;
    GroupReference* GetFirstMember() { return members.empty() ? nullptr : &members.front(); }
};

struct FakeConfig
{
    bool BrcBeautySpreadNearTank = true;
    float HealDistance = 38.5f;
} sPlayerbotAIConfig;

Creature* beautyNow = nullptr;
Creature* BrcEngagedBoss(Player* /*bot*/, uint32 entry) { return entry == NPC_BEAUTY ? beautyNow : nullptr; }

struct Event
{
};
enum class MovementPriority
{
    MOVEMENT_IDLE,
    MOVEMENT_WANDER,
    MOVEMENT_NORMAL,
    MOVEMENT_COMBAT,
    MOVEMENT_FORCED
};
struct Order
{
    float x, y, z;
    MovementPriority priority;
};
struct StepAway
{
};
// The core's two refusals: the same spot for 5 s, and any other while an earlier order should still be under way.
struct MovementAction
{
    Player* bot = nullptr;
    int nowMs = 100000;
    int orderedMs = 0;
    int delayMs = 0;
    std::vector<Order> orders;
    std::vector<float> fromGroup;

    bool IsWaitingForLastMove(MovementPriority priority)
    {
        return !orders.empty() && priority <= orders.back().priority && orderedMs + delayMs > nowMs;
    }
    bool MoveTo(uint32 /*mapId*/, float x, float y, float z, bool /*idle*/, bool /*react*/, bool /*normal*/,
                bool /*exact*/, MovementPriority priority)
    {
        if (!orders.empty() && orderedMs + 5000 >= nowMs && std::fabs(orders.back().x - x) < 0.01f &&
            std::fabs(orders.back().y - y) < 0.01f)
            return false;
        if (IsWaitingForLastMove(priority))
            return false;
        orders.push_back({ x, y, z, priority });
        orderedMs = nowMs;
        delayMs = 1200;
        return true;
    }
    bool KeepsTheFloor(float, float, float, StepAway&) { return true; }
    bool MoveFromGroup(float yards)
    {
        fromGroup.push_back(yards);
        return true;
    }
};
struct BrcMovementAction : MovementAction
{
    bool MoveToSpot(Position const& to, StepAway* away = nullptr);
};
struct BrcBeautySpreadAction : BrcMovementAction
{
    bool Execute(Event event);
};

bool BrcBeautyCrowded(Player* bot);
BrcRules::SpreadScene BrcBeautyScene(Player* bot);
bool BrcFreeSpot(Player* bot, BrcRules::Point spot, Position& to);

#include "BrcBeamFreeSpot.inc"
#include "BrcBeautyCrowded.inc"
#include "BrcBeautyFreeSpot.inc"
#include "BrcBeautyScene.inc"
#include "BrcMoveToSpot.inc"
#include "BrcBeautySpreadExecute.inc"

namespace
{
// Beauty at (0, 0) with the tank in front of her; the hunter 20 yd out, and the warlock 3 yd nearer to her.
struct Pull
{
    Map map;
    Creature beauty;
    Player tank, healer, hunter, warlock;
    Group group;
    BrcBeautySpreadAction action;

    Pull()
    {
        logged.clear();
        sPlayerbotAIConfig = FakeConfig();
        beautyNow = &beauty;
        uint64 guid = 0;
        auto const put = [&](Player& player, Role role, float x, float y)
        {
            player.guid.raw = ++guid;
            player.role = role;
            player.at = { x, y, 70.0f };
            player.map = &map;
            player.group = &group;
        };
        put(tank, Role::Tank, 3.0f, 0.0f);
        put(healer, Role::Healer, 20.0f, -20.0f);
        put(hunter, Role::Ranged, 20.0f, 0.0f);
        put(warlock, Role::Ranged, 17.0f, 0.0f);
        for (Player* player : { &tank, &healer, &hunter, &warlock })
            group.members.push_back({ player, nullptr });
        for (std::size_t i = 1; i < group.members.size(); ++i)
            group.members[i - 1].after = &group.members[i];
        action.bot = &hunter;
    }
    bool Decides() { return action.Execute(Event()); }
    bool Went(float x, float y) const
    {
        return !action.orders.empty() && same(action.orders.back().x, x) && same(action.orders.back().y, y);
    }
};
}  // namespace

int main()
{
    {
        Pull pull;
        bool const went = pull.Decides();
        check(went && pull.action.orders.size() == 1 && pull.Went(26.0f, 0.0f) && pull.action.fromGroup.empty(),
              "one order, straight away from the nearest");
        check(!pull.action.orders.empty() && pull.action.orders.back().priority == MovementPriority::MOVEMENT_COMBAT &&
                  pull.action.orders.back().z == 75.0f,
              "a combat move, on the ground there");
        std::string const line = "playerbots: brc_beauty_spread instance=7 bot=3 to_yd=9.0 tank_yd=23.0 tried=1";
        check(logged == std::vector<std::string>{ line }, "one line for it");
    }
    {
        Pull pull;
        sPlayerbotAIConfig.BrcBeautySpreadNearTank = false;
        bool const went = pull.Decides();
        check(went && pull.action.orders.empty() && pull.action.fromGroup == std::vector<float>{ 8.0f } &&
                  pull.map.asked == 0 && logged.empty(),
              "switched off: stock's step from the group, as before 0114");
    }
    {
        Pull pull;
        pull.warlock.at.x = 10.0f;
        check(!pull.Decides() && pull.action.orders.empty() && pull.action.fromGroup.empty(), "with room it stays");
        pull.warlock.at.x = 17.0f;
        beautyNow = nullptr;
        check(!pull.Decides() && pull.action.orders.empty() && pull.action.fromGroup.empty(), "and without Beauty");
    }

    // Walls.
    {
        Pull pull;
        pull.map.wall = 23.0f;
        bool const went = pull.Decides();
        check(went && pull.action.orders.size() == 1 && pull.action.orders.back().x <= 23.0f &&
                  std::fabs(pull.action.orders.back().y) > 4.0f,
              "a wall straight on: the next way that is free");
        check(logged.size() == 1 && logged.front().find("tried=1") == std::string::npos, "and the line says so");
    }
    {
        Pull pull;
        pull.map.reach = 5.5f;
        check(pull.Decides() && pull.Went(25.5f, 0.0f) && logged.size() == 1 &&
                  logged.front().find("to_yd=8.5 tank_yd=22.5 tried=1") != std::string::npos,
              "a way that ends half a yard short: the line tells of its end, not of the spot");
    }
    // Too far out to go farther: only two spots are left, back past the warlock, each with 0.07 yd more room. Where the
    // way ends short of them there is 0.23 yd less than now.
    for (float const reach : { 4.0f, 3.1f })
    {
        Pull pull;
        pull.warlock.at.x = 35.0f;
        pull.hunter.at.x = 40.0f;
        pull.map.reach = reach;
        bool const went = pull.Decides();
        if (reach == 4.0f)
            check(went && pull.action.orders.size() == 1, "a spot with a little more room is taken");
        else
            check(!went && pull.action.orders.empty() && logged.empty() && pull.map.asked == 2,
                  "but not where the way to it ends with less room than now");
    }
    {
        Pull pull;
        pull.map.closed = true;
        check(!pull.Decides() && pull.action.orders.empty() && logged.empty() && pull.map.asked > 1,
              "walls all round: it stays, and the rules below get their turn");
    }

    // An order it gave before.
    {
        Pull pull;
        pull.Decides();
        int const asked = pull.map.asked;
        pull.action.nowMs += 600;
        check(!pull.Decides() && pull.action.orders.size() == 1 && pull.map.asked == asked,
              "on its way: no second order, and none looked for");
        pull.action.nowMs += 900;
        check(pull.Decides() && pull.action.orders.size() == 2 && !pull.Went(26.0f, 0.0f),
              "it didn't get there: the next way, though the core refuses the first for 5 s");
    }

    // Who is looked at.
    {
        Pull pull;
        pull.action.bot = &pull.healer;
        pull.healer.at = { 20.0f, 4.0f, 70.0f };
        pull.warlock.at = { 40.0f, 0.0f, 70.0f };
        check(!pull.Decides() && pull.action.orders.empty(), "the healer stays beside a bot that deals from range");
        pull.hunter.person = true;
        check(pull.Decides(), "beside a person it goes");
        pull.action = BrcBeautySpreadAction();
        pull.action.bot = &pull.healer;
        pull.hunter.person = false;
        pull.hunter.role = Role::Melee;
        check(pull.Decides(), "and beside a melee bot");
        pull.action = BrcBeautySpreadAction();
        pull.action.bot = &pull.healer;
        pull.hunter.role = Role::Healer;
        check(pull.Decides(), "and beside another healer, who waits for it as well");
    }

    // A healer that sees the tank keeps it in sight. The hunter is a melee bot here, 4 yd south of the healer.
    {
        Pull pull;
        pull.action.bot = &pull.healer;
        pull.healer.at = { 20.0f, 4.0f, 70.0f };
        pull.hunter.role = Role::Melee;
        pull.warlock.at = { 40.0f, 0.0f, 70.0f };
        pull.tank.corner = 6.0f;
        pull.warlock.corner = -1000.0f;  // only the tank's sight counts
        check(pull.Decides() && pull.action.orders.back().y <= 6.0f, "round a corner the healer would lose the tank");
        check(!pull.tank.askedAt.empty() && pull.tank.askedAt.back() == 75.0f, "asked at the ground there");
        pull.action = BrcBeautySpreadAction();
        pull.action.bot = &pull.healer;
        pull.tank.corner = -1000.0f;
        check(!pull.Decides() && pull.action.orders.empty(), "with no spot in the tank's sight it stays");
        pull.action = BrcBeautySpreadAction();
        pull.action.bot = &pull.healer;
        pull.tank.hidden = true;
        check(pull.Decides(), "a healer that doesn't see the tank now isn't held by that");
        pull.action = BrcBeautySpreadAction();
        pull.action.bot = &pull.healer;
        pull.tank.hidden = false;
        pull.tank.alive = false;
        check(pull.Decides() && pull.Went(20.0f, 9.0f), "nor by a dead one");
        pull.action = BrcBeautySpreadAction();
        pull.action.bot = &pull.healer;
        pull.tank.alive = true;
        pull.tank.mapId = 0;
        check(pull.Decides() && pull.Went(20.0f, 9.0f), "nor by one on another map");
    }
    {
        Pull pull;
        pull.tank.corner = -1000.0f;
        check(pull.Decides() && pull.Went(26.0f, 0.0f) && pull.tank.askedAt.empty(), "a dealer needn't see the tank");
    }
    {
        Pull pull;
        pull.warlock.at.x = 24.0f;
        pull.hunter.at.x = 27.0f;
        check(pull.Decides() && !pull.Went(33.0f, 0.0f), "the tank holds it within 28 yd");
        for (bool const dead : { true, false })
        {
            pull.action = BrcBeautySpreadAction();
            pull.action.bot = &pull.hunter;
            pull.tank.alive = !dead;
            pull.tank.mapId = dead ? BRC_MAP_ID : 0;
            check(pull.Decides() && pull.Went(33.0f, 0.0f),
                  std::string("not a tank that is ") + (dead ? "dead" : "on another map"));
        }
        pull.action = BrcBeautySpreadAction();
        pull.action.bot = &pull.hunter;
        sPlayerbotAIConfig.HealDistance = 25.0f;
        pull.healer.at = { 5.0f, 0.0f, 70.0f };
        check(pull.Decides() && !pull.Went(33.0f, 0.0f), "then the healer does, by the configured range");
    }
    {
        Pull pull;
        pull.warlock.at.x = 24.0f;
        pull.hunter.at.x = 27.0f;
        pull.tank.hidden = true;
        check(pull.Decides() &&
                  std::hypot(pull.action.orders.back().x - 3.0f, pull.action.orders.back().y) <= 24.0f,
              "a tank out of sight holds it, no farther out than it is");
    }
    {
        Pull pull;
        pull.hunter.at.x = 14.0f;
        check(pull.Decides() && !pull.action.orders.empty() &&
                  std::hypot(pull.action.orders.back().x, pull.action.orders.back().y) >= 12.9f,
              "never into Beauty's Flamebreak");
    }

    if (failed)
    {
        std::cerr << "brc beauty wiring: " << failed << " failed\n";
        return 1;
    }
    std::cout << "brc beauty wiring: ok\n";
    return 0;
}
