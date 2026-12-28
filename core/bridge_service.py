"""Thread-safe controller & virtual backend service bridging BLE asyncio and Qt UI."""

from __future__ import annotations

import asyncio
import copy
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .backend_base import ControllerBackend
from .backend_joycon1 import JoyCon1Backend
from .backend_xbox import XboxBackend
from .config_store import BridgeConfig, load_config, save_config
from .device_cleanup import cleanup_joycon1_devices, is_admin
from .jc2_protocol import NyxiBleManager, ParsedSideFrame
from .rumble_hd import (
    JC2_HF_FREQ,
    JC2_LF_FREQ,
    attach_client,
    encode_jc2,
    get_sender,
    neutral_jc2,
    stop_all_senders,
)
from .runtime_paths import log_path
from .stick_cal import ViiperStickCalibrator, XboxStickCalibrator
from .xbox_hd_rumble import XboxHdRumbleSynthesizer


@dataclass
class SideTelemetry:
    connected: bool = False
    connecting: bool = False
    address: str = ""
    hz: float = 0.0
    conn_interval_ms: float = 0.0
    battery_pct: int = -1
    charging: bool = False
    packets: int = 0
    buttons: int = 0
    raw_x: int = 2048
    raw_y: int = 2048
    out_x: float = 0.0
    out_y: float = 0.0
    cal_12bit: tuple[int, int] = (2048, 2048)
    imu_raw: tuple[int, int, int, int, int, int] = (0, 0, 4096, 0, 0, 0)
    mouse_dx: int = 0
    mouse_dy: int = 0
    mouse_lift: int = 0


@dataclass
class BridgeSnapshot:
    mode: str = "joycon1"
    backend_ready: bool = False
    switching_mode: bool = False
    backend_error: str = ""
    left: SideTelemetry = field(default_factory=SideTelemetry)
    right: SideTelemetry = field(default_factory=SideTelemetry)
    live_gyro_mode: str = "off"
    live_gyro_bias: tuple[float, float, float] = (0.0, 0.0, 0.0)
    live_optical_mouse: bool = False
    logs: list[str] = field(default_factory=list)
    log_seq: int = 0


class _BleCallbackProxy:
    """Thread-safe forwarding wrapper bound to NyxiBleManager so backends can hot-swap."""

    def __init__(self, service: "BridgeService") -> None:
        self._svc = service

    def on_frame(self, frame: ParsedSideFrame) -> None:
        self._svc._handle_frame(frame)

    def on_connect(self, side: str, client, loop: asyncio.AbstractEventLoop, addr: str) -> None:
        self._svc._handle_connect(side, client, loop, addr)

    def on_disconnect(self, side: str, addr: str) -> None:
        self._svc._handle_disconnect(side, addr)


class BridgeService:
    """Owns the background BLE loop, virtual controller backend, and telemetry snapshots."""

    def __init__(
        self,
        config: Optional[BridgeConfig] = None,
        enable_ble: bool = True,
        save_changes: bool = True,
        config_file: Optional[Path] = None,
        hm_port: Optional[int] = None,
    ) -> None:
        self._config_file = Path(config_file) if config_file is not None else None
        self._hm_port = hm_port
        self.config = (config if config is not None else load_config(self._config_file)).sanitized()
        self.enable_ble = bool(enable_ble)
        self.save_changes = bool(save_changes)

        self._lock = threading.RLock()
        self._swap_lock = threading.Lock()
        self._log_io_lock = threading.Lock()
        self._cfg_io_lock = threading.Lock()
        self._log_dir_ready = False
        self._logs: deque[str] = deque(maxlen=200)
        self._log_seq: int = 0

        self._backend: Optional[ControllerBackend] = None
        self._current_mode: str = self.config.mode
        self._backend_ready = False
        self._switching_mode = False
        self._backend_error = ""
        self._stopped = False

        # Fallback calibrators so UI stick visualizer works even before backend finishes starting
        self._preview_viiper = ViiperStickCalibrator(
            phys_travel=self.config.phys_travel,
            deadband=self.config.stick_deadband,
        )
        self._preview_xbox = XboxStickCalibrator(
            phys_travel=self.config.phys_travel,
            deadzone=self.config.deadzone,
            gamma=self.config.response_curve,
        )

        self._sides: dict[str, SideTelemetry] = {"L": SideTelemetry(), "R": SideTelemetry()}
        self._proxy = _BleCallbackProxy(self)
        self._ble = NyxiBleManager(
            on_frame=self._proxy.on_frame,
            on_connect=self._proxy.on_connect,
            on_disconnect=self._proxy.on_disconnect,
            debug=False,
            on_log=self.append_log,
            sync_ble_rate=self.config.sync_ble_rate,
        )
        self._log_file = log_path()
        self._ble_loop: Optional[asyncio.AbstractEventLoop] = None
        self._ble_stop_event: Optional[asyncio.Event] = None
        self._ble_ready_event = threading.Event()
        self._ble_thread: Optional[threading.Thread] = None
        self._worker_threads: list[threading.Thread] = []

    def _track_worker(self, thread: threading.Thread) -> None:
        self._worker_threads = [w for w in self._worker_threads if w.is_alive()]
        self._worker_threads.append(thread)

    def _persist_config_snapshot(self, cfg_snap: BridgeConfig) -> None:
        if not self.save_changes:
            return
        with self._cfg_io_lock:
            save_config(cfg_snap, self._config_file)

    def append_log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] {msg.strip()}"
        with self._lock:
            self._logs.append(line)
            self._log_seq += 1
            should_write = self.save_changes
        if should_write:
            with self._log_io_lock:
                try:
                    if not self._log_dir_ready:
                        self._log_file.parent.mkdir(parents=True, exist_ok=True)
                        self._log_dir_ready = True
                    if self._log_file.exists() and self._log_file.stat().st_size > 262144:
                        self._log_file.write_text("", encoding="utf-8")
                    with open(self._log_file, "a", encoding="utf-8") as f:
                        f.write(line + "\n")
                except Exception:
                    pass

    def clear_logs(self) -> None:
        with self._lock:
            self._logs.clear()
            self._log_seq += 1

    def start(self) -> None:
        if self._stopped:
            return
        self.append_log(f"正在初始化服务（目标模式: {self.config.mode}）...")
        if self.enable_ble and self._ble_thread is None:
            self._ble_ready_event.clear()
            self._ble_thread = threading.Thread(
                target=self._run_ble_loop,
                daemon=True,
                name="nyxi-ble-loop",
            )
            self._ble_thread.start()
            self._ble_ready_event.wait(timeout=3.0)

        t = threading.Thread(
            target=self._init_backend_worker,
            args=(self.config.mode,),
            daemon=True,
            name="bridge-init-backend",
        )
        self._track_worker(t)
        t.start()

    def _run_ble_loop(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        stop_ev = asyncio.Event()
        self._ble_loop = loop
        self._ble_stop_event = stop_ev
        self._ble_ready_event.set()
        try:
            loop.run_until_complete(self._ble.run(stop_ev))
        except Exception as exc:
            self.append_log(f"[BLE] 事件循环异常: {exc}")
        finally:
            try:
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:
                pass
            loop.close()

    def _build_backend(self, mode: str) -> ControllerBackend:
        cfg = self.config
        if mode == "joycon1":
            if not is_admin():
                self.append_log("[提示] 当前非管理员权限，启动 HmBridge 时将请求 UAC 提权")
            return JoyCon1Backend(
                phys_travel=cfg.phys_travel,
                stick_deadband=cfg.stick_deadband,
                enable_rumble=cfg.enable_rumble,
                port=self._hm_port,
                debug=False,
                auto_start=True,
                on_log=self.append_log,
            )
        return XboxBackend(
            nintendo_layout=cfg.nintendo_layout,
            deadzone=cfg.deadzone,
            enable_rumble=cfg.enable_rumble,
            debug=False,
            phys_travel=cfg.phys_travel,
            response_curve=cfg.response_curve,
            xbox_rumble_mode=cfg.xbox_rumble_mode,
            gyro_aim=cfg.gyro_aim,
            gyro_target=cfg.gyro_target,
            gyro_sens=cfg.gyro_sens,
            gyro_anti_deadzone=cfg.gyro_anti_deadzone,
            optical_mouse=cfg.optical_mouse,
            gl_map=cfg.gl_map,
            gr_map=cfg.gr_map,
            optical_mouse_sens=cfg.optical_mouse_sens,
            sr_turbo=cfg.sr_turbo,
            on_log=self.append_log,
        )

    def _init_backend_worker(self, mode: str) -> None:
        self.switch_mode(mode, force=True)

    def switch_mode(self, new_mode: str, force: bool = False) -> bool:
        mode = "joycon1" if new_mode == "joycon1" else "xbox"
        with self._swap_lock:
            if self._stopped:
                return False
            if not force and mode == self._current_mode and self._backend is not None and self._backend_ready:
                return True

            with self._lock:
                self._switching_mode = True
                self._backend_ready = False
                self._backend_error = ""
                old_backend = self._backend
                self._backend = None
                self.config.mode = mode
                self._current_mode = mode
                cfg_snap = copy.copy(self.config)
            self._persist_config_snapshot(cfg_snap)

            if old_backend is not None:
                self.append_log("正在卸载上一个虚拟手柄后端...")
                try:
                    old_backend.close()
                except Exception as exc:
                    self.append_log(f"[警告] 关闭旧后端时出错: {exc}")

            try:
                backend = self._build_backend(mode)
                ready = backend._started if isinstance(backend, JoyCon1Backend) else True
                err = ""
                if isinstance(backend, JoyCon1Backend) and not ready:
                    err = "HIDMaestro 虚拟 Joy-Con 1 启动失败（请确认管理员权限与 .NET 组件）"
                    try:
                        backend.close()
                    except Exception:
                        pass
                    backend_to_store = None
                else:
                    backend_to_store = backend

                if backend_to_store is not None and self._ble.loop is not None:
                    for side in ("L", "R"):
                        client = self._ble.clients.get(side)
                        if self._ble.connected.get(side) and client is not None:
                            try:
                                backend_to_store.on_connect(
                                    side,
                                    client,
                                    self._ble.loop,
                                    self._ble.addresses.get(side, ""),
                                )
                            except Exception as exc:
                                self.append_log(f"[{side}] 重绑后端失败: {exc}")

                with self._lock:
                    self._backend = backend_to_store
                    self._backend_ready = ready
                    self._backend_error = err
                    self._switching_mode = False

                if ready:
                    name = "Joy-Con (L/R) [HIDMaestro]" if mode == "joycon1" else "Xbox 360 Pro [ViGEmBus]"
                    self.append_log(f"后端已就绪: {name}")
                else:
                    self.append_log(f"[错误] {err}")
                return ready
            except Exception as exc:
                err_msg = str(exc)
                if mode == "xbox" and ("BUS_NOT_FOUND" in err_msg.upper() or "VIGEM" in err_msg.upper()):
                    err_msg = (
                        "未检测到 ViGEmBus 驱动（仅 Xbox 360 模式需要；Joy-Con 1 模式可直接开箱使用）。"
                        "请到「系统诊断与日志」点击一键安装 ViGEmBus 驱动。"
                    )
                with self._lock:
                    self._backend = None
                    self._backend_ready = False
                    self._backend_error = err_msg
                    self._switching_mode = False
                self.append_log(f"[错误] 后端初始化异常: {err_msg}")
                return False

    def switch_mode_async(self, new_mode: str) -> None:
        t = threading.Thread(
            target=self.switch_mode,
            args=(new_mode,),
            kwargs={"force": False},
            daemon=True,
            name=f"switch-mode-{new_mode}",
        )
        self._track_worker(t)
        t.start()

    def flush_config(self) -> None:
        if not self.save_changes:
            return
        with self._lock:
            cfg_snap = copy.copy(self.config)
        self._persist_config_snapshot(cfg_snap)

    def apply_config(self, cfg: BridgeConfig, persist_now: bool = True) -> None:
        clean = cfg.sanitized()
        with self._lock:
            prev_mode = self._current_mode
            self.config = clean

            self._preview_viiper.phys_travel = clean.phys_travel
            self._preview_viiper.deadband = clean.stick_deadband
            self._preview_xbox.phys_travel = float(clean.phys_travel)
            self._preview_xbox.deadzone = float(clean.deadzone)
            self._preview_xbox.gamma = float(clean.response_curve)

            sync_changed = clean.sync_ble_rate != self._ble.sync_ble_rate
            backend = self._backend
            mode_changed = clean.mode != prev_mode

        if self.save_changes and persist_now:
            self._persist_config_snapshot(clean)
        if sync_changed:
            self._ble.set_sync_ble_rate(clean.sync_ble_rate)
        if mode_changed:
            self.switch_mode_async(clean.mode)
            return
        if backend is not None:
            self._apply_live_params(backend, clean)

    def _apply_live_params(self, backend: JoyCon1Backend | XboxBackend, cfg: BridgeConfig) -> None:
        rumble_changed = backend.enable_rumble != cfg.enable_rumble
        backend.enable_rumble = cfg.enable_rumble
        for key in ("left", "right"):
            get_sender(key).enabled = cfg.enable_rumble
        if rumble_changed:
            if cfg.enable_rumble and self._ble.loop is not None:
                for side in ("L", "R"):
                    c = self._ble.clients.get(side)
                    if self._ble.connected.get(side) and c is not None:
                        attach_client("left" if side == "L" else "right", c, self._ble.loop)
            elif not cfg.enable_rumble:
                for key in ("left", "right"):
                    try:
                        get_sender(key).silence()
                    except Exception:
                        pass

        if isinstance(backend, JoyCon1Backend):
            backend.calibrator.phys_travel = max(200, int(cfg.phys_travel))
            backend.calibrator.deadband = max(0, int(cfg.stick_deadband))
        elif isinstance(backend, XboxBackend):
            with backend._state_lock:
                backend.nintendo_layout = cfg.nintendo_layout
                backend.deadzone = cfg.deadzone
                backend.calibrator.phys_travel = max(200.0, float(cfg.phys_travel))
                backend.calibrator.deadzone = cfg.deadzone
                backend.calibrator.gamma = cfg.response_curve
                backend.rumble_synth.mode = cfg.xbox_rumble_mode
                backend.gyro.mode = cfg.gyro_aim
                backend.gyro.target = cfg.gyro_target
                backend.gyro.sensitivity = cfg.gyro_sens
                backend.gyro.anti_deadzone = cfg.gyro_anti_deadzone
                backend.optical_mouse_active = cfg.optical_mouse
                backend.optical_mouse_sens = cfg.optical_mouse_sens
                backend.gl_map = cfg.gl_map
                backend.gr_map = cfg.gr_map
                backend.sr_turbo = cfg.sr_turbo
                if not cfg.optical_mouse:
                    backend.win_input.reset()
                backend._update_gamepad()
            backend._notify_turbo_event()

    def recalibrate(self) -> None:
        with self._lock:
            self._preview_viiper.reset_side("L")
            self._preview_viiper.reset_side("R")
            self._preview_xbox.reset_side("L")
            self._preview_xbox.reset_side("R")
            if self._backend is not None:
                self._backend.calibrator.reset_side("L")
                self._backend.calibrator.reset_side("R")
                if isinstance(self._backend, XboxBackend):
                    self._backend.gyro.bias_gx = 0.0
                    self._backend.gyro.bias_gy = 0.0
                    self._backend.gyro.bias_gz = 0.0
                    self._backend.gyro.reset()
        self.append_log("已重置左右摇杆归零中心与陀螺仪零偏，静止瞬间将自动重新锁定。")

    def test_rumble(self, kind: str = "stereo") -> None:
        if not self.config.enable_rumble:
            self.append_log("[震动测试] 请先开启 HD 震动反馈开关")
            return
        if kind == "left":
            s0 = encode_jc2(0.45 * 65535.0, 0.85 * 65535.0, hf_freq=JC2_HF_FREQ, lf_freq=0x108)
            s1 = encode_jc2(0.25 * 65535.0, 0.70 * 65535.0, hf_freq=JC2_HF_FREQ, lf_freq=0x102)
            s2 = encode_jc2(0.15 * 65535.0, 0.50 * 65535.0, hf_freq=JC2_HF_FREQ, lf_freq=JC2_LF_FREQ)
            get_sender("left").feed_subframes(s0, s1, s2, hold_s=0.35)
            self.append_log("已向左手柄发送 HD 震动脉冲")
        elif kind == "right":
            s0 = encode_jc2(0.85 * 65535.0, 0.40 * 65535.0, hf_freq=0x19B, lf_freq=JC2_LF_FREQ)
            s1 = encode_jc2(0.70 * 65535.0, 0.25 * 65535.0, hf_freq=0x18B, lf_freq=JC2_LF_FREQ)
            s2 = encode_jc2(0.50 * 65535.0, 0.15 * 65535.0, hf_freq=JC2_HF_FREQ, lf_freq=JC2_LF_FREQ)
            get_sender("right").feed_subframes(s0, s1, s2, hold_s=0.35)
            self.append_log("已向右手柄发送 HD 震动脉冲")
        elif kind == "click":
            n = neutral_jc2()
            hi = XboxHdRumbleSynthesizer.make_click_cue(1)[0][0]
            get_sender("left").feed_subframes(hi, n, n, hold_s=0.12)
            get_sender("right").feed_subframes(hi, n, n, hold_s=0.12)
            self.append_log("已发送双侧 LRA 清脆触觉点击")
        else:
            synth = XboxHdRumbleSynthesizer(mode="hd_stereo")
            subs = synth.synthesize(220, 190)
            for side_key, ble_key in (("L", "left"), ("R", "right")):
                s0, s1, s2 = subs[side_key]
                get_sender(ble_key).feed_subframes(s0, s1, s2, hold_s=0.45)
            self.append_log("已发送双侧立体声 HD 震动瞬态测试")

    def disconnect_ble(self) -> None:
        loop = self._ble_loop
        if loop is None or loop.is_closed():
            return
        self.append_log("正在断开已连接的蓝牙手柄...")
        fut = asyncio.run_coroutine_threadsafe(self._ble.disconnect_all(), loop)
        try:
            fut.result(timeout=3.0)
        except Exception:
            pass

    def cleanup_ghost_devices_async(self) -> None:
        def _work() -> None:
            self.append_log("正在清理 HIDMaestro 进程与残留虚拟 Joy-Con 节点...")
            with self._swap_lock:
                backend = self._backend
                was_jc1 = isinstance(backend, JoyCon1Backend)
                if was_jc1 and backend is not None:
                    with self._lock:
                        self._backend = None
                        self._backend_ready = False
                    try:
                        backend.close()
                    except Exception:
                        pass
                rem = cleanup_joycon1_devices()
                self.append_log(f"清理完成，当前系统残留 VID_057E&PID_2006/2007 节点数: {rem}")
                if was_jc1 and not self._stopped:
                    self.append_log("正在重新拉起 Joy-Con 1 虚拟设备...")
            if self._current_mode == "joycon1" and not self._stopped:
                self.switch_mode("joycon1", force=True)

        t = threading.Thread(target=_work, daemon=True, name="cleanup-devices")
        self._track_worker(t)
        t.start()

    def _handle_connect(self, side: str, client, loop: asyncio.AbstractEventLoop, addr: str) -> None:
        self.append_log(f"[{side}] BLE 已连接 ({addr})")
        with self._lock:
            self._sides[side].connected = True
            self._sides[side].connecting = False
            self._sides[side].address = addr
            backend = self._backend
        if backend is not None:
            backend.on_connect(side, client, loop, addr)

    def _handle_disconnect(self, side: str, addr: str) -> None:
        self.append_log(f"[{side}] BLE 已断开 ({addr})")
        with self._lock:
            self._sides[side] = SideTelemetry()
            backend = self._backend
        if backend is not None:
            backend.on_disconnect(side, addr)

    def _handle_frame(self, frame: ParsedSideFrame) -> None:
        side = frame.side
        with self._lock:
            backend = self._backend
        if backend is not None:
            backend.on_frame(frame)

        with self._lock:
            st = self._sides[side]
            st.connected = True
            st.connecting = False
            st.packets += 1
            st.buttons = int(frame.buttons)
            st.raw_x = int(frame.raw_x)
            st.raw_y = int(frame.raw_y)
            st.mouse_dx = int(frame.mouse_dx)
            st.mouse_dy = int(frame.mouse_dy)
            st.mouse_lift = int(frame.mouse_lift)
            if frame.battery_pct >= 0:
                st.battery_pct = int(frame.battery_pct)
                st.charging = bool(frame.charging)
            if frame.has_imu:
                st.imu_raw = frame.imu_raw

            if isinstance(backend, JoyCon1Backend):
                sx, sy = backend._sticks[side]
                st.cal_12bit = (sx, sy)
                st.out_x = max(-1.0, min(1.0, (sx - 2048) / 2047.0))
                st.out_y = max(-1.0, min(1.0, (sy - 2048) / 2047.0))
            elif isinstance(backend, XboxBackend):
                xb = backend.states[side]
                st.out_x = xb.stick_x
                st.out_y = xb.stick_y
                st.cal_12bit = (
                    max(0, min(4095, round(2048 + xb.stick_x * 2047))),
                    max(0, min(4095, round(2048 + xb.stick_y * 2047))),
                )
                # Keep persisted config aligned with hardware C / C+R chord toggles
                self.config.gyro_aim = backend.gyro.mode
                self.config.optical_mouse = backend.optical_mouse_active
            elif self._current_mode == "joycon1":
                sx, sy = self._preview_viiper.calibrate_12bit(side, frame.raw_x, frame.raw_y)
                st.cal_12bit = (sx, sy)
                st.out_x = max(-1.0, min(1.0, (sx - 2048) / 2047.0))
                st.out_y = max(-1.0, min(1.0, (sy - 2048) / 2047.0))
            else:
                ox, oy = self._preview_xbox.normalize(side, frame.raw_x, frame.raw_y)
                st.out_x = ox
                st.out_y = oy
                st.cal_12bit = (
                    max(0, min(4095, round(2048 + ox * 2047))),
                    max(0, min(4095, round(2048 + oy * 2047))),
                )

    def inject_test_frame(self, frame: ParsedSideFrame) -> None:
        """Feed a parsed side frame synchronously (for unit/UI smoke verification)."""
        side = frame.side
        with self._lock:
            if not self._sides[side].address:
                self._sides[side].address = f"SIMULATED-{side}"
        self._handle_frame(frame)

    def get_snapshot(self, include_logs: bool = True, since_log_seq: int = -1) -> BridgeSnapshot:
        with self._lock:
            for side in ("L", "R"):
                st = self._sides[side]
                if self.enable_ble:
                    st.connected = bool(self._ble.connected[side])
                    st.connecting = side in self._ble.connecting
                    if self._ble.addresses[side]:
                        st.address = self._ble.addresses[side]
                    st.hz = float(self._ble.hz[side])
                    st.conn_interval_ms = float(self._ble.conn_interval_ms[side])
                    if self._ble.battery_pct[side] >= 0:
                        st.battery_pct = int(self._ble.battery_pct[side])
                        st.charging = bool(self._ble.charging[side])
                    if self._ble.packet_count[side] > st.packets:
                        st.packets = int(self._ble.packet_count[side])

            live_gyro = self.config.gyro_aim
            live_bias = (0.0, 0.0, 0.0)
            live_mouse = self.config.optical_mouse
            if isinstance(self._backend, XboxBackend):
                live_gyro = self._backend.gyro.mode
                live_bias = (
                    self._backend.gyro.bias_gx,
                    self._backend.gyro.bias_gy,
                    self._backend.gyro.bias_gz,
                )
                live_mouse = self._backend.optical_mouse_active

            need_logs = include_logs and (since_log_seq != self._log_seq)
            return BridgeSnapshot(
                mode=self._current_mode,
                backend_ready=self._backend_ready,
                switching_mode=self._switching_mode,
                backend_error=self._backend_error,
                left=copy.copy(self._sides["L"]),
                right=copy.copy(self._sides["R"]),
                live_gyro_mode=live_gyro,
                live_gyro_bias=live_bias,
                live_optical_mouse=live_mouse,
                logs=list(self._logs) if need_logs else [],
                log_seq=self._log_seq,
            )

    def stop(self) -> None:
        self._stopped = True
        if self._ble_loop is not None and not self._ble_loop.is_closed():
            if self._ble_stop_event is not None:
                try:
                    self._ble_loop.call_soon_threadsafe(self._ble_stop_event.set)
                except Exception:
                    pass
        if self._ble_thread is not None and self._ble_thread.is_alive():
            self._ble_thread.join(timeout=3.0)

        with self._swap_lock:
            with self._lock:
                backend = self._backend
                self._backend = None
                self._backend_ready = False
            if backend is not None:
                try:
                    backend.close()
                except Exception:
                    pass
            stop_all_senders()
        if self.save_changes:
            try:
                self._persist_config_snapshot(self.config)
            except Exception:
                pass
