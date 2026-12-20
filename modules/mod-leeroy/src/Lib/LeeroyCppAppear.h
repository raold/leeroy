// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_CPP_APPEAR_H
#define MOD_LEEROY_CPP_APPEAR_H

namespace Leeroy::Cpp
{
// The AI hooks our core calls as a creature comes into the world.
enum class AiHook
{
    InitializeAI,
    JustRespawned
};

// Where CPP's JustAppeared() belongs, which comes once in each life. Our core calls InitializeAI() as a creature
// enters the world, and JustRespawned() on its first update and after each respawn, except for temporary summons.
constexpr bool AppearsAt(AiHook hook, bool summon)
{
    return hook == (summon ? AiHook::InitializeAI : AiHook::JustRespawned);
}
}

#endif
