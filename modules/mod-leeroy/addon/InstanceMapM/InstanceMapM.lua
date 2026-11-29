-- This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
-- M in a dungeon or raid. When mod-leeroy has just sent his position (LIM1 addon whispers, the instance-map plan's
-- Contract A) on an instance MapData.lua has a floor plan of, M opens that plan with his arrow, his group and the
-- bosses. Otherwise as before: Atlas on an instance the client has no map levels for, else the normal world map.
local Core = InstanceMapMCore
local ADDON = "InstanceMapM"
local PREFIX = "LIM1"
local MAP_SIZE = 520 -- the frame is 540 x 560 at scale 1; /imm scale resizes it
local ARROW_TEXTURE = "Interface\\Minimap\\MinimapArrow"
local SKULL_TEXTURE = "Interface\\TargetingFrame\\UI-RaidTargetingIcon_8"

local feed = Core.newFeed()
local db = { scale = 1, zoom = 1 } -- InstanceMapMDB once ADDON_LOADED has run
local current = {}                 -- what the frame draws: mapId, region (its index) and r (the region)
local hiddenAt, atlasHiddenAt      -- GetTime() of the last hide of this frame and of Atlas (Core.wasOpen)

local function mapData()
    if type(InstanceMapMData) == "table" then return InstanceMapMData end
    return nil
end

local function say(text)
    DEFAULT_CHAT_FRAME:AddMessage("|cff33ff99InstanceMapM|r: " .. text)
end

-- the frame

local frame = CreateFrame("Frame", "InstanceMapMFrame", UIParent)
frame:SetWidth(MAP_SIZE + 20)
frame:SetHeight(MAP_SIZE + 40)
frame:SetPoint("CENTER")
frame:SetFrameStrata("HIGH")
frame:SetToplevel(true)
frame:SetClampedToScreen(true)
frame:SetMovable(true)
frame:EnableMouse(true)
frame:RegisterForDrag("LeftButton")
frame:SetBackdrop({
    bgFile = "Interface\\Tooltips\\UI-Tooltip-Background",
    edgeFile = "Interface\\Tooltips\\UI-Tooltip-Border",
    tile = true, tileSize = 16, edgeSize = 16,
    insets = { left = 4, right = 4, top = 4, bottom = 4 },
})
frame:SetBackdropColor(0, 0, 0, 0.9)
frame:Hide()
table.insert(UISpecialFrames, "InstanceMapMFrame")

local title = frame:CreateFontString(nil, "OVERLAY", "GameFontNormal")
title:SetPoint("TOP", 0, -10)

local close = CreateFrame("Button", nil, frame, "UIPanelCloseButton")
close:SetPoint("TOPRIGHT", 0, 0)
close:SetScript("OnClick", function() frame:Hide() end)

local atlasButton = CreateFrame("Button", nil, frame, "UIPanelButtonTemplate")
atlasButton:SetWidth(64)
atlasButton:SetHeight(20)
atlasButton:SetPoint("TOPLEFT", 8, -6)
atlasButton:SetText("Atlas")

local view = CreateFrame("Frame", nil, frame)
view:SetWidth(MAP_SIZE)
view:SetHeight(MAP_SIZE)
view:SetPoint("BOTTOM", 0, 10)
view:EnableMouseWheel(true)

local viewBackground = view:CreateTexture(nil, "BACKGROUND")
viewBackground:SetAllPoints(view)
viewBackground:SetTexture(0.04, 0.04, 0.06, 1)

local picture = view:CreateTexture(nil, "ARTWORK")
picture:SetAllPoints(view)

-- markers, bottom to top: boss skulls, group dots, his arrow and the status lines
local function layer(above)
    local f = CreateFrame("Frame", nil, view)
    f:SetAllPoints(view)
    f:SetFrameLevel(view:GetFrameLevel() + above)
    return f
end
local bossLayer = layer(1)
local dotLayer = layer(2)
local topLayer = layer(4)

local arrow = topLayer:CreateTexture(nil, "OVERLAY")
arrow:SetTexture(ARROW_TEXTURE)
arrow:SetWidth(32)
arrow:SetHeight(32)

local lostText = topLayer:CreateFontString(nil, "OVERLAY", "GameFontNormal")
lostText:SetPoint("BOTTOMLEFT", view, "BOTTOMLEFT", 6, 6)
lostText:SetTextColor(1, 0.3, 0.3)
lostText:SetText("position lost")
lostText:Hide()

local zoomText = topLayer:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
zoomText:SetPoint("BOTTOMRIGHT", view, "BOTTOMRIGHT", -6, 6)

local function placeAt(widget, fx, fy)
    widget:ClearAllPoints()
    widget:SetPoint("CENTER", view, "TOPLEFT", fx * MAP_SIZE, -fy * MAP_SIZE)
end

local bosses = {} -- { icon, label, boss } per marker, reused across maps
local function bossMarker(i)
    local marker = bosses[i]
    if not marker then
        local icon = bossLayer:CreateTexture(nil, "ARTWORK")
        icon:SetTexture(SKULL_TEXTURE)
        icon:SetWidth(16)
        icon:SetHeight(16)
        local label = bossLayer:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
        label:SetPoint("LEFT", icon, "RIGHT", 2, 0)
        marker = { icon = icon, label = label }
        bosses[i] = marker
    end
    return marker
end

local function dotOnEnter(self)
    GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
    GameTooltip:SetText(self.name or UNKNOWN or "?")
    if self.dead then GameTooltip:AddLine(DEAD or "Dead", 0.6, 0.6, 0.6) end
    GameTooltip:Show()
end

local function dotOnLeave()
    GameTooltip:Hide()
end

local dots = {}
local function dot(i)
    local d = dots[i]
    if not d then
        d = CreateFrame("Button", nil, dotLayer)
        d:SetWidth(12)
        d:SetHeight(12)
        local edge = d:CreateTexture(nil, "BACKGROUND")
        edge:SetAllPoints(d)
        edge:SetTexture(0, 0, 0, 1)
        d.fill = d:CreateTexture(nil, "ARTWORK")
        d.fill:SetPoint("TOPLEFT", 2, -2)
        d.fill:SetPoint("BOTTOMRIGHT", -2, 2)
        d:SetScript("OnEnter", dotOnEnter)
        d:SetScript("OnLeave", dotOnLeave)
        dots[i] = d
    end
    return d
end

-- guidLow -> "raidN" / "partyN" for the dots' colour and name
local function rosterByGuidLow()
    local units = {}
    local count, prefix = GetNumRaidMembers(), "raid"
    if count == 0 then count, prefix = GetNumPartyMembers(), "party" end
    for i = 1, count do
        local unit = prefix .. i
        local low = Core.guidLow(UnitGUID(unit))
        if low then units[low] = unit end
    end
    return units
end

-- Everything on the map under the current view: the picture's visible part, his arrow, the dots and the skulls.
local function layout()
    local r, p = current.r, feed.self
    if not r or not p then return end
    local cu, cv = Core.worldToUV(r, p.x, p.y)
    local rect = Core.viewRect(db.zoom, cu, cv)
    picture:SetTexCoord(rect.left, rect.right, rect.top, rect.bottom)

    -- held on the view's edge when he stands beyond the picture, so he is never lost from it
    local fx, fy = Core.toView(rect, cu, cv)
    placeAt(arrow, math.min(1, math.max(0, fx)), math.min(1, math.max(0, fy)))

    local units = rosterByGuidLow()
    local used = 0
    for i = 1, #feed.members do
        local m = feed.members[i]
        local u, v = Core.worldToUV(r, m.x, m.y)
        local mx, my, inside = Core.toView(rect, u, v)
        if inside then
            used = used + 1
            local d = dot(used)
            local unit = units[m.guid]
            local _, class
            if unit then _, class = UnitClass(unit) end
            local color = class and RAID_CLASS_COLORS[class]
            if m.dead then
                d.fill:SetTexture(0.45, 0.45, 0.45, 1)
            elseif color then
                d.fill:SetTexture(color.r, color.g, color.b, 1)
            else
                d.fill:SetTexture(1, 1, 1, 1)
            end
            d.name = unit and UnitName(unit) or nil
            d.dead = m.dead
            placeAt(d, mx, my)
            d:Show()
        end
    end
    for i = used + 1, #dots do
        dots[i]:Hide()
    end

    for i = 1, #bosses do
        local marker = bosses[i]
        if marker.boss then
            local u, v = Core.worldToUV(r, marker.boss.x, marker.boss.y)
            local bx, by, inside = Core.toView(rect, u, v)
            if inside then
                placeAt(marker.icon, bx, by)
                marker.icon:Show()
                marker.label:Show()
            else
                marker.icon:Hide()
                marker.label:Hide()
            end
        end
    end
end

-- A new map or region: its picture, its title and its bosses; no dots until the next G.
local function showRegion(mapId, index)
    local m = mapData()[mapId]
    current.mapId, current.region, current.r = mapId, index, m.regions[index]
    picture:SetTexture(current.r.tex)
    title:SetText(m.name or "")
    local n = 0
    if type(m.bosses) == "table" then
        for _, b in ipairs(m.bosses) do
            if b.region == index then
                n = n + 1
                local marker = bossMarker(n)
                marker.boss = b
                marker.label:SetText(b.name or "")
            end
        end
    end
    for i = n + 1, #bosses do
        bosses[i].boss = nil
        bosses[i].icon:Hide()
        bosses[i].label:Hide()
    end
    for i = 1, #dots do
        dots[i]:Hide()
    end
end

local function forget()
    current.mapId, current.region, current.r = nil, nil, nil
end

local function onSelf(p)
    local data = mapData()
    local m = data and data[p.mapId]
    if type(m) ~= "table" or type(m.regions) ~= "table" or #m.regions == 0 then
        forget()
        frame:Hide()
        return
    end
    local index = Core.pickRegion(m.regions, p.x, p.y, p.z)
    if p.mapId ~= current.mapId or index ~= current.region then
        showRegion(p.mapId, index)
    end
    if frame:IsShown() then layout() end
end

local function atlasReady()
    if AtlasFrame and AtlasOptions and Atlas_AutoSelect then return true end
    return false
end

local function openAtlas()
    Atlas_AutoSelect()
    ShowUIPanel(AtlasFrame)
end

local atlasHooked = false
local function hookAtlas()
    if atlasHooked or not AtlasFrame then return end
    atlasHooked = true
    AtlasFrame:HookScript("OnHide", function() atlasHiddenAt = GetTime() end)
end
hookAtlas()

atlasButton:SetScript("OnClick", function()
    frame:Hide()
    if atlasReady() then openAtlas() end
end)

frame:SetScript("OnShow", function(self)
    if atlasReady() then atlasButton:Show() else atlasButton:Hide() end
    zoomText:SetText(string.format("%gx", db.zoom))
    self.lost = nil
    layout()
end)

frame:SetScript("OnHide", function()
    hiddenAt = GetTime()
end)

frame:SetScript("OnUpdate", function(self)
    local facing = GetPlayerFacing()
    if facing then arrow:SetTexCoord(Core.rotatedTexCoords(facing)) end
    local lost = Core.positionLost(feed, GetTime())
    if lost ~= self.lost then
        self.lost = lost
        if lost then lostText:Show() else lostText:Hide() end
    end
end)

frame:SetScript("OnDragStart", frame.StartMoving)
frame:SetScript("OnDragStop", function(self)
    self:StopMovingOrSizing()
    self:SetUserPlaced(false)
    local point, _, relativePoint, x, y = self:GetPoint(1)
    db.point = { point, relativePoint, x, y }
end)

view:SetScript("OnMouseWheel", function(_, delta)
    db.zoom = Core.zoomStep(db.zoom, delta)
    zoomText:SetText(string.format("%gx", db.zoom))
    layout()
end)

-- M: the world map's OnShow decides, as the addon always has; M again (or Escape) closes whichever map it opened.
-- In the full-size and advanced windowed map modes ShowUIPanel has already hidden this frame and Atlas (both in
-- UISpecialFrames) by now, so "was open" also counts a hide in this same frame (Core.wasOpen).
WorldMapFrame:HookScript("OnShow", function()
    local now = GetTime()
    if Core.wasOpen(frame:IsShown(), hiddenAt, now) then
        HideUIPanel(WorldMapFrame)
        frame:Hide()
        return
    end
    local inInstance, kind = IsInInstance()
    if not inInstance or (kind ~= "party" and kind ~= "raid") then return end
    local atlasWasOpen = AtlasFrame ~= nil and Core.wasOpen(AtlasFrame:IsShown(), atlasHiddenAt, now)
    if Core.useOurMap(feed, mapData(), now) then
        HideUIPanel(WorldMapFrame)
        if atlasWasOpen then
            HideUIPanel(AtlasFrame)
        else
            frame:Show()
        end
        return
    end
    if not atlasReady() then return end
    SetMapToCurrentZone()
    if (GetNumDungeonMapLevels() or 0) ~= 0 then return end
    HideUIPanel(WorldMapFrame)
    if atlasWasOpen then
        HideUIPanel(AtlasFrame)
    else
        openAtlas()
    end
end)

local function loadSaved()
    if type(InstanceMapMDB) ~= "table" then InstanceMapMDB = {} end
    db = InstanceMapMDB
    local scale = tonumber(db.scale)
    if not scale or scale < Core.MIN_SCALE or scale > Core.MAX_SCALE then scale = 1 end
    db.scale = scale
    db.zoom = Core.snapZoom(db.zoom)
    frame:SetScale(scale)
    local p = db.point
    if type(p) == "table" and type(p[1]) == "string" and type(p[2]) == "string"
        and type(p[3]) == "number" and type(p[4]) == "number" then
        frame:ClearAllPoints()
        frame:SetPoint(p[1], UIParent, p[2], p[3], p[4])
    end
end

SLASH_INSTANCEMAPM1 = "/imm"
SlashCmdList["INSTANCEMAPM"] = function(msg)
    local scale = Core.parseScale(msg)
    if not scale then
        say(string.format("/imm scale <%g-%g> (now %g)", Core.MIN_SCALE, Core.MAX_SCALE, db.scale))
        return
    end
    db.scale = scale
    frame:SetScale(scale)
    say(string.format("scale %g", scale))
end

local events = CreateFrame("Frame")
events:RegisterEvent("ADDON_LOADED")
events:RegisterEvent("PLAYER_ENTERING_WORLD")
events:RegisterEvent("CHAT_MSG_ADDON")
events:SetScript("OnEvent", function(self, event, a1, a2, a3, a4)
    if event == "CHAT_MSG_ADDON" then
        if a1 ~= PREFIX or a3 ~= "WHISPER" or a4 ~= UnitName("player") then return end
        local rec = Core.parse(a2)
        if not Core.feed(feed, rec, GetTime()) then return end
        if rec.kind == "P" then
            onSelf(rec)
        elseif frame:IsShown() then
            layout()
        end
    elseif event == "PLAYER_ENTERING_WORLD" then
        -- a loading screen: what came before belongs to the last map
        feed = Core.newFeed()
        forget()
        frame:Hide()
    elseif event == "ADDON_LOADED" and a1 == ADDON then
        self:UnregisterEvent("ADDON_LOADED")
        hookAtlas()
        loadSaved()
    end
end)
