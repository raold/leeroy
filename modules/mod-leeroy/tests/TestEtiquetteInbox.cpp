// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include <cstdint>
#include <thread>
#include <vector>
// The worldserver includes windows.h before this header; its macros must not break it.
#define near
#define far
#define small char
#define IN
#define OUT
#define OPTIONAL
#define ERROR 0
#define DELETE (0x00010000L)
#define interface struct
#include "LeeroyEtiquetteInbox.h"
#undef near
#undef far
#undef small
#undef IN
#undef OUT
#undef OPTIONAL
#undef ERROR
#undef DELETE
#undef interface
#include "TestHarness.h"

using namespace Leeroy::Etiquette;

LEEROY_TEST(EtiquetteInbox_DrainsInPushOrderOnce)
{
    Inbox inbox(8);
    CHECK(inbox.Push({EventKind::DbmPull, 10, 0, 100}));
    CHECK(inbox.Push({EventKind::ReadyStart, 0, 0, 200}));
    CHECK(inbox.Push({EventKind::Mark, 0, 7, 300}));
    CHECK(inbox.Pending(EventKind::ReadyStart) && !inbox.Pending(EventKind::ReadyAnswer));
    Inbox::Drained const first = inbox.Drain();
    CHECK_EQ(first.events.size(), std::size_t{3});
    CHECK(first.events[0].kind == EventKind::DbmPull && first.events[0].seconds == 10);
    CHECK(first.events[1].kind == EventKind::ReadyStart && first.events[1].atMs == 200);
    CHECK(first.events[2].kind == EventKind::Mark && first.events[2].value == 7);
    CHECK_EQ(first.dropped, std::uint64_t{0});
    CHECK(!inbox.Pending(EventKind::ReadyStart));
    CHECK(inbox.Drain().events.empty());   // drained once
}

LEEROY_TEST(EtiquetteInbox_BoundedWithDropCounting)
{
    Inbox inbox(4);
    for (std::uint32_t i = 0; i < 7; ++i)
        CHECK_EQ(inbox.Push({EventKind::TextPull, i, 0, i}), i < 4);
    Inbox::Drained drained = inbox.Drain();
    CHECK_EQ(drained.events.size(), std::size_t{4});
    for (std::uint32_t i = 0; i < 4; ++i)
        CHECK_EQ(drained.events[i].seconds, i);   // the first ones kept, in order
    CHECK_EQ(drained.dropped, std::uint64_t{3});
    drained = inbox.Drain();
    CHECK(drained.events.empty() && drained.dropped == 0);   // the count resets with each drain
    CHECK(inbox.Push({EventKind::Mark, 0, 1, 1}));            // room again
}

LEEROY_TEST(EtiquetteInbox_ManyThreadsPushOneDrains)
{
    constexpr std::uint32_t kThreads = 4;
    constexpr std::uint32_t kEach = 250;
    Inbox inbox(kThreads * kEach);
    std::vector<std::thread> producers;
    for (std::uint32_t t = 0; t < kThreads; ++t)
        producers.emplace_back([&inbox, t]()
        {
            for (std::uint32_t i = 0; i < kEach; ++i)
                inbox.Push({EventKind::Mark, i, static_cast<std::uint8_t>(t), 0});
        });
    for (std::thread& producer : producers)
        producer.join();
    Inbox::Drained const drained = inbox.Drain();
    CHECK_EQ(drained.events.size(), std::size_t{kThreads * kEach});
    CHECK_EQ(drained.dropped, std::uint64_t{0});
    // Each producer's events come out in the order it pushed them, none lost or doubled.
    std::vector<std::uint32_t> next(kThreads, 0);
    bool ordered = true;
    for (Event const& event : drained.events)
    {
        ordered = ordered && event.value < kThreads && event.seconds == next[event.value];
        if (event.value < kThreads)
            ++next[event.value];
    }
    CHECK(ordered);
    for (std::uint32_t t = 0; t < kThreads; ++t)
        CHECK_EQ(next[t], kEach);

    // Full under contention: the overflow is counted, never stored.
    Inbox tight(100);
    std::vector<std::thread> crowd;
    for (std::uint32_t t = 0; t < kThreads; ++t)
        crowd.emplace_back([&tight]()
        {
            for (std::uint32_t i = 0; i < 50; ++i)
                tight.Push({EventKind::TextPull, i, 0, 0});
        });
    for (std::thread& producer : crowd)
        producer.join();
    Inbox::Drained const full = tight.Drain();
    CHECK_EQ(full.events.size(), std::size_t{100});
    CHECK_EQ(full.dropped, std::uint64_t{kThreads * 50 - 100});
}
