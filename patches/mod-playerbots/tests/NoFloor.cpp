// Patch 0120: a bot is never sent to a spot whose floor isn't there. MovementAction::SearchForBestPath, SayNoFloor and
// MeshTile::IsAt come from the applied module; the bot, the map, its floors, the mesh's tiles, the core's path generator
// and the clock are game boundaries. The generator answers as the core's does for a player: a way on the mesh is NORMAL,
// and where the mesh has none a straight line to the height asked for is NORMAL too, with NOT_USING_PATH.
#include <cfloat>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

#include "NoFloorMesh.h"

using std::abs;
using uint32 = std::uint32_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "no floor regression: " << what << "\n";
    throw std::runtime_error(what);
}
}  // namespace

#define INVALID_HEIGHT -100000.0f
constexpr uint32 IN_MILLISECONDS = 1000;

enum PathType
{
    PATHFIND_NORMAL = 0x01,
    PATHFIND_SHORTCUT = 0x02,
    PATHFIND_INCOMPLETE = 0x04,
    PATHFIND_NOPATH = 0x08,
    PATHFIND_NOT_USING_PATH = 0x10
};

namespace G3D
{
struct Vector3
{
    float x;
    float y;
    float z;
};
}  // namespace G3D
namespace Movement
{
using PointsArray = std::vector<G3D::Vector3>;
}

// The spot asked for: its floors from the top down, the terrain under everything, and what the mesh knows of it.
struct Spot
{
    std::vector<float> floors;
    float terrain = INVALID_HEIGHT;
    std::vector<float> meshed;  // the heights the mesh has a way to
    float way = 30.0f;          // that way's length
    bool startOnMesh = true;
    bool partial = false;       // the way ends short of the spot
    float waterFrom = 0.0f;     // water between these two heights
    float waterTo = 0.0f;
};
Spot spot;
int waterAsked = 0;
int pathsBuilt = 0;

struct Map : MeshedMap
{
    bool IsInWater(uint32 phaseMask, float /*x*/, float /*y*/, float z, float collisionHeight) const
    {
        check(phaseMask == 5 && collisionHeight == 2.0f, "the water is asked for the bot's own phase and height");
        ++waterAsked;
        return z >= spot.waterFrom && z < spot.waterTo;
    }
};

struct Guid
{
    uint32 GetCounter() const { return 188; }
};

struct Player
{
    float x = 217.5f;
    float y = 974.5f;
    float z = 190.5f;
    Map map;
    // The core looks from a little above the height given, 50yd down, and takes the terrain when there is nothing.
    float GetMapHeight(float /*x*/, float /*y*/, float from) const
    {
        for (float floor : spot.floors)
            if (floor <= from + 2.0f && from + 2.0f - floor <= 50.0f)
                return floor;
        return spot.terrain;
    }
    Map* GetMap() { return &map; }
    uint32 GetPhaseMask() const { return 5; }
    float GetCollisionHeight() const { return 2.0f; }
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
    uint32 GetMapId() const { return 645; }
    Guid GetGUID() const { return Guid(); }
};

class PathGenerator
{
public:
    explicit PathGenerator(Player* owner) : _owner(owner) {}
    bool CalculatePath(float x, float y, float z)
    {
        ++pathsBuilt;
        bool onMesh = false;
        for (float height : spot.meshed)
            onMesh |= std::fabs(height - z) < 0.5f;
        if (spot.startOnMesh && onMesh)
        {
            _type = spot.partial ? PATHFIND_INCOMPLETE : PATHFIND_NORMAL;
            _length = spot.way;
        }
        else
        {
            _type = PathType(PATHFIND_NORMAL | PATHFIND_NOT_USING_PATH);
            _length = std::sqrt((x - _owner->x) * (x - _owner->x) + (y - _owner->y) * (y - _owner->y) +
                                (z - _owner->z) * (z - _owner->z));
        }
        _path = { { _owner->x, _owner->y, _owner->z }, { x, y, z } };
        return true;
    }
    Movement::PointsArray const& GetPath() const { return _path; }
    float getPathLength() const { return _length; }
    PathType GetPathType() const { return _type; }

private:
    Player* _owner;
    PathType _type = PATHFIND_NOPATH;
    float _length = 0.0f;
    Movement::PointsArray _path;
};

struct LastMovement
{
    uint32 noFloorSpotSaidMs = 0;
};
LastMovement lastMovement;
uint32 clockMs = 0;
uint32 getMSTime() { return clockMs; }
uint32 getMSTimeDiff(uint32 from, uint32 to) { return to - from; }

std::vector<std::string> lines;
std::string Text(std::string const& value) { return value; }
std::string Text(uint32 value) { return std::to_string(value); }
std::string Text(float value)
{
    std::string const digits = std::to_string(value);
    return digits.substr(0, digits.find('.') + 2);
}
template <class... Args>
void Say(char const* logger, char const* format, Args const&... args)
{
    check(std::string(logger) == "playerbots", "the line goes to the playerbots' log");
    std::string line = format;
    for (std::string const& value : std::vector<std::string>{ Text(args)... })
    {
        std::size_t const from = line.find('{');
        std::size_t const to = line.find('}', from);
        check(from != std::string::npos && to != std::string::npos, "a value of the line has no place");
        line.replace(from, to + 1 - from, value);
    }
    check(line.find('{') == std::string::npos, "a place of the line has no value");
    lines.push_back(line);
}
#define LOG_INFO(logger, ...) Say(logger, __VA_ARGS__)
#define AI_VALUE(type, name) (lastMovementOf(name))
LastMovement& lastMovementOf(std::string const& name)
{
    check(name == "last movement", "the clock of the line is kept with the bot's last movement");
    return lastMovement;
}

class MovementAction
{
public:
    explicit MovementAction(Player* owner) : bot(owner) {}
    const Movement::PointsArray SearchForBestPath(float x, float y, float z, float& modified_z, int maxSearchCount = 5,
                                                  bool normal_only = false, float step = 8.0f);
    void SayNoFloor(char const* door, uint32& saidMs, float x, float y, float z, float ground);
    std::string const getName() const { return "dungeon clear follow"; }

private:
    Player* bot;
};

#include "NoFloorMeshTile.inc"
#include "NoFloorSearch.inc"
#include "NoFloorSay.inc"

namespace
{
// Where a move to the slot at the height asked for ends; INVALID_HEIGHT is a move refused.
float Ends(float asked, float botZ = 190.5f, bool normalOnly = false)
{
    Player bot;
    bot.z = botZ;
    MovementAction action(&bot);
    waterAsked = 0;
    tilesAsked = 0;
    pathsBuilt = 0;
    lines.clear();
    float z = 0.0f;
    action.SearchForBestPath(185.0f, 888.5f, asked, z, 5, normalOnly);
    return z;
}

Spot Floor(float height)
{
    Spot s;
    s.floors = { height };
    s.meshed = { height };
    s.terrain = -489.1f;
    return s;
}

// 2026-12-31, Rom'ogg, seed 36: the healer's camp slot had no floor. The core answered with the terrain 680yd below,
// and she walked there in a straight line, before the fight and out of it.
void ASpotWithoutAFloorIsRefused()
{
    spot = Spot();
    spot.terrain = -489.1f;
    check(Ends(191.1f) == INVALID_HEIGHT, "a slot whose ground is the terrain under the dungeon is refused");
    check(Ends(191.1f, 190.5f, true) == INVALID_HEIGHT, "and with normal_only");
    // A gap in the upper floor with another one 5yd below it, and no mesh near. (Not the druid's spot of that night,
    // (190.4,903.5): mesh lies 0.2yd beside it, so its way uses the mesh and ends there.)
    spot.floors = { 186.4f };
    check(Ends(191.4f) == INVALID_HEIGHT, "a floor 5yd below the one asked for is another one");
}

void AFloorNearTheHeightAskedForIsTakenWithoutTheMesh()
{
    // A hole in the mesh: the straight line is all there is, and its end is on the floor.
    spot = Floor(191.4f);
    spot.meshed.clear();
    check(Ends(191.1f) == 191.4f, "no mesh, and the floor is there");
    check(Ends(194.3f) == 191.4f, "2.9yd below the height asked for");
    check(Ends(194.5f, 194.5f) == INVALID_HEIGHT, "3.1yd below it, and below the bot");
    check(Ends(194.5f, 194.3f) == 191.4f, "3.1yd below it, and 2.9yd below the bot");
    check(Ends(190.0f) == 191.4f, "a floor above the height asked for");
}

// ReachCombatTo asks for a point on the straight line to its target. Towards somebody in the air that point hangs in the
// air, over the floor the bot stands on.
void AStepTowardsATargetInTheAirIsTaken()
{
    // Malygos' second phase: the bot on the platform at 266.1, a Scion of Eternity 50yd away and 20yd up.
    spot = Spot();
    spot.floors = { 266.1f };
    spot.terrain = -100.0f;
    check(Ends(270.3f, 266.1f) == 266.1f, "a caster's step towards the Scion");
    // A Nexus Lord 22yd away and 8yd up.
    check(Ends(269.5f, 266.1f) == 266.1f, "a melee step towards the Nexus Lord");
    check(lines.empty() && tilesAsked == 0, "without asking for the mesh");
    spot.floors.clear();
    spot.terrain = 266.1f - 680.0f;
    check(Ends(270.3f, 266.1f) == INVALID_HEIGHT, "the same step over a gap");
}

// Without a tile every path is a straight line, on the best floor too, so it says nothing about the spot. Then the move
// is taken, as it was before the patch.
void WithoutAMeshNobodyKnows()
{
    // Thrown 5yd up, the bot asks for its own height.
    spot = Spot();
    spot.floors = { 266.1f };
    spot.terrain = 266.1f - 680.0f;
    check(Ends(271.1f, 271.1f) == INVALID_HEIGHT, "over a hole in a mesh that is there");
    tileLoaded = [](int, int) { return false; };  // the Lich King's platform: pathfinding is on, and there is no tile
    check(Ends(271.1f, 271.1f) == 266.1f, "no tile, and the floor is 5yd below");
    spot.floors.clear();
    check(Ends(271.1f, 271.1f) == spot.terrain, "no tile, and the ground is far below");
    ResetMesh();
    mapHasMesh = false;  // the Eye of Eternity
    check(Ends(271.1f, 271.1f) == spot.terrain, "pathfinding is off");
    check(lines.empty() && waterAsked == 0, "nothing to say, and no water to ask for");
}

void TheTileIsTheSpotsOwn()
{
    Map map;
    int const column = TileOf(185.0f);
    int const row = TileOf(888.5f);
    check(column != row, "a spot whose two axes differ");
    tileLoaded = [=](int x, int y) { return x == column && y == row; };
    check(MeshTile::IsAt(&map, 185.0f, 888.5f, 191.1f), "the spot's tile is there");
    check(!MeshTile::IsAt(&map, 888.5f, 185.0f, 191.1f), "x and y aren't mixed up");
    check(!MeshTile::IsAt(&map, 185.0f + 534.0f, 888.5f, 191.1f), "the next tile isn't there");
    check(!MeshTile::IsAt(&map, 185.0f, -30000.0f, 191.1f), "a spot outside the world");
    spot = Spot();
    spot.terrain = -489.1f;
    check(Ends(191.1f) == INVALID_HEIGHT, "a move there asks for that tile");
}

// Beauty's room, seed 42: the healer sank to z 50 on her way to a slot over a gap.
void ABotUnderTheFloorIsSentNoDeeper()
{
    spot = Spot();
    spot.terrain = -489.1f;
    check(Ends(76.0f, 50.0f) == INVALID_HEIGHT, "her slot has no floor, and the terrain lies far below her too");
    // Whoever lies on the terrain already goes no deeper there. Walking along it stays possible, as before the patch.
    check(Ends(76.0f, -489.1f) == -489.1f, "along the terrain");
}

// Every way on the mesh stays as it is, however far below the height asked for its floor lies: a target in the air.
void AWayOnTheMeshIsNeverRefused()
{
    spot = Floor(191.4f);
    check(Ends(191.4f) == 191.4f, "the floor as asked for");
    check(pathsBuilt == 1, "taken at the first look");
    check(waterAsked == 0, "without asking for water");
    check(Ends(215.0f) == 191.4f, "a height in the air over a floor the mesh knows");
    check(waterAsked == 0 && tilesAsked == 0, "without asking for water or a tile");
    spot.partial = true;
    check(Ends(215.0f) == 191.4f, "and with half a way");
    check(lines.empty(), "nothing to say");
}

// Under the floor a bot has no polygon at its START. Its way back up is the straight line too, and seed 5's healer
// lived by it.
void TheWayBackUpStaysOpen()
{
    spot = Floor(191.4f);
    spot.startOnMesh = false;
    check(Ends(191.1f, 177.0f) == 191.4f, "from 14yd under the floor");
    check(Ends(191.1f, -489.1f) == 191.4f, "from the terrain under the dungeon");
    check(lines.empty(), "nothing to say");
}

// The look 8yd lower finds the terrain. For whoever lies down there that is no way down, and it is far shorter than the
// one back up. The spot has a floor, so that ground is not its floor: only a height within 0.5yd of it skipped that look.
void WhoeverLiesOnTheTerrainGoesBackUpToTheFloor()
{
    spot = Floor(191.4f);
    spot.startOnMesh = false;
    check(Ends(193.4f, -489.1f) == 191.4f, "asked for 2yd above the floor");
    check(Ends(192.0f, -489.1f) == 191.4f, "asked for 0.6yd above the floor");
    check(Ends(190.8f, -489.1f) == 191.4f, "asked for 0.6yd below the floor");
    check(Ends(191.95f, -489.1f) == 191.4f, "asked for the mesh's height, which lies a little off the floor");
    check(Ends(193.4f, -489.1f, true) == 191.4f, "asked for 2yd above it, with normal_only");
    check(lines.empty(), "nothing to say");
}

void WaterIsNoMissingFloor()
{
    // Throne of the Tides: a spot in the water, its ground far below. The straight line is the true way.
    spot = Spot();
    spot.floors = { 160.0f };
    spot.waterFrom = 150.0f;
    spot.waterTo = 230.0f;
    check(Ends(191.1f) == 160.0f, "a spot in the water");
    check(waterAsked >= 1, "the water is asked for once the height doesn't fit");
    spot.waterTo = 180.0f;
    check(Ends(191.1f) == INVALID_HEIGHT, "a spot over the water isn't in it");
}

// The search looks 8 and 16yd above and below as well. A floor it takes there passes the same test: found by the mesh,
// and shorter than what the first look had.
void TheOtherHeightsPassTheSameTest()
{
    spot = Spot();
    spot.terrain = -489.1f;
    spot.floors = { 198.0f };
    spot.meshed = { 198.0f };
    check(Ends(191.1f) == 198.0f, "a floor above, on the mesh");
    check(lines.empty(), "a move that isn't refused says nothing");
    spot.meshed.clear();
    spot.floors.clear();
    check(Ends(191.1f) == INVALID_HEIGHT, "none of the five heights has a floor");
}

void ARefusalIsSaidOnceAMinute()
{
    spot = Spot();
    spot.terrain = -489.5f;
    lastMovement = LastMovement();
    clockMs = 0;
    check(Ends(191.0f) == INVALID_HEIGHT && lines.size() == 1, "a refused move is said, at the clock's zero too");
    check(lines[0] == "move_no_floor door=spot bot=188 map=645 at=217.5,974.5,190.5 asked=185.0,888.5,191.0 "
                      "ground=-489.5 by=dungeon clear follow",
          "with the bot, the map, where it stays, the spot, the ground found and the action that asked");
    clockMs = 59999;
    check(Ends(191.0f) == INVALID_HEIGHT && lines.empty(), "still refused within the minute, and not said again");
    clockMs = 60001;
    check(Ends(191.0f) == INVALID_HEIGHT && lines.size() == 1, "said again after a minute");
    clockMs = 60002;
    check(Ends(191.0f) == INVALID_HEIGHT && lines.empty(), "and the minute begins anew");
}
}  // namespace

int main()
{
    // Each test on its own, so that a run names everything that fails.
    int failed = 0;
    for (void (*test)() : {
             &ASpotWithoutAFloorIsRefused,
             &AFloorNearTheHeightAskedForIsTakenWithoutTheMesh,
             &AStepTowardsATargetInTheAirIsTaken,
             &WithoutAMeshNobodyKnows,
             &TheTileIsTheSpotsOwn,
             &ABotUnderTheFloorIsSentNoDeeper,
             &AWayOnTheMeshIsNeverRefused,
             &TheWayBackUpStaysOpen,
             &WhoeverLiesOnTheTerrainGoesBackUpToTheFloor,
             &WaterIsNoMissingFloor,
             &TheOtherHeightsPassTheSameTest,
             &ARefusalIsSaidOnceAMinute,
         })
    {
        ResetMesh();
        try
        {
            test();
        }
        catch (std::runtime_error const&)
        {
            ++failed;
        }
    }
    if (failed)
        return 1;
    std::cout << "no floor tests passed\n";
    return 0;
}
