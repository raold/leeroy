// Patch 0080: a group's major cooldowns go one member at a time. RaidBrainPolicy.h and RaidBrainClaims.cpp are compiled
// as the module ships them; BoostReady is cut from RaidBrain.cpp and run against fake game types.
#include "RaidBrainClaims.h"
#include "RaidBrainPolicy.h"

#include <algorithm>
#include <cstdint>
#include <iostream>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>

using uint32 = std::uint32_t;

namespace
{
void check(bool pass, std::string const& what)
{
    if (!pass)
        throw std::runtime_error("raid brain cooldown regression: " + what);
}
}  // namespace

// ---- Fake game boundary: only what BoostReady touches.
struct ObjectGuid
{
    std::uint64_t raw = 0;
    std::uint64_t GetRawValue() const { return raw; }
};

class Group
{
public:
    ObjectGuid guid;
    ObjectGuid GetGUID() const { return guid; }
};

class Player
{
public:
    Group* group = nullptr;
    Group* GetGroup() const { return group; }
};

class PlayerbotAI
{
public:
    Player* bot = nullptr;
    bool held = false;  // what WaitForAttackStrategy::ShouldWait answers
    RaidBrain::FightClock fightClock;
    RaidBrain::BoostClock boostClock;

    Player* GetBot() { return bot; }
};

struct WaitForAttackStrategy
{
    static bool ShouldWait(PlayerbotAI* botAI) { return botAI->held; }
};

uint32 fakeNow = 0;
uint32 getMSTime() { return fakeNow; }
std::mt19937 rng(20261212);
bool scripted = false;
uint32 scriptedDraw = 0;
uint32 urand(uint32 min, uint32 max)
{
    check(min == 0 && max == RaidBrain::BOOST_JITTER_MS, "the jitter is drawn over BOOST_JITTER_MS");
    if (scripted)
        return scriptedDraw;
    return std::uniform_int_distribution<uint32>(min, max)(rng);
}

namespace RaidBrain
{
#include "RaidBrainBoostReady.inc"
}  // namespace RaidBrain

namespace
{
// The share of uses with another bot's within `windowMs`, the log's synchrony measure.
double ShareWithin(std::vector<uint32> uses, uint32 windowMs)
{
    std::sort(uses.begin(), uses.end());
    std::size_t close = 0;
    for (std::size_t i = 0; i < uses.size(); ++i)
    {
        bool const before = i > 0 && uses[i] - uses[i - 1] <= windowMs;
        bool const after = i + 1 < uses.size() && uses[i + 1] - uses[i] <= windowMs;
        close += before || after;
    }
    return uses.empty() ? 0.0 : static_cast<double>(close) / uses.size();
}
}  // namespace

int main()
{
    using namespace RaidBrain;

    // ---- The channel: each member's first slot at least BOOST_GAP_MS after the previous one.
    {
        BoostChannel channel;
        check(TakeBoostSlot(channel, 1000, 900) == 1000, "the first member goes when it wants");
        check(TakeBoostSlot(channel, 1000, 900) == 1000 + BOOST_GAP_MS, "the next one waits the gap");
        check(TakeBoostSlot(channel, 1010, 950) == 1000 + 2 * BOOST_GAP_MS, "and the next after it");
        check(TakeBoostSlot(channel, 5000, 4900) == 5000, "a member wanting later than the gap goes when it wants");
        check(TakeBoostSlot(channel, 5000 + BOOST_GAP_MS, 5000) == 5000 + BOOST_GAP_MS, "exactly the gap is enough");
        BoostChannel stale;
        TakeBoostSlot(stale, 1000, 1000);
        check(TakeBoostSlot(stale, 900 + BOOST_CHANNEL_KEEP_MS, 1000 + BOOST_CHANNEL_KEEP_MS) ==
                  900 + BOOST_CHANNEL_KEEP_MS,
              "a channel unused for its keep time starts over");
        BoostChannel wrapped;
        check(TakeBoostSlot(wrapped, 0xFFFFFFF0u, 0xFFFFFF00u) == 0xFFFFFFF0u, "a slot just before the wrap");
        check(TakeBoostSlot(wrapped, 0xFFFFFFF0u, 0xFFFFFF00u) == 0xFFFFFFF0u + BOOST_GAP_MS,
              "the next slot is the gap after it, across the wrap");
    }

    // ---- The shared table keeps a channel per group.
    {
        check(ReserveBoost(1, 1000, 1000) == 1000, "group 1's first member");
        check(ReserveBoost(2, 1000, 1000) == 1000, "group 2 has its own channel");
        check(ReserveBoost(1, 1000, 1000) == 1000 + BOOST_GAP_MS, "group 1's second member waits the gap");
    }

    // ---- BoostReady, cut from the module.
    {
        Group raid;
        raid.guid.raw = 0x1F100000000077ull;
        Player solo;
        PlayerbotAI alone;
        alone.bot = &solo;
        fakeNow = 10000;
        check(BoostReady(&alone), "a bot outside a group is never held");

        Player body;
        body.group = &raid;
        PlayerbotAI bot;
        bot.bot = &body;
        scripted = true;
        scriptedDraw = 250;
        bot.held = true;
        check(!BoostReady(&bot) && !bot.boostClock.seenMs, "wait for attack holds the episode back");
        bot.held = false;
        fakeNow = 14000;
        check(!BoostReady(&bot), "the episode begins when the hold lets the bot go");
        check(bot.boostClock.readyMs == 14250, "its slot is its jitter later");
        fakeNow = 14249;
        check(!BoostReady(&bot), "it waits for its slot");
        fakeNow = 14250;
        check(BoostReady(&bot), "and boosts in it");
        fakeNow = 14250 + BOOST_EPISODE_GAP_MS;
        check(BoostReady(&bot), "while it keeps wanting boosts they are never held again");
        bot.held = true;  // a kill: wait for attack holds the bot for its reaction
        bot.fightClock.retargetUntilMs = fakeNow + 600;
        fakeNow += 300;
        check(!BoostReady(&bot) && bot.boostClock.seenMs, "a reaction to a kill holds the boost but keeps the episode");
        bot.held = false;
        fakeNow += 300;
        check(BoostReady(&bot), "after the reaction the boost goes at once");
        bot.held = true;  // the opening hold of a new fight
        bot.fightClock.retargetUntilMs = 0;
        check(!BoostReady(&bot) && !bot.boostClock.seenMs, "an opening hold ends the episode");
        bot.held = false;
        check(!BoostReady(&bot), "the new fight's episode waits for a new slot");
        fakeNow += 3 * BOOST_EPISODE_GAP_MS;
        check(!BoostReady(&bot) && bot.boostClock.readyMs == fakeNow + 250, "a want after a long pause is a new episode");
        scripted = false;
    }

    // ---- A pull: 20 damage dealers released by wait for attack over one second (patch 0078 spreads the release).
    // Stock gave every bot the same tick; now the group's first boosts are BOOST_GAP_MS apart at least.
    {
        Group raid;
        raid.guid.raw = 0x1F100000000099ull;
        std::vector<Player> bodies(20);
        std::vector<PlayerbotAI> bots(20);
        std::vector<uint32> release(20);
        for (std::size_t i = 0; i < bots.size(); ++i)
        {
            bodies[i].group = &raid;
            bots[i].bot = &bodies[i];
            release[i] = 100000 + std::uniform_int_distribution<uint32>(0, 999)(rng);
        }

        std::vector<uint32> firstBoost(20, 0);
        for (uint32 t = 99000; t < 106000; t += 10)
        {
            fakeNow = t;
            for (std::size_t i = 0; i < bots.size(); ++i)
            {
                bots[i].held = t < release[i];
                if (!firstBoost[i] && BoostReady(&bots[i]))
                    firstBoost[i] = t;
            }
        }

        uint32 last = 0;
        for (uint32 used : firstBoost)
        {
            check(used != 0, "every bot boosts: nothing is skipped");
            last = std::max(last, used);
        }
        check(ShareWithin(firstBoost, 50) == 0.0, "no first boost within 50 ms of another bot's");
        check(last - *std::min_element(release.begin(), release.end()) <= 20 * BOOST_GAP_MS + BOOST_JITTER_MS + 1000,
              "the last bot boosts within a few seconds of the first release");
        std::vector<uint32> stock(20, 104000);
        check(ShareWithin(stock, 50) == 1.0, "stock: every bot in the same tick");
    }

    std::cout << "raid brain cooldown regressions passed\n";
}
