// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#pragma once

// Pure rules of the SotA receipts (DojoSota.cpp): which teleports count as a landing's fallback, which round they count
// for, and whether Dojomaster starts the led case clean. No game types, so the dojo tests pin them.

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <vector>

namespace Dojo::SotaRules
{
// The sea starts east of this line; a docked boat lies west of it (x 1603-1620).
inline constexpr float AtSeaX = 1700.f;
// A fixture's battleground side, as the core's TeamId numbers it.
inline constexpr std::uint8_t Alliance = 0, Horde = 1, NoSide = 2;

// A landing's fallback teleport (#593 review r2, N3 and Codex P2): a living fixture taken to the shore from a boat,
// docked or not (the jump's own fallback leaves a docked deck), or from the sea (R9). Spirit-release and graveyard
// moves are of the dead; a round's boat placement goes to the sea.
inline bool FallbackTeleport(bool alive, bool aboard, float fromX, float toX)
{
    return alive && (aboard || fromX > AtSeaX) && toX <= AtSeaX;
}

// Which round's receipt a fallback counts for (N7): the open round's only while the battleground is live (its status
// read at the teleport, not the observer's sampled flag), the observer has opened that round and its attackers are
// known. Anything else (a warmup, the tick that ends a round and resets the match, a round's first tick before its
// first sample) waits for the next round whose attackers become known.
enum class Credit : std::uint8_t { Open, Next };
inline Credit TeleportCredit(bool live, bool inRound, bool attackersKnown)
{
    return live && inRound && attackersKnown ? Credit::Open : Credit::Next;
}

// The waiting fallbacks (by fixture: the side it played, NoSide for none) folded into a round once its attackers are
// known (Codex P2: warmup included): the attackers' own, each fixture once a round. The wait is cleared either way, so
// the reset that ends a round never reaches the next one's defenders. Returns how many it added.
inline std::uint32_t FoldPending(std::vector<std::uint8_t>& pending, std::vector<bool>& teleported,
                                 std::uint8_t attackers)
{
    std::uint32_t added = 0;
    for (std::size_t i = 0; i < pending.size() && i < teleported.size(); ++i)
        if (attackers != NoSide && pending[i] == attackers && !teleported[i])
        {
            teleported[i] = true;
            ++added;
        }
    std::fill(pending.begin(), pending.end(), NoSide);
    return added;
}

// Dojomaster at the led case's start (N9): the checkpoint keeps the characters database as prepared, so a party that a
// killed case left him in comes back with every restore. He leaves it, as his level, health and deserter are reset; a
// battleground's or battlefield's group, a battleground or its queue is still unclean.
enum class HumanStart : std::uint8_t { Clean, LeaveParty, Unclean };
inline HumanStart CheckHuman(bool grouped, bool battlegroundGroup, bool inBattleground, bool queued)
{
    if (inBattleground || queued || (grouped && battlegroundGroup))
        return HumanStart::Unclean;
    return grouped ? HumanStart::LeaveParty : HumanStart::Clean;
}
}
