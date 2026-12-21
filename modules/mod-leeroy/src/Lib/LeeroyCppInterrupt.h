// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#ifndef MOD_LEEROY_CPP_INTERRUPT_H
#define MOD_LEEROY_CPP_INTERRUPT_H

namespace Leeroy::Cpp
{
// What CPP's MakeInterruptable() can do on our core. It toggles a script immunity (spell id 0); a template's
// interrupt immunity (CreatureImmunitiesId, stored under spell id UINT32_MAX) is also read straight from the template
// by Creature::IsImmunedToSpell, so no script can lift it.
enum class InterruptStep
{
    Apply,
    Lift,
    TemplateBlocks
};

constexpr InterruptStep InterruptToggle(bool interruptible, bool templateImmune)
{
    if (!interruptible)
        return InterruptStep::Apply;
    return templateImmune ? InterruptStep::TemplateBlocks : InterruptStep::Lift;
}
}

#endif
