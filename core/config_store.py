"""Persistent JSON configuration model for Hyperion 3 Ultra PC Bridge."""

from __future__ import annotations

import json
import math
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

from .runtime_paths import config_path

VALID_MODES = ("joycon1", "xbox")
VALID_UI_THEMES = ("steam", "liquid_glass")
VALID_COLOR_MODES = ("dark", "light", "system")
VALID_GLASS_VARIANTS = ("clear", "tinted")
VALID_LANGUAGES = ("system", "zh_CN", "en_US")
VALID_XBOX_RUMBLE_MODES = ("hd_stereo", "hd_mono", "basic")
VALID_GYRO_MODES = ("off", "ads", "always")
VALID_GYRO_TARGETS = ("stick", "mouse")
VALID_EXTRA_BTNS = ("ls", "rs", "a", "b", "x", "y", "lb", "rb", "none")


def _clamp_int(val: object, lo: int, hi: int, default: int) -> int:
    try:
        v = int(val)  # type: ignore[arg-type]
        return max(lo, min(hi, v))
    except Exception:
        return default


def _clamp_float(val: object, lo: float, hi: float, default: float) -> float:
    try:
        v = float(val)  # type: ignore[arg-type]
        if not math.isfinite(v):
            return default
        return max(lo, min(hi, v))
    except Exception:
        return default


@dataclass
class BridgeConfig:
    """User configuration persisted to config.json."""

    mode: str = "joycon1"
    enable_rumble: bool = True
    phys_travel: int = 900
    stick_deadband: int = 96
    nintendo_layout: bool = False
    deadzone: float = 0.02
    response_curve: float = 1.00
    xbox_rumble_mode: str = "hd_stereo"
    gyro_aim: str = "off"
    gyro_target: str = "stick"
    gyro_sens: float = 2.5
    gyro_anti_deadzone: float = 0.14
    optical_mouse: bool = False
    optical_mouse_sens: float = 0.45
    gl_map: str = "ls"
    gr_map: str = "rs"
    sr_turbo: bool = True
    sync_ble_rate: bool = True
    minimize_to_tray: bool = False
    ui_theme: str = "steam"
    color_mode: str = "dark"
    glass_variant: str = "clear"
    language: str = "system"

    def sanitized(self) -> "BridgeConfig":
        return BridgeConfig(
            mode=self.mode if self.mode in VALID_MODES else "joycon1",
            enable_rumble=bool(self.enable_rumble),
            phys_travel=_clamp_int(self.phys_travel, 500, 1600, 900),
            stick_deadband=_clamp_int(self.stick_deadband, 0, 400, 96),
            nintendo_layout=bool(self.nintendo_layout),
            deadzone=round(_clamp_float(self.deadzone, 0.0, 0.30, 0.02), 3),
            response_curve=round(_clamp_float(self.response_curve, 0.50, 2.20, 1.00), 2),
            xbox_rumble_mode=(
                self.xbox_rumble_mode if self.xbox_rumble_mode in VALID_XBOX_RUMBLE_MODES else "hd_stereo"
            ),
            gyro_aim=self.gyro_aim if self.gyro_aim in VALID_GYRO_MODES else "off",
            gyro_target=self.gyro_target if self.gyro_target in VALID_GYRO_TARGETS else "stick",
            gyro_sens=round(_clamp_float(self.gyro_sens, 0.5, 8.0, 2.5), 2),
            gyro_anti_deadzone=round(_clamp_float(self.gyro_anti_deadzone, 0.0, 0.35, 0.14), 3),
            optical_mouse=bool(self.optical_mouse),
            optical_mouse_sens=round(_clamp_float(self.optical_mouse_sens, 0.10, 2.00, 0.45), 2),
            gl_map=self.gl_map if self.gl_map in VALID_EXTRA_BTNS else "ls",
            gr_map=self.gr_map if self.gr_map in VALID_EXTRA_BTNS else "rs",
            sr_turbo=bool(self.sr_turbo),
            sync_ble_rate=bool(self.sync_ble_rate),
            minimize_to_tray=bool(self.minimize_to_tray),
            ui_theme=self.ui_theme if self.ui_theme in VALID_UI_THEMES else "steam",
            color_mode=self.color_mode if self.color_mode in VALID_COLOR_MODES else "dark",
            glass_variant=self.glass_variant if self.glass_variant in VALID_GLASS_VARIANTS else "clear",
            language=self.language if self.language in VALID_LANGUAGES else "system",
        )


def load_config(path: Optional[Path] = None) -> BridgeConfig:
    """Load BridgeConfig from JSON, returning sanitized defaults on missing/corrupt files."""
    target = Path(path) if path is not None else config_path()
    if not target.exists():
        return BridgeConfig()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return BridgeConfig()
        defaults = asdict(BridgeConfig())
        merged = {k: raw.get(k, defaults[k]) for k in defaults}
        return BridgeConfig(**merged).sanitized()
    except Exception:
        return BridgeConfig()


def save_config(cfg: BridgeConfig, path: Optional[Path] = None) -> None:
    """Atomically save sanitized BridgeConfig to UTF-8 JSON."""
    target = Path(path) if path is not None else config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(asdict(cfg.sanitized()), ensure_ascii=False, indent=2)

    fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), prefix=".cfg_", suffix=".tmp", text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.remove(tmp_name)
        except Exception:
            pass
        target.write_text(payload, encoding="utf-8")
