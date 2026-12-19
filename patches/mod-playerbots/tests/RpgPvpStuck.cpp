// Game boundaries only. NewRpgInfo, the NewRpgBaseAction declaration and MoveFarTo come from the applied module.
#include <cfloat>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <set>
#include <stdexcept>
#include <string>
#include <unordered_set>
#include <variant>
#include <vector>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

using uint32 = std::uint32_t;
using int32 = std::int32_t;

void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "rpg pvp stuck regression: " << what << "\n";
    throw std::runtime_error(what);
}

constexpr auto IN_MILLISECONDS = 1000;
constexpr float INTERACTION_DISTANCE = 5.5f;
uint32 now = 1000;
uint32 getMSTime() { return now; }
uint32 GetMSTimeDiffToNow(uint32 then) { return now - then; }
float rand_norm() { return 0.5f; }
#define LOG_DEBUG(...) ((void)0)

enum NewRpgStatus : int
{
    RPG_IDLE = 0,
    RPG_STATUS_END = 10
};
enum class MovementPriority
{
    MOVEMENT_IDLE,
    MOVEMENT_NORMAL,
    MOVEMENT_COMBAT,
    MOVEMENT_FORCED
};
enum PathType
{
    PATHFIND_NORMAL = 0x01,
    PATHFIND_INCOMPLETE = 0x04,
    PATHFIND_NOPATH = 0x08,
    PATHFIND_FARFROMPOLY = 0xC0
};
enum : uint32
{
    AURA_INTERRUPT_FLAG_TELEPORTED = 0x01,
    AURA_INTERRUPT_FLAG_CHANGE_MAP = 0x02
};
namespace G3D
{
struct Vector3
{
    float x = 0.0f, y = 0.0f, z = 0.0f;
};
}
struct WorldPosition
{
    uint32 map = 0;
    float x = 0.0f, y = 0.0f, z = 0.0f;
    bool operator==(WorldPosition const& other) const
    {
        return map == other.map && x == other.x && y == other.y && z == other.z;
    }
    bool operator!=(WorldPosition const& other) const { return !(*this == other); }
    uint32 GetMapId() const { return map; }
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
    float GetExactDist(float ox, float oy, float oz) const { return std::hypot(std::hypot(x - ox, y - oy), z - oz); }
};
struct ObjectGuid
{
    using LowType = uint32;
    uint32 raw = 0;
    void Clear() { raw = 0; }
    uint32 GetCounter() const { return raw; }
    bool operator<(ObjectGuid const& other) const { return raw < other.raw; }
};
using GuidSet = std::set<ObjectGuid>;
struct Quest;
struct Object;
struct WorldObject;
struct POIInfo
{
};

#include "RpgInfo.inc"
;
#include "RpgNoteCombat.inc"
#include "RpgNoteCombatEnd.inc"
#include "RpgSetMoveFarTo.inc"

struct CombatManager
{
    bool pvp = false;
    bool HasPvPCombat() const { return pvp; }
};
// A bot that cannot get any closer: mmap finds no path, so every MoveFarTo makes no progress.
struct Player
{
    WorldPosition at{571, 0.0f, 0.0f, 0.0f};
    ObjectGuid guid{42};
    bool combat = false;
    CombatManager combatManager;
    int teleports = 0;
    ObjectGuid GetGUID() const { return guid; }
    bool IsInFlight() const { return false; }
    bool IsInCombat() const { return combat; }
    CombatManager& GetCombatManager() { return combatManager; }
    bool isMoving() const { return false; }
    uint32 GetMapId() const { return at.map; }
    uint32 GetZoneId() const { return 67; }
    float GetPositionX() const { return at.x; }
    float GetPositionY() const { return at.y; }
    float GetPositionZ() const { return at.z; }
    float GetExactDist(float ox, float oy, float oz) const { return at.GetExactDist(ox, oy, oz); }
    float GetExactDist(WorldPosition const& pos) const { return at.GetExactDist(pos.x, pos.y, pos.z); }
    float GetDistance(WorldPosition const& pos) const { return GetExactDist(pos); }
    float GetAngle(WorldPosition const* pos) const { return std::atan2(pos->y - at.y, pos->x - at.x); }
    void RemoveAurasWithInterruptFlags(uint32) {}
    bool TeleportTo(WorldPosition const&)
    {
        ++teleports;
        return true;
    }
};
// Another module's pins (mod-leeroy's guild cast).
struct RandomPlayerbotMgr
{
    std::set<uint32> pinned;
    bool IsPinned(ObjectGuid::LowType bot) const { return pinned.count(bot) != 0; }
} sRandomPlayerbotMgr;
struct AreaTableEntry
{
};
struct AreaTableStore
{
    AreaTableEntry const* LookupEntry(uint32) const { return nullptr; }
} sAreaTableStore;
class PathGenerator
{
public:
    explicit PathGenerator(Player const*) {}
    void CalculatePath(float, float, float) {}
    PathType GetPathType() const { return PATHFIND_NOPATH; }
    G3D::Vector3 const& GetActualEndPosition() const { return end; }

private:
    G3D::Vector3 end;
};
struct PlayerbotAI
{
    NewRpgInfo rpgInfo;
    Player player;
    static std::string GetLocalizedAreaName(AreaTableEntry const*) { return "The Storm Peaks"; }
};
struct LastMovement
{
    uint32 lastMoveToMapId = 0;
    float lastMoveToX = 0.0f, lastMoveToY = 0.0f, lastMoveToZ = 0.0f;
};
class MovementAction
{
public:
    MovementAction(PlayerbotAI* ai, std::string) : botAI(ai), bot(&ai->player) {}

protected:
    bool IsWaitingForLastMove(MovementPriority) { return false; }
    bool MoveTo(uint32, float, float, float, bool, bool, bool, bool) { return true; }
    PlayerbotAI* botAI;
    Player* bot;
    LastMovement lastMovement;
};
#define AI_VALUE(type, name) lastMovement

#include "RpgBaseAction.inc"
;
#include "RpgMoveFarTo.inc"

struct Traveler : NewRpgBaseAction
{
    Traveler(PlayerbotAI* ai) : NewRpgBaseAction(ai, "test travel") {}
    bool Move(WorldPosition dest) { return MoveFarTo(dest); }
    uint32 StuckTime() const { return stuckTime; }
};

// One UpdateAI tick's combat bookkeeping, as PlayerbotAI::UpdateAI does it (its wiring is checked at configure).
struct Ticker
{
    PlayerbotAI& ai;
    bool inCombat = false;
    void Tick(bool combat, bool pvp)
    {
        ai.player.combat = combat;
        ai.player.combatManager.pvp = combat && pvp;
        if (combat)
            ai.rpgInfo.NoteCombat(ai.player.GetCombatManager().HasPvPCombat());
        else if (inCombat)
            ai.rpgInfo.NoteCombatEnd();
        inCombat = combat;
    }
};

// A graveyard loop: 15 s fights, 5 s apart. The trip's MoveFarTo runs once between fights, or every 5 s of a fight
// (the non-combat engine can run while the combat flag holds).
enum class Moves
{
    BetweenFights,
    DuringFights
};
int Loop(bool pvp, Moves moves, uint32 seconds, bool pinned = false)
{
    PlayerbotAI ai;
    sRandomPlayerbotMgr.pinned = pinned ? std::set<uint32>{ai.player.GetGUID().GetCounter()} : std::set<uint32>{};
    Traveler action(&ai);
    Ticker ticker{ai};
    WorldPosition const dest{571, 1000.0f, 0.0f, 0.0f};
    now = 1000;
    action.Move(dest);
    for (uint32 second = 1; second <= seconds; ++second)
    {
        now = 1000 + second * IN_MILLISECONDS;
        bool const combat = second % 20 < 15;
        ticker.Tick(combat, pvp);
        if (moves == Moves::BetweenFights ? !combat && second % 20 == 17 : combat && second % 5 == 0)
            action.Move(dest);
    }
    return ai.player.teleports;
}

// One MoveFarTo with a ripe stuck clock (5th attempt, 100 s without progress) on a trip it cannot finish.
int RipeMove(bool pinned, bool combat, bool pvp)
{
    PlayerbotAI ai;
    sRandomPlayerbotMgr.pinned = pinned ? std::set<uint32>{ai.player.GetGUID().GetCounter()} : std::set<uint32>{};
    Traveler action(&ai);
    WorldPosition const dest{571, 1000.0f, 0.0f, 0.0f};
    now = 1000;
    action.Move(dest);
    now += 100 * IN_MILLISECONDS;
    ai.rpgInfo.stuckAttempts = 4;
    ai.player.combat = combat;
    ai.player.combatManager.pvp = combat && pvp;
    action.Move(dest);
    return ai.player.teleports;
}

int Run()
{
    PlayerbotAI ai;
    NewRpgInfo& info = ai.rpgInfo;

    // PvP combat ticks leave the stuck clock running.
    info.stuckTs = 500;
    info.stuckAttempts = 3;
    for (uint32 tick = 0; tick < 10; ++tick)
    {
        now += IN_MILLISECONDS;
        info.NoteCombat(true);
    }
    check(info.stuckTs == 500 && info.stuckAttempts == 3, "a PvP fight paused the stuck clock");

    // A fight with mobs still pauses it (#3032).
    now += IN_MILLISECONDS;
    info.NoteCombat(false);
    check(info.stuckTs == now && info.stuckAttempts == 0, "a fight with mobs did not pause the stuck clock");

    // After a fight that involved PvP the progress mark is kept; after one with mobs only it is measured afresh.
    info.nearestMoveFarDis = 400.0f;
    info.NoteCombat(false);
    info.NoteCombat(true);
    info.NoteCombat(false);
    info.NoteCombatEnd();
    check(info.nearestMoveFarDis == 400.0f, "a PvP fight reset the travel progress");
    info.NoteCombat(false);
    info.NoteCombatEnd();
    check(info.nearestMoveFarDis == FLT_MAX, "a fight with mobs kept the travel progress");

    // MoveFarTo itself: a trip caught in a PvP loop reaches the stuck teleport again, one in fights with mobs never.
    Traveler probe(&ai);
    uint32 const window = probe.StuckTime() / IN_MILLISECONDS + 30;
    check(Loop(true, Moves::BetweenFights, window) >= 1, "a PvP loop never reached the stuck teleport");
    check(Loop(true, Moves::DuringFights, window) >= 1, "MoveFarTo in PvP combat never reached the stuck teleport");
    check(Loop(false, Moves::BetweenFights, 10 * window) == 0, "fights with mobs reached the stuck teleport");
    check(Loop(false, Moves::DuringFights, 10 * window) == 0, "MoveFarTo in a fight with mobs teleported");

    // A pinned bot never vanishes mid-PvP-fight; its clock still runs, so it teleports at its next move out of combat.
    check(RipeMove(false, true, true) == 1, "an unpinned bot in PvP combat with a ripe clock did not teleport");
    check(RipeMove(true, true, true) == 0, "a pinned bot teleported mid-PvP-fight");
    check(RipeMove(true, false, false) == 1, "a pinned bot out of combat with a ripe clock did not teleport");
    check(RipeMove(false, true, false) == 0, "a bot in a fight with mobs teleported");
    check(Loop(true, Moves::DuringFights, window, true) == 0, "a pinned bot in a PvP loop teleported mid-fight");
    check(Loop(true, Moves::BetweenFights, window, true) >= 1, "a pinned bot in a PvP loop never escaped");

    std::cout << "rpg pvp stuck: ok\n";
    return 0;
}

int main()
{
    try
    {
        return Run();
    }
    catch (std::exception const&)
    {
        return 1;  // check() printed the regression; returning avoids abort()'s dialog on Windows
    }
}
