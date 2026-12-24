// This file is part of leeroy (mod-dojo), released under the GNU GPL v2. See LICENSE.

#include "DojoVortexPinnacleStim.h"

#include "DojoDungeon.h"

#include <algorithm>
#include <array>
#include <charconv>
#include <cmath>
#include <iterator>
#include <limits>
#include <system_error>
#include <utility>

namespace Dojo::VortexPinnacleStim
{
namespace
{
using VortexPinnacle::BossName;

constexpr Kind Kinds[] = { Kind::QuickKill, Kind::Wipe, Kind::RestartPrep, Kind::Restart, Kind::Box, Kind::Gale,
                           Kind::Followers };
constexpr std::array<uint32_t, 3> CatchBoxes = { 6477, 6652, 6663 };  // one under each island
constexpr uint32_t Upwind = 88282, Downwind = 88286;

Parsed Refuse(char const* why)
{
    Parsed parsed;
    parsed.refusal = why;
    return parsed;
}

bool Has(std::vector<uint32_t> const& values, uint32_t value)
{
    return std::find(values.begin(), values.end(), value) != values.end();
}

// The numbers between a word's commas, or none when one isn't a plain number.
std::optional<std::vector<uint32_t>> Numbers(std::string_view word)
{
    std::vector<uint32_t> numbers;
    char const* at = word.data();
    char const* const end = at + word.size();
    while (true)
    {
        uint32_t value = 0;
        auto const [next, error] = std::from_chars(at, end, value);
        if (error != std::errc() || next == at)
            return std::nullopt;
        numbers.push_back(value);
        if (next == end)
            return numbers;
        if (*next != ',')
            return std::nullopt;
        at = next + 1;
    }
}

float Cross(Spot const& a, Spot const& b, Spot const& point)
{
    return (b.x - a.x) * (point.y - a.y) - (b.y - a.y) * (point.x - a.x);
}

bool Inside(std::vector<Spot> const& hull, Spot const& point)
{
    for (std::size_t i = 0; i < hull.size(); ++i)
        if (Cross(hull[i], hull[(i + 1) % hull.size()], point) < 0.0f)
            return false;
    return hull.size() >= 3;
}

// How far it is from a point inside the hull to its edge, straight on in the direction (dx, dy) of length 1.
float WayOut(std::vector<Spot> const& hull, Spot const& from, float dx, float dy)
{
    float way = std::numeric_limits<float>::max();
    for (std::size_t i = 0; i < hull.size(); ++i)
    {
        Spot const& a = hull[i];
        Spot const& b = hull[(i + 1) % hull.size()];
        float const away = (b.y - a.y) * dx - (b.x - a.x) * dy;  // above 0 when the direction leaves by this edge
        if (away > 0.0f)
            way = std::min(way, Cross(a, b, from) / away);
    }
    return way;
}
}  // namespace

char const* KindName(Kind kind)
{
    switch (kind)
    {
        case Kind::QuickKill: return "quickkill";
        case Kind::Wipe: return "wipe";
        case Kind::RestartPrep: return "restart-prep";
        case Kind::Restart: return "restart";
        case Kind::Box: return "box";
        case Kind::Gale: return "gale";
        case Kind::Followers: return "followers";
    }
    return "";
}

std::string FormatCarry(Carry const& carry)
{
    std::string word = std::to_string(static_cast<uint32_t>(carry.point));
    for (uint32_t const count : { carry.alive, carry.lateDead, carry.lateDue })
        word += "," + std::to_string(count);
    for (uint32_t const guid : carry.dead)
        word += "," + std::to_string(guid);
    return word;
}

std::optional<Carry> ParseCarry(std::string_view word)
{
    std::optional<std::vector<uint32_t>> const numbers = Numbers(word);
    if (!numbers || numbers->size() < 4 || (*numbers)[0] > static_cast<uint32_t>(Boss::Altairus))
        return std::nullopt;
    Carry carry;
    carry.point = static_cast<Boss>((*numbers)[0]);
    carry.alive = (*numbers)[1];
    carry.lateDead = (*numbers)[2];
    carry.lateDue = (*numbers)[3];
    carry.dead.assign(numbers->begin() + 4, numbers->end());
    bool const twice = std::set<uint32_t>(carry.dead.begin(), carry.dead.end()).size() != carry.dead.size();
    if (twice || carry.lateDead > carry.dead.size() || carry.lateDue > carry.lateDead)
        return std::nullopt;
    return carry;
}

Parsed ParseStart(std::string_view args)
{
    std::vector<std::string_view> const words = Dungeon::Words(args);
    if (words.empty())
        return Refuse("unknown_stimulus");
    auto const kind = std::find_if(std::begin(Kinds), std::end(Kinds),
                                   [&](Kind k) { return words[0] == KindName(k); });
    if (kind == std::end(Kinds))
        return Refuse("unknown_stimulus");
    if (words.size() < 2 || !Dungeon::ValidToken(words[1]))
        return Refuse("invalid_token");
    bool const boss = *kind == Kind::QuickKill || *kind == Kind::Wipe || *kind == Kind::RestartPrep;
    if (words.size() != (*kind == Kind::Restart ? 4u : boss ? 3u : 2u))
        return Refuse("invalid_arguments");

    Start start;
    start.kind = *kind;
    start.token = std::string(words[1]);
    if (boss)
    {
        std::optional<Boss> const named = VortexPinnacle::BossFromName(words[2]);
        if (*kind == Kind::RestartPrep && (!named || *named == Boss::Asaad))
            return Refuse("unknown_point");
        if (!named)
            return Refuse("unknown_boss");
        start.boss = *named;
    }
    if (*kind == Kind::Restart)
    {
        std::optional<uint32_t> const instance = Dungeon::InstanceId(words[2]);
        if (!instance)
            return Refuse("invalid_instance");
        std::optional<Carry> const carry = ParseCarry(words[3]);
        if (!carry)
            return Refuse("invalid_carry");
        start.instance = *instance;
        start.carry = *carry;
    }
    Parsed parsed;
    parsed.start = start;
    return parsed;
}

std::vector<PlanStep> PlanOf(Start const& start)
{
    std::vector<PlanStep> plan;
    auto const clearBefore = [&plan](Boss boss)
    {
        for (uint8_t i = 0; i < static_cast<uint8_t>(boss); ++i)
            plan.push_back({ Step::Clear, static_cast<Boss>(i), 0 });
    };
    switch (start.kind)
    {
        case Kind::QuickKill:
            clearBefore(start.boss);
            plan.push_back({ Step::QuickKill, start.boss, 0 });
            break;
        case Kind::Wipe:
            clearBefore(start.boss);
            plan.push_back({ Step::Wipe, start.boss, 0 });
            break;
        case Kind::RestartPrep:
            clearBefore(start.boss);
            for (Step const step : { Step::Trash, Step::Clear, Step::Late, Step::Logout })
                plan.push_back({ step, start.boss, 0 });
            break;
        case Kind::Restart:
            plan = { { Step::Read, start.carry.point, 0 }, { Step::Leg, start.carry.point, 0 } };
            break;
        case Kind::Box:
            clearBefore(Boss::Asaad);  // both legs open, so that each box lands on its own island
            plan.push_back({ Step::Party, Boss::Ertan, 0 });
            for (Step const step : { Step::Client, Step::Poll })
                for (uint32_t const box : CatchBoxes)
                    plan.push_back({ step, Boss::Ertan, box });
            break;
        case Kind::Gale:
            clearBefore(Boss::Altairus);
            plan.push_back({ Step::Party, Boss::Ertan, 0 });
            plan.push_back({ Step::Spots, Boss::Ertan, 0 });
            break;
        case Kind::Followers:
            for (Step const step : { Step::Party, Step::Blocked, Step::Clear, Step::Follow })
                plan.push_back({ step, Boss::Ertan, 0 });
            break;
    }
    return plan;
}

std::string StepWord(PlanStep const& step)
{
    switch (step.step)
    {
        case Step::Clear: return std::string("clear-") + BossName(step.boss);
        case Step::QuickKill: return std::string("quickkill-") + BossName(step.boss);
        case Step::Wipe: return std::string("wipe-") + BossName(step.boss);
        case Step::Trash: return std::string("trash-") + BossName(step.boss);
        case Step::Late: return std::string("late-") + BossName(step.boss);
        case Step::Logout: return "logout";
        case Step::Read: return "read";
        case Step::Leg: return "leg";
        case Step::Party: return "party";
        case Step::Client: return "client-" + std::to_string(step.trigger);
        case Step::Poll: return "poll-" + std::to_string(step.trigger);
        case Step::Spots: return "spots";
        case Step::Blocked: return "blocked";
        case Step::Follow: return "follow";
    }
    return "";
}

std::vector<uint32_t> const& ListedAuras(Boss boss)
{
    static std::array<std::vector<uint32_t>, VortexPinnacle::BossCount> const lists = {
        { { 86292 }, { Upwind, Downwind, 88350 }, { 87474 } }
    };
    return lists[static_cast<std::size_t>(boss)];
}

bool HoldsList(Boss boss, std::vector<uint32_t> const& held)
{
    bool const wind = Has(held, Upwind) || Has(held, Downwind);
    for (uint32_t const aura : ListedAuras(boss))
        if (!Has(held, aura) && !(wind && (aura == Upwind || aura == Downwind)))
            return false;
    return true;
}

bool QuickKillDue(Boss boss, std::vector<uint32_t> const& held, uint64_t intoMs)
{
    return intoMs >= QuickKillMs || HoldsList(boss, held);
}

bool WipeDue(Boss boss, uint64_t intoMs, bool inSupremacy, uint32_t supremacyHits)
{
    if (boss == Boss::Asaad && !(inSupremacy && supremacyHits > 0))
        return intoMs >= SupremacyWaitMs;
    return intoMs >= WipeAfterMs;
}

void ReturnWatch::Added(uint32_t livingBefore) { _beforeMax = std::max(_beforeMax, livingBefore); }

void ReturnWatch::Sample(uint32_t living, std::optional<float> dist, bool attackable, uint64_t sinceMs)
{
    _aliveMax = std::max(_aliveMax, living);
    if (!living)
    {
        _gone = true;
        return;
    }
    if (!_gone || _backMs)
        return;
    _backMs = static_cast<uint32_t>(sinceMs);
    _backDist = dist;
    _attackable = attackable;
}

void ReturnWatch::ReadInto(VortexPinnacle::WipeStim& line) const
{
    line.backMs = _backMs;
    line.backDist = _backDist;
    line.attackable = _attackable;
    line.summonAliveBeforeMax = _beforeMax;
    line.aliveMax = _aliveMax;
}

std::optional<uint32_t> TrashPick(std::vector<GroupCreature> const& group)
{
    std::optional<uint32_t> pick;
    for (GroupCreature const& creature : group)
        if (creature.alive && creature.entry != TrashStar && creature.entry != TrashSkyfall &&
            (!pick || creature.guid < *pick))
            pick = creature.guid;
    return pick;
}

uint32_t TrashUp(std::vector<uint32_t> const& deadBefore, std::vector<GroupCreature> const& now)
{
    return static_cast<uint32_t>(std::count_if(now.begin(), now.end(), [&](GroupCreature const& creature)
        { return creature.alive && Has(deadBefore, creature.guid); }));
}

std::vector<Spot> GaleSpots(Spot gale, float reach, std::vector<Spot> const& hull)
{
    constexpr int Directions = 36;
    std::vector<std::pair<float, Spot>> found;
    for (int i = 0; i < Directions; ++i)
    {
        float const angle = 6.2831853f * static_cast<float>(i) / Directions;
        float const dx = std::cos(angle), dy = std::sin(angle);
        Spot const spot{ gale.x + dx * reach / 2.0f, gale.y + dy * reach / 2.0f };
        if (Inside(hull, spot))
            found.emplace_back(WayOut(hull, spot, dx, dy), spot);
    }
    std::stable_sort(found.begin(), found.end(), [](auto const& a, auto const& b) { return a.first < b.first; });
    std::vector<Spot> spots;
    for (auto const& [way, spot] : found)
    {
        bool const apart = std::all_of(spots.begin(), spots.end(), [&spot = spot](Spot const& taken)
            { return std::hypot(spot.x - taken.x, spot.y - taken.y) >= GaleSpotsApart; });
        if (apart && spots.size() < GaleSpotsMax)
            spots.push_back(spot);
    }
    return spots;
}

std::optional<uint32_t> CaughtMs(uint64_t placedMs, uint64_t nowMs, uint32_t msSinceCaught)
{
    uint64_t const since = nowMs > placedMs ? nowMs - placedMs : 0;
    if (msSinceCaught > since)
        return std::nullopt;
    return static_cast<uint32_t>(since - msSinceCaught);
}

bool PlaceNow(std::optional<uint64_t> polledMs, uint64_t nowMs, uint64_t waitedMs)
{
    if (!polledMs || waitedMs >= PlaceWaitMs)
        return true;
    return nowMs >= *polledMs && (nowMs - *polledMs) % PollEveryMs < AfterPollMs;
}

FollowWatch::FollowWatch(uint32_t fixture, std::vector<uint32_t> bots) : _fixture(fixture), _bots(std::move(bots)) { }

void FollowWatch::Ported(uint32_t guid)
{
    if (!_openedMs && (guid == _fixture || Has(_bots, guid)))
        _ported.insert(guid);
}

void FollowWatch::Sample(std::vector<MemberAt> const& members, uint64_t nowMs)
{
    for (MemberAt const& member : members)
    {
        bool const bot = Has(_bots, member.guid);
        if (!_openedMs && member.on && *member.on != Island::A && (bot || member.guid == _fixture))
            _moved.insert(member.guid);
        if (_openedMs && bot && member.on == Island::B)
            _onB.emplace(member.guid, nowMs);
    }
}

void FollowWatch::Opened(uint64_t nowMs) { _openedMs = nowMs; }

bool FollowWatch::AllOver() const { return _onB.size() == _bots.size(); }

VortexPinnacle::FollowersStim FollowWatch::Line(uint32_t boxBots) const
{
    VortexPinnacle::FollowersStim line;
    line.members = static_cast<uint32_t>(_bots.size());
    line.boxBots = boxBots;
    line.firstPorts = static_cast<uint32_t>(_ported.size());
    line.firstMoves = static_cast<uint32_t>(_moved.size());
    line.onB = static_cast<uint32_t>(_onB.size());
    if (AllOver() && _openedMs)
    {
        uint64_t last = 0;
        for (auto const& [guid, ms] : _onB)
            last = std::max(last, ms - *_openedMs);
        line.lastMs = static_cast<uint32_t>(last);
    }
    return line;
}
}  // namespace Dojo::VortexPinnacleStim
