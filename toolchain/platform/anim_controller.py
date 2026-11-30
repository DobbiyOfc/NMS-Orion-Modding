"""Phase 4: Runtime Animation Controller & LookAt/IK Solver (`AnimController`).

Maps FSM states to named NMS `.ANIM.MBIN` clips and bridges playback commands
to `cTkAnimationComponent` via `RTTIExplorerAPI` when bound to a live entity.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class AnimClipState:
    clip_name: str = "IDLE"
    speed: float = 1.0
    blend_time: float = 0.2
    loop: bool = True
    elapsed: float = 0.0


@dataclass
class LookAtTarget:
    yaw_deg: float = 0.0
    pitch_deg: float = 0.0
    target_pos: Optional[tuple[float, float, float]] = None


class AnimController:
    """Manages clip playback, state-to-clip mapping, and head/turret LookAt."""

    DEFAULT_STATE_MAP: dict[str, str] = {
        "Idle": "IDLE",
        "Following": "WALK",
        "Roaming": "WALK",
        "Working": "ACTION_WORK",
        "Returning": "RUN",
        "Charging": "IDLE_CHARGE",
        "Defending": "ATTACK",
        "Inactive": "SHUTDOWN",
    }

    def __init__(
        self,
        rtti_api: Any = None,
        attachment_ptr: int = 0,
        state_map: Optional[dict[str, str]] = None,
    ) -> None:
        self._rtti = rtti_api
        self.attachment_ptr = attachment_ptr
        self.state_map = dict(self.DEFAULT_STATE_MAP)
        if state_map:
            self.state_map.update(state_map)
        self.current = AnimClipState()
        self.look_at_state = LookAtTarget()
        self.history: list[str] = []

    def bind_live_attachment(self, attachment_ptr: int) -> None:
        self.attachment_ptr = int(attachment_ptr)

    def play(self, clip_name: str, blend: float = 0.2, speed: float = 1.0, loop: bool = True) -> AnimClipState:
        self.current = AnimClipState(
            clip_name=clip_name,
            speed=float(speed),
            blend_time=float(blend),
            loop=bool(loop),
            elapsed=0.0,
        )
        self.history.append(clip_name)
        if len(self.history) > 64:
            self.history.pop(0)
        return self.current

    def sync_from_state(self, state_name: str) -> AnimClipState:
        clip = self.state_map.get(state_name, "IDLE")
        if clip != self.current.clip_name:
            return self.play(clip)
        return self.current

    def set_speed(self, speed: float) -> None:
        self.current.speed = float(speed)

    def look_at(self, actor_pos: tuple[float, float, float], target_pos: tuple[float, float, float]) -> LookAtTarget:
        dx = target_pos[0] - actor_pos[0]
        dy = target_pos[1] - actor_pos[1]
        dz = target_pos[2] - actor_pos[2]
        horiz = math.sqrt(dx * dx + dz * dz)
        yaw = math.degrees(math.atan2(dx, dz)) if horiz > 1e-4 else 0.0
        pitch = math.degrees(math.atan2(dy, max(horiz, 1e-4)))
        self.look_at_state = LookAtTarget(yaw_deg=yaw, pitch_deg=pitch, target_pos=target_pos)
        return self.look_at_state

    def tick(self, dt: float) -> None:
        self.current.elapsed += max(0.0, float(dt)) * self.current.speed

    def discover_native_anim_methods(self) -> list[str]:
        """Query RTTIExplorerAPI for cTkAnimationComponent methods if available."""
        if self._rtti is None or not hasattr(self._rtti, "search_classes"):
            return []
        try:
            hits = self._rtti.search_classes("AnimationComponent")
            return [str(h) for h in hits]
        except Exception:
            return []
