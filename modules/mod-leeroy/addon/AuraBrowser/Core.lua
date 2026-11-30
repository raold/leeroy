-- This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
-- AuraBrowser's pure logic. It touches no WoW API, so tests/test_core.lua runs it under plain Lua 5.1.
-- Auras go on through the core's addon command channel (AddonChannelCommandHandler): the addon whispers itself
-- "AzerothCore\ti<4-char echo><command>" and the server answers on the same prefix with a<echo> (acknowledged),
-- m<echo><text> (a message line), then o<echo> (done) or f<echo> (failed). ".aura" and ".unaura" act on the
-- player's selection, or on the player when nothing is selected, so a command reaches a unit only while it is
-- targeted (or, for the player, while nothing is).
local Core = {}

Core.PREFIX = "AzerothCore"
Core.FLAG_ARENA = 1      -- arena entry keeps the aura
Core.FLAG_HIDDEN = 2     -- passive: the client never sees it and logout drops it
Core.DEFAULT_LEAD = 30   -- seconds before expiry a timed autocast aura is renewed (shorter auras renew sooner)
Core.MIN_LEAD = 1.5
Core.RETRY_SECONDS = 4   -- after a send, wait this long for the aura to show before sending again
Core.FAIL_RETRY_SECONDS = 15
Core.MAX_FAILS = 3       -- server refusals in a row that pause an autocast
Core.MAX_UNSEEN = 5      -- accepted sends in a row the aura never showed after, before an autocast pauses
Core.WAIT_SECONDS = 60   -- a click that cannot reach its unit yet waits this long

Core.CATEGORIES = {
    { key = "picks", label = "Recommended" },
    { key = "auto", label = "Autocast" },
    { key = "damage", label = "Damage" },
    { key = "power", label = "Spell power" },
    { key = "crit", label = "Crit" },
    { key = "haste", label = "Haste" },
    { key = "stats", label = "Stats" },
    { key = "mana", label = "Mana" },
    { key = "hit", label = "Hit & penetration" },
    { key = "survival", label = "Survival" },
    { key = "speed", label = "Speed" },
    { key = "ratings", label = "Ratings" },
}

function Core.hasFlag(flags, flag)
    return math.floor((flags or 0) / flag) % 2 == 1
end

function Core.formatDuration(secs)
    if secs == nil then return "" end
    if secs < 0 then return "permanent" end
    secs = math.floor(secs)
    if secs >= 3600 then
        local h, m = math.floor(secs / 3600), math.floor(secs % 3600 / 60)
        return m > 0 and string.format("%dh %dm", h, m) or string.format("%dh", h)
    end
    if secs >= 60 then
        local m, s = math.floor(secs / 60), secs % 60
        return s > 0 and string.format("%dm %ds", m, s) or string.format("%dm", m)
    end
    return string.format("%ds", secs)
end

-- ------------------------------------------------------------------ the command channel

function Core.echo(n)
    return string.format("%04d", n % 10000)
end

function Core.encode(n, command)
    return "i" .. Core.echo(n) .. command
end

-- kind ("a", "m", "o", "f"), echo, body; nil for anything else on the prefix.
function Core.parseReply(msg)
    if type(msg) ~= "string" then return nil end
    msg = string.gsub(msg, "%z", "")
    local kind, echo, body = string.match(msg, "^([aofm])(%d%d%d%d)(.*)$")
    if not kind then return nil end
    return kind, echo, body
end

-- Is the unit with this GUID the one the server would act on right now?
function Core.canReach(recipientGuid, playerGuid, targetGuid)
    if not recipientGuid then return false end
    return (targetGuid or playerGuid) == recipientGuid
end

-- ------------------------------------------------------------------ autocast

function Core.recipientKind(isPlayer, isPet)
    if isPlayer then return "player" end
    if isPet then return "pet" end
    return "unit"
end

-- One autocast per spell and recipient; the player and the pet by role, so a resummoned pet keeps its auras.
function Core.autoKey(spellId, kind, guid)
    if kind == "unit" then return spellId .. ":" .. tostring(guid) end
    return spellId .. ":" .. kind
end

-- Seconds before expiry a timed aura is renewed: the lead, a fifth of a short aura (at least MIN_LEAD), never more
-- than half of it; nil for a permanent one (renewed only when it is gone).
function Core.threshold(duration, lead)
    if not duration or duration <= 0 then return nil end
    return math.min(lead or Core.DEFAULT_LEAD, math.max(Core.MIN_LEAD, duration * 0.2), duration * 0.5)
end

function Core.needsRefresh(present, duration, expires, now, lead)
    if not present then return true end
    local t = Core.threshold(duration, lead)
    if not t then return false end
    return (expires or 0) - now <= t
end

-- e: an autocast's runtime state { hidden, applied, paused, nextTry }.
-- view: what the client sees now { found, dead, reachable, present, duration, expires }.
-- Returns "send" or "idle", and a status: "paused", "away", "dead", "on", "sent", "waiting" or "sending".
-- A unit out of sight may have logged out, which drops a hidden (passive) aura, so it is sent again on return.
function Core.decide(e, view, now, lead)
    if e.paused then return "idle", "paused" end
    if not view.found then
        e.applied = false
        return "idle", "away"
    end
    if view.dead then return "idle", "dead" end
    if e.hidden then
        if e.applied then return "idle", "on" end
    elseif not Core.needsRefresh(view.present, view.duration, view.expires, now, lead) then
        return "idle", "on"
    end
    if now < (e.nextTry or 0) then return "idle", "sent" end
    if not view.reachable then return "idle", "waiting" end
    return "send", "sending"
end

function Core.onSent(e, now)
    e.nextTry = now + Core.RETRY_SECONDS
    if not e.hidden then
        e.unseen = (e.unseen or 0) + 1
        if e.unseen > Core.MAX_UNSEEN then
            e.paused, e.why = true, "never showed"
        end
    end
end

function Core.onSeen(e)
    e.unseen, e.fails = 0, 0
end

function Core.onReply(e, ok, now, message)
    if ok then
        e.fails = 0
        if e.hidden then e.applied = true end
        return
    end
    e.fails = (e.fails or 0) + 1
    e.nextTry = now + Core.FAIL_RETRY_SECONDS
    if e.fails >= Core.MAX_FAILS then
        e.paused, e.why = true, message or "refused"
    end
end

-- ------------------------------------------------------------------ lists

local function lower(s) return string.lower(s or "") end

function Core.matches(query, id, name, summary, note)
    if not query or query == "" then return true end
    if tostring(id) == query then return true end
    local q = lower(query)
    return string.find(lower(name), q, 1, true) ~= nil
        or string.find(lower(summary), q, 1, true) ~= nil
        or string.find(lower(note), q, 1, true) ~= nil
end

-- Rows for a category (or, with a query, every spell the catalog and the picks know that matches it).
-- data: AuraBrowserData; picks: AuraBrowserPicks; auto: saved autocasts by key; info(id) -> name, summary, note.
-- A row is { id = spellId } or, in the Autocast tab, { id = spellId, auto = key }.
function Core.buildList(data, picks, auto, category, query, info)
    local rows = {}
    local spells = (data and data.spells) or {}
    if query and query ~= "" then
        local seen = {}
        local function consider(id)
            if seen[id] then return end
            seen[id] = true
            local name, summary, note = info(id)
            if Core.matches(query, id, name, summary, note) then
                rows[#rows + 1] = { id = id, sort = lower(name) }
            end
        end
        for _, p in ipairs(picks or {}) do consider(p.id) end
        for id in pairs(spells) do consider(id) end
        table.sort(rows, function(a, b)
            if a.sort ~= b.sort then return a.sort < b.sort end
            return a.id < b.id
        end)
        return rows
    end
    if category == "picks" then
        for _, p in ipairs(picks or {}) do rows[#rows + 1] = { id = p.id } end
    elseif category == "auto" then
        for key, a in pairs(auto or {}) do
            rows[#rows + 1] = { id = a.spell, auto = key, sort = lower((info(a.spell))) .. "\1" .. lower(a.name) }
        end
        table.sort(rows, function(a, b) return a.sort < b.sort end)
    else
        for _, id in ipairs((data and data.order and data.order[category]) or {}) do rows[#rows + 1] = { id = id } end
    end
    return rows
end

AuraBrowserCore = Core
return Core
