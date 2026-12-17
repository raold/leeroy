-- This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
-- AuraBrowser's Core.lua under plain Lua 5.1, nothing from WoW stubbed (Core uses none). From the repository root:
--   lua5.1 modules/mod-leeroy/addon/AuraBrowser/tests/test_core.lua [path/to/Core.lua]
-- Exits 1 when any test fails. Spell ids and names here are made up.
local here = (arg and arg[0] or ""):match("^(.*)[/\\][^/\\]*$") or "."
local Core = dofile((arg and arg[1]) or (here .. "/../Core.lua"))

local tests = {}
local function test(name, fn)
    tests[#tests + 1] = { name = name, fn = fn }
end

local function eq(got, want, what)
    if got ~= want then
        error(string.format("%s: want %s, got %s", what or "value", tostring(want), tostring(got)), 2)
    end
end

local function ids(rows)
    local out = {}
    for i, r in ipairs(rows) do out[i] = r.id end
    return table.concat(out, ",")
end

-- ------------------------------------------------------------------ formatting and flags

test("formatDuration", function()
    eq(Core.formatDuration(nil), "", "nil")
    eq(Core.formatDuration(-1), "permanent", "permanent")
    eq(Core.formatDuration(0), "0s", "zero")
    eq(Core.formatDuration(45), "45s", "seconds")
    eq(Core.formatDuration(60), "1m", "minute")
    eq(Core.formatDuration(90), "1m 30s", "minute and seconds")
    eq(Core.formatDuration(1800), "30m", "half hour")
    eq(Core.formatDuration(3600), "1h", "hour")
    eq(Core.formatDuration(5400), "1h 30m", "hour and minutes")
    eq(Core.formatDuration(12.7), "12s", "fraction floors")
end)

test("hasFlag", function()
    eq(Core.hasFlag(3, Core.FLAG_ARENA), true, "3 has arena")
    eq(Core.hasFlag(3, Core.FLAG_HIDDEN), true, "3 has hidden")
    eq(Core.hasFlag(2, Core.FLAG_ARENA), false, "2 lacks arena")
    eq(Core.hasFlag(0, Core.FLAG_HIDDEN), false, "0 lacks hidden")
    eq(Core.hasFlag(nil, Core.FLAG_ARENA), false, "nil lacks all")
    eq(Core.hasFlag(12, Core.FLAG_CONSUMED), true, "12 is used up")
    eq(Core.hasFlag(12, Core.FLAG_DRAWBACK), true, "12 has a drawback")
    eq(Core.hasFlag(8, Core.FLAG_CONSUMED), false, "8 is not used up")
end)

test("tags: arena, used up, drawback, in that order", function()
    eq(table.concat(Core.tags(0), ","), "", "none")
    eq(table.concat(Core.tags(Core.FLAG_ARENA), ","), "arena", "arena")
    eq(table.concat(Core.tags(Core.FLAG_HIDDEN), ","), "", "hidden is not a tag")
    eq(table.concat(Core.tags(1 + 4 + 8), ","), "arena,used up,drawback", "all three")
    eq(table.concat(Core.tags(8), ","), "drawback", "drawback alone")
end)

test("the class categories sit after Autocast", function()
    eq(Core.CATEGORIES[3].key, "class", "third")
    eq(Core.CATEGORIES[4].key, "cooldowns", "fourth")
    eq(Core.CLASS_CATEGORIES.class, true, "class is listed by class")
    eq(Core.CLASS_CATEGORIES.damage, nil, "stat categories are not")
    eq(Core.CLASS_LABELS.DEATHKNIGHT, "Death Knight", "label")
end)

-- ------------------------------------------------------------------ the command channel

test("encode pads the echo to four digits and wraps", function()
    eq(Core.encode(7, "aura 38688"), "i0007aura 38688", "small")
    eq(Core.encode(12345, "unaura 1"), "i2345unaura 1", "wraps at 10000")
    eq(Core.echo(10000), "0000", "10000 wraps to 0000")
end)

test("parseReply reads every reply kind and drops the server's NUL padding", function()
    local k, e, b = Core.parseReply("a0007\0")
    eq(k, "a", "ack kind"); eq(e, "0007", "ack echo"); eq(b, "", "ack body")
    k, e, b = Core.parseReply("o0007\0")
    eq(k, "o", "ok kind"); eq(b, "", "ok body")
    k, e, b = Core.parseReply("f0012")
    eq(k, "f", "fail kind"); eq(e, "0012", "fail echo")
    k, e, b = Core.parseReply("m0012Spell 999999 not found.")
    eq(k, "m", "message kind"); eq(b, "Spell 999999 not found.", "message body")
end)

test("parseReply ignores anything that is not a reply", function()
    eq(Core.parseReply("x0001"), nil, "unknown kind")
    eq(Core.parseReply("o01"), nil, "short echo")
    eq(Core.parseReply(""), nil, "empty")
    eq(Core.parseReply(nil), nil, "nil")
end)

test("canReach: the server acts on the selection, or on the player without one", function()
    eq(Core.canReach("P", "P", nil), true, "player, nothing selected")
    eq(Core.canReach("P", "P", "P"), true, "player, self selected")
    eq(Core.canReach("P", "P", "X"), false, "player while something else is selected")
    eq(Core.canReach("X", "P", "X"), true, "unit while selected")
    eq(Core.canReach("X", "P", nil), false, "unit, nothing selected")
    eq(Core.canReach(nil, "P", nil), false, "no unit")
end)

-- ------------------------------------------------------------------ autocast

test("recipientKind and autoKey", function()
    eq(Core.recipientKind(true, false), "player", "player")
    eq(Core.recipientKind(false, true), "pet", "pet")
    eq(Core.recipientKind(false, false), "unit", "unit")
    eq(Core.autoKey(38688, "player", "P"), "38688:player", "player key ignores the guid")
    eq(Core.autoKey(38688, "pet", "G1"), "38688:pet", "pet key survives a resummon")
    eq(Core.autoKey(38688, "unit", "0xF1"), "38688:0xF1", "unit key carries the guid")
end)

test("threshold: lead, scaled down for short auras, nil for permanent", function()
    eq(Core.threshold(0, 30), nil, "permanent")
    eq(Core.threshold(nil, 30), nil, "unknown")
    eq(Core.threshold(1800, 30), 30, "long aura uses the lead")
    eq(Core.threshold(20, 30), 4, "20 s aura renews at 4 s")
    eq(Core.threshold(5, 30), 1.5, "very short aura keeps the floor")
    eq(Core.threshold(1, 30), 0.5, "never more than half the aura")
    eq(Core.threshold(1800, 0), 0, "lead 0 renews only once it is gone")
    eq(Core.threshold(1800, nil), Core.DEFAULT_LEAD, "default lead")
end)

test("needsRefresh", function()
    eq(Core.needsRefresh(false, nil, nil, 100, 30), true, "missing")
    eq(Core.needsRefresh(true, 0, 0, 100, 30), false, "permanent and present")
    eq(Core.needsRefresh(true, 1800, 200, 100, 30), false, "100 s left")
    eq(Core.needsRefresh(true, 1800, 130, 100, 30), true, "30 s left")
    eq(Core.needsRefresh(true, 1800, 120, 100, 30), true, "20 s left")
end)

local function view(t)
    local v = { found = true, dead = false, reachable = true, present = false }
    for k, x in pairs(t or {}) do v[k] = x end
    return v
end

test("decide: idle states come first", function()
    local a, s = Core.decide({ paused = true }, view(), 0, 30)
    eq(a, "idle", "paused action"); eq(s, "paused", "paused status")
    a, s = Core.decide({}, view({ found = false }), 0, 30)
    eq(s, "away", "unit not in sight")
    a, s = Core.decide({}, view({ dead = true }), 0, 30)
    eq(s, "dead", "dead unit")
    a, s = Core.decide({}, view({ present = true, duration = 0, expires = 0 }), 0, 30)
    eq(s, "on", "permanent and present")
    a, s = Core.decide({}, view({ present = true, duration = 1800, expires = 500 }), 100, 30)
    eq(s, "on", "plenty left")
end)

test("decide: sends when due and reachable, waits otherwise", function()
    local a, s = Core.decide({}, view(), 100, 30)
    eq(a, "send", "missing and reachable"); eq(s, "sending", "status")
    a, s = Core.decide({}, view({ reachable = false }), 100, 30)
    eq(a, "idle", "unreachable action"); eq(s, "waiting", "unreachable status")
    a, s = Core.decide({ nextTry = 103 }, view(), 100, 30)
    eq(a, "idle", "just sent"); eq(s, "sent", "status after a send")
    a, s = Core.decide({}, view({ present = true, duration = 1800, expires = 120 }), 100, 30)
    eq(a, "send", "renews 20 s before expiry")
end)

test("decide: a hidden aura is sent once and then counted as on", function()
    local e = { hidden = true }
    local a = Core.decide(e, view(), 100, 30)
    eq(a, "send", "first time")
    Core.onSent(e, 100)
    eq(e.unseen, nil, "hidden auras do not count unseen sends")
    Core.onReply(e, true, 100)
    eq(e.applied, true, "an ok marks it applied")
    local a2, s2 = Core.decide(e, view(), 200, 30)
    eq(a2, "idle", "not again"); eq(s2, "on", "status")
    Core.decide(e, view({ found = false }), 300, 30)
    eq(e.applied, false, "out of sight forgets it")
    eq(Core.decide(e, view(), 400, 30), "send", "sent again once back")
end)

test("onSent: a timed aura that never shows pauses after MAX_UNSEEN sends", function()
    local e = {}
    for i = 1, Core.MAX_UNSEEN do Core.onSent(e, i) end
    eq(e.paused, nil, "not yet")
    eq(e.nextTry, Core.MAX_UNSEEN + Core.RETRY_SECONDS, "retry wait")
    Core.onSent(e, 99)
    eq(e.paused, true, "paused"); eq(e.why, "never showed", "why")
end)

test("onSeen resets the counters", function()
    local e = { unseen = 4, fails = 2 }
    Core.onSeen(e)
    eq(e.unseen, 0, "unseen"); eq(e.fails, 0, "fails")
end)

test("onReply: refusals back off, then pause with the server's words", function()
    local e = {}
    Core.onReply(e, false, 10, "Spell 1 is broken.")
    eq(e.fails, 1, "one"); eq(e.nextTry, 10 + Core.FAIL_RETRY_SECONDS, "backs off"); eq(e.paused, nil, "not paused")
    Core.onReply(e, false, 30, "Spell 1 is broken.")
    Core.onReply(e, false, 50, "Spell 1 is broken.")
    eq(e.paused, true, "paused at MAX_FAILS"); eq(e.why, "Spell 1 is broken.", "why")
    local f = { fails = 2 }
    Core.onReply(f, true, 0)
    eq(f.fails, 0, "an ok clears refusals")
end)

test("recipientOf: the unit part of an autocast key", function()
    eq(Core.recipientOf("38688:player"), "player", "player")
    eq(Core.recipientOf("38688:pet"), "pet", "pet")
    eq(Core.recipientOf("38688:0xF130001234"), "0xF130001234", "unit guid")
    eq(Core.recipientOf(Core.autoKey(7, "unit", "0xF1")), "0xF1", "round trip")
end)

test("a used-up aura (charges, an absorb) is put back, never paused as never showed", function()
    -- Presence of Mind on an instant caster: every accepted send is spent before the client looks.
    local e, now, sends = { consumed = true }, 0, 0
    for _ = 1, 200 do
        local action = Core.decide(e, view({ present = false }), now, 30)
        if action == "send" then
            sends = sends + 1
            Core.onSent(e, now)
            Core.onReply(e, true, now + 0.1)
        end
        now = now + 0.25
    end
    eq(e.paused, nil, "still autocasting after 50 s of it being used up at once")
    eq(sends, 13, "one send per RETRY_SECONDS (50 s / 4 s), not one per check")
end)

test("a used-up aura seen between uses keeps going, and spacing holds when it was seen", function()
    local e = { consumed = true }
    eq(Core.decide(e, view(), 0, 30), "send", "missing: send")
    Core.onSent(e, 0)
    Core.onReply(e, true, 0.1)
    Core.onSeen(e)
    local a, s = Core.decide(e, view({ present = false }), 1, 30)
    eq(a, "idle", "used up 1 s later: waits"); eq(s, "sent", "status")
    eq(Core.decide(e, view({ present = false }), Core.RETRY_SECONDS, 30), "send", "then put back")
end)

test("a timed aura that is not consumed still pauses when it never shows", function()
    local e = {}
    for i = 1, Core.MAX_UNSEEN + 1 do
        Core.onSent(e, i * 10)
        Core.onReply(e, true, i * 10)
    end
    eq(e.paused, true, "paused"); eq(e.why, "never showed", "why")
end)

-- ------------------------------------------------------------------ auras that do not stack

local EXDATA = {
    spells = {},
    ex = {
        [101] = "r101 s:mage_armor", [102] = "r101 s:mage_armor", [103] = "s:mage_armor",
        [201] = "g1006 g1010", [202] = "g1006 g1010", [203] = "g1002 g1010", [204] = "g1002",
    },
    groups = { ["s:mage_armor"] = "one mage armor at a time", g1010 = "the server's Blessings group" },
}

test("sharedGroup and groupReason", function()
    eq(Core.sharedGroup(EXDATA, 101, 102), "r101", "two ranks")
    eq(Core.sharedGroup(EXDATA, 101, 103), "s:mage_armor", "two mage armors")
    eq(Core.sharedGroup(EXDATA, 101, 101), nil, "a spell with itself")
    eq(Core.sharedGroup(EXDATA, 101, 201), nil, "unrelated")
    eq(Core.sharedGroup(EXDATA, 101, 999), nil, "not in the data")
    eq(Core.sharedGroup(nil, 101, 102), nil, "no data")
    eq(Core.sharedGroup(EXDATA, 201, 203), "g1010", "blessings from one caster")
    eq(Core.groupReason(EXDATA, "s:mage_armor"), "one mage armor at a time", "labelled")
    eq(Core.groupReason(EXDATA, "r101"), "another rank of the same spell", "rank")
    eq(Core.groupReason(EXDATA, "g77"), "they do not stack", "unlabelled")
end)

test("conflicts: only autocasts on the same unit", function()
    local auto = {
        ["101:player"] = { spell = 101 }, ["103:pet"] = { spell = 103 },
        ["102:0xF1"] = { spell = 102 }, ["201:player"] = { spell = 201 },
    }
    local c = Core.conflicts(EXDATA, auto, "103:player", 103)
    eq(#c, 1, "one on him"); eq(c[1].key, "101:player", "his Ice Armor"); eq(c[1].group, "s:mage_armor", "group")
    eq(#Core.conflicts(EXDATA, auto, "101:player", 101), 0, "itself is no conflict")
    eq(#Core.conflicts(EXDATA, auto, "101:pet", 101), 1, "the pet's Molten Armor")
end)

test("older: the earlier tick gives way, then the lower spell id", function()
    local auto = { a = { spell = 5, added = 100 }, b = { spell = 1, added = 200 },
        c = { spell = 9 }, d = { spell = 3 } }
    local loser, winner = Core.older(auto, "a", "b")
    eq(loser, "a", "earlier tick loses"); eq(winner, "b", "later wins")
    loser = Core.older(auto, "c", "d")
    eq(loser, "d", "no tick times: the lower spell id loses")
    loser = Core.older(auto, "c", "a")
    eq(loser, "c", "an old save without a tick time loses to a ticked one")
end)

test("settle keeps the newest of each clash, per unit", function()
    local auto = {
        ["101:player"] = { spell = 101, added = 10 }, ["102:player"] = { spell = 102, added = 30 },
        ["103:player"] = { spell = 103, added = 20 }, ["101:pet"] = { spell = 101, added = 5 },
        ["201:player"] = { spell = 201, added = 1 }, ["203:player"] = { spell = 203, added = 2 },
        ["204:player"] = { spell = 204, added = 3 },
    }
    local out = Core.settle(EXDATA, auto)
    local got = {}
    for _, d in ipairs(out) do got[#got + 1] = d.loser .. ">" .. d.winner .. "@" .. d.group end
    table.sort(got)
    eq(table.concat(got, " "), "101:player>102:player@r101 103:player>102:player@s:mage_armor "
        .. "203:player>204:player@g1002", "losers (201 stays: the 203 it clashes with is dropped)")
    eq(#Core.settle(EXDATA, { ["101:player"] = { spell = 101 }, ["101:pet"] = { spell = 101 } }), 0,
        "the same aura on two units is fine")
end)

test("settle: a dropped autocast no longer blocks the rest", function()
    -- 203 loses to 204 (g1002); 201 clashes with 203 (g1010) but 203 is gone, so 201 stays.
    local auto = { ["204:player"] = { spell = 204, added = 3 }, ["203:player"] = { spell = 203, added = 2 },
        ["201:player"] = { spell = 201, added = 1 } }
    local out = Core.settle(EXDATA, auto)
    eq(#out, 1, "one loser"); eq(out[1].loser, "203:player", "203")
end)

local function asker(mine, used, data)
    return {
        mine = function(id) return mine[id] == true end,
        used = function(id) return used[id] == true end,
        clash = function(a, b) return Core.sharedGroup(data or {}, a, b) ~= nil end,
    }
end

test("watchSwaps: two of his autocasts swapping places stop after MAX_SWAPS", function()
    local g, ask = {}, asker({ [11] = true, [12] = true }, {})
    local t = 0
    local found
    for i = 1, Core.MAX_SWAPS do
        local gone, came = { 12 }, { 11 }
        if i % 2 == 0 then gone, came = { 11 }, { 12 } end
        found = Core.watchSwaps(g, t, gone, came, ask)
        if i < Core.MAX_SWAPS then eq(#found, 0, "not yet at " .. i) end
        t = t + 4
    end
    eq(#found, 1, "found"); eq(found[1][1], 11, "low"); eq(found[1][2], 12, "high")
end)

test("watchSwaps: pairs across adjacent checks, not further apart than SWAP_GAP", function()
    local g, ask = {}, asker({ [11] = true, [12] = true }, {})
    for i = 0, Core.MAX_SWAPS - 1 do
        Core.watchSwaps(g, i * 10, { 12 }, {}, ask)
        local found = Core.watchSwaps(g, i * 10 + 0.25, {}, { 11 }, ask)
        if i == Core.MAX_SWAPS - 1 then eq(#found, 1, "a quarter second apart still pairs") end
    end
    local h = {}
    for i = 0, 5 do
        Core.watchSwaps(h, i * 10, { 12 }, {}, ask)
        eq(#Core.watchSwaps(h, i * 10 + 1, {}, { 11 }, ask), 0, "a second apart is no swap")
    end
end)

test("watchSwaps: a used-up aura going as another lands is normal", function()
    local g, ask = {}, asker({ [11] = true, [12] = true }, { [12] = true })
    for i = 0, 9 do
        eq(#Core.watchSwaps(g, i * 4, { 12 }, { 11 }, ask), 0, "shield used up as a buff lands, " .. i)
    end
end)

test("watchSwaps: an aura someone else keeps on counts only when the data says they clash", function()
    local data = { ex = { [11] = "s:mage_armor", [50] = "s:mage_armor" } }
    local g, ask = {}, asker({ [11] = true }, {}, data)
    local found
    for i = 0, Core.MAX_SWAPS - 1 do
        found = Core.watchSwaps(g, i * 3, { 50 }, { 11 }, ask)
    end
    eq(#found, 1, "his Molten Armor against a kept Ice Armor"); eq(found[1][1], 11, "low"); eq(found[1][2], 50, "high")
    local h = {}
    for i = 0, 9 do
        eq(#Core.watchSwaps(h, i * 3, { 60 }, { 11 }, ask), 0, "an unrelated foreign aura never counts")
    end
end)

test("watchSwaps: a clash is paired before a coincidence", function()
    local data = { ex = { [11] = "r11", [12] = "r11" } }
    local g, ask = {}, asker({ [11] = true, [12] = true, [13] = true }, {}, data)
    local found
    for i = 0, Core.MAX_SWAPS - 1 do
        found = Core.watchSwaps(g, i * 4, { 13, 12 }, { 11 }, ask)  -- 13 just ran out at the same moment
    end
    eq(#found, 1, "found"); eq(found[1][2], 12, "the clashing rank, not the coincidence")
end)

test("auraChanges: an aura that ran out is not gone early; one that left early is", function()
    local prev = { [1] = 115, [2] = 200, [3] = 0, [4] = 100.5 }
    local gone, came = Core.auraChanges(prev, { [2] = 200, [5] = 130 }, 100)
    eq(table.concat(gone, ","), "1,3", "1 left 15 s early, 3 had no expiry; 4 ran out")
    eq(table.concat(came, ","), "5", "came")
    gone = Core.auraChanges({ [6] = 101.5 }, {}, 100)
    eq(#gone, 1, "a second and a half early is early")
    gone = Core.auraChanges({ [6] = 101 }, {}, 100.1)
    eq(#gone, 0, "within EXPIRY_SLACK it ran out")
    gone, came = Core.auraChanges(nil, { [7] = 0 }, 1)
    eq(#gone, 0, "nothing before"); eq(table.concat(came, ","), "7", "all came")
end)

test("watchSwaps: two compatible auras renewed only once they run out are not a swap", function()
    -- Renew seconds early = 0; Arcane Power and Blood Fury, 15 s each, put back a quarter second after expiry.
    local g, ask = {}, asker({ [11] = true, [12] = true }, {})
    local prev = { [11] = 15, [12] = 15.5 }
    local found = 0
    for cycle = 0, 5 do
        local t = cycle * 15
        local steps = {
            { t + 15, { [12] = t + 15.5 } },                     -- 11 ran out
            { t + 15.25, { [11] = t + 30.25, [12] = t + 15.5 } }, -- 11 back
            { t + 15.5, { [11] = t + 30.25 } },                   -- 12 ran out
            { t + 15.75, { [11] = t + 30.25, [12] = t + 30.75 } }, -- 12 back
        }
        for _, s in ipairs(steps) do
            local gone, came = Core.auraChanges(prev, s[2], s[1])
            found = found + #Core.watchSwaps(g, s[1], gone, came, ask)
            prev = s[2]
        end
    end
    eq(found, 0, "never a swap")
end)

test("watchSwaps: auraChanges still sees a timed aura knocked off early", function()
    local g, ask = {}, asker({ [11] = true, [12] = true }, {})
    local prev, found = { [12] = 1800 }, {}
    for i = 1, Core.MAX_SWAPS do
        local t = i * 4
        local cur = (i % 2 == 1) and { [11] = t + 1800 } or { [12] = t + 1800 }
        local gone, came = Core.auraChanges(prev, cur, t)
        found = Core.watchSwaps(g, t, gone, came, ask)
        prev = cur
    end
    eq(#found, 1, "half-hour buffs swapping every 4 s")
end)

test("watchSwaps: swaps spread over more than SWAP_WINDOW do not add up", function()
    local g, ask = {}, asker({ [11] = true, [12] = true }, {})
    for i = 0, 5 do
        eq(#Core.watchSwaps(g, i * (Core.SWAP_WINDOW / 2 + 1), { 12 }, { 11 }, ask), 0, "slow swap " .. i)
    end
end)

-- ------------------------------------------------------------------ lists

local DATA = {
    spells = {
        [10] = { "Nether Thing", "", "+500% damage (all)", -1, 0 },
        [11] = { "Small Thing", "Rank 1", "+5% damage (fire)", 1800, 1 },
        [20] = { "Power Thing", "", "+2000 spell power", -1, 3 },
        [30] = { "Odd Pick", "", "", 20, 0 },
    },
    order = { damage = { 10, 11 }, power = { 20 } },
}
local PICKS = { { id = 20, note = "spell power, arena keeps it" }, { id = 30, note = "instant casts" } }
local function info(id)
    local s = DATA.spells[id]
    local note
    for _, p in ipairs(PICKS) do if p.id == id then note = p.note end end
    return s and s[1] or "", s and s[3] or "", note
end

test("matches name, summary, note or exact id, case-insensitively", function()
    eq(Core.matches("", 1, "A", "", nil), true, "empty query")
    eq(Core.matches("nether", 10, "Nether Thing", "", nil), true, "name")
    eq(Core.matches("FIRE", 11, "Small Thing", "+5% damage (fire)", nil), true, "summary")
    eq(Core.matches("instant", 30, "Odd Pick", "", "instant casts"), true, "note")
    eq(Core.matches("30", 30, "Odd Pick", "", nil), true, "id")
    eq(Core.matches("3", 30, "Odd Pick", "", nil), false, "partial id is not a match")
    eq(Core.matches("+5%", 11, "Small Thing", "+5% damage", nil), true, "pattern characters are plain")
end)

test("buildList: categories keep the catalog's order, picks keep theirs", function()
    eq(ids(Core.buildList(DATA, PICKS, {}, "damage", "", info)), "10,11", "damage")
    eq(ids(Core.buildList(DATA, PICKS, {}, "power", "", info)), "20", "power")
    eq(ids(Core.buildList(DATA, PICKS, {}, "picks", "", info)), "20,30", "picks")
    eq(ids(Core.buildList(DATA, PICKS, {}, "crit", "", info)), "", "empty category")
    eq(ids(Core.buildList(nil, PICKS, {}, "damage", "", info)), "", "no catalog")
end)

test("buildList: a query searches everything, sorted by name", function()
    eq(ids(Core.buildList(DATA, PICKS, {}, "power", "thing", info)), "10,20,11", "by name")
    eq(ids(Core.buildList(DATA, PICKS, {}, "damage", "instant", info)), "30", "pick note")
    eq(ids(Core.buildList(DATA, PICKS, {}, "damage", "nothing like it", info)), "", "no match")
end)

test("buildList: the Autocast tab lists each autocast by spell then recipient", function()
    local auto = {
        ["20:player"] = { spell = 20, kind = "player", name = "Rabbi" },
        ["10:pet"] = { spell = 10, kind = "pet", name = "Water Elemental" },
        ["10:0xF1"] = { spell = 10, kind = "unit", guid = "0xF1", name = "Bot" },
    }
    local rows = Core.buildList(DATA, PICKS, auto, "auto", "", info)
    eq(#rows, 3, "count")
    eq(rows[1].auto, "10:0xF1", "Nether Thing on Bot first")
    eq(rows[2].auto, "10:pet", "then on Water Elemental")
    eq(rows[3].auto, "20:player", "then Power Thing")
end)

test("buildList: the class categories put his class first, the catalog's order otherwise", function()
    local data = {
        spells = {
            [1] = { "Battle Shout", "", "", 120, 0, "WARRIOR" }, [2] = { "Ice Armor", "", "", 1800, 0, "MAGE" },
            [3] = { "Inner Fire", "", "", 1800, 4, "PRIEST" }, [4] = { "Molten Armor", "", "", 1800, 0, "MAGE" },
            [5] = { "Arcane Power", "", "", 15, 8, "MAGE" }, [6] = { "Berserking", "", "", 10, 0, "RACIAL" },
        },
        order = { class = { 2, 4, 3, 1 }, cooldowns = { 5, 6 } },
    }
    eq(ids(Core.buildList(data, {}, {}, "class", "", info, "PRIEST")), "3,2,4,1", "a priest sees Inner Fire first")
    eq(ids(Core.buildList(data, {}, {}, "class", "", info, "WARRIOR")), "1,2,4,3", "a warrior")
    eq(ids(Core.buildList(data, {}, {}, "class", "", info, nil)), "2,4,3,1", "no class known")
    eq(ids(Core.buildList(data, {}, {}, "cooldowns", "", info, "MAGE")), "5,6", "cooldowns")
    eq(ids(Core.buildList(DATA, {}, {}, "class", "", info, "MAGE")), "", "an old catalog without class lists")
end)

test("countAutos: empty list", function()
    local c = Core.countAutos({})
    eq(c.total, 0, "total")
    eq(c.player, 0, "player")
    eq(c.pet, 0, "pet")
    eq(#c.others, 0, "others")
    eq(Core.stopAllPrompt(c), nil, "nothing to ask about")
end)

test("countAutos: self only", function()
    local c = Core.countAutos({
        ["10:player"] = { spell = 10, kind = "player" },
        ["20:player"] = { spell = 20, kind = "player" },
    })
    eq(c.total, 2, "total")
    eq(c.player, 2, "player")
    eq(c.pet, 0, "pet")
    eq(#c.others, 0, "others")
    eq(Core.stopAllPrompt(c), "Stop all 2 autocasts (2 on you)?", "prompt")
end)

test("countAutos: self, pet and two others by name", function()
    local c = Core.countAutos({
        ["10:player"] = { spell = 10, kind = "player" },
        ["20:player"] = { spell = 20, kind = "player" },
        ["10:pet"] = { spell = 10, kind = "pet" },
        ["10:0xA"] = { spell = 10, kind = "unit", guid = "0xA", name = "Zed" },
        ["20:0xA"] = { spell = 20, kind = "unit", guid = "0xA", name = "Zed" },
        ["10:0xB"] = { spell = 10, kind = "unit", guid = "0xB", name = "Amy" },
    })
    eq(c.total, 6, "total")
    eq(c.player, 2, "player")
    eq(c.pet, 1, "pet")
    eq(#c.others, 2, "two others")
    eq(c.others[1].name, "Amy", "sorted by name")
    eq(c.others[1].n, 1, "Amy count")
    eq(c.others[2].name, "Zed", "Zed")
    eq(c.others[2].n, 2, "Zed count")
    eq(Core.stopAllPrompt(c), "Stop all 6 autocasts (2 on you, 1 on your pet, 1 on Amy, 2 on Zed)?", "prompt")
end)

test("countAutos: one autocast reads singular; an unnamed unit is ?", function()
    eq(Core.stopAllPrompt(Core.countAutos({ ["10:pet"] = { spell = 10, kind = "pet" } })),
        "Stop all 1 autocast (1 on your pet)?", "pet")
    local c = Core.countAutos({ ["10:0xA"] = { spell = 10, kind = "unit", guid = "0xA" } })
    eq(c.others[1].name, "?", "unnamed")
end)

test("countAutos: does not modify its input", function()
    local auto = {
        ["10:player"] = { spell = 10, kind = "player" },
        ["10:0xA"] = { spell = 10, kind = "unit", guid = "0xA", name = "Zed" },
    }
    Core.countAutos(auto)
    local n = 0
    for _ in pairs(auto) do n = n + 1 end
    eq(n, 2, "entries")
    eq(auto["10:0xA"].name, "Zed", "entry kept")
    eq(auto["10:player"].kind, "player", "entry kept")
end)

-- ------------------------------------------------------------------ run

local failed = 0
for _, t in ipairs(tests) do
    local ok, err = pcall(t.fn)
    if ok then
        print("ok   " .. t.name)
    else
        failed = failed + 1
        print("FAIL " .. t.name .. ": " .. tostring(err))
    end
end
print(string.format("%d tests, %d failed", #tests, failed))
os.exit(failed == 0 and 0 or 1)
