// Patch 0078: wait for attack holds a damage dealer once per fight. The policy is game-free: include it as the applied
// module ships it. CMakeLists.txt checks that ShouldWait and the engine changes call it.
#include "RaidBrainPolicy.h"

#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <string>

namespace
{
void check(bool pass, std::string const& what)
{
    if (!pass)
        throw std::runtime_error("raid brain retarget regression: " + what);
}

constexpr std::uint32_t WAIT = 4;  // RaidHabits' wait for attack time in his raids

// The time the bot first acts after `now`, scanning in 10 ms steps as a bot's ticks would.
std::uint32_t FirstFree(RaidBrain::FightClock& clock, std::uint32_t now)
{
    std::uint32_t t = now;
    while (RaidBrain::Holding(clock, t, WAIT))
        t += 10;
    return t - now;
}
}  // namespace

int main()
{
    using namespace RaidBrain;

    // The opening hold keeps stock's length: the whole wait time less this bot's offset within the last second.
    {
        FightClock clock;
        EnterCombat(clock, 10000, 0, 600);
        check(Holding(clock, 13999, WAIT), "no offset holds the whole wait time");
        check(!Holding(clock, 14000, WAIT), "no offset ends the hold at the wait time");
        FightClock late;
        EnterCombat(late, 10000, 999, 600);
        check(Holding(late, 13000, WAIT), "the largest offset still holds through the first wait time less a second");
        check(!Holding(late, 13001, WAIT), "the largest offset ends the hold a second early, as stock could");
        FightClock clamped;
        EnterCombat(clamped, 10000, 5000, 600);
        check(clamped.holdOffsetMs == HOLD_SPREAD_MS - 1, "an offset beyond the spread is clamped");
        check(!Holding(clamped, 10000, 0), "a wait time of 0 holds nothing");
    }

    // The ICC log: after a kill with another target engaged, damage dealers took 4.3 s (p10 3.4 s) because the hold
    // started again. Now the next entry continues the fight: only the bot's reaction holds it.
    {
        FightClock clock;
        EnterCombat(clock, 10000, 300, 600);
        check(!Holding(clock, 18000, WAIT), "the opening hold is long over 8 s into the fight");
        LeaveCombat(clock, 18000, true);
        check(clock.startMs == 10000 && clock.leftMs == 18000, "a kill with attackers left keeps the fight");
        EnterCombat(clock, 18150, 300, 600);
        check(clock.startMs == 10000 && clock.leftMs == 0, "re-entering continues the same fight");
        check(Holding(clock, 18749, WAIT), "the bot is held for its reaction");
        check(!Holding(clock, 18750, WAIT), "the reaction ends after 600 ms");
        check(FirstFree(clock, 18150) == 600, "the retarget takes the reaction, never the 4 s hold");
    }

    // Each kill draws its own reaction; a reaction of 0 holds nothing.
    {
        FightClock clock;
        EnterCombat(clock, 10000, 0, 0);
        LeaveCombat(clock, 20000, true);
        EnterCombat(clock, 20100, 0, 0);
        check(!Holding(clock, 20100, WAIT), "a reaction of 0 takes the next target at once");
        LeaveCombat(clock, 30000, true);
        EnterCombat(clock, 30100, 0, 450);
        check(FirstFree(clock, 30100) == 450, "the next kill holds for its own reaction");
        check(!Holding(clock, 30100, 0), "a wait time of 0 holds no reaction either");
    }

    // No attackers left when the bot drops its target: the fight is over, and the next pull holds again in full.
    {
        FightClock clock;
        EnterCombat(clock, 10000, 0, 600);
        LeaveCombat(clock, 18000, false);
        check(!clock.startMs && !clock.leftMs && !clock.retargetUntilMs, "the last kill ends the fight");
        EnterCombat(clock, 19000, 0, 600);
        check(clock.startMs == 19000, "the next pull is a new fight");
        check(Holding(clock, 22999, WAIT) && !Holding(clock, 23000, WAIT), "a new fight holds the whole wait time");
    }

    // Out of the combat engine longer than FIGHT_GAP_MS, the next entry is a new fight even if the group fought on.
    {
        FightClock clock;
        EnterCombat(clock, 10000, 0, 600);
        LeaveCombat(clock, 18000, true);
        EnterCombat(clock, 18000 + FIGHT_GAP_MS, 0, 600);
        check(clock.startMs == 10000, "exactly the gap still continues the fight");
        LeaveCombat(clock, 30000, true);
        EnterCombat(clock, 30001 + FIGHT_GAP_MS, 0, 600);
        check(clock.startMs == 30001 + FIGHT_GAP_MS, "past the gap a new fight starts");
        check(Holding(clock, 30001 + FIGHT_GAP_MS + 3999, WAIT), "and holds in full again");
    }

    // A kill inside the opening hold keeps the opening hold: the reaction never shortens it.
    {
        FightClock clock;
        EnterCombat(clock, 10000, 0, 300);
        LeaveCombat(clock, 11000, true);
        EnterCombat(clock, 11100, 0, 300);
        check(Holding(clock, 12000, WAIT), "the opening hold still runs after the reaction");
        check(!Holding(clock, 14000, WAIT), "and ends at its own time");
    }

    // A clock that never started (the switch turned on mid-fight) starts with the whole wait time, as stock does.
    {
        FightClock clock;
        check(Holding(clock, 50000, WAIT), "a lazy start holds");
        check(clock.startMs == 50000 && Holding(clock, 53999, WAIT) && !Holding(clock, 54000, WAIT),
              "a lazy start holds the whole wait time");
    }

    // getMSTime() wraps after 49.7 days; 0 never stands for a time.
    {
        FightClock clock;
        std::uint32_t const start = 0xFFFFF000u;
        EnterCombat(clock, start, 0, 600);
        check(Holding(clock, start + 3999, WAIT) && !Holding(clock, start + 4000, WAIT), "the hold survives the wrap");
        LeaveCombat(clock, start + 5000, true);
        EnterCombat(clock, start + 5100, 0, 600);
        check(clock.startMs == start, "a fight across the wrap continues");
        check(Holding(clock, start + 5699, WAIT) && !Holding(clock, start + 5700, WAIT), "the reaction survives the wrap");
        FightClock zero;
        EnterCombat(zero, 0, 0, 0);
        check(zero.startMs == 1, "a fight starting at 0 ms is stamped 1");
        LeaveCombat(zero, 0, true);
        check(zero.leftMs == 1, "leaving at 0 ms is stamped 1");
    }

    // Stock released every bot that started in the same wall-clock second on that second's next tick (the 36 bursts
    // of cooldowns within 50 ms, most at pull + 4 s). Offsets drawn over the second spread the releases.
    {
        std::uint32_t releases[10];
        for (std::uint32_t i = 0; i < 10; ++i)
        {
            FightClock clock;
            EnterCombat(clock, 10000, i * 100, 600);
            releases[i] = FirstFree(clock, 10000);
        }
        for (std::uint32_t i = 1; i < 10; ++i)
            check(releases[i - 1] - releases[i] == 100, "bots with different offsets are released apart");
    }

    std::cout << "raid brain retarget regressions passed\n";
}
