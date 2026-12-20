// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyCppAppear.h"
#include "TestHarness.h"

#include <initializer_list>

using namespace Leeroy::Cpp;

namespace
{
unsigned Appearances(std::initializer_list<AiHook> hooks, bool summon)
{
    unsigned count = 0;
    for (AiHook hook : hooks)
        count += AppearsAt(hook, summon) ? 1 : 0;
    return count;
}
}

// The hooks our core calls in each of a creature's lives (Creature::AddToWorld, Creature::Update, Creature::Respawn).
// CPP's JustAppeared() comes once in each.
LEEROY_TEST(CppAppear_OncePerLife)
{
    // A spawn entering the world: InitializeAI(), then JustRespawned() on its first update.
    CHECK_EQ(Appearances({ AiHook::InitializeAI, AiHook::JustRespawned }, false), 1u);
    // The same spawn after a respawn.
    CHECK_EQ(Appearances({ AiHook::JustRespawned }, false), 1u);
    // A respawn that rolls another entry builds a new AI first.
    CHECK_EQ(Appearances({ AiHook::InitializeAI, AiHook::JustRespawned }, false), 1u);
    // A temporary summon: InitializeAI() only; its first update skips JustRespawned().
    CHECK_EQ(Appearances({ AiHook::InitializeAI }, true), 1u);
}
