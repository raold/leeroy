// Patches 0094 and 0122: the targets Throne of the Tides' rules give, and where a bot stands in phase 3 of Ozumat and
// its tank in phase 2.
// TottForcedTarget, TottHoldsByNeptulon, TottBackToNeptulon and the Ozumat lookups under them come from the applied
// module; the map and its creatures, the instance script, the clock and the bot are game boundaries.
#include <cmath>
#include <cstdint>
#include <functional>
#include <initializer_list>
#include <iostream>
#include <map>
#include <mutex>
#include <stdexcept>
#include <unordered_map>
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
    std::cerr << "tott ozumat regression: " << what << "\n";
    throw std::runtime_error(what);
}

bool same(float a, float b) { return std::fabs(a - b) < 0.01f; }
}  // namespace

enum EncounterState
{
    NOT_STARTED = 0,
    IN_PROGRESS = 1,
    FAIL = 2,
    DONE = 3
};
struct InstanceScript
{
    EncounterState ozumat = IN_PROGRESS;
    EncounterState GetBossState(uint32 id) const { return id == DATA_TOTT_OZUMAT ? ozumat : NOT_STARTED; }
};

enum UnitFlags : uint32
{
    UNIT_FLAG_NOT_SELECTABLE = 0x02000000
};

// The server's clock, in milliseconds.
uint32 now = 5000;
uint32 getMSTime() { return now; }
uint32 GetMSTimeDiffToNow(uint32 then) { return now - then; }

struct ObjectGuid
{
    uint64 raw = 0;
    bool IsEmpty() const { return raw == 0; }
    void Clear() { raw = 0; }
    uint64 GetRawValue() const { return raw; }
};

struct Position
{
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    Position() = default;
    Position(float px, float py, float pz) : x(px), y(py), z(pz) {}
    float GetPositionX() const { return x; }
    float GetPositionY() const { return y; }
    float GetPositionZ() const { return z; }
};

struct Creature;
std::vector<Creature*> world;    // the creatures on the map
std::map<uint32, int> searches;  // grid searches, by the entry looked for

struct WorldObject : Position
{
    float GetExactDist(WorldObject const* other) const
    {
        return std::sqrt((x - other->x) * (x - other->x) + (y - other->y) * (y - other->y) +
                         (z - other->z) * (z - other->z));
    }
    Creature* FindNearestCreature(uint32 entry, float range) const;
    bool IsWithinDistInMap(WorldObject const* other, float range) const { return GetExactDist(other) <= range; }
};

struct Unit : WorldObject
{
    bool alive = true;
    bool friendly = false;
    ObjectGuid guid;
    virtual ~Unit() = default;
    bool IsAlive() const { return alive; }
    bool IsFriendlyTo(Unit const* /*other*/) const { return friendly; }
    ObjectGuid GetGUID() const { return guid; }
};

struct Creature : Unit
{
    uint32 entry = 0;
    uint32 flags = 0;
    bool shielded = false;
    uint32 GetEntry() const { return entry; }
    bool HasUnitFlag(UnitFlags flag) const { return flags & flag; }
    bool HasAura(uint32 spell) const { return spell == SPELL_NAZJAR_WATERSPOUT && shielded; }
};

Creature* WorldObject::FindNearestCreature(uint32 entry, float range) const
{
    ++searches[entry];
    Creature* nearest = nullptr;
    for (Creature* creature : world)
        if (creature->entry == entry && creature->IsAlive() && GetExactDist(creature) <= range &&
            (!nearest || GetExactDist(creature) < GetExactDist(nearest)))
            nearest = creature;
    return nearest;
}

namespace ObjectAccessor
{
Creature* GetCreature(WorldObject const& /*on*/, ObjectGuid const& guid)
{
    for (Creature* creature : world)
        if (creature->guid.raw == guid.raw)
            return creature;
    return nullptr;
}
}  // namespace ObjectAccessor

struct Player : Unit
{
    uint32 map = TOTT_MAP_ID;
    uint32 instanceId = 1;
    InstanceScript* instance = nullptr;
    bool tank = false;
    bool healer = false;
    bool ranged = false;
    bool inReach = false;  // within Ozumat's melee reach
    bool sees = true;      // a clear line to Ozumat
    int sightChecks = 0;
    uint32 GetMapId() const { return map; }
    uint32 GetInstanceId() const { return instanceId; }
    InstanceScript* GetInstanceScript() const { return instance; }
    bool IsWithinMeleeRange(Unit const* /*target*/) const { return inReach; }
    bool IsWithinLOSInMap(WorldObject const* /*target*/)
    {
        ++sightChecks;
        return sees;
    }
};

struct PlayerbotAI
{
    static bool IsTank(Player const* bot) { return bot->tank; }
    static bool IsHeal(Player const* bot) { return bot->healer; }
    static bool IsRanged(Player const* bot) { return bot->ranged; }
};

float const TARGET_RANGE = 60.0f;
float const OZUMAT_RANGE = 200.0f;
float const ARRIVED = 2.0f;
float const HAZARD_SEARCH = 30.0f;
uint32 const RECHECK = 1000;

// R8 and R2 are decided elsewhere; here they give what a test sets.
Player* enslaved = nullptr;
Player* TottEnslavedMember(Player*) { return enslaved; }
Creature* nazjar = nullptr;
Creature* TottEngaged(Player*, uint32 entry) { return entry == NPC_LADY_NAZJAR ? nazjar : nullptr; }
// The ranked choice among creatures near a point: what it was asked for, by which rank, whether one for all, and what
// it gives.
std::vector<uint32> asked;
std::function<int(Creature*)> askedRank;
bool askedShared = false;
Unit* ranked = nullptr;
template <class Rank>
Unit* Ranked(Player*, WorldObject*, std::initializer_list<uint32> entries, float, Rank rank, bool shared = false)
{
    asked.assign(entries.begin(), entries.end());
    askedRank = rank;
    askedShared = shared;
    return ranked;
}

#include "TottPointOf.inc"
#include "TottLiveHazard.inc"
;
// The live hazards around Neptulon, as a test lays them out.
std::vector<LiveHazard> nearNeptulon;
std::vector<LiveHazard> LiveHazards(Player*, WorldObject*, float) { return nearNeptulon; }
#include "TottZonesOf.inc"
#include "TottKeptCreature.inc"
;
#include "TottOzumatFight.inc"
;
#include "TottOzumatSight.inc"
;
std::mutex ozumatMutex;
std::unordered_map<uint32, OzumatFight> ozumatFights;
std::unordered_map<uint64, OzumatSight> ozumatSight;
#include "TottKeptOrFound.inc"
#include "TottSeesOzumat.inc"
#include "TottOzumatRunning.inc"
#include "TottForcedTarget.inc"
#include "TottHoldsByNeptulon.inc"
#include "TottBackToNeptulon.inc"

namespace
{
constexpr float DEGREE = 3.14159265f / 180.0f;
InstanceScript script;
Creature neptulon;
Creature ozumat;
Creature invader;

Position At(Position const& from, float bearingDegrees, float distance)
{
    return Position(from.x + std::cos(bearingDegrees * DEGREE) * distance,
                    from.y + std::sin(bearingDegrees * DEGREE) * distance, from.z);
}

// A member of the group, each with its own guid.
Player Member(uint64 guid, Position const& at)
{
    Player bot;
    bot.guid.raw = guid;
    bot.x = at.x;
    bot.y = at.y;
    bot.z = at.z;
    bot.instance = &script;
    return bot;
}

bool Is(std::vector<uint32> const& entries, std::initializer_list<uint32> expected)
{
    return entries == std::vector<uint32>(expected);
}
}  // namespace

int main()
{
    neptulon.entry = NPC_TOTT_NEPTULON;
    neptulon.guid.raw = 10;
    neptulon.x = -146.87f;
    neptulon.y = 981.53f;
    neptulon.z = 230.48f;
    ozumat.entry = NPC_OZUMAT;
    ozumat.guid.raw = 20;
    ozumat.x = -111.39f;
    ozumat.y = 933.09f;
    ozumat.z = 273.88f;
    ozumat.flags = UNIT_FLAG_NOT_SELECTABLE;
    invader.entry = NPC_OZUMAT_DEEP_MURLOC_INVADER;
    world = {&neptulon};
    ranked = &invader;

    // R2/I3: while Waterspout shields Naz'jar, damage dealers take her adds by rank; the tank holds them by threat and
    // healers heal.
    Creature lady;
    lady.entry = NPC_LADY_NAZJAR;
    lady.shielded = true;
    nazjar = &lady;
    Player dps = Member(100, At(neptulon, 100.0f, 10.0f));
    Player tank = Member(101, At(neptulon, 90.0f, 10.0f));
    tank.tank = true;
    Player healer = Member(102, At(neptulon, 80.0f, 10.0f));
    healer.healer = true;
    healer.ranged = true;
    check(TottForcedTarget(&dps) == &invader && Is(asked, {NPC_NAZJAR_TEMPEST_WITCH, NPC_NAZJAR_HONOR_GUARD}) &&
              !askedShared,
          "R2: a damage dealer takes the Tempest Witches, then the Honor Guard");
    check(!TottForcedTarget(&tank) && !TottForcedTarget(&healer), "I3/R2: the tank and the healer are given none");
    lady.shielded = false;
    check(!TottForcedTarget(&dps), "R2: once the shield is down, the usual choice");
    Player charmed = Member(103, At(neptulon, 0.0f, 5.0f));
    enslaved = &charmed;
    check(TottForcedTarget(&dps) == &charmed, "R8: an enslaved member comes before anything else");
    enslaved = nullptr;
    nazjar = nullptr;

    // R9 and m4: phase 1 has no Ozumat. Every bot of the instance shares one search for him a second.
    searches.clear();
    check(TottForcedTarget(&dps) == &invader && Is(asked, {NPC_OZUMAT_DEEP_MURLOC_INVADER}) && !askedShared,
          "R9: phase 1: the Deep Murloc Invaders");
    check(!TottForcedTarget(&tank) && !TottForcedTarget(&healer), "I3/R9: not for the tank or the healer");
    check(!TottHoldsByNeptulon(&dps, false), "R11: no hold by Neptulon in phase 1");
    check(searches[NPC_OZUMAT] == 1, "m4: phase 1 looks for Ozumat once");
    check(searches[NPC_TOTT_NEPTULON] == 1, "N1: every bot of the instance finds Neptulon with one search");
    now += 999;
    TottForcedTarget(&dps);
    check(searches[NPC_OZUMAT] == 1, "m4: and not again within the second, by any bot of the instance");
    now += 1;
    TottForcedTarget(&dps);
    check(searches[NPC_OZUMAT] == 2, "m4: a second later, once more");

    // R10: phase 2, he is up but cannot be targeted. Found once, he is never searched for again: his guid is kept for
    // the instance.
    world.push_back(&ozumat);
    now += 1000;
    check(TottForcedTarget(&dps) == &invader &&
              Is(asked, {NPC_OZUMAT_VICIOUS_MINDLASHER, NPC_OZUMAT_FACELESS_SAPPER}) && askedShared,
          "R10: phase 2: the Mindlashers phase 1 left, then the Faceless Sappers, one for all");
    Creature sapper;
    sapper.entry = NPC_OZUMAT_FACELESS_SAPPER;
    sapper.x = -168.227f;
    sapper.y = 963.314f;
    sapper.z = 230.0f;
    check(askedRank(&sapper) == 1, "R10: a sapper on the platform is ranked by its distance from Neptulon");
    sapper.z = 306.8f;
    check(askedRank(&sapper) < 0, "R10: where the script lets it fall from, it isn't yet");
    check(!TottForcedTarget(&tank) && !TottForcedTarget(&healer), "I3/R10: not for the tank or the healer");
    check(searches[NPC_OZUMAT] == 3, "m4: he is found");
    for (int tick = 0; tick < 10; ++tick)
    {
        now += 1000;
        TottForcedTarget(&dps);
        TottHoldsByNeptulon(&tank, false);
    }
    check(searches[NPC_OZUMAT] == 3, "m4: and then kept, with no search");
    check(searches[NPC_TOTT_NEPTULON] == 1, "N1: Neptulon is kept too, tick after tick, for every bot");
    Player elsewhere = Member(104, At(neptulon, 100.0f, 10.0f));
    elsewhere.instanceId = 2;
    TottForcedTarget(&elsewhere);
    check(searches[NPC_OZUMAT] == 4, "m4: another instance looks for its own");
    check(searches[NPC_TOTT_NEPTULON] == 2, "N1: and for its own Neptulon");

    // R10: in phase 2 the tank with nobody to hold waits by Neptulon, and comes back from further than 20 yd. With
    // somebody to hold it goes where its usual choice takes it, and nobody else waits.
    Position wait;
    Player off = Member(120, At(neptulon, 200.0f, 40.0f));
    off.tank = true;
    TottRules::Point const post = TottRules::TowardNeptulon(PointOf(&off), PointOf(&neptulon));
    check(TottHoldsByNeptulon(&off, true) && TottBackToNeptulon(&off, true, wait) && same(wait.x, post.x) &&
              same(wait.y, post.y),
          "R10: 40 yd off with nobody to hold, the tank walks back to him");
    check(!TottHoldsByNeptulon(&off, false) && !TottBackToNeptulon(&off, false, wait),
          "R10: with somebody to hold it is free to go");
    check(TottHoldsByNeptulon(&tank, true) && !TottBackToNeptulon(&tank, true, wait), "R10: 10 yd off it stays");
    Player far40 = Member(121, At(neptulon, 200.0f, 40.0f));
    check(!TottHoldsByNeptulon(&far40, true) && !TottBackToNeptulon(&far40, true, wait), "R10: only the tank waits");

    // R11: phase 3, everyone but the healers on Ozumat, and everyone held by Neptulon.
    ozumat.flags = 0;
    check(TottForcedTarget(&dps) == &ozumat && TottForcedTarget(&tank) == &ozumat, "R11: phase 3: Ozumat");
    check(!TottForcedTarget(&healer), "I3/R11: not for a healer");
    check(TottHoldsByNeptulon(&dps, false), "R11: phase 3 holds everyone by Neptulon");
    Player blind = Member(105, At(neptulon, 100.0f, 10.0f));
    blind.sees = false;
    check(!TottForcedTarget(&blind), "R11: not while the bot cannot see him");
    Player distant = Member(115, At(neptulon, 0.0f, 250.0f));
    check(!TottForcedTarget(&distant) && !TottHoldsByNeptulon(&distant, false),
          "N1: a bot more than 200 yd from Neptulon is not in his fight, though he is kept");

    // I5/R11 as amended: a melee bot out of his reach, or any bot that cannot see him, goes to Neptulon's Ozumat side;
    // the others stay within 20 yd of Neptulon.
    std::vector<TottRules::Point> const spots = TottRules::SpotsTowardOzumat(PointOf(&neptulon), PointOf(&ozumat));
    Position to;
    Player archer = Member(106, At(neptulon, 200.0f, 10.0f));
    archer.ranged = true;
    check(!TottBackToNeptulon(&archer, false, to), "I5/R11: a ranged bot that sees him stays, in reach or not");
    Player hidden = Member(107, At(neptulon, 200.0f, 10.0f));
    hidden.ranged = true;
    hidden.inReach = true;
    hidden.sees = false;
    check(TottBackToNeptulon(&hidden, false, to) && same(to.x, spots[0].x) && same(to.y, spots[0].y),
          "I5/R11: a ranged bot that cannot see him goes to the first spot on his side");
    Player brawler = Member(108, At(neptulon, 200.0f, 10.0f));
    check(TottBackToNeptulon(&brawler, false, to) && same(to.x, spots[0].x) && same(to.y, spots[0].y),
          "I5/R11: a melee bot out of his reach goes there too");
    Player striker = Member(109, At(neptulon, 200.0f, 10.0f));
    striker.inReach = true;
    check(!TottBackToNeptulon(&striker, false, to), "I5/R11: a melee bot in his reach stays");
    Player stray = Member(110, At(neptulon, 200.0f, 40.0f));
    stray.inReach = true;
    TottRules::Point const back = TottRules::TowardNeptulon(PointOf(&stray), PointOf(&neptulon));
    check(TottBackToNeptulon(&stray, false, to) && same(to.x, back.x) && same(to.y, back.y),
          "R11: one that strayed past 20 yd walks back toward Neptulon");

    // M8/R11: a spot in a hazard is passed over for the next.
    Creature blight;
    blight.entry = NPC_OZUMAT_BLIGHT;
    blight.x = spots[0].x;
    blight.y = spots[0].y;
    blight.z = spots[0].z;
    nearNeptulon = {LiveHazard{&blight, TottRules::HazardOf(NPC_OZUMAT_BLIGHT, 0), 3.0f}};
    Player wary = Member(111, At(neptulon, 200.0f, 10.0f));
    check(TottBackToNeptulon(&wary, false, to) && same(to.x, spots[1].x) && same(to.y, spots[1].y),
          "M8/R11: with a Blight on the first spot, the next");
    nearNeptulon.clear();

    // m3: on a spot is measured on the ground: the floor by Neptulon need not be at his height.
    Player landed = Member(112, Position(spots[0].x + 1.5f, spots[0].y, spots[0].z - 3.0f));
    landed.sees = false;
    check(!TottBackToNeptulon(&landed, false, to),
          "m3: 1.5 yd from its spot on the ground, 3 yd below it: it is there");
    Player shy = Member(113, Position(spots[0].x + 2.5f, spots[0].y, spots[0].z));
    shy.sees = false;
    check(TottBackToNeptulon(&shy, false, to), "m3: 2.5 yd short of it, it walks on");

    // m4: a bot's line to Ozumat is checked at most once a second, whichever rule asks.
    Player watcher = Member(114, At(neptulon, 200.0f, 10.0f));
    watcher.ranged = true;
    TottBackToNeptulon(&watcher, false, to);
    TottForcedTarget(&watcher);
    TottBackToNeptulon(&watcher, false, to);
    check(watcher.sightChecks == 1, "m4: once within the second");
    now += 999;
    TottBackToNeptulon(&watcher, false, to);
    check(watcher.sightChecks == 1, "m4: still once");
    now += 1;
    TottBackToNeptulon(&watcher, false, to);
    check(watcher.sightChecks == 2, "m4: a second later, again");

    // m4: a wipe despawns him and the next attempt brings a new Ozumat: the kept guid finds nothing, and he is looked
    // for at once.
    script.ozumat = FAIL;
    int const before = searches[NPC_OZUMAT];
    check(!TottForcedTarget(&dps) && !TottHoldsByNeptulon(&dps, false), "nothing while the encounter is not running");
    check(searches[NPC_OZUMAT] == before, "m4: and no search for him");
    world = {&neptulon};
    Creature second;
    second.entry = NPC_OZUMAT;
    second.guid.raw = 21;
    second.x = ozumat.x;
    second.y = ozumat.y;
    second.z = ozumat.z;
    second.flags = UNIT_FLAG_NOT_SELECTABLE;
    world.push_back(&second);
    script.ozumat = IN_PROGRESS;
    check(TottForcedTarget(&dps) == &invader &&
              Is(asked, {NPC_OZUMAT_VICIOUS_MINDLASHER, NPC_OZUMAT_FACELESS_SAPPER}),
          "m4: the next attempt's Ozumat is found at once");
    check(searches[NPC_OZUMAT] == before + 1, "m4: with one search");

    // N1: with Neptulon gone, the instance looks for him at most once a second, and keeps the next one it finds.
    Creature neptulonAgain = neptulon;
    neptulonAgain.guid.raw = 11;
    world = {&second};
    now += 1000;
    int const missing = searches[NPC_TOTT_NEPTULON];
    check(!TottForcedTarget(&dps) && !TottHoldsByNeptulon(&tank, false), "no Neptulon, no fight to follow");
    check(searches[NPC_TOTT_NEPTULON] == missing + 1, "N1: a missing Neptulon is looked for once");
    now += 999;
    TottForcedTarget(&dps);
    TottHoldsByNeptulon(&tank, false);
    check(searches[NPC_TOTT_NEPTULON] == missing + 1, "N1: and not again within the second, by any bot");
    world.push_back(&neptulonAgain);
    now += 1;
    check(TottForcedTarget(&dps) == &invader, "N1: a second later the new Neptulon is found");
    TottHoldsByNeptulon(&tank, false);
    check(searches[NPC_TOTT_NEPTULON] == missing + 2, "N1: with one search, and kept");

    dps.map = 0;
    check(!TottForcedTarget(&dps) && !TottBackToNeptulon(&dps, false, to), "nothing outside Throne of the Tides");

    std::cout << "tott ozumat: ok\n";
    return 0;
}
