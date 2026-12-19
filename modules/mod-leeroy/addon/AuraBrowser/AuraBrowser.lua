-- This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
-- AuraBrowser: browse helpful auras (Picks.lua's recommendations and AuraData.lua's catalog, with every class's
-- buffs, shields and cooldowns). Click one to put it on your target (or on you), right-click to take it off, tick
-- Auto to keep it up: renewed shortly before it runs out and put back when it goes or is used up. Of autocasts that
-- cannot stay on one unit together (one mage armor, two ranks of a buff), only the newest is kept. GM accounts
-- only: it uses the core's .aura and .unaura over the addon command channel (see Core.lua). /auras opens it.
local Core = AuraBrowserCore
local ROWS, ROW_HEIGHT = 14, 26
local LIST_LEFT, LIST_TOP, LIST_WIDTH = 150, -70, 476
local TICK = 0.25        -- seconds between autocast checks
local SEND_GAP = 0.3     -- seconds between two autocast commands
local REQUEST_TTL = 10   -- seconds a command waits for the server's answer
local UNIT_TOKENS = { "target", "focus", "mouseover", "pet" }
for i = 1, 4 do UNIT_TOKENS[#UNIT_TOKENS + 1] = "party" .. i; UNIT_TOKENS[#UNIT_TOKENS + 1] = "partypet" .. i end
for i = 1, 40 do UNIT_TOKENS[#UNIT_TOKENS + 1] = "raid" .. i; UNIT_TOKENS[#UNIT_TOKENS + 1] = "raidpet" .. i end

local TAG_COLORS = { arena = "66ccff", ["used up"] = "80ff80", drawback = "ff8040" }
local WARN = "|cffff8040"

local db = { mode = "target", lead = Core.DEFAULT_LEAD, autocast = true, minimap = { angle = 200 } }
local cdb = { auto = {} }  -- AuraBrowserCharDB once ADDON_LOADED has run
local runtime = {}         -- autocast key -> Core.decide state
local swaps = {}           -- recipient -> Core.watchSwaps state
local seenOn = {}          -- recipient -> { guid, set = aurasOn at the last check }
local requests = {}        -- echo -> { op, spell, who, key, lines, at }
local waiting = {}         -- clicks that cannot reach their unit yet
local counter = 0
local nextSendAt = 0
local category = "picks"
local rows = {}
local pickNotes

local function data()
    if type(AuraBrowserData) == "table" and type(AuraBrowserData.spells) == "table" then return AuraBrowserData end
    return nil
end

local function picks()
    return type(AuraBrowserPicks) == "table" and AuraBrowserPicks or {}
end

local function noteFor(id)
    if not pickNotes then
        pickNotes = {}
        for _, p in ipairs(picks()) do pickNotes[p.id] = p.note end
    end
    return pickNotes[id]
end

-- name, summary, note, rank, seconds, flags, icon, class token (class buffs and cooldowns)
local function info(id)
    local d = data()
    local s = d and d.spells[id]
    local name, rank, icon = GetSpellInfo(id)
    name = name or (s and s[1]) or ("Spell " .. id)
    return name, (s and s[3]) or "", noteFor(id), rank or (s and s[2]) or "", s and s[4], (s and s[5]) or 0, icon,
        s and s[6]
end

-- The catalog's own words only: searching 3,800 spells should not ask the client about each. A class spell also
-- matches its class's name.
local function searchInfo(id)
    local d = data()
    local s = d and d.spells[id]
    local summary = (s and s[3]) or ""
    if s and s[6] then summary = summary .. " " .. (Core.CLASS_LABELS[s[6]] or s[6]) end
    return (s and s[1]) or (GetSpellInfo(id)) or "", summary, noteFor(id)
end

-- "Ice Armor (Rank 6)", for messages.
local function spellLabel(id)
    local name, _, _, rank = info(id)
    if rank and rank ~= "" then return name .. " (" .. rank .. ")" end
    return name
end

local function myClass()
    return (select(2, UnitClass("player")))
end

local function classTag(token)
    if not token then return "" end
    local label = Core.CLASS_LABELS[token] or token
    local c = RAID_CLASS_COLORS and RAID_CLASS_COLORS[token]
    if c then return string.format("|cff%02x%02x%02x%s|r: ", c.r * 255, c.g * 255, c.b * 255, label) end
    return label .. ": "
end

local function tagText(flags)
    local parts = {}
    for _, t in ipairs(Core.tags(flags)) do parts[#parts + 1] = "|cff" .. TAG_COLORS[t] .. t .. "|r" end
    return table.concat(parts, " ")
end

local function say(text)
    DEFAULT_CHAT_FRAME:AddMessage("|cff33ff99AuraBrowser|r: " .. text)
end

local refresh, redraw, updateRows, setStatus

-- ------------------------------------------------------------------ units and auras

local function clickUnit()
    if db.mode == "me" or not UnitExists("target") then return "player" end
    return "target"
end

-- The autocast key a click on this spell would make now (the unit a click reaches), its kind and unit.
local function clickKey(id)
    local unit = clickUnit()
    local kind = Core.recipientKind(UnitIsUnit(unit, "player"), UnitExists("pet") and UnitIsUnit(unit, "pet"))
    return Core.autoKey(id, kind, UnitGUID(unit)), kind, unit
end

local function unitsByGuid()
    local out = {}
    for _, unit in ipairs(UNIT_TOKENS) do
        local guid = UnitExists(unit) and UnitGUID(unit)
        if guid and not out[guid] then out[guid] = unit end
    end
    return out
end

local function resolve(a, byGuid)
    if a.kind == "player" then return "player", UnitGUID("player") end
    if a.kind == "pet" then
        if UnitExists("pet") then return "pet", UnitGUID("pet") end
        return nil
    end
    local unit = byGuid and byGuid[a.guid]
    if unit then return unit, a.guid end
    return nil
end

-- present, duration (0 permanent), expirationTime
local function findAura(unit, spellId)
    for _, filter in ipairs({ "HELPFUL", "HARMFUL" }) do
        for i = 1, 64 do
            local name, _, _, _, _, duration, expires, _, _, _, sid = UnitAura(unit, i, filter)
            if not name then break end
            if sid == spellId then return true, duration or 0, expires or 0 end
        end
    end
    return false
end

-- spell id -> expirationTime (0 without one) of every aura on the unit
local function aurasOn(unit)
    local out = {}
    if not UnitExists(unit) then return out end
    for _, filter in ipairs({ "HELPFUL", "HARMFUL" }) do
        for i = 1, 64 do
            local name, _, _, _, _, _, expires, _, _, _, sid = UnitAura(unit, i, filter)
            if not name then break end
            if sid then out[sid] = math.max(out[sid] or 0, expires or 0) end
        end
    end
    return out
end

-- ------------------------------------------------------------------ commands

local function send(op, spell, who, key)
    counter = counter + 1
    local echo = Core.echo(counter)
    requests[echo] = { op = op, spell = spell, who = who, key = key, lines = {}, at = GetTime() }
    SendAddonMessage(Core.PREFIX, Core.encode(counter, op .. " " .. spell), "WHISPER", UnitName("player"))
    nextSendAt = GetTime() + SEND_GAP
end

local function onReply(msg)
    local kind, echo, body = Core.parseReply(msg)
    local r = kind and requests[echo]
    if not r then return end
    if kind == "m" then
        r.lines[#r.lines + 1] = body
        return
    end
    if kind == "a" then return end
    requests[echo] = nil
    local ok = kind == "o"
    local name = (info(r.spell))
    local message = table.concat(r.lines, " ")
    if r.key then
        local e = runtime[r.key]
        if e then
            local wasPaused = e.paused
            Core.onReply(e, ok, GetTime(), message ~= "" and message or nil)
            if e.paused and not wasPaused then
                say(string.format("stopped autocasting %s on %s: %s", name, r.who or "?", e.why or "refused"))
            end
        end
    elseif ok then
        setStatus(string.format(r.op == "aura" and "Put %s on %s." or "Took %s off %s.", name, r.who or "?"))
    else
        setStatus("|cffff4040" .. name .. " failed|r" .. (message ~= "" and (": " .. message) or ""))
    end
    refresh()
end

-- A click: right now when the server would act on that unit, else once it would (Core.WAIT_SECONDS at most).
local function apply(op, id)
    local unit = clickUnit()
    local guid, who = UnitGUID(unit), UnitName(unit)
    if op == "unaura" then
        for key, a in pairs(cdb.auto) do
            local _, g = resolve(a, unitsByGuid())
            if a.spell == id and (g == guid or (a.kind == "unit" and a.guid == guid)) then
                cdb.auto[key], runtime[key] = nil, nil
            end
        end
    end
    if Core.canReach(guid, UnitGUID("player"), UnitGUID("target")) then
        send(op, id, who)
    else
        for i = #waiting, 1, -1 do
            local w = waiting[i]
            if w.spell == id and w.guid == guid then table.remove(waiting, i) end
        end
        waiting[#waiting + 1] = { op = op, spell = id, guid = guid, who = who, untilT = GetTime() + Core.WAIT_SECONDS }
        setStatus(string.format("Waiting: clear your target to %s %s %s.", op == "aura" and "put" or "take",
            (info(id)), op == "aura" and "on you" or "off you"))
    end
    refresh()
end

local function whoOf(a)
    if a.kind == "pet" then return "your pet" end
    if a.kind == "player" then return "you" end
    return a.name or "?"
end

-- Ticking keeps only the newest of autocasts that cannot stay on one unit together: the older ones stop.
local function autoOn(id)
    local key, kind, unit = clickKey(id)
    local stopped = {}
    for _, c in ipairs(Core.conflicts(data(), cdb.auto, key, id)) do
        stopped[#stopped + 1] = string.format("%s (%s)", spellLabel(cdb.auto[c.key].spell),
            Core.groupReason(data(), c.group))
        cdb.auto[c.key], runtime[c.key] = nil, nil
    end
    cdb.auto[key] = { spell = id, kind = kind, guid = UnitGUID(unit), name = UnitName(unit), added = time() }
    runtime[key] = nil
    local who = kind == "pet" and "your pet" or UnitName(unit)
    if #stopped > 0 then
        local text = string.format("Autocasting %s on %s; stopped %s.", spellLabel(id), who,
            table.concat(stopped, ", "))
        setStatus(WARN .. text .. "|r")
        say(text)
    else
        setStatus(string.format("Autocasting %s on %s.", (info(id)), who))
    end
end

-- Saved autocasts that cannot all stay on their unit (ticked before this check, or the catalog learnt more):
-- keep the newest of each clash.
local function settleSaved()
    for _, d in ipairs(Core.settle(data(), cdb.auto)) do
        local a, w = cdb.auto[d.loser], cdb.auto[d.winner]
        if a and w then
            say(string.format("stopped autocasting %s on %s: it does not stack with %s, which stays (%s).",
                spellLabel(a.spell), whoOf(a), spellLabel(w.spell), Core.groupReason(data(), d.group)))
            cdb.auto[d.loser], runtime[d.loser] = nil, nil
        end
    end
end

-- Tooltip lines: the autocasts on the unit a click reaches that ticking this one would stop.
local function addConflictLines(id)
    for _, c in ipairs(Core.conflicts(data(), cdb.auto, (clickKey(id)), id)) do
        GameTooltip:AddLine(string.format("Does not stack with %s (%s): ticking Auto here stops that autocast.",
            spellLabel(cdb.auto[c.key].spell), Core.groupReason(data(), c.group)), 1, 0.5, 0.25, true)
    end
end

local function autoOff(id, key)
    key = key or clickKey(id)
    cdb.auto[key], runtime[key] = nil, nil
    setStatus(string.format("Stopped autocasting %s.", (info(id))))
end

StaticPopupDialogs["AURABROWSER_UNCHECK_ALL"] = {
    text = "%s",
    button1 = YES,
    button2 = NO,
    OnAccept = function()
        local n = Core.countAutos(cdb.auto).total
        for key in pairs(cdb.auto) do cdb.auto[key], runtime[key] = nil, nil end
        setStatus(string.format("Stopped %d autocast%s.", n, n == 1 and "" or "s"))
        refresh()
    end,
    timeout = 0,
    whileDead = 1,
    hideOnEscape = 1,
}

local function autoStatus(a, e)
    if not db.autocast then return "autocast is off" end
    if not e or not e.status then return "starting" end
    local s = e.status
    if s == "on" then
        if e.expires and e.duration and e.duration > 0 then
            return "on, " .. Core.formatDuration(math.max(0, e.expires - GetTime())) .. " left"
        end
        return "on"
    elseif s == "waiting" then
        if a.kind == "player" then return "|cffffd000waiting: clear your target|r" end
        return "|cffffd000waiting: target " .. (a.name or "it") .. "|r"
    elseif s == "away" then
        return a.kind == "pet" and "no pet out" or "not in sight"
    elseif s == "dead" then
        return "dead"
    elseif s == "paused" then
        return "|cffff4040paused: " .. (e.why or "refused") .. " (untick and tick to retry)|r"
    end
    return "applying"
end

-- ------------------------------------------------------------------ the window

local frame = CreateFrame("Frame", "AuraBrowserFrame", UIParent)
frame:SetWidth(680)
frame:SetHeight(500)
frame:SetPoint("CENTER")
frame:SetFrameStrata("DIALOG")
frame:SetToplevel(true)
frame:SetBackdrop({
    bgFile = "Interface\\DialogFrame\\UI-DialogBox-Background",
    edgeFile = "Interface\\DialogFrame\\UI-DialogBox-Border",
    tile = true, tileSize = 32, edgeSize = 32,
    insets = { left = 11, right = 12, top = 12, bottom = 11 },
})
frame:EnableMouse(true)
frame:SetMovable(true)
frame:SetClampedToScreen(true)
frame:RegisterForDrag("LeftButton")
frame:SetScript("OnDragStart", frame.StartMoving)
frame:SetScript("OnDragStop", function(self)
    self:StopMovingOrSizing()
    local p, _, rp, x, y = self:GetPoint()
    db.point = { p, rp, x, y }
end)
frame:Hide()
tinsert(UISpecialFrames, "AuraBrowserFrame")

local title = frame:CreateFontString(nil, "ARTWORK", "GameFontNormal")
title:SetPoint("TOP", 0, -18)
title:SetText("Aura Browser")

local close = CreateFrame("Button", nil, frame, "UIPanelCloseButton")
close:SetPoint("TOPRIGHT", -6, -6)

local search = CreateFrame("EditBox", "AuraBrowserSearch", frame, "InputBoxTemplate")
search:SetWidth(150)
search:SetHeight(20)
search:SetPoint("TOPLEFT", LIST_LEFT + 52, -40)
search:SetAutoFocus(false)
search:SetScript("OnTextChanged", function()
    FauxScrollFrame_SetOffset(AuraBrowserScroll, 0)
    AuraBrowserScrollScrollBar:SetValue(0)
    refresh()
end)
search:SetScript("OnEscapePressed", function(self) self:ClearFocus() end)
search:SetScript("OnEnterPressed", function(self) self:ClearFocus() end)
local searchLabel = frame:CreateFontString(nil, "ARTWORK", "GameFontNormalSmall")
searchLabel:SetPoint("RIGHT", search, "LEFT", -8, 0)
searchLabel:SetText("Search")

local onLabel = frame:CreateFontString(nil, "ARTWORK", "GameFontNormalSmall")
onLabel:SetPoint("LEFT", search, "RIGHT", 14, 0)
onLabel:SetText("Cast on")

local modeButtons = {}
local function makeMode(mode, text, anchor)
    local b = CreateFrame("Button", nil, frame, "UIPanelButtonTemplate")
    b:SetWidth(64)
    b:SetHeight(20)
    b:SetPoint("LEFT", anchor, "RIGHT", 6, 0)
    b:SetText(text)
    b:SetScript("OnClick", function()
        db.mode = mode
        refresh()
    end)
    modeButtons[mode] = b
    return b
end
local modeTarget = makeMode("target", "Target", onLabel)
local modeMe = makeMode("me", "Me", modeTarget)
modeMe:SetPoint("LEFT", modeTarget, "RIGHT", 2, 0)

local recipient = frame:CreateFontString(nil, "ARTWORK", "GameFontHighlightSmall")
recipient:SetPoint("LEFT", modeMe, "RIGHT", 8, 0)
recipient:SetWidth(100)
recipient:SetJustifyH("LEFT")

local catButtons = {}
for i, c in ipairs(Core.CATEGORIES) do
    local b = CreateFrame("Button", nil, frame, "UIPanelButtonTemplate")
    b:SetWidth(120)
    b:SetHeight(22)
    b:SetPoint("TOPLEFT", 20, -40 - (i - 1) * 25)
    b:SetText(c.label)
    b:SetScript("OnClick", function()
        category = c.key
        search:SetText("")
        search:ClearFocus()
        FauxScrollFrame_SetOffset(AuraBrowserScroll, 0)
        AuraBrowserScrollScrollBar:SetValue(0)
        refresh()
    end)
    catButtons[c.key] = b
end

local scroll = CreateFrame("ScrollFrame", "AuraBrowserScroll", frame, "FauxScrollFrameTemplate")
scroll:SetPoint("TOPLEFT", LIST_LEFT, LIST_TOP)
scroll:SetWidth(LIST_WIDTH)
scroll:SetHeight(ROWS * ROW_HEIGHT)
scroll:SetScript("OnVerticalScroll", function(self, offset)
    FauxScrollFrame_OnVerticalScroll(self, offset, ROW_HEIGHT, updateRows)
end)

local function rowTooltip(self)
    if not self.id then return end
    local _, summary, note, _, secs, flags, _, cls = info(self.id)
    GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
    GameTooltip:SetHyperlink("spell:" .. self.id)
    if summary ~= "" then GameTooltip:AddLine(summary, 0.4, 1, 0.4, true) end
    if note and note ~= summary then GameTooltip:AddLine(note, 1, 1, 1, true) end
    GameTooltip:AddLine(" ")
    GameTooltip:AddDoubleLine("Spell " .. self.id .. (cls and (", " .. (Core.CLASS_LABELS[cls] or cls)) or ""),
        Core.formatDuration(secs), 0.6, 0.6, 0.6, 0.6, 0.6, 0.6)
    if Core.hasFlag(flags, Core.FLAG_CONSUMED) then
        GameTooltip:AddLine("Used up: casting, crits or the damage it absorbs spend it. Autocast puts it back each "
            .. "time, at most every " .. Core.RETRY_SECONDS .. " s.", 0.5, 1, 0.5, true)
    end
    if Core.hasFlag(flags, Core.FLAG_DRAWBACK) then
        GameTooltip:AddLine("Has a drawback (the summary's last part).", 1, 0.5, 0.25, true)
    end
    addConflictLines(self.id)
    if Core.hasFlag(flags, Core.FLAG_ARENA) then
        GameTooltip:AddLine("Arena entry keeps it.", 0.4, 0.8, 1)
    else
        GameTooltip:AddLine("Arena entry removes it.", 0.6, 0.6, 0.6)
    end
    if Core.hasFlag(flags, Core.FLAG_HIDDEN) then
        GameTooltip:AddLine("Passive: never shows as a buff and lasts until logout. Autocast applies it again "
            .. "after each loading screen.", 0.6, 0.6, 0.6, true)
    end
    GameTooltip:AddLine("Click: put it on " .. (UnitName(clickUnit()) or "you") .. ". Right-click: take it off.",
        1, 0.82, 0, true)
    GameTooltip:AddLine("Shift-click: link it in chat.", 1, 0.82, 0)
    GameTooltip:Show()
end

local buttons = {}
for i = 1, ROWS do
    local b = CreateFrame("Button", "AuraBrowserRow" .. i, frame)
    b:SetWidth(LIST_WIDTH)
    b:SetHeight(ROW_HEIGHT)
    b:SetPoint("TOPLEFT", LIST_LEFT, LIST_TOP - (i - 1) * ROW_HEIGHT)
    b:RegisterForClicks("LeftButtonUp", "RightButtonUp")
    b:SetHighlightTexture("Interface\\QuestFrame\\UI-QuestTitleHighlight", "ADD")
    b.icon = b:CreateTexture(nil, "ARTWORK")
    b.icon:SetWidth(22)
    b.icon:SetHeight(22)
    b.icon:SetPoint("LEFT", 2, 0)
    b.name = b:CreateFontString(nil, "ARTWORK", "GameFontNormal")
    b.name:SetPoint("TOPLEFT", b.icon, "TOPRIGHT", 6, 1)
    b.name:SetWidth(300)
    b.name:SetHeight(13)
    b.name:SetJustifyH("LEFT")
    b.summary = b:CreateFontString(nil, "ARTWORK", "GameFontHighlightSmall")
    b.summary:SetPoint("BOTTOMLEFT", b.icon, "BOTTOMRIGHT", 6, -1)
    b.summary:SetWidth(LIST_WIDTH - 60)
    b.summary:SetHeight(11)
    b.summary:SetJustifyH("LEFT")
    b.dur = b:CreateFontString(nil, "ARTWORK", "GameFontHighlightSmall")
    b.dur:SetPoint("TOPRIGHT", -30, -3)
    b.dur:SetJustifyH("RIGHT")
    b.arena = b:CreateFontString(nil, "ARTWORK", "GameFontHighlightSmall")
    b.arena:SetPoint("TOPRIGHT", b.dur, "TOPLEFT", -8, 0)
    b.arena:SetTextColor(0.4, 0.8, 1)
    b.auto = CreateFrame("CheckButton", nil, b, "UICheckButtonTemplate")
    b.auto:SetWidth(22)
    b.auto:SetHeight(22)
    b.auto:SetPoint("RIGHT", -2, 0)
    b.auto:SetScript("OnClick", function(self)
        local row = self:GetParent()
        if self:GetChecked() then autoOn(row.id) else autoOff(row.id, row.autoKey) end
        refresh()
    end)
    b.auto:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
        GameTooltip:AddLine("Autocast")
        GameTooltip:AddLine("Keep it on " .. (UnitName(clickUnit()) or "you") .. ": renewed shortly before it runs out, "
            .. "put back when it goes. The server applies it to your target (or you, with no target), so a unit "
            .. "only gets it while you target it.", 1, 1, 1, true)
        local row = self:GetParent()
        if row.id and not row.autoKey then addConflictLines(row.id) end
        GameTooltip:Show()
    end)
    b.auto:SetScript("OnLeave", function() GameTooltip:Hide() end)
    b:SetScript("OnClick", function(self, button)
        if not self.id then return end
        if IsModifiedClick("CHATLINK") then
            local link = GetSpellLink(self.id)
            if link then ChatEdit_InsertLink(link) end
            return
        end
        apply(button == "RightButton" and "unaura" or "aura", self.id)
    end)
    b:SetScript("OnEnter", rowTooltip)
    b:SetScript("OnLeave", function() GameTooltip:Hide() end)
    buttons[i] = b
end

local status = frame:CreateFontString(nil, "ARTWORK", "GameFontHighlightSmall")
status:SetPoint("BOTTOMLEFT", LIST_LEFT, 44)
status:SetWidth(LIST_WIDTH)
status:SetJustifyH("LEFT")

local count = frame:CreateFontString(nil, "ARTWORK", "GameFontDisableSmall")
count:SetPoint("BOTTOMLEFT", 22, 22)

local autoAll = CreateFrame("CheckButton", "AuraBrowserAutoAll", frame, "UICheckButtonTemplate")
autoAll:SetWidth(24)
autoAll:SetHeight(24)
autoAll:SetPoint("BOTTOMLEFT", LIST_LEFT - 4, 16)
AuraBrowserAutoAllText:SetText("Autocast on")
autoAll:SetScript("OnClick", function(self)
    db.autocast = self:GetChecked() and true or false
    refresh()
end)

local uncheckAll = CreateFrame("Button", "AuraBrowserUncheckAll", frame, "UIPanelButtonTemplate")
uncheckAll:SetWidth(110)
uncheckAll:SetHeight(22)
uncheckAll:SetPoint("BOTTOMLEFT", LIST_LEFT + 300, 15)
uncheckAll:SetText("Uncheck all")
uncheckAll:SetScript("OnClick", function()
    local text = Core.stopAllPrompt(Core.countAutos(cdb.auto))
    if text then
        StaticPopup_Show("AURABROWSER_UNCHECK_ALL", text)
    else
        setStatus("No autocasts to stop.")
    end
end)

local leadBox = CreateFrame("EditBox", "AuraBrowserLead", frame, "InputBoxTemplate")
leadBox:SetWidth(36)
leadBox:SetHeight(20)
leadBox:SetPoint("BOTTOMLEFT", LIST_LEFT + 220, 18)
leadBox:SetAutoFocus(false)
leadBox:SetNumeric(true)
leadBox:SetMaxLetters(4)
local function takeLead(self)
    local n = tonumber(self:GetText())
    if n and n >= 0 then db.lead = n end
    self:SetText(tostring(db.lead))
    self:ClearFocus()
end
leadBox:SetScript("OnEnterPressed", takeLead)
leadBox:SetScript("OnEscapePressed", takeLead)
leadBox:SetScript("OnEditFocusLost", function(self)
    local n = tonumber(self:GetText())
    if n and n >= 0 then db.lead = n end
    self:SetText(tostring(db.lead))
end)
local leadLabel = frame:CreateFontString(nil, "ARTWORK", "GameFontNormalSmall")
leadLabel:SetPoint("RIGHT", leadBox, "LEFT", -8, 0)
leadLabel:SetText("Renew seconds early")

function setStatus(text)
    status:SetText(text or "")
end

local function fill(b, r, onUnit)
    local name, summary, note, rank, secs, flags, icon, cls = info(r.id)
    b.id, b.autoKey = r.id, r.auto
    b.icon:SetTexture(icon or "Interface\\Icons\\INV_Misc_QuestionMark")
    b.name:SetText(rank ~= "" and (name .. " |cff808080(" .. rank .. ")|r") or name)
    if onUnit[r.id] then b.name:SetTextColor(0.3, 1, 0.3) else b.name:SetTextColor(1, 0.82, 0) end
    if r.auto then
        local a = cdb.auto[r.auto]
        if not a then
            b.id = nil
            b:Hide()
            return
        end
        local who = a.kind == "pet" and "your pet" or (a.kind == "player" and "you") or (a.name or "?")
        b.summary:SetText("on " .. who .. ": " .. autoStatus(a, runtime[r.auto]))
        b.auto:SetChecked(true)
    else
        local text = summary
        if category == "picks" or text == "" then text = note or summary end
        b.summary:SetText(classTag(cls) .. (text or ""))
        b.auto:SetChecked(cdb.auto[(clickKey(r.id))] and true or false)
    end
    b.dur:SetText(Core.formatDuration(secs))
    b.arena:SetText(tagText(flags))
    -- The name gives way to the duration and the notes on its right.
    local room = LIST_WIDTH - 60 - b.dur:GetStringWidth() - b.arena:GetStringWidth() - 16
    b.name:SetWidth(math.max(120, math.min(300, room)))
end

function updateRows()
    if not frame:IsShown() then return end
    FauxScrollFrame_Update(scroll, #rows, ROWS, ROW_HEIGHT)
    local offset = FauxScrollFrame_GetOffset(scroll)
    local onUnit = aurasOn(clickUnit())
    for i = 1, ROWS do
        local r = rows[offset + i]
        if r then
            buttons[i]:Show()
            fill(buttons[i], r, onUnit)
        else
            buttons[i].id = nil
            buttons[i]:Hide()
        end
    end
end

-- Labels and visible rows only; refresh() also rebuilds the list.
function redraw()
    if not frame:IsShown() then return end
    local query = search:GetText() or ""
    for key, b in pairs(catButtons) do
        if key == category and query == "" then b:LockHighlight() else b:UnlockHighlight() end
    end
    for mode, b in pairs(modeButtons) do
        if mode == db.mode then b:LockHighlight() else b:UnlockHighlight() end
    end
    local unit = clickUnit()
    if db.mode == "me" and UnitExists("target") and not UnitIsUnit("target", "player") then
        recipient:SetText("|cffffd000you, once your target is clear|r")
    else
        recipient:SetText(UnitIsUnit(unit, "player") and "you" or (UnitName(unit) or "?"))
    end
    if query ~= "" then
        count:SetText(#rows .. " found")
    elseif not data() and category ~= "picks" and category ~= "auto" then
        count:SetText("AuraData.lua missing")
    else
        count:SetText(#rows .. " auras")
    end
    autoAll:SetChecked(db.autocast)
    if not leadBox:HasFocus() then leadBox:SetText(tostring(db.lead)) end
    updateRows()
end

function refresh()
    if not frame:IsShown() then return end
    local query = search:GetText() or ""
    rows = Core.buildList(data(), picks(), cdb.auto, category, query, query ~= "" and searchInfo or info, myClass())
    redraw()
end

frame:SetScript("OnShow", function() refresh() end)

function AuraBrowser_Toggle()
    if frame:IsShown() then frame:Hide() else frame:Show() end
end

BINDING_HEADER_AURABROWSER = "Aura Browser"
BINDING_NAME_AURABROWSER_TOGGLE = "Open or close the Aura Browser"

-- ------------------------------------------------------------------ the minimap button

local mm = CreateFrame("Button", "AuraBrowserMinimapButton", Minimap)
mm:SetWidth(31)
mm:SetHeight(31)
mm:SetFrameStrata("MEDIUM")
mm:SetFrameLevel(8)
mm:SetHighlightTexture("Interface\\Minimap\\UI-Minimap-ZoomButton-Highlight")
local mmIcon = mm:CreateTexture(nil, "BACKGROUND")
mmIcon:SetWidth(20)
mmIcon:SetHeight(20)
mmIcon:SetTexture("Interface\\Icons\\Spell_Holy_MagicalSentry")
mmIcon:SetPoint("TOPLEFT", 7, -5)
local mmBorder = mm:CreateTexture(nil, "OVERLAY")
mmBorder:SetWidth(53)
mmBorder:SetHeight(53)
mmBorder:SetTexture("Interface\\Minimap\\MiniMap-TrackingBorder")
mmBorder:SetPoint("TOPLEFT")
mm:RegisterForClicks("LeftButtonUp")
mm:RegisterForDrag("LeftButton")

local function placeMinimap()
    local a = math.rad(db.minimap.angle or 200)
    mm:ClearAllPoints()
    mm:SetPoint("CENTER", Minimap, "CENTER", 80 * math.cos(a), 80 * math.sin(a))
    if db.minimap.hide then mm:Hide() else mm:Show() end
end

mm:SetScript("OnDragStart", function(self)
    self:SetScript("OnUpdate", function()
        local mx, my = Minimap:GetCenter()
        local cx, cy = GetCursorPosition()
        local s = Minimap:GetEffectiveScale()
        db.minimap.angle = math.deg(math.atan2(cy / s - my, cx / s - mx))
        placeMinimap()
    end)
end)
mm:SetScript("OnDragStop", function(self) self:SetScript("OnUpdate", nil) end)
mm:SetScript("OnClick", AuraBrowser_Toggle)
mm:SetScript("OnEnter", function(self)
    GameTooltip:SetOwner(self, "ANCHOR_LEFT")
    GameTooltip:AddLine("Aura Browser")
    GameTooltip:AddLine("Click: open or close. Drag: move.", 1, 1, 1)
    GameTooltip:Show()
end)
mm:SetScript("OnLeave", function() GameTooltip:Hide() end)

-- ------------------------------------------------------------------ autocast and events

-- Stops an autocast that keeps swapping places with another aura on its unit (Core.watchSwaps): of two of his
-- autocasts the older, else his against an aura something else keeps on (the server's Leeroy.OwnerAuras, a bot).
local function stopSwapping(rid, pair)
    local ka, kb = pair[1] .. ":" .. rid, pair[2] .. ":" .. rid
    local loser, why, text
    if cdb.auto[ka] and cdb.auto[kb] then
        local winner
        loser, winner = Core.older(cdb.auto, ka, kb)
        why = "swaps places with " .. spellLabel(cdb.auto[winner].spell) .. ", kept the newer"
    else
        loser = cdb.auto[ka] and ka or kb
        local other = loser == ka and pair[2] or pair[1]
        why = spellLabel(other) .. " keeps replacing it"
        text = " (something else keeps it on: the server's Leeroy.OwnerAuras, or a caster)"
    end
    local e, a = runtime[loser], cdb.auto[loser]
    if not e or not a or e.paused then return end
    e.paused, e.why = true, why
    say(string.format("stopped autocasting %s on %s: %s%s; untick and tick it to try again.", spellLabel(a.spell),
        whoOf(a), why, text or ""))
end

local function watchSwaps(units, now)
    local d = data()
    for rid, u in pairs(units) do
        local set, prev = aurasOn(u.unit), seenOn[rid]
        if prev and prev.guid == u.guid then
            local gone, came = Core.auraChanges(prev.set, set, now)
            if #gone > 0 or #came > 0 then
                swaps[rid] = swaps[rid] or {}
                local ask = {
                    mine = function(id) return cdb.auto[id .. ":" .. rid] ~= nil end,
                    used = function(id) return Core.hasFlag((select(6, info(id))), Core.FLAG_CONSUMED) end,
                    clash = function(x, y) return Core.sharedGroup(d, x, y) ~= nil end,
                }
                for _, pair in ipairs(Core.watchSwaps(swaps[rid], now, gone, came, ask)) do stopSwapping(rid, pair) end
            end
        end
        seenOn[rid] = { guid = u.guid, set = set }
    end
    for rid in pairs(seenOn) do
        if not units[rid] then seenOn[rid] = nil end
    end
end

local ticker = CreateFrame("Frame")
local acc = 0
ticker:SetScript("OnUpdate", function(_, elapsed)
    acc = acc + elapsed
    if acc < TICK then return end
    acc = 0
    local now = GetTime()
    for echo, r in pairs(requests) do
        if now - r.at > REQUEST_TTL then requests[echo] = nil end
    end
    local playerGuid, targetGuid = UnitGUID("player"), UnitGUID("target")
    for i = #waiting, 1, -1 do
        local w = waiting[i]
        if now > w.untilT then
            table.remove(waiting, i)
            setStatus(string.format("Gave up on %s: your target never cleared.", (info(w.spell))))
        elseif Core.canReach(w.guid, playerGuid, targetGuid) and now >= nextSendAt then
            table.remove(waiting, i)
            send(w.op, w.spell, w.who)
        end
    end
    if not db.autocast then return end
    local byGuid
    local units = {}  -- recipient -> { unit, guid } for the swap watch
    for key, a in pairs(cdb.auto) do
        local e = runtime[key]
        if not e then
            local _, _, _, _, _, flags = info(a.spell)
            e = { hidden = Core.hasFlag(flags, Core.FLAG_HIDDEN), consumed = Core.hasFlag(flags, Core.FLAG_CONSUMED) }
            runtime[key] = e
        end
        if a.kind == "unit" and not byGuid then byGuid = unitsByGuid() end
        local unit, guid = resolve(a, byGuid)
        if guid and e.guid ~= guid then
            e.guid, e.applied, e.unseen = guid, false, 0
        end
        if unit then units[Core.recipientOf(key)] = { unit = unit, guid = guid } end
        local view = { found = unit ~= nil }
        if unit then
            view.dead = UnitIsDeadOrGhost(unit) and true or false
            view.reachable = Core.canReach(guid, playerGuid, targetGuid)
            if not e.hidden then
                view.present, view.duration, view.expires = findAura(unit, a.spell)
                if view.present then Core.onSeen(e) end
            end
        end
        local action, st = Core.decide(e, view, now, db.lead)
        e.status, e.duration, e.expires = st, view.duration, view.present and view.expires or nil
        if action == "send" and now >= nextSendAt then
            send("aura", a.spell, a.kind == "pet" and "your pet" or a.name, key)
            Core.onSent(e, now)
            if e.paused then
                say(string.format("stopped autocasting %s on %s: %s", (info(a.spell)), a.name or "?", e.why))
            end
        end
    end
    watchSwaps(units, now)
    if category == "auto" and frame:IsShown() then updateRows() end
end)

local events = CreateFrame("Frame")
events:RegisterEvent("ADDON_LOADED")
events:RegisterEvent("CHAT_MSG_ADDON")
events:RegisterEvent("PLAYER_TARGET_CHANGED")
events:RegisterEvent("UNIT_AURA")
events:RegisterEvent("UNIT_PET")
events:RegisterEvent("PLAYER_ENTERING_WORLD")
events:SetScript("OnEvent", function(_, event, a1, a2, _, a4)
    if event == "CHAT_MSG_ADDON" then
        if a1 == Core.PREFIX and a4 == UnitName("player") then onReply(a2) end
    elseif event == "ADDON_LOADED" and a1 == "AuraBrowser" then
        if type(AuraBrowserDB) ~= "table" then AuraBrowserDB = {} end
        for k, v in pairs(db) do
            if AuraBrowserDB[k] == nil then AuraBrowserDB[k] = v end
        end
        db = AuraBrowserDB
        if type(db.minimap) ~= "table" then db.minimap = { angle = 200 } end
        if type(AuraBrowserCharDB) ~= "table" then AuraBrowserCharDB = {} end
        if type(AuraBrowserCharDB.auto) ~= "table" then AuraBrowserCharDB.auto = {} end
        cdb = AuraBrowserCharDB
        settleSaved()
        if db.point then
            frame:ClearAllPoints()
            frame:SetPoint(db.point[1], UIParent, db.point[2], db.point[3], db.point[4])
        end
        placeMinimap()
        refresh()
    elseif event == "PLAYER_ENTERING_WORLD" then
        for _, e in pairs(runtime) do e.applied = false end
    elseif event == "UNIT_PET" then
        if a1 == "player" then
            for key, a in pairs(cdb.auto) do
                if a.kind == "pet" and runtime[key] then runtime[key].applied = false end
            end
        end
    elseif event == "UNIT_AURA" then
        if frame:IsShown() and (a1 == "player" or a1 == "target") then updateRows() end
    elseif event == "PLAYER_TARGET_CHANGED" then
        if category == "auto" then refresh() else redraw() end
    end
end)

SLASH_AURABROWSER1 = "/auras"
SLASH_AURABROWSER2 = "/aurabrowser"
SlashCmdList["AURABROWSER"] = function(msg)
    msg = string.lower(msg or "")
    if string.match(msg, "^%s*minimap%s*$") then
        db.minimap.hide = not db.minimap.hide
        placeMinimap()
        say(db.minimap.hide and "minimap button hidden (/auras minimap shows it)." or "minimap button shown.")
        return
    end
    AuraBrowser_Toggle()
end
