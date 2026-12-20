// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyCppInterrupt.h"
#include "TestHarness.h"

using namespace Leeroy::Cpp;

// CPP's MakeInterruptable() toggles a script immunity (spell id 0). A template's interrupt immunity
// (CreatureImmunitiesId) is also read straight from the template, so no script can lift it: making such a creature
// interruptible is reported, never silently ignored.
LEEROY_TEST(CppInterrupt_ATemplateImmunityIsReportedNotIgnored)
{
    CHECK(InterruptToggle(false, false) == InterruptStep::Apply);
    CHECK(InterruptToggle(false, true) == InterruptStep::Apply);
    CHECK(InterruptToggle(true, false) == InterruptStep::Lift);
    CHECK(InterruptToggle(true, true) == InterruptStep::TemplateBlocks);
}
