"""Joy-Con 2 raw IMU -> Joy-Con 1 0x30 wire-equivalent values (for HIDMaestro HmBridge)."""

from __future__ import annotations

INT16_MAX = 32767

# JC2 IMU scale = 16.384 raw/dps; JC1 SPI(0x6020) scale = 13371/936 = 14.285256 raw/dps
JC2_GYRO_RAW_PER_DPS = 16.384
JC1_GYRO_RAW_PER_DPS = 13371.0 / 936.0
GYRO_SCALE = JC2_GYRO_RAW_PER_DPS / JC1_GYRO_RAW_PER_DPS  # ~1.146917


def _clamp(v: int) -> int:
    if v < -INT16_MAX:
        return -INT16_MAX
    if v > INT16_MAX:
        return INT16_MAX
    return int(v)


def imu_jc2_to_jc1(side: str, raw6: tuple[int, int, int, int, int, int]) -> tuple[int, int, int, int, int, int]:
    """Convert JC2 raw IMU (ax, ay, az, gx, gy, gz) into JC1 0x30 wire raw 6-tuple.

    Matches `hidmaestro_bridge/src/Program.cs:SetImu()` and Joy-Con 1 0x30 wire axes.
    """
    ax, ay, az, gx, gy, gz = (int(v) for v in raw6)

    ax_r = ay
    ay_r = -ax
    az_r = az
    gx_r = round(gy * GYRO_SCALE)
    gy_r = round(-gx * GYRO_SCALE)
    gz_r = round(gz * GYRO_SCALE)

    if side.upper().startswith("R"):
        ay_r = -ay_r
        az_r = -az_r
        gy_r = -gy_r
        gz_r = -gz_r

    return (
        _clamp(ax_r),
        _clamp(ay_r),
        _clamp(az_r),
        _clamp(gx_r),
        _clamp(gy_r),
        _clamp(gz_r),
    )
