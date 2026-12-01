--!strict
-- Pilot Mod: NaniteHud upgraded to Orion API v2 (@orion/v1)
-- Uses Vulkan Overlay HUD (zero .MBIN required) + persistent SaveService storage.

local nms = require("@orion/v1")
local Player = nms:GetService("Player")
local HudService = nms:GetService("HudService")
local InputService = nms:GetService("InputService")
local RunService = nms:GetService("RunService")
local SaveService = nms:GetService("SaveService")

local Enum = nms.Enum
local Color3 = nms.Color3

local NANITE_REWARD = 1000
local visible = false
local totalClaimed: number = SaveService:Read("totalClaimed", 0) or 0

local Mod = {}

function Mod.onBoot()
	-- Press L to toggle the Vulkan Overlay Nanite HUD
	InputService:BindAction("ToggleNaniteHud", Enum.KeyCode.L, function()
		visible = not visible
		HudService:SetOverlayVisible(visible)
		HudService:Notify("Nanite HUD", if visible then "HUD Shown (Press K to claim)" else "HUD Hidden", "info", 2.5)
	end)

	-- Press K while HUD is visible to claim Nanites
	InputService:BindAction("ClaimNanites", Enum.KeyCode.K, function()
		if not visible then return end
		if Player:AwardNanites(NANITE_REWARD) then
			totalClaimed += NANITE_REWARD
			SaveService:Write("totalClaimed", totalClaimed)
			HudService:Notify("Nanite HUD", "+1,000 Nanites! Total: " .. tostring(totalClaimed), "success", 3.0)
		end
	end)

	-- Render clean Vulkan 2D Overlay panel when visible (works natively in NMS with zero .MBIN!)
	local bg = Color3.fromHex("#13161E"):ToRGBA(0.88)
	local accent = Color3.fromHex("#38BDF8"):ToRGBA(1.0)
	local textCol = Color3.fromHex("#ECEEF2"):ToRGBA(1.0)

	RunService.RenderStepped:Connect(function(_dt: number)
		if not visible then return end
		HudService:BeginFrame()
		HudService:DrawRect(32, 32, 300, 96, bg)
		HudService:DrawRect(32, 32, 300, 3, accent)
		HudService:DrawText(46, 46, "NANITE TERMINAL (@orion/v1)", accent, 1.0)
		HudService:DrawText(46, 72, "Location: " .. tostring(Player.Location), textCol, 0.9)
		HudService:DrawText(46, 94, "Total Claimed: " .. tostring(totalClaimed) .. "  [K] Claim", textCol, 0.9)
		HudService:EndFrame()
	end)
end

function Mod.onUnload()
	HudService:SetOverlayVisible(false)
	nms:Shutdown()
end

return Mod
