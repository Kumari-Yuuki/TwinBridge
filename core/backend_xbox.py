"""ViGEmBus Xbox 360 output backend with HD Rumble 2, 2D radial sticks, gyro aiming, optical mouse, and turbo."""

from __future__ import annotations

import asyncio
import math
import threading
import time
from dataclasses import dataclass
from enum import IntFlag
from typing import Callable, Optional

from .jc2_protocol import Ns2Bit, ParsedSideFrame
from .rumble_hd import attach_client, detach_client, get_sender, stop_all_senders
from .stick_cal import XboxStickCalibrator
from .win_input import VK_F12, WinInputInjector
from .xbox_hd_rumble import XboxHdRumbleSynthesizer

GYRO_MODES = ("off", "ads", "always")
EXTRA_BUTTON_CHOICES = ("ls", "rs", "a", "b", "x", "y", "lb", "rb", "none")

class XusbButton(IntFlag):
    """Standard XInput XUSB_GAMEPAD_* bitmasks matching vgamepad.XUSB_BUTTON."""

    XUSB_GAMEPAD_DPAD_UP = 0x0001
    XUSB_GAMEPAD_DPAD_DOWN = 0x0002
    XUSB_GAMEPAD_DPAD_LEFT = 0x0004
    XUSB_GAMEPAD_DPAD_RIGHT = 0x0008
    XUSB_GAMEPAD_START = 0x0010
    XUSB_GAMEPAD_BACK = 0x0020
    XUSB_GAMEPAD_LEFT_THUMB = 0x0040
    XUSB_GAMEPAD_RIGHT_THUMB = 0x0080
    XUSB_GAMEPAD_LEFT_SHOULDER = 0x0100
    XUSB_GAMEPAD_RIGHT_SHOULDER = 0x0200
    XUSB_GAMEPAD_GUIDE = 0x0400
    XUSB_GAMEPAD_A = 0x1000
    XUSB_GAMEPAD_B = 0x2000
    XUSB_GAMEPAD_X = 0x4000
    XUSB_GAMEPAD_Y = 0x8000


_EXTRA_BTN_MAP = {
    "ls": XusbButton.XUSB_GAMEPAD_LEFT_THUMB,
    "rs": XusbButton.XUSB_GAMEPAD_RIGHT_THUMB,
    "a": XusbButton.XUSB_GAMEPAD_A,
    "b": XusbButton.XUSB_GAMEPAD_B,
    "x": XusbButton.XUSB_GAMEPAD_X,
    "y": XusbButton.XUSB_GAMEPAD_Y,
    "lb": XusbButton.XUSB_GAMEPAD_LEFT_SHOULDER,
    "rb": XusbButton.XUSB_GAMEPAD_RIGHT_SHOULDER,
}


@dataclass
class _XboxSideState:
    connected: bool = False
    buttons: int = 0
    raw_x: int = 2048
    raw_y: int = 2048
    stick_x: float = 0.0
    stick_y: float = 0.0
    mouse_dx: int = 0
    mouse_dy: int = 0
    mouse_lift: int = 0


class GyroAimProcessor:
    """Automatic gyro bias calibration + angular-velocity aiming for Xbox stick or Win32 mouse."""

    def __init__(
        self,
        mode: str = "off",
        target: str = "stick",
        sensitivity: float = 2.5,
        anti_deadzone: float = 0.14,
    ) -> None:
        self.mode = mode if mode in GYRO_MODES else "off"
        self.target = target if target in ("stick", "mouse") else "stick"
        self.sensitivity = max(0.1, float(sensitivity))
        self.anti_deadzone = max(0.0, min(0.45, float(anti_deadzone)))

        self.bias_gx = 0.0
        self.bias_gy = 0.0
        self.bias_gz = 0.0
        self._still_samples: list[tuple[float, float, float]] = []
        self._last_time: float = 0.0
        self._out_x: float = 0.0
        self._out_y: float = 0.0

    def reset(self) -> None:
        self._still_samples.clear()
        self._last_time = 0.0
        self._out_x = 0.0
        self._out_y = 0.0

    def cycle_mode(self) -> str:
        idx = GYRO_MODES.index(self.mode)
        self.mode = GYRO_MODES[(idx + 1) % len(GYRO_MODES)]
        self._out_x = 0.0
        self._out_y = 0.0
        return self.mode

    def process(
        self,
        imu_raw: tuple[int, int, int, int, int, int],
        ads_held: bool,
        paused: bool = False,
        now: Optional[float] = None,
    ) -> tuple[float, float, float, float]:
        """Process JC2 imu_raw -> (stick_dx, stick_dy, mouse_dx_px, mouse_dy_px)."""
        t = time.monotonic() if now is None else float(now)
        dt = (t - self._last_time) if self._last_time > 0 else 0.01
        if dt > 0.08:
            dt = 0.01
        self._last_time = t

        gx_dps = imu_raw[3] / 16.384
        gy_dps = imu_raw[4] / 16.384
        gz_dps = imu_raw[5] / 16.384

        # Stationary auto-bias update
        raw_mag = max(abs(gx_dps - self.bias_gx), abs(gy_dps - self.bias_gy), abs(gz_dps - self.bias_gz))
        if raw_mag < 2.5 and max(abs(gx_dps), abs(gy_dps), abs(gz_dps)) < 6.0:
            self._still_samples.append((gx_dps, gy_dps, gz_dps))
            if len(self._still_samples) >= 25:
                n = float(len(self._still_samples))
                mx = sum(s[0] for s in self._still_samples) / n
                my = sum(s[1] for s in self._still_samples) / n
                mz = sum(s[2] for s in self._still_samples) / n
                if self.bias_gx == 0.0 and self.bias_gy == 0.0 and self.bias_gz == 0.0:
                    self.bias_gx, self.bias_gy, self.bias_gz = mx, my, mz
                else:
                    self.bias_gx = self.bias_gx * 0.7 + mx * 0.3
                    self.bias_gy = self.bias_gy * 0.7 + my * 0.3
                    self.bias_gz = self.bias_gz * 0.7 + mz * 0.3
                self._still_samples.clear()
        else:
            self._still_samples.clear()

        active = (self.mode == "always" and not paused) or (self.mode == "ads" and ads_held and not paused)
        if not active:
            self._out_x = 0.0
            self._out_y = 0.0
            return 0.0, 0.0, 0.0, 0.0

        # Yaw = -gz (turn right -> +x), Pitch = +gx (tilt up -> +stick_y / -mouse_y)
        yaw_dps = -(gz_dps - self.bias_gz)
        pitch_dps = +(gx_dps - self.bias_gx)

        dz_dps = 0.6
        if abs(yaw_dps) < dz_dps:
            yaw_dps = 0.0
        else:
            yaw_dps -= math.copysign(dz_dps, yaw_dps)
        if abs(pitch_dps) < dz_dps:
            pitch_dps = 0.0
        else:
            pitch_dps -= math.copysign(dz_dps, pitch_dps)

        if self.target == "mouse":
            px_scale = self.sensitivity * 8.0 * dt
            return 0.0, 0.0, yaw_dps * px_scale, -pitch_dps * px_scale

        # Stick target: ~160 dps / sensitivity = full stick deflection + anti-deadzone
        full_scale_dps = 160.0 / self.sensitivity
        vx = yaw_dps / full_scale_dps
        vy = pitch_dps / full_scale_dps

        # Light low-pass smoothing for crisp stick output without jitter
        self._out_x = self._out_x * 0.35 + vx * 0.65
        self._out_y = self._out_y * 0.35 + vy * 0.65

        mag = math.hypot(self._out_x, self._out_y)
        if mag < 0.01:
            return 0.0, 0.0, 0.0, 0.0
        clamped_mag = min(1.0, mag)
        out_mag = self.anti_deadzone + clamped_mag * (1.0 - self.anti_deadzone)
        scale = out_mag / mag
        return (
            max(-1.0, min(1.0, self._out_x * scale)),
            max(-1.0, min(1.0, self._out_y * scale)),
            0.0,
            0.0,
        )


class XboxBackend:
    """Virtual Xbox 360 gamepad backend powered by ViGEmBus with HD Rumble 2 & Switch 2 extras."""

    TURBO_HALF_PERIOD_S = 0.033  # ~15 Hz hold-turbo

    def __init__(
        self,
        nintendo_layout: bool = False,
        deadzone: float = 0.02,
        enable_rumble: bool = True,
        debug: bool = False,
        phys_travel: float = 900.0,
        response_curve: float = 1.0,
        xbox_rumble_mode: str = "hd_stereo",
        gyro_aim: str = "off",
        gyro_target: str = "stick",
        gyro_sens: float = 2.5,
        gyro_anti_deadzone: float = 0.14,
        optical_mouse: bool = False,
        gl_map: str = "ls",
        gr_map: str = "rs",
        win_input: Optional[WinInputInjector] = None,
        gamepad_factory=None,
        optical_mouse_sens: float = 0.45,
        sr_turbo: bool = True,
        on_log: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.nintendo_layout = bool(nintendo_layout)
        self.deadzone = max(0.0, min(0.3, float(deadzone)))
        self.enable_rumble = bool(enable_rumble)
        self.debug = bool(debug)
        self.gl_map = gl_map if gl_map in EXTRA_BUTTON_CHOICES else "ls"
        self.gr_map = gr_map if gr_map in EXTRA_BUTTON_CHOICES else "rs"
        self.optical_mouse_sens = max(0.05, min(3.0, float(optical_mouse_sens)))
        self.sr_turbo = bool(sr_turbo)
        self.on_log = on_log

        if gamepad_factory is not None:
            self.gamepad = gamepad_factory()
        else:
            import vgamepad as vg

            self.gamepad = vg.VX360Gamepad()
        self.calibrator = XboxStickCalibrator(
            phys_travel=phys_travel,
            deadzone=self.deadzone,
            gamma=response_curve,
        )
        self.rumble_synth = XboxHdRumbleSynthesizer(mode=xbox_rumble_mode)
        self.gyro = GyroAimProcessor(
            mode=gyro_aim,
            target=gyro_target,
            sensitivity=gyro_sens,
            anti_deadzone=gyro_anti_deadzone,
        )
        self.win_input = win_input if win_input is not None else WinInputInjector(enabled=True)
        self.optical_mouse_active = bool(optical_mouse)

        self.states: dict[str, _XboxSideState] = {"L": _XboxSideState(), "R": _XboxSideState()}
        self._state_lock = threading.RLock()
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self._ticker_task: Optional[asyncio.Task] = None
        self._turbo_event: Optional[asyncio.Event] = None
        self._stop = False
        self._last_debug = ""
        self._last_report_sig: Optional[tuple] = None

        # Edge-detection / combo state
        self._prev_capture = False
        self._prev_c = False
        self._c_chord_consumed = False
        self._prev_cr_chord = False
        self._gyro_offset_x = 0.0
        self._gyro_offset_y = 0.0

        try:
            self.gamepad.register_notification(callback_function=self._on_xbox_rumble)
        except Exception:
            pass

    def _on_xbox_rumble(self, client, target, large_motor: int, small_motor: int, led_number: int, user_data) -> None:
        if not self.enable_rumble:
            return
        with self._state_lock:
            subs = self.rumble_synth.synthesize(large_motor, small_motor)
        for side, (s0, s1, s2) in subs.items():
            key = "left" if side == "L" else "right"
            get_sender(key).feed_subframes(s0, s1, s2, hold_s=2.5)

    def _log(self, msg: str) -> None:
        print(msg)
        if self.on_log is not None:
            try:
                self.on_log(msg)
            except Exception:
                pass

    def _play_click_cue(self, side: str, clicks: int) -> None:
        if not self.enable_rumble:
            return
        key = "left" if side == "L" else "right"
        cues = self.rumble_synth.make_click_cue(clicks)
        if cues:
            s0, s1, s2 = cues[0]
            get_sender(key).feed_subframes(s0, s1, s2, hold_s=0.08 * len(cues))

    def _is_turbo_held(self) -> bool:
        L = self.states["L"]
        R = self.states["R"]
        return self.sr_turbo and bool(
            (L.connected and (L.buttons & Ns2Bit.SR_L)) or (R.connected and (R.buttons & Ns2Bit.SR_R))
        )

    def _notify_turbo_event(self) -> None:
        ev = self._turbo_event
        loop = self.loop
        if ev is None or loop is None or loop.is_closed():
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            ev.set()
        else:
            try:
                loop.call_soon_threadsafe(ev.set)
            except RuntimeError:
                pass

    async def _ticker_loop(self) -> None:
        ev = self._turbo_event
        if ev is None:
            ev = asyncio.Event()
            self._turbo_event = ev
        while not self._stop:
            with self._state_lock:
                turbo_held = self._is_turbo_held()
            if not turbo_held:
                ev.clear()
                await ev.wait()
                continue
            await asyncio.sleep(self.TURBO_HALF_PERIOD_S)
            if self._stop:
                break
            with self._state_lock:
                if self._is_turbo_held():
                    self._update_gamepad()

    def _ensure_ticker(self) -> None:
        if self._stop or self.loop is None or self.loop.is_closed():
            return
        if self._turbo_event is None:
            self._turbo_event = asyncio.Event()
        if self._ticker_task is None or self._ticker_task.done():
            self._ticker_task = self.loop.create_task(self._ticker_loop())

    def on_connect(self, side: str, client, loop: asyncio.AbstractEventLoop, _addr: str) -> None:
        with self._state_lock:
            self.loop = loop
            self.calibrator.reset_side(side)
            self.states[side] = _XboxSideState(connected=True)
        if self.enable_rumble:
            attach_client("left" if side == "L" else "right", client, loop)
        if not loop.is_closed():
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            if running is loop:
                self._ensure_ticker()
            else:
                loop.call_soon_threadsafe(self._ensure_ticker)

    def on_disconnect(self, side: str, _addr: str) -> None:
        detach_client("left" if side == "L" else "right")
        with self._state_lock:
            self.calibrator.reset_side(side)
            self.states[side] = _XboxSideState()
            if side == "R":
                self.gyro.reset()
                self._gyro_offset_x = 0.0
                self._gyro_offset_y = 0.0
                self.win_input.reset()
            self._update_gamepad()
        self._notify_turbo_event()

    def on_frame(self, frame: ParsedSideFrame, now: Optional[float] = None) -> None:
        side = frame.side
        click_cue: Optional[tuple[str, int]] = None
        log_msg: Optional[str] = None
        turbo_now = False
        with self._state_lock:
            st = self.states[side]
            st.connected = True
            st.buttons = int(frame.buttons)
            st.raw_x = frame.raw_x
            st.raw_y = frame.raw_y
            st.stick_x, st.stick_y = self.calibrator.normalize(side, frame.raw_x, frame.raw_y)
            st.mouse_dx = frame.mouse_dx
            st.mouse_dy = frame.mouse_dy
            st.mouse_lift = frame.mouse_lift

            L = self.states["L"]
            R = self.states["R"]

            # Capture button -> Win32 F12 Steam screenshot
            cap_now = bool(L.connected and (L.buttons & Ns2Bit.CAPTURE))
            if cap_now and not self._prev_capture:
                self.win_input.tap_vk(VK_F12)
            self._prev_capture = cap_now

            # C + R chord toggles Optical Mouse Mode; C alone (on release) cycles Gyro Aim
            if side == "R":
                c_now = bool(R.buttons & Ns2Bit.C)
                r_now = bool(R.buttons & Ns2Bit.R)
                cr_chord = c_now and r_now

                if cr_chord and not self._prev_cr_chord:
                    self._c_chord_consumed = True
                    self.optical_mouse_active = not self.optical_mouse_active
                    if not self.optical_mouse_active:
                        self.win_input.reset()
                    click_cue = ("R", 2 if self.optical_mouse_active else 1)
                    log_msg = f"[Xbox] 光学鼠标模式: {'开启' if self.optical_mouse_active else '关闭'}"
                self._prev_cr_chord = cr_chord

                if not c_now and self._prev_c:
                    if not self._c_chord_consumed:
                        new_mode = self.gyro.cycle_mode()
                        clicks = {"off": 1, "ads": 2, "always": 3}[new_mode]
                        click_cue = ("R", clicks)
                        log_msg = f"[Xbox] 陀螺仪瞄准模式 -> {new_mode}"
                    self._c_chord_consumed = False
                self._prev_c = c_now

                if self.optical_mouse_active:
                    if st.mouse_lift == 0 and (st.mouse_dx != 0 or st.mouse_dy != 0):
                        self.win_input.move_mouse_rel(
                            st.mouse_dx * self.optical_mouse_sens,
                            st.mouse_dy * self.optical_mouse_sens,
                        )
                    self.win_input.set_mouse_button("left", bool(R.buttons & Ns2Bit.R))
                    self.win_input.set_mouse_button("right", bool(R.buttons & Ns2Bit.ZR))
                    self.win_input.set_mouse_button("middle", bool(R.buttons & Ns2Bit.RS))
                    if abs(st.stick_y) > 0.15:
                        self.win_input.scroll_wheel(st.stick_y * 0.25)
                    self._gyro_offset_x = 0.0
                    self._gyro_offset_y = 0.0
                elif frame.has_imu:
                    ads_held = bool(L.connected and (L.buttons & Ns2Bit.ZL))
                    paused = bool(R.buttons & Ns2Bit.GR) and self.gyro.mode == "always"
                    gdx, gdy, mdx, mdy = self.gyro.process(frame.imu_raw, ads_held=ads_held, paused=paused, now=now)
                    self._gyro_offset_x = gdx
                    self._gyro_offset_y = gdy
                    if self.gyro.target == "mouse" and (mdx != 0.0 or mdy != 0.0):
                        self.win_input.move_mouse_rel(mdx, mdy)

            self._update_gamepad(now=now)
            turbo_now = self._is_turbo_held()

        if click_cue is not None:
            self._play_click_cue(click_cue[0], click_cue[1])
        if log_msg is not None:
            self._log(log_msg)
        if turbo_now:
            self._notify_turbo_event()

    def _update_gamepad(self, now: Optional[float] = None) -> None:
        L = self.states["L"]
        R = self.states["R"]

        turbo_held = self.sr_turbo and bool(
            (L.connected and (L.buttons & Ns2Bit.SR_L))
            or (R.connected and (R.buttons & Ns2Bit.SR_R))
        )
        t_now = time.monotonic() if now is None else float(now)
        turbo_phase_on = (not turbo_held) or (int(t_now / self.TURBO_HALF_PERIOD_S) % 2 == 0)

        w_buttons = 0
        lt_val = 0
        rt_val = 0
        lx_f = 0.0
        ly_f = 0.0
        rx_f = 0.0
        ry_f = 0.0

        def add_btn(flag: int, turboable: bool = False) -> None:
            nonlocal w_buttons
            if turboable and turbo_held and not turbo_phase_on:
                return
            w_buttons |= int(flag)

        if L.connected:
            b = L.buttons
            if b & Ns2Bit.UP: add_btn(XusbButton.XUSB_GAMEPAD_DPAD_UP)
            if b & Ns2Bit.DOWN: add_btn(XusbButton.XUSB_GAMEPAD_DPAD_DOWN)
            if b & Ns2Bit.LEFT: add_btn(XusbButton.XUSB_GAMEPAD_DPAD_LEFT)
            if b & Ns2Bit.RIGHT: add_btn(XusbButton.XUSB_GAMEPAD_DPAD_RIGHT)
            if b & (Ns2Bit.L | Ns2Bit.SL_L):
                add_btn(XusbButton.XUSB_GAMEPAD_LEFT_SHOULDER, turboable=True)
            if b & Ns2Bit.ZL:
                if not (turbo_held and not turbo_phase_on):
                    lt_val = 255
            if b & Ns2Bit.MINUS: add_btn(XusbButton.XUSB_GAMEPAD_BACK)
            if b & Ns2Bit.LS: add_btn(XusbButton.XUSB_GAMEPAD_LEFT_THUMB)
            if (b & Ns2Bit.GL) and self.gl_map in _EXTRA_BTN_MAP:
                add_btn(_EXTRA_BTN_MAP[self.gl_map], turboable=(self.gl_map in ("a", "b", "x", "y", "lb", "rb")))
            if (b & Ns2Bit.GR) and self.gr_map in _EXTRA_BTN_MAP and self.gyro.mode != "always":
                add_btn(_EXTRA_BTN_MAP[self.gr_map], turboable=(self.gr_map in ("a", "b", "x", "y", "lb", "rb")))
            lx_f, ly_f = L.stick_x, L.stick_y

        if R.connected:
            b = R.buttons
            if not self.optical_mouse_active:
                if self.nintendo_layout:
                    if b & Ns2Bit.A: add_btn(XusbButton.XUSB_GAMEPAD_A, turboable=True)
                    if b & Ns2Bit.B: add_btn(XusbButton.XUSB_GAMEPAD_B, turboable=True)
                    if b & Ns2Bit.X: add_btn(XusbButton.XUSB_GAMEPAD_X, turboable=True)
                    if b & Ns2Bit.Y: add_btn(XusbButton.XUSB_GAMEPAD_Y, turboable=True)
                else:
                    if b & Ns2Bit.B: add_btn(XusbButton.XUSB_GAMEPAD_A, turboable=True)
                    if b & Ns2Bit.A: add_btn(XusbButton.XUSB_GAMEPAD_B, turboable=True)
                    if b & Ns2Bit.Y: add_btn(XusbButton.XUSB_GAMEPAD_X, turboable=True)
                    if b & Ns2Bit.X: add_btn(XusbButton.XUSB_GAMEPAD_Y, turboable=True)

                if b & (Ns2Bit.R | Ns2Bit.SL_R):
                    add_btn(XusbButton.XUSB_GAMEPAD_RIGHT_SHOULDER, turboable=True)
                if b & Ns2Bit.ZR:
                    if not (turbo_held and not turbo_phase_on):
                        rt_val = 255
                if b & Ns2Bit.RS: add_btn(XusbButton.XUSB_GAMEPAD_RIGHT_THUMB)

                rx_f = max(-1.0, min(1.0, R.stick_x + self._gyro_offset_x))
                ry_f = max(-1.0, min(1.0, R.stick_y + self._gyro_offset_y))

            if b & Ns2Bit.PLUS: add_btn(XusbButton.XUSB_GAMEPAD_START)
            if b & Ns2Bit.HOME: add_btn(XusbButton.XUSB_GAMEPAD_GUIDE)
            if (b & Ns2Bit.GL) and self.gl_map in _EXTRA_BTN_MAP:
                add_btn(_EXTRA_BTN_MAP[self.gl_map], turboable=(self.gl_map in ("a", "b", "x", "y", "lb", "rb")))
            if (b & Ns2Bit.GR) and self.gr_map in _EXTRA_BTN_MAP and self.gyro.mode != "always":
                add_btn(_EXTRA_BTN_MAP[self.gr_map], turboable=(self.gr_map in ("a", "b", "x", "y", "lb", "rb")))

        lx_i = int(round(lx_f * 32767))
        ly_i = int(round(ly_f * 32767))
        rx_i = int(round(rx_f * 32767))
        ry_i = int(round(ry_f * 32767))

        sig = (w_buttons, lt_val, rt_val, lx_i, ly_i, rx_i, ry_i)
        if sig == self._last_report_sig:
            return
        self._last_report_sig = sig

        gp = self.gamepad
        gp.reset()
        if w_buttons:
            gp.press_button(w_buttons)
        gp.left_trigger(value=lt_val)
        gp.right_trigger(value=rt_val)
        gp.left_joystick_float(x_value_float=lx_f, y_value_float=ly_f)
        gp.right_joystick_float(x_value_float=rx_f, y_value_float=ry_f)
        gp.update()

        if self.debug:
            dbg = (
                f"btns=0x{w_buttons:04X} LT={lt_val} RT={rt_val} "
                f"LS=({lx_f:+.2f},{ly_f:+.2f}) RS=({rx_f:+.2f},{ry_f:+.2f}) "
                f"gyro={self.gyro.mode} mouse={self.optical_mouse_active}"
            )
            if dbg != self._last_debug:
                self._last_debug = dbg
                print(f"[DBG-XBOX] {dbg}")

    def close(self) -> None:
        self._stop = True
        self._notify_turbo_event()
        if self._ticker_task and not self._ticker_task.done():
            self._ticker_task.cancel()
        stop_all_senders()
        self.win_input.reset()
        try:
            unreg = getattr(self.gamepad, "unregister_notification", None)
            if callable(unreg):
                unreg()
        except Exception:
            pass
        with self._state_lock:
            try:
                self.gamepad.reset()
                self.gamepad.update()
            except Exception:
                pass
