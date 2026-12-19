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
Core.FLAG_CONSUMED = 4   -- charges or an absorb: casting, crits or the damage it soaks use it up
Core.FLAG_DRAWBACK = 8   -- one of its effects hurts (mana cost, damage taken)
Core.DEFAULT_LEAD = 30   -- seconds before expiry a timed autocast aura is renewed (shorter auras renew sooner)
Core.MIN_LEAD = 1.5
Core.RETRY_SECONDS = 4   -- after a send, wait this long for the aura to show before sending again; also the
                         -- shortest gap between two sends of one autocast, so a used-up aura is not spammed
Core.FAIL_RETRY_SECONDS = 15
Core.MAX_FAILS = 3       -- server refusals in a row that pause an autocast
Core.MAX_UNSEEN = 5      -- accepted sends in a row the aura never showed after, before an autocast pauses
Core.WAIT_SECONDS = 60   -- a click that cannot reach its unit yet waits this long
Core.SWAP_GAP = 0.6      -- seconds between one aura going and another coming that make them a swap
Core.EXPIRY_SLACK = 1    -- an aura gone within this many seconds of its expiry ran out; nothing replaced it
Core.SWAP_WINDOW = 60    -- swaps of one pair counted over this many seconds
Core.MAX_SWAPS = 3       -- swaps of one pair within SWAP_WINDOW that stop the older autocast

Core.CATEGORIES = {
    { key = "picks", label = "Recommended" },
    { key = "auto", label = "Autocast" },
    { key = "class", label = "Class buffs" },
    { key = "cooldowns", label = "Cooldowns" },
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

-- Categories listed by class (his own first): the class token is a spell's sixth field.
Core.CLASS_CATEGORIES = { class = true, cooldowns = true }
Core.CLASS_LABELS = {
    WARRIOR = "Warrior", PALADIN = "Paladin", HUNTER = "Hunter", ROGUE = "Rogue", PRIEST = "Priest",
    DEATHKNIGHT = "Death Knight", SHAMAN = "Shaman", MAGE = "Mage", WARLOCK = "Warlock", DRUID = "Druid",
    RACIAL = "Racial",
}

function Core.hasFlag(flags, flag)
    return math.floor((flags or 0) / flag) % 2 == 1
end

-- The short notes a row shows after its name, in this order.
function Core.tags(flags)
    local out = {}
    if Core.hasFlag(flags, Core.FLAG_ARENA) then out[#out + 1] = "arena" end
    if Core.hasFlag(flags, Core.FLAG_CONSUMED) then out[#out + 1] = "used up" end
    if Core.hasFlag(flags, Core.FLAG_DRAWBACK) then out[#out + 1] = "drawback" end
    return out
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

-- The recipient part of an autocast key ("player", "pet" or a GUID): autocasts sharing it share a unit.
function Core.recipientOf(key)
    return (string.match(tostring(key), "^%d+:(.*)$"))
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

-- e: an autocast's runtime state { hidden, consumed, applied, paused, nextTry }.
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

-- A consumed aura (charges, an absorb) may be used up before the client ever sees it (Presence of Mind and the
-- next instant cast, a shield in a hard hit): the server accepting it counts as seen, so it never pauses as
-- "never showed". Its sends stay RETRY_SECONDS apart (onSent), so it is put back at most that often.
function Core.onReply(e, ok, now, message)
    if ok then
        e.fails = 0
        if e.hidden then e.applied = true end
        if e.consumed then e.unseen = 0 end
        return
    end
    e.fails = (e.fails or 0) + 1
    e.nextTry = now + Core.FAIL_RETRY_SECONDS
    if e.fails >= Core.MAX_FAILS then
        e.paused, e.why = true, message or "refused"
    end
end

-- ------------------------------------------------------------------ auras that do not stack
-- Two auras sharing an exclusivity group (AuraData.lua's ex: a rank chain, a spell specific such as one mage
-- armor, or one of the server's exclusive spell groups) never stay on one unit together: each put on takes the
-- other off. Two autocasts like that would swap them forever, so only the newest is kept.

function Core.groupsOf(data, id)
    local out, s = {}, data and data.ex and data.ex[id]
    if s then
        for g in string.gmatch(s, "%S+") do out[g] = true end
    end
    return out
end

-- The group two different spells share, or nil when they stack.
function Core.sharedGroup(data, a, b)
    if a == b then return nil end
    local s = data and data.ex and data.ex[b]
    if not s then return nil end
    local ga = Core.groupsOf(data, a)
    for g in string.gmatch(s, "%S+") do
        if ga[g] then return g end
    end
    return nil
end

function Core.groupReason(data, group)
    local label = data and data.groups and data.groups[group]
    if label then return label end
    if string.sub(group or "", 1, 1) == "r" then return "another rank of the same spell" end
    return "they do not stack"
end

-- The other autocasts on key's unit that do not stack with spell: { { key = k, group = g }, ... } by key.
function Core.conflicts(data, auto, key, spell)
    local rid, out = Core.recipientOf(key), {}
    for k, a in pairs(auto or {}) do
        if k ~= key and Core.recipientOf(k) == rid then
            local g = Core.sharedGroup(data, spell, a.spell)
            if g then out[#out + 1] = { key = k, group = g } end
        end
    end
    table.sort(out, function(x, y) return x.key < y.key end)
    return out
end

-- Was autocast x ticked after y? A later tick time (a.added), then the higher spell id (a higher rank).
local function newer(auto, x, y)
    local ax, ay = auto[x], auto[y]
    local tx, ty = ax.added or 0, ay.added or 0
    if tx ~= ty then return tx > ty end
    if ax.spell ~= ay.spell then return ax.spell > ay.spell end
    return x > y
end

-- older, newer
function Core.older(auto, k1, k2)
    if newer(auto, k1, k2) then return k2, k1 end
    return k1, k2
end

-- The autocasts to drop so that no two left on one unit clash, keeping the newest of each clash:
-- { { loser = k, winner = k, group = g }, ... }.
function Core.settle(data, auto)
    local keys = {}
    for k in pairs(auto or {}) do keys[#keys + 1] = k end
    table.sort(keys, function(x, y) return newer(auto, x, y) end)
    local kept, out = {}, {}
    for _, k in ipairs(keys) do
        local rid, lost = Core.recipientOf(k), false
        for _, w in ipairs(kept) do
            local g = Core.recipientOf(w) == rid and Core.sharedGroup(data, auto[k].spell, auto[w].spell)
            if g then
                out[#out + 1] = { loser = k, winner = w, group = g }
                lost = true
                break
            end
        end
        if not lost then kept[#kept + 1] = k end
    end
    return out
end

-- What changed on a unit between two checks: prev and cur map spell id -> expirationTime (0 for an aura without
-- one). Returns gone, came (sorted spell ids). An aura that left within EXPIRY_SLACK of its expiry ran out on its
-- own and is not in gone: only one that left early can have been replaced by another.
function Core.auraChanges(prev, cur, now)
    local gone, came = {}, {}
    for id, expires in pairs(prev or {}) do
        if not cur[id] and (expires <= 0 or expires - now > Core.EXPIRY_SLACK) then gone[#gone + 1] = id end
    end
    for id in pairs(cur or {}) do
        if not (prev or {})[id] then came[#came + 1] = id end
    end
    table.sort(gone)
    table.sort(came)
    return gone, came
end

-- Swaps the data does not know about (or with an aura someone else keeps on, such as the server's
-- Leeroy.OwnerAuras): one aura leaving a unit early (auraChanges) within SWAP_GAP of another coming onto it.
-- g: that unit's state; gone, came: spell ids whose aura left the unit or came onto it at `now`.
-- ask.mine(id): one of his autocasts keeps id on this unit; ask.used(id): its aura is used up by design;
-- ask.clash(a, b): the data says a and b do not stack.
-- A swap counts when the two are known not to stack and one is his, or when both are his and neither is used up
-- by design (a used-up shield leaving as a renewal lands is normal). Returns { { a, b }, ... } (a < b) for each
-- pair that swapped MAX_SWAPS times within SWAP_WINDOW.
function Core.watchSwaps(g, now, gone, came, ask)
    g.events, g.swaps = g.events or {}, g.swaps or {}
    local live, found = {}, {}
    for _, ev in ipairs(g.events) do
        if now - ev.at <= Core.SWAP_GAP then live[#live + 1] = ev end
    end
    local function score(went, arrived)
        local mw, ma = ask.mine(went), ask.mine(arrived)
        if not (mw or ma) then return nil end
        if ask.clash(went, arrived) then return 2 end
        if mw and ma and not ask.used(went) and not ask.used(arrived) then return 1 end
        return nil
    end
    local function count(a, b)
        local lo, hi = math.min(a, b), math.max(a, b)
        local k, list = lo .. ":" .. hi, {}
        for _, t in ipairs(g.swaps[k] or {}) do
            if now - t <= Core.SWAP_WINDOW then list[#list + 1] = t end
        end
        list[#list + 1] = now
        if #list >= Core.MAX_SWAPS then
            g.swaps[k] = nil
            found[#found + 1] = { lo, hi }
        else
            g.swaps[k] = list
        end
    end
    local new = {}
    for _, id in ipairs(gone or {}) do new[#new + 1] = { id = id, came = false, at = now } end
    for _, id in ipairs(came or {}) do new[#new + 1] = { id = id, came = true, at = now } end
    for _, ev in ipairs(new) do
        local best, bestScore
        for _, old in ipairs(live) do
            if not old.paired and old.came ~= ev.came and old.id ~= ev.id then
                local went, arrived = ev.id, old.id
                if ev.came then went, arrived = old.id, ev.id end
                local s = score(went, arrived)
                if s and (not bestScore or s > bestScore) then best, bestScore = old, s end
            end
        end
        if best then
            best.paired, ev.paired = true, true
            count(best.id, ev.id)
        end
        live[#live + 1] = ev
    end
    g.events = live
    return found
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
-- data: AuraBrowserData; picks: AuraBrowserPicks; auto: saved autocasts by key; info(id) -> name, summary, note;
-- myClass: his class token, whose spells lead the class categories (the catalog's order otherwise).
-- A row is { id = spellId } or, in the Autocast tab, { id = spellId, auto = key }.
function Core.buildList(data, picks, auto, category, query, info, myClass)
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
    elseif Core.CLASS_CATEGORIES[category] then
        local others = {}
        for _, id in ipairs((data and data.order and data.order[category]) or {}) do
            local s = spells[id]
            if myClass and s and s[6] == myClass then
                rows[#rows + 1] = { id = id }
            else
                others[#others + 1] = { id = id }
            end
        end
        for _, r in ipairs(others) do rows[#rows + 1] = r end
    else
        for _, id in ipairs((data and data.order and data.order[category]) or {}) do rows[#rows + 1] = { id = id } end
    end
    return rows
end

-- Counts the saved autocasts by recipient: { total, player, pet, others = { { name, n }, ... } } (others by name).
function Core.countAutos(auto)
    local c = { total = 0, player = 0, pet = 0, others = {} }
    local byName = {}
    for _, a in pairs(auto or {}) do
        c.total = c.total + 1
        if a.kind == "player" then
            c.player = c.player + 1
        elseif a.kind == "pet" then
            c.pet = c.pet + 1
        else
            local name = a.name or "?"
            if not byName[name] then
                byName[name] = { name = name, n = 0 }
                c.others[#c.others + 1] = byName[name]
            end
            byName[name].n = byName[name].n + 1
        end
    end
    table.sort(c.others, function(x, y) return x.name < y.name end)
    return c
end

-- The confirm text for "Uncheck all"; nil when there is nothing to stop.
function Core.stopAllPrompt(c)
    if c.total == 0 then return nil end
    local parts = {}
    if c.player > 0 then parts[#parts + 1] = c.player .. " on you" end
    if c.pet > 0 then parts[#parts + 1] = c.pet .. " on your pet" end
    for _, o in ipairs(c.others) do parts[#parts + 1] = o.n .. " on " .. o.name end
    return string.format("Stop all %d autocast%s (%s)?", c.total, c.total == 1 and "" or "s", table.concat(parts, ", "))
end

AuraBrowserCore = Core
return Core
