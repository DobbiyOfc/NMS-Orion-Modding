--!strict
--!native
-- SuperSpeed_FlashMode — Upgraded to Orion API v2 (@orion/v2)
-- Hold Shift for smooth Flash Super-Speed, press F8 to toggle.

local nms = require("@orion/v2")
local Exosuit = nms:GetService("Exosuit")
local InputService = nms:GetService("InputService")
local RunService = nms:GetService("RunService")
local TweenService = nms:GetService("TweenService")
local HudService = nms:GetService("HudService")

local Enum = nms.Enum
local TweenInfo = nms.TweenInfo

local FlashSprint = {}

local isActive = false
local modEnabled = true
local activeTween: any = nil

local function applySuperSpeed()
	if activeTween then activeTween:Cancel() end
	Exosuit.JetpackMaxSpeed = 28.0
	Exosuit.JetpackFillRate = 5.0
	activeTween = TweenService:Create(
		Exosuit,
		TweenInfo.new(0.25, Enum.EasingStyle.Quad, Enum.EasingDirection.Out),
		{ RunSpeed = 48.0, WalkSpeed = 24.0 }
	)
	activeTween:Play()
end

local function restoreNormalSpeed()
	if activeTween then activeTween:Cancel() end
	Exosuit:ResetAll()
end

function FlashSprint.onBoot()
	nms.v1.runtime.log("INFO", "Flash Sprint (@orion/v2) loaded — Hold Shift for SuperSpeed, F8 to toggle")
	InputService:BindAction("ToggleFlashSprint", Enum.KeyCode.F8, function()
		modEnabled = not modEnabled
		if not modEnabled and isActive then
			isActive = false
			restoreNormalSpeed()
		end
		local state = if modEnabled then "ENABLED" else "DISABLED"
		HudService:Notify("Flash Sprint", "SuperSpeed " .. state, if modEnabled then "success" else "info", 2.5)
	end)

	RunService.Heartbeat:Connect(function(_dt: number)
		if not modEnabled then return end
		local shiftDown = InputService:IsKeyDown(Enum.KeyCode.LeftShift)
			or InputService:IsKeyDown(Enum.KeyCode.RightShift)
			or InputService:IsKeyDown(Enum.KeyCode.Shift)

		if shiftDown and not isActive then
			isActive = true
			applySuperSpeed()
		elseif not shiftDown and isActive then
			isActive = false
			restoreNormalSpeed()
		end
	end)
end

function FlashSprint.onUnload()
	isActive = false
	nms:Shutdown()
end

return FlashSprint
