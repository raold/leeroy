// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_ARENA_SIGNUP_POLICY_H
#define MOD_LEEROY_ARENA_SIGNUP_POLICY_H

#include <algorithm>
#include <array>
#include <cstdint>
#include <utility>

namespace Leeroy
{
// The core refuses arena charters and team invites below the server's level cap, so a cap above 80 shuts out every
// level-80 bot. These four packets keep the floor at 80.
inline constexpr std::uint32_t kArenaSignupFloor = 80;
// CMSG_PETITION_BUY, CMSG_PETITION_SIGN, CMSG_OFFER_PETITION, CMSG_ARENA_TEAM_INVITE; checked in LeeroyArenaSignup.cpp
inline constexpr std::array<std::uint16_t, 4> kArenaSignupOpcodes{0x1BD, 0x1C0, 0x1C3, 0x34F};

constexpr bool IsArenaSignup(std::uint16_t opcode)
{
    return std::find(kArenaSignupOpcodes.begin(), kArenaSignupOpcodes.end(), opcode) != kArenaSignupOpcodes.end();
}

// Lowers the level cap for one scope and puts it back on every way out, an exception included.
template <class Write>
class ScopedLevelCap
{
public:
    ScopedLevelCap(std::uint32_t current, std::uint32_t lowered, Write write)
        : _write(std::move(write)), _current(current)
    {
        _write(lowered);
    }
    ~ScopedLevelCap() { _write(_current); }
    ScopedLevelCap(ScopedLevelCap const&) = delete;
    ScopedLevelCap& operator=(ScopedLevelCap const&) = delete;

private:
    Write _write;
    std::uint32_t _current;
};
}
#endif
