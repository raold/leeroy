// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#pragma once

// The order DojoOffline's Identify creates the synthetic guild's missing characters in, by fixture slot. No game types,
// so the dojo tests pin it.

#include <array>
#include <cstddef>

namespace Dojo
{
// Slot 0 of the fixtures is the guild's human, Dojomaster, on DOJORAID.
inline constexpr std::size_t FixtureHumanSlot = 0;

// Slots 1 to N-1 in order, then the human. A fresh realm numbers its characters from 1, which is also the live
// install's first character, and realm found refuses a fixture human with the live Leeroy.HumanGuid
// (provision.refuse_live_identity): created last, he is never a fresh realm's first character. A realm that already
// has the fixtures keeps their guids, since only missing names are created.
template <std::size_t N>
constexpr std::array<std::size_t, N> FixtureCreationOrder()
{
    std::array<std::size_t, N> order{};
    for (std::size_t n = 0; n < N; ++n)
        order[n] = (n + 1) % N;
    return order;
}
}
