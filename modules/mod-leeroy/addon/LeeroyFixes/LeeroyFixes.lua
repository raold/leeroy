-- This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
-- Leeroy UI Fixes: small corrections to Blizzard's UI for this server.
--
-- 1. The client sometimes fires UNIT_AURA with no unit. The Dungeon Finder's cooldown frames
--    (LFDFrame.lua) handle it with strsub(arg1, 1, 5) and raise "bad argument #1 to 'strsub'".
--    Take UNIT_AURA away from those frames and hand each one only the events that name a unit,
--    through the frame's own OnEvent, so the Blizzard code still decides what to update.
local guarded = {}
for _, name in ipairs({ "LFDQueueFrameCooldownFrame", "LFDQueueFrameRandomCooldownFrame" }) do
	local frame = _G[name]
	if frame and frame:IsEventRegistered("UNIT_AURA") and frame:GetScript("OnEvent") then
		frame:UnregisterEvent("UNIT_AURA")
		guarded[#guarded + 1] = frame
	end
end

if #guarded > 0 then
	local relay = CreateFrame("Frame")
	relay:RegisterEvent("UNIT_AURA")
	relay:SetScript("OnEvent", function(_, event, unit, ...)
		if type(unit) ~= "string" then
			return
		end
		for _, frame in ipairs(guarded) do
			local handler = frame:GetScript("OnEvent")
			if handler then
				handler(frame, event, unit, ...)
			end
		end
	end)
end

-- 2. Blizzard's UI has the level cap written in (ReputationFrame.lua) and hides the XP bar from there on. This server's
--    cap is 90. The bar redraws itself at a level-up, but not for a changed cap, so do that once at login.
MAX_PLAYER_LEVEL_TABLE[2] = math.max(MAX_PLAYER_LEVEL_TABLE[2] or 0, 90)
MAX_PLAYER_LEVEL = MAX_PLAYER_LEVEL_TABLE[GetAccountExpansionLevel()] or MAX_PLAYER_LEVEL

local login = CreateFrame("Frame")
login:RegisterEvent("PLAYER_LOGIN")
login:SetScript("OnEvent", function()
	if ReputationWatchBar_Update then
		ReputationWatchBar_Update()
	end
end)
