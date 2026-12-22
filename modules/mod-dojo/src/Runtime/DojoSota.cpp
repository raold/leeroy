// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#include "DojoSota.h"
#if DOJO_TRAINING_BUILD
#if defined(DOJO_OFFLINE_ACCEPTANCE) && DOJO_OFFLINE_ACCEPTANCE
#include "DojoHuman.h"
#include "DojoRaid.h"
#include "DojoRuntime.h"
#include "DojoSotaRules.h"
#include "AccountMgr.h"
#include "AllBattlegroundScript.h"
#include "AllGameObjectScript.h"
#include "AllMapScript.h"
#include "AllSpellScript.h"
#include "Battleground.h"
#include "BattlegroundMgr.h"
#include "BattlegroundSA.h"
#include "CharacterCache.h"
#include "Chat.h"
#include "CommandScript.h"
#include "Creature.h"
#include "DBCStores.h"
#include "GameObject.h"
#include "Group.h"
#include "Map.h"
#include "MotionMaster.h"
#include "ObjectAccessor.h"
#include "ObjectMgr.h"
#include "Opcodes.h"
#include "PathGenerator.h"
#include "Player.h"
#include "PlayerbotAI.h"
#include "PlayerbotFactory.h"
#include "Playerbots.h"
#include "PlayerScript.h"
#include "ServerScript.h"
#include "Spell.h"
#include "SpellInfo.h"
#include "UnitScript.h"
#include "Vehicle.h"
#include "World.h"
#include "WorldPacket.h"
#include "WorldScript.h"
#include "WorldSession.h"
#include "Util/DcBotProvisioning.h"
#include "Util/DcProvisionBudget.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <mutex>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

// The SotA planner (playerbots 0095-0096) is not in every dojo instance's playerbots tree (ruling F3). Without it the
// trial refuses to start; the probe and the region receipt read it, the observer's own fields do not.
#if __has_include("SotaPlan.h")
#include "SotaPlan.h"
#include "SotaWorld.h"
#define DOJO_HAS_SOTA_PLAN 1
#else
#define DOJO_HAS_SOTA_PLAN 0
#endif

using nlohmann::json;
using namespace Acore::ChatCommands;
namespace
{
// Fixed synthetic identities (ruling R14); the command never accepts a caller-supplied GUID. Slot = row % 15; rows
// 0-14 are Alliance, 15-29 Horde. Spec names follow DojoOffline's table; the DK and Druid slots name theirs (F16).
struct Fixture { char const* name; uint8 race; uint8 cls; char const* spec; bool healer; };
constexpr std::size_t SideSlots = 15;
constexpr std::size_t FixtureCount = 2 * SideSlots;
constexpr std::array<Fixture, FixtureCount> Fixtures{{
    {"Sotala", RACE_HUMAN, CLASS_WARRIOR, "arms pve", false}, {"Sotalb", RACE_DWARF, CLASS_PALADIN, "holy pve", true},
    {"Sotalc", RACE_HUMAN, CLASS_ROGUE, "combat pve", false}, {"Sotald", RACE_DRAENEI, CLASS_MAGE, "fire pve", false},
    {"Sotale", RACE_DWARF, CLASS_HUNTER, "mm pve", false}, {"Sotalf", RACE_DRAENEI, CLASS_SHAMAN, "resto pve", true},
    {"Sotalg", RACE_HUMAN, CLASS_DEATH_KNIGHT, "unholy pve", false},
    {"Sotalh", RACE_HUMAN, CLASS_WARLOCK, "affli pve", false}, {"Sotali", RACE_DWARF, CLASS_PRIEST, "holy pve", true},
    {"Sotalj", RACE_HUMAN, CLASS_PALADIN, "ret pve", false}, {"Sotalk", RACE_DRAENEI, CLASS_WARRIOR, "prot pve", false},
    {"Sotall", RACE_DWARF, CLASS_ROGUE, "combat pve", false}, {"Sotalm", RACE_HUMAN, CLASS_MAGE, "fire pve", false},
    {"Sotaln", RACE_DRAENEI, CLASS_HUNTER, "mm pve", false},
    {"Sotalo", RACE_DWARF, CLASS_DEATH_KNIGHT, "unholy pve", false},
    {"Sotaha", RACE_ORC, CLASS_WARRIOR, "arms pve", false}, {"Sotahb", RACE_TAUREN, CLASS_DRUID, "resto pve", true},
    {"Sotahc", RACE_BLOODELF, CLASS_ROGUE, "combat pve", false},
    {"Sotahd", RACE_BLOODELF, CLASS_MAGE, "fire pve", false}, {"Sotahe", RACE_ORC, CLASS_HUNTER, "mm pve", false},
    {"Sotahf", RACE_ORC, CLASS_SHAMAN, "resto pve", true},
    {"Sotahg", RACE_TAUREN, CLASS_DEATH_KNIGHT, "unholy pve", false},
    {"Sotahh", RACE_ORC, CLASS_WARLOCK, "affli pve", false}, {"Sotahi", RACE_BLOODELF, CLASS_PRIEST, "holy pve", true},
    {"Sotahj", RACE_BLOODELF, CLASS_PALADIN, "ret pve", false},
    {"Sotahk", RACE_TAUREN, CLASS_WARRIOR, "prot pve", false}, {"Sotahl", RACE_ORC, CLASS_ROGUE, "combat pve", false},
    {"Sotahm", RACE_BLOODELF, CLASS_MAGE, "fire pve", false}, {"Sotahn", RACE_TAUREN, CLASS_HUNTER, "mm pve", false},
    {"Sotaho", RACE_ORC, CLASS_DEATH_KNIGHT, "unholy pve", false}}};

constexpr uint32 SotaMap = 607, AbMap = 529;
constexpr uint32 GateCount = 6;  // core order: green, yellow, blue, red, purple, chamber (BG_SA_ANCIENT_GATE)
constexpr std::array<uint32, 3> BannerSlots{BG_SA_RIGHT_FLAG, BG_SA_LEFT_FLAG, BG_SA_CENTRAL_FLAG};  // east, west, central
constexpr uint32 CannonEntry = 27894, DemolisherEntry = 28781, ChargeItem = 39213;
constexpr uint32 OpenRelicSpell = 6247, RelicCriterionSpell = 65246, EndOfRoundSpell = 52459;
constexpr uint32 RelicMessageAlliance = 10063, RelicMessageHorde = 10064;  // LANG_BG_SA_*_CAPTURED_RELIC
constexpr std::array<uint32, 3> DamageSpells{52339, 60206, 52408};       // boulder, ram, seaforium; then "other"
constexpr std::array<uint32, 4> CastSpells{52338, 60206, 49872, 21651};  // boulder, ram, rocket blast, opening
constexpr uint32 SampleMs = 200, AttackedMs = 10000;                    // R18: health dropped within 10 s
constexpr uint32 DeserterSpell = 26013;  // a live leave (cap, abort, probe) gives it; cleared at each match start
// At the end the bots get this long to leave their vehicles and boats before `end` is counted and the dojo leaves.
constexpr uint32 EndGraceMs = 10000;
constexpr uint32 PrepareMs = 600000, LoginMs = 120000, ArriveMs = 120000, ProbeMs = 90000;
constexpr uint32 LeaveMs = 30000, LeaveRetryMs = 5000, LogoutMs = 60000;
constexpr uint32 SotaCapMs = 35u * 60000u, AbCapMs = 14u * 60000u;
constexpr float AtSeaX = 1700.f, SpreadRange = 100.f, SpawnRange = 15.f, PostRange = 25.f;
constexpr float DefenderSpawnX = 1209.7f, DefenderSpawnY = -65.16f;
// The docks (spec Appendix A, computed from the boats' animation data) and the core's late-joiner spot.
constexpr std::array<std::array<float, 2>, 3> Landings{{{1602.90f, -82.11f}, {1619.88f, 31.45f}, {1600.381f, -106.263f}}};
// The led case (review B M2, PM round 1): Dojomaster, the human fixture, takes the last Alliance slot and is the
// master of the first Alliance fixture. He has no client, so he never rides: in each Alliance attack warmup the dojo
// puts him at the start of the boat the led bot is not on (the core's own boat spots, BattlegroundSA's
// TeleportToEntrancePosition), and ashore at that boat's beach when the round goes live (the beach points are setup
// only, never measured against). The led bot must land with everyone and then follow him: samples from FollowGraceMs
// after it is ashore (attacking) or after the round starts (defending) count within FollowRange of him.
constexpr std::size_t LedRow = 0;
constexpr std::array<std::array<float, 3>, 2> BoatStarts{{{2682.936f, -830.368f, 15.f}, {2577.003f, 980.261f, 15.f}}};
constexpr std::array<std::array<float, 3>, 2> HumanBeach{{{1583.200f, -91.229f, 8.731f}, {1593.130f, 46.811f, 7.798f}}};
constexpr float FollowRange = 20.f;
constexpr uint32 FollowGraceMs = 20000;
constexpr uint32 BoatSpell = 12438;  // the core casts it on every attacker it puts on a boat
// The east boat sails from y -830 to the east dock, the west one from y +980: a body at sea is on the east boat's side
// when y < 0.
std::size_t BoatSide(float y) { return y < 0.f ? 0 : 1; }
// On a hull and not seated, as Seated() counts aboard: the core's transport GUID, never the transport object.
bool Aboard(Player const* p) { return !p->GetVehicle() && !p->GetTransGUID().IsEmpty(); }
// #593 review r2, N4: a body's boat in a warmup, its side while it is aboard or at sea; -1 ashore.
int8 BoatOf(Player const* p)
{
    return Aboard(p) || p->GetPositionX() > AtSeaX ? int8(BoatSide(p->GetPositionY())) : int8(-1);
}
json BoatName(int8 side) { return side < 0 ? json() : json(side == 0 ? "east" : "west"); }
// The receipts' pure rules (DojoSotaRules.h, TestSotaRules.cpp) number the sides as the core does.
static_assert(AtSeaX == Dojo::SotaRules::AtSeaX && TEAM_ALLIANCE == Dojo::SotaRules::Alliance
    && TEAM_HORDE == Dojo::SotaRules::Horde && TEAM_NEUTRAL == Dojo::SotaRules::NoSide);
using Dojo::SotaRules::CheckHuman;
using Dojo::SotaRules::Credit;
using Dojo::SotaRules::FallbackTeleport;
using Dojo::SotaRules::FoldPending;
using Dojo::SotaRules::HumanStart;
using Dojo::SotaRules::NoSide;
using Dojo::SotaRules::TeleportCredit;

TeamId SideOf(std::size_t row) { return row < SideSlots ? TEAM_ALLIANCE : TEAM_HORDE; }
char const* SideName(TeamId team) { return team == TEAM_ALLIANCE ? "alliance" : team == TEAM_HORDE ? "horde" : ""; }
uint32 Bits(uint8 mask) { uint32 n = 0; for (; mask; mask = uint8(mask & (mask - 1))) ++n; return n; }
float Flat(float ax, float ay, float bx, float by) { return std::hypot(ax - bx, ay - by); }

// BG slots the core has not filled are not looked up: GetBGObject/GetBGCreature log every miss (as SotaWorld).
GameObject* SlotObject(Battleground* bg, uint32 type)
{
    return bg && type < bg->BgObjects.size() && bg->BgObjects[type] ? bg->GetBGObject(type) : nullptr;
}
Creature* SlotCreature(Battleground* bg, uint32 type)
{
    return bg && type < bg->BgCreatures.size() && bg->BgCreatures[type] ? bg->GetBGCreature(type) : nullptr;
}
// The relic carries the attackers' faction: 1732 Alliance, 1735 Horde.
TeamId RelicAttackers(Battleground* bg)
{
    auto* relic = SlotObject(bg, BG_SA_TITAN_RELIC);
    uint32 const faction = relic ? relic->GetFaction() : 0;
    return faction == 1732 ? TEAM_ALLIANCE : faction == 1735 ? TEAM_HORDE : TEAM_NEUTRAL;
}
// Banner entries: Alliance 191306 (east), 191308 (west), 191310 (central); Horde one less.
TeamId BannerOwner(uint32 entry)
{
    if (entry == 191306 || entry == 191308 || entry == 191310) return TEAM_ALLIANCE;
    if (entry == 191305 || entry == 191307 || entry == 191309) return TEAM_HORDE;
    return TEAM_NEUTRAL;
}
int GateOfEntry(uint32 entry)
{
    switch (entry)
    {
        case 190722: return BG_SA_GREEN_GATE;
        case 190727: return BG_SA_YELLOW_GATE;
        case 190724: return BG_SA_BLUE_GATE;
        case 190726: return BG_SA_RED_GATE;
        case 190723: return BG_SA_PURPLE_GATE;
        case 192549: return BG_SA_ANCIENT_GATE;
        default: return -1;
    }
}
Unit* DriverOf(Creature* vehicle)
{
    auto* kit = vehicle && vehicle->IsAlive() ? vehicle->GetVehicleKit() : nullptr;
    return kit ? kit->GetPassenger(0) : nullptr;
}

#if DOJO_HAS_SOTA_PLAN
constexpr std::size_t ProbePerSample = 4;
constexpr float ReachedRange = 3.f;
bool PlannerPresent() { return true; }
uint32 CannonGateOf(uint32 slot) { return uint32(Sota::CannonGate(slot)); }
std::array<float, 2> InsidePost(uint32 gate)
{
    Sota::Vec3 const post = Sota::Post(Sota::Gate(gate));
    return {post.x, post.y};
}
char const* RegionName(Sota::Region region)
{
    switch (region)
    {
        case Sota::Region::Beach: return "beach";
        case Sota::Region::WestOuter: return "west_outer";
        case Sota::Region::EastOuter: return "east_outer";
        case Sota::Region::Courtyard: return "courtyard";
        case Sota::Region::Inner: return "inner";
        case Sota::Region::Chamber: return "chamber";
        default: return "unknown";
    }
}
// The carried region receipt (Tasks 6-7): how long each fixture's tracked region is Unknown, and how long a known one
// differs from RegionOf where it stands. It reads the planner's own instance snapshot, so it runs only in normal mode.
void Regions(Battleground* bg, std::vector<ObjectGuid> const& guids, std::vector<uint32>& unknownMs,
    std::vector<uint32>& mismatchMs, uint32 gap)
{
    auto const snapshot = SotaWorld::Get(bg);
    if (!snapshot) return;
    for (auto const& member : snapshot->members)
        for (std::size_t i = 0; i < guids.size(); ++i)
            if (guids[i].GetRawValue() == member.guid)
            {
                if (member.region == Sota::Region::Unknown) unknownMs[i] += gap;
                else if (member.region != Sota::RegionOf(member.pos)) mismatchMs[i] += gap;
            }
}
// Why a probe path is not a navmesh path to its target, in so many words; "" when it is (ruling F20: `reached` is the
// independent receipt). The core answers an untiled or off-mesh end with NOT_USING_PATH (players) or NOPATH (vehicles),
// and the 148-point limit with SHORTCUT|SHORT, each as a straight two-point line that ends at `to`.
std::string PathFailure(uint32 type, bool close)
{
    if (type & PATHFIND_NOPATH) return "nopath";
    if (type & PATHFIND_NOT_USING_PATH) return "not_using_path";
    if (type & PATHFIND_SHORT) return "short";
    if (type & PATHFIND_INCOMPLETE) return "incomplete";
    if (type & PATHFIND_FARFROMPOLY) return "far_from_poly";
    if (type & PATHFIND_SHORTCUT) return "shortcut";
    if (type != uint32(PATHFIND_NORMAL)) return "no_path_built";
    return close ? "" : "ends_off_target";
}
// One probe route's receipt: the navmesh path the mover would get from `from` to `to` in one query (ruling R3, spec
// 4.7), its length and steepest step, the first gate standing in its way under the route's mask, and the RegionOf
// sequence along it (the carried Task 6 receipt). `reached` only for an exact PATHFIND_NORMAL path ending within 3 yd
// of `to`. The longest straight run is about 400 yd (the wall check east-gy-to-post-green) against the 148-point
// (~590 yd) limit, so nothing is split here; a route that comes back "short" or "incomplete" is to be split at a real
// intermediate point in ProbeRoutes, never continued from a shortcut's end.
json RouteReceipt(Sota::ProbeRoute const& route, Unit* mover)
{
    PathGenerator path(mover);
    path.CalculatePath(route.from.x, route.from.y, route.from.z, route.to.x, route.to.y, route.to.z, false);
    uint32 const type = uint32(path.GetPathType());
    std::vector<Sota::Vec3> points;
    for (auto const& point : path.GetPath()) points.push_back({point.x, point.y, point.z});
    std::vector<Sota::Vec3> const tested = points.size() >= 2 ? points : std::vector<Sota::Vec3>{route.from, route.to};
    int const crosses = Sota::FirstCrossedGate(tested, route.destroyed, mover->GetObjectSize());
    float length = 0.f, slope = 0.f;
    for (std::size_t k = 0; k + 1 < points.size(); ++k)
    {
        float const flat = Sota::Dist2d(points[k], points[k + 1]);
        float const rise = std::fabs(points[k + 1].z - points[k].z);
        length += std::hypot(flat, rise);
        if (flat > 0.5f) slope = std::max(slope, std::atan2(rise, flat) * 57.29578f);
    }
    Sota::Vec3 const end = points.empty() ? route.from : points.back();
    float const end2d = Sota::Dist2d(end, route.to), endDz = end.z - route.to.z;
    bool const close = points.size() >= 2 && std::hypot(end2d, endDz) <= ReachedRange;
    bool const normal = type == uint32(PATHFIND_NORMAL);
    bool const reached = normal && close;
    json regions = json::array();
    std::string last;
    for (auto const& point : points)
    {
        std::string const name = RegionName(Sota::RegionOf(point));
        if (name != last) regions.push_back(name);
        last = name;
    }
    return {{"name", route.name}, {"vehicle", route.vehicle}, {"type", type}, {"length", length},
        {"max_slope_deg", slope}, {"crosses", crosses}, {"reached", reached}, {"failure", PathFailure(type, close)},
        {"points", points.size()}, {"end_2d", end2d}, {"end_dz", endDz},
        {"destroyed", route.destroyed}, {"regions", regions}};
}
// Up to ProbePerSample receipts from `next`, the planner routes into `out` and then the wall checks into `walls`
// (walked on foot, with the set of gates that separate each one's ends); true once every one has a receipt.
bool ProbeStep(Battleground* bg, Map* map, std::vector<ObjectGuid> const& guids, std::size_t& next, json& out,
    json& walls)
{
    Unit* walker = nullptr;
    for (auto guid : guids)
        if (auto* p = ObjectAccessor::FindConnectedPlayer(guid); !walker && p && p->IsInWorld() && p->GetMap() == map
            && p->IsAlive() && !p->GetVehicle() && p->GetTransGUID().IsEmpty() && !p->IsBeingTeleported())
            walker = p;
    Unit* vehicle = SlotCreature(bg, BG_SA_DEMOLISHER_1);
    if (!walker || !vehicle || vehicle->GetMap() != map) return false;
    auto const routes = Sota::ProbeRoutes();
    auto const checks = Sota::WallChecks();
    for (std::size_t n = 0; n < ProbePerSample && next < routes.size() + checks.size(); ++n, ++next)
    {
        if (next < routes.size())
        {
            out.push_back(RouteReceipt(routes[next], routes[next].vehicle ? vehicle : walker));
            continue;
        }
        Sota::WallCheck const& check = checks[next - routes.size()];
        json receipt = RouteReceipt({check.name, check.from, check.to, false, check.destroyed}, walker);
        json gates = json::array();
        for (uint32 g = 0; g < Sota::GateCount; ++g)
            if (check.gates & Sota::Bit(Sota::Gate(g))) gates.push_back(g);
        receipt["wall_gates"] = gates;
        walls.push_back(receipt);
    }
    return next >= routes.size() + checks.size();
}
#else
bool PlannerPresent() { return false; }
uint32 CannonGateOf(uint32 slot) { return slot / 2; }
std::array<float, 2> InsidePost(uint32) { return {0.f, 0.f}; }
void Regions(Battleground*, std::vector<ObjectGuid> const&, std::vector<uint32>&, std::vector<uint32>&, uint32) { }
bool ProbeStep(Battleground*, Map*, std::vector<ObjectGuid> const&, std::size_t&, json&, json&) { return true; }
#endif

// One round (SotA has two; AB's match is one). Every *_ms is relative to the round's start, -1 = never; start_ms is
// the trial's elapsed time when the battleground went STATUS_IN_PROGRESS.
struct Round
{
    uint32 number = 0, startMs = 0;
    TeamId attackers = TEAM_NEUTRAL;
    bool counted = false;
    int32 endMs = -1, relicMs = -1, atSea15s = -1, defendersAtSpawn = -1, firstOuterDamageMs = -1;
    double spread90s = -1.0;
    uint8 beachBoarded = 0, workshopBoarded = 0;  // demolisher slots 0-3 and 4-7 a fixture drove
    std::array<int32, GateCount> gateDestroyedMs{-1, -1, -1, -1, -1, -1};
    std::array<int32, 3> bannerCapturedMs{-1, -1, -1};
    uint32 cannonsMannedMax = 0, defendersPostedMax = 0, demolishersDestroyed = 0;
    uint32 attackersCount = 0, defendersCount = 0;
    std::array<uint64, 4> damage{};
    std::array<uint32, 4> casts{};
    // The relic capture proof (Task 9 review r1, N2): the attackers' system message 10063/10064, criterion 65246, no
    // 52459 at the round's end, and the accepted relic casts.
    bool relicMessage = false, relicCriterion = false, endOfRound = false;
    uint32 relicOpens = 0;
    std::vector<uint32> unknownMs, mismatchMs;  // by fixture, as listed in "fixtures"
    // Review B M1: attacking fixtures the core teleported, alive, from the sea to the shore while the round was live
    // (R9's straggler teleport, seen from Player::TeleportTo's hook, not from the planner's counters), each once.
    std::vector<bool> teleported;
    uint32 teleportedAshore = 0;
    // The led case's receipts for this round (all zero outside it).
    bool ledAttacking = false, ledTeleported = false, humanAshore = false;
    int32 ledAshoreMs = -1;
    int8 ledBotBoat = -1, ledHumanBoat = -1;  // N4: the boat each was on at the warmup's last sample
    uint32 ledSeated = 0, ledCharges = 0, ledCasts = 0, ledFollowSamples = 0, ledFollowNear = 0, ledMasterLost = 0;

    json Json() const
    {
        return {{"round", number}, {"attackers", SideName(attackers)}, {"start_ms", startMs}, {"end_ms", endMs},
            {"relic_ms", relicMs}, {"at_sea_15s", atSea15s}, {"spread_90s", spread90s},
            {"defenders_at_spawn", defendersAtSpawn}, {"beach_boarded_30s", Bits(beachBoarded)},
            {"first_outer_damage_ms", firstOuterDamageMs}, {"gate_destroyed_ms", gateDestroyedMs},
            {"banner_captured_ms", bannerCapturedMs}, {"workshop_boarded", Bits(workshopBoarded)},
            {"cannons_manned_max", cannonsMannedMax}, {"defenders_posted_max", defendersPostedMax},
            {"demolishers_destroyed", demolishersDestroyed}, {"attackers_count", attackersCount},
            {"defenders_count", defendersCount},
            {"damage_by_spell", {{"52339", damage[0]}, {"60206", damage[1]}, {"52408", damage[2]}, {"other", damage[3]}}},
            {"casts", {{"52338", casts[0]}, {"60206", casts[1]}, {"49872", casts[2]}, {"21651", casts[3]}}},
            {"relic_proof", {{"message", relicMessage}, {"criterion", relicCriterion}, {"end_of_round", endOfRound},
                {"opens", relicOpens}}},
            {"regions", {{"unknown_ms", unknownMs}, {"mismatch_ms", mismatchMs}}},
            {"teleported_ashore", teleportedAshore},
            {"led", {{"attacking", ledAttacking}, {"ashore_ms", ledAshoreMs}, {"teleported", ledTeleported},
                {"seated_samples", ledSeated}, {"charge_samples", ledCharges}, {"objective_casts", ledCasts},
                {"follow_samples", ledFollowSamples}, {"follow_near", ledFollowNear},
                {"master_lost_samples", ledMasterLost}, {"human_ashore", humanAshore},
                {"bot_boat", BoatName(ledBotBoat)}, {"human_boat", BoatName(ledHumanBoat)}}}};
    }
};

struct Trial
{
    std::recursive_mutex mutex;
    std::string token, state = "idle", failure, mode, bgName, step, stopped, winner;
    uint32 size = 0, mapId = 0, instance = 0;
    BattlegroundTypeId type = BATTLEGROUND_TYPE_NONE;
    std::array<ObjectGuid, FixtureCount> all{};
    std::vector<std::size_t> rows;   // the fixture rows in this match
    std::vector<ObjectGuid> guids;   // their characters, in the same order
    std::vector<bool> arrived;
    std::size_t rolled = 0, probeNext = 0;
    uint32 elapsed = 0, phaseMs = 0, sinceSample = 0, samples = 0, maxGap = 0, nextLeaveMs = 0;
    // `end`: fixtures still seated or aboard on the battleground map EndGraceMs after the end (I1); the instant
    // counts, taken inside EndBattleground, are kept as extras.
    int32 endInVehicle = -1, endAboard = -1, endOnMap = -1, instantInVehicle = -1, instantAboard = -1;
    uint32 endSeenAt = 0;
    bool active = false, ended = false, endSeen = false, cleanup = false, inRound = false, probeDone = false;
    bool gridsLoaded = false;
    // The led case: Dojomaster under this match's token, and the led bot's index in guids (-1 outside it).
    bool led = false, humanJoined = false, humanArrived = false, humanEnded = false;
    int ledIndex = -1;
    uint32 masterMoves = 0;
    // N4: the boat the led bot and he were on at the last warmup sample (BoatOf), for the round that opens next.
    int8 warmBotBoat = -1, warmHumanBoat = -1;
    // Codex P2, N7: fallbacks outside the open round's clock, by fixture: the side it played (NoSide for none).
    std::vector<uint8> pendingSide;
    std::vector<Round> rounds;
    std::array<uint32, GateCount> gateHealth{};
    std::array<int32, GateCount> gateDropMs{};
    // The last sample's bodies, as plain values: the JSON is built only when status asks (m4).
    struct BodyState
    {
        std::size_t i = 0;
        float x = 0.f, y = 0.f, z = 0.f;
        bool alive = false;
        uint32 vehicle = 0, transport = 0, charges = 0;
        int32 seat = -1;
    };
    std::vector<BodyState> bodies;
    json fixtures = json::array(), probe = json::array(), walls = json::array();

    bool IsSota() const { return type == BATTLEGROUND_SA; }
    static Player* Actor(ObjectGuid guid)
    {
        auto* p = ObjectAccessor::FindConnectedPlayer(guid);
        return p && p->IsInWorld() && GET_PLAYERBOT_AI(p) ? p : nullptr;
    }
    int Index(ObjectGuid guid) const
    {
        auto found = std::find(guids.begin(), guids.end(), guid);
        return found == guids.end() ? -1 : int(found - guids.begin());
    }
    Battleground* Bg() const { return instance ? sBattlegroundMgr->GetBattleground(instance, type) : nullptr; }
    bool Here(WorldObject const* object) const
    {
        return active && state == "running" && object && object->GetMapId() == mapId && object->GetInstanceId() == instance;
    }
    void Phase(std::string const& next, std::string const& nextStep = "") { state = next; step = nextStep; phaseMs = 0; }

    // Creates a missing fixture as DojoOffline does: a direct Player::Create on the synthetic account.
    static ObjectGuid Create(std::size_t row, uint32 account)
    {
        auto* session = new WorldSession(account, std::string(), 0, nullptr, SEC_PLAYER,
            EXPANSION_WRATH_OF_THE_LICH_KING, time_t(0), sWorld->GetDefaultDbcLocale(), 0, false, false, 0);
        CharacterCreateInfo info(Fixtures[row].name, Fixtures[row].race, Fixtures[row].cls, GENDER_MALE, 0, 0, 0, 0, 0);
        auto* p = new Player(session);
        p->GetMotionMaster()->Initialize();
        ObjectGuid guid;
        if (p->Create(sObjectMgr->GetGenerator<HighGuid::Player>().Generate(), &info))
        {
            p->setCinematic(2); p->SetAtLoginFlag(AT_LOGIN_NONE); p->SaveToDB(true, false);
            guid = p->GetGUID();
            sCharacterCache->AddCharacterCacheEntry(guid, account, p->GetName(), p->getGender(),
                p->getRace(), p->getClass(), p->GetLevel());
        }
        p->CleanupsBeforeDelete(); delete p; delete session;
        return guid;
    }
    std::string Identify(std::vector<std::size_t> const& wanted, bool create)
    {
        uint32 const account = AccountMgr::GetId("RNDBOTDOJO");
        if (!account) return "fixture_account_missing";
        for (auto row : wanted)
        {
            ObjectGuid guid = sCharacterCache->GetCharacterGuidByName(Fixtures[row].name);
            if (!guid && create) guid = Create(row, account);
            if (!guid || sCharacterCache->GetCharacterAccountIdByGuid(guid) != account) return "fixture_account_mismatch";
            all[row] = guid;
        }
        return "";
    }
    static bool Armed() { return Dojo::State().plan.state == Dojo::RuntimeState::Armed && !Dojo::State().manifest; }
    void ClearMatch()
    {
        token.clear(); failure.clear(); mode.clear(); bgName.clear(); stopped.clear(); winner.clear();
        size = mapId = instance = 0; type = BATTLEGROUND_TYPE_NONE;
        rows.clear(); guids.clear(); arrived.clear();
        probeNext = 0; elapsed = sinceSample = samples = maxGap = nextLeaveMs = endSeenAt = 0;
        endInVehicle = endAboard = endOnMap = instantInVehicle = instantAboard = -1;
        ended = endSeen = cleanup = inRound = probeDone = gridsLoaded = false;
        led = humanJoined = humanArrived = humanEnded = false; ledIndex = -1; masterMoves = 0;
        warmBotBoat = warmHumanBoat = -1;
        pendingSide.clear();
        rounds.clear(); bodies.clear(); fixtures = json::array(); probe = json::array(); walls = json::array();
    }
    Player* Human() const { return led ? Dojo::HumanFixture(token) : nullptr; }
    Player* LedBot() const { return ledIndex >= 0 ? Actor(guids[std::size_t(ledIndex)]) : nullptr; }

    std::string Prepare()
    {
        std::lock_guard<std::recursive_mutex> lock(mutex);
        if (!Armed()) return "fixture_not_armed";
        if (active || state == "cleanup_failed") return "fixture_busy";
        for (std::size_t row = 0; row < FixtureCount; ++row)
            if (DcBotProvisioning::ResolveSpecNo(Fixtures[row].cls, Fixtures[row].spec, Fixtures[row].spec, nullptr) < 0)
                return "missing_premade_spec_" + std::to_string(row);
        std::vector<std::size_t> every(FixtureCount);
        for (std::size_t row = 0; row < FixtureCount; ++row) every[row] = row;
        auto why = Identify(every, true);
        if (!why.empty()) return why;
        for (auto guid : all) if (ObjectAccessor::FindConnectedPlayer(guid)) return "fixture_already_online";
        ClearMatch();
        rolled = 0; active = true;
        for (auto guid : all) Dojo::LoginRaidFixture(guid);
        Phase("preparing", "roll");
        return "started";
    }
    void PrepareFail(std::string const& why)
    {
        failure = why;
        for (auto guid : all) Dojo::LogoutRaidFixture(guid);
        active = false; Phase("failed");
    }
    void Preparing()
    {
        if (step == "roll")
        {
            if (phaseMs > PrepareMs) { PrepareFail("fixture_preparation_timeout"); return; }
            if (rolled < FixtureCount)
            {
                auto* p = Actor(all[rolled]);
                if (!p || p->IsBeingTeleported()) return;
                Fixture const& f = Fixtures[rolled];
                if (p->getClass() != f.cls || p->getRace() != f.race) { PrepareFail("fixture_class_mismatch"); return; }
                if (p->GetGroup()) { PrepareFail("fixture_has_group"); return; }
                int const spec = DcBotProvisioning::ResolveSpecNo(f.cls, f.spec, f.spec, nullptr);
                if (spec < 0) { PrepareFail("missing_premade_spec_" + std::to_string(rolled)); return; }
                if (!DcProvisionBudget::Take()) return;
                DcBotProvisioning::Roll(p, 80, ITEM_QUALITY_EPIC,
                    PlayerbotFactory::CalcMixedGearScore(245, ITEM_QUALITY_EPIC), spec);
                if (p->GetLevel() != 80) { PrepareFail("fixture_not_level_80"); return; }
                p->CombatStop(true);
                // A capital staging point: Stormwind or Orgrimmar, five abreast.
                float const across = float(rolled % SideSlots % 5) * 1.5f, back = float(rolled % SideSlots / 5) * 1.5f;
                bool const sent = SideOf(rolled) == TEAM_ALLIANCE
                    ? p->TeleportTo(0, -8833.38f + across, 628.628f + back, 94.0066f, 1.065f)
                    : p->TeleportTo(1, 1629.85f + across, -4373.64f + back, 31.5573f, 3.698f);
                if (!sent) { PrepareFail("fixture_teleport_refused"); return; }
                p->SaveToDB(false, false);
                ++rolled;
                return;
            }
            for (auto guid : all) if (!Actor(guid) || Actor(guid)->IsBeingTeleported()) return;
            for (auto guid : all) Actor(guid)->SaveToDB(false, false);
            for (auto guid : all) Dojo::LogoutRaidFixture(guid);
            Phase("preparing", "logout");
        }
        else if (step == "logout")
        {
            for (auto guid : all)
                if (ObjectAccessor::FindConnectedPlayer(guid))
                {
                    if (phaseMs > LogoutMs) { failure = "fixture_logout_timeout"; active = false; Phase("failed"); }
                    return;
                }
            active = false; Phase("prepared");
        }
    }

    std::string Start(std::string const& id, uint32 teamSize, std::string const& how, std::string const& where)
    {
        std::lock_guard<std::recursive_mutex> lock(mutex);
        if (active || state == "cleanup_failed") return "fixture_busy";
        if (state == "failed") return "fixture_not_prepared";
        if (!Armed()) return "fixture_not_armed";
        if (!PlannerPresent()) return "sota_planner_missing_from_candidate";
        if (id.empty() || id.size() > 64
            || id.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789-") != std::string::npos)
            return "invalid_token";
        if (how == "probe" && where != "sa") return "probe_needs_sa";
        if (how == "led" && where != "sa") return "led_needs_sa";
        // AB's MinPlayersPerTeam is 8: 7v7 would end on the stock premature-finish timer. Its baseline is 15v15.
        if (where == "ab" && teamSize < 8) return "ab_needs_15";
        // The led case: Dojomaster takes the last Alliance slot, so a side never exceeds the match size.
        bool const withHuman = how == "led";
        std::vector<std::size_t> wanted;
        for (std::size_t side = 0; side < 2; ++side)
            for (std::size_t slot = 0; slot < teamSize; ++slot)
                if (!(withHuman && side == 0 && slot + 1 == teamSize)) wanted.push_back(side * SideSlots + slot);
        auto why = Identify(wanted, false);
        if (!why.empty()) return why;
        for (auto row : wanted) if (ObjectAccessor::FindConnectedPlayer(all[row])) return "fixture_already_online";
        if (withHuman)
            if (auto human = Dojo::BeginHumanFixture(id); !human.empty()) return human;
        ClearMatch();
        led = withHuman; ledIndex = withHuman ? int(LedRow) : -1;
        token = id; size = teamSize; mode = how; bgName = where;
        type = where == "sa" ? BATTLEGROUND_SA : BATTLEGROUND_AB;
        mapId = where == "sa" ? SotaMap : AbMap;
        rows = wanted; arrived.assign(rows.size(), false);
        for (auto row : rows)
        {
            guids.push_back(all[row]);
            fixtures.push_back({{"slot", row % SideSlots}, {"side", SideName(SideOf(row))},
                {"guid", all[row].GetCounter()}, {"cls", Fixtures[row].cls}});
        }
        pendingSide.assign(guids.size(), NoSide);
        active = true;
        for (auto guid : guids) Dojo::LoginRaidFixture(guid);
        Phase("starting", "login");
        return "started";
    }
    // The training factory (as DojoFixtures' arena): an unrated battleground with no queue behind it. It is never put
    // in the free-slot queue and keeps the stock start delay and win flow; each fixture is invited to its own side.
    std::string OpenBattleground()
    {
        PvPDifficultyEntry const* bracket = GetBattlegroundBracketByLevel(mapId, 80);
        if (!bracket) return "no_battleground_bracket";
        Battleground* bg = sBattlegroundMgr->CreateNewBattleground(type, bracket, 0, false);
        if (!bg) return "battleground_not_created";
        if (bg->GetMapId() != mapId || bg->isArena() || bg->isRated())
        {
            delete bg;
            return "battleground_not_the_requested_type";
        }
        sBattlegroundMgr->AddBattleground(bg);
        instance = bg->GetInstanceID();
        for (std::size_t i = 0; i < guids.size(); ++i)
        {
            auto* p = Actor(guids[i]);
            TeamId const team = SideOf(rows[i]);
            bg->IncreaseInvitedCount(team);
            p->SetEntryPoint();
            p->SetBattlegroundId(bg->GetInstanceID(), bg->GetBgTypeID(), PLAYER_MAX_BATTLEGROUND_QUEUES, true, false, team);
            if (!sBattlegroundMgr->SendToBattleground(p, bg->GetInstanceID(), type))
            {
                bg->DecreaseInvitedCount(team);
                p->SetBattlegroundId(0, BATTLEGROUND_TYPE_NONE, PLAYER_MAX_BATTLEGROUND_QUEUES, false, false, TEAM_NEUTRAL);
                return "battleground_send_refused";
            }
        }
        if (auto* human = Human())
        {
            bg->IncreaseInvitedCount(TEAM_ALLIANCE);
            human->SetEntryPoint();
            human->SetBattlegroundId(bg->GetInstanceID(), bg->GetBgTypeID(), PLAYER_MAX_BATTLEGROUND_QUEUES, true, false,
                TEAM_ALLIANCE);
            if (!sBattlegroundMgr->SendToBattleground(human, bg->GetInstanceID(), type))
            {
                bg->DecreaseInvitedCount(TEAM_ALLIANCE);
                human->SetBattlegroundId(0, BATTLEGROUND_TYPE_NONE, PLAYER_MAX_BATTLEGROUND_QUEUES, false, false,
                    TEAM_NEUTRAL);
                return "human_send_refused";
            }
            humanJoined = true;
        }
        return "";
    }
    void Starting()
    {
        if (step == "login")
        {
            for (auto guid : guids)
                if (!Actor(guid) || Actor(guid)->IsBeingTeleported())
                {
                    if (phaseMs > LoginMs) Fail("fixture_login_timeout");
                    return;
                }
            for (std::size_t i = 0; i < guids.size(); ++i)
            {
                auto* p = Actor(guids[i]);
                if (p->GetLevel() != 80 || p->getClass() != Fixtures[rows[i]].cls) { Fail("fixture_not_prepared"); return; }
                if (p->GetTeamId() != SideOf(rows[i])) { Fail("fixture_on_wrong_side"); return; }
                if (p->GetGroup() || p->InBattleground() || p->InBattlegroundQueue()) { Fail("unclean_fixture"); return; }
                if (!p->IsAlive()) { Fail("fixture_dead"); return; }
            }
            if (led)
            {
                if (auto why = Dojo::HumanFixtureError(token); !why.empty()) { Fail(why); return; }
                auto* human = Human();
                if (!human || human->IsBeingTeleported())
                {
                    if (phaseMs > LoginMs) Fail("human_login_timeout");
                    return;
                }
                if (human->GetTeamId() != TEAM_ALLIANCE) { Fail("human_on_wrong_side"); return; }
                // Review r2, N9 (PM): a party a killed poison, lead or vehicle run left him in comes back with every
                // checkpoint restore. He leaves it, as his level, health and deserter are reset below; a battleground,
                // its group or its queue stays unclean.
                Group* party = human->GetGroup();
                HumanStart start = CheckHuman(party != nullptr, party && (party->isBGGroup() || party->isBFGroup()),
                    human->InBattleground(), human->InBattlegroundQueue());
                if (start == HumanStart::LeaveParty)
                {
                    human->RemoveFromGroup();
                    start = human->GetGroup() ? HumanStart::Unclean : HumanStart::Clean;
                }
                if (start != HumanStart::Clean) { Fail("unclean_human"); return; }
                if (!human->IsAlive()) { Fail("human_dead"); return; }
                // The battleground's bracket is 71-80; the scripted master is only a body to follow.
                if (human->GetLevel() < 80) human->GiveLevel(80);
                human->SetFullHealth();
                human->RemoveAurasDueToSpell(DeserterSpell);
            }
            // PM ruling (1): a live leave in an earlier match (cap, abort, probe) gave Deserter; clear it per match.
            for (auto guid : guids) Actor(guid)->RemoveAurasDueToSpell(DeserterSpell);
            auto why = OpenBattleground();
            if (!why.empty()) { Fail(why); return; }
            Phase("starting", "arrive");
        }
        else if (step == "arrive")
        {
            auto* bg = Bg();
            if (!bg) { Fail("battleground_lost"); return; }
            bool everyone = true;
            for (std::size_t i = 0; i < guids.size(); ++i)
            {
                if (arrived[i]) continue;
                auto* p = Actor(guids[i]);
                if (!p) { Fail("fixture_lost"); return; }
                if (p->IsBeingTeleported() || p->GetBattleground() != bg || p->GetMap() != bg->FindBgMap())
                { everyone = false; continue; }
                if (p->GetBgTeamId() != SideOf(rows[i])) { Fail("fixture_on_wrong_side"); return; }
                // As the stock invitation path: the battleground strategies (strand for SotA while the switch is on)
                // and a bg role, here fixed by slot instead of rolled.
                auto* ai = GET_PLAYERBOT_AI(p);
                ai->ResetStrategies(false);
                ai->GetAiObjectContext()->GetValue<uint32>("bg role")->Set(uint32(rows[i] % SideSlots % 10));
                arrived[i] = true;
            }
            if (mode == "negative") Strip(bg);
            if (led && !humanArrived)
            {
                // Review r2, N9: between maps Human() is null, as a fixture's Actor() is, so he is waited for until
                // ArriveMs like them, whichever world script ticks first; a failed or closed session still fails here.
                if (auto why = Dojo::HumanFixtureError(token); !why.empty()) { Fail(why); return; }
                auto* human = Human();
                if (!human || human->IsBeingTeleported() || human->GetBattleground() != bg
                    || human->GetMap() != bg->FindBgMap())
                    everyone = false;
                else if (human->GetBgTeamId() != TEAM_ALLIANCE) { Fail("human_on_wrong_side"); return; }
                else humanArrived = true;
            }
            if (!everyone) { if (phaseMs > ArriveMs) Fail("fixture_arrival_timeout"); return; }
            // Both are in the battleground and its Alliance raid, so playerbots keeps this master (UpdateAIGroupMaster
            // drops a battleground master only when he has no group, and looks for a new one only when there is none).
            if (led)
            {
                auto* bot = LedBot();
                auto* human = Human();
                if (!bot || !human) { Fail("led_pair_lost"); return; }
                GET_PLAYERBOT_AI(bot)->SetMaster(human);
            }
            Phase("running");
        }
    }
    // R15: the negative control strips strand from both engines every world tick and leaves battleground in place.
    void Strip(Battleground* bg)
    {
        for (auto guid : guids)
            if (auto* p = Actor(guid); p && p->GetMap() == bg->FindBgMap())
            {
                auto* ai = GET_PLAYERBOT_AI(p);
                for (auto engine : {BOT_STATE_COMBAT, BOT_STATE_NON_COMBAT})
                    if (ai->HasStrategy("strand", engine)) ai->ChangeStrategy("-strand", engine);
            }
    }
    void Running()
    {
        auto* bg = Bg();
        if (!bg)
        {
            // At the end the bots leave by themselves (BGStatusAction and BGTactics call LeaveBG), and the core then
            // deletes the empty battleground within a second or two, inside the grace: everyone left, a clean end.
            // Only a battleground lost before the end is a failure.
            if (ended || endSeen)
            {
                endInVehicle = endAboard = endOnMap = 0;
                BeginCleanup("ended");
            }
            else Fail("battleground_lost");
            return;
        }
        if (mode == "negative") Strip(bg);
        if (bg->GetStatus() == STATUS_WAIT_LEAVE)
        {
            if (!ended) Ended(bg, bg->GetWinner() == PVP_TEAM_ALLIANCE ? TEAM_ALLIANCE
                : bg->GetWinner() == PVP_TEAM_HORDE ? TEAM_HORDE : TEAM_NEUTRAL);
            if (!endSeen) { endSeen = true; endSeenAt = elapsed; }
            // The bots get EndGraceMs to leave their vehicles and boats (and the battleground); the grace ends early
            // once no fixture is left on the map. Only then is `end` counted, just before the dojo forces everyone out.
            int32 inVehicle = 0, aboard = 0;
            int32 const onMap = Seated(bg, inVehicle, aboard);
            if (onMap > 0 && elapsed - endSeenAt < EndGraceMs) return;
            SampleEnd(bg);
            BeginCleanup("ended");
        }
        else if (mode == "probe" && probeDone) BeginCleanup("probe");
        else if (mode == "probe" && phaseMs > ProbeMs) Fail("probe_incomplete");
        else if (elapsed >= (IsSota() ? SotaCapMs : AbCapMs)) BeginCleanup("cap");
    }
    void Fail(std::string const& why)
    {
        if (failure.empty()) failure = why;
        BeginCleanup("failure");
    }
    void BeginCleanup(std::string const& why)
    {
        if (inRound) EndRound();
        if (stopped.empty()) stopped = why;
        ReleaseMaster();
        nextLeaveMs = 0;
        Phase("cleanup", "leave");
    }
    // Invited but never entered: release the invite, or the battleground is never deleted. The factory's invite fills
    // no queue slot: test it as the worldport ack does.
    static void ReleaseInvite(Player* p, Battleground* in)
    {
        if (p->IsInvitedForBattlegroundInstance() && p->GetBattlegroundId() == in->GetInstanceID())
            in->DecreaseInvitedCount(p->GetBgTeamId());
        p->SetBattlegroundId(0, BATTLEGROUND_TYPE_NONE, PLAYER_MAX_BATTLEGROUND_QUEUES, false, false, TEAM_NEUTRAL);
    }
    void Cleaning()
    {
        if (step == "leave")
        {
            bool left = true, sent = false;
            for (auto guid : guids)
            {
                auto* p = Actor(guid);
                if (!p) continue;
                if (p->IsBeingTeleported()) { left = false; continue; }
                Battleground* in = p->GetBattleground(true);
                if (!in) continue;
                left = false;
                if (!in->GetPlayers().count(p->GetGUID())) ReleaseInvite(p, in);
                else if (phaseMs >= nextLeaveMs) { p->LeaveBattleground(in); sent = true; }
            }
            // Review r2, N9: his own invite too, when a failure came before he entered (his logout takes him out of a
            // battleground he did enter), and his teleport is waited for like a fixture's.
            if (auto* human = Human())
            {
                if (human->IsBeingTeleported()) left = false;
                else if (Battleground* in = human->GetBattleground(true);
                         in && !in->GetPlayers().count(human->GetGUID()))
                    ReleaseInvite(human, in);
            }
            if (sent) nextLeaveMs = phaseMs + LeaveRetryMs;
            if (left || phaseMs >= LeaveMs)
            {
                // The led bot lets go of him first; his logout takes him out of the battleground.
                ReleaseMaster();
                if (led) humanEnded = Dojo::EndHumanFixture(token);
                for (auto guid : guids) Dojo::LogoutRaidFixture(guid);
                Phase("cleanup", "logout");
            }
        }
        else if (step == "logout")
        {
            bool online = false;
            for (auto guid : guids) online = online || ObjectAccessor::FindConnectedPlayer(guid) != nullptr;
            bool const open = Bg() != nullptr;
            if (!online && !open && (!led || humanEnded)) { cleanup = true; active = false; Phase("done"); }
            else if (phaseMs >= LogoutMs)
            {
                failure += std::string(failure.empty() ? "" : "; ")
                    + (online ? "fixture_cleanup_failed" : open ? "battleground_not_closed" : "human_cleanup_failed");
                active = false; Phase("cleanup_failed");
            }
        }
    }
    // The led bot's only master in this trial is Dojomaster: clear it before he logs out, even mid-teleport.
    void ReleaseMaster()
    {
        if (ledIndex < 0 || std::size_t(ledIndex) >= guids.size()) return;
        if (auto* bot = ObjectAccessor::FindConnectedPlayer(guids[std::size_t(ledIndex)]))
            if (auto* ai = GET_PLAYERBOT_AI(bot)) ai->SetMaster(nullptr);
    }
    void WorldUpdate(uint32 diff)
    {
        std::lock_guard<std::recursive_mutex> lock(mutex);
        if (!active) return;
        elapsed += diff; phaseMs += diff;
        if (state == "preparing") Preparing();
        else if (state == "starting") Starting();
        else if (state == "running") Running();
        else if (state == "cleanup") Cleaning();
    }

    // The observer, every SampleMs of the battleground map's own updates. It reads the core directly (GO state and
    // health, banner entries, the relic's faction, the battleground's status, the fixtures' bodies), not SotaWorld,
    // so it is independent of the code under test.
    void MapUpdate(Map* map, uint32 diff)
    {
        std::lock_guard<std::recursive_mutex> lock(mutex);
        if (!active || state != "running" || !diff || map->GetId() != mapId || map->GetInstanceId() != instance) return;
        sinceSample += diff;
        if (sinceSample < SampleMs) return;
        auto* bg = Bg();
        if (!bg || bg->FindBgMap() != map) return;
        uint32 const gap = sinceSample;
        sinceSample = 0; ++samples; maxGap = std::max(maxGap, gap);
        Observe(bg, map, gap);
        if (mode == "probe" && !probeDone && IsSota())
        {
            if (!gridsLoaded)
            {
                // The routes cross the whole map: load its grids (and their navmesh tiles) once.
                for (float x = 800.f; x <= 1800.f; x += 200.f)
                    for (float y = -400.f; y <= 400.f; y += 200.f) map->LoadGrid(x, y);
                gridsLoaded = true;
            }
            else probeDone = ProbeStep(bg, map, guids, probeNext, probe, walls);
        }
    }
    void BeginRound(Battleground* bg)
    {
        Round r;
        r.number = uint32(rounds.size() + 1);
        r.startMs = elapsed;
        r.unknownMs.assign(guids.size(), 0);
        r.mismatchMs.assign(guids.size(), 0);
        r.teleported.assign(guids.size(), false);
        r.ledBotBoat = warmBotBoat;
        r.ledHumanBoat = warmHumanBoat;
        // Review round 3, M3: where each is as the round starts, which LeadLive puts him ashore from, unless one is
        // still between places (a move at the warmup's last sample lands after it).
        auto* human = Human();
        auto* bot = LedBot();
        if (human && bot && human->GetMap() == bot->GetMap() && !human->IsBeingTeleported()
            && !bot->IsBeingTeleported())
        {
            r.ledBotBoat = BoatOf(bot);
            r.ledHumanBoat = BoatOf(human);
        }
        warmBotBoat = warmHumanBoat = -1;
        for (uint32 g = 0; g < GateCount && IsSota(); ++g)
        {
            auto* go = SlotObject(bg, BG_SA_GREEN_GATE + g);
            bool const building = go && go->GetGoType() == GAMEOBJECT_TYPE_DESTRUCTIBLE_BUILDING;
            gateHealth[g] = building ? go->GetGOValue()->Building.Health : 0;
        }
        gateDropMs.fill(-1);
        rounds.push_back(std::move(r));
        inRound = true;
    }
    void EndRound()
    {
        if (!rounds.empty() && rounds.back().endMs < 0) rounds.back().endMs = int32(elapsed - rounds.back().startMs);
        inRound = false;
    }
    void Observe(Battleground* bg, Map* map, uint32 gap)
    {
        bool const live = bg->GetStatus() == STATUS_IN_PROGRESS;
        if (live && !inRound) BeginRound(bg);
        else if (!live && inRound) EndRound();
        struct Body { Player* p; std::size_t i; uint32 vehicle; };
        std::vector<Body> present;
        bodies.clear();
        for (std::size_t i = 0; i < guids.size(); ++i)
        {
            auto* p = Actor(guids[i]);
            if (!p || p->GetMap() != map) continue;
            auto* base = p->GetVehicleBase();
            uint32 const vehicle = base ? base->GetEntry() : 0;
            uint32 aboard = 0;
            if (!p->GetVehicle() && !p->GetTransGUID().IsEmpty())
                if (auto* hull = ObjectAccessor::GetGameObject(*p, p->GetTransGUID())) aboard = hull->GetEntry();
            present.push_back({p, i, vehicle});
            BodyState body;
            body.i = i; body.x = p->GetPositionX(); body.y = p->GetPositionY(); body.z = p->GetPositionZ();
            body.alive = p->IsAlive(); body.vehicle = vehicle; body.seat = base ? int32(p->GetTransSeat()) : -1;
            body.transport = aboard; body.charges = p->GetItemCount(ChargeItem);
            bodies.push_back(body);
        }
        if (led && IsSota() && !inRound) LeadWarmup(map);
        if (!inRound || !IsSota()) return;
        Round& r = rounds.back();
        uint32 const t = elapsed - r.startMs;
        if (r.attackers == TEAM_NEUTRAL) r.attackers = RelicAttackers(bg);
        if (r.attackers == TEAM_NEUTRAL) return;
        // Codex P2, N7: the fallbacks outside this round's clock that its attackers made (its warmup, or its first live
        // tick before this sample), each fixture once.
        r.teleportedAshore += FoldPending(pendingSide, r.teleported, uint8(r.attackers));
        if (ledIndex >= 0 && std::size_t(ledIndex) < r.teleported.size() && r.teleported[std::size_t(ledIndex)])
            r.ledTeleported = true;
        if (led) LeadLive(r, t, map);
        auto attacking = [&](Body const& b) { return b.p->GetBgTeamId() == r.attackers; };
        if (!r.counted)
        {
            for (auto const& b : present) ++(attacking(b) ? r.attackersCount : r.defendersCount);
            r.counted = true;
        }
        // Gates: destroyed, damaged (the outer two) and attacked (R18).
        std::array<bool, GateCount> attacked{};
        bool anyAttacked = false;
        for (uint32 g = 0; g < GateCount; ++g)
        {
            auto* go = SlotObject(bg, BG_SA_GREEN_GATE + g);
            if (!go || go->GetGoType() != GAMEOBJECT_TYPE_DESTRUCTIBLE_BUILDING) continue;
            uint32 const health = go->GetGOValue()->Building.Health;
            bool const destroyed = go->GetDestructibleState() == GO_DESTRUCTIBLE_DESTROYED;
            if (destroyed && r.gateDestroyedMs[g] < 0) r.gateDestroyedMs[g] = int32(t);
            if (health < gateHealth[g]) gateDropMs[g] = int32(t);
            gateHealth[g] = health;
            if ((g == BG_SA_GREEN_GATE || g == BG_SA_BLUE_GATE) && r.firstOuterDamageMs < 0
                && (destroyed || health < go->GetGOValue()->Building.MaxHealth)) r.firstOuterDamageMs = int32(t);
            attacked[g] = !destroyed && gateDropMs[g] >= 0 && t - uint32(gateDropMs[g]) <= AttackedMs;
            anyAttacked = anyAttacked || attacked[g];
        }
        for (std::size_t b = 0; b < BannerSlots.size(); ++b)
            if (auto* banner = SlotObject(bg, BannerSlots[b]))
                if (BannerOwner(banner->GetEntry()) == r.attackers && r.bannerCapturedMs[b] < 0)
                    r.bannerCapturedMs[b] = int32(t);
        // Demolishers a fixture drives: the beach four by 30 s, the workshop four at any time.
        for (uint32 s = 0; s < 8; ++s)
            if (auto* driver = DriverOf(SlotCreature(bg, BG_SA_DEMOLISHER_1 + s)); driver && Index(driver->GetGUID()) >= 0)
            {
                if (s < 4 && t <= 30000) r.beachBoarded |= uint8(1u << s);
                if (s >= 4) r.workshopBoarded |= uint8(1u << (s - 4));
            }
        // Bodies: the round start, 15 s and 90 s.
        if (r.defendersAtSpawn < 0)
        {
            r.defendersAtSpawn = 0;
            for (auto const& b : present)
                if (!attacking(b) && !Fixtures[rows[b.i]].healer
                    && Flat(b.p->GetPositionX(), b.p->GetPositionY(), DefenderSpawnX, DefenderSpawnY) <= SpawnRange)
                    ++r.defendersAtSpawn;
        }
        if (r.atSea15s < 0 && t >= 15000)
        {
            r.atSea15s = 0;
            for (auto const& b : present) if (attacking(b) && b.p->GetPositionX() > AtSeaX) ++r.atSea15s;
        }
        if (r.spread90s < 0.0 && t >= 90000)
        {
            uint32 landed = 0, spread = 0;
            for (auto const& b : present)
                if (attacking(b))
                {
                    ++landed;
                    if (std::all_of(Landings.begin(), Landings.end(), [&](std::array<float, 2> const& at)
                        { return Flat(b.p->GetPositionX(), b.p->GetPositionY(), at[0], at[1]) >= SpreadRange; })) ++spread;
                }
            r.spread90s = landed ? double(spread) / double(landed) : 0.0;
        }
        // While a gate is attacked: crewed guns at attacked gates, and the other defenders at their inside posts.
        if (anyAttacked)
        {
            uint32 manned = 0, posted = 0;
            for (uint32 s = 0; s < 10; ++s)
                if (attacked[CannonGateOf(s)])
                    if (auto* crew = DriverOf(SlotCreature(bg, BG_SA_GUN_1 + s)); crew && Index(crew->GetGUID()) >= 0)
                        ++manned;
            for (auto const& b : present)
            {
                if (attacking(b) || !b.p->IsAlive() || b.vehicle == CannonEntry) continue;
                for (uint32 g = 0; g < GateCount; ++g)
                    if (attacked[g])
                    {
                        auto const post = InsidePost(g);
                        if (Flat(b.p->GetPositionX(), b.p->GetPositionY(), post[0], post[1]) <= PostRange)
                        {
                            ++posted;
                            break;
                        }
                    }
            }
            r.cannonsMannedMax = std::max(r.cannonsMannedMax, manned);
            r.defendersPostedMax = std::max(r.defendersPostedMax, posted);
        }
        if (mode == "normal") Regions(bg, guids, r.unknownMs, r.mismatchMs, gap);
    }
    // The led case outside a live round: in an Alliance attack warmup both are at sea; whatever boat the core gave
    // him, he goes to the start of the other one (the bot's own boat work is what is measured, so it is never moved).
    void LeadWarmup(Map* map)
    {
        auto* human = Human();
        if (!human || human->GetMap() != map) { Fail("human_lost"); return; }
        auto* bot = LedBot();
        if (!bot || bot->GetMap() != map || bot->IsBeingTeleported() || human->IsBeingTeleported()) return;
        // N4: where each is at this sample; the last warmup sample's go into the round that opens next.
        warmBotBoat = BoatOf(bot);
        warmHumanBoat = BoatOf(human);
        if (bot->GetPositionX() <= AtSeaX || human->GetPositionX() <= AtSeaX
            || BoatSide(bot->GetPositionY()) != BoatSide(human->GetPositionY())) return;
        auto const& start = BoatStarts[1 - BoatSide(bot->GetPositionY())];
        human->CastSpell(human, BoatSpell, true);
        human->NearTeleportTo(start[0], start[1], start[2], human->GetOrientation());
        warmHumanBoat = int8(1 - BoatSide(bot->GetPositionY()));  // round 3, M3: where this move puts him
        ++masterMoves;
    }
    // The led case in a live round: when the Alliance attacks, he goes ashore at his boat's beach as the round starts;
    // then the led bot's receipts, every sample: where it landed, whether it follows him, and any objective work.
    void LeadLive(Round& r, uint32 t, Map* map)
    {
        auto* human = Human();
        if (!human || human->GetMap() != map) { Fail("human_lost"); return; }
        auto* bot = LedBot();
        if (!bot || bot->GetMap() != map) return;
        bool const attacking = r.attackers == TEAM_ALLIANCE;
        r.ledAttacking = attacking;
        if (attacking && !r.humanAshore && !human->IsBeingTeleported())
        {
            std::size_t const side = human->GetPositionX() > AtSeaX ? BoatSide(human->GetPositionY())
                : 1 - BoatSide(bot->GetPositionY());
            auto const& beach = HumanBeach[side];
            human->NearTeleportTo(beach[0], beach[1], beach[2], human->GetOrientation());
            r.humanAshore = true;
        }
        if (bot->IsBeingTeleported() || human->IsBeingTeleported()) return;
        if (GET_PLAYERBOT_AI(bot)->GetMaster() != human) ++r.ledMasterLost;
        if (bot->GetVehicle()) ++r.ledSeated;
        if (bot->GetItemCount(ChargeItem)) ++r.ledCharges;
        bool const alive = bot->IsAlive();
        if (attacking && r.ledAshoreMs < 0 && alive && bot->GetPositionX() <= AtSeaX && bot->GetTransGUID().IsEmpty())
            r.ledAshoreMs = int32(t);
        int64 const from = !attacking ? int64(FollowGraceMs)
            : r.ledAshoreMs < 0 ? int64(-1) : int64(r.ledAshoreMs) + int64(FollowGraceMs);
        if (from < 0 || int64(t) < from || !alive || !human->IsAlive()) return;
        ++r.ledFollowSamples;
        if (Flat(bot->GetPositionX(), bot->GetPositionY(), human->GetPositionX(), human->GetPositionY()) <= FollowRange)
            ++r.ledFollowNear;
    }
    // The battleground's own end (Battleground::EndBattleground): the winner, the round's end, and the instant seating
    // (`end_instant`, an extra; the receipt is SampleEnd's, after the grace).
    void Ended(Battleground* bg, TeamId won)
    {
        ended = true;
        winner = won == TEAM_ALLIANCE ? "alliance" : won == TEAM_HORDE ? "horde" : "draw";
        Seated(bg, instantInVehicle, instantAboard);
        if (inRound) EndRound();
    }
    // The fixtures on the battleground map now: in a vehicle, aboard (on a hull, not seated) and in all.
    int32 Seated(Battleground* bg, int32& inVehicle, int32& aboard) const
    {
        int32 onMap = 0;
        inVehicle = aboard = 0;
        for (auto guid : guids)
            if (auto* p = Actor(guid); p && p->GetMap() == bg->FindBgMap())
            {
                ++onMap;
                if (p->GetVehicle()) ++inVehicle;
                else if (!p->GetTransGUID().IsEmpty()) ++aboard;
            }
        return onMap;
    }
    // The clean-end receipt (spec 5.3): who is still seated or aboard EndGraceMs after the end. Normal seating at the
    // instant of the end (drivers, crews) is not a fault; a bot the end did not release is.
    void SampleEnd(Battleground* bg) { endOnMap = Seated(bg, endInVehicle, endAboard); }
    json Status()
    {
        std::lock_guard<std::recursive_mutex> lock(mutex);
        json roundsJson = json::array(), bodiesJson = json::array();
        for (auto const& r : rounds) roundsJson.push_back(r.Json());
        for (auto const& b : bodies)
            bodiesJson.push_back({{"i", b.i}, {"x", b.x}, {"y", b.y}, {"z", b.z}, {"alive", b.alive},
                {"vehicle", b.vehicle}, {"seat", b.seat}, {"transport", b.transport}, {"charges", b.charges}});
        return {{"kind", "dojo-sota-observation"}, {"format", 1}, {"token", token}, {"state", state},
            {"failure", failure}, {"mode", mode}, {"bg", bgName}, {"size", size}, {"fixtures", fixtures},
            {"samples", samples}, {"max_gap_ms", maxGap}, {"elapsed_ms", elapsed}, {"ended", ended}, {"winner", winner},
            {"cleanup", cleanup}, {"rounds", roundsJson},
            {"end", {{"in_vehicle", endInVehicle}, {"on_transport", endAboard}, {"on_map", endOnMap},
                {"grace_ms", EndGraceMs}}},
            {"end_instant", {{"in_vehicle", instantInVehicle}, {"on_transport", instantAboard}}},
            {"probe", probe}, {"walls", walls},
            {"stopped", stopped}, {"step", step}, {"instance", instance}, {"planner", PlannerPresent()},
            {"gate_order", {"green", "yellow", "blue", "red", "purple", "chamber"}}, {"bodies", bodiesJson},
            {"led", {{"slot", led ? int(LedRow) : -1}, {"human_joined", humanJoined}, {"human_ended", humanEnded},
                {"master_moves", masterMoves}, {"follow_range", FollowRange}, {"follow_grace_ms", FollowGraceMs}}}};
    }
};
Trial trial;

class Commands : public CommandScript
{
public:
    Commands() : CommandScript("DojoSotaCommands") { }
    ChatCommandTable GetCommands() const override
    {
        static ChatCommandTable commands{{"prepare", Prepare, SEC_CONSOLE, Console::Yes},
            {"start", Start, SEC_CONSOLE, Console::Yes}, {"status", Status, SEC_CONSOLE, Console::Yes},
            {"abort", Abort, SEC_CONSOLE, Console::Yes}};
        static ChatCommandTable dojo{{"sota", commands}};
        return {{"dojo", dojo}};
    }
    static bool Prepare(ChatHandler* h) { h->SendSysMessage("dojo sota: " + trial.Prepare()); return true; }
    static bool Start(ChatHandler* h, Tail args)
    {
        std::istringstream in{std::string(args)};
        std::string token, size, mode, bg, extra; in >> token >> size >> mode >> bg >> extra;
        bool const known = mode == "normal" || mode == "negative" || mode == "probe" || mode == "led";
        if (!extra.empty() || (size != "7" && size != "15") || !known || (bg != "sa" && bg != "ab"))
            h->SendSysMessage("dojo sota: expected token 7|15 normal|negative|probe|led sa|ab");
        else h->SendSysMessage("dojo sota: " + trial.Start(token, uint32(std::stoul(size)), mode, bg));
        return true;
    }
    static bool Status(ChatHandler* h) { h->SendSysMessage("dojo-sota " + trial.Status().dump()); return true; }
    static bool Abort(ChatHandler* h)
    {
        std::lock_guard<std::recursive_mutex> lock(trial.mutex);
        if (trial.state == "preparing")
        { trial.PrepareFail("aborted"); h->SendSysMessage("dojo sota: preparation aborted"); }
        else if (trial.state == "starting" || trial.state == "running")
        { trial.Fail("aborted"); h->SendSysMessage("dojo sota: cleanup requested"); }
        else h->SendSysMessage("dojo sota: nothing to abort");
        return true;
    }
};
class Ticks : public WorldScript
{
public:
    Ticks() : WorldScript("DojoSotaTicks", {WORLDHOOK_ON_UPDATE}) { }
    void OnUpdate(uint32 diff) override { trial.WorldUpdate(diff); }
};
class MapTicks : public AllMapScript
{
public:
    MapTicks() : AllMapScript("DojoSotaMapTicks", {ALLMAPHOOK_ON_MAP_UPDATE}) { }
    void OnMapUpdate(Map* map, uint32 diff) override
    {
        if (map && (map->GetId() == SotaMap || map->GetId() == AbMap)) trial.MapUpdate(map, diff);
    }
};
// demolishers_destroyed: a demolisher's death whose killer (or the player behind it: a gun's crew, a pet's owner) is
// a defender.
class Deaths : public UnitScript
{
public:
    Deaths() : UnitScript("DojoSotaDeaths", true, {UNITHOOK_ON_UNIT_DEATH}) { }
    void OnUnitDeath(Unit* unit, Unit* killer) override
    {
        if (!unit || !killer || unit->GetEntry() != DemolisherEntry || unit->GetMapId() != SotaMap) return;
        std::lock_guard<std::recursive_mutex> lock(trial.mutex);
        if (!trial.Here(unit) || !trial.inRound || trial.rounds.back().attackers == TEAM_NEUTRAL) return;
        auto* player = killer->GetCharmerOrOwnerPlayerOrPlayerItself();
        if (player && player->GetBgTeamId() != trial.rounds.back().attackers) ++trial.rounds.back().demolishersDestroyed;
    }
};
// casts: the fixtures' (and their vehicles') boulder, ram, rocket blast and Opening casts, and the relic casts; the
// end-of-round spell (52459) from anyone, the round's timeout mark.
class Casts : public AllSpellScript
{
public:
    Casts() : AllSpellScript("DojoSotaCasts", {ALLSPELLHOOK_ON_CAST}) { }
    void OnSpellCast(Spell* spell, Unit* caster, SpellInfo const* info, bool) override
    {
        if (!spell || !caster || !info || caster->GetMapId() != SotaMap) return;
        std::lock_guard<std::recursive_mutex> lock(trial.mutex);
        if (!trial.Here(caster) || !trial.inRound) return;
        Round& r = trial.rounds.back();
        if (info->Id == EndOfRoundSpell) { r.endOfRound = true; return; }
        if (spell->IsTriggered()) return;
        auto* player = caster->GetCharmerOrOwnerPlayerOrPlayerItself();
        int const index = player ? trial.Index(player->GetGUID()) : -1;
        if (index < 0) return;
        bool objective = info->Id == OpenRelicSpell;
        if (info->Id == OpenRelicSpell) ++r.relicOpens;
        for (std::size_t k = 0; k < CastSpells.size(); ++k)
            if (info->Id == CastSpells[k]) { ++r.casts[k]; objective = true; }
        if (objective && index == trial.ledIndex) ++r.ledCasts;
    }
};
// teleported_ashore (review B M1): a landing's fallback teleport as the core carries it out, R9's straggler teleport or
// the jump's own. Player::TeleportTo calls this hook before it moves anyone, so the position is still the one the
// teleport leaves: a living attacking fixture taken to the shore from a boat, docked or not, or from the sea (#593
// review r2, N3; DojoSotaRules.h). It counts for the round whose clock it fell in (N7): the open round's while the
// battleground is live, else the next round whose attackers are known, which folds in its own side's (Codex P2:
// warmup included). A late joiner's spot is not a fixture's.
class Teleports : public PlayerScript
{
public:
    Teleports() : PlayerScript("DojoSotaTeleports", {PLAYERHOOK_ON_BEFORE_TELEPORT}) { }
    bool OnPlayerBeforeTeleport(Player* player, uint32 mapid, float x, float, float, float, uint32, Unit*) override
    {
        if (!player || mapid != SotaMap || player->GetMapId() != SotaMap) return true;
        if (!FallbackTeleport(player->IsAlive(), Aboard(player), player->GetPositionX(), x))
            return true;
        std::lock_guard<std::recursive_mutex> lock(trial.mutex);
        if (!trial.Here(player)) return true;
        int const index = trial.Index(player->GetGUID());
        if (index < 0 || std::size_t(index) >= trial.pendingSide.size()) return true;
        Battleground* bg = trial.Bg();
        bool const live = bg && bg->GetStatus() == STATUS_IN_PROGRESS;
        Round* open = trial.rounds.empty() ? nullptr : &trial.rounds.back();
        if (TeleportCredit(live, trial.inRound, open && open->attackers != TEAM_NEUTRAL) == Credit::Open)
        {
            Round& r = *open;
            if (std::size_t(index) >= r.teleported.size() || player->GetBgTeamId() != r.attackers
                || r.teleported[std::size_t(index)]) return true;
            r.teleported[std::size_t(index)] = true;
            ++r.teleportedAshore;
            if (index == trial.ledIndex) r.ledTeleported = true;
        }
        else trial.pendingSide[std::size_t(index)] = uint8(player->GetBgTeamId());
        return true;
    }
};
// damage_by_spell: every hit on the six gates, by spell (R13, ruling F11).
class Gates : public AllGameObjectScript
{
public:
    Gates() : AllGameObjectScript("DojoSotaGates") { }
    void OnGameObjectModifyHealth(GameObject* go, Unit*, int32& change, SpellInfo const* info) override
    {
        if (!go || change >= 0 || go->GetMapId() != SotaMap || GateOfEntry(go->GetEntry()) < 0) return;
        std::lock_guard<std::recursive_mutex> lock(trial.mutex);
        uint32 const health = go->GetGOValue()->Building.Health;
        if (!trial.Here(go) || !trial.inRound || !health) return;
        std::size_t k = 0;
        while (k < DamageSpells.size() && (!info || info->Id != DamageSpells[k])) ++k;
        trial.rounds.back().damage[k] += std::min<uint64>(uint64(-int64(change)), health);
    }
};
class MatchEnd : public AllBattlegroundScript
{
public:
    MatchEnd() : AllBattlegroundScript("DojoSotaEnd", {ALLBATTLEGROUNDHOOK_ON_BATTLEGROUND_END}) { }
    void OnBattlegroundEnd(Battleground* bg, TeamId won) override
    {
        if (!bg) return;
        std::lock_guard<std::recursive_mutex> lock(trial.mutex);
        if (trial.active && trial.state == "running" && trial.instance && bg->GetInstanceID() == trial.instance
            && bg->GetBgTypeID() == trial.type) trial.Ended(bg, won);
    }
};
// relic_proof.message: the attackers' "captured the titan portal" system message, which only
// BattlegroundSA::EventPlayerUsedGO sends. Bot sessions have no socket; this hook still sees what they are sent.
class RelicMessage : public ServerScript
{
public:
    RelicMessage() : ServerScript("DojoSotaRelicMessage", {SERVERHOOK_ON_PACKET_SENT}) { }
    void OnPacketSent(WorldSession* session, WorldPacket const& packet) override
    {
        if (packet.GetOpcode() != SMSG_MESSAGECHAT || !session || packet.empty()) return;
        auto* player = session->GetPlayer();
        if (!player || player->GetMapId() != SotaMap) return;
        std::lock_guard<std::recursive_mutex> lock(trial.mutex);
        if (!trial.Here(player) || !trial.inRound || trial.rounds.back().relicMessage || trial.Index(player->GetGUID()) < 0)
            return;
        std::string_view const raw(reinterpret_cast<char const*>(packet.contents()), packet.size());
        for (uint32 entry : {RelicMessageAlliance, RelicMessageHorde})
        {
            std::string const text = session->GetAcoreString(entry);
            if (text.empty() || raw.find(text) == std::string_view::npos) continue;
            Round& r = trial.rounds.back();
            r.relicMessage = true;
            if (r.relicMs < 0) r.relicMs = int32(trial.elapsed - r.startMs);
        }
    }
};
// relic_proof.criterion: Storm the Beach's criterion (spell 65246), set on the attackers at a capture. A fixture that
// already holds the achievement is not updated again, so the message is the primary proof.
class RelicCriterion : public PlayerScript
{
public:
    RelicCriterion() : PlayerScript("DojoSotaRelicCriterion", {PLAYERHOOK_ON_CRITERIA_PROGRESS}) { }
    void OnPlayerCriteriaProgress(Player* player, AchievementCriteriaEntry const* criteria) override
    {
        if (!player || !criteria || criteria->requiredType != ACHIEVEMENT_CRITERIA_TYPE_BE_SPELL_TARGET
            || criteria->be_spell_target.spellID != RelicCriterionSpell || player->GetMapId() != SotaMap) return;
        std::lock_guard<std::recursive_mutex> lock(trial.mutex);
        if (!trial.Here(player) || !trial.inRound || trial.Index(player->GetGUID()) < 0) return;
        Round& r = trial.rounds.back();
        r.relicCriterion = true;
        if (r.relicMs < 0) r.relicMs = int32(trial.elapsed - r.startMs);
    }
};
}
void AddSC_dojo_sota()
{
    new Commands(); new Ticks(); new MapTicks(); new Deaths(); new Casts(); new Gates(); new MatchEnd(); new RelicMessage();
    new RelicCriterion(); new Teleports();
}
#else
void AddSC_dojo_sota() { }
#endif
#else
void AddSC_dojo_sota() { }
#endif
