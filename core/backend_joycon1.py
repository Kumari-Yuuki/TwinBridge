"""HIDMaestro output backend: bridges NYXI Hyperion 3 Ultra (BLE) to virtual Switch 1 Joy-Con (L/R)."""

from __future__ import annotations

import asyncio
import logging
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from .device_cleanup import CREATE_NO_WINDOW, cleanup_joycon1_devices, is_admin, kill_hmbridge_processes
from .env_config import env_int
from .imu_proc import imu_jc2_to_jc1
from .jc2_protocol import Ns2Bit, ParsedSideFrame
from .rumble_hd import attach_client, detach_client, get_sender, stop_all_senders
from .runtime_paths import app_dir, resolve_hidmaestro_assets
from .stick_cal import ViiperStickCalibrator

log = logging.getLogger(__name__)

BRIDGE_PORT = 3250


def default_bridge_port() -> int:
    return env_int("HYPERION_HMBRIDGE_PORT", BRIDGE_PORT, lo=1024, hi=65535)

# Exact HMButton bit masks for joycon-l.json / joycon-r.json
_HM_MINUS = 1 << 8
_HM_LS = 1 << 10
_HM_CAPTURE = 1 << 13
_HM_L1 = 1 << 14
_HM_R1 = 1 << 14
_HM_TRIGGER = 1 << 15
_HM_SL = 1 << 4
_HM_SR = 1 << 5
_HM_GL = 1 << 6
_HM_GR = 1 << 7

_HM_R_POS_A = 1 << 0
_HM_R_POS_X = 1 << 1
_HM_R_POS_B = 1 << 2
_HM_R_POS_Y = 1 << 3
_HM_PLUS = 1 << 9
_HM_RS = 1 << 11
_HM_HOME = 1 << 12


def ns2_to_hm(bits: Ns2Bit | int, side: str) -> int:
    """Map Ns2Bit semantic buttons to HIDMaestro 32-bit HMButton mask."""
    b = int(bits)
    hm = 0
    if side.upper().startswith("L"):
        if b & Ns2Bit.MINUS: hm |= _HM_MINUS
        if b & Ns2Bit.LS: hm |= _HM_LS
        if b & Ns2Bit.CAPTURE: hm |= _HM_CAPTURE
        if b & Ns2Bit.L: hm |= _HM_L1
        if b & Ns2Bit.ZL: hm |= _HM_TRIGGER
        if b & Ns2Bit.SL_L: hm |= _HM_SL
        if b & Ns2Bit.SR_L: hm |= _HM_SR
        if b & Ns2Bit.GL: hm |= _HM_GL
        if b & Ns2Bit.GR: hm |= _HM_GR
    else:
        if b & Ns2Bit.A: hm |= _HM_R_POS_A
        if b & Ns2Bit.B: hm |= _HM_R_POS_B
        if b & Ns2Bit.X: hm |= _HM_R_POS_X
        if b & Ns2Bit.Y: hm |= _HM_R_POS_Y
        if b & Ns2Bit.PLUS: hm |= _HM_PLUS
        if b & Ns2Bit.RS: hm |= _HM_RS
        if b & Ns2Bit.HOME: hm |= _HM_HOME
        if b & Ns2Bit.R: hm |= _HM_R1
        if b & Ns2Bit.ZR: hm |= _HM_TRIGGER
        if b & Ns2Bit.SL_R: hm |= _HM_SL
        if b & Ns2Bit.SR_R: hm |= _HM_SR
        if b & Ns2Bit.GL: hm |= _HM_GL
        if b & Ns2Bit.GR: hm |= _HM_GR
    return hm & 0xFFFFFFFF


def ns2_hat_degrees(bits: Ns2Bit | int) -> Optional[float]:
    """Convert D-Pad bits into HatDegrees (0..315 clockwise from North, or None)."""
    b = int(bits)
    up = bool(b & Ns2Bit.UP)
    down = bool(b & Ns2Bit.DOWN)
    left = bool(b & Ns2Bit.LEFT)
    right = bool(b & Ns2Bit.RIGHT)
    if up and right:
        return 45.0
    if right and down:
        return 135.0
    if down and left:
        return 225.0
    if left and up:
        return 315.0
    if up:
        return 0.0
    if right:
        return 90.0
    if down:
        return 180.0
    if left:
        return 270.0
    return None


class JoyCon1Backend:
    """Bridges Left & Right NYXI Joy-Con 2 halves into two virtual Joy-Con 1s via HIDMaestro."""

    def __init__(
        self,
        project_root: Optional[Path] = None,
        phys_travel: int = ViiperStickCalibrator.DEFAULT_PHYS_TRAVEL,
        stick_deadband: int = ViiperStickCalibrator.DEFAULT_DEADBAND,
        enable_rumble: bool = True,
        port: Optional[int] = None,
        debug: bool = False,
        auto_start: bool = True,
        on_log: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.root = Path(project_root) if project_root else app_dir()
        self.port = default_bridge_port() if port is None else int(port)
        self.enable_rumble = bool(enable_rumble)
        self.debug = bool(debug)
        self.on_log = on_log
        self.calibrator = ViiperStickCalibrator(phys_travel=phys_travel, deadband=stick_deadband)

        self._lock = threading.Lock()
        self._bits: dict[str, int] = {"L": 0, "R": 0}
        self._sticks: dict[str, tuple[int, int]] = {"L": (2048, 2048), "R": (2048, 2048)}
        self._imus: dict[str, tuple[int, int, int, int, int, int]] = {
            "L": (0, 0, 4096, 0, 0, 0),
            "R": (0, 0, 4096, 0, 0, 0),
        }
        self._last_pushed_state: dict[str, Optional[tuple]] = {"L": None, "R": None}
        self._last_pushed_imu: dict[str, Optional[tuple]] = {"L": None, "R": None}

        self._sock: Optional[socket.socket] = None
        self._rbuf = bytearray()
        self._proc: Optional[subprocess.Popen] = None
        self._read_thread: Optional[threading.Thread] = None
        self._started = False
        self._stop = False
        self._ever_started = False
        self._init_failed = False
        self._next_retry_at = 0.0
        self._last_debug = ""

        if auto_start:
            self.ensure_started()

    def _log(self, msg: str) -> None:
        print(msg)
        if self.on_log is not None:
            try:
                self.on_log(msg)
            except Exception:
                pass

    def _resolve_paths(self) -> tuple[str, str, str, str]:
        return resolve_hidmaestro_assets(self.root)

    def _fail(self) -> None:
        if not self._ever_started:
            self._init_failed = True
        else:
            self._init_failed = False
            self._next_retry_at = time.time() + 5.0

    def ensure_started(self) -> bool:
        if self._started:
            return True
        if self._init_failed or time.time() < self._next_retry_at:
            return False

        try:
            dotnet_exe, hm_dll, bin_dir, profiles_dir = self._resolve_paths()
        except Exception as exc:
            self._log(f"[JoyCon1] 路径检查失败: {exc}")
            self._fail()
            return False

        kill_hmbridge_processes()
        time.sleep(0.2)

        try:
            if is_admin():
                self._proc = subprocess.Popen(
                    [dotnet_exe, hm_dll, profiles_dir, str(self.port)],
                    cwd=bin_dir,
                    creationflags=CREATE_NO_WINDOW,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                # HmBridge requires administrator token to create HIDMaestro Usbip devices
                ps = (
                    f"Start-Process -FilePath '{dotnet_exe}' "
                    f"-ArgumentList @('{hm_dll}', '{profiles_dir}', '{self.port}') "
                    f"-WorkingDirectory '{bin_dir}' "
                    "-Verb RunAs -WindowStyle Hidden"
                )
                self._proc = subprocess.Popen(
                    ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                    creationflags=CREATE_NO_WINDOW,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
        except Exception as exc:
            self._log(f"[JoyCon1] 启动 HmBridge 失败: {exc}")
            self._fail()
            return False

        deadline = time.time() + 20.0
        sock: Optional[socket.socket] = None
        while time.time() < deadline:
            try:
                sock = socket.create_connection(("127.0.0.1", self.port), timeout=0.3)
                break
            except OSError:
                time.sleep(0.15)

        if sock is None:
            self._log(f"[JoyCon1] HmBridge TCP 端口 127.0.0.1:{self.port} 未就绪（请确认已允许管理员权限）")
            self._fail()
            return False

        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.settimeout(0.3)
            self._sock = sock
            self._send_raw("HELLO\n")
            self._read_reply(1.0)
            self._send_raw("INIT\n")
            if not self._wait_ok(15.0):
                self._log("[JoyCon1] HmBridge INIT 失败")
                self._close_conn()
                self._fail()
                return False
            self._send_raw("SUB\n")
            self._read_reply(0.5)
        except Exception as exc:
            self._log(f"[JoyCon1] 连接 HmBridge 失败: {exc}")
            self._close_conn()
            self._fail()
            return False

        self._started = True
        self._ever_started = True
        self._stop = False
        with self._lock:
            self._last_pushed_state = {"L": None, "R": None}
            self._last_pushed_imu = {"L": None, "R": None}
        self._read_thread = threading.Thread(target=self._reader_loop, daemon=True, name="hmbridge-reader")
        self._read_thread.start()
        self._log("[JoyCon1] HIDMaestro 虚拟 Joy-Con (L) & Joy-Con (R) [VID 057E / PID 2006·2007] 已就绪！")
        return True

    def _send_raw(self, text: str) -> None:
        if not self._sock:
            raise RuntimeError("HmBridge socket not connected")
        with self._lock:
            self._sock.sendall(text.encode("utf-8"))

    def _read_reply(self, seconds: float) -> None:
        assert self._sock is not None
        end = time.time() + seconds
        while time.time() < end:
            try:
                chunk = self._sock.recv(65536)
                if not chunk:
                    return
                self._rbuf.extend(chunk)
                while b"\n" in self._rbuf:
                    line, _, self._rbuf = self._rbuf.partition(b"\n")
                    self._handle_line(line.decode("utf-8", errors="replace").strip())
            except socket.timeout:
                pass

    def _wait_ok(self, seconds: float) -> bool:
        assert self._sock is not None
        end = time.time() + seconds
        while time.time() < end:
            try:
                chunk = self._sock.recv(65536)
                if not chunk:
                    return False
                self._rbuf.extend(chunk)
                while b"\n" in self._rbuf:
                    line, _, self._rbuf = self._rbuf.partition(b"\n")
                    txt = line.decode("utf-8", errors="replace").strip()
                    if txt == "OK":
                        return True
                    if txt.startswith("ERR"):
                        print(f"[JoyCon1] HmBridge 错误: {txt}")
                        return False
            except socket.timeout:
                pass
        return False

    def _reader_loop(self) -> None:
        while not self._stop and self._sock:
            try:
                chunk = self._sock.recv(65536)
                if not chunk:
                    break
                self._rbuf.extend(chunk)
                while b"\n" in self._rbuf:
                    line, _, self._rbuf = self._rbuf.partition(b"\n")
                    self._handle_line(line.decode("utf-8", errors="replace").strip())
            except socket.timeout:
                continue
            except Exception:
                break

        if not self._stop:
            log.warning("HmBridge 连接断开，2s 后尝试重建")
            self._started = False
            self._init_failed = False
            self._next_retry_at = time.time() + 2.0
            self._close_conn()

    def _handle_line(self, line: str) -> None:
        if not line:
            return
        if line.startswith("RUMBLE "):
            parts = line.split()
            if len(parts) >= 4:
                try:
                    side = parts[1].upper()
                    lblock = bytes.fromhex(parts[2])
                    rblock = bytes.fromhex(parts[3])
                except ValueError:
                    return
                self._on_jc1_rumble(side, lblock, rblock)
        elif line.startswith("RAW "):
            parts = line.split()
            if len(parts) >= 3:
                try:
                    side = parts[1].upper()
                    blk = bytes.fromhex(parts[2])[:4]
                except ValueError:
                    return
                self._on_jc1_rumble(side, blk, blk)

    def _on_jc1_rumble(self, side: str, left_blk: bytes, right_blk: bytes) -> None:
        if not self.enable_rumble:
            return
        blk = left_blk if side == "L" else right_blk
        if len(blk) < 4:
            blk = left_blk if len(left_blk) >= 4 else right_blk
        if len(blk) < 4:
            return
        get_sender("left" if side == "L" else "right").feed_block(blk[:4])

    def on_connect(self, side: str, client, loop: asyncio.AbstractEventLoop, _addr: str) -> None:
        self.calibrator.reset_side(side)
        if self.enable_rumble:
            attach_client("left" if side == "L" else "right", client, loop)

    def on_disconnect(self, side: str, _addr: str) -> None:
        detach_client("left" if side == "L" else "right")
        self.calibrator.reset_side(side)
        with self._lock:
            self._bits[side] = 0
            self._sticks[side] = (2048, 2048)
            self._imus[side] = (0, 0, 4096, 0, 0, 0)
            self._last_pushed_state[side] = None
            self._last_pushed_imu[side] = None
        self.push_update(side)

    def on_frame(self, frame: ParsedSideFrame) -> None:
        side = frame.side
        sx, sy = self.calibrator.calibrate_12bit(side, frame.raw_x, frame.raw_y)
        with self._lock:
            self._bits[side] = int(frame.buttons)
            self._sticks[side] = (sx, sy)
            if frame.has_imu:
                self._imus[side] = imu_jc2_to_jc1(side, frame.imu_raw)

        if self.debug:
            dbg = (
                f"L[bits=0x{self._bits['L']:07X} stick={self._sticks['L']} imu={self._imus['L']}] "
                f"R[bits=0x{self._bits['R']:07X} stick={self._sticks['R']} imu={self._imus['R']}]"
            )
            if dbg != self._last_debug:
                self._last_debug = dbg
                print(f"[DBG-JC1] {dbg}")

        self.push_update(side)

    def set_raw_state(
        self,
        side: str,
        buttons: Ns2Bit | int = 0,
        raw_x: int = 2048,
        raw_y: int = 2048,
        imu_raw6: Optional[tuple[int, int, int, int, int, int]] = None,
        calibrate_stick: bool = True,
    ) -> None:
        """Direct helper for programmatic input / integration testing."""
        key = "L" if side.upper().startswith("L") else "R"
        sx, sy = (
            self.calibrator.calibrate_12bit(key, raw_x, raw_y)
            if calibrate_stick
            else (max(0, min(4095, int(raw_x))), max(0, min(4095, int(raw_y))))
        )
        with self._lock:
            self._bits[key] = int(buttons)
            self._sticks[key] = (sx, sy)
            if imu_raw6 is not None:
                self._imus[key] = imu_jc2_to_jc1(key, imu_raw6)
        self.push_update()

    def push_update(self, side: Optional[str] = None) -> None:
        if not self._started or self._sock is None:
            return
        try:
            targets = ("L", "R") if side is None else (side,)
            lines: list[str] = []
            with self._lock:
                for s in targets:
                    bits = self._bits[s]
                    sx, sy = self._sticks[s]
                    imu = self._imus[s]
                    state_sig = (bits, sx, sy)
                    state_changed = state_sig != self._last_pushed_state[s]
                    imu_changed = imu != self._last_pushed_imu[s]
                    if state_changed and imu_changed:
                        btn = ns2_to_hm(bits, s)
                        hat = ns2_hat_degrees(bits)
                        hs = "-1" if hat is None else f"{hat:.1f}"
                        lines.append(
                            f"FRAME {s} {btn} {sx} {sy} {hs} "
                            f"{imu[0]} {imu[1]} {imu[2]} {imu[3]} {imu[4]} {imu[5]}\n"
                        )
                        self._last_pushed_state[s] = state_sig
                        self._last_pushed_imu[s] = imu
                    elif state_changed:
                        btn = ns2_to_hm(bits, s)
                        hat = ns2_hat_degrees(bits)
                        hs = "-1" if hat is None else f"{hat:.1f}"
                        if s == "L":
                            lines.append(f"STATE L {btn} {sx} {sy} 2048 2048 {hs}\n")
                        else:
                            lines.append(f"STATE R {btn} 2048 2048 {sx} {sy} {hs}\n")
                        self._last_pushed_state[s] = state_sig
                    elif imu_changed:
                        lines.append(f"IMU {s} {imu[0]} {imu[1]} {imu[2]} {imu[3]} {imu[4]} {imu[5]}\n")
                        self._last_pushed_imu[s] = imu
            if lines:
                self._send_raw("".join(lines))
        except Exception as exc:
            if self.debug:
                print(f"[JoyCon1] push_update error: {exc}")

    def _close_conn(self) -> None:
        with self._lock:
            sock = self._sock
            self._sock = None
            self._last_pushed_state = {"L": None, "R": None}
            self._last_pushed_imu = {"L": None, "R": None}
        if sock:
            try:
                sock.close()
            except Exception:
                pass

    def close(self) -> None:
        self._stop = True
        stop_all_senders()
        if self._sock:
            try:
                self._send_raw("QUIT\n")
            except Exception:
                pass
        rt = self._read_thread
        if rt is not None and rt.is_alive() and rt is not threading.current_thread():
            rt.join(timeout=0.5)
        self._read_thread = None
        self._close_conn()
        if self._proc:
            try:
                self._proc.terminate()
            except Exception:
                pass
            self._proc = None
        cleanup_joycon1_devices()
