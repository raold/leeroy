// Game-free. ThaddiusFightsStalagg comes from the applied module's Naxxramas boss helper.
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <string>

using int32 = std::int32_t;

void check(bool pass, char const* what)
{
    if (!pass)
        throw std::runtime_error(std::string("thaddius split regression: ") + what);
}
#include "ThaddiusFightsStalagg.inc"

int main()
{
    // The pet on a bot is that bot's pet: Magnetic Pull swaps the two tanks between the platforms, and each tank
    // keeps the pet it was given.
    check(!ThaddiusFightsStalagg(true, false, false, true, 3), "Feugen on the bot: Feugen, even for the assist tank");
    check(ThaddiusFightsStalagg(false, true, true, false, 0), "Stalagg on the bot: Stalagg, even for the main tank");
    // Otherwise the main tank takes Feugen and the first assist tank Stalagg.
    check(!ThaddiusFightsStalagg(false, false, true, false, 1), "main tank: Feugen");
    check(ThaddiusFightsStalagg(false, false, false, true, 0), "first assist tank: Stalagg");
    // Everyone else splits by raid slot, so each platform has its healers and damage.
    int stalagg = 0;
    for (int32 slot = 0; slot < 25; ++slot)
        stalagg += ThaddiusFightsStalagg(false, false, false, false, slot);
    check(stalagg == 12, "a 25-man raid splits 13 to Feugen, 12 to Stalagg");
    check(!ThaddiusFightsStalagg(false, false, false, false, 0), "slot 0: Feugen");
    check(ThaddiusFightsStalagg(false, false, false, false, 1), "slot 1: Stalagg");
    check(!ThaddiusFightsStalagg(false, false, false, false, -1), "outside a group: Feugen");
    std::cout << "thaddius split policy regressions passed\n";
}
