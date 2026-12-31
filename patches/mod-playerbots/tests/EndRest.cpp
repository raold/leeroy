// Patch 0119: a strategy can end a bot's rest. PlayerbotAI::EndRestEarly comes from the applied module; the bot, the
// wait and the engines are game boundaries.
#include <cstdint>
#include <iostream>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>

using uint32 = std::uint32_t;

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "end rest regression: " << what << "\n";
    throw std::runtime_error(what);
}
}  // namespace

struct Strategy
{
    bool ends = false;
    int asked = 0;
    bool EndsRest()
    {
        ++asked;
        return ends;
    }
};
struct Engine
{
    bool may = true;
    std::map<std::string, Strategy> strategies;
    bool MayEndRest() const { return may; }
    std::vector<std::string> GetStrategies() const
    {
        std::vector<std::string> names{"gone"};
        for (auto const& pair : strategies)
            names.push_back(pair.first);
        return names;
    }
    Strategy* GetStrategy(std::string const& name)
    {
        auto const found = strategies.find(name);
        return found == strategies.end() ? nullptr : &found->second;
    }
};
struct Player
{
    bool sits = true;
    bool inCombat = false;
    bool IsSitState() const { return sits; }
    bool IsInCombat() const { return inCombat; }
};
enum BotState
{
    BOT_STATE_COMBAT = 0,
    BOT_STATE_NON_COMBAT = 1,
    BOT_STATE_MAX = 2
};

class PlayerbotAI
{
public:
    Player* bot = nullptr;
    Engine* engines[BOT_STATE_MAX] = {};
    uint32 wait = 0;
    bool CanUpdateAI() const { return wait == 0; }
    void ResetActionDuration() { wait = 0; }
    void EndRestEarly();
};

#include "EndRestEarly.inc"

int main()
{
    Player bot;
    Engine combat;
    Engine rest;
    PlayerbotAI ai;
    ai.bot = &bot;
    ai.engines[BOT_STATE_COMBAT] = &combat;
    ai.engines[BOT_STATE_NON_COMBAT] = &rest;
    Strategy& food = rest.strategies["food"];
    Strategy& tott = rest.strategies["tott"];
    combat.strategies["tott"].ends = true;
    // The wait left after one update of a bot 20 s into its drink.
    auto const left = [&ai]
    {
        ai.wait = 20000;
        ai.EndRestEarly();
        return ai.wait;
    };

    check(left() == 20000 && food.asked == 1 && tott.asked == 1, "a bot whose strategies end nothing drinks on");
    tott.ends = true;
    check(left() == 0, "one strategy is enough: the wait is over");
    check(combat.strategies["tott"].asked == 0, "only the non-combat strategies are asked");
    tott.asked = 0;
    bot.sits = false;
    check(left() == 20000, "a standing bot's wait is no rest");
    bot.sits = true;
    bot.inCombat = true;
    check(left() == 20000, "nor is one in combat");
    bot.inCombat = false;
    rest.may = false;
    check(left() == 20000 && tott.asked == 0, "without the flag no strategy is asked");
    rest.may = true;
    ai.wait = 0;
    ai.EndRestEarly();
    check(tott.asked == 0, "nor when there is no wait to end");
    ai.engines[BOT_STATE_NON_COMBAT] = nullptr;
    check(left() == 20000, "and a bot without that engine is left alone");

    std::cout << "end rest: ok\n";
    return 0;
}
