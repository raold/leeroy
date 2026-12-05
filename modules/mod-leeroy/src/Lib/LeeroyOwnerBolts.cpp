// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyOwnerBolts.h"

#include <algorithm>
#include <cstddef>

namespace Leeroy::Guild
{
bool IsInstantBolt(std::uint32_t spell)
{
    return std::find(kInstantBoltSpells.begin(), kInstantBoltSpells.end(), spell) != kInstantBoltSpells.end();
}

bool InstantBoltsReach(std::uint32_t family, SpellFamilyFlags const& flags)
{
    if (family != kSpellFamilyMage)
        return false;
    for (std::size_t i = 0; i < flags.size(); ++i)
        if (flags[i] & kInstantBoltsMask[i])
            return true;
    return false;
}

std::string_view InstantBoltsCarrierProblem(CarrierFacts const& facts)
{
    if (!facts.found) return "no_carrier";
    if (!facts.passive) return "not_passive";
    if (!facts.permanent) return "not_permanent";
    if (facts.family != kSpellFamilyMage) return "not_mage";
    if (facts.effects != 1 || facts.effect != kEffectApplyAura || facts.aura != kAuraAddPctModifier
        || facts.target != kTargetUnitCaster)
        return "not_one_modifier";
    if (facts.procFlags || facts.charges) return "procs";
    return {};
}

bool IsOwnerCharacter(bool player, std::uint64_t counter, std::uint32_t humanGuid)
{
    return player && humanGuid && counter == humanGuid;
}

InstantBoltsPlan InstantBoltsNext(bool on, OwnerAuraState const& state, bool connected, bool mage, bool has)
{
    InstantBoltsPlan plan;
    plan.settled = state.online || !connected;
    if (!state.online)
    {
        plan.reason = OwnerAuraBlock(state);
        return plan;
    }
    if (has)
    {
        if (!on || !mage)
        {
            plan.step = InstantBoltsStep::Remove;
            plan.reason = !on ? "off" : "not_mage";
        }
        return plan;
    }
    if (!on || !mage)
        return plan;
    plan.reason = OwnerAuraBlock(state);
    if (plan.reason.empty())
        plan.step = InstantBoltsStep::Apply;
    return plan;
}

InstantBoltsStray InstantBoltsStrayStep(bool connected, bool inWorld, bool his, bool has)
{
    if (!connected || his)
        return InstantBoltsStray::Drop;
    if (!inWorld)
        return InstantBoltsStray::Wait;
    return has ? InstantBoltsStray::Remove : InstantBoltsStray::Drop;
}

OwnerAuraSpell ReserveInstantBoltsCarrier(std::uint32_t spell, OwnerAuraSpell found)
{
    return spell == kInstantBoltsCarrier ? OwnerAuraSpell::Reserved : found;
}
}
