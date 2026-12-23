// Patch 0097: TjsWashAwayUp comes from the applied module. R4 keys on the Wash Away aura 106331 on Mari: a self-aura
// with a periodic trigger, not a channel, so a channel check would never fire (I2). Mari is a game boundary.
#include <cstdint>
#include <iostream>
#include <stdexcept>

#include "TJSRules.h"

using uint32 = std::uint32_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "tjs wash away regression: " << what << "\n";
    throw std::runtime_error(what);
}
}  // namespace

struct Creature
{
    bool alive = true;
    uint32 aura = 0;
    bool channelling = false;  // what a channel check would read; the rule never does
    bool IsAlive() const { return alive; }
    bool HasAura(uint32 spell) const { return aura && aura == spell; }
};

#include "TjsWashAwayUp.inc"

int main()
{
    Creature mari;
    check(!TjsWashAwayUp(&mari), "R4: no aura on Mari: no Wash Away");
    mari.aura = SPELL_WASH_AWAY;
    check(TjsWashAwayUp(&mari), "R4: aura 106331 on Mari: Wash Away");
    mari.aura = 0;
    mari.channelling = true;
    check(!TjsWashAwayUp(&mari), "R4: channelling without the aura is no Wash Away");
    mari.aura = 106329;
    check(!TjsWashAwayUp(&mari), "R4: 5.4.8's 106329, which our Mari never casts, is no Wash Away");
    mari.aura = SPELL_WASH_AWAY;
    mari.alive = false;
    check(!TjsWashAwayUp(&mari), "R4: a dead Mari washes nothing away");
    check(!TjsWashAwayUp(nullptr), "R4: no Mari, no Wash Away");

    std::cout << "tjs wash away: ok\n";
    return 0;
}
