"""Comprehensive unit + live HIDMaestro + SDL2 6-sensor verification suite."""

from __future__ import annotations

import ctypes
import math
import os
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.backend_joycon1 import JoyCon1Backend, ns2_hat_degrees, ns2_to_hm
from core.backend_xbox import XboxBackend
from core.device_cleanup import cleanup_joycon1_devices, count_own_devices
from core.env_config import env_bool
from core.imu_proc import imu_jc2_to_jc1
from core.jc2_protocol import (
    CMD_RESP_1_UUID,
    CMD_WRITE_UUID,
    REPORT_05_UUID,
    SIDE_UUIDS,
    Ns2Bit,
    NyxiBleManager,
    ParsedSideFrame,
    QuatMotionDecoder,
    _decode_power_byte,
    build_official_cmd14_init_commands,
    parse_report_05,
    parse_report_07_left,
    parse_report_08_right,
)
from core.rumble_hd import (
    FRAME_LEN,
    JC1_NEUTRAL,
    HdRumbleSender,
    build_frame,
    build_frame_3sub,
    decode_jc2,
    encode_jc2,
    jc1_block_to_jc2,
    jc1_hf_amp16,
    jc1_lf_amp16,
    neutral_jc2,
)
from core.stick_cal import ViiperStickCalibrator, XboxStickCalibrator
from core.win_input import INPUT, WinInputInjector
from core.xbox_hd_rumble import XboxHdRumbleSynthesizer


def test_viiper_stick_calibration() -> None:
    print("[1/5] Testing viiper stick calibration (center 2048 / travel 2047 / phys 900 / deadband 96)...")
    cal = ViiperStickCalibrator(phys_travel=900, deadband=96)
    assert cal.calibrate_12bit("L", 2048, 2048) == (2048, 2048)
    assert cal.calibrate_12bit("L", 2048 + 96, 2048 - 96) == (2048, 2048)
    assert cal.calibrate_12bit("L", 2048 - 95, 2048 + 50) == (2048, 2048)

    rx, ry = cal.calibrate_12bit("L", 2048 + 900, 2048 - 900)
    assert rx >= 3970, f"expected >= 3970 at phys +900, got {rx}"
    assert ry <= 126, f"expected <= 126 at phys -900, got {ry}"

    mx, my = cal.calibrate_12bit("L", 2048 + 960, 2048 - 960)
    assert (mx, my) == (4095, 0), f"expected (4095, 0), got {(mx, my)}"

    cal.reset_side("R")
    # Simulate slightly off-center physical rest (2040, 2055) -> re-bases cleanly to 2048
    assert cal.calibrate_12bit("R", 2040, 2055) == (2048, 2048)
    assert cal.calibrate_12bit("R", 2040 + 960, 2055 - 960) == (4095, 0)
    print("  PASS: viiper calibration")


def test_real_nyxi_packets() -> None:
    print("[2/5] Testing real NYXI Hyperion 3 Ultra 63-byte packets (buttons, stick, 30-byte IMU)...")
    # Captured live from NYXI NJ22Ultra-L (task-92 #1 and #2)
    left_pkt1 = bytes.fromhex(
        "00200000000008800000000000001e8990080c00b3ad0002bafd0001335f8000"
        "008d080000350900003d0a0000000000000000000000000000000000000000"
    )
    left_pkt2 = bytes.fromhex(
        "01200000000008800000000000001e9180000c00d1ab0002320b0181a6718000"
        "00ce08000014090000050a0000000000000000000000000000000000000000"
    )
    # Captured live from NYXI NJ22Ultra-R (task-92 #1: A button = 0x02 at byte 2)
    right_pkt1 = bytes.fromhex(
        "0020020000000880000000000000001e2661120c005f62050243010281d73980"
        "000014fb000097090000330c00000000000000000000000000000000000000"
    )

    dec_l = QuatMotionDecoder()
    f1 = parse_report_07_left(left_pkt1, dec_l)
    assert f1 is not None
    assert (f1.raw_x, f1.raw_y) == (2048, 2048)
    assert f1.battery_pct == 100 and not f1.charging
    assert _decode_power_byte(0x20) == (100, False)
    assert _decode_power_byte(0x21) == (100, True)
    assert _decode_power_byte(0x22) == (100, True)
    assert _decode_power_byte(0x23) == (100, True)
    assert _decode_power_byte(0x24) == (100, False)
    assert _decode_power_byte(0x1C) == (88, False)
    assert _decode_power_byte(0x18) == (75, False)
    assert _decode_power_byte(0x10) == (50, False)
    assert _decode_power_byte(0x08) == (25, False)
    assert _decode_power_byte(0x00) == (0, False)
    assert f1.has_imu
    ax, ay, az, gx, gy, gz = f1.imu_raw
    anorm = math.sqrt(ax * ax + ay * ay + az * az)
    assert 3800 <= anorm <= 4400, f"L accel norm out of 1G range: {anorm}"

    f2 = parse_report_07_left(left_pkt2, dec_l)
    assert f2 is not None and f2.has_imu
    _, _, _, gx2, gy2, gz2 = f2.imu_raw
    assert max(abs(gx2), abs(gy2), abs(gz2)) < 150, f"hand-held gyro unexpectedly high: {(gx2, gy2, gz2)}"

    dec_r = QuatMotionDecoder()
    fr = parse_report_08_right(right_pkt1, dec_r)
    assert fr is not None
    assert (fr.raw_x, fr.raw_y) == (2048, 2048)
    assert fr.buttons & Ns2Bit.A
    assert fr.has_imu
    rax, ray, raz, *_ = fr.imu_raw
    ranorm = math.sqrt(rax * rax + ray * ray + raz * raz)
    assert 3800 <= ranorm <= 4400, f"R accel norm out of 1G range: {ranorm}"

    # Verify synthetic quaternion step produces non-zero gyro on rotation axis
    dec_syn = QuatMotionDecoder()
    def make_quat_motion(theta_rad: float, delta: int = 8) -> bytes:
        w = math.cos(theta_rad / 2.0)
        z = math.sin(theta_rad / 2.0)
        q_idx = 3  # swiz (0,1,2,3) -> q[0]=w, q[1]=x, q[2]=y, q[3]=z
        scale = float(0x1FFFFFF)
        # When w is normalized slot, q[sw[0]] = w, and q[sw[1..3]] hold (x,y,z) scaled by w
        x_int = int(round((0.0 / w + 1.0) * 0.5 * scale))
        y_int = int(round((0.0 / w + 1.0) * 0.5 * scale))
        z_int = int(round((z / w + 1.0) * 0.5 * scale))
        buf = bytearray(30)
        buf[0] = 0
        buf[1] = (delta & 0x0F) << 4
        buf[2] = (delta >> 4) & 0xFF
        buf[4] = q_idx
        buf[5] = (x_int & 0x7F) << 1
        buf[6] = (x_int >> 7) & 0xFF
        buf[7] = (x_int >> 15) & 0xFF
        buf[8] = (x_int >> 23) & 0x03
        buf[9] = y_int & 0xFF
        buf[10] = (y_int >> 8) & 0xFF
        buf[11] = (y_int >> 16) & 0xFF
        buf[12] = ((y_int >> 24) & 0x01) | ((z_int & 0x01) << 7)
        buf[13] = (z_int >> 1) & 0xFF
        buf[14] = (z_int >> 9) & 0xFF
        buf[15] = (z_int >> 17) & 0xFF
        struct.pack_into("<iii", buf, 0x10, 0, 0, 4096 * 65536)
        return bytes(buf)

    dec_syn.decode(make_quat_motion(0.0))
    ok, (_, _, _, sgx, sgy, sgz) = dec_syn.decode(make_quat_motion(0.02))  # ~114.6 dps over 10ms
    assert ok and abs(sgx) > 1500, f"expected ~1877 raw on gx for z-quat step, got {(sgx, sgy, sgz)}"

    # Verify JC1 wire transform + button/hat mapping
    jc1_imu = imu_jc2_to_jc1("R", fr.imu_raw)
    assert len(jc1_imu) == 6
    assert ns2_to_hm(Ns2Bit.A | Ns2Bit.ZR, "R") == ((1 << 0) | (1 << 15))
    assert ns2_hat_degrees(Ns2Bit.UP | Ns2Bit.RIGHT) == 45.0
    assert ns2_hat_degrees(Ns2Bit(0)) is None
    print("  PASS: real NYXI packet decode & synthetic quaternion gyro")


def test_hd_rumble2() -> None:
    print("[3/5] Testing HD Rumble 2 tables & 17-byte 3-subframe encoding...")
    assert jc1_hf_amp16(0x02) == 514.0
    assert jc1_hf_amp16(0x10) == 2192.0
    assert jc1_hf_amp16(0xC8) == 65535.0
    assert jc1_lf_amp16(0x040) == 0.0
    assert jc1_lf_amp16(0x072) == 65535.0
    assert decode_jc2(encode_jc2(65535.0, 65535.0)) == (0x7140, 0x7140)
    assert jc1_block_to_jc2(JC1_NEUTRAL) is None
    r5 = jc1_block_to_jc2(bytes((0x74, 0x40, 0x3D, 0x50)))
    assert r5 is not None and len(r5) == 5
    hf, lf = decode_jc2(r5)
    assert hf > 0 and lf > 0
    pkt = build_frame(neutral_jc2())
    assert len(pkt) == FRAME_LEN == 17
    assert pkt[0] == 0x00 and (pkt[1] & 0xF0) == 0x50
    assert pkt[2:7] == pkt[7:12] == pkt[12:17]
    print("  PASS: HD Rumble 2")


def test_xbox_regression() -> None:
    print("[4/6] Testing Xbox 360 backend regression + 2D radial stick + HD Rumble 2 + Gyro + Turbo + Mouse...")
    if sys.platform == "win32" and ctypes.sizeof(ctypes.c_void_p) == 8:
        assert ctypes.sizeof(INPUT) == 40, f"expected 64-bit Win32 INPUT=40B, got {ctypes.sizeof(INPUT)}"

    # 1. 2D radial stick calibration (phys_travel=900 + zero axial snapping)
    xcal = XboxStickCalibrator(phys_travel=900.0, deadzone=0.10, gamma=1.0)
    assert xcal.normalize("L", 2048, 2048) == (0.0, 0.0)
    # Diagonal inside radial deadzone (hypotenuse = sqrt(60^2 + 60^2)/900 = 0.094 < 0.10) -> (0, 0)
    assert xcal.normalize("L", 2048 + 60, 2048 + 60) == (0.0, 0.0)
    # Diagonal outside deadzone preserves exact 45 deg angle (no per-axis snapping)
    dx, dy = xcal.normalize("L", 2048 + 450, 2048 + 450)
    assert dx > 0.4 and abs(dx - dy) < 1e-6, f"diagonal distorted: {(dx, dy)}"
    # Full physical travel (900) reaches 1.000 (fixing old 1650 span 55% cap!)
    fx, fy = xcal.normalize("L", 2048 + 900, 2048)
    assert fx >= 0.999 and abs(fy) < 1e-6, f"full travel failed: {(fx, fy)}"
    # Overshooting past phys_travel (e.g. NYXI TMR rim ~1400) must NOT shrink subsequent sensitivity
    xcal_resp = XboxStickCalibrator(phys_travel=900.0, deadzone=0.02, gamma=1.0)
    assert xcal_resp.normalize("L", 2048, 2048) == (0.0, 0.0)
    mid_before, _ = xcal_resp.normalize("L", 2048 + 450, 2048)
    over_x, _ = xcal_resp.normalize("L", 2048 + 1400, 2048)
    mid_after, _ = xcal_resp.normalize("L", 2048 + 450, 2048)
    full_after, _ = xcal_resp.normalize("L", 2048 + 900, 2048)
    assert over_x >= 0.999 and full_after >= 0.999, f"rim clamp/full travel broken: {(over_x, full_after)}"
    assert abs(mid_after - mid_before) < 1e-6 and mid_after > 0.48, f"sensitivity shrunk after rim overshoot: {mid_before} -> {mid_after}"

    # 2. Xbox HD Rumble 2 3-subframe transient synthesis + stereo weighting + sustained refresh
    synth = XboxHdRumbleSynthesizer(mode="hd_stereo")
    res = synth.synthesize(220, 0, now=1.0)
    s0_l, s1_l, s2_l = res["L"]
    s0_r, s1_r, s2_r = res["R"]
    hf0_l, lf0_l = decode_jc2(s0_l)
    hf2_l, lf2_l = decode_jc2(s2_l)
    _, lf2_r = decode_jc2(s2_r)
    assert lf0_l > lf2_l, f"expected sub0 punch ({lf0_l}) > sub2 sustain ({lf2_l})"
    assert hf0_l > 0, "expected cross-band HF transient click on sub0"
    assert lf2_l > lf2_r, f"expected stereo L LF ({lf2_l}) > R LF ({lf2_r})"

    res_hf = synth.synthesize(0, 200, now=1.2)
    hf2_l2, _ = decode_jc2(res_hf["L"][2])
    hf2_r2, _ = decode_jc2(res_hf["R"][2])
    assert hf2_r2 > hf2_l2, f"expected stereo R HF ({hf2_r2}) > L HF ({hf2_l2})"

    pkt3 = build_frame_3sub(s0_l, s1_l, s2_l)
    assert len(pkt3) == 17 and pkt3[2:7] == s0_l and pkt3[7:12] == s1_l and pkt3[12:17] == s2_l

    # Verify HdRumbleSender sustained 36ms refresh (does not die at 36ms) + 3 brake frames on stop
    writes: list[bytes] = []
    sender = HdRumbleSender("left")
    sender._writer = lambda _c, _u, data, _l: writes.append(data)
    sender.attach(object(), object())
    try:
        sender.feed_subframes(s0_l, s1_l, s2_l, hold_s=2.5)
        time.sleep(0.19)
        assert len(writes) >= 3, f"expected sustained refreshes (>2 writes in 190ms), got {len(writes)}"
        assert writes[0][2:7] == s0_l and writes[-1][2:7] == s2_l
        writes.clear()
        n = neutral_jc2()
        sender.feed_subframes(n, n, n, hold_s=0.1)
        time.sleep(0.13)
        assert len(writes) >= 2 and all(w[2:7] == n for w in writes), f"expected active brake frames, got {len(writes)}"
    finally:
        sender.stop()

    # 3. Spy WinInput + Fake Gamepad test for Gyro Aim, C-cycle, Optical Mouse, Extra Buttons, 15Hz Turbo
    class SpyWinInput(WinInputInjector):
        def __init__(self) -> None:
            super().__init__(enabled=False)
            self.moves: list[tuple[float, float]] = []
            self.taps: list[int] = []
            self.clicks: list[tuple[str, bool]] = []
            self.scrolls: list[float] = []

        def move_mouse_rel(self, dx_float: float, dy_float: float) -> tuple[int, int]:
            self.moves.append((dx_float, dy_float))
            return int(dx_float), int(dy_float)

        def set_mouse_button(self, btn: str, pressed: bool) -> None:
            self.clicks.append((btn, pressed))

        def scroll_wheel(self, notch_delta: float) -> int:
            self.scrolls.append(notch_delta)
            return int(notch_delta * 120)

        def tap_vk(self, vk_code: int) -> None:
            self.taps.append(vk_code)

    class SpyGamepad:
        def __init__(self) -> None:
            self.buttons = 0
            self.lt = 0
            self.rt = 0
            self.lx = 0.0
            self.ly = 0.0
            self.rx = 0.0
            self.ry = 0.0
            self.updates = 0

        def register_notification(self, callback_function=None): pass
        def reset(self): self.buttons = 0; self.lt = 0; self.rt = 0; self.lx = self.ly = self.rx = self.ry = 0.0
        def press_button(self, b): self.buttons |= int(b)
        def left_trigger(self, value): self.lt = value
        def right_trigger(self, value): self.rt = value
        def left_joystick_float(self, x_value_float, y_value_float): self.lx, self.ly = x_value_float, y_value_float
        def right_joystick_float(self, x_value_float, y_value_float): self.rx, self.ry = x_value_float, y_value_float
        def update(self): self.updates += 1

    spy_win = SpyWinInput()
    spy_gp = SpyGamepad()
    xb = XboxBackend(
        nintendo_layout=False,
        deadzone=0.05,
        enable_rumble=True,
        win_input=spy_win,
        gamepad_factory=lambda: spy_gp,
    )
    try:
        # Stationary IMU frames -> gyro bias auto-calibration
        for i in range(26):
            xb.on_frame(ParsedSideFrame("R", Ns2Bit(0), 2048, 2048, (0, 0, 4096, 16, 0, -32), has_imu=True), now=1.0 + i * 0.01)
        assert abs(xb.gyro.bias_gx - 1.0) < 0.05 and abs(xb.gyro.bias_gz - (-2.0)) < 0.05

        # C button cycle: off -> ads -> always -> off
        assert xb.gyro.mode == "off"
        xb.on_frame(ParsedSideFrame("R", Ns2Bit.C, 2048, 2048), now=2.0)
        xb.on_frame(ParsedSideFrame("R", Ns2Bit(0), 2048, 2048), now=2.02)
        assert xb.gyro.mode == "ads"

        # In ADS mode: hold ZL + yaw right (negative gz) -> Right Stick X deflects right with anti_deadzone!
        xb.on_frame(ParsedSideFrame("L", Ns2Bit.ZL | Ns2Bit.CAPTURE | Ns2Bit.GL, 2048, 2048), now=2.05)
        xb.on_frame(ParsedSideFrame("R", Ns2Bit(0), 2048, 2048, (0, 0, 4096, 0, 0, -500), has_imu=True), now=2.06)
        assert spy_gp.rx > 0.20, f"expected ADS gyro deflection > 0.20, got {spy_gp.rx}"
        assert len(spy_win.taps) == 1  # Capture -> F12
        assert spy_gp.buttons & 0x0040  # GL -> L3 (XUSB_GAMEPAD_LEFT_THUMB)

        # C + R chord toggles Optical Mouse Mode (no gyro cycle)
        xb.on_frame(ParsedSideFrame("R", Ns2Bit.C | Ns2Bit.R, 2048, 2048), now=2.10)
        xb.on_frame(ParsedSideFrame("R", Ns2Bit(0), 2048, 2048), now=2.12)
        assert xb.optical_mouse_active and xb.gyro.mode == "ads"
        xb.on_frame(ParsedSideFrame("R", Ns2Bit.R, 2048, 3000, mouse_dx=20, mouse_dy=-10, mouse_lift=0), now=2.14)
        assert spy_win.moves and spy_win.clicks and spy_win.scrolls
        # Toggle Optical Mouse off
        xb.on_frame(ParsedSideFrame("R", Ns2Bit.C | Ns2Bit.R, 2048, 2048), now=2.16)
        xb.on_frame(ParsedSideFrame("R", Ns2Bit(0), 2048, 2048), now=2.18)
        assert not xb.optical_mouse_active

        # Hold-Turbo: holding SR_R + B (Xbox A) alternates A on/off across 33ms half-periods
        xb.on_frame(ParsedSideFrame("R", Ns2Bit.B | Ns2Bit.SR_R, 2048, 2048), now=3.000)
        on_state = bool(spy_gp.buttons & 0x1000)
        xb.on_frame(ParsedSideFrame("R", Ns2Bit.B | Ns2Bit.SR_R, 2048, 2048), now=3.034)
        off_state = bool(spy_gp.buttons & 0x1000)
        assert on_state != off_state, f"expected 15Hz Hold-Turbo toggle, got {(on_state, off_state)}"

        # Verify state-diff coalescing suppresses redundant ViGEm updates
        prev_updates = spy_gp.updates
        xb.on_frame(ParsedSideFrame("L", Ns2Bit(0), 2048, 2048), now=4.00)
        u1 = spy_gp.updates
        xb.on_frame(ParsedSideFrame("L", Ns2Bit(0), 2048, 2048), now=4.01)
        assert spy_gp.updates == u1 and u1 >= prev_updates

        # Also smoke-test real ViGEmBus VX360Gamepad instantiation
        if env_bool("HYPERION_SKIP_HW_TESTS", False):
            print("  [SKIP] real ViGEmBus VX360Gamepad check (HYPERION_SKIP_HW_TESTS=1)")
        else:
            real_xb = XboxBackend(nintendo_layout=False, deadzone=0.05, enable_rumble=True)
            real_xb.on_frame(ParsedSideFrame("L", Ns2Bit.UP | Ns2Bit.ZL, 2048, 2048))
            real_xb.on_frame(ParsedSideFrame("R", Ns2Bit.A | Ns2Bit.ZR, 2948, 2048))
            real_xb.close()
    finally:
        xb.close()
    print("  PASS: Xbox 360 Pro optimizations (2D radial stick, HD Rumble 2, Gyro, Mouse, Turbo)")


def test_mouse_report_decode() -> None:
    print("[5/6] Testing relative optical mouse bytes [9:14] in report 0x07/0x08...")
    pkt = bytearray(63)
    pkt[1] = 0x20
    pkt[5:8] = bytes.fromhex("000880")
    struct.pack_into("<hhB", pkt, 9, -24, 18, 0)
    fr = parse_report_08_right(bytes(pkt), QuatMotionDecoder())
    assert fr is not None and (fr.mouse_dx, fr.mouse_dy, fr.mouse_lift) == (-24, 18, 0)
    print("  PASS: optical mouse report decode")


def test_live_hidmaestro_sdl2() -> None:
    print("[6/6] Testing live HIDMaestro Joy-Con (L/R) + PnP + SDL2 6-sensor + rumble...")
    import sdl2

    # Ensure clean slate before starting
    cleanup_joycon1_devices()

    received_rumble: list[tuple[str, bytes, bytes]] = []
    backend = JoyCon1Backend(project_root=ROOT, enable_rumble=True, debug=False, auto_start=False)
    orig_rumble_cb = backend._on_jc1_rumble

    def spy_rumble(side: str, lblk: bytes, rblk: bytes) -> None:
        received_rumble.append((side, lblk, rblk))
        orig_rumble_cb(side, lblk, rblk)

    backend._on_jc1_rumble = spy_rumble

    sdl_inited = False
    gc = None
    try:
        assert backend.ensure_started(), "JoyCon1Backend failed to start HmBridge"

        # 1. Verify PnP VID_057E&PID_2006 and PID_2007 are Present & OK (allow up to 5s for PnP enumeration)
        ps = (
            "Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | "
            "Where-Object { $_.InstanceId -match 'VID_057E&PID_(2006|2007)' } | "
            "Select-Object -ExpandProperty InstanceId"
        )
        ids: list[str] = []
        pnp_deadline = time.time() + 5.0
        while time.time() < pnp_deadline:
            pnp = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                capture_output=True, text=True, timeout=15,
            )
            ids = [ln.strip() for ln in pnp.stdout.splitlines() if ln.strip()]
            if any("PID_2006" in x for x in ids) and any("PID_2007" in x for x in ids):
                break
            time.sleep(0.3)
        assert any("PID_2006" in x for x in ids), f"PID_2006 missing in PnP: {ids}"
        assert any("PID_2007" in x for x in ids), f"PID_2007 missing in PnP: {ids}"
        print(f"  PnP devices present: {len(ids)} nodes (PID_2006 + PID_2007 OK)")

        # 2. Initialize SDL2 with Joy-Con combine hints
        sdl2.SDL_SetHint(b"SDL_JOYSTICK_HIDAPI", b"1")
        sdl2.SDL_SetHint(b"SDL_JOYSTICK_HIDAPI_JOY_CONS", b"1")
        sdl2.SDL_SetHint(b"SDL_JOYSTICK_HIDAPI_COMBINE_JOY_CONS", b"1")
        assert sdl2.SDL_Init(sdl2.SDL_INIT_GAMECONTROLLER | sdl2.SDL_INIT_SENSOR) == 0, sdl2.SDL_GetError()
        sdl_inited = True

        # Wait up to 8s for SDL HIDAPI to open and combine Joy-Con (L/R)
        deadline = time.time() + 8.0
        while time.time() < deadline:
            backend.set_raw_state("L", Ns2Bit(0), 2048, 2048, (120, -240, 4050, 300, -150, 220))
            backend.set_raw_state("R", Ns2Bit(0), 2048, 2048, (-180, 320, 4010, -250, 400, -180))
            sdl2.SDL_PumpEvents()
            n_joy = sdl2.SDL_NumJoysticks()
            for idx in range(n_joy):
                if sdl2.SDL_IsGameController(idx):
                    name_b = sdl2.SDL_GameControllerNameForIndex(idx)
                    name = name_b.decode("utf-8", errors="replace") if name_b else ""
                    if "Joy-Con" in name:
                        gc = sdl2.SDL_GameControllerOpen(idx)
                        if gc:
                            break
            if gc:
                # Check if combined (both ACCEL_L and ACCEL_R exist)
                has_l = bool(sdl2.SDL_GameControllerHasSensor(gc, sdl2.SDL_SENSOR_ACCEL_L))
                has_r = bool(sdl2.SDL_GameControllerHasSensor(gc, sdl2.SDL_SENSOR_ACCEL_R))
                if has_l and has_r:
                    break
                sdl2.SDL_GameControllerClose(gc)
                gc = None
            time.sleep(0.1)

        assert gc is not None, f"SDL2 failed to open combined Joy-Con (L/R); NumJoysticks={sdl2.SDL_NumJoysticks()}"
        ctrl_name = sdl2.SDL_GameControllerName(gc).decode("utf-8", errors="replace")
        vid = sdl2.SDL_GameControllerGetVendor(gc)
        pid = sdl2.SDL_GameControllerGetProduct(gc)
        print(f"  SDL2 GameController: {ctrl_name!r} (VID=0x{vid:04X}, PID=0x{pid:04X})")

        # 3. Verify all 6 SDL sensors exist and stream non-zero values
        sensor_defs = [
            ("ACCEL", sdl2.SDL_SENSOR_ACCEL),
            ("GYRO", sdl2.SDL_SENSOR_GYRO),
            ("ACCEL_L", sdl2.SDL_SENSOR_ACCEL_L),
            ("GYRO_L", sdl2.SDL_SENSOR_GYRO_L),
            ("ACCEL_R", sdl2.SDL_SENSOR_ACCEL_R),
            ("GYRO_R", sdl2.SDL_SENSOR_GYRO_R),
        ]
        for sname, stype in sensor_defs:
            assert sdl2.SDL_GameControllerHasSensor(gc, stype), f"Missing SDL sensor: {sname}"
            assert sdl2.SDL_GameControllerSetSensorEnabled(gc, stype, sdl2.SDL_TRUE) == 0, f"Enable failed: {sname}"

        # Stream IMU + stick center for 0.8s so HIDMaestro 15ms clock emits 0x30 reports
        t_end = time.time() + 0.8
        while time.time() < t_end:
            backend.set_raw_state("L", Ns2Bit(0), 2048, 2048, (150, -250, 4050, 600, -350, 450))
            backend.set_raw_state("R", Ns2Bit(0), 2048, 2048, (-200, 350, 4010, -450, 550, -300))
            sdl2.SDL_PumpEvents()
            time.sleep(0.015)

        buf = (ctypes.c_float * 3)()
        for sname, stype in sensor_defs:
            rc = sdl2.SDL_GameControllerGetSensorData(gc, stype, buf, 3)
            assert rc == 0, f"GetSensorData failed for {sname}"
            vals = (buf[0], buf[1], buf[2])
            mag = math.sqrt(sum(v * v for v in vals))
            print(f"    Sensor {sname:7s}: ({vals[0]:+8.4f}, {vals[1]:+8.4f}, {vals[2]:+8.4f}) | mag={mag:.4f}")
            assert mag > 0.01, f"Sensor {sname} returned zero!"

        # 4. Verify stick center + full travel + button fidelity
        lx_c = sdl2.SDL_GameControllerGetAxis(gc, sdl2.SDL_CONTROLLER_AXIS_LEFTX)
        ly_c = sdl2.SDL_GameControllerGetAxis(gc, sdl2.SDL_CONTROLLER_AXIS_LEFTY)
        rx_c = sdl2.SDL_GameControllerGetAxis(gc, sdl2.SDL_CONTROLLER_AXIS_RIGHTX)
        ry_c = sdl2.SDL_GameControllerGetAxis(gc, sdl2.SDL_CONTROLLER_AXIS_RIGHTY)
        print(f"    Stick center axes: L=({lx_c},{ly_c}) R=({rx_c},{ry_c})")
        assert max(abs(lx_c), abs(ly_c), abs(rx_c), abs(ry_c)) <= 512, "Center not near 0!"

        t_end = time.time() + 0.4
        while time.time() < t_end:
            backend.set_raw_state(
                "L", Ns2Bit.UP | Ns2Bit.ZL | Ns2Bit.L, 2048 + 950, 2048 + 950,
                (0, 0, 4096, 0, 0, 0),
            )
            backend.set_raw_state(
                "R", Ns2Bit.A | Ns2Bit.ZR | Ns2Bit.R, 2048 + 950, 2048 + 950,
                (0, 0, 4096, 0, 0, 0),
            )
            sdl2.SDL_PumpEvents()
            time.sleep(0.015)

        lx_m = sdl2.SDL_GameControllerGetAxis(gc, sdl2.SDL_CONTROLLER_AXIS_LEFTX)
        ly_m = sdl2.SDL_GameControllerGetAxis(gc, sdl2.SDL_CONTROLLER_AXIS_LEFTY)
        rx_m = sdl2.SDL_GameControllerGetAxis(gc, sdl2.SDL_CONTROLLER_AXIS_RIGHTX)
        ry_m = sdl2.SDL_GameControllerGetAxis(gc, sdl2.SDL_CONTROLLER_AXIS_RIGHTY)
        print(f"    Stick full+ axes : L=({lx_m},{ly_m}) R=({rx_m},{ry_m})")
        assert lx_m > 30000 and ly_m < -30000, f"Left stick did not reach full range: {(lx_m, ly_m)}"
        assert rx_m > 30000 and ry_m < -30000, f"Right stick did not reach full range: {(rx_m, ry_m)}"

        btn_up = sdl2.SDL_GameControllerGetButton(gc, sdl2.SDL_CONTROLLER_BUTTON_DPAD_UP)
        btn_l = sdl2.SDL_GameControllerGetButton(gc, sdl2.SDL_CONTROLLER_BUTTON_LEFTSHOULDER)
        btn_r = sdl2.SDL_GameControllerGetButton(gc, sdl2.SDL_CONTROLLER_BUTTON_RIGHTSHOULDER)
        btn_a = sdl2.SDL_GameControllerGetButton(gc, sdl2.SDL_CONTROLLER_BUTTON_A)  # SDL2 default label mode: Switch A -> A
        btn_b = sdl2.SDL_GameControllerGetButton(gc, sdl2.SDL_CONTROLLER_BUTTON_B)
        trig_l = sdl2.SDL_GameControllerGetAxis(gc, sdl2.SDL_CONTROLLER_AXIS_TRIGGERLEFT)
        trig_r = sdl2.SDL_GameControllerGetAxis(gc, sdl2.SDL_CONTROLLER_AXIS_TRIGGERRIGHT)
        print(f"    Buttons check    : DPAD_UP={btn_up} LB={btn_l} RB={btn_r} A={btn_a} B={btn_b} LT={trig_l} RT={trig_r}")
        assert btn_up == 1 and btn_l == 1 and btn_r == 1 and btn_a == 1 and btn_b == 0
        assert trig_l > 20000 and trig_r > 20000

        # 5. Trigger SDL rumble and confirm HIDMaestro forwards non-neutral RUMBLE blocks back to Python
        received_rumble.clear()
        rc_rumble = sdl2.SDL_GameControllerRumble(gc, 0x8000, 0xC000, 400)
        assert rc_rumble == 0, f"SDL_GameControllerRumble failed: {sdl2.SDL_GetError()}"
        non_zero_jc2 = []
        r_deadline = time.time() + 1.5
        while time.time() < r_deadline:
            sdl2.SDL_PumpEvents()
            non_zero_jc2 = [
                jc1_block_to_jc2(lblk) or jc1_block_to_jc2(rblk)
                for _, lblk, rblk in list(received_rumble)
                if (jc1_block_to_jc2(lblk) is not None or jc1_block_to_jc2(rblk) is not None)
            ]
            if non_zero_jc2:
                break
            time.sleep(0.02)
        assert len(non_zero_jc2) > 0, f"No non-neutral rumble received; raw={received_rumble}"
        print(f"    HD Rumble2 roundtrip: {len(received_rumble)} packets -> JC2 5B={non_zero_jc2[0].hex()}")
    finally:
        if gc:
            sdl2.SDL_GameControllerClose(gc)
        if sdl_inited:
            sdl2.SDL_Quit()
        backend.close()
        time.sleep(0.5)
        rem = count_own_devices()
        assert rem == 0, f"Expected 0 remaining VID_057E&PID_2006/2007 PnP nodes, found {rem}"
        print(f"  Cleanup verified: 0 remaining virtual Joy-Con 1 PnP nodes.")


def test_official_joycon2_report05_and_dual_handshake() -> None:
    print("[6/7] Testing official Joy-Con 2 Report 0x05 parser, mouse wrap, battery, & dual handshake...")
    import asyncio
    from types import SimpleNamespace
    import core.jc2_protocol as jc2_mod

    # 1. Init commands: 4 commands, 8-byte header (no 17B prefix), feature mask 0x37, never 0x15 pairing
    cmds = build_official_cmd14_init_commands()
    assert len(cmds) == 4
    for c in cmds:
        assert len(c) >= 8 and c[0] != 0x15 and c[1] == 0x91 and c[2] == 0x01
    assert [c[0] for c in cmds] == [0x09, 0x0C, 0x0C, 0x0A]
    assert cmds[1][8] == 0x37 and cmds[2][8] == 0x37

    # 2. Short packet guard
    assert parse_report_05(bytes(15), "L") is None

    # 3. Left Report 0x05 (60 bytes): buttons, GL, stick, mouse touching + wrap, battery, 6-axis IMU
    pkt_l = bytearray(60)
    pkt_l[5] = 0x29  # MINUS | LS | CAPTURE
    pkt_l[6] = 0xE2  # UP | SL_L | L | ZL
    pkt_l[7] = 0x02  # GL
    lx, ly = 2048 - 500, 2048 + 700
    pkt_l[10] = lx & 0xFF
    pkt_l[11] = ((lx >> 8) & 0x0F) | ((ly & 0x0F) << 4)
    pkt_l[12] = (ly >> 4) & 0xFF
    # Mouse absolute: wrap from 65530 -> 10 => dx=+16, 100 -> 88 => dy=-12
    struct.pack_into("<4H", pkt_l, 16, 10, 88, 500, 120)
    struct.pack_into("<H", pkt_l, 31, 3775)  # ~50%
    pkt_l[33] = 0x00  # not charging
    struct.pack_into("<3h", pkt_l, 0x30, 100, -200, 4096)
    struct.pack_into("<3h", pkt_l, 0x36, 15, -25, 35)

    fl = parse_report_05(bytes(pkt_l), "L", prev_mouse=(65530, 100))
    assert fl is not None and fl.side == "L" and fl.report_type == "0x05"
    for bit in (Ns2Bit.UP, Ns2Bit.SL_L, Ns2Bit.L, Ns2Bit.ZL, Ns2Bit.MINUS, Ns2Bit.LS, Ns2Bit.CAPTURE, Ns2Bit.GL):
        assert fl.buttons & bit, f"missing L bit {bit}"
    assert (fl.raw_x, fl.raw_y) == (lx, ly)
    assert (fl.mouse_dx, fl.mouse_dy, fl.mouse_lift) == (16, -12, 0)
    assert fl.battery_pct == 50 and not fl.charging
    assert fl.has_imu and fl.imu_raw == (100, -200, 4096, 15, -25, 35)

    # Lifted mouse check
    struct.pack_into("<4H", pkt_l, 16, 50, 90, 500, 0)
    fl_lift = parse_report_05(bytes(pkt_l), "L", prev_mouse=(10, 88))
    assert fl_lift is not None and fl_lift.mouse_lift == 1 and fl_lift.mouse_dx == 0 and fl_lift.mouse_dy == 0

    # All-zero IMU payload check -> has_imu must be False
    zero_imu_pkt = bytearray(pkt_l)
    zero_imu_pkt[0x30:0x3C] = bytes(12)
    fl_zero_imu = parse_report_05(bytes(zero_imu_pkt), "L")
    assert fl_zero_imu is not None and not fl_zero_imu.has_imu

    # 4. Right Report 0x05 (60 bytes)
    pkt_r = bytearray(60)
    pkt_r[4] = 0x98  # A | SR_R | ZR
    pkt_r[5] = 0x52  # PLUS | HOME | C
    pkt_r[7] = 0x01  # GR
    rx, ry = 2048 + 321, 2048 - 123
    pkt_r[13] = rx & 0xFF
    pkt_r[14] = ((rx >> 8) & 0x0F) | ((ry & 0x0F) << 4)
    pkt_r[15] = (ry >> 4) & 0xFF
    struct.pack_into("<H", pkt_r, 31, 4150)  # 100%
    pkt_r[33] = 0x20  # charging
    struct.pack_into("<3h", pkt_r, 0x30, -10, 20, 4000)
    struct.pack_into("<3h", pkt_r, 0x36, -30, 40, -50)

    fr = parse_report_05(bytes(pkt_r), "R")
    assert fr is not None and fr.side == "R" and fr.report_type == "0x05"
    for bit in (Ns2Bit.A, Ns2Bit.SR_R, Ns2Bit.ZR, Ns2Bit.PLUS, Ns2Bit.HOME, Ns2Bit.C, Ns2Bit.GR):
        assert fr.buttons & bit, f"missing R bit {bit}"
    assert (fr.raw_x, fr.raw_y) == (rx, ry)
    assert fr.battery_pct == 100 and fr.charging
    assert fr.has_imu and fr.imu_raw == (-10, 20, 4000, -30, 40, -50)

    # 5. Dual-protocol handshake mocks
    def _make_fake_services(char_uuids: list[str]):
        return [SimpleNamespace(characteristics=[SimpleNamespace(uuid=u, descriptors=[]) for u in char_uuids])]

    orig_cls = jc2_mod.BleakClient

    def _make_client_cls(emit_r05: bool, char_uuids: list[str]):
        class _MockClient:
            def __init__(self, _dev, disconnected_callback=None, timeout=15.0):
                self._disc = disconnected_callback
                self.is_connected = False
                self.services = _make_fake_services(char_uuids)
                self.notifies: dict[str, object] = {}
                self.writes: list[tuple[str, bytes]] = []
                self.stopped: list[str] = []

            async def connect(self):
                self.is_connected = True

            async def disconnect(self):
                self.is_connected = False

            async def start_notify(self, uuid, cb):
                self.notifies[uuid.lower()] = cb

            async def stop_notify(self, uuid):
                self.stopped.append(uuid.lower())
                self.notifies.pop(uuid.lower(), None)

            async def write_gatt_char(self, uuid, data, response=False):
                self.writes.append((uuid.lower(), bytes(data)))
                if emit_r05 and uuid.lower() == CMD_WRITE_UUID.lower():
                    cb = self.notifies.get(REPORT_05_UUID.lower())
                    if cb is not None:
                        cb(None, pkt_l)

            async def write_gatt_descriptor(self, _handle, _data):
                pass

        return _MockClient

    try:
        # 5a. Official Joy-Con 2 mock -> locks 0x05, 4 cmd14 writes, NO vib_cmd writes / NO report_07 notify
        frames_05: list[ParsedSideFrame] = []
        logs_05: list[str] = []
        jc2_mod.BleakClient = _make_client_cls(
            emit_r05=True,
            char_uuids=[CMD_RESP_1_UUID, REPORT_05_UUID, CMD_WRITE_UUID, SIDE_UUIDS["L"]["vib_cmd"], SIDE_UUIDS["L"]["report"]],
        )
        mgr_05 = NyxiBleManager(on_frame=frames_05.append, on_log=logs_05.append)
        async def _run_05():
            await mgr_05._connect_side("L", SimpleNamespace(address="11:22:33:44:55:66"))
            c = mgr_05.clients["L"]
            assert c is not None
            assert mgr_05.report_mode["L"] == "0x05"
            assert any("官方 Joy-Con 2" in m for m in logs_05)
            assert [u for u, _ in c.writes] == [CMD_WRITE_UUID.lower()] * 4
            assert SIDE_UUIDS["L"]["report"].lower() not in c.notifies
            # Live notify dispatches parsed 0x05 frame
            c.notifies[REPORT_05_UUID.lower()](None, pkt_l)
            assert len(frames_05) == 1 and frames_05[0].report_type == "0x05" and frames_05[0].battery_pct == 50
            await mgr_05.disconnect_all()
        asyncio.run(_run_05())

        # 5b. NYXI mock (no 0x05 emitted) -> falls back to Stage B (0x07), 9 vib_cmd writes, subscribes 0x07
        frames_07: list[ParsedSideFrame] = []
        logs_07: list[str] = []
        jc2_mod.BleakClient = _make_client_cls(
            emit_r05=False,
            char_uuids=[CMD_RESP_1_UUID, REPORT_05_UUID, CMD_WRITE_UUID, SIDE_UUIDS["L"]["vib_cmd"], SIDE_UUIDS["L"]["report"]],
        )
        mgr_07 = NyxiBleManager(on_frame=frames_07.append, on_log=logs_07.append)
        async def _run_07():
            await mgr_07._connect_side("L", SimpleNamespace(address="AA:BB:CC:DD:EE:01"))
            c = mgr_07.clients["L"]
            assert c is not None
            assert mgr_07.report_mode["L"] == "0x07"
            assert REPORT_05_UUID.lower() in c.stopped
            assert SIDE_UUIDS["L"]["report"].lower() in c.notifies
            vib_writes = [d for u, d in c.writes if u == SIDE_UUIDS["L"]["vib_cmd"].lower()]
            assert len(vib_writes) == 9
            nyxi_pkt = bytearray(63)
            nyxi_pkt[1] = 0x20
            nyxi_pkt[2] = 0x08  # UP
            nyxi_pkt[5:8] = bytes.fromhex("000880")
            c.notifies[SIDE_UUIDS["L"]["report"].lower()](None, nyxi_pkt)
            assert len(frames_07) == 1 and frames_07[0].report_type == "0x07" and (frames_07[0].buttons & Ns2Bit.UP)
            await mgr_07.disconnect_all()
        asyncio.run(_run_07())

        # 5c. Official Stage A retries once when CMD_RESP_1_UUID returns 0000000010780000 rejection
        class _RetryMockClient:
            def __init__(self, _dev, disconnected_callback=None, timeout=15.0):
                self.is_connected = False
                self.services = _make_fake_services(
                    [CMD_RESP_1_UUID, REPORT_05_UUID, CMD_WRITE_UUID, SIDE_UUIDS["L"]["report"]]
                )
                self.notifies: dict[str, object] = {}
                self.writes: list[tuple[str, bytes]] = []
                self._rejected_0c = False

            async def connect(self):
                self.is_connected = True

            async def disconnect(self):
                self.is_connected = False

            async def start_notify(self, uuid, cb):
                self.notifies[uuid.lower()] = cb

            async def stop_notify(self, uuid):
                self.notifies.pop(uuid.lower(), None)

            async def write_gatt_char(self, uuid, data, response=False):
                raw = bytes(data)
                self.writes.append((uuid.lower(), raw))
                resp_cb = self.notifies.get(CMD_RESP_1_UUID.lower())
                if resp_cb is not None and uuid.lower() == CMD_WRITE_UUID.lower():
                    if raw[0] == 0x0C and raw[3] == 0x02 and not self._rejected_0c:
                        self._rejected_0c = True
                        resp_cb(None, bytes.fromhex("0000000010780000"))
                    else:
                        resp_cb(None, bytes([raw[0], 0x01, 0x01, raw[3], 0x10, 0x78, 0x00, 0x00]))
                r05_cb = self.notifies.get(REPORT_05_UUID.lower())
                if r05_cb is not None and uuid.lower() == CMD_WRITE_UUID.lower():
                    r05_cb(None, pkt_l)

        jc2_mod.BleakClient = _RetryMockClient
        mgr_retry = NyxiBleManager(on_frame=lambda _f: None)

        async def _run_retry():
            await mgr_retry._connect_side("L", SimpleNamespace(address="22:33:44:55:66:77"))
            c = mgr_retry.clients["L"]
            assert c is not None
            # 4 commands + 1 retry for rejected 0x0C 0x02 = 5 writes
            assert len(c.writes) == 5, f"expected 5 writes with 1 retry, got {len(c.writes)}"
            assert [w[1][0] for w in c.writes] == [0x09, 0x0C, 0x0C, 0x0C, 0x0A]
            await mgr_retry.disconnect_all()

        asyncio.run(_run_retry())

        # 5d. Authoritative 0x000E Power Info sampling overrides low 0x1F voltage in Report 0x05
        frames_pwr: list[ParsedSideFrame] = []
        mgr_pwr = NyxiBleManager(on_frame=frames_pwr.append)

        class _PwrMockClient:
            def __init__(self):
                self.is_connected = True
                self.services = _make_fake_services([REPORT_05_UUID, SIDE_UUIDS["L"]["report"]])
                self.notifies: dict[str, object] = {}
                self.stopped: list[str] = []

            async def start_notify(self, uuid, cb):
                self.notifies[uuid.lower()] = cb
                if uuid.lower() == SIDE_UUIDS["L"]["report"].lower():
                    sample_07 = bytearray(63)
                    sample_07[1] = 0x1C  # level 7 -> 88%, not charging
                    cb(None, sample_07)

            async def stop_notify(self, uuid):
                self.stopped.append(uuid.lower())
                self.notifies.pop(uuid.lower(), None)

        pwr_client = _PwrMockClient()
        mgr_pwr.clients["L"] = pwr_client
        mgr_pwr.connected["L"] = True
        mgr_pwr.report_mode["L"] = "0x05"

        async def _run_pwr():
            ok = await mgr_pwr._sample_official_power_info(pwr_client, "L", timeout=0.5)
            assert ok, "expected _sample_official_power_info to succeed"
            assert SIDE_UUIDS["L"]["report"].lower() in pwr_client.stopped
            assert mgr_pwr.battery_pct["L"] == 88 and not mgr_pwr.charging["L"]
            low_mv_pkt = bytearray(pkt_l)
            struct.pack_into("<H", low_mv_pkt, 31, 3321)  # would compute 0% without override
            low_mv_pkt[33] = 0x00
            mgr_pwr._dispatch_packet("L", low_mv_pkt, is_report_05=True)
            assert len(frames_pwr) == 1 and frames_pwr[0].battery_pct == 88, (
                f"expected authoritative 88%, got {frames_pwr[0].battery_pct}"
            )
            assert mgr_pwr.battery_pct["L"] == 88

        asyncio.run(_run_pwr())

        # 5e. _ensure_official_imu_enabled checks sub_id (0x02 vs 0x04), retries on reject, and succeeds on ACK
        mgr_imu = NyxiBleManager(on_frame=lambda _f: None)

        class _ImuEnableMockClient:
            def __init__(self):
                self.is_connected = True
                self.services = _make_fake_services([CMD_WRITE_UUID, CMD_RESP_1_UUID])
                self.writes: list[bytes] = []
                self._rej_02 = False

            async def write_gatt_char(self, _uuid, data, response=False):
                raw = bytes(data)
                self.writes.append(raw)
                waiter = mgr_imu._cmd_waiters["R"]
                fut = waiter.get("fut")
                if fut is None or fut.done():
                    return
                if raw[0] == 0x0C and raw[3] == 0x02 and not self._rej_02:
                    self._rej_02 = True
                    mgr_imu._resp1_seen["R"] = True
                    fut.set_result(("reject", bytes.fromhex("0000000010780000")))
                elif raw[0] == waiter.get("cmd_id") and raw[3] == waiter.get("sub_id"):
                    fut.set_result(("ack", bytes([raw[0], 0x01, 0x01, raw[3], 0x10, 0x78, 0x00, 0x00])))

        imu_client = _ImuEnableMockClient()
        mgr_imu.clients["R"] = imu_client
        mgr_imu.connected["R"] = True
        mgr_imu.report_mode["R"] = "0x05"

        async def _run_imu_en():
            ok = await mgr_imu._ensure_official_imu_enabled(imu_client, "R", reason="test")
            assert ok, "expected _ensure_official_imu_enabled to succeed after retry"
            assert [(w[0], w[3], w[8]) for w in imu_client.writes] == [
                (0x0C, 0x02, 0x37),
                (0x0C, 0x02, 0x37),
                (0x0C, 0x04, 0x37),
            ]
            waiter = mgr_imu._cmd_waiters["R"]
            fut = asyncio.get_running_loop().create_future()
            waiter["cmd_id"] = 0x0C
            waiter["sub_id"] = 0x04
            waiter["fut"] = fut
            wrong_ack = bytes([0x0C, 0x01, 0x01, 0x02, 0x10, 0x78, 0x00, 0x00])
            assert not (wrong_ack[0] == waiter["cmd_id"] and wrong_ack[3] == waiter["sub_id"])
            fut.cancel()
            waiter["cmd_id"] = None
            waiter["sub_id"] = None
            waiter["fut"] = None

        asyncio.run(_run_imu_en())
    finally:
        jc2_mod.BleakClient = orig_cls

    print("  PASS: Official Joy-Con 2 Report 0x05, ACK retry, Power Info override & dual-protocol handshake")


def test_audit_regressions() -> None:
    print("[6/7] Testing gyro scale, Xbox runtime rumble toggle, NaN/Inf config, & JoyCon1 diff dedup...")
    from core.config_store import BridgeConfig

    # 1. Exact JC2 -> JC1 gyro scale (100 dps: 1638 raw JC2 -> ~1428 raw JC1 -> ~100.0 dps)
    _, _, _, gx_r, gy_r, gz_r = imu_jc2_to_jc1("L", (0, 0, 4096, 1638, 0, 0))
    assert gx_r == 0 and gz_r == 0
    assert abs(abs(gy_r) - 1428) <= 1, f"expected ~1428 JC1 raw for 100 dps, got {gy_r}"
    recovered_dps = abs(gy_r) * (936.0 / 13371.0)
    assert abs(recovered_dps - 100.0) < 0.2, f"gyro roundtrip drifted: {recovered_dps:.3f} dps"

    # 2. BridgeConfig rejects NaN / Inf and falls back to defaults
    bad = BridgeConfig(deadzone=float("nan"), gyro_sens=float("inf")).sanitized()
    assert bad.deadzone == 0.02, f"expected default deadzone 0.02 for NaN, got {bad.deadzone}"
    assert bad.gyro_sens == 2.5, f"expected default gyro_sens 2.5 for Inf, got {bad.gyro_sens}"

    # 3. XboxBackend started with enable_rumble=False still registers callback & honors runtime enable
    class _FakeRumblePad:
        def __init__(self) -> None:
            self.cb = None
            self.unregistered = False

        def register_notification(self, callback_function=None) -> None:
            self.cb = callback_function

        def unregister_notification(self) -> None:
            self.unregistered = True

        def reset(self) -> None:
            pass

        def press_button(self, _b) -> None:
            pass

        def left_trigger(self, value=0) -> None:
            pass

        def right_trigger(self, value=0) -> None:
            pass

        def left_joystick_float(self, x_value_float=0.0, y_value_float=0.0) -> None:
            pass

        def right_joystick_float(self, x_value_float=0.0, y_value_float=0.0) -> None:
            pass

        def update(self) -> None:
            pass

    pad = _FakeRumblePad()
    xb = XboxBackend(enable_rumble=False, gamepad_factory=lambda: pad)
    assert pad.cb is not None, "notification callback should always be registered"
    orig_synth = xb.rumble_synth.synthesize
    calls = 0

    def _spy_synth(lm: int, sm: int):
        nonlocal calls
        calls += 1
        return orig_synth(lm, sm)

    xb.rumble_synth.synthesize = _spy_synth
    try:
        xb._on_xbox_rumble(None, None, 200, 100, 0, None)
        assert calls == 0, "rumble callback should be ignored while enable_rumble=False"
        xb.enable_rumble = True
        xb._on_xbox_rumble(None, None, 200, 100, 0, None)
        assert calls == 1, "rumble callback should fire after runtime enable_rumble=True"
    finally:
        xb.close()
    assert pad.unregistered, "close() should unregister notification callback"

    # 4. JoyCon1Backend.push_update emits atomic FRAME when both change, STATE/IMU individually, and skips unchanged
    sent_payloads: list[str] = []
    jc1 = JoyCon1Backend(auto_start=False)
    jc1._started = True
    jc1._sock = object()  # type: ignore[assignment]
    jc1._send_raw = lambda txt: sent_payloads.append(txt)  # type: ignore[method-assign]
    jc1.push_update("L")
    assert len(sent_payloads) == 1 and sent_payloads[0].startswith("FRAME L "), f"expected FRAME L, got {sent_payloads}"
    assert "STATE " not in sent_payloads[0] and "IMU " not in sent_payloads[0]
    sent_payloads.clear()
    jc1.push_update("L")
    assert sent_payloads == [], f"expected unchanged L update to be skipped, got {sent_payloads}"
    jc1._bits["L"] = int(Ns2Bit.UP)
    jc1.push_update("L")
    assert len(sent_payloads) == 1 and sent_payloads[0].startswith("STATE L "), f"expected STATE L, got {sent_payloads}"
    assert "FRAME " not in sent_payloads[0] and "IMU " not in sent_payloads[0]
    assert "STATE R " not in sent_payloads[0] and "IMU R " not in sent_payloads[0]
    sent_payloads.clear()
    jc1._imus["L"] = (10, 20, 4096, 1, 2, 3)
    jc1.push_update("L")
    assert len(sent_payloads) == 1 and sent_payloads[0].startswith("IMU L "), f"expected IMU L, got {sent_payloads}"
    assert "FRAME " not in sent_payloads[0] and "STATE " not in sent_payloads[0]
    sent_payloads.clear()
    jc1._bits["L"] = int(Ns2Bit.DOWN)
    jc1._imus["L"] = (11, 22, 4096, 4, 5, 6)
    jc1.push_update("L")
    assert len(sent_payloads) == 1 and sent_payloads[0].startswith("FRAME L "), f"expected FRAME L, got {sent_payloads}"
    jc1._sock = None
    print("  PASS: audit regressions (gyro scale, NaN/Inf, Xbox runtime rumble, JoyCon1 FRAME/diff)")


def test_i18n_catalog_completeness() -> None:
    print("  Testing i18n catalog completeness & placeholder parity...")
    import re
    from core.i18n import TRANSLATIONS, VALID_LANGUAGES, resolve_language, tr

    zh = TRANSLATIONS["zh_CN"]
    en = TRANSLATIONS["en_US"]
    assert set(zh.keys()) == set(en.keys()), (
        f"key mismatch: zh_only={sorted(set(zh) - set(en))}, en_only={sorted(set(en) - set(zh))}"
    )
    ph_re = re.compile(r"\{([a-zA-Z0-9_]+)(?::[^}]*)?\}")
    for key in sorted(zh):
        assert isinstance(zh[key], str) and zh[key].strip(), f"empty zh_CN entry: {key}"
        assert isinstance(en[key], str) and en[key].strip(), f"empty en_US entry: {key}"
        assert set(ph_re.findall(zh[key])) == set(ph_re.findall(en[key])), (
            f"placeholder mismatch for {key}: zh={zh[key]!r} vs en={en[key]!r}"
        )

    assert set(VALID_LANGUAGES) == {"system", "zh_CN", "en_US"}
    assert resolve_language("zh_CN") == "zh_CN"
    assert resolve_language("en_US") == "en_US"
    assert resolve_language("system") in {"zh_CN", "en_US"}
    assert resolve_language("invalid_lang") in {"zh_CN", "en_US"}
    assert tr("nav.appearance_steam", lang="zh_CN") == "5. 外观与语言"
    assert tr("nav.appearance_steam", lang="en_US") == "5. Appearance & Language"
    print(f"  PASS: i18n catalog ({len(zh)} keys verified across zh_CN / en_US)")


def main() -> None:
    test_viiper_stick_calibration()
    test_real_nyxi_packets()
    test_hd_rumble2()
    test_xbox_regression()
    test_mouse_report_decode()
    test_official_joycon2_report05_and_dual_handshake()
    test_audit_regressions()
    test_i18n_catalog_completeness()
    if env_bool("HYPERION_SKIP_HW_TESTS", False):
        print("[6/6] [SKIP] Live HIDMaestro + SDL2 test (HYPERION_SKIP_HW_TESTS=1)")
    else:
        test_live_hidmaestro_sdl2()
    print("\nALL VERIFICATION CHECKS PASSED!")


if __name__ == "__main__":
    main()
