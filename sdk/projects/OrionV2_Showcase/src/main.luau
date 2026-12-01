--!strict
-- ============================================================================
-- Orion API v1 (@orion/v1) — No Man's Sky Showcase Mod
-- Hold Left Shift for smooth Flash Super-Speed + Dynamic FOV Tween!
-- Press F8 to toggle Super-Mode (Infinite Sprint + Jetpack + Fast Ship Hover).
-- ============================================================================

local nms = require("@orion/v1")
local Exosuit = nms:GetService("Exosuit")
local Starship = nms:GetService("Starship")
local World = nms:GetService("World")
local Environment = nms:GetService("Environment")
local RunService = nms:GetService("RunService")
local InputService = nms:GetService("InputService")
local TweenService = nms:GetService("TweenService")
local HudService = nms:GetService("HudService")
local SaveService = nms:GetService("SaveService")

local Enum = nms.Enum
local TweenInfo = nms.TweenInfo

local Mod = {}
local superMode = false
local isSprintingFast = false
local activeTween: any = nil

function Mod.onBoot()
	superMode = SaveService:Read("super_mode", false) == true

	Exosuit:GetPropertyChangedSignal("RunSpeed"):Connect(function(newSpeed)
		if newSpeed > 30 then
			World.Camera.FieldOfView = 105
		end
	end)

	Environment.StormChanged:Connect(function(inStorm)
		HudService:Notify(
			"Weather Alert",
			if inStorm then "Planetary storm detected!" else "Storm cleared.",
			if inStorm then "warning" else "info",
			3
		)
	end)

	InputService:BindAction("ToggleSuperMode", Enum.KeyCode.F8, function()
		superMode = not superMode
		SaveService:Write("super_mode", superMode)
		if superMode then
			Exosuit:EnableInfiniteSprint(true)
			Exosuit:EnableInfiniteJetpack(true)
			Exosuit.JetpackMaxSpeed = 28
			Starship.HoverMaxSpeed = 140
			HudService:Notify("Orion v2", "Super-Mode ENABLED (Hold Shift for Flash Speed)", "success", 3)
		else
			Exosuit:ResetAll()
			Starship:ResetAll()
			World.Camera:Reset()
			HudService:Notify("Orion v2", "Super-Mode DISABLED (Vanilla restored)", "info", 3)
		end
	end)

	RunService.Heartbeat:Connect(function(_dt)
		if not superMode then return end
		local shiftDown = InputService:IsKeyDown(Enum.KeyCode.LeftShift)
		if shiftDown and not isSprintingFast then
			isSprintingFast = true
			if activeTween then activeTween:Cancel() end
			activeTween = TweenService:Create(
				Exosuit,
				TweenInfo.new(0.35, Enum.EasingStyle.Quad, Enum.EasingDirection.Out),
				{ RunSpeed = 42, WalkSpeed = 20 }
			)
			activeTween:Play()
		elseif not shiftDown and isSprintingFast then
			isSprintingFast = false
			if activeTween then activeTween:Cancel() end
			activeTween = TweenService:Create(
				Exosuit,
				TweenInfo.new(0.25, Enum.EasingStyle.Quad, Enum.EasingDirection.Out),
				{ RunSpeed = 8, WalkSpeed = 4.4 }
			)
			activeTween:Play()
			World.Camera:Reset()
		end
	end)
end

function Mod.onUnload()
	nms:Shutdown()
end

return Mod
