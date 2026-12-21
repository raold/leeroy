// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

// The synthetic guild's creation order (DojoOffline's Identify). A fresh realm numbers its characters from 1, which is
// also the live install's first character, and realm found refuses a fixture human with the live HumanGuid.

#include "DojoFixtureOrder.h"
#include "TestHarness.h"

#include <array>
#include <cstddef>

namespace
{
constexpr std::size_t FixtureCount = 13;  // DojoOffline.cpp's Fixtures
}

DOJO_TEST(FixtureOrderCreatesTheHumanLast)
{
    auto const order = Dojo::FixtureCreationOrder<FixtureCount>();
    CHECK(order.front() != Dojo::FixtureHumanSlot);
    CHECK_EQ(order.back(), Dojo::FixtureHumanSlot);
}

DOJO_TEST(FixtureOrderCreatesEverySlotOnce)
{
    auto const order = Dojo::FixtureCreationOrder<FixtureCount>();
    std::array<int, FixtureCount> seen{};
    for (std::size_t slot : order)
    {
        CHECK(slot < seen.size());
        if (slot < seen.size())
            ++seen[slot];
    }
    for (int count : seen)
        CHECK_EQ(count, 1);
}
