// Patch 0098: the healer's guard on Rom'ogg's chain remembers, healer by healer, whether it has broken off to heal, so it
// goes back to the chain only once everyone living is at 70% or more. From the applied module's BRCRules.h.
#include <cstdint>
#include <iostream>
#include <stdexcept>

#include "BRCRules.h"

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "brc healer guard regression: " << what << "\n";
    throw std::runtime_error(what);
}
}  // namespace

int main()
{
    BrcRules::HealerGuard guard;
    std::uint64_t const priest = 1;
    std::uint64_t const shaman = 2;

    check(!guard.Heals(priest, 60, 100), "a healer starts on the chain between the thresholds");
    check(guard.Heals(priest, 49, 100), "anyone below 50%: it breaks off to heal");
    check(guard.Heals(priest, 60, 100), "and it remembers: at 60% it keeps healing");
    check(!guard.Heals(shaman, 60, 100), "another healer has its own memory");
    check(!guard.Heals(priest, 70, 75), "everyone at 70% or more: back to the chain");
    check(!guard.Heals(priest, 60, 100), "and it remembers that too: at 60% it stays on the chain");
    check(guard.Heals(priest, 100, 59), "the tank below 60%: it breaks off");
    guard.Forget(priest);
    check(!guard.Heals(priest, 60, 100), "forgotten once the chain is gone: the next chain starts on it");
    check(&BrcRules::HealerGuards() == &BrcRules::HealerGuards(), "one guard for the whole module");

    std::cout << "brc healer guard: ok\n";
    return 0;
}
