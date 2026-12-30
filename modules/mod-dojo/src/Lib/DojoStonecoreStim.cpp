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

constexpr Kind Kinds[] = { Kind::QuickKill, Kind::Wipe,        Kind::AzilWipe, Kind::AzilEvade,
                           Kind::Softlock,  Kind::RestartPrep, Kind::Restart,  Kind::Teleport };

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
        case Kind::AzilEvade: return "azil-evade";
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
    if (!moment.inBox)
        return "fixture_not_at_trigger";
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
    if (!moment.fixtureAlive)
        return {};
    if (moment.vanished)
        return "azil_evaded";
    if (!moment.alive)
        return {};
    if (!moment.engaged || !moment.inProgress)
        return "azil_start_lost";
    bool const tail = moment.passive && !moment.flying && !moment.shield && !moment.furyShield && !moment.casting;
    return tail ? "azil_reset_after_start" : std::string_view();
}

std::string_view TeleportFailure(bool fixtureInBox)
{
    return fixtureInBox ? "teleport_not_taken" : "fixture_not_at_trigger";
}

std::string_view Phase2Failure(Phase2Moment const& moment)
{
    bool const cause = moment.alive && moment.engaged && moment.inProgress && !moment.furyBegan;
    return cause ? "phase2_not_reached" : "azil_no_phase2";
}
}

namespace Dojo::StonecoreStim
{
std::vector<PlanStep> PlanOf(Start const& start)
{
    using Stonecore::Boss;
    std::vector<PlanStep> const toSlabhide = { { Step::CorborusIntro, Boss::Corborus },
                                               { Step::Clear, Boss::Corborus },
                                               { Step::SlabhideIntro, Boss::Slabhide } };
    std::vector<PlanStep> plan;
    auto const append = [&plan](std::vector<PlanStep> const& steps) {
        plan.insert(plan.end(), steps.begin(), steps.end());
    };
    // The way to a boss's fight: Corborus's intro for his, and his death and her intro after it for Slabhide's.
    auto const toFight = [&](Boss boss) {
        if (boss == Boss::Corborus)
            plan.push_back({ Step::CorborusIntro, Boss::Corborus });
        else if (boss == Boss::Slabhide)
            append(toSlabhide);
    };
    switch (start.kind)
    {
        case Kind::QuickKill:
            toFight(start.boss);
            plan.push_back({ Step::QuickKill, start.boss });
            break;
        case Kind::Wipe:
            toFight(start.boss);
            plan.push_back({ Step::Wipe, start.boss });
            break;
        case Kind::AzilWipe:
            plan.push_back({ Step::AzilWipe, Boss::Azil });
            break;
        case Kind::AzilEvade:
            plan.push_back({ Step::AzilEvade, Boss::Azil });
            break;
        case Kind::Softlock:
            plan.push_back({ Step::Box, Boss::Slabhide });
            append(toSlabhide);
            for (Boss boss : { Boss::Slabhide, Boss::Ozruk, Boss::Azil })
                plan.push_back({ Step::Clear, boss });
            break;
        case Kind::RestartPrep:
            toFight(start.point == Stonecore::Intro::Corborus ? Boss::Corborus : Boss::Slabhide);
            plan.push_back({ Step::Prep, Boss::Corborus });
            break;
        case Kind::Restart:
            plan.push_back({ Step::Read, Boss::Corborus });
            break;
        case Kind::Teleport:
            append(toSlabhide);
            plan.push_back({ Step::Clear, Boss::Slabhide });
            plan.push_back({ Step::Party, Boss::Slabhide });
            plan.push_back({ Step::Fire, Boss::Slabhide });
            break;
    }
    return plan;
}

std::string StepWord(PlanStep const& step)
{
    std::string const boss = Stonecore::BossName(step.boss);
    switch (step.step)
    {
        case Step::CorborusIntro: return "corborus-intro";
        case Step::SlabhideIntro: return "slabhide-intro";
        case Step::Clear: return "clear-" + boss;
        case Step::QuickKill: return "quickkill-" + boss;
        case Step::Wipe: return "wipe-" + boss;
        case Step::AzilWipe: return "azil-wipe";
        case Step::AzilEvade: return "azil-evade";
        case Step::Box: return "box";
        case Step::Prep: return "prep";
        case Step::Read: return "read";
        case Step::Party: return "party";
        case Step::Fire: return "fire";
    }
    return "unknown";
}

void SoftlockWatch::Sample(uint32_t progress, bool slabhideMoved, uint64_t nowMs)
{
    if (!_sent)
    {
        _progressMax = std::max(_progressMax, progress);
        _slabMovedBefore = _slabMovedBefore || slabhideMoved;
    }
    if (!_corborusMs && progress >= 1)
        _corborusMs = nowMs;
    if (!_slabhideMs && (slabhideMoved || progress >= 2))
        _slabhideMs = nowMs;
}

void SoftlockWatch::CorborusIntroSent(uint64_t)
{
    _sent = true;
}

bool SoftlockWatch::SlabMovedBefore() const
{
    return _slabMovedBefore;
}

uint32_t SoftlockWatch::ProgressMax() const
{
    return _progressMax;
}

bool SoftlockWatch::OrderOk() const
{
    return _corborusMs && _slabhideMs && *_corborusMs < *_slabhideMs;
}

Stonecore::RestartStim NotBack(Stonecore::Intro point, bool doorOpen)
{
    Stonecore::RestartStim restart;
    restart.point = point;
    restart.bossDist = NotBackYards;
    restart.doorOpen = doorOpen;
    return restart;
}

void FixtureWatch::Sample(uint32_t health, uint32_t maxHealth)
{
    if (_wiped)
        return;
    if (!_sampled)
    {
        _sampled = true;
        _maxHp = _minHp = maxHealth;
    }
    else
        _minHp = std::min(_minHp, health);
    if (health == 0)
    {
        _died = true;
        _minHp = 0;
    }
}

void FixtureWatch::Wiped() { _wiped = true; }

uint32_t FixtureWatch::MaxHp() const { return _maxHp; }

uint32_t FixtureWatch::MinHp() const { return _minHp; }

bool FixtureWatch::Died() const { return _died; }
}
