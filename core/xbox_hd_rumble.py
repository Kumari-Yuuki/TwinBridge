"""Psychoacoustic XInput -> HD Rumble 2 3-subframe synthesizer for NYXI Hyperion 3 Ultra."""

from __future__ import annotations

import math
import time
from typing import Optional

from .rumble_hd import JC2_HF_FREQ, JC2_LF_FREQ, encode_jc2, neutral_jc2


class XboxHdRumbleSynthesizer:
    """Synthesizes 3-subframe (3 x 12ms) Switch 2 HD Rumble 2 envelopes from XInput motors.

    Overcomes XInput's 2-motor (8-bit large/small) ceiling with:
      1. Perceptual gamma curves so quiet textures overcome LRA stiction.
      2. Dynamic LRA frequency modulation mimicking physical motor spin-up pitch.
      3. 3-subframe (12ms) transient impact attack vs smooth envelope interpolation.
      4. Asymmetric Left/Right stereo haptic stage ('hd_stereo') mirroring Xbox L/R motors.
    """

    VALID_MODES = ("hd_stereo", "hd_mono", "basic")

    def __init__(self, mode: str = "hd_stereo") -> None:
        self.mode = mode if mode in self.VALID_MODES else "hd_stereo"
        self._prev_lf_norm = 0.0
        self._prev_hf_norm = 0.0
        self._prev_large_raw = 0
        self._prev_small_raw = 0
        self._last_time = 0.0

    def reset(self) -> None:
        self._prev_lf_norm = 0.0
        self._prev_hf_norm = 0.0
        self._prev_large_raw = 0
        self._prev_small_raw = 0
        self._last_time = 0.0

    @staticmethod
    def _perceptual_lf(val_0_255: int) -> float:
        if val_0_255 <= 2:
            return 0.0
        return math.pow(min(255, int(val_0_255)) / 255.0, 0.78)

    @staticmethod
    def _perceptual_hf(val_0_255: int) -> float:
        if val_0_255 <= 2:
            return 0.0
        return math.pow(min(255, int(val_0_255)) / 255.0, 0.72)

    def _encode_pair(self, lf_norm: float, hf_norm: float, lf_freq: int, hf_freq: int, side: str) -> bytes:
        if self.mode == "basic":
            mono = max(lf_norm, hf_norm)
            return encode_jc2(0.0, mono * 65535.0, hf_freq=JC2_LF_FREQ, lf_freq=JC2_LF_FREQ)

        if self.mode == "hd_stereo":
            if side == "L":
                s_lf = lf_norm * 1.00
                s_hf = hf_norm * 0.45
            else:
                s_lf = lf_norm * 0.50
                s_hf = hf_norm * 1.00
        else:
            s_lf = lf_norm
            s_hf = hf_norm

        return encode_jc2(
            min(1.0, s_hf) * 65535.0,
            min(1.0, s_lf) * 65535.0,
            hf_freq=hf_freq,
            lf_freq=lf_freq,
        )

    def synthesize(
        self,
        large_motor: int,
        small_motor: int,
        now: Optional[float] = None,
    ) -> dict[str, tuple[bytes, bytes, bytes]]:
        t = time.monotonic() if now is None else float(now)
        large_raw = max(0, min(255, int(large_motor)))
        small_raw = max(0, min(255, int(small_motor)))

        if large_raw <= 2 and small_raw <= 2:
            self.reset()
            n = neutral_jc2()
            return {"L": (n, n, n), "R": (n, n, n)}

        lf_target = self._perceptual_lf(large_raw)
        hf_target = self._perceptual_hf(small_raw)

        # Dynamic carrier pitch (slides upward with intensity like physical spin-up)
        lf_freq = int(round(0x0F6 + (0x122 - 0x0F6) * lf_target))
        hf_freq = int(round(0x16C + (0x1A0 - 0x16C) * hf_target))

        dt = t - self._last_time if self._last_time > 0 else 1.0
        dl = large_raw - self._prev_large_raw
        ds = small_raw - self._prev_small_raw
        is_transient = (dl >= 35 or ds >= 35) and (dt <= 0.15 or (self._prev_large_raw <= 2 and self._prev_small_raw <= 2))

        out: dict[str, tuple[bytes, bytes, bytes]] = {}
        if self.mode == "basic":
            sub = self._encode_pair(lf_target, hf_target, JC2_LF_FREQ, JC2_LF_FREQ, "L")
            out["L"] = (sub, sub, sub)
            out["R"] = (sub, sub, sub)
        elif is_transient:
            # 3-subframe attack envelope: 0..12ms punch -> 12..24ms settle -> 24..36ms sustain
            lf_sub0 = min(1.0, lf_target * 1.22)
            hf_sub0 = min(1.0, max(hf_target * 1.20, lf_target * 0.42))
            lf_sub1 = min(1.0, lf_target * 1.08)
            hf_sub1 = min(1.0, hf_target * 1.08)

            hf_freq_punch = min(0x3FF, hf_freq + 0x14)
            lf_freq_punch = min(0x3FF, lf_freq + 0x0A)
            for side in ("L", "R"):
                s0 = self._encode_pair(lf_sub0, hf_sub0, lf_freq_punch, hf_freq_punch, side)
                s1 = self._encode_pair(lf_sub1, hf_sub1, lf_freq, hf_freq, side)
                s2 = self._encode_pair(lf_target, hf_target, lf_freq, hf_freq, side)
                out[side] = (s0, s1, s2)
        else:
            # Smooth 3-step envelope interpolation from previous state to target
            l0 = self._prev_lf_norm + (lf_target - self._prev_lf_norm) * 0.34
            h0 = self._prev_hf_norm + (hf_target - self._prev_hf_norm) * 0.34
            l1 = self._prev_lf_norm + (lf_target - self._prev_lf_norm) * 0.67
            h1 = self._prev_hf_norm + (hf_target - self._prev_hf_norm) * 0.67
            for side in ("L", "R"):
                s0 = self._encode_pair(l0, h0, lf_freq, hf_freq, side)
                s1 = self._encode_pair(l1, h1, lf_freq, hf_freq, side)
                s2 = self._encode_pair(lf_target, hf_target, lf_freq, hf_freq, side)
                out[side] = (s0, s1, s2)

        self._prev_lf_norm = lf_target
        self._prev_hf_norm = hf_target
        self._prev_large_raw = large_raw
        self._prev_small_raw = small_raw
        self._last_time = t
        return out

    @staticmethod
    def make_click_cue(clicks: int = 1) -> list[tuple[bytes, bytes, bytes]]:
        """Generate short tactile HD click envelopes (1..3 clicks) for mode toggles."""
        click_hi = encode_jc2(0.55 * 65535.0, 0.25 * 65535.0, hf_freq=JC2_HF_FREQ + 0x18, lf_freq=JC2_LF_FREQ)
        n = neutral_jc2()
        cues: list[tuple[bytes, bytes, bytes]] = []
        for _ in range(max(1, min(3, int(clicks)))):
            cues.append((click_hi, n, n))
        return cues
