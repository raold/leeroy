-- This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
-- LeeroyFixes.lua under plain Lua 5.1, with the few client globals it uses stubbed. From the repository root:
--   lua5.1 modules/mod-leeroy/addon/LeeroyFixes/tests/test_fixes.lua [path/to/LeeroyFixes.lua]
-- Exits 1 when any test fails.
local here = (arg and arg[0] or ""):match("^(.*)[/\\][^/\\]*$") or "."
local path = (arg and arg[1]) or (here .. "/../LeeroyFixes.lua")

local tests = {}
local function test(name, fn)
    tests[#tests + 1] = { name = name, fn = fn }
end

local function eq(got, want, what)
    if got ~= want then
        error(string.format("%s: want %s, got %s", what or "value", tostring(want), tostring(got)), 2)
    end
end

-- Runs the addon the way the client does: Blizzard's UI is loaded, nobody is logged in yet.
local function load(opts)
    local ui = { barUpdates = 0, auraCalls = 0, frames = {} }

    local function frame()
        local f = { events = {}, scripts = {} }
        function f:RegisterEvent(e) self.events[e] = true end
        function f:UnregisterEvent(e) self.events[e] = nil end
        function f:IsEventRegistered(e) return self.events[e] end
        function f:SetScript(kind, fn) self.scripts[kind] = fn end
        function f:GetScript(kind) return self.scripts[kind] end
        ui.frames[#ui.frames + 1] = f
        return f
    end

    function ui.fire(event, ...)
        for _, f in ipairs(ui.frames) do
            if f.events[event] and f.scripts.OnEvent then
                f.scripts.OnEvent(f, event, ...)
            end
        end
    end

    for _, name in ipairs({ "LFDQueueFrameCooldownFrame", "LFDQueueFrameRandomCooldownFrame" }) do
        _G[name] = nil
        if opts.cooldownFrames then
            local f = frame()
            f:RegisterEvent("UNIT_AURA")
            f:SetScript("OnEvent", function(_, _, unit)
                strsub(unit, 1, 5)
                ui.auraCalls = ui.auraCalls + 1
            end)
            _G[name] = f
        end
    end

    strsub = string.sub
    CreateFrame = frame
    GetAccountExpansionLevel = function() return opts.expansion or 2 end
    MAX_PLAYER_LEVEL_TABLE = { [0] = 60, [1] = 70, [2] = opts.wrathCap or 80 }
    MAX_PLAYER_LEVEL = MAX_PLAYER_LEVEL_TABLE[GetAccountExpansionLevel()] or 80
    if opts.noWrathEntry then
        MAX_PLAYER_LEVEL_TABLE[2] = nil
    end
    ReputationWatchBar_Update = function()
        ui.barUpdates = ui.barUpdates + 1
        ui.capAtUpdate = MAX_PLAYER_LEVEL
    end
    dofile(path)
    return ui
end

-- ------------------------------------------------------------------ the level cap

test("a Wrath account's cap is 90", function()
    load({})
    eq(MAX_PLAYER_LEVEL_TABLE[2], 90, "table")
    eq(MAX_PLAYER_LEVEL, 90, "cap")
end)

test("a lower expansion keeps its own cap", function()
    load({ expansion = 1 })
    eq(MAX_PLAYER_LEVEL, 70, "cap")
    eq(MAX_PLAYER_LEVEL_TABLE[0], 60, "classic")
    eq(MAX_PLAYER_LEVEL_TABLE[1], 70, "outland")
end)

test("a higher cap is never lowered", function()
    load({ wrathCap = 100 })
    eq(MAX_PLAYER_LEVEL_TABLE[2], 100, "table")
    eq(MAX_PLAYER_LEVEL, 100, "cap")
end)

test("the bar is redrawn once, at login, with the new cap", function()
    local ui = load({})
    eq(ui.barUpdates, 0, "before login")
    ui.fire("PLAYER_LOGIN")
    eq(ui.barUpdates, 1, "after login")
    eq(ui.capAtUpdate, 90, "cap when redrawn")
    ui.fire("PLAYER_LEVEL_UP", 84)
    eq(ui.barUpdates, 1, "Blizzard's own bar handles a level-up")
end)

test("an expansion the table doesn't list keeps the client's cap", function()
    load({ expansion = 3 })
    eq(MAX_PLAYER_LEVEL, 80, "cap")
    eq(MAX_PLAYER_LEVEL_TABLE[2], 90, "table")
end)

test("a table without a Wrath entry gets one", function()
    load({ noWrathEntry = true })
    eq(MAX_PLAYER_LEVEL_TABLE[2], 90, "table")
    eq(MAX_PLAYER_LEVEL, 90, "cap")
end)

test("login raises nothing when the bar's function is missing", function()
    local ui = load({})
    ReputationWatchBar_Update = nil
    ui.fire("PLAYER_LOGIN")
    eq(ui.barUpdates, 0, "updates")
end)

-- ------------------------------------------------------------------ UNIT_AURA

test("UNIT_AURA without a unit never reaches the finder's frames", function()
    local ui = load({ cooldownFrames = true })
    ui.fire("UNIT_AURA", nil)
    eq(ui.auraCalls, 0, "no unit")
    ui.fire("UNIT_AURA", "party1")
    eq(ui.auraCalls, 2, "both frames")
end)

test("the cap is raised without the finder's frames", function()
    load({ cooldownFrames = false })
    eq(MAX_PLAYER_LEVEL, 90, "cap")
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
