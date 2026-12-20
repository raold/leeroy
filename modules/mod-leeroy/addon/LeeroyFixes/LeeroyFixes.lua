-- Leeroy UI Fixes: small guards for Blizzard UI errors seen on this server.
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
