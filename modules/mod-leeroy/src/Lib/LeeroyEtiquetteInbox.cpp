// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyEtiquetteInbox.h"

#include <algorithm>
#include <utility>

namespace Leeroy::Etiquette
{
bool Inbox::Push(Event const& event)
{
    std::lock_guard guard(_mutex);
    if (_events.size() >= _capacity)
    {
        ++_dropped;
        return false;
    }
    _events.push_back(event);
    return true;
}

Inbox::Drained Inbox::Drain()
{
    Drained drained;
    std::lock_guard guard(_mutex);
    drained.events.swap(_events);
    drained.dropped = std::exchange(_dropped, 0);
    return drained;
}

bool Inbox::Pending(EventKind kind) const
{
    std::lock_guard guard(_mutex);
    return std::any_of(_events.begin(), _events.end(), [kind](Event const& event) { return event.kind == kind; });
}
}
