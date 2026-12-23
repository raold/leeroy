// Dojo patches 0005 and 0006: a training observer hears each change of a bot's Corla beam, Karsh tank, Rom'ogg chain
// or Skullcracker plan, compiled from the applied module's BRCPlanHook.h.
#include <atomic>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <thread>
#include <vector>

#include "BRCPlanHook.h"

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "brc plan hook regression: " << what << "\n";
    throw std::runtime_error(what);
}

using BrcPlanHook::Kind;
using BrcRules::MovePlan;

struct Heard
{
    uint64_t bot;
    Kind kind;
    MovePlan from;
    MovePlan to;
};

std::vector<Heard> heard;
void Listen(uint64_t bot, Kind kind, MovePlan from, MovePlan to) { heard.push_back({ bot, kind, from, to }); }

bool Is(Heard const& h, uint64_t bot, Kind kind, MovePlan from, MovePlan to)
{
    return h.bot == bot && h.kind == kind && h.from == from && h.to == to;
}

std::atomic<int> changes{ 0 };
void Count(uint64_t, Kind, MovePlan, MovePlan) { ++changes; }
}  // namespace

int main()
{
    BrcPlanHook::Tracker plans;

    // Inert until an observer is set: a change with nobody listening calls nothing.
    plans.Note(1, Kind::Beam, MovePlan::Go);
    plans.Note(1, Kind::Beam, MovePlan::Stuck);
    plans.Note(1, Kind::Beam, MovePlan::Go);
    plans.SetObserver(&Listen);
    plans.Note(1, Kind::Beam, MovePlan::Stuck);
    check(heard.empty(), "a bot's first plan under an observer is no change, whatever came before it");
    plans.Note(1, Kind::Beam, MovePlan::Stuck);
    check(heard.empty(), "the same plan again is no change");
    plans.Note(1, Kind::Beam, MovePlan::Go);
    check(heard.size() == 1 && Is(heard[0], 1, Kind::Beam, MovePlan::Stuck, MovePlan::Go),
          "a change is heard once, with the plan before and after");

    // Each bot and each plan has its own last value.
    plans.Note(2, Kind::Beam, MovePlan::Stuck);
    plans.Note(1, Kind::Karsh, MovePlan::Stuck);
    check(heard.size() == 1, "another bot's first beam plan and the bot's first Karsh plan are no change");
    plans.Note(1, Kind::Karsh, MovePlan::Go);
    plans.Note(2, Kind::Beam, MovePlan::Go);
    check(heard.size() == 3 && Is(heard[1], 1, Kind::Karsh, MovePlan::Stuck, MovePlan::Go) &&
              Is(heard[2], 2, Kind::Beam, MovePlan::Stuck, MovePlan::Go),
          "changes are heard per bot and per plan");

    // Stay is a plan too: the observer picks which changes it counts.
    plans.Note(1, Kind::Beam, MovePlan::Stay);
    check(heard.size() == 4 && Is(heard[3], 1, Kind::Beam, MovePlan::Go, MovePlan::Stay), "a change to Stay is heard");

    // A new run forgets every plan.
    plans.Clear();
    plans.Note(1, Kind::Beam, MovePlan::Go);
    plans.Note(1, Kind::Karsh, MovePlan::Stuck);
    check(heard.size() == 4, "after Clear each plan starts over");

    // Without an observer nothing is heard, and a new observer starts from no plans: the bot's beam plan was Go.
    plans.SetObserver(nullptr);
    plans.Note(1, Kind::Beam, MovePlan::Stuck);
    plans.Note(1, Kind::Beam, MovePlan::Go);
    check(heard.size() == 4, "no observer hears nothing");
    plans.SetObserver(&Listen);
    plans.Note(1, Kind::Beam, MovePlan::Stuck);
    check(heard.size() == 4, "a new observer starts from no plans");

    // Bots on different map threads: every change is heard exactly once.
    plans.SetObserver(&Count);
    std::vector<std::thread> threads;
    for (uint64_t bot = 10; bot < 14; ++bot)
        threads.emplace_back([&plans, bot] {
            for (int i = 0; i < 1000; ++i)
                plans.Note(bot, i % 3 == 0 ? Kind::Karsh : Kind::Beam, i % 2 ? MovePlan::Go : MovePlan::Stuck);
        });
    for (std::thread& t : threads)
        t.join();
    // Per bot, Karsh is noted at every third i and the beam at the rest; the changes each makes are counted here.
    int expected = 0;
    for (int kind = 0; kind < 2; ++kind)
    {
        int last = -1;
        for (int i = 0; i < 1000; ++i)
        {
            if ((i % 3 == 0) != (kind == 0))
                continue;
            int const plan = i % 2;
            expected += last >= 0 && plan != last;
            last = plan;
        }
    }
    check(changes.load() == 4 * expected, "concurrent notes from four bots are each heard once per change");

    // 0006: Rom'ogg's chain and Skullcracker plans are kinds of their own.
    {
        heard.clear();
        BrcPlanHook::Tracker romogg;
        romogg.SetObserver(&Listen);
        romogg.Note(1, Kind::Chain, MovePlan::Stay);
        romogg.Note(1, Kind::Skull, MovePlan::Stay);
        romogg.Note(1, Kind::Beam, MovePlan::Go);
        check(heard.size() == 2 && Is(heard[0], 1, Kind::Chain, MovePlan::Stay, MovePlan::Stay) &&
                  Is(heard[1], 1, Kind::Skull, MovePlan::Stay, MovePlan::Stay),
              "a bot's first chain and Skullcracker plans are heard, from and to the same; its first beam plan is not");
        romogg.Note(1, Kind::Chain, MovePlan::Stay);
        romogg.Note(1, Kind::Chain, MovePlan::Go);
        romogg.Note(1, Kind::Skull, MovePlan::Stuck);
        check(heard.size() == 4 && Is(heard[2], 1, Kind::Chain, MovePlan::Stay, MovePlan::Go) &&
                  Is(heard[3], 1, Kind::Skull, MovePlan::Stay, MovePlan::Stuck),
              "chain and Skullcracker plans are heard apart from each other and from the beam, once a change");
        romogg.Clear();
        romogg.Note(1, Kind::Skull, MovePlan::Go);
        romogg.Note(1, Kind::Karsh, MovePlan::Stuck);
        check(heard.size() == 5 && Is(heard[4], 1, Kind::Skull, MovePlan::Go, MovePlan::Go),
              "after a clear a bot's first Skullcracker plan is heard again, its first Karsh plan still not");
    }

    check(&BrcPlanHook::Plans() == &BrcPlanHook::Plans(), "the module has one tracker");
    std::cout << "brc plan hook: ok\n";
    return 0;
}
