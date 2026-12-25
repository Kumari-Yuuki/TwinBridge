"""Stick calibration: viiper 12-bit Joy-Con calibration and Xbox float axis normalization."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class _SideCenter:
    cx: int = 2048
    cy: int = 2048
    locked: bool = False


class ViiperStickCalibrator:
    """viiper stick calibration (center 2048 / travel 2047 / phys_travel 900 / deadband 96).

    Captures the controller's resting neutral center on the first valid packet near 2048
    so unit-specific TMR rest offsets (typically 2048,2048 on NYXI Hyperion 3 Ultra)
    always re-center cleanly without drift, then stretches physical travel to 0..4095.
    """

    STD_CENTER = 2048
    STD_TRAVEL = 2047
    DEFAULT_PHYS_TRAVEL = 900
    DEFAULT_DEADBAND = 96

    def __init__(self, phys_travel: int = DEFAULT_PHYS_TRAVEL, deadband: int = DEFAULT_DEADBAND) -> None:
        self.phys_travel = max(200, int(phys_travel))
        self.deadband = max(0, int(deadband))
        self._centers: dict[str, _SideCenter] = {"L": _SideCenter(), "R": _SideCenter()}

    def reset_side(self, side: str) -> None:
        key = "L" if side.upper().startswith("L") else "R"
        self._centers[key] = _SideCenter()

    def calibrate_12bit(self, side: str, raw_x: int, raw_y: int) -> tuple[int, int]:
        key = "L" if side.upper().startswith("L") else "R"
        sc = self._centers[key]
        if not sc.locked:
            if 1800 <= raw_x <= 2300 and 1800 <= raw_y <= 2300:
                sc.cx = int(raw_x)
                sc.cy = int(raw_y)
            sc.locked = True

        std = self.STD_CENTER
        x = int(raw_x) - sc.cx + std
        y = int(raw_y) - sc.cy + std
        dz = self.deadband
        scale = self.STD_TRAVEL / float(self.phys_travel)

        def remap(v: int) -> int:
            d = v - std
            if abs(d) <= dz:
                return std
            sign = 1 if d > 0 else -1
            out = round(std + sign * ((abs(d) - dz) * scale + dz))
            if out < 0:
                return 0
            if out > 4095:
                return 4095
            return int(out)

        return remap(x), remap(y)


def normalize_xbox_axis(raw: int, center: float, span: float, deadzone: float) -> float:
    """Normalize a 12-bit stick reading into [-1.0, +1.0] for Xbox 360 mode."""
    val = (raw - center) / span
    if val > 1.0:
        val = 1.0
    elif val < -1.0:
        val = -1.0
    if abs(val) < deadzone:
        return 0.0
    sign = 1.0 if val > 0 else -1.0
    return sign * (abs(val) - deadzone) / (1.0 - deadzone)


def normalize_xbox_stick_2d(
    raw_x: int,
    raw_y: int,
    center_x: float,
    center_y: float,
    span_x: float,
    span_y: float,
    deadzone: float = 0.05,
    gamma: float = 1.0,
) -> tuple[float, float]:
    """Normalize a 2D stick vector using a true circular radial deadzone and gamma curve.

    Preserves exact diagonal direction (zero axial snapping) and scales smoothly from
    the deadzone edge (0.0) to full circular rim (1.0).
    """
    nx = (raw_x - center_x) / max(1.0, span_x)
    ny = (raw_y - center_y) / max(1.0, span_y)
    r = math.hypot(nx, ny)
    if r <= deadzone or r < 1e-9:
        return 0.0, 0.0

    # Clamp radial magnitude to unit circle if physical travel exceeds nominal span
    r_clamped = min(1.0, r)
    scaled_r = (r_clamped - deadzone) / max(1e-6, 1.0 - deadzone)
    if gamma != 1.0 and gamma > 0.0:
        scaled_r = math.pow(scaled_r, gamma)

    ux = nx / r
    uy = ny / r
    out_x = max(-1.0, min(1.0, ux * scaled_r))
    out_y = max(-1.0, min(1.0, uy * scaled_r))
    return out_x, out_y


@dataclass
class _XboxCalState:
    center_x: float = 2048.0
    center_y: float = 2048.0
    locked_center: bool = False


class XboxStickCalibrator:
    """2D radial stick calibrator for Xbox 360 mode (strictly follows phys_travel without rim shrinkage)."""

    def __init__(
        self,
        phys_travel: float = 900.0,
        deadzone: float = 0.02,
        gamma: float = 1.0,
    ) -> None:
        self.phys_travel = max(200.0, float(phys_travel))
        self.deadzone = max(0.0, min(0.4, float(deadzone)))
        self.gamma = max(0.2, min(3.0, float(gamma)))
        self._sides: dict[str, _XboxCalState] = {
            "L": _XboxCalState(),
            "R": _XboxCalState(),
        }

    def reset_side(self, side: str) -> None:
        key = "L" if side.upper().startswith("L") else "R"
        self._sides[key] = _XboxCalState()

    def normalize(self, side: str, raw_x: int, raw_y: int) -> tuple[float, float]:
        key = "L" if side.upper().startswith("L") else "R"
        st = self._sides[key]
        if not st.locked_center:
            if 1800 <= raw_x <= 2300 and 1800 <= raw_y <= 2300:
                st.center_x = float(raw_x)
                st.center_y = float(raw_y)
            st.locked_center = True

        span = self.phys_travel
        return normalize_xbox_stick_2d(
            raw_x,
            raw_y,
            st.center_x,
            st.center_y,
            span,
            span,
            deadzone=self.deadzone,
            gamma=self.gamma,
        )
