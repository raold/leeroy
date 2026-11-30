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
