// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#ifndef MOD_LEEROY_ETIQUETTE_INBOX_H
#define MOD_LEEROY_ETIQUETTE_INBOX_H

// What his client tells etiquette (his ready checks and answers, his marks, his pull timers), captured by the packet
// and chat hooks as small immutable events and applied later on the world thread, which alone owns etiquette's
// state. Pure: no core types; any thread may push, one thread drains.

#include <cstddef>
#include <cstdint>
#include <mutex>
#include <vector>

namespace Leeroy::Etiquette
{
enum class EventKind : std::uint8_t
{
    DbmPull,         // his DBM pull timer: seconds (0 cancels)
    TextPull,        // his own "pull in N" line: seconds
    ReadyStart,      // he started a ready check
    ReadyAnswer,     // his answer to one: value 1 ready, 0 not
    ReadyFinished,   // his client ended a ready check
    Mark,            // he set or cleared a raid icon: value is the icon
};

struct Event
{
    EventKind kind = EventKind::Mark;
    std::uint32_t seconds = 0;
    std::uint8_t value = 0;
    std::uint64_t atMs = 0;   // when the hook saw it
};

class Inbox
{
public:
    explicit Inbox(std::size_t capacity) : _capacity(capacity) { }

    // Queues the event; when the inbox is full it is dropped and counted instead. False when dropped.
    bool Push(Event const& event);

    struct Drained
    {
        std::vector<Event> events;   // in the order they were pushed
        std::uint64_t dropped = 0;   // dropped since the last drain
    };
    // Everything queued, in push order, and the drop count; the inbox is empty afterwards.
    Drained Drain();

    // An event of this kind waits to be drained.
    bool Pending(EventKind kind) const;

private:
    mutable std::mutex _mutex;
    std::vector<Event> _events;
    std::size_t _capacity;
    std::uint64_t _dropped = 0;
};
}

#endif
