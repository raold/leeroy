// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoStonecoreStim.h"

#include "DojoDungeon.h"

#include <algorithm>
#include <iterator>
#include <vector>

namespace Dojo::StonecoreStim
{
namespace
{
using Dungeon::InstanceId;
using Dungeon::ValidToken;
using Dungeon::Words;

constexpr Kind Kinds[] = { Kind::QuickKill, Kind::Wipe,    Kind::AzilWipe, Kind::Softlock,
                           Kind::RestartPrep, Kind::Restart, Kind::Teleport };

Parsed Refuse(char const* why)
{
    Parsed parsed;
    parsed.refusal = why;
    return parsed;
}
}  // namespace

char const* KindName(Kind kind)
{
    switch (kind)
    {
        case Kind::QuickKill: return "quickkill";
        case Kind::Wipe: return "wipe";
        case Kind::AzilWipe: return "azil-wipe";
        case Kind::Softlock: return "softlock";
        case Kind::RestartPrep: return "restart-prep";
        case Kind::Restart: return "restart";
        case Kind::Teleport: return "teleport";
    }
    return "";
}

Parsed ParseStart(std::string_view args)
{
    std::vector<std::string_view> const words = Words(args);
    if (words.empty())
        return Refuse("unknown_stimulus");
    auto const kind = std::find_if(std::begin(Kinds), std::end(Kinds),
                                   [&](Kind k) { return words[0] == KindName(k); });
    if (kind == std::end(Kinds))
        return Refuse("unknown_stimulus");
    if (words.size() < 2 || !ValidToken(words[1]))
        return Refuse("invalid_token");
    bool const takesOne = *kind == Kind::QuickKill || *kind == Kind::Wipe || *kind == Kind::RestartPrep ||
                          *kind == Kind::Restart;
    if (words.size() != (takesOne ? 3u : 2u))
        return Refuse("invalid_arguments");

    Start start;
    start.kind = *kind;
    start.token = std::string(words[1]);
    switch (*kind)
    {
        case Kind::QuickKill:
        case Kind::Wipe:
        {
            std::optional<Stonecore::Boss> const boss = Stonecore::BossFromName(words[2]);
            bool const wipeable = boss == Stonecore::Boss::Corborus || boss == Stonecore::Boss::Slabhide;
            if (!boss || (*kind == Kind::Wipe && !wipeable))
                return Refuse("unknown_boss");
            start.boss = *boss;
            break;
        }
        case Kind::RestartPrep:
            if (words[2] == Stonecore::IntroName(Stonecore::Intro::Corborus))
                start.point = Stonecore::Intro::Corborus;
            else if (words[2] == Stonecore::IntroName(Stonecore::Intro::Slabhide))
                start.point = Stonecore::Intro::Slabhide;
            else
                return Refuse("unknown_point");
            break;
        case Kind::Restart:
        {
            std::optional<uint32_t> const instance = InstanceId(words[2]);
            if (!instance)
                return Refuse("invalid_instance");
            start.instance = *instance;
            break;
        }
        default:
            break;
    }
    Parsed parsed;
    parsed.start = start;
    return parsed;
}

uint32_t DeadlineMs(Kind kind)
{
    switch (kind)
    {
        case Kind::Softlock: return SoftlockMs;
        case Kind::AzilWipe: return AzilWipeMs;
        default: return TrialMs;
    }
}

void PhaseClock::Begin(uint64_t nowMs)
{
    _beganMs = nowMs;
    _nowMs = nowMs;
    _ticks = 0;
}

void PhaseClock::Tick(uint64_t nowMs)
{
    _nowMs = std::max(nowMs, _beganMs);
    ++_ticks;
}

uint64_t PhaseClock::Ms() const { return _nowMs - _beganMs; }

uint32_t PhaseClock::Ticks() const { return _ticks; }

bool PhaseClock::Settled() const { return Ms() >= SettleMs && _ticks >= SettleTicks; }

bool PhaseClock::GivenUp(uint64_t waitMs, uint32_t waitTicks) const
{
    return Ms() >= waitMs && _ticks >= std::max(waitTicks, SettleTicks);
}

std::string_view FixtureFailure(bool fixtureAlive) { return fixtureAlive ? std::string_view() : "fixture_died"; }

std::string_view IntroFailure(IntroMoment const& moment)
{
    bool const cause = moment.sent && moment.corborusPresent && moment.corborusAi && moment.progress == 0;
    return cause ? "corborus_intro_not_moved" : "intro_not_moved";
}

std::string_view LandingFailure(LandingMoment const& moment)
{
    bool const cause = moment.alive && moment.unselectable && moment.progress >= 2;
    return cause ? "slabhide_not_landed" : "slabhide_not_attackable";
}

std::string_view AzilStartFailure(AzilMoment const& moment)
{
    if (!moment.fixtureAlive || !moment.alive)
        return {};
    if (!moment.engaged || !moment.inProgress)
        return "azil_start_lost";
    bool const tail = moment.passive && !moment.flying && !moment.shield && !moment.furyShield && !moment.casting;
    return tail ? "azil_reset_after_start" : std::string_view();
}

std::string_view Phase2Failure(Phase2Moment const& moment)
{
    bool const cause = moment.alive && moment.engaged && moment.inProgress && !moment.furyBegan;
    return cause ? "phase2_not_reached" : "azil_no_phase2";
}
}

namespace Dojo::StonecoreStim
{
std::vector<PlanStep> PlanOf(Start const&) { return {}; }
std::string StepWord(PlanStep const&) { return {}; }
void SoftlockWatch::Sample(uint32_t, bool, uint64_t) { }
void SoftlockWatch::CorborusIntroSent(uint64_t) { }
bool SoftlockWatch::SlabMovedBefore() const { return false; }
uint32_t SoftlockWatch::ProgressMax() const { return 0; }
bool SoftlockWatch::OrderOk() const { return false; }
}
