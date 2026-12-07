// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "LeeroyBattleground.h"

#include <cstddef>
#include <utility>

namespace Leeroy::Battleground
{
namespace
{
using json = nlohmann::json;

json Body(std::string_view type)
{
    json j = json::object();
    j["type"] = type;
    return j;
}

json Rows(std::vector<ScoreRow> const& rows)
{
    json out = json::array();
    for (ScoreRow const& row : rows)
    {
        json r = json::object();
        r["guid"] = row.guid;
        r["team"] = TeamName(row.team);
        r["kb"] = row.killingBlows;
        r["hk"] = row.honorableKills;
        r["deaths"] = row.deaths;
        r["honor"] = row.bonusHonor;
        r["damage"] = row.damageDone;
        r["healing"] = row.healingDone;
        r["objectives"] = row.objectives;
        out.push_back(std::move(r));
    }
    return out;
}

// FNV-1a over each value's eight bytes: the same on every build and run.
class Hash
{
public:
    void Add(std::uint64_t value)
    {
        for (int i = 0; i < 8; ++i)
        {
            _h ^= (value >> (8 * i)) & 0xFF;
            _h *= 1099511628211ULL;
        }
    }

    std::uint64_t Value() const { return _h; }

private:
    std::uint64_t _h = 14695981039346656037ULL;
};

bool Blank(char c)
{
    return c == ' ' || c == '\t' || c == '\r' || c == '\n';
}
}

std::string_view TeamName(std::uint8_t team)
{
    switch (team)
    {
        case kAlliance: return "alliance";
        case kHorde: return "horde";
        default: return "none";
    }
}

std::string EncodeStart(std::int64_t ts, std::uint32_t instanceId, std::uint32_t bgType, std::uint32_t mapId)
{
    json j = Body("bg_start");
    j["instance_id"] = instanceId;
    j["bg_type"] = bgType;
    j["map"] = mapId;
    return EncodeEvent(ts, std::move(j));
}

std::string EncodeJoin(std::int64_t ts, std::uint32_t instanceId, std::uint32_t bgType, std::uint32_t guid,
    std::uint8_t team)
{
    json j = Body("bg_join");
    j["instance_id"] = instanceId;
    j["bg_type"] = bgType;
    j["guid"] = guid;
    j["team"] = TeamName(team);
    return EncodeEvent(ts, std::move(j));
}

std::string EncodeLeave(std::int64_t ts, std::uint32_t instanceId, std::uint32_t guid)
{
    json j = Body("bg_leave");
    j["instance_id"] = instanceId;
    j["guid"] = guid;
    return EncodeEvent(ts, std::move(j));
}

std::string EncodeUpdate(std::int64_t ts, Snapshot const& s)
{
    json j = Body("bg_update");
    j["instance_id"] = s.instanceId;
    j["bg_type"] = s.bgType;
    j["elapsed_ms"] = s.elapsedMs;
    j["alliance"] = s.allianceScore;
    j["horde"] = s.hordeScore;
    j["rows"] = Rows(s.rows);
    return EncodeEvent(ts, std::move(j));
}

std::string EncodeScore(std::int64_t ts, Snapshot const& s, BgWinner winner)
{
    json j = Body("bg_score");
    j["instance_id"] = s.instanceId;
    j["bg_type"] = s.bgType;
    j["map"] = s.mapId;
    j["duration_ms"] = s.elapsedMs;
    j["winner"] = BgWinnerName(winner);
    j["alliance"] = s.allianceScore;
    j["horde"] = s.hordeScore;
    j["rows"] = Rows(s.rows);
    return EncodeEvent(ts, std::move(j));
}

std::uint64_t Fingerprint(Snapshot const& s)
{
    Hash h;
    for (std::uint32_t value : {s.instanceId, s.bgType, s.mapId, s.allianceScore, s.hordeScore})
        h.Add(value);
    h.Add(s.rows.size());
    for (ScoreRow const& row : s.rows)
    {
        for (std::uint32_t value : {row.guid, static_cast<std::uint32_t>(row.team), row.killingBlows,
            row.honorableKills, row.deaths, row.bonusHonor, row.damageDone, row.healingDone})
            h.Add(value);
        h.Add(row.objectives.size());
        for (std::uint32_t value : row.objectives)
            h.Add(value);
    }
    return h.Value();
}

UpdateThrottle::UpdateThrottle(std::uint32_t periodMs) : _periodMs(periodMs)
{
}

bool UpdateThrottle::Due(std::uint32_t instanceId, std::uint64_t nowMs, std::uint64_t fingerprint)
{
    std::lock_guard<std::mutex> lock(_mutex);
    auto const [it, first] = _sent.try_emplace(instanceId, Sent{nowMs, fingerprint});
    if (first)
        return true;
    Sent& sent = it->second;
    if (nowMs < sent.atMs || nowMs - sent.atMs < _periodMs || fingerprint == sent.fingerprint)
        return false;
    sent = Sent{nowMs, fingerprint};
    return true;
}

void UpdateThrottle::Forget(std::uint32_t instanceId)
{
    std::lock_guard<std::mutex> lock(_mutex);
    _sent.erase(instanceId);
}

void UpdateThrottle::SetPeriod(std::uint32_t periodMs)
{
    std::lock_guard<std::mutex> lock(_mutex);
    _periodMs = periodMs;
}

bool Attendance::Join(std::uint32_t instanceId, std::uint32_t guid)
{
    std::lock_guard<std::mutex> lock(_mutex);
    bool const added = _instances[instanceId].guids.insert(guid).second;
    _held.store(_instances.size(), std::memory_order_relaxed);
    return added;
}

bool Attendance::Leave(std::uint32_t instanceId, std::uint32_t guid)
{
    std::lock_guard<std::mutex> lock(_mutex);
    auto const it = _instances.find(instanceId);
    if (it == _instances.end() || it->second.guids.erase(guid) == 0)
        return false;
    if (it->second.guids.empty())
        _instances.erase(it);
    _held.store(_instances.size(), std::memory_order_relaxed);
    return true;
}

bool Attendance::End(std::uint32_t instanceId)
{
    std::lock_guard<std::mutex> lock(_mutex);
    bool const held = _instances.erase(instanceId) != 0;
    _held.store(_instances.size(), std::memory_order_relaxed);
    return held;
}

bool Attendance::Holds(std::uint32_t instanceId) const
{
    std::lock_guard<std::mutex> lock(_mutex);
    return _instances.find(instanceId) != _instances.end();
}

bool Attendance::Read(std::uint32_t instanceId, std::uint32_t diffMs)
{
    std::lock_guard<std::mutex> lock(_mutex);
    auto const it = _instances.find(instanceId);
    if (it == _instances.end())
        return false;
    std::uint32_t& since = it->second.sinceReadMs;
    since = diffMs >= kReadMs - since ? kReadMs : since + diffMs;
    if (since < kReadMs)
        return false;
    since = 0;
    return true;
}

std::optional<std::string> ParseBotMomentArgs(std::string_view args)
{
    std::size_t begin = 0;
    while (begin < args.size() && Blank(args[begin]))
        ++begin;
    std::size_t end = args.size();
    while (end > begin && Blank(args[end - 1]))
        --end;
    std::string_view const word = args.substr(begin, end - begin);
    for (char c : word)
        if (Blank(c))
            return std::nullopt;
    return std::string(word);
}
}
