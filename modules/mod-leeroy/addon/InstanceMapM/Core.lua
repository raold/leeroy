-- This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
-- InstanceMapM's pure logic. It touches no WoW API, so tests/test_core.lua runs it under plain Lua 5.1.
-- Messages are the instance-map plan's Contract A (mod-leeroy's LIM1 addon whispers); map data is Contract B
-- (MapData.lua, written by modules/mod-leeroy/tools/instance_maps.py).
local Core = {}

Core.FRESH_SECONDS = 5  -- M opens this addon's map only on a P at most this old
Core.LOST_SECONDS = 3   -- an open map says "position lost" once the last P is older than this
Core.Z_SLACK = 5        -- yards his z may miss a region's z range by and still count as inside it
Core.ZOOMS = { 1, 1.5, 2, 3, 4 }
Core.MIN_SCALE = 0.5
Core.MAX_SCALE = 2

local MAX_UINT32 = 4294967295

local function clamp(v, lo, hi)
    if v < lo then return lo end
    if v > hi then return hi end
    return v
end

-- Every piece between separators, empty ones included ("a;;b" gives three).
local function split(s, sep)
    local out, start = {}, 1
    while true do
        local i = string.find(s, sep, start, true)
        if not i then
            out[#out + 1] = string.sub(s, start)
            return out
        end
        out[#out + 1] = string.sub(s, start, i - 1)
        start = i + 1
    end
end

local function toUint(s)
    if #s > 10 or not string.match(s, "^%d+$") then return nil end
    local n = tonumber(s)
    if n > MAX_UINT32 then return nil end
    return n
end

-- A decimal number as mod-leeroy writes it: optional minus, digits, optional fraction. No exponent, hex, nan or inf.
local function toNumber(s)
    if #s > 24 then return nil end
    if string.match(s, "^%-?%d+$") or string.match(s, "^%-?%d+%.%d+$") then return tonumber(s) end
    return nil
end

-- One addon body (the text after "LIM1\t"):
--   "P <tick> <mapId> <x> <y> <z>"        -> { kind = "P", tick, mapId, x, y, z }
--   "G <tick> <guidLow>,<x>,<y>,<0|1>;..." -> { kind = "G", tick, members = { { guid, x, y, dead }, ... } }
-- nil for anything malformed, a G with one bad entry included.
function Core.parse(body)
    if type(body) ~= "string" then return nil end
    local kind = string.sub(body, 1, 2)
    if kind == "P " then
        local f = split(string.sub(body, 3), " ")
        if #f ~= 5 then return nil end
        local tick, mapId = toUint(f[1]), toUint(f[2])
        local x, y, z = toNumber(f[3]), toNumber(f[4]), toNumber(f[5])
        if not (tick and mapId and x and y and z) then return nil end
        return { kind = "P", tick = tick, mapId = mapId, x = x, y = y, z = z }
    elseif kind == "G " then
        local f = split(string.sub(body, 3), " ")
        if #f ~= 2 then return nil end
        local tick = toUint(f[1])
        if not tick then return nil end
        local members = {}
        local entries = split(f[2], ";")
        for i = 1, #entries do
            local e = split(entries[i], ",")
            if #e ~= 4 or (e[4] ~= "0" and e[4] ~= "1") then return nil end
            local guid, x, y = toUint(e[1]), toNumber(e[2]), toNumber(e[3])
            if not (guid and x and y) then return nil end
            members[#members + 1] = { guid = guid, x = x, y = y, dead = e[4] == "1" }
        end
        return { kind = "G", tick = tick, members = members }
    end
    return nil
end

-- The assembled feed: his last P (self), when it arrived (time) and the group members of its tick.
function Core.newFeed()
    return { tick = nil, self = nil, time = nil, members = {} }
end

-- Takes one parsed record in arrival order; now is the time it arrived. A P starts tick n (his position and an
-- empty group); a G of tick n adds its members; a G of any other tick (an older one arriving late) and a G before
-- any P are dropped. True when the record was taken.
function Core.feed(feed, rec, now)
    if type(rec) ~= "table" then return false end
    if rec.kind == "P" then
        feed.tick = rec.tick
        feed.self = rec
        feed.time = now
        feed.members = {}
        return true
    end
    if rec.kind == "G" and feed.tick ~= nil and rec.tick == feed.tick then
        for i = 1, #rec.members do
            feed.members[#feed.members + 1] = rec.members[i]
        end
        return true
    end
    return false
end

-- M should open this addon's map: a P arrived at most FRESH_SECONDS ago for a map MapData.lua has a picture of.
function Core.useOurMap(feed, data, now)
    local p = feed and feed.self
    if not p or not feed.time or now - feed.time > Core.FRESH_SECONDS then return false end
    local m = type(data) == "table" and data[p.mapId]
    return type(m) == "table" and type(m.regions) == "table" and #m.regions > 0
end

-- Was a map frame open when the world map's OnShow runs? In the full-size and the advanced windowed map modes
-- ShowUIPanel(WorldMapFrame) first closes every UISpecialFrames frame (CloseAllWindows / CloseWindows), so a frame
-- hidden in this very frame counts as open: GetTime() does not change within a frame, and nothing else (Escape
-- included) both hides it and opens the world map in the same frame.
function Core.wasOpen(shown, hiddenAt, now)
    if shown then return true end
    return hiddenAt ~= nil and hiddenAt == now
end

-- The open map's "position lost" line: no P yet, or the last one is over LOST_SECONDS old.
function Core.positionLost(feed, now)
    return not (feed and feed.time) or now - feed.time > Core.LOST_SECONDS
end

local function zMiss(r, z)
    local d = 0
    if z < r.minZ then
        d = r.minZ - z
    elseif z > r.maxZ then
        d = z - r.maxZ
    end
    return math.max(0, d - Core.Z_SLACK)
end

-- The region (index into regions) he is in. Among the extents holding (x, y): the one whose z range fits z best
-- (Z_SLACK yards counts as inside), then the smallest extent (the generator splits wings about 40 yards of floor
-- apart, so standing in a small wing's square inside a big one's means that small wing), then the lowest index.
-- Inside none: the extent nearest in x and y. nil for no regions.
function Core.pickRegion(regions, x, y, z)
    if type(regions) ~= "table" or #regions == 0 then return nil end
    local best, bestMiss, bestSide
    for i = 1, #regions do
        local r = regions[i]
        if x >= r.minX and x <= r.maxX and y >= r.minY and y <= r.maxY then
            local miss, side = zMiss(r, z), r.maxX - r.minX
            if not best or miss < bestMiss or (miss == bestMiss and side < bestSide) then
                best, bestMiss, bestSide = i, miss, side
            end
        end
    end
    if best then return best end
    local bestDist
    for i = 1, #regions do
        local r = regions[i]
        local dx = math.max(r.minX - x, 0, x - r.maxX)
        local dy = math.max(r.minY - y, 0, y - r.maxY)
        local d = dx * dx + dy * dy
        if not best or d < bestDist then
            best, bestDist = i, d
        end
    end
    return best
end

-- World (x, y) to the region image's (u, v), Contract B: north (+X) up, east (-Y) right, (0, 0) top-left.
function Core.worldToUV(r, x, y)
    return (r.maxY - y) / (r.maxY - r.minY), (r.maxX - x) / (r.maxX - r.minX)
end

-- The 8 SetTexCoord values (UL, LL, UR, LR) that turn a square texture counter-clockwise by angle radians about
-- its centre; GetPlayerFacing() is 0 facing north and grows counter-clockwise, so it turns an up arrow directly.
function Core.rotatedTexCoords(angle)
    local c, s = math.cos(angle) * 0.5, math.sin(angle) * 0.5
    return 0.5 - c + s, 0.5 - s - c,
        0.5 - c - s, 0.5 - s + c,
        0.5 + c + s, 0.5 + s - c,
        0.5 + c - s, 0.5 + s + c
end

-- The low 32 bits of a UnitGUID string ("0x" + 16 hex digits): a player's guidLow as mod-leeroy sends it.
function Core.guidLow(guid)
    if type(guid) ~= "string" then return nil end
    local low = string.match(guid, "^0[xX]%x%x%x%x%x%x%x%x(%x%x%x%x%x%x%x%x)$")
    if not low then return nil end
    return tonumber(low, 16)
end

-- The nearest zoom step; anything unreadable is 1.
function Core.snapZoom(z)
    local zooms = Core.ZOOMS
    z = tonumber(z)
    if not z then return zooms[1] end
    local best = zooms[1]
    for i = 2, #zooms do
        if math.abs(zooms[i] - z) < math.abs(best - z) then best = zooms[i] end
    end
    return best
end

-- One mouse-wheel notch: delta > 0 zooms in a step, < 0 out, held at 1x and 4x.
function Core.zoomStep(z, delta)
    local zooms = Core.ZOOMS
    z = Core.snapZoom(z)
    local i = 1
    for k = 1, #zooms do
        if zooms[k] == z then i = k end
    end
    if delta > 0 then
        i = i + 1
    elseif delta < 0 then
        i = i - 1
    end
    return zooms[clamp(i, 1, #zooms)]
end

-- The part of the image the map shows at a zoom, centred on (cu, cv) and kept inside the image:
-- { left, top, right, bottom, size } in texture coordinates. No centre means the image's centre.
function Core.viewRect(zoom, cu, cv)
    local zooms = Core.ZOOMS
    local size = 1 / clamp(tonumber(zoom) or 1, zooms[1], zooms[#zooms])
    local half = size / 2
    local left = clamp((cu or 0.5) - half, 0, 1 - size)
    local top = clamp((cv or 0.5) - half, 0, 1 - size)
    return { left = left, top = top, right = left + size, bottom = top + size, size = size }
end

-- An image (u, v) under a view: its place on the map as fractions of the map's width and height from the top-left,
-- and whether it is inside the view.
function Core.toView(rect, u, v)
    local fx, fy = (u - rect.left) / rect.size, (v - rect.top) / rect.size
    return fx, fy, fx >= 0 and fx <= 1 and fy >= 0 and fy <= 1
end

-- "/imm scale <0.5-2>": the scale, or nil when the command is anything else or out of range.
function Core.parseScale(msg)
    if type(msg) ~= "string" then return nil end
    local v = string.match(string.lower(msg), "^%s*scale%s+(%d*%.?%d+)%s*$")
    local n = v and tonumber(v)
    if n and n >= Core.MIN_SCALE and n <= Core.MAX_SCALE then return n end
    return nil
end

InstanceMapMCore = Core
return Core
