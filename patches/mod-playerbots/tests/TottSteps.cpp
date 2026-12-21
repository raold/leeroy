// Patch 0094: how a bot steps out of Throne of the Tides' hazards. TottHazardSteps, TottSpotInMagmaSplash and the
// hazard scan under them come from the applied module; the creatures on the map, the bot and the spell tables are
// game boundaries.
#include <cmath>
#include <cstdint>
#include <iostream>
#include <list>
#include <map>
#include <stdexcept>
#include <vector>

#include "TOTTRules.h"

using uint8 = std::uint8_t;
using uint32 = std::uint32_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "tott steps regression: " << what << "\n";
    throw std::runtime_error(what);
}

bool same(float a, float b) { return std::fabs(a - b) < 0.01f; }
}  // namespace

constexpr uint8 MAX_SPELL_EFFECTS = 3;
struct SpellEffectInfo
{
    float radius = 0.0f;
    float CalcRadius() const { return radius; }
};
struct SpellInfo
{
    SpellEffectInfo Effects[MAX_SPELL_EFFECTS];
};
struct SpellCone
{
    std::int16_t cone_degrees;
};
std::map<uint32, SpellInfo> spellBook;
std::map<uint32, SpellCone> cones;
struct SpellMgr
{
    SpellInfo const* GetSpellInfo(uint32 id) const
    {
        auto const found = spellBook.find(id);
        return found == spellBook.end() ? nullptr : &found->second;
    }
    SpellCone const* GetSpellCone(uint32 id) const
    {
        auto const found = cones.find(id);
        return found == cones.end() ? nullptr : &found->second;
    }
};
SpellMgr spellMgr;
#define sSpellMgr (&spellMgr)

struct Position
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    float o = 0.0f;
    Position() = default;
    Position(float px, float py, float pz, float po = 0.0f) : x(px), y(py), z(pz), o(po) {}
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
    float GetOrientation() const { return o; }
};

float Between(Position const& a, Position const& b)
{
    return std::sqrt((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y) + (a.z - b.z) * (a.z - b.z));
}

struct Creature;
std::vector<Creature*> world;  // the creatures on the map

struct WorldObject : Position
{
    float GetExactDist(WorldObject const* other) const { return Between(*this, *other); }
    void GetCreatureListWithEntryInGrid(std::list<Creature*>& found, uint32 entry, float range) const;
};

struct Unit : WorldObject
{
    bool alive = true;
    bool friendly = false;
    float size = 1.5f;  // a player's combat reach
    virtual ~Unit() = default;
    bool IsAlive() const { return alive; }
    bool IsFriendlyTo(Unit const* /*other*/) const { return friendly; }
    float GetObjectSize() const { return size; }
    virtual Creature* ToCreature() { return nullptr; }
};

struct ObjectGuid
{
    uint32 entry = 0;
    uint32 GetEntry() const { return entry; }
};

struct TempSummon
{
    Creature* summoner = nullptr;
    ObjectGuid GetSummonerGUID() const;
    Unit* GetSummonerUnit() const;
};

struct Creature : Unit
{
    uint32 entry = 0;
    bool summoned = false;
    TempSummon summon;
    uint32 GetEntry() const { return entry; }
    TempSummon* ToTempSummon() { return summoned ? &summon : nullptr; }
    Creature* ToCreature() override { return this; }
};

ObjectGuid TempSummon::GetSummonerGUID() const { return {summoner ? summoner->entry : 0}; }
Unit* TempSummon::GetSummonerUnit() const { return summoner; }

void WorldObject::GetCreatureListWithEntryInGrid(std::list<Creature*>& found, uint32 entry, float range) const
{
    for (Creature* creature : world)
        if (creature->entry == entry && Between(*this, *creature) <= range)
            found.push_back(creature);
}

struct Player : Unit
{
    uint32 map = TOTT_MAP_ID;
    bool tank = false;
    uint32 GetMapId() const { return map; }
};

struct PlayerbotAI
{
    static bool IsTank(Player const* bot) { return bot->tank; }
};

float const HAZARD_SEARCH = 30.0f;
float const MAGMA_SPLASH_FALLBACK = 20.0f;

#include "TottPointOf.inc"
#include "TottPointOfPosition.inc"
#include "TottSpellRadius.inc"
#include "TottSummonerEntry.inc"
#include "TottLiveHazard.inc"
;
#include "TottLiveHazards.inc"
#include "TottZonesOf.inc"
#include "TottSpotInMagmaSplash.inc"
#include "TottHazardSteps.inc"

namespace
{
constexpr float DEGREE = 3.14159265f / 180.0f;
constexpr float SHARD_KEEP_OUT = 6.0f;   // 84945's 5 yd and a yard
constexpr float BLIGHT_KEEP_OUT = 11.0f;  // 83561's 10 yd and a yard
constexpr float SPLASH_REACH = 22.0f;    // 76170's 20 yd, a player's 1.5 and half a yard

std::list<Creature> pool;

Position At(Position const& from, float bearingDegrees, float distance)
{
    return Position(from.x + std::cos(bearingDegrees * DEGREE) * distance,
                    from.y + std::sin(bearingDegrees * DEGREE) * distance, from.z);
}

Creature* Spawn(uint32 entry, Position const& at, Creature* summoner = nullptr)
{
    pool.emplace_back();
    Creature* creature = &pool.back();
    creature->entry = entry;
    creature->x = at.x;
    creature->y = at.y;
    creature->z = at.z;
    creature->summoned = summoner != nullptr;
    creature->summon.summoner = summoner;
    world.push_back(creature);
    return creature;
}

// Erunak's Earth Shards: five, 5 yd apart, on his bearing to the member he aims at. Their order on the map is the
// order the grid gives them in, either way along the line.
void Shards(Creature* erunak, float bearingDegrees, bool farFirst)
{
    for (int i = 1; i <= 5; ++i)
        Spawn(NPC_TOTT_WORLD_TRIGGER, At(*erunak, bearingDegrees, 5.0f * (farFirst ? 6 - i : i)), erunak);
}

bool ClearOf(uint32 entry, float keepOut, Position const& spot)
{
    for (Creature* creature : world)
        if (creature->entry == entry && Between(*creature, spot) < keepOut)
            return false;
    return true;
}

bool InSplash(Creature* erunak, Position const& spot)
{
    return TottRules::InCone({erunak->x, erunak->y, erunak->z}, erunak->o, {spot.x, spot.y, spot.z}, 104.0f,
                             SPLASH_REACH);
}

Player Bot(Position const& at, bool tank)
{
    Player bot;
    bot.x = at.x;
    bot.y = at.y;
    bot.z = at.z;
    bot.tank = tank;
    return bot;
}
}  // namespace

int main()
{
    spellBook[SPELL_ERUNAK_EARTH_SHARDS].Effects[0].radius = 5.0f;
    spellBook[SPELL_OZUMAT_BLIGHT].Effects[0].radius = 10.0f;
    spellBook[SPELL_ERUNAK_MAGMA_SPLASH].Effects[0].radius = 20.0f;

    // R2-I1: Erunak aims his shards at a member behind him, so the line runs through R4's melee spot, 4 yd behind him
    // and short of the first shard. The bot steps square off the line, not along it through Erunak into his 3 yd ring
    // and his cone.
    Creature* erunak = Spawn(NPC_ERUNAK_STONESPEAKER, Position(0.0f, 0.0f, 50.0f));
    Shards(erunak, 180.0f, false);
    Player melee = Bot(Position(-4.0f, 0.3f, 50.0f), false);
    Creature* hazard = nullptr;
    float keepOut = 0.0f;
    std::vector<Position> steps = TottHazardSteps(&melee, hazard, keepOut);
    check(hazard && hazard->entry == NPC_TOTT_WORLD_TRIGGER && same(keepOut, SHARD_KEEP_OUT),
          "R5: the bot stands in the first shard's keep-out");
    check(!steps.empty() && same(steps[0].x, -4.0f) && same(std::fabs(steps[0].y), 7.0f),
          "R2-I1: a bot on Erunak's side of the first shard steps square off the line");
    for (Position const& step : steps)
        check(ClearOf(NPC_TOTT_WORLD_TRIGGER, SHARD_KEEP_OUT, step) && !InSplash(erunak, step),
              "R2-I1: every step a non-tank takes clears every shard, his 3 yd ring and his cone");

    // R2-I1: the tank, 4 yd in front of him, with the shards aimed at it: it steps square off the line too, never
    // along it through him. Only non-tanks keep out of Magma Splash, so the tank may keep a step in the cone.
    world.clear();
    erunak = Spawn(NPC_ERUNAK_STONESPEAKER, Position(0.0f, 0.0f, 50.0f));
    Shards(erunak, 0.0f, false);
    Player tank = Bot(Position(4.0f, 0.0f, 50.0f), true);
    steps = TottHazardSteps(&tank, hazard, keepOut);
    check(!steps.empty() && same(steps[0].x, 4.0f) && same(std::fabs(steps[0].y), 7.0f),
          "R2-I1: the tank in front of him steps square off the line");
    bool tankInCone = false;
    for (Position const& step : steps)
    {
        check(ClearOf(NPC_TOTT_WORLD_TRIGGER, SHARD_KEEP_OUT, step), "R2-I1: the tank's steps clear every shard");
        tankInCone = tankInCone || InSplash(erunak, step);
    }
    check(tankInCone, "R4: the tank stays in the cone: only non-tanks keep out of Magma Splash");

    // m1: a member the shards were aimed at stands on the line itself. It steps square off it to the side away from
    // Erunak's cone, whichever way along the line the grid lists the shards.
    world.clear();
    erunak = Spawn(NPC_ERUNAK_STONESPEAKER, Position(0.0f, 0.0f, 50.0f));
    Shards(erunak, 60.0f, true);
    Player onLine = Bot(At(*erunak, 60.0f, 12.0f), false);
    steps = TottHazardSteps(&onLine, hazard, keepOut);
    Position const awayFromCone = At(onLine, 150.0f, 7.0f);
    check(!steps.empty() && same(steps[0].x, awayFromCone.x) && same(steps[0].y, awayFromCone.y),
          "m1: a bot on the line steps off it on the side away from his cone");
    check(!InSplash(erunak, steps[0]), "m1: that side is out of the cone");

    // m1: with that side blocked, here by a Blight, it tries the other side before giving up.
    world.clear();
    erunak = Spawn(NPC_ERUNAK_STONESPEAKER, Position(0.0f, 0.0f, 50.0f));
    Shards(erunak, 150.0f, false);
    Player hemmed = Bot(At(*erunak, 150.0f, 12.0f), false);
    Spawn(NPC_OZUMAT_BLIGHT, At(hemmed, 240.0f, 12.0f));
    steps = TottHazardSteps(&hemmed, hazard, keepOut);
    Position const otherSide = At(hemmed, 60.0f, 7.0f);
    check(!steps.empty() && same(steps[0].x, otherSide.x) && same(steps[0].y, otherSide.y),
          "m1: with the side away from the cone blocked, it steps square off the line on the other side");
    check(ClearOf(NPC_OZUMAT_BLIGHT, BLIGHT_KEEP_OUT, steps[0]) && !InSplash(erunak, steps[0]),
          "m1: clear of the Blight and the cone");

    // I1: every step clears every live hazard, not just the one the bot stands in. Two phase 2 Blights side by side:
    // straight away from one lands in the other.
    world.clear();
    Spawn(NPC_OZUMAT_BLIGHT, Position(100.0f, 0.0f, 230.0f));
    Spawn(NPC_OZUMAT_BLIGHT, Position(118.0f, 0.0f, 230.0f));
    Player inPuddle = Bot(Position(106.0f, 0.5f, 230.0f), false);
    steps = TottHazardSteps(&inPuddle, hazard, keepOut);
    check(hazard && same(hazard->x, 100.0f) && same(keepOut, BLIGHT_KEEP_OUT), "I1/R12: it stands in the first Blight");
    check(!steps.empty(), "I1/R12: a turned step clears both");
    for (Position const& step : steps)
        check(ClearOf(NPC_OZUMAT_BLIGHT, BLIGHT_KEEP_OUT, step), "I1/R12: every step clears both Blights");
    inPuddle.map = 0;
    check(TottHazardSteps(&inPuddle, hazard, keepOut).empty() && !hazard, "no step outside Throne of the Tides");

    // M2/R4: Magma Splash counts the target's size, so its reach is the spell's radius, the bot's size and half a yard.
    // The arc is the spell_cone row's when there is one.
    world.clear();
    erunak = Spawn(NPC_ERUNAK_STONESPEAKER, Position(0.0f, 0.0f, 50.0f));
    Player player = Bot(Position(0.0f, 0.0f, 50.0f), false);
    check(TottSpotInMagmaSplash(&player, erunak, At(*erunak, 0.0f, 21.5f)), "M2/R4: a player 21.5 yd ahead is in it");
    check(!TottSpotInMagmaSplash(&player, erunak, At(*erunak, 0.0f, 22.5f)), "M2/R4: one 22.5 yd ahead is out of it");
    player.size = 3.0f;
    check(TottSpotInMagmaSplash(&player, erunak, At(*erunak, 0.0f, 23.0f)), "M2/R4: a larger bot is reached farther");
    player.size = 1.5f;
    check(TottSpotInMagmaSplash(&player, erunak, At(*erunak, 50.0f, 10.0f)), "R4: no cone row: 104 degrees");
    cones[SPELL_ERUNAK_MAGMA_SPLASH] = {90};
    check(!TottSpotInMagmaSplash(&player, erunak, At(*erunak, 50.0f, 10.0f)) &&
              TottSpotInMagmaSplash(&player, erunak, At(*erunak, 40.0f, 10.0f)),
          "R4: the spell_cone row's 90 degrees");
    check(TottSpotInMagmaSplash(&player, erunak, At(*erunak, 135.0f, 2.5f)), "R4: the 3 yd ring holds behind him");

    std::cout << "tott steps: ok\n";
    return 0;
}
