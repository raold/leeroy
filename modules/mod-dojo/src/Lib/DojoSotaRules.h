// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.
#pragma once

// Pure rules of the SotA receipts (DojoSota.cpp): which teleports count as a landing's fallback, which round they count
// for, and whether Dojomaster starts the led case clean. No game types, so the dojo tests pin them.

#include <cstddef>
#include <cstdint>
#include <vector>

namespace Dojo::SotaRules
{
// The sea starts east of this line.
inline constexpr float AtSeaX = 1700.f;
// A fixture's battleground side, as the core's TeamId numbers it.
inline constexpr std::uint8_t Alliance = 0, Horde = 1, NoSide = 2;

// RED STUB (today's behaviour): only a living fixture taken from the sea to the shore counts.
inline bool FallbackTeleport(bool alive, bool /*aboard*/, float fromX, float toX)
{
    return alive && fromX > AtSeaX && toX <= AtSeaX;
}

enum class Credit : std::uint8_t { Open, Next };
// RED STUB (today's behaviour): the sampled flag alone decides.
inline Credit TeleportCredit(bool /*live*/, bool inRound, bool attackersKnown)
{
    return inRound && attackersKnown ? Credit::Open : Credit::Next;
}

// RED STUB (today's behaviour): nothing outside a live round is ever counted.
inline std::uint32_t FoldPending(std::vector<std::uint8_t>& pending, std::vector<bool>& /*teleported*/,
                                 std::uint8_t /*attackers*/)
{
    pending.assign(pending.size(), NoSide);
    return 0;
}

enum class HumanStart : std::uint8_t { Clean, LeaveParty, Unclean };
// RED STUB (today's behaviour): any group is unclean.
inline HumanStart CheckHuman(bool grouped, bool /*battlegroundGroup*/, bool inBattleground, bool queued)
{
    return grouped || inBattleground || queued ? HumanStart::Unclean : HumanStart::Clean;
}
}
