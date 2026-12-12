// The Lich King policy is game-free: include it as the applied module ships it.
#include "LichKingMechanicsPolicy.h"

#include <iostream>
#include <stdexcept>
#include <string>

void check(bool pass, char const* what)
{
    if (!pass)
        throw std::runtime_error(std::string("lich king spirit regression: ") + what);
}

int main()
{
    using LichKingMechanics::SpiritThreatens;
    // A Vile Spirit spawns passive 13 yd above the Lich King, drifts, and is armed 15 s later (55 s after a Harvest
    // Soul): the script turns it aggressive and starts its move and damage searches. Before that it cannot burst.
    check(!SpiritThreatens(false, 0.0f), "a passive spirit at the bot's height is no hazard");
    check(!SpiritThreatens(false, 13.0f), "a passive spirit at its spawn height is no hazard");
    check(SpiritThreatens(true, 0.0f), "an armed spirit at the bot's height is a hazard");
    check(SpiritThreatens(true, 7.5f), "an armed spirit coming down is a hazard once within 8 yd");
    check(SpiritThreatens(true, -7.5f), "an armed spirit below the bot counts the same");
    check(!SpiritThreatens(true, 8.0f), "an armed spirit 8 yd up or more is still out of reach");
    check(!SpiritThreatens(true, 13.0f), "an armed spirit at its spawn height is still out of reach");
    std::cout << "lich king spirit policy regressions passed\n";
}
