"""Pure-Python Switch 2 / NYXI Hyperion 3 Ultra packet definitions, decoders, and IMU math.

This module intentionally has zero BLE / WinRT / OS dependencies so unit tests,
tools, and packet analyzers can import it directly on any platform.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass
from enum import IntFlag
from typing import Optional

# Switch 2 BLE manufacturer & product identifiers
NINTENDO_BLE_MFG_ID = 0x0553
NINTENDO_VID = 0x057E
PID_JOYCON2_R = 0x2066
PID_JOYCON2_L = 0x2067

# Switch 2 GATT UUIDs
INIT_CHAR_UUID = "00c5af5d-1964-4e30-8f51-1956f96bd282"
RATE_DESC_UUID = "679d5510-5a24-4dee-9557-95df80486ecb"
CMD_WRITE_UUID = "649d4ac9-8eb7-4e6c-af44-1ea54fe5f005"
CMD_RESP_1_UUID = "c765a961-d9d8-4d36-a20a-5315b111836a"
OTHER_NOTIFY_1_UUID = "d3bd69d2-841c-4241-ab15-f86f406d2a80"
OTHER_NOTIFY_2_UUID = "ab7de9be-89fe-49ad-828f-118f09df7fde"
REPORT_05_UUID = "ab7de9be-89fe-49ad-828f-118f09df7fd2"

SIDE_UUIDS = {
    "L": {
        "report": "cc1bbbb5-7354-4d32-a716-a81cb241a32a",
        "vib": "289326cb-a471-485d-a8f4-240c14f18241",
        "vib_cmd": "ce49a830-dced-48ae-931e-c8cf88aadbea",
        "resp2": "63a3810f-aec7-474b-9010-3d52403cb996",
    },
    "R": {
        "report": "d5a9e01e-2ffc-4cca-b20c-8b67142bf442",
        "vib": "fa19b0fb-cd1f-46a7-84a1-bbb09e00c149",
        "vib_cmd": "65a724b3-f1e7-4a61-8078-a342376b27ff",
        "resp2": "640ca58e-0e88-410c-a7f3-426faf2b690b",
    },
}


class Ns2Bit(IntFlag):
    """Semantic Switch 2 button bitmask."""

    B = 1 << 0
    A = 1 << 1
    Y = 1 << 2
    X = 1 << 3
    R = 1 << 4
    ZR = 1 << 5
    PLUS = 1 << 6
    RS = 1 << 7

    DOWN = 1 << 8
    RIGHT = 1 << 9
    LEFT = 1 << 10
    UP = 1 << 11
    L = 1 << 12
    ZL = 1 << 13
    MINUS = 1 << 14
    LS = 1 << 15

    HOME = 1 << 16
    CAPTURE = 1 << 17
    C = 1 << 18
    SL_L = 1 << 19
    SR_L = 1 << 20
    SL_R = 1 << 21
    SR_R = 1 << 22
    GL = 1 << 23
    GR = 1 << 24


@dataclass
class ParsedSideFrame:
    """Decoded input frame for one controller half ('L' or 'R')."""

    side: str
    buttons: Ns2Bit
    raw_x: int
    raw_y: int
    imu_raw: tuple[int, int, int, int, int, int] = (0, 0, 4096, 0, 0, 0)
    has_imu: bool = False
    battery_pct: int = -1
    charging: bool = False
    report_type: str = "0x07"
    mouse_dx: int = 0
    mouse_dy: int = 0
    mouse_lift: int = 0


def clamp16(v: int) -> int:
    if v > 32767:
        return 32767
    if v < -32767:
        return -32767
    return int(v)


_STRUCT_ACCEL = struct.Struct("<iii")
_STRUCT_MOUSE = struct.Struct("<hhB")
_STRUCT_MOUSE_05 = struct.Struct("<4H")
_STRUCT_IMU3 = struct.Struct("<3h")


def unpack_stick_12bit(data: bytes | bytearray | memoryview, offset: int = 0) -> tuple[int, int]:
    """Decode Switch 2 packed 12-bit stick (3 bytes -> x, y in 0..4095)."""
    if len(data) < offset + 3:
        return 2048, 2048
    x = data[offset] | ((data[offset + 1] & 0x0F) << 8)
    y = (data[offset + 1] >> 4) | (data[offset + 2] << 4)
    return x, y


class QuatMotionDecoder:
    """Stateful decoder for 30-byte packed quaternion + 32-bit accel IMU in reports 0x07/0x08.

    Math matches SDL3 `SDL_hidapi_switch2.c` (lines 1620-1676) and converts to the
    Switch 2 0x05 raw IMU convention (4096 LSB/g accel, 16.384 LSB/dps gyro).
    """

    _QUAT_SWIZ = (
        (1, 2, 3, 0),
        (2, 3, 0, 1),
        (3, 0, 1, 2),
        (0, 1, 2, 3),
    )

    def __init__(self) -> None:
        self.last_quat: Optional[list[float]] = None

    def reset(self) -> None:
        self.last_quat = None

    def decode(self, motion_bytes: bytes | bytearray | memoryview, offset: int = 0) -> tuple[bool, tuple[int, int, int, int, int, int]]:
        if len(motion_bytes) < offset + 30:
            return False, (0, 0, 4096, 0, 0, 0)

        m = motion_bytes
        o = offset
        delta = (m[o + 1] >> 4) | (m[o + 2] << 4)

        # 32-bit Q16 signed accelerometer -> 16-bit JC2 raw (4096 LSB/g)
        a0, a1, a2 = _STRUCT_ACCEL.unpack_from(m, o + 0x10)
        raw_ax = clamp16(round(a0 / 65536.0))
        raw_ay = clamp16(round(a1 / 65536.0))
        raw_az = clamp16(round(a2 / 65536.0))

        # Packed 25-bit quaternion components
        qi = m[o + 4] & 3
        sw = self._QUAT_SWIZ[qi]
        q = [0.0, 0.0, 0.0, 0.0]
        q[sw[0]] = float(0x1FFFFFF)
        q[sw[1]] = float((m[o + 5] >> 1) | (m[o + 6] << 7) | (m[o + 7] << 15) | ((m[o + 8] & 0x03) << 23))
        q[sw[2]] = float(m[o + 9] | (m[o + 10] << 8) | (m[o + 11] << 16) | ((m[o + 12] & 0x01) << 24))
        q[sw[3]] = float((m[o + 12] >> 7) | (m[o + 13] << 1) | (m[o + 14] << 9) | (m[o + 15] << 17))

        for idx in range(4):
            q[idx] = q[idx] / float(0x1FFFFFF) * 2.0 - 1.0

        if q[0] < 0.0:
            q[0] = -q[0]
            q[1] = -q[1]
            q[2] = -q[2]
            q[3] = -q[3]

        norm = math.sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3])
        if norm < 1e-9:
            return True, (raw_ax, raw_ay, raw_az, 0, 0, 0)
        inv = 1.0 / norm
        q[0] *= inv
        q[1] *= inv
        q[2] *= inv
        q[3] *= inv

        raw_gx = 0
        raw_gy = 0
        raw_gz = 0

        if self.last_quat is not None and 0 < delta <= 200:
            lq = self.last_quat
            dq0 = +q[0] * lq[0] + q[1] * lq[1] + q[2] * lq[2] + q[3] * lq[3]
            dq1 = +q[1] * lq[0] - q[0] * lq[1] - q[2] * lq[3] + q[3] * lq[2]
            dq2 = -q[0] * lq[2] + q[1] * lq[3] + q[2] * lq[0] - q[3] * lq[1]
            dq3 = -q[0] * lq[3] - q[1] * lq[2] + q[2] * lq[1] + q[3] * lq[0]

            # Shortest-arc hemisphere guard against +/-180 deg sign flip
            if dq0 < 0.0:
                dq0 = -dq0
                dq1 = -dq1
                dq2 = -dq2
                dq3 = -dq3

            g0_rad = math.atan2(2.0 * (dq0 * dq3 + dq1 * dq2), 1.0 - 2.0 * (dq2 * dq2 + dq3 * dq3))
            g1_rad = -math.atan2(2.0 * (dq0 * dq1 + dq2 * dq3), 1.0 - 2.0 * (dq1 * dq1 + dq2 * dq2))
            g2_rad = math.asin(max(-1.0, min(1.0, 2.0 * (dq0 * dq2 - dq1 * dq3))))

            rate = 800.0 / float(delta)
            g0_dps = math.degrees(g0_rad * rate)
            g1_dps = math.degrees(g1_rad * rate)
            g2_dps = math.degrees(g2_rad * rate)

            raw_gx = clamp16(round(+g0_dps * 16.384))
            raw_gy = clamp16(round(-g2_dps * 16.384))
            raw_gz = clamp16(round(+g1_dps * 16.384))

        self.last_quat = q
        return True, (raw_ax, raw_ay, raw_az, raw_gx, raw_gy, raw_gz)


def _decode_power_byte(power: int) -> tuple[int, bool]:
    # Bit 0 (0x01) = external power (USB-C plugged in / full on charger); Bit 1 (0x02) = active charging
    charging = bool(power & 0x03)
    # Bits [2:5] = battery level (0..8 spans 0%..100% on Switch 4-bar scale; official max 9 clamps to 100%)
    level = (power >> 2) & 0x0F
    battery_pct = min(100, (level * 100 + 4) // 8)
    return battery_pct, charging


def parse_report_07_left(data: bytes, motion_dec: Optional[QuatMotionDecoder] = None) -> Optional[ParsedSideFrame]:
    """Parse Joy-Con 2 (L) BLE notification (report 0x07 without report ID)."""
    if len(data) < 8:
        return None
    battery_pct, charging = _decode_power_byte(data[1])
    b0, b1 = data[2], data[3]
    btns = Ns2Bit(0)
    if b0 & 0x01: btns |= Ns2Bit.DOWN
    if b0 & 0x02: btns |= Ns2Bit.RIGHT
    if b0 & 0x04: btns |= Ns2Bit.LEFT
    if b0 & 0x08: btns |= Ns2Bit.UP
    if b0 & 0x10: btns |= Ns2Bit.L
    if b0 & 0x20: btns |= Ns2Bit.ZL
    if b0 & 0x40: btns |= Ns2Bit.MINUS
    if b0 & 0x80: btns |= Ns2Bit.LS

    if b1 & 0x01: btns |= Ns2Bit.CAPTURE
    if b1 & 0x04: btns |= Ns2Bit.GL
    if b1 & 0x40: btns |= Ns2Bit.SR_L
    if b1 & 0x80: btns |= Ns2Bit.SL_L

    raw_x, raw_y = unpack_stick_12bit(data, 5)

    mouse_dx, mouse_dy, mouse_lift = 0, 0, 0
    if len(data) >= 14:
        dx, dy, lift = _STRUCT_MOUSE.unpack_from(data, 9)
        if abs(dx) <= 2048 and abs(dy) <= 2048:
            mouse_dx, mouse_dy = dx, dy
        mouse_lift = lift

    has_imu = False
    imu_raw = (0, 0, 4096, 0, 0, 0)
    if motion_dec is not None and len(data) >= 15 + 30 and data[0x0E] == 30:
        has_imu, imu_raw = motion_dec.decode(data, 0x0F)

    return ParsedSideFrame(
        side="L",
        buttons=btns,
        raw_x=raw_x,
        raw_y=raw_y,
        imu_raw=imu_raw,
        has_imu=has_imu,
        battery_pct=battery_pct,
        charging=charging,
        report_type="0x07",
        mouse_dx=mouse_dx,
        mouse_dy=mouse_dy,
        mouse_lift=mouse_lift,
    )


def parse_report_08_right(data: bytes, motion_dec: Optional[QuatMotionDecoder] = None) -> Optional[ParsedSideFrame]:
    """Parse Joy-Con 2 (R) BLE notification (report 0x08 without report ID)."""
    if len(data) < 8:
        return None
    battery_pct, charging = _decode_power_byte(data[1])
    b0, b1 = data[2], data[3]
    btns = Ns2Bit(0)
    if b0 & 0x01: btns |= Ns2Bit.B
    if b0 & 0x02: btns |= Ns2Bit.A
    if b0 & 0x04: btns |= Ns2Bit.Y
    if b0 & 0x08: btns |= Ns2Bit.X
    if b0 & 0x10: btns |= Ns2Bit.R
    if b0 & 0x20: btns |= Ns2Bit.ZR
    if b0 & 0x40: btns |= Ns2Bit.PLUS
    if b0 & 0x80: btns |= Ns2Bit.RS

    if b1 & 0x01: btns |= Ns2Bit.HOME
    if b1 & 0x04: btns |= Ns2Bit.GR
    if b1 & 0x10: btns |= Ns2Bit.C
    if b1 & 0x40: btns |= Ns2Bit.SR_R
    if b1 & 0x80: btns |= Ns2Bit.SL_R

    raw_x, raw_y = unpack_stick_12bit(data, 5)

    mouse_dx, mouse_dy, mouse_lift = 0, 0, 0
    if len(data) >= 14:
        dx, dy, lift = _STRUCT_MOUSE.unpack_from(data, 9)
        if abs(dx) <= 2048 and abs(dy) <= 2048:
            mouse_dx, mouse_dy = dx, dy
        mouse_lift = lift

    has_imu = False
    imu_raw = (0, 0, 4096, 0, 0, 0)
    if motion_dec is not None and len(data) >= 16 + 30 and data[0x0F] == 30:
        has_imu, imu_raw = motion_dec.decode(data, 0x10)

    return ParsedSideFrame(
        side="R",
        buttons=btns,
        raw_x=raw_x,
        raw_y=raw_y,
        imu_raw=imu_raw,
        has_imu=has_imu,
        battery_pct=battery_pct,
        charging=charging,
        report_type="0x08",
        mouse_dx=mouse_dx,
        mouse_dy=mouse_dy,
        mouse_lift=mouse_lift,
    )


def build_official_cmd14_init_commands() -> list[bytes]:
    """Official Switch 2 Joy-Con 2 init commands over handle 0x0014 (CMD_WRITE_UUID).

    Uses 8-byte header + payload with NO 17-byte zero prefix.
    Intentionally omits 0x15 Bluetooth pairing commands so console pairing is preserved.
    """
    def _cmd(cmd_id: int, sub_id: int, payload: bytes = b"") -> bytes:
        hdr = bytes([cmd_id, 0x91, 0x01, sub_id, 0x00, len(payload), 0x00, 0x00])
        return hdr + payload

    return [
        _cmd(0x09, 0x07, bytes([0x01, 0, 0, 0, 0, 0, 0, 0])),  # Player 1 LED
        _cmd(0x0C, 0x02, bytes([0x37, 0, 0, 0])),              # Init official feature flags (incl. Motion + Mouse + 0x20)
        _cmd(0x0C, 0x04, bytes([0x37, 0, 0, 0])),              # Enable official feature flags
        _cmd(0x0A, 0x02, bytes([0x03, 0, 0, 0])),              # Connection haptic preset
    ]


def parse_report_05(
    data: bytes,
    side: str,
    prev_mouse: Optional[tuple[int, int]] = None,
) -> Optional[ParsedSideFrame]:
    """Parse official Switch 2 common input report 0x05 (buttons, sticks, mouse, battery, IMU)."""
    if len(data) < 16:
        return None
    b4, b5, b6, b7 = data[4], data[5], data[6], data[7]
    btns = Ns2Bit(0)
    if side == "L":
        if b6 & 0x01: btns |= Ns2Bit.DOWN
        if b6 & 0x02: btns |= Ns2Bit.UP
        if b6 & 0x04: btns |= Ns2Bit.RIGHT
        if b6 & 0x08: btns |= Ns2Bit.LEFT
        if b6 & 0x10: btns |= Ns2Bit.SR_L
        if b6 & 0x20: btns |= Ns2Bit.SL_L
        if b6 & 0x40: btns |= Ns2Bit.L
        if b6 & 0x80: btns |= Ns2Bit.ZL
        if b5 & 0x01: btns |= Ns2Bit.MINUS
        if b5 & 0x08: btns |= Ns2Bit.LS
        if b5 & 0x20: btns |= Ns2Bit.CAPTURE
        raw_x, raw_y = unpack_stick_12bit(data[10:13])
    else:
        if b4 & 0x01: btns |= Ns2Bit.Y
        if b4 & 0x02: btns |= Ns2Bit.X
        if b4 & 0x04: btns |= Ns2Bit.B
        if b4 & 0x08: btns |= Ns2Bit.A
        if b4 & 0x10: btns |= Ns2Bit.SR_R
        if b4 & 0x20: btns |= Ns2Bit.SL_R
        if b4 & 0x40: btns |= Ns2Bit.R
        if b4 & 0x80: btns |= Ns2Bit.ZR
        if b5 & 0x02: btns |= Ns2Bit.PLUS
        if b5 & 0x04: btns |= Ns2Bit.RS
        if b5 & 0x10: btns |= Ns2Bit.HOME
        if b5 & 0x40: btns |= Ns2Bit.C
        raw_x, raw_y = unpack_stick_12bit(data, 13)

    if b7 & 0x02: btns |= Ns2Bit.GL
    if b7 & 0x01: btns |= Ns2Bit.GR

    mouse_dx, mouse_dy, mouse_lift = 0, 0, 0
    if len(data) >= 24:
        mx, my, rough, dist = _STRUCT_MOUSE_05.unpack_from(data, 16)
        if 0 < dist < 1000 and rough < 4000:
            mouse_lift = 0
            if prev_mouse is not None:
                dx = ((mx - prev_mouse[0] + 0x8000) & 0xFFFF) - 0x8000
                dy = ((my - prev_mouse[1] + 0x8000) & 0xFFFF) - 0x8000
                if abs(dx) <= 2048 and abs(dy) <= 2048:
                    mouse_dx, mouse_dy = dx, dy
        else:
            mouse_lift = 1

    battery_pct = -1
    charging = False
    if len(data) >= 34:
        mv = int.from_bytes(data[31:33], "little")
        if 2500 <= mv <= 4500:
            battery_pct = max(0, min(100, round((mv - 3400) * 100.0 / 750.0)))
        charging = data[33] >= 0x10

    has_imu = False
    imu_raw = (0, 0, 4096, 0, 0, 0)
    if len(data) >= 0x3C:
        a = _STRUCT_IMU3.unpack_from(data, 0x30)
        g = _STRUCT_IMU3.unpack_from(data, 0x36)
        imu_raw = (a[0], a[1], a[2], g[0], g[1], g[2])
        has_imu = any(v != 0 for v in imu_raw)

    return ParsedSideFrame(
        side=side,
        buttons=btns,
        raw_x=raw_x,
        raw_y=raw_y,
        imu_raw=imu_raw,
        has_imu=has_imu,
        battery_pct=battery_pct,
        charging=charging,
        report_type="0x05",
        mouse_dx=mouse_dx,
        mouse_dy=mouse_dy,
        mouse_lift=mouse_lift,
    )

__all__ = [
    "NINTENDO_BLE_MFG_ID",
    "NINTENDO_VID",
    "PID_JOYCON2_R",
    "PID_JOYCON2_L",
    "INIT_CHAR_UUID",
    "RATE_DESC_UUID",
    "CMD_WRITE_UUID",
    "CMD_RESP_1_UUID",
    "OTHER_NOTIFY_1_UUID",
    "OTHER_NOTIFY_2_UUID",
    "REPORT_05_UUID",
    "SIDE_UUIDS",
    "Ns2Bit",
    "ParsedSideFrame",
    "clamp16",
    "unpack_stick_12bit",
    "QuatMotionDecoder",
    "_decode_power_byte",
    "parse_report_07_left",
    "parse_report_08_right",
    "build_official_cmd14_init_commands",
    "parse_report_05",
]
