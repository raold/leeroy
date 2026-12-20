// Game boundaries only. AutoMaintenanceOnLevelupAction::Execute comes from the applied module.
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

using uint8 = std::uint8_t;
using int32 = std::int32_t;
using uint32 = std::uint32_t;

void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "level-up upkeep regression: " << what << "\n";
    throw std::runtime_error(what);
}

#define DEFAULT_MAX_LEVEL 80
enum Powers { MAX_POWERS = 7 };
enum Stats { STAT_STRENGTH, MAX_STATS = 5 };

struct WorldPacket
{
    std::vector<uint32> words;
    std::size_t position = 0;
    std::size_t size() const { return words.size() * 4; }
    void rpos(std::size_t to) { position = to / 4; }
    uint32 next()
    {
        if (position >= words.size())
            throw std::out_of_range("read past the end of the packet");
        return words[position++];
    }
    WorldPacket& operator>>(int32& value) { value = static_cast<int32>(next()); return *this; }
};
struct Event
{
    WorldPacket packet;
    WorldPacket& getPacket() { return packet; }
};
struct Player
{
    uint8 level;
    uint8 GetLevel() const { return level; }
};
struct AutoMaintenanceOnLevelupAction
{
    Player* bot;
    std::string ran;

    bool Execute(Event event);
    void AutoPickTalents() { ran += "talents "; }
    void AutoLearnSpell() { ran += "spells "; }
    void AutoTeleportForLevel() { ran += "teleport "; }
    void AutoUpgradeEquip() { ran += "equip "; }
};

#include "LevelUpExecute.inc"

// SMSG_LEVELUP_INFO as Player::GiveLevel sends it: the level, then what it adds to the base health, the seven powers
// and the five base stats.
Event levelTo(uint32 level, int32 health, std::vector<int32> const& stats)
{
    Event event;
    event.packet.words = {level, static_cast<uint32>(health), 0, 0, 0, 0, 0, 0, 0};
    for (int32 stat : stats)
        event.packet.words.push_back(static_cast<uint32>(stat));
    return event;
}

std::vector<int32> const RISE{2, 1, 2, 0, 0};

std::string upkeep(uint8 level, Event const& event)
{
    Player player{level};
    AutoMaintenanceOnLevelupAction action{&player, {}};
    bool const executed = action.Execute(event);
    check(executed == !action.ran.empty(), "Execute must say whether the upkeep ran");
    return action.ran;
}

constexpr char const* ALL = "talents spells teleport equip ";

void upTo80TheUpkeepRuns()
{
    for (uint32 level : {2u, 70u, 79u, 80u})
        check(upkeep(static_cast<uint8>(level), levelTo(level, 40, RISE)) == ALL, "a level up to 80 gets the upkeep");
}

// Warriors reach 11, and paladins 2 and 15, with less base health than before; one stat may drop by a point too.
void aLevelUpThatCostsHealthStillCounts()
{
    check(upkeep(11, levelTo(11, -1, {2, 1, 2, 0, -1})) == ALL, "a level-up with less base health gets the upkeep");
}

void past80ItIsHeldOff()
{
    for (uint32 level : {81u, 85u, 90u})
        check(upkeep(static_cast<uint8>(level), levelTo(level, 40, RISE)).empty(), "past 80 the upkeep must not run");
}

void aLoweredLevelIsNoLevelUp()
{
    check(upkeep(80, levelTo(80, -2000, {-11, -7, -12, 0, -3})).empty(), "a level put back to 80 must not run the upkeep");
    check(upkeep(79, levelTo(79, -70, {-2, 0, 0, 0, 0})).empty(), "a level lowered by one must not run the upkeep");
}

// Run by name, the action has no packet to read.
void withoutAPacketItRunsAsBefore()
{
    check(upkeep(80, Event{}) == ALL, "without a packet the upkeep must run");
}

int main()
{
    int failed = 0;
    for (auto test : {upTo80TheUpkeepRuns, aLevelUpThatCostsHealthStillCounts, past80ItIsHeldOff, aLoweredLevelIsNoLevelUp,
                      withoutAPacketItRunsAsBefore})
    {
        try
        {
            test();
        }
        catch (std::exception const&)
        {
            ++failed;
        }
    }
    std::cout << (failed ? "failed: " + std::to_string(failed) : std::string("level-up upkeep tests passed")) << "\n";
    return failed;
}
