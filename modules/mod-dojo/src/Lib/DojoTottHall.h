// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// Which of the hall's ten mobs before Mindbender Ghur'sha are left as his fight begins, for a person to read: a start
// at his door may leave out only what a full run has killed by then. No judge reads it.

#ifndef MOD_DOJO_TOTT_HALL_H
#define MOD_DOJO_TOTT_HALL_H

#include <array>
#include <cstdint>
#include <map>
#include <optional>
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
    std::map<uint32_t, bool> seen;  // of the ten, those in the world: alive or not
};
// `living` names the living ones. A spawn that is not in the world is `absent`, never dead: its part of the map may not
// be loaded. So the hall is cleared only with dead=10 absent=0.
std::string FormatHall(HallLine const& line);

class HallWatch
{
public:
    explicit HallWatch(uint32_t instance) : instance(instance) { }
    // Each second: the line, with the first reading that finds a pull of his on.
    std::optional<std::string> Read(bool fighting, std::map<uint32_t, bool> const& seen);

private:
    uint32_t instance;
    uint32_t pulls = 0;
    bool on = false;
};
}  // namespace Dojo::Tott

#endif
