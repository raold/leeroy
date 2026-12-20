// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_ARENA_SIGNUP_POLICY_H
#define MOD_LEEROY_ARENA_SIGNUP_POLICY_H

#include <array>
#include <cstdint>
#include <utility>

namespace Leeroy
{
// The core refuses arena charters and team invites below the server's level cap. These packets keep the floor at 80.
inline constexpr std::uint32_t kArenaSignupFloor = 80;
// CMSG_PETITION_BUY, CMSG_PETITION_SIGN, CMSG_OFFER_PETITION, CMSG_ARENA_TEAM_INVITE (LeeroyArenaSignup.cpp checks them)
inline constexpr std::array<std::uint16_t, 4> kArenaSignupOpcodes{0x1BD, 0x1C0, 0x1C3, 0x34F};

constexpr bool IsArenaSignup(std::uint16_t)
{
    return false;
}

template <class Write>
class ScopedLevelCap
{
public:
    ScopedLevelCap(std::uint32_t, std::uint32_t, Write) { }
};
}
#endif
