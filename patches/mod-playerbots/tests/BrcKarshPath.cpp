// Patch 0128: Karsh's tank takes the navmesh's way into the lava from a place that no straight line leaves. The limits
// and the ledger by themselves, then the tank's plan and its order, compiled from the applied module with fake game
// boundaries. The places are the ramp east of the forge, where a dojo run stood until its 60 minutes were up. Every
// failing check prints.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <functional>
#include <iostream>
#include <limits>
#include <list>
#include <map>
#include <optional>
#include <sstream>
#include <string>
#include <vector>

#include "BRCKarshWay.h"
#include "BRCRules.h"

using uint8 = std::uint8_t;
using uint32 = std::uint32_t;
using uint64 = std::uint64_t;

namespace
{
int failures = 0;

void check(bool pass, std::string const& what)
{
    if (pass)
        return;
    std::cerr << "brc karsh path regression: " << what << "\n";
    ++failures;
}
}  // namespace

enum BlackrockCavernsIds : uint32
{
    BRC_MAP_ID = 645,
    NPC_KARSH_STEELBENDER = 39698,
    NPC_CONFLAGRATION = 39994,
    SPELL_SUPERHEATED_QUICKSILVER_ARMOR = 75846
};
uint32 const NPC_BELLOWS_SLAVE = 40084;
float const BOSS_RANGE = 100.0f;
float const KARSH_HEATS = 5.0f;
float const KARSH_SPOT_REACHED = 1.5f;
float const KARSH_HOLD_MIN = 13.0f;

uint32 nowMs = 1000;
uint32 getMSTime() { return nowMs; }

struct
{
    bool BrcKarshPath = true;
} sPlayerbotAIConfig;

struct Position
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    Position() = default;
    Position(float atX, float atY, float atZ) : x(atX), y(atY), z(atZ) {}
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
};
Position const KARSH_LAVA = Position(237.2951f, 784.7761f, 95.99241f);
Position const RAMP = Position(281.7f, 806.1f, 98.5f);  // no straight line gets farther than its foot
Position const FLOOR = Position(262.3f, 798.5f, 95.9f);
float const RAMP_FOOT = 277.3f;
// A one-liner in the module, so it is faked rather than extracted.
BrcRules::Point PointOf(Position const& at) { return { at.x, at.y }; }

struct ObjectGuid
{
    uint64 raw = 0;
    uint64 GetRawValue() const { return raw; }
    uint64 GetCounter() const { return raw; }
};
struct Aura
{
    int stacks = 0;
    int msLeft = 0;
    int GetStackAmount() const { return stacks; }
    int GetDuration() const { return msLeft; }
};

struct Creature;
struct Map
{
    bool heroic = false;
    Creature* karsh = nullptr;
    bool IsHeroic() const { return heroic; }
    template <typename Who>
    bool CheckCollisionAndGetValidCoords(Who const*, float fromX, float fromY, float, float& x, float& y, float&) const
    {
        if (fromX > RAMP_FOOT && x < RAMP_FOOT)
        {
            x = fromX - 1.2f;
            y = fromY - 0.4f;
        }
        return true;
    }
};

struct Player;
struct Unit
{
    uint32 entry = 0;
    Position at;
    bool alive = true;
    bool inCombat = false;
    bool target = true;  // neither unattackable, unselectable nor immune to players
    Map* map = nullptr;
    uint32 instance = 1;
    ObjectGuid guid;
    Map* GetMap() const { return map; }
    uint32 GetMapId() const { return BRC_MAP_ID; }
    uint32 GetInstanceId() const { return instance; }
    ObjectGuid GetGUID() const { return guid; }
    uint32 GetEntry() const { return entry; }
    bool IsInCombat() const { return inCombat; }
    bool isTargetableForAttack(bool fakeDeath, Unit const* /*who*/) const
    {
        check(!fakeDeath, "one that feigns death is asked about as any other");
        return alive && target;
    }
    Position const& GetPosition() const { return at; }
    float GetPositionX() const { return at.x; }
    float GetPositionY() const { return at.y; }
    float GetPositionZ() const { return at.z; }
    float GetExactDist2d(Position const& other) const { return std::hypot(at.x - other.x, at.y - other.y); }
    Creature* FindNearestCreature(uint32 wanted, float /*range*/) const
    {
        return wanted == NPC_KARSH_STEELBENDER ? map->karsh : nullptr;
    }
};
struct Creature : Unit
{
    Unit* victim = nullptr;
    Aura armor;
    Unit* GetVictim() const { return victim; }
    Aura* GetAura(uint32 id)
    {
        return armor.stacks && id == SPELL_SUPERHEATED_QUICKSILVER_ARMOR ? &armor : nullptr;
    }
};
struct Player : Unit
{
    bool tank = true;
};
struct PlayerbotAI
{
    static bool IsTank(Player* player) { return player->tank; }
};

// The grid's search: everybody unfriendly and alive within the range, by the distance in space.
std::vector<Unit*> unfriendly;
namespace Acore
{
struct AnyUnfriendlyUnitInObjectRangeCheck
{
    AnyUnfriendlyUnitInObjectRangeCheck(Unit const* /*from*/, Unit const* /*who*/, float yards) : range(yards) {}
    float range;
};
template <typename Check>
struct UnitListSearcher
{
    UnitListSearcher(Unit const* /*from*/, std::list<Unit*>& into, Check& asked) : found(into), checks(asked) {}
    std::list<Unit*>& found;
    Check& checks;
};
}  // namespace Acore
struct Cell
{
    template <typename Searcher>
    static void VisitObjects(Unit const* from, Searcher& searcher, float range)
    {
        check(searcher.checks.range == range, "the search looks as far as its check does");
        for (Unit* unit : unfriendly)
            if (unit->alive && std::hypot(unit->at.x - from->at.x, unit->at.y - from->at.y,
                                          unit->at.z - from->at.z) <= range)
                searcher.found.push_back(unit);
    }
};

namespace G3D
{
struct Vector3
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
};
}  // namespace G3D
enum PathType : uint32
{
    PATHFIND_NORMAL = 0x01,
    PATHFIND_SHORTCUT = 0x02,
    PATHFIND_INCOMPLETE = 0x04,
    PATHFIND_NOPATH = 0x08,
    PATHFIND_NOT_USING_PATH = 0x10,
    PATHFIND_SHORT = 0x20
};
struct Way
{
    uint32 type = PATHFIND_NORMAL;
    std::vector<G3D::Vector3> points;
    float length = 50.2f;
    std::optional<G3D::Vector3> end;  // none: the spot asked for
};
std::function<std::optional<Way>(G3D::Vector3 const& to)> navmesh;  // none: the generator refuses
int paths = 0;
class PathGenerator
{
public:
    explicit PathGenerator(Player const* /*owner*/) {}
    void Clear() { way = Way(); }
    bool CalculatePath(float x, float y, float z, bool /*forceDest*/ = false)
    {
        ++paths;
        std::optional<Way> const made = navmesh({ x, y, z });
        if (made)
            way = *made;
        if (made && !made->end)
            way.end = G3D::Vector3{ x, y, z };
        return made.has_value();
    }
    PathType GetPathType() const { return PathType(way.type); }
    G3D::Vector3 const& GetActualEndPosition() const { return *way.end; }
    std::vector<G3D::Vector3> const& GetPath() const { return way.points; }
    float getPathLength() const { return way.length; }

private:
    Way way;
};
// The real one is compiled in BrcEscapeWiring.cpp.
bool InLavaOrSlime(Player* /*bot*/, G3D::Vector3 const& point) { return point.z < 90.0f; }

std::vector<std::string> logged;
template <class... Args>
void Say(std::string const& text, Args const&... args)
{
    std::ostringstream line;
    line << text;
    ((line << " | " << args), ...);
    logged.push_back(line.str());
}
#define LOG_INFO(channel, ...) Say(__VA_ARGS__)

struct Event
{
};
enum class MovementPriority
{
    MOVEMENT_NORMAL,
    MOVEMENT_COMBAT,
    MOVEMENT_FORCED
};
std::vector<Position> orders;
struct
{
    bool again = false;
    bool held = false;
    bool earlier = false;
    bool kept = false;
} busy;
class BrcMovementAction
{
public:
    explicit BrcMovementAction(Player* player) : bot(player) {}

protected:
    bool MoveToSpot(Position const& to);
    bool MoveTo(uint32 mapId, float x, float y, float z, bool /*idle*/, bool /*react*/, bool /*normalOnly*/,
                bool exactWaypoint, MovementPriority priority)
    {
        check(mapId == bot->GetMapId() && exactWaypoint && priority == MovementPriority::MOVEMENT_COMBAT,
              "the walk is ordered to the point itself, as a move of the fight");
        bool const refused = busy.again || busy.held || busy.earlier || busy.kept;
        if (!refused)
            orders.push_back({ x, y, z });
        return !refused;
    }
    bool IsDuplicateMove(float /*x*/, float /*y*/, float /*z*/) { return busy.again; }
    bool IsMovingAllowed() { return !busy.held; }
    bool IsWaitingForLastMove(MovementPriority /*priority*/) { return busy.earlier; }
    Player* bot;
};
class BrcKarshTankAction : public BrcMovementAction
{
public:
    using BrcMovementAction::BrcMovementAction;
    bool Execute(Event event);
};

// The dojo's patch series, which CI applies before these tests, wraps the plan in Noted (BRCPlanHook.h), which hands
// back the plan it is given. It is inert here.
#if __has_include("BRCPlanHook.h")
#include "BRCPlanHook.h"
BrcRules::MovePlan Noted(Player* /*bot*/, BrcPlanHook::Kind /*kind*/, BrcRules::MovePlan plan) { return plan; }
#endif

void BrcKarshNoWay(Player* bot, char const* why, uint32 enemy, bool earlier = false);
#include "BrcEngagedBoss.inc"
#include "BrcBeamFreeSpot.inc"
#include "BrcBeamFirstFreeSpot.inc"
#include "BrcWayOnFloor.inc"
#include "BrcKarshTankedBy.inc"
#include "BrcIdleEnemyBy.inc"
#include "BrcSearchKarshWay.inc"
#include "BrcKarshNoWay.inc"
#include "BrcKarshWayRound.inc"
#include "BrcKarshTankPlan.inc"
#include "BrcHoldsKarsh.inc"
#include "BrcKarshTankMove.inc"
#include "BrcKarshWayYards.inc"
#include "BrcKarshWayTaken.inc"
#include "BrcMoveToSpot.inc"
#include "BrcKarshTankExecute.inc"

namespace
{
bool Ends(std::string const& text, std::string const& with)
{
    return text.size() >= with.size() && !text.compare(text.size() - with.size(), with.size(), with);
}

std::string const SLAVE_IS_WHY = " | enemy | " + std::to_string(NPC_BELLOWS_SLAVE);

// The navmesh's way from a place down the ramp and round its foot to the spot.
Way Round(Position const& from, G3D::Vector3 const& to)
{
    return { PATHFIND_NORMAL, { { from.x, from.y, from.z }, { 276.0f, 802.0f, 96.5f }, to }, 50.2f, std::nullopt };
}

// Karsh and his tank, both on the ramp, and nobody else around.
struct Fight
{
    static inline uint32 instances = 100;
    Map map;
    Creature karsh;
    Player tank;
    Creature slave;
    Creature fire;
    explicit Fight(Position const& at = RAMP)
    {
        map.karsh = &karsh;
        karsh.at = tank.at = at;
        karsh.entry = NPC_KARSH_STEELBENDER;
        karsh.inCombat = tank.inCombat = true;
        karsh.victim = &tank;
        slave.entry = NPC_BELLOWS_SLAVE;
        fire.entry = NPC_CONFLAGRATION;
        ++instances;
        uint64 guid = 7;
        for (Unit* one : { static_cast<Unit*>(&karsh), static_cast<Unit*>(&tank), static_cast<Unit*>(&slave),
                           static_cast<Unit*>(&fire) })
        {
            one->map = &map;
            one->instance = instances;
            one->guid.raw = ++guid;
        }
        unfriendly = { &karsh };
        navmesh = [this](G3D::Vector3 const& to) { return Round(tank.at, to); };
        logged.clear();
        orders.clear();
        busy = {};
        paths = 0;
        nowMs += 60000;
    }
    bool Walks()
    {
        orders.clear();
        bool const went = BrcKarshTankAction(&tank).Execute(Event());
        check(went == (orders.size() == 1) && orders.size() <= 1, "an order given is what the action answers");
        return went;
    }
    // Ordered to the first spot in the lava itself.
    bool IntoTheLava()
    {
        return Walks() &&
               std::hypot(orders[0].x - KARSH_LAVA.x, orders[0].y - KARSH_LAVA.y) <= BrcRules::KARSH_SPOT_BEYOND + 0.1f;
    }
    // As before this patch: no move of his, and the stock ones are free.
    bool LeftAlone() { return !Walks() && !BrcHoldsKarsh(&tank); }
    bool Told(std::string const& why, uint32 enemy = 0) const
    {
        return logged.size() == 1 && logged[0].rfind("brc_karsh_no_way instance=", 0) == 0 &&
               logged[0].find(" | " + std::to_string(instances) + " | 9 | 49.") != std::string::npos &&
               Ends(logged[0], " | " + why + " | " + std::to_string(enemy));
    }
};

void TheLimits()
{
    BrcRules::Point const spot{ 237.0f, 785.0f };
    auto const why = [&](float length, float straight)
    {
        char const* const said =
            BrcRules::KarshWayRefused(BrcRules::EscapePath{ true, spot, false, length, true, 96.0f }, spot, straight);
        return std::string(said ? said : "none");
    };
    check(why(50.2f, 48.0f) == "none", "50.2 yd for 48 in a straight line");
    check(why(70.0f, 65.0f) == "none" && why(70.1f, 65.0f) == "long", "70 yd at most");
    check(why(58.0f, 48.0f) == "none" && why(58.1f, 48.0f) == "detour", "at most 10 yd more than the straight line");
    float const unknown = std::numeric_limits<float>::quiet_NaN();
    check(why(unknown, 48.0f) == "long" && why(50.0f, unknown) == "detour", "a length nobody can read is no way");
    BrcRules::EscapePath way{ true, spot, true, 50.0f, true, 96.0f };
    char const* const lava = BrcRules::KarshWayRefused(way, spot, 48.0f);
    check(lava && std::string(lava) == "lava", "what 0118 refuses stays refused");

    std::vector<BrcRules::Place> const line = { { 280.0f, 800.0f, 98.0f }, { 240.0f, 800.0f, 96.0f },
                                                { 240.0f, 785.0f, 96.0f } };
    auto const clear = [&line](BrcRules::Place who) { return BrcRules::ClearOfWay(line, who); };
    check(!clear({ 260.0f, 819.9f, 97.0f }) && clear({ 260.0f, 820.1f, 97.0f }),
          "20 yd from the middle of a leg, where no point of the way is near");
    check(!clear({ 221.0f, 790.0f, 96.0f }) && clear({ 219.0f, 790.0f, 96.0f }),
          "of the last leg as well");
    check(!clear({ 298.0f, 800.0f, 98.0f }) && clear({ 301.0f, 800.0f, 98.0f }),
          "and of the place where the tank stands, but not along the line's extension");
    check(clear({ 260.0f, 800.0f, 118.5f }), "one on a floor 20 yd above is clear of it");
    check(!clear({ unknown, 900.0f, 96.0f }), "one whose place nobody can read is not");
    check(!BrcRules::ClearOfWay({}, { 900.0f, 900.0f, 96.0f }) &&
              !BrcRules::ClearOfWay({ line[0] }, { 900.0f, 900.0f, 96.0f }),
          "nor is anybody of a way without two points");
}

void TheLedger()
{
    BrcRules::KarshWays ways;
    BrcRules::KarshWay const good{ { 1.0f, 2.0f }, 50.0f, nullptr, 0 };
    ways.Fights(1, 9, 1000);
    check(!ways.Known(1, 9, 1000) && !ways.Last(1, 9), "nothing is known before the first search");
    ways.Keep(1, 9, 1000, good);
    check(ways.Known(1, 9, 1499) && !ways.Known(1, 9, 1500), "an answer holds for 500 ms");
    check(ways.Last(1, 9) && ways.Last(1, 9)->yards == 50.0f, "the last one stays to be read");
    check(!ways.Known(2, 9, 1000) && !ways.Known(1, 10, 1000) && !ways.Last(2, 9) && !ways.Last(1, 10),
          "for its tank in its instance only");
    using Line = BrcRules::KarshLine;
    check(ways.Tells(1, 9, Line::EarlierMove) && !ways.Tells(1, 9, Line::EarlierMove),
          "before a way was taken, an earlier order is told once");
    check(ways.Tells(1, 9, Line::Way) && !ways.Tells(1, 9, Line::Way), "a way taken is told once");
    check(ways.Tells(1, 9, Line::NoWay) && !ways.Tells(1, 9, Line::NoWay), "and one not taken, after both, once");
    check(ways.Tells(2, 9, Line::Way) && ways.Tells(1, 10, Line::Way), "each instance and each tank by itself");
    check(!ways.Tells(2, 9, Line::EarlierMove) && ways.Tells(2, 9, Line::NoWay),
          "once a way was taken an earlier order is no news, and a reason still is");
    ways.Fights(1, 9, 6000);
    check(!ways.Tells(1, 9, Line::Way) && ways.Last(1, 9), "5 s without him is the same fight");
    ways.Fights(1, 9, 11001);
    check(!ways.Last(1, 9) && !ways.Known(1, 9, 1100) && ways.Tells(1, 9, Line::EarlierMove) &&
              ways.Tells(1, 9, Line::Way) && ways.Tells(1, 9, Line::NoWay),
          "longer is a new one, which starts from nothing");
}

void DownTheRamp()
{
    Fight fight;
    check(fight.IntoTheLava(), "from up on the ramp it is sent into the lava itself");
    check(orders.size() == 1 && orders[0].z == KARSH_LAVA.z, "at the lava's height");
    check(BrcHoldsKarsh(&fight.tank), "and its stock moves are held on the way");
    check(paths == 1, "with one search for the order and the hold");
    check(logged.size() == 1 && logged[0].rfind("brc_karsh_way instance=", 0) == 0 &&
              logged[0].find(" | " + std::to_string(Fight::instances) + " | 9 | 49.") != std::string::npos &&
              Ends(logged[0], " | 50.2"),
          "and one line: its instance, the tank, its yards to the spot and the way's");
    nowMs += 499;
    fight.Walks();
    check(paths == 1, "no second search within 500 ms");
    nowMs += 1;
    check(fight.IntoTheLava() && paths == 2 && logged.size() == 1, "then a new one, and no second line for the fight");

    fight.karsh.armor = { 3, 17000 };
    check(fight.IntoTheLava(), "with stacks that don't hold yet as well");
    fight.karsh.armor = { 5, 17000 };
    check(!fight.Walks() && BrcHoldsKarsh(&fight.tank), "once the armour holds it stays, as before");

    Fight heroic;
    heroic.map.heroic = true;
    check(heroic.IntoTheLava(), "on heroic, too");
}

void WhereAStraightLineGoes()
{
    Fight fight(FLOOR);
    check(fight.IntoTheLava() && paths == 0 && logged.empty(), "from the floor a straight line does, with no search");
    Fight walks;
    walks.Walks();
    walks.tank.at = Position(276.0f, 802.0f, 96.5f);
    logged.clear();
    nowMs += 100;
    check(walks.IntoTheLava() && paths == 1 && logged.empty(), "and from the ramp's foot on, on its way down");
}

void NoWayMeansAsBefore()
{
    auto const refused = [](char const* what, char const* why, auto const& change)
    {
        Fight fight;
        change(fight);
        check(fight.LeftAlone(), std::string(what) + ": left alone, as before");
        check(fight.Told(why), std::string(what) + ": and the log says why");
        nowMs += 600;
        check(fight.LeftAlone() && logged.size() == 1, std::string(what) + ": once for the fight");
    };
    refused("no way at all", "no_path", [](Fight&) { navmesh = [](auto const&) { return std::nullopt; }; });
    for (uint32 broken : { PATHFIND_SHORTCUT, PATHFIND_INCOMPLETE, PATHFIND_NOPATH, PATHFIND_NOT_USING_PATH,
                           PATHFIND_SHORT })
        refused("a way that isn't whole", "no_path",
                [broken](Fight&)
                {
                    navmesh = [broken](G3D::Vector3 const& to)
                    {
                        Way way = Round(RAMP, to);
                        way.type |= broken;
                        return way;
                    };
                });
    auto const other = [](auto const& change)
    {
        return [change](Fight&)
        {
            navmesh = [change](G3D::Vector3 const& to)
            {
                Way way = Round(RAMP, to);
                change(way, to);
                return way;
            };
        };
    };
    refused("a way through other lava", "lava", other([](Way& way, auto const&) { way.points[1].z = 80.0f; }));
    refused("one that ends on another floor", "level",
            other([](Way& way, auto const& to) { way.end = G3D::Vector3{ to.x, to.y, to.z + 2.5f }; }));
    refused("one that ends beside the spot", "short",
            other([](Way& way, auto const& to) { way.end = G3D::Vector3{ to.x + 1.5f, to.y, to.z }; }));
    refused("one of 70.5 yd", "long", other([](Way& way, auto const&) { way.length = 70.5f; }));
    refused("one that is 12 yd longer than straight", "detour",
            other([](Way& way, auto const&) { way.length = 62.0f; }));
    refused("one without points", "no_path", other([](Way& way, auto const&) { way.points.clear(); }));

    Fight off;
    sPlayerbotAIConfig.BrcKarshPath = false;
    check(off.LeftAlone() && paths == 0 && logged.empty(), "switched off: as before, with no search and no line");
    sPlayerbotAIConfig.BrcKarshPath = true;
}

// A spot that no whole way reaches is passed over for the next one, 4 yd away at most.
void TheNextSpot()
{
    Fight fight;
    int asked = 0;
    navmesh = [&asked](G3D::Vector3 const& to) -> std::optional<Way>
    { return ++asked == 1 ? std::nullopt : std::optional<Way>(Round(RAMP, to)); };
    check(fight.IntoTheLava() && paths == 2, "no way to the first spot: the one to the second");
    check(orders.size() == 1 && std::hypot(orders[0].x - KARSH_LAVA.x, orders[0].y - KARSH_LAVA.y) < 0.1f,
          "which is the lava's middle");

    Fight longer;
    navmesh = [](G3D::Vector3 const& to)
    {
        Way way = Round(RAMP, to);
        way.length = 90.0f;
        return way;
    };
    check(longer.LeftAlone() && paths == 1, "a whole way that is too long ends the search: the others are as long");
}

void WhoStandsBesideIt()
{
    auto const beside = [](auto const& change)
    {
        Fight fight;
        fight.slave.at = Position(270.0f, 815.0f, 96.0f);
        unfriendly.push_back(&fight.slave);
        change(fight);
        bool const went = fight.IntoTheLava();
        check(went || fight.Told("enemy", NPC_BELLOWS_SLAVE), "the log names the enemy beside the way");
        return !went && !BrcHoldsKarsh(&fight.tank);
    };
    check(beside([](Fight&) {}), "a slave at work 20 yd from the way: as before");
    check(!beside([](Fight& fight) { fight.slave.at.y = 828.0f; }), "one farther away doesn't matter");
    check(beside([](Fight& fight) { fight.slave.at = Position(225.0f, 775.0f, 96.0f); }), "one beyond the lava does");
    check(!beside([](Fight& fight) { fight.slave.inCombat = true; }), "one that fights already doesn't");
    check(!beside([](Fight& fight) { fight.slave.alive = false; }), "nor a dead one");
    check(!beside([](Fight& fight) { fight.slave.target = false; }), "nor one that nobody can attack");
    check(!beside([](Fight& fight) { fight.slave.entry = NPC_CONFLAGRATION; }), "nor one of his own two");

    // The way bends 12 yd off the straight line, and the slave stands 28 yd off it, 16 yd from the bend.
    auto const bends = [&beside](float slaveY)
    {
        return beside(
            [slaveY](Fight& fight)
            {
                navmesh = [](G3D::Vector3 const& to)
                {
                    Way way = Round(RAMP, to);
                    way.points[1] = { 254.3f, 806.3f, 96.0f };
                    way.length = 54.8f;
                    return way;
                };
                fight.slave.at = Position(247.4f, slaveY, 96.0f);
            });
    };
    check(!bends(835.0f), "a way with a bend is taken when nobody is near it");
    check(bends(820.7f), "but not past one who is near its bend, and far from the straight line");

    // From 59 yd away and 7 yd up, one who stands 17 yd beyond the lava is 78 yd from the tank.
    Position const top(292.0f, 808.0f, 103.0f);
    Fight high(top);
    check(high.IntoTheLava(), "from farther up the ramp as well: the floor asked for is the lava's");
    Fight beyond(top);
    beyond.slave.at = Position(220.7f, 777.7f, 96.0f);
    unfriendly.push_back(&beyond.slave);
    check(beyond.LeftAlone() && logged.size() == 1 && Ends(logged[0], SLAVE_IS_WHY),
          "whoever stands at the far end of the longest way is seen");

    Fight fight;
    fight.slave.at = Position(270.0f, 815.0f, 96.0f);
    check(fight.IntoTheLava(), "the way is taken while nobody is near");
    unfriendly.push_back(&fight.slave);
    nowMs += 500;
    check(fight.LeftAlone(), "and no new order is given once somebody walks up to it");
}

void AnOrderPlayerbotsRefuses()
{
    auto const kept = [](auto const& set, char const* why, char const* what)
    {
        Fight fight;
        set();
        check(!fight.Walks() && (why ? fight.Told(why) : logged.empty()), what);
        check(BrcHoldsKarsh(&fight.tank), "its stock moves stay held all the same");
        check(!fight.Walks() && logged.size() == (why ? 1u : 0u), "and it is told once");
    };
    kept([] { busy.held = true; }, "cannot_move", "a tank that can't move is not ordered, and the log says why");
    kept([] { busy.earlier = true; }, "earlier_move", "nor is one that an earlier order still moves");
    kept([] { busy.kept = true; }, "refused", "nor one that playerbots refuses for a reason of its own");
    kept([] { busy.again = true; }, nullptr, "the same order within 5 s is no refusal: it walks on it");
}

// Karsh walks behind his tank, so the spot beyond the lava shifts a little with each answer. That is no second order to
// the same spot, and the first one still moves the tank.
void HeFollowsHisTank()
{
    Fight fight;
    check(fight.IntoTheLava() && logged.size() == 1, "the way is taken and told");
    fight.tank.at = Position(279.0f, 804.8f, 98.0f);
    fight.karsh.at = Position(280.8f, 805.6f, 98.3f);
    busy.earlier = true;
    nowMs += 500;
    check(!fight.Walks() && paths == 2 && logged.size() == 1, "its own order that still runs is no reason to tell");
    fight.slave.at = Position(270.0f, 815.0f, 96.0f);
    unfriendly.push_back(&fight.slave);
    nowMs += 500;
    check(fight.LeftAlone() && logged.size() == 2 && logged.back().rfind("brc_karsh_no_way instance=", 0) == 0 &&
              Ends(logged.back(), SLAVE_IS_WHY),
          "and an enemy who comes later still is");

    Fight late;
    busy.earlier = true;
    check(!late.Walks() && late.Told("earlier_move"), "an order from before the way was taken is told");
    busy.earlier = false;
    late.slave.at = Position(270.0f, 815.0f, 96.0f);
    unfriendly.push_back(&late.slave);
    nowMs += 500;
    check(late.LeftAlone() && logged.size() == 2 && Ends(logged.back(), SLAVE_IS_WHY),
          "and it doesn't use up the line for a real reason");
    unfriendly.pop_back();
    nowMs += 500;
    check(late.IntoTheLava() && logged.size() == 3 && logged.back().rfind("brc_karsh_way instance=", 0) == 0,
          "nor the one for the way");
}

void EachFightByItself()
{
    Fight first;
    first.IntoTheLava();
    Fight second;
    check(second.IntoTheLava() && paths == 1 && logged.size() == 1, "another instance searches and tells for itself");

    Fight wiped;
    wiped.IntoTheLava();
    wiped.karsh.inCombat = false;
    nowMs += 5001;
    check(!wiped.Walks() && !BrcHoldsKarsh(&wiped.tank), "after a wipe nothing is walked");
    wiped.karsh.inCombat = true;
    logged.clear();
    check(wiped.IntoTheLava() && paths == 2 && logged.size() == 1, "and the next pull searches and tells anew");

    Fight other;
    Player off = other.tank;
    off.guid.raw = 50;
    other.karsh.victim = &other.slave;
    check(!other.Walks() && !BrcHoldsKarsh(&other.tank) && paths == 0, "a tank he isn't attacking asks nothing");
    other.karsh.victim = &off;
    check(BrcHoldsKarsh(&off) && paths == 1, "the other tank, when he turns to it, does");
    off.tank = false;
    nowMs += 600;
    check(!BrcHoldsKarsh(&off) && paths == 1, "and no damage dealer ever");
}

// Held out at 15 yd he is never far from a straight line, so the way out of the lava stays as it was.
void OutOfTheLava()
{
    Fight fight(Position(238.3f, 784.8f, 96.0f));
    fight.karsh.armor = { 5, 17000 };
    check(fight.Walks() && paths == 0 && logged.empty(), "out of the lava it goes straight, without a search");
}
}  // namespace

int main()
{
    TheLimits();
    TheLedger();
    DownTheRamp();
    WhereAStraightLineGoes();
    NoWayMeansAsBefore();
    TheNextSpot();
    WhoStandsBesideIt();
    AnOrderPlayerbotsRefuses();
    HeFollowsHisTank();
    EachFightByItself();
    OutOfTheLava();
    if (failures)
        return 1;
    std::cout << "brc karsh path ok\n";
    return 0;
}
