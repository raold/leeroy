// The map's side of patch 0120's MeshTile::IsAt, for the tests of 0120 and 0121: whether pathfinding is on, and which of
// the mesh's tiles are loaded. As in the core the mesh counts its axes y, z, x, and a tile is a square of 533yd.
#ifndef NO_FLOOR_MESH_H
#define NO_FLOOR_MESH_H

#include <cmath>
#include <functional>
#include <stdexcept>

inline bool mapHasMesh = true;                    // pathfinding is on for the map
inline std::function<bool(int, int)> tileLoaded;  // by the tile's place along the world's x and y
inline int tilesAsked = 0;

inline int TileOf(float along) { return int(std::floor((along + 17066.66656f) / 533.33333f)); }
inline bool HasTile(float x, float y) { return tileLoaded(TileOf(x), TileOf(y)); }
inline void ResetMesh()
{
    mapHasMesh = true;
    tileLoaded = [](int, int) { return true; };
    tilesAsked = 0;
}

struct dtMeshTile
{
};
struct dtNavMesh
{
    void calcTileLoc(float const* point, int* tileX, int* tileY) const
    {
        *tileX = TileOf(point[0]);
        *tileY = TileOf(point[2]);
    }
    dtMeshTile const* getTileAt(int tileX, int tileY, int layer) const
    {
        // The core's array has no place before the first tile.
        if (tileX < 0 || tileY < 0)
            throw std::runtime_error("a tile outside the mesh is asked for");
        ++tilesAsked;
        return layer == 0 && tileLoaded(tileY, tileX) ? &tile : nullptr;
    }
    dtMeshTile tile;
};
struct MMapData
{
    dtNavMesh const* GetNavMesh() const { return &mesh; }
    dtNavMesh mesh;
};
struct MapCollisionData
{
    MMapData const& GetMMapData() const { return data; }
    MMapData data;
};
struct MeshedMap
{
    MapCollisionData const& GetMapCollisionData() const { return collision; }
    MapCollisionData collision;
};

struct Map;
struct DisableMgr
{
    static bool IsPathfindingEnabled(Map const*) { return mapHasMesh; }
};
namespace MeshTile
{
bool IsAt(Map const* map, float x, float y, float z);
}  // namespace MeshTile

#endif
