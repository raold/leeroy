// Game boundaries only. NewRpgInfo, NewRpgStatusUpdateAction and the methods used here come from the applied module.
#include <cassert>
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

using uint32 = std::uint32_t;
using int32 = std::int32_t;

void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "rpg travel give-up regression: " << what << "\n";
    throw std::runtime_error(what);
}

constexpr auto MINUTE = 60;
constexpr auto HOUR = MINUTE * 60;
constexpr auto IN_MILLISECONDS = 1000;
uint32 now = 1000;
uint32 getMSTime() { return now; }
uint32 GetMSTimeDiffToNow(uint32 then) { return now - then; }

enum NewRpgStatus : int
{
    RPG_IDLE = 0,
    RPG_GO_GRIND = 1,
    RPG_GO_CAMP = 2,
    RPG_WANDER_RANDOM = 3,
    RPG_WANDER_NPC = 4,
    RPG_DO_QUEST = 5,
    RPG_TRAVEL_FLIGHT = 6,
    RPG_REST = 7,
    RPG_OUTDOOR_PVP = 8,
    RPG_DO_GATHER = 9,
    RPG_STATUS_END = 10
};
struct WorldPosition
{
    float x = 0.0f, y = 0.0f;
    bool operator==(WorldPosition const& other) const { return x == other.x && y == other.y; }
    bool operator!=(WorldPosition const& other) const { return !(*this == other); }
};
struct ObjectGuid
{
    using LowType = uint32;
    uint32 raw = 0;
    void Clear() { raw = 0; }
    bool IsEmpty() const { return raw == 0; }
    bool operator<(ObjectGuid const& other) const { return raw < other.raw; }
};
using GuidSet = std::set<ObjectGuid>;
struct Quest;

#include "RpgInfo.inc"
;
#include "RpgNoteLife.inc"
#include "RpgChangeToGoGrind.inc"
#include "RpgChangeToGoCamp.inc"
#include "RpgChangeToWanderNpc.inc"
#include "RpgChangeToWanderRandom.inc"
#include "RpgChangeToIdle.inc"
#include "RpgGetStatus.inc"

struct Event
{
};
struct Player
{
    WorldPosition at;
    float GetExactDist(WorldPosition const& pos) const { return std::hypot(at.x - pos.x, at.y - pos.y); }
    bool IsInFlight() const { return false; }
};
struct PlayerbotAI
{
    NewRpgInfo rpgInfo;
    Player player;
};
class NewRpgBaseAction
{
public:
    NewRpgBaseAction(PlayerbotAI* ai, char const*) : botAI(ai), bot(&ai->player) {}
    virtual ~NewRpgBaseAction() = default;
    virtual bool Execute(Event event) = 0;

protected:
    bool RandomChangeStatus(std::vector<NewRpgStatus>) { return true; }
    PlayerbotAI* botAI;
    Player* bot;
    ObjectGuid questGiver;
};
#define AI_VALUE(type, name) questGiver

#include "RpgStatusUpdateAction.inc"
;
#include "RpgStatusUpdateExecute.inc"

struct Probe : NewRpgStatusUpdateAction
{
    using NewRpgStatusUpdateAction::NewRpgStatusUpdateAction;
    uint32 GrindCap() const { return statusGoGrindDuration; }
    uint32 CampCap() const { return statusGoCampDuration; }
    uint32 WanderCap() const { return statusWanderRandomDuration; }
    uint32 QuestCap() const { return statusDoQuestDuration; }
    uint32 DeathLimit() const { return travelDeathLimit; }
};

// A fight on every tick resets the stuck-teleport fields, as PlayerbotAI::UpdateAI does; the travel cap must hold.
void Fight(NewRpgInfo& info)
{
    info.stuckTs = getMSTime();
    info.stuckAttempts = 0;
    info.nearestMoveFarDis = FLT_MAX;
}

// One death seen over two dead ticks, then the revive.
void Die(NewRpgInfo& info)
{
    info.NoteLife(false);
    info.NoteLife(false);
    info.NoteLife(true);
}

void TravelUntilCap(PlayerbotAI& ai, Probe& action, uint32 cap, NewRpgStatus status, char const* what)
{
    NewRpgInfo& info = ai.rpgInfo;
    uint32 const start = now;
    for (uint32 elapsed = 0; elapsed <= cap; elapsed += 5 * IN_MILLISECONDS)
    {
        now = start + elapsed;
        Fight(info);
        check(!action.Execute(Event{}) && info.GetStatus() == status, what);
    }
    now = start + cap + 1;
    check(action.Execute(Event{}) && info.GetStatus() == RPG_IDLE, what);
}

int Run()
{
    PlayerbotAI ai;
    Probe action(&ai);
    NewRpgInfo& info = ai.rpgInfo;
    WorldPosition const grindSpot{100.0f, 0.0f};
    WorldPosition const camp{0.0f, 200.0f};

    check(action.GrindCap() > action.WanderCap() && action.GrindCap() <= action.QuestCap(), "grind cap out of range");
    check(action.CampCap() > action.WanderCap() && action.CampCap() <= action.QuestCap(), "camp cap out of range");
    check(action.DeathLimit() > 1, "death limit too low");

    // A destination it never reaches: kept through endless fights until the cap, then given up for a new plan.
    info.ChangeToGoGrind(grindSpot);
    TravelUntilCap(ai, action, action.GrindCap(), RPG_GO_GRIND, "grind cap");
    info.ChangeToGoCamp(camp);
    TravelUntilCap(ai, action, action.CampCap(), RPG_GO_CAMP, "camp cap");

    // Arrival still ends the trip as before.
    info.ChangeToGoGrind(grindSpot);
    ai.player.at = {95.0f, 0.0f};
    now += IN_MILLISECONDS;
    check(action.Execute(Event{}) && info.GetStatus() == RPG_WANDER_RANDOM, "arrival at the grind spot");
    info.ChangeToGoCamp(camp);
    ai.player.at = {0.0f, 195.0f};
    check(action.Execute(Event{}) && info.GetStatus() == RPG_WANDER_NPC, "arrival at the camp");

    // Arrival still wins once the cap has passed.
    info.ChangeToGoGrind(grindSpot);
    now += action.GrindCap() + 1;
    ai.player.at = {95.0f, 0.0f};
    check(action.Execute(Event{}) && info.GetStatus() == RPG_WANDER_RANDOM, "late arrival at the grind spot");
    info.ChangeToGoCamp(camp);
    now += action.CampCap() + 1;
    ai.player.at = {0.0f, 195.0f};
    check(action.Execute(Event{}) && info.GetStatus() == RPG_WANDER_NPC, "late arrival at the camp");
    ai.player.at = {0.0f, 0.0f};

    // Dying on the way: one short of the limit keeps the trip, the limit ends it.
    info.ChangeToGoGrind(grindSpot);
    for (uint32 death = 1; death < action.DeathLimit(); ++death)
        Die(info);
    check(!action.Execute(Event{}) && info.GetStatus() == RPG_GO_GRIND, "grind given up early");
    Die(info);
    check(action.Execute(Event{}) && info.GetStatus() == RPG_IDLE, "grind kept past the death limit");

    // Deaths before a trip do not count against it.
    info.ChangeToWanderRandom();
    for (uint32 death = 0; death < action.DeathLimit(); ++death)
        Die(info);
    check(!action.Execute(Event{}) && info.GetStatus() == RPG_WANDER_RANDOM, "deaths ended another status");
    info.ChangeToGoCamp(camp);
    for (uint32 death = 1; death < action.DeathLimit(); ++death)
        Die(info);
    check(!action.Execute(Event{}) && info.GetStatus() == RPG_GO_CAMP, "earlier deaths counted against the camp");
    Die(info);
    check(action.Execute(Event{}) && info.GetStatus() == RPG_IDLE, "camp kept past the death limit");
    // The camp's deaths are not carried into the next trip.
    check(info.travelDeaths >= action.DeathLimit(), "camp deaths not counted");
    info.ChangeToGoGrind(grindSpot);
    check(!action.Execute(Event{}) && info.GetStatus() == RPG_GO_GRIND, "earlier deaths counted against the grind");

    std::cout << "rpg travel give-up: ok\n";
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
