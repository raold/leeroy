-- This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
-- InstanceMapM's Core.lua under plain Lua 5.1, nothing from WoW stubbed (Core uses none). From the repository root:
--   lua5.1 modules/mod-leeroy/addon/InstanceMapM/tests/test_core.lua [path/to/Core.lua]
-- Exits 1 when any test fails. All coordinates here are made up.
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

local function near(got, want, what)
    if type(got) ~= "number" or math.abs(got - want) > 1e-9 then
        error(string.format("%s: want %.12g, got %s", what or "value", want, tostring(got)), 2)
    end
end

local function nearAll(got, want, what)
    eq(#got, #want, (what or "values") .. " count")
    for i = 1, #want do
        near(got[i], want[i], (what or "values") .. "[" .. i .. "]")
    end
end

local function region(minX, maxX, minY, maxY, minZ, maxZ)
    return { tex = "t", minX = minX, maxX = maxX, minY = minY, maxY = maxY, minZ = minZ, maxZ = maxZ }
end

-- parse

test("parse P", function()
    local p = Core.parse("P 17 409 1073.3 -488.8 -102.0")
    eq(p.kind, "P", "kind")
    eq(p.tick, 17, "tick")
    eq(p.mapId, 409, "mapId")
    near(p.x, 1073.3, "x")
    near(p.y, -488.8, "y")
    near(p.z, -102.0, "z")
end)

test("parse P at the uint32 edge and with plain integers", function()
    local p = Core.parse("P 4294967295 0 0.0 -5 12")
    eq(p.tick, 4294967295, "tick")
    eq(p.mapId, 0, "mapId")
    near(p.x, 0, "x")
    near(p.y, -5, "y")
    near(p.z, 12, "z")
end)

test("parse G with members, dead flags and several entries", function()
    local g = Core.parse("G 17 77,1070.0,-490.0,0;78,1100.0,-500.0,1;4294967295,0.0,0.0,0")
    eq(g.kind, "G", "kind")
    eq(g.tick, 17, "tick")
    eq(#g.members, 3, "members")
    eq(g.members[1].guid, 77, "guid 1")
    near(g.members[1].x, 1070.0, "x 1")
    near(g.members[1].y, -490.0, "y 1")
    eq(g.members[1].dead, false, "dead 1")
    eq(g.members[2].guid, 78, "guid 2")
    eq(g.members[2].dead, true, "dead 2")
    eq(g.members[3].guid, 4294967295, "guid 3")
end)

test("parse refuses malformed bodies", function()
    local bad = {
        "", "P", "P ", "G", "G ", "X 1 2", "p 1 409 1.0 2.0 3.0", " P 1 409 1.0 2.0 3.0",
        "P 1 409 1.0 2.0", "P 1 409 1.0 2.0 3.0 4.0", "P 1 409 1.0 2.0 3.0 ", "P 1 409 1.0  2.0 3.0",
        "P x 409 1.0 2.0 3.0", "P -1 409 1.0 2.0 3.0", "P 1.5 409 1.0 2.0 3.0", "P 1 409 1,0 2.0 3.0",
        "P 1 409 nan 2.0 3.0", "P 1 409 inf 2.0 3.0", "P 1 409 1e3 2.0 3.0", "P 1 409 0x10 2.0 3.0",
        "P 1 409 .5 2.0 3.0", "P 1 409 5. 2.0 3.0", "P 1 409 +1.0 2.0 3.0", "P 4294967296 409 1.0 2.0 3.0",
        "P 1 409 1.0 2.0 3.0\r", "P\t1 409 1.0 2.0 3.0",
        "G 1", "G 1 ", "G x 5,1.0,2.0,0", "G 1 5,1.0,2.0", "G 1 5,1.0,2.0,2", "G 1 5,1.0,2.0,0,1",
        "G 1 5,1.0,2.0,0;", "G 1 ;5,1.0,2.0,0", "G 1 5,1.0,2.0,0;;6,1.0,2.0,0", "G 1 5,1.0,2.0,0 6,1.0,2.0,0",
        "G 1 -5,1.0,2.0,0", "G 1 5,1.0,abc,0", "G 1 4294967296,1.0,2.0,0", "G 1 5,1.0,2.0,0;6,1.0,2.0,x",
    }
    for i = 1, #bad do
        eq(Core.parse(bad[i]), nil, "parse(" .. string.format("%q", bad[i]) .. ")")
    end
    eq(Core.parse(nil), nil, "parse(nil)")
    eq(Core.parse(17), nil, "parse(17)")
end)

-- tick assembly

test("a P starts its tick and the G of that tick add members", function()
    local feed = Core.newFeed()
    eq(Core.feed(feed, Core.parse("P 5 409 1.0 2.0 3.0"), 100), true, "P 5")
    eq(feed.tick, 5, "tick")
    near(feed.self.x, 1.0, "self x")
    eq(feed.time, 100, "time")
    eq(#feed.members, 0, "members after P")
    eq(Core.feed(feed, Core.parse("G 5 10,1.0,1.0,0;11,2.0,2.0,1"), 100), true, "G 5 a")
    eq(Core.feed(feed, Core.parse("G 5 12,3.0,3.0,0"), 100), true, "G 5 b")
    eq(#feed.members, 3, "members of tick 5")
    eq(feed.members[3].guid, 12, "third member")
end)

test("an old tick's G arriving late is dropped and the next P starts empty", function()
    local feed = Core.newFeed()
    Core.feed(feed, Core.parse("P 5 409 1.0 2.0 3.0"), 100)
    Core.feed(feed, Core.parse("G 5 10,1.0,1.0,0;11,2.0,2.0,0"), 100)
    eq(Core.feed(feed, Core.parse("P 6 409 4.0 5.0 6.0"), 100.5), true, "P 6")
    eq(#feed.members, 0, "tick 5 members dropped at P 6")
    eq(Core.feed(feed, Core.parse("G 5 12,3.0,3.0,0"), 100.5), false, "late G 5")
    eq(#feed.members, 0, "late G 5 not added")
    eq(Core.feed(feed, Core.parse("G 7 13,3.0,3.0,0"), 100.5), false, "G of a tick not started")
    eq(Core.feed(feed, Core.parse("G 6 11,2.5,2.5,1"), 100.5), true, "G 6")
    eq(#feed.members, 1, "tick 6 members")
    eq(feed.members[1].guid, 11, "tick 6 member")
    eq(feed.members[1].dead, true, "tick 6 member dead")
    near(feed.self.z, 6.0, "self z of tick 6")
end)

test("a G before any P, a nil record and a malformed body change nothing", function()
    local feed = Core.newFeed()
    eq(Core.feed(feed, Core.parse("G 1 10,1.0,1.0,0"), 1), false, "G first")
    eq(Core.feed(feed, nil, 1), false, "nil")
    eq(Core.feed(feed, Core.parse("P 1 409 x 2.0 3.0"), 1), false, "malformed P")
    eq(feed.self, nil, "no self")
    eq(#feed.members, 0, "no members")
end)

test("a raid of 39 others split over several G of one tick all arrive", function()
    local feed = Core.newFeed()
    Core.feed(feed, Core.parse("P 9 409 1.0 2.0 3.0"), 1)
    local guid = 1000
    for _ = 1, 4 do
        local entries = {}
        for _ = 1, 10 do
            if guid < 1039 then
                entries[#entries + 1] = guid .. ",-1234.5,-1234.5,0"
                guid = guid + 1
            end
        end
        eq(Core.feed(feed, Core.parse("G 9 " .. table.concat(entries, ";")), 1), true, "G 9")
    end
    eq(#feed.members, 39, "members")
    eq(feed.members[39].guid, 1038, "last member")
end)

-- which picture to use

test("M uses this map only on a fresh P for a mapped instance", function()
    local data = { [409] = { name = "A", regions = { region(0, 100, 0, 100, 0, 10) } }, [600] = { regions = {} } }
    local feed = Core.newFeed()
    eq(Core.useOurMap(feed, data, 10), false, "no P yet")
    Core.feed(feed, Core.parse("P 1 409 1.0 2.0 3.0"), 10)
    eq(Core.useOurMap(feed, data, 10), true, "just now")
    eq(Core.useOurMap(feed, data, 15), true, "5 s old")
    eq(Core.useOurMap(feed, data, 15.01), false, "over 5 s old")
    eq(Core.useOurMap(feed, nil, 10), false, "no MapData.lua")
    Core.feed(feed, Core.parse("P 2 631 1.0 2.0 3.0"), 20)
    eq(Core.useOurMap(feed, data, 20), false, "a map without a picture (a WotLK instance)")
    Core.feed(feed, Core.parse("P 3 600 1.0 2.0 3.0"), 30)
    eq(Core.useOurMap(feed, data, 30), false, "an entry with no regions")
end)

test("a map frame was open when shown, or hidden in the same frame (by the world map's own CloseAllWindows)", function()
    eq(Core.wasOpen(true, nil, 10), true, "shown")
    eq(Core.wasOpen(true, 9, 10), true, "shown, hidden before")
    eq(Core.wasOpen(false, 10, 10), true, "hidden this frame")
    eq(Core.wasOpen(false, 9.98, 10), false, "hidden a frame earlier (Escape, then M)")
    eq(Core.wasOpen(false, nil, 10), false, "never shown")
end)

test("position lost after 3 seconds without a P", function()
    local feed = Core.newFeed()
    eq(Core.positionLost(feed, 0), true, "no P yet")
    Core.feed(feed, Core.parse("P 1 409 1.0 2.0 3.0"), 50)
    eq(Core.positionLost(feed, 52.5), false, "2.5 s")
    eq(Core.positionLost(feed, 53), false, "3 s")
    eq(Core.positionLost(feed, 53.1), true, "3.1 s")
end)

-- regions

test("two wings: each point picks its own wing, a point outside both the nearest", function()
    local regions = { region(0, 500, 0, 500, 0, 50), region(1000, 1300, -800, -500, 0, 50) }
    eq(Core.pickRegion(regions, 250, 250, 10), 1, "in wing 1")
    eq(Core.pickRegion(regions, 1100, -600, 10), 2, "in wing 2")
    eq(Core.pickRegion(regions, 1350, -650, 10), 2, "just past wing 2")
    eq(Core.pickRegion(regions, -20, 600, 10), 1, "just past wing 1")
    eq(Core.pickRegion(regions, 500, 0, 10), 1, "on wing 1's corner")
end)

test("stacked z ranges: the one whose z range holds him, with slack", function()
    local regions = { region(0, 100, 0, 100, 0, 10), region(0, 100, 0, 100, 30, 40) }
    eq(Core.pickRegion(regions, 50, 50, 5), 1, "low floor")
    eq(Core.pickRegion(regions, 50, 50, 35), 2, "high floor")
    eq(Core.pickRegion(regions, 50, 50, 14), 1, "4 yd above the low floor")
    eq(Core.pickRegion(regions, 50, 50, 27), 2, "3 yd below the high floor")
    eq(Core.pickRegion(regions, 50, 50, 20), 1, "halfway: lowest index")
    eq(Core.pickRegion(regions, 50, 50, 100), 2, "far above both")
end)

test("a small wing's square inside a big one: the small wing when z fits, else the big one", function()
    local regions = { region(-700, 1400, -1000, 1100, -120, 230), region(-400, -320, 430, 510, 110, 230) }
    eq(Core.pickRegion(regions, -360, 470, 150), 2, "inside the small square")
    eq(Core.pickRegion(regions, -360, 470, 0), 1, "under the small wing")
    eq(Core.pickRegion(regions, -300, 470, 150), 1, "beside it")
end)

test("no regions gives nil", function()
    eq(Core.pickRegion({}, 1, 2, 3), nil, "empty")
    eq(Core.pickRegion(nil, 1, 2, 3), nil, "nil")
end)

-- world to image

test("UV of the extent's corners and centre", function()
    local r = region(100, 300, -50, 150, 0, 10)
    local u, v = Core.worldToUV(r, 300, 150)
    near(u, 0, "north-west u") near(v, 0, "north-west v")
    u, v = Core.worldToUV(r, 300, -50)
    near(u, 1, "north-east u") near(v, 0, "north-east v")
    u, v = Core.worldToUV(r, 100, 150)
    near(u, 0, "south-west u") near(v, 1, "south-west v")
    u, v = Core.worldToUV(r, 100, -50)
    near(u, 1, "south-east u") near(v, 1, "south-east v")
    u, v = Core.worldToUV(r, 200, 50)
    near(u, 0.5, "centre u") near(v, 0.5, "centre v")
    u, v = Core.worldToUV(r, 250, 100)
    near(u, 0.25, "north of centre, west u") near(v, 0.25, "north of centre, west v")
end)

test("the Contract B example loads and its region is usable", function()
    local text = table.concat({
        "-- generated by modules/mod-leeroy/tools/instance_maps.py; do not edit",
        "InstanceMapMData = {",
        "  [409] = {",
        '    name = "Molten Core",',
        "    regions = {",
        '      { tex = "Interface\\\\AddOns\\\\InstanceMapM\\\\Maps\\\\409-1", minX = 480.0, maxX = 1350.0,',
        "        minY = -1270.0, maxY = -400.0, minZ = -233.0, maxZ = 40.0 },",
        "    },",
        '    bosses = { { name = "Lucifron", x = 1, y = 2, region = 1 } },',
        "  },",
        "}",
    }, "\n")
    local chunk = assert(loadstring(text, "=MapData.lua"))
    chunk()
    local m = InstanceMapMData[409]
    eq(m.name, "Molten Core", "name")
    eq(m.regions[1].tex, "Interface\\AddOns\\InstanceMapM\\Maps\\409-1", "tex")
    eq(Core.pickRegion(m.regions, 915, -835, -100), 1, "region")
    local u, v = Core.worldToUV(m.regions[1], 915, -835)
    near(u, 0.5, "u") near(v, 0.5, "v")
    eq(m.bosses[1].region, 1, "boss region")
    InstanceMapMData = nil
end)

-- arrow rotation

test("rotation at 0 is the plain texture", function()
    nearAll({ Core.rotatedTexCoords(0) }, { 0, 0, 0, 1, 1, 0, 1, 1 }, "angle 0")
end)

test("rotation at pi/2 turns it a quarter counter-clockwise (an up arrow points west)", function()
    -- the screen's top-left shows the texture's top-right, its bottom-left the texture's top-left
    nearAll({ Core.rotatedTexCoords(math.pi / 2) }, { 1, 0, 0, 0, 1, 1, 0, 1 }, "angle pi/2")
    nearAll({ Core.rotatedTexCoords(math.pi) }, { 1, 1, 1, 0, 0, 1, 0, 0 }, "angle pi")
    nearAll({ Core.rotatedTexCoords(2 * math.pi) }, { 0, 0, 0, 1, 1, 0, 1, 1 }, "angle 2 pi")
end)

-- guids

test("guid low from UnitGUID strings", function()
    eq(Core.guidLow("0x0000000000000077"), 119, "0x77")
    eq(Core.guidLow("0x00000000ABCDEF01"), 2882400001, "upper case")
    eq(Core.guidLow("0x00000000abcdef01"), 2882400001, "lower case")
    eq(Core.guidLow("0x00000000FFFFFFFF"), 4294967295, "max")
    eq(Core.guidLow("0x0000000100000005"), 5, "only the low 32 bits")
    local bad = { "", "77", "0x77", "0x000000000000077", "0x00000000000000770", "0x00000000000000GG", "000000000000000077" }
    for i = 1, #bad do
        eq(Core.guidLow(bad[i]), nil, "guidLow(" .. bad[i] .. ")")
    end
    eq(Core.guidLow(nil), nil, "nil")
end)

-- zoom and view

test("zoom steps from 1x to 4x, held at both ends", function()
    eq(Core.zoomStep(1, 1), 1.5, "1 in")
    eq(Core.zoomStep(1.5, 1), 2, "1.5 in")
    eq(Core.zoomStep(2, 1), 3, "2 in")
    eq(Core.zoomStep(3, 1), 4, "3 in")
    eq(Core.zoomStep(4, 1), 4, "4 in")
    eq(Core.zoomStep(4, -1), 3, "4 out")
    eq(Core.zoomStep(1, -1), 1, "1 out")
    eq(Core.zoomStep(2, 0), 2, "no delta")
    eq(Core.zoomStep(nil, 1), 1.5, "nil in")
end)

test("a saved zoom snaps to a step", function()
    eq(Core.snapZoom(2.4), 2, "2.4")
    eq(Core.snapZoom(2.6), 3, "2.6")
    eq(Core.snapZoom("3"), 3, "string")
    eq(Core.snapZoom(9), 4, "too big")
    eq(Core.snapZoom(0.2), 1, "too small")
    eq(Core.snapZoom(nil), 1, "nil")
    eq(Core.snapZoom("x"), 1, "junk")
end)

test("view rectangle: whole image at 1x, centred on him when zoomed, clamped to the image", function()
    local r = Core.viewRect(1, 0.9, 0.1)
    nearAll({ r.left, r.top, r.right, r.bottom, r.size }, { 0, 0, 1, 1, 1 }, "1x")
    r = Core.viewRect(2, 0.5, 0.5)
    nearAll({ r.left, r.top, r.right, r.bottom, r.size }, { 0.25, 0.25, 0.75, 0.75, 0.5 }, "2x centre")
    r = Core.viewRect(4, 0.6, 0.3)
    nearAll({ r.left, r.top, r.right, r.bottom }, { 0.475, 0.175, 0.725, 0.425 }, "4x inside")
    r = Core.viewRect(4, 0.05, 0.95)
    nearAll({ r.left, r.top, r.right, r.bottom }, { 0, 0.75, 0.25, 1 }, "4x bottom-left corner")
    r = Core.viewRect(2, 1.3, -0.2)
    nearAll({ r.left, r.top, r.right, r.bottom }, { 0.5, 0, 1, 0.5 }, "2x centre beyond the image")
    r = Core.viewRect(8, 0.5, 0.5)
    near(r.size, 0.25, "zoom held at 4x")
    r = Core.viewRect(nil, nil, nil)
    near(r.size, 1, "defaults")
end)

test("world to map position under a zoomed view, markers outside it hidden", function()
    local reg = region(0, 400, 0, 400, 0, 10)
    local cu, cv = Core.worldToUV(reg, 300, 300) -- him: u 0.25, v 0.25
    local rect = Core.viewRect(2, cu, cv)       -- 0..0.5 both ways (clamped)
    local fx, fy, inside = Core.toView(rect, cu, cv)
    near(fx, 0.5, "him x") near(fy, 0.5, "him y") eq(inside, true, "him inside")
    local bu, bv = Core.worldToUV(reg, 350, 380) -- a boss near the top-left corner
    fx, fy, inside = Core.toView(rect, bu, bv)
    near(fx, 0.1, "boss x") near(fy, 0.25, "boss y") eq(inside, true, "boss inside")
    local mu, mv = Core.worldToUV(reg, 50, 50) -- a member far south-east
    fx, fy, inside = Core.toView(rect, mu, mv)
    near(fx, 1.75, "member x") near(fy, 1.75, "member y") eq(inside, false, "member hidden")
    fx, fy, inside = Core.toView(rect, 0.5, 0)
    eq(inside, true, "the view's edge counts as inside")
    rect = Core.viewRect(4, 0.95, 0.95)
    fx, fy, inside = Core.toView(rect, 0.95, 0.95)
    near(fx, 0.8, "clamped view: him off centre x") near(fy, 0.8, "clamped view: him off centre y")
end)

-- slash command

test("/imm scale accepts 0.5 to 2", function()
    eq(Core.parseScale("scale 1.5"), 1.5, "1.5")
    eq(Core.parseScale("scale 0.5"), 0.5, "0.5")
    eq(Core.parseScale("scale 2"), 2, "2")
    eq(Core.parseScale("  SCALE   1  "), 1, "case and spaces")
    eq(Core.parseScale("scale .75"), 0.75, ".75")
    local bad = { "scale 2.1", "scale 0.4", "scale", "scale x", "scale 1 2", "zoom 1", "", "scale -1", "scale 1e0" }
    for i = 1, #bad do
        eq(Core.parseScale(bad[i]), nil, "parseScale(" .. bad[i] .. ")")
    end
    eq(Core.parseScale(nil), nil, "nil")
end)

local passed, failed = 0, 0
for i = 1, #tests do
    local ok, err = pcall(tests[i].fn)
    if ok then
        passed = passed + 1
    else
        failed = failed + 1
        print("FAIL " .. tests[i].name .. ": " .. tostring(err))
    end
end
print(string.format("%d passed, %d failed (%s)", passed, failed, _VERSION))
if failed > 0 then os.exit(1) end
