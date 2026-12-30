// Patch 0120: in phase 2 of Ozumat every damage dealer names the same target, and keeps it until it is dead. Ranked and
// Attackable come from the applied module; the map and its creatures and the bots are game boundaries.
#include <cmath>
#include <cstdint>
#include <initializer_list>
#include <iostream>
#include <list>
#include <stdexcept>
#include <vector>

#include "TOTTRules.h"

using uint32 = std::uint32_t;
using uint64 = std::uint64_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "tott shared target regression: " << what << "\n";
    throw std::runtime_error(what);
}
}  // namespace

enum UnitFlags : uint32
{
    UNIT_FLAG_NOT_SELECTABLE = 0x02000000
};

struct ObjectGuid
{
    uint64 raw = 0;
    bool operator<(ObjectGuid const& other) const { return raw < other.raw; }
};

struct Creature;
std::vector<Creature*> world;

struct WorldObject
{
    float x = 0.0f;
    float y = 0.0f;
    float GetExactDist(WorldObject const* other) const { return std::hypot(x - other->x, y - other->y); }
    void GetCreatureListWithEntryInGrid(std::list<Creature*>& found, uint32 entry, float range) const;
};

struct Unit : WorldObject
{
    bool alive = true;
    uint32 flags = 0;
    ObjectGuid guid;
    bool IsAlive() const { return alive; }
    bool HasUnitFlag(UnitFlags flag) const { return flags & flag; }
    ObjectGuid GetGUID() const { return guid; }
};

struct Creature : Unit
{
    uint32 entry = 0;
    uint32 GetEntry() const { return entry; }
};

void WorldObject::GetCreatureListWithEntryInGrid(std::list<Creature*>& found, uint32 entry, float range) const
{
    for (Creature* creature : world)
        if (creature->entry == entry && GetExactDist(creature) <= range)
            found.push_back(creature);
}

struct Player : Unit
{
    Unit const* hidden = nullptr;  // the one it has no line of sight to
    bool IsFriendlyTo(Unit const* /*unit*/) const { return false; }
    bool IsWithinLOSInMap(Unit const* unit) const { return unit != hidden; }
};

#include "TottSharedAttackable.inc"
#include "TottSharedRanked.inc"

namespace
{
Creature Add(uint32 entry, uint64 guid, float x, float y)
{
    Creature add;
    add.entry = entry;
    add.guid.raw = guid;
    add.x = x;
    add.y = y;
    return add;
}

Player At(float x, float y)
{
    Player bot;
    bot.x = x;
    bot.y = y;
    return bot;
}

int Rank(Creature* add) { return TottRules::OzumatRank(TottRules::OzumatPhase::Two, add->GetEntry(), 30.0f); }
}  // namespace

int main()
{
    Creature neptulon = Add(NPC_TOTT_NEPTULON, 1, 0.0f, 0.0f);
    Creature west = Add(NPC_OZUMAT_FACELESS_SAPPER, 12, -28.0f, 0.0f);
    Creature north = Add(NPC_OZUMAT_FACELESS_SAPPER, 11, 0.0f, 31.0f);
    Creature east = Add(NPC_OZUMAT_FACELESS_SAPPER, 13, 28.0f, 0.0f);
    Creature lasher = Add(NPC_OZUMAT_VICIOUS_MINDLASHER, 21, 10.0f, -10.0f);
    Creature lasher2 = Add(NPC_OZUMAT_VICIOUS_MINDLASHER, 20, -10.0f, -10.0f);
    Creature beast = Add(NPC_OZUMAT_BLIGHT_BEAST, 5, 1.0f, 0.0f);
    world = {&neptulon, &west, &north, &east, &lasher, &lasher2, &beast};
    Player atWest = At(-25.0f, 0.0f);
    Player atEast = At(25.0f, 0.0f);
    auto const shared = [&neptulon](Player& bot)
    {
        return Ranked(&bot, &neptulon,
                      {NPC_OZUMAT_VICIOUS_MINDLASHER, NPC_OZUMAT_FACELESS_SAPPER, NPC_OZUMAT_BLIGHT_BEAST}, 60.0f,
                      Rank, true);
    };

    check(shared(atWest) == &lasher2 && shared(atEast) == &lasher2, "R10: a Mindlasher first, the same one for all");
    lasher2.alive = false;
    check(shared(atWest) == &lasher && shared(atEast) == &lasher, "R10: then the other one");
    lasher.alive = false;
    check(shared(atWest) == &north && shared(atEast) == &north,
          "R10: then one sapper for all, not the nearest to each");
    atWest.x = -28.0f;
    check(shared(atWest) == &north, "R10: beside another, a bot stays on the one all of them hit");
    atEast.hidden = &north;
    check(shared(atEast) == &west, "R10: a bot that can't see it takes the next");
    north.alive = false;
    check(shared(atWest) == &west && shared(atEast) == &west, "R10: once it is dead, the next for all");
    west.flags = UNIT_FLAG_NOT_SELECTABLE;
    check(shared(atWest) == &east, "R10: never one that can't be attacked");
    east.alive = false;
    check(!shared(atWest) && !shared(atEast), "R10: a Blight Beast is nobody's by this order");

    // R2 and R9 keep their choice: the nearest to each bot.
    west.flags = 0;
    east.alive = true;
    check(Ranked(&atWest, &neptulon, {NPC_OZUMAT_FACELESS_SAPPER}, 60.0f, [](Creature*) { return 0; }) == &west &&
              Ranked(&atEast, &neptulon, {NPC_OZUMAT_FACELESS_SAPPER}, 60.0f, [](Creature*) { return 0; }) == &east,
          "the other rules give each bot the nearest");

    std::cout << "tott shared target: ok\n";
    return 0;
}
