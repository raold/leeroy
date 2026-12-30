// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// Which of the hall's ten mobs before Mindbender Ghur'sha are left as his fight begins, for a person to read: a start
// at his door may leave out only what a full run has killed by then. No judge reads it.

#ifndef MOD_DOJO_TOTT_HALL_H
#define MOD_DOJO_TOTT_HALL_H

#include <array>
#include <cstdint>
#include <optional>
#include <set>
#include <string>

namespace Dojo::Tott
{
namespace Id
{
// By spawn id: two Faceless Watchers, three Gilgoblin Hunters and five Gilgoblin Aquamages.
inline constexpr std::array<uint32_t, 10> HallSpawns = { 5401140, 5401150, 5401142, 5401145, 5401153,
                                                         5401141, 5401144, 5401147, 5401152, 5401154 };
}

struct HallLine
{
    uint32_t instance = 0;
    uint32_t pull = 0;
    std::set<uint32_t> living;  // those alive in the world
    std::set<uint32_t> died;    // those seen to die
};
// `living` names the living ones. A `dead` one was seen to die and isn't alive again. All others are `absent`: out of
// the world, or a body nobody saw die. So the hall is cleared only with dead=10 absent=0.
std::string FormatHall(HallLine const& line);

class HallWatch
{
public:
    explicit HallWatch(uint32_t instance) : instance(instance) { }
    // A creature of the map died. Its death is kept, since a body leaves the world minutes later.
    void Died(uint32_t spawn);
    // Each second, with the ten's living ones: the line, with the first reading that finds a pull of his on.
    std::optional<std::string> Read(bool fighting, std::set<uint32_t> const& living);
    // The party has gone: its pulls are counted afresh. What died stays dead.
    void Left();

private:
    uint32_t instance;
    uint32_t pulls = 0;
    bool on = false;
    std::set<uint32_t> died;  // of the ten, until it is seen alive again
};
}  // namespace Dojo::Tott

#endif
