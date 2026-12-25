"""Async BLE manager for Switch 2 Joy-Con 2 and NYXI Hyperion 3 Ultra controllers."""

from __future__ import annotations

import asyncio
import struct
import sys
import time
from typing import Callable, Optional

from bleak import BleakClient, BleakScanner

from .jc2_packets import (
    CMD_RESP_1_UUID,
    CMD_WRITE_UUID,
    INIT_CHAR_UUID,
    NINTENDO_BLE_MFG_ID,
    NINTENDO_VID,
    OTHER_NOTIFY_1_UUID,
    OTHER_NOTIFY_2_UUID,
    PID_JOYCON2_L,
    PID_JOYCON2_R,
    RATE_DESC_UUID,
    REPORT_05_UUID,
    SIDE_UUIDS,
    Ns2Bit,
    ParsedSideFrame,
    QuatMotionDecoder,
    _decode_power_byte,
    build_official_cmd14_init_commands,
    clamp16,
    parse_report_05,
    parse_report_07_left,
    parse_report_08_right,
    unpack_stick_12bit,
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
    "NyxiBleManager",
]


class NyxiBleManager:
    """Manages BLE discovery, Switch 2 initialization, and live notification parsing for L & R."""

    def __init__(
        self,
        on_frame: Callable[[ParsedSideFrame], None],
        on_connect: Optional[Callable[[str, BleakClient, asyncio.AbstractEventLoop, str], None]] = None,
        on_disconnect: Optional[Callable[[str, str], None]] = None,
        debug: bool = False,
        on_log: Optional[Callable[[str], None]] = None,
        sync_ble_rate: bool = True,
    ) -> None:
        self.on_frame = on_frame
        self.on_connect = on_connect
        self.on_disconnect = on_disconnect
        self.debug = debug
        self.on_log = on_log
        self.sync_ble_rate = bool(sync_ble_rate)

        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self.clients: dict[str, Optional[BleakClient]] = {"L": None, "R": None}
        self.connected: dict[str, bool] = {"L": False, "R": False}
        self.connecting: set[str] = set()
        self.addresses: dict[str, str] = {"L": "", "R": ""}
        self._cooldown_until: dict[str, float] = {"L": 0.0, "R": 0.0}
        self._ble_param_reqs: dict[str, object] = {"L": None, "R": None}
        self._ble_param_acquired_at: dict[str, float] = {"L": 0.0, "R": 0.0}
        self._ble_cp_tokens: dict[str, object] = {"L": None, "R": None}
        self._ble_cp_devs: dict[str, object] = {"L": None, "R": None}
        self._ble_cp_events: dict[str, Optional[asyncio.Event]] = {"L": None, "R": None}
        self._ble_bouncing: set[str] = set()
        self._low_hz_streak: dict[str, int] = {"L": 0, "R": 0}
        self._last_bounce_at: dict[str, float] = {"L": 0.0, "R": 0.0}
        self._last_pkt_ts: dict[str, float] = {"L": 0.0, "R": 0.0}
        self._asym_streak: int = 0
        self._last_asym_bounce_at: float = 0.0
        self._cmd_waiters: dict[str, dict[str, object]] = {
            "L": {"cmd_id": None, "sub_id": None, "fut": None},
            "R": {"cmd_id": None, "sub_id": None, "fut": None},
        }
        self._resp1_seen: dict[str, bool] = {"L": False, "R": False}
        self._imu_alive: dict[str, bool] = {"L": False, "R": False}
        self._imu_retry_count: dict[str, int] = {"L": 0, "R": 0}
        self._imu_last_retry_at: dict[str, float] = {"L": 0.0, "R": 0.0}
        self._native_interval_units: dict[str, int] = {"L": 0, "R": 0}
        self._interval_units: dict[str, int] = {"L": 0, "R": 0}
        self.conn_interval_ms: dict[str, float] = {"L": 0.0, "R": 0.0}
        self.motion_decoders: dict[str, QuatMotionDecoder] = {
            "L": QuatMotionDecoder(),
            "R": QuatMotionDecoder(),
        }
        self.packet_count: dict[str, int] = {"L": 0, "R": 0}
        self._hz_time: dict[str, float] = {"L": time.monotonic(), "R": time.monotonic()}
        self._hz_count: dict[str, int] = {"L": 0, "R": 0}
        self.hz: dict[str, float] = {"L": 0.0, "R": 0.0}
        self.battery_pct: dict[str, int] = {"L": -1, "R": -1}
        self.charging: dict[str, bool] = {"L": False, "R": False}
        self._official_battery_pct: dict[str, int] = {"L": -1, "R": -1}
        self._official_charging: dict[str, bool] = {"L": False, "R": False}
        self._official_battery_ts: dict[str, float] = {"L": 0.0, "R": 0.0}
        self.report_mode: dict[str, str] = {"L": "", "R": ""}
        self._last_mouse_abs: dict[str, Optional[tuple[int, int]]] = {"L": None, "R": None}
        self._scan_state_changed: Optional[asyncio.Event] = None

    def _log(self, msg: str) -> None:
        print(msg)
        if self.on_log is not None:
            try:
                self.on_log(msg)
            except Exception:
                pass

    def _detach_cp_changed_listener(self, side: str) -> None:
        dev = self._ble_cp_devs.get(side)
        token = self._ble_cp_tokens.get(side)
        self._ble_cp_devs[side] = None
        self._ble_cp_tokens[side] = None
        self._ble_cp_events[side] = None
        if dev is not None and token is not None and hasattr(dev, "remove_connection_parameters_changed"):
            try:
                dev.remove_connection_parameters_changed(token)
            except Exception:
                pass

    def _attach_cp_changed_listener(self, dev, side: str) -> None:
        if dev is None or not hasattr(dev, "add_connection_parameters_changed"):
            return
        if self._ble_cp_devs.get(side) is dev and self._ble_cp_tokens.get(side) is not None:
            return
        self._detach_cp_changed_listener(side)

        def _on_cp_changed(sender, _args, st_side=side) -> None:
            try:
                cp = sender.get_connection_parameters()
                units = int(cp.connection_interval)
                self._interval_units[st_side] = units
                self.conn_interval_ms[st_side] = units * 1.25
                ev = self._ble_cp_events.get(st_side)
                if ev is not None and self.loop is not None and not self.loop.is_closed():
                    self.loop.call_soon_threadsafe(ev.set)
            except Exception:
                pass

        try:
            token = dev.add_connection_parameters_changed(_on_cp_changed)
            self._ble_cp_devs[side] = dev
            self._ble_cp_tokens[side] = token
        except Exception:
            pass

    def _release_ble_param_req(self, side: str, reset_interval: bool = True) -> None:
        req = self._ble_param_reqs.get(side)
        self._ble_param_reqs[side] = None
        self._ble_param_acquired_at[side] = 0.0
        if reset_interval:
            self._detach_cp_changed_listener(side)
            self._native_interval_units[side] = 0
            self._interval_units[side] = 0
            self.conn_interval_ms[side] = 0.0
            self._low_hz_streak[side] = 0
            self._last_bounce_at[side] = 0.0
        if req is not None:
            try:
                req.close()
            except Exception:
                pass

    @staticmethod
    def _get_winrt_dev(client: Optional[BleakClient]):
        if client is None or not getattr(client, "is_connected", False):
            return None
        backend = getattr(client, "_backend", None)
        dev = getattr(backend, "_requester", None)
        if dev is None or not hasattr(dev, "get_connection_parameters"):
            return None
        return dev

    async def _apply_throughput_lock(
        self,
        client: BleakClient,
        side: str,
        wait_settle: float = 0.8,
    ) -> int:
        import winrt.windows.devices.bluetooth as wd_bt

        dev = self._get_winrt_dev(client)
        if dev is None or not hasattr(dev, "request_preferred_connection_parameters"):
            return self._interval_units[side]
        self._attach_cp_changed_listener(dev, side)
        prev = self._ble_param_reqs.get(side)
        param_req = dev.request_preferred_connection_parameters(
            wd_bt.BluetoothLEPreferredConnectionParameters.throughput_optimized
        )
        self._ble_param_reqs[side] = param_req
        self._ble_param_acquired_at[side] = time.monotonic()
        if prev is not None and prev is not param_req:
            try:
                prev.close()
            except Exception:
                pass

        if wait_settle > 0:
            await asyncio.sleep(wait_settle)
        if self.clients.get(side) is not client or not getattr(client, "is_connected", False):
            return self._interval_units[side]
        cp = dev.get_connection_parameters()
        units = int(cp.connection_interval)
        self._interval_units[side] = units
        self.conn_interval_ms[side] = units * 1.25
        return units

    async def _bounce_throughput_locks_joint(
        self,
        sides: list[str],
        reason: str = "proactive",
        release_wait: float = 0.6,
        acquire_wait: float = 0.8,
    ) -> bool:
        try:
            import winrt.windows.devices.bluetooth as wd_bt
        except ImportError:
            return False
        if not hasattr(wd_bt, "BluetoothLEPreferredConnectionParameters"):
            return False

        targets: list[tuple[str, BleakClient, object, object]] = []
        for s in sides:
            if s in self._ble_bouncing:
                continue
            client = self.clients.get(s)
            if client is None or not getattr(client, "is_connected", False):
                continue
            old_req = self._ble_param_reqs.get(s)
            if old_req is None:
                continue
            dev = self._get_winrt_dev(client)
            if dev is None or not hasattr(dev, "request_preferred_connection_parameters"):
                continue
            targets.append((s, client, old_req, dev))

        if not targets:
            return False

        active_sides = [s for s, _, _, _ in targets]
        for s in active_sides:
            self._ble_bouncing.add(s)

        try:
            events: dict[str, asyncio.Event] = {}
            for s, _client, old_req, dev in targets:
                self._attach_cp_changed_listener(dev, s)
                ev = asyncio.Event()
                self._ble_cp_events[s] = ev
                events[s] = ev
                self._ble_param_reqs[s] = None
                try:
                    old_req.close()
                except Exception:
                    pass

            if release_wait > 0:
                deadline = time.monotonic() + release_wait
                while time.monotonic() < deadline:
                    all_released = True
                    for s, _client, _old_req, dev in targets:
                        if self._ble_cp_tokens.get(s) is not None:
                            if not events[s].is_set():
                                all_released = False
                        else:
                            try:
                                if int(dev.get_connection_parameters().connection_interval) == 12:
                                    all_released = False
                            except Exception:
                                pass
                    if all_released:
                        break
                    await asyncio.sleep(0.05)

            reacquired: list[tuple[str, BleakClient, object]] = []
            now = time.monotonic()
            for s, client, _old_req, dev in targets:
                if self.clients.get(s) is not client or not getattr(client, "is_connected", False):
                    continue
                events[s].clear()
                new_req = dev.request_preferred_connection_parameters(
                    wd_bt.BluetoothLEPreferredConnectionParameters.throughput_optimized
                )
                self._ble_param_reqs[s] = new_req
                self._ble_param_acquired_at[s] = now
                self._last_bounce_at[s] = now
                reacquired.append((s, client, dev))

            if acquire_wait > 0 and reacquired:
                deadline = time.monotonic() + acquire_wait
                while time.monotonic() < deadline:
                    all_fast = True
                    for s, client, dev in reacquired:
                        if self.clients.get(s) is not client or not getattr(client, "is_connected", False):
                            continue
                        try:
                            if int(dev.get_connection_parameters().connection_interval) > 12:
                                all_fast = False
                        except Exception:
                            pass
                    if all_fast:
                        break
                    await asyncio.sleep(0.05)

            for s, client, dev in reacquired:
                if self.clients.get(s) is client and getattr(client, "is_connected", False):
                    cp = dev.get_connection_parameters()
                    units = int(cp.connection_interval)
                    self._interval_units[s] = units
                    self.conn_interval_ms[s] = units * 1.25
                    if self.debug:
                        self._log(
                            f"[{s}] 已刷新高吞吐连接参数 ({reason}): {self.conn_interval_ms[s]:.2f}ms"
                        )
            return bool(reacquired)
        except Exception as exc:
            if self.debug:
                self._log(f"[BLE] _bounce_throughput_locks_joint error ({reason}, {active_sides}): {exc}")
            return False
        finally:
            for s in active_sides:
                self._ble_cp_events[s] = None
                self._ble_bouncing.discard(s)

    async def _bounce_throughput_lock(
        self,
        side: str,
        reason: str = "proactive",
        release_wait: float = 0.6,
        acquire_wait: float = 0.8,
    ) -> bool:
        return await self._bounce_throughput_locks_joint(
            [side],
            reason=reason,
            release_wait=release_wait,
            acquire_wait=acquire_wait,
        )

    async def _send_cmd14_ack(
        self,
        client: BleakClient,
        side: str,
        cmd_pkt: bytes,
        first_timeout: float = 0.6,
        retry_timeout: float = 0.9,
        max_reject_retries: int = 2,
    ) -> str:
        if self.clients.get(side) is not None and self.clients.get(side) is not client:
            return "aborted"
        if not getattr(client, "is_connected", False):
            return "disconnected"
        loop = asyncio.get_running_loop()
        waiter = self._cmd_waiters[side]
        cmd_id = cmd_pkt[0]
        sub_id = cmd_pkt[3] if len(cmd_pkt) >= 4 else None
        status = "timeout"

        for attempt in range(max_reject_retries + 1):
            fut = loop.create_future()
            waiter["cmd_id"] = cmd_id
            waiter["sub_id"] = sub_id
            waiter["fut"] = fut
            try:
                await client.write_gatt_char(CMD_WRITE_UUID, cmd_pkt, response=False)
            except Exception as exc:
                if self.debug:
                    self._log(f"[{side}] cmd14 write warning: {exc}")
                status = "error"
                break
            timeout = retry_timeout if (attempt > 0 or self._resp1_seen[side]) else first_timeout
            try:
                status, _resp = await asyncio.wait_for(fut, timeout=timeout)
            except asyncio.TimeoutError:
                status = "timeout"
                break
            finally:
                waiter["cmd_id"] = None
                waiter["sub_id"] = None
                waiter["fut"] = None
            if status == "ack":
                return "ack"
            if status == "reject" and attempt < max_reject_retries:
                if self.debug:
                    self._log(
                        f"[{side}] cmd14 0x{cmd_id:02X}/0x{(sub_id or 0):02X} rejected, retry {attempt + 1}..."
                    )
                await asyncio.sleep(0.15)
                continue
            break

        waiter["cmd_id"] = None
        waiter["sub_id"] = None
        waiter["fut"] = None
        return status

    async def _ensure_official_imu_enabled(
        self,
        client: BleakClient,
        side: str,
        reason: str = "watchdog",
    ) -> bool:
        if self.clients.get(side) is not client or not getattr(client, "is_connected", False):
            return False
        if self.report_mode.get(side) != "0x05":
            return False
        if not self._has_char(client, CMD_WRITE_UUID):
            return False
        self._log(f"[{side}] 检测到官方 Joy-Con 2 体感 IMU 未激活，正在重新下发 0x0C (0x37) 使能指令...")
        init_cmd = bytes([0x0C, 0x91, 0x01, 0x02, 0x00, 0x04, 0x00, 0x00, 0x37, 0x00, 0x00, 0x00])
        en_cmd = bytes([0x0C, 0x91, 0x01, 0x04, 0x00, 0x04, 0x00, 0x00, 0x37, 0x00, 0x00, 0x00])
        r1 = await self._send_cmd14_ack(
            client, side, init_cmd, first_timeout=0.9, retry_timeout=1.0, max_reject_retries=2
        )
        await asyncio.sleep(0.08)
        r2 = await self._send_cmd14_ack(
            client, side, en_cmd, first_timeout=0.9, retry_timeout=1.0, max_reject_retries=2
        )
        ok = (r1 == "ack" and r2 == "ack")
        if self.debug:
            self._log(f"[{side}] _ensure_official_imu_enabled ({reason}): init={r1} enable={r2}")
        return ok

    async def _sample_official_power_info(
        self,
        client: BleakClient,
        side: str,
        timeout: float = 0.5,
    ) -> bool:
        if self.clients.get(side) is not client or not getattr(client, "is_connected", False):
            return False
        if self.report_mode.get(side) != "0x05":
            return False
        report_uuid = SIDE_UUIDS[side]["report"]
        if not self._has_char(client, report_uuid):
            return False

        self._official_battery_ts[side] = time.monotonic()
        got_ev = asyncio.Event()
        loop = asyncio.get_running_loop()

        def _on_pwr(_s, d) -> None:
            if got_ev.is_set() or len(d) < 2:
                return
            pct, chg = _decode_power_byte(d[1])
            self._official_battery_pct[side] = pct
            self._official_charging[side] = chg
            self._official_battery_ts[side] = time.monotonic()
            self.battery_pct[side] = pct
            self.charging[side] = chg
            if loop.is_closed():
                return
            try:
                if asyncio.get_running_loop() is loop:
                    got_ev.set()
                    return
            except RuntimeError:
                pass
            loop.call_soon_threadsafe(got_ev.set)

        subscribed = False
        try:
            await client.start_notify(report_uuid, _on_pwr)
            subscribed = True
            await asyncio.wait_for(got_ev.wait(), timeout=timeout)
            return True
        except Exception:
            return got_ev.is_set()
        finally:
            if subscribed:
                try:
                    await client.stop_notify(report_uuid)
                except Exception:
                    pass

    async def reconcile_ble_rates(self, wait_settle: float = 0.8) -> None:
        if sys.platform != "win32":
            return
        try:
            try:
                import winrt.windows.devices.bluetooth as wd_bt
            except ImportError:
                return
            if not hasattr(wd_bt, "BluetoothLEPreferredConnectionParameters"):
                return

            if self.sync_ble_rate:
                if not (self.connected.get("L") and self.connected.get("R")):
                    return
                ul = self._interval_units["L"]
                ur = self._interval_units["R"]
                if ul <= 0 or ur <= 0 or ul == ur:
                    return
                target_units = max(ul, ur, 12)
                changed = False
                for side in ("L", "R"):
                    client = self.clients.get(side)
                    if client is None or not getattr(client, "is_connected", False):
                        continue
                    if self._interval_units[side] < target_units and target_units >= 12:
                        await self._apply_throughput_lock(client, side, wait_settle=wait_settle)
                        changed = True
                if changed:
                    self._log(
                        f"[BLE] 左右回报率已同步锁定: L={self.conn_interval_ms['L']:.2f}ms / "
                        f"R={self.conn_interval_ms['R']:.2f}ms (双边一致)"
                    )
            else:
                for side in ("L", "R"):
                    client = self.clients.get(side)
                    dev = self._get_winrt_dev(client)
                    if dev is None:
                        continue
                    native_u = self._native_interval_units[side]
                    if 0 < native_u <= 12 and self._ble_param_reqs.get(side) is not None:
                        self._release_ble_param_req(side, reset_interval=False)
                        if wait_settle > 0:
                            await asyncio.sleep(wait_settle)
                        if self.clients.get(side) is client and getattr(client, "is_connected", False):
                            cp = dev.get_connection_parameters()
                            units = int(cp.connection_interval)
                            self._interval_units[side] = units
                            self.conn_interval_ms[side] = units * 1.25
                            self._log(
                                f"[{side}] 已解除同步锁定，恢复原生连接间隔: {self.conn_interval_ms[side]:.2f}ms"
                            )
        except Exception as exc:
            if self.debug:
                self._log(f"[BLE] reconcile_ble_rates error: {exc}")

    def set_sync_ble_rate(self, enabled: bool) -> None:
        self.sync_ble_rate = bool(enabled)
        if self.loop is not None and not self.loop.is_closed():
            try:
                self.loop.call_soon_threadsafe(lambda: asyncio.create_task(self.reconcile_ble_rates()))
            except Exception:
                pass

    async def _optimize_win_ble(
        self,
        client: BleakClient,
        side: str,
        initial_delay: float = 0.8,
    ) -> None:
        if sys.platform != "win32":
            return
        try:
            if initial_delay > 0:
                await asyncio.sleep(initial_delay)
            if self.clients.get(side) is not client or not getattr(client, "is_connected", False):
                return
            try:
                import winrt.windows.devices.bluetooth as wd_bt
            except ImportError:
                return
            if not hasattr(wd_bt, "BluetoothLEPreferredConnectionParameters"):
                return
            dev = self._get_winrt_dev(client)
            if dev is None:
                return

            cp = dev.get_connection_parameters()
            interval_units = int(cp.connection_interval)
            self._native_interval_units[side] = interval_units
            self._interval_units[side] = interval_units
            self.conn_interval_ms[side] = interval_units * 1.25

            if interval_units <= 12:
                self._log(
                    f"[{side}] BLE 连接间隔: {self.conn_interval_ms[side]:.2f}ms (原生高速，保持不变)"
                )
            else:
                new_units = await self._apply_throughput_lock(
                    client,
                    side,
                    wait_settle=1.0 if initial_delay > 0 else 0.0,
                )
                self._log(
                    f"[{side}] BLE 连接间隔已优化: {interval_units * 1.25:.2f}ms -> "
                    f"{new_units * 1.25:.2f}ms (已锁定高吞吐模式)"
                )

            await self.reconcile_ble_rates(wait_settle=0.6 if initial_delay > 0 else 0.0)
            if (
                initial_delay > 0
                and self.sync_ble_rate
                and self._ble_param_reqs.get("L") is not None
                and self._ble_param_reqs.get("R") is not None
                and abs(self._ble_param_acquired_at["L"] - self._ble_param_acquired_at["R"]) > 3.0
            ):
                await self._bounce_throughput_locks_joint(["L", "R"], reason="dual_align")
            if initial_delay > 0 and self.report_mode.get(side) == "0x05":
                await self._sample_official_power_info(client, side, timeout=0.6)
                if not self._imu_alive[side]:
                    self._imu_retry_count[side] += 1
                    self._imu_last_retry_at[side] = time.monotonic()
                    await self._ensure_official_imu_enabled(client, side, reason="post_connect")
        except Exception as exc:
            if self.debug:
                self._log(f"[{side}] WinBLE interval optimize skipped: {exc}")

    async def _start_notify_resilient(self, client: BleakClient, uuid: str, handler, attempts: int = 4) -> None:
        last_exc = None
        for i in range(1, attempts + 1):
            try:
                await client.start_notify(uuid, handler)
                return
            except Exception as exc:
                last_exc = exc
                if i < attempts:
                    await asyncio.sleep(0.15 * i)
        if last_exc is not None:
            raise last_exc

    @staticmethod
    def _has_char(client: BleakClient, uuid: str) -> bool:
        target = uuid.lower()
        for svc in getattr(client, "services", None) or ():
            for ch in getattr(svc, "characteristics", None) or ():
                if str(getattr(ch, "uuid", "")).lower() == target:
                    return True
        return False

    def _dispatch_packet(self, side: str, data: bytearray, is_report_05: bool = False) -> None:
        raw = bytes(data)
        if is_report_05:
            frame = parse_report_05(raw, side, prev_mouse=self._last_mouse_abs[side])
            if len(raw) >= 24:
                mx, my, rough, dist = struct.unpack_from("<4H", raw, 16)
                if 0 < dist < 1000 and rough < 4000:
                    self._last_mouse_abs[side] = (mx, my)
                else:
                    self._last_mouse_abs[side] = None
        elif side == "L":
            frame = parse_report_07_left(raw, self.motion_decoders["L"])
        else:
            frame = parse_report_08_right(raw, self.motion_decoders["R"])

        if frame is None:
            return

        if is_report_05 and self._official_battery_pct[side] >= 0:
            frame.battery_pct = self._official_battery_pct[side]
            frame.charging = bool(frame.charging or self._official_charging[side])

        if frame.battery_pct >= 0:
            self.battery_pct[side] = frame.battery_pct
            self.charging[side] = frame.charging

        if frame.has_imu:
            self._imu_alive[side] = True

        self.packet_count[side] += 1
        now = time.monotonic()
        self._last_pkt_ts[side] = now
        dt = now - self._hz_time[side]
        if dt >= 1.0:
            self.hz[side] = (self.packet_count[side] - self._hz_count[side]) / dt
            self._hz_time[side] = now
            self._hz_count[side] = self.packet_count[side]

        self.on_frame(frame)

    async def _connect_side(self, side: str, device) -> None:
        if side in self.connecting or self.connected[side]:
            return
        self.connecting.add(side)
        uuids = SIDE_UUIDS[side]
        addr = device.address
        self._log(f"[{side}] 正在连接 {addr} ...")

        client: Optional[BleakClient] = None
        established = False
        report05_seen = False
        use_report_05 = False
        subscribed_r05 = False
        subscribed_resp1 = False
        step = "connect"
        try:
            def on_disc(_client):
                nonlocal established
                if not established:
                    return
                if self.clients[side] is not None and self.clients[side] is not _client:
                    return
                established = False
                self.connected[side] = False
                self.clients[side] = None
                self.addresses[side] = ""
                self.report_mode[side] = ""
                self._last_mouse_abs[side] = None
                self.hz[side] = 0.0
                self._last_pkt_ts[side] = 0.0
                self._low_hz_streak[side] = 0
                self._official_battery_pct[side] = -1
                self._official_charging[side] = False
                self._official_battery_ts[side] = 0.0
                self._resp1_seen[side] = False
                self._imu_alive[side] = False
                self._imu_retry_count[side] = 0
                self._imu_last_retry_at[side] = 0.0
                self._cmd_waiters[side]["cmd_id"] = None
                self._cmd_waiters[side]["sub_id"] = None
                self._cmd_waiters[side]["fut"] = None
                self._asym_streak = 0
                self.battery_pct[side] = -1
                self.charging[side] = False
                self._cooldown_until[side] = time.monotonic() + 1.5
                self._release_ble_param_req(side)
                self.motion_decoders[side].reset()
                self._log(f"[{side}] 已断开连接 ({addr})，等待重新唤醒...")
                if self.on_disconnect is not None:
                    self.on_disconnect(side, addr)
                if self._scan_state_changed is not None and self.loop is not None and not self.loop.is_closed():
                    self.loop.call_soon_threadsafe(self._scan_state_changed.set)

            last_exc = None
            for attempt in range(1, 3):
                client = BleakClient(device, disconnected_callback=on_disc, timeout=15.0)
                try:
                    await client.connect()
                    if client.is_connected:
                        break
                except Exception as exc:
                    last_exc = exc
                try:
                    await client.disconnect()
                except Exception:
                    pass
                client = None
                if attempt < 2:
                    await asyncio.sleep(0.5)

            if client is None or not client.is_connected:
                raise RuntimeError(f"连接超时: {last_exc}")

            await asyncio.sleep(0.25)
            if not client.is_connected:
                raise RuntimeError("连接后 GATT 准备期间已断开")

            def ignore_cb(_s, _d):
                pass

            # Stage A: Official Switch 2 Joy-Con 2 (Report 0x05 on 0x000A + commands on 0x0014)
            step = "stage_a_resp"
            loop = asyncio.get_running_loop()
            self._resp1_seen[side] = False
            waiter = self._cmd_waiters[side]
            waiter["cmd_id"] = None
            waiter["sub_id"] = None
            waiter["fut"] = None

            def _resolve_cmd(kind: str, payload: bytes) -> None:
                fut = waiter.get("fut")
                if fut is not None and not fut.done():
                    fut.set_result((kind, payload))

            def on_resp1(_s, d, st_side=side) -> None:
                fut = waiter.get("fut")
                exp_cmd = waiter.get("cmd_id")
                exp_sub = waiter.get("sub_id")
                if fut is None or fut.done() or exp_cmd is None or len(d) < 2:
                    return
                raw = bytes(d)
                kind = None
                if raw[0] == exp_cmd and raw[1] == 0x01 and (exp_sub is None or len(raw) < 4 or raw[3] == exp_sub):
                    self._resp1_seen[st_side] = True
                    kind = "ack"
                elif len(raw) >= 4 and raw[0:4] == b"\x00\x00\x00\x00":
                    self._resp1_seen[st_side] = True
                    kind = "reject"
                if kind is None or loop.is_closed():
                    return
                try:
                    if asyncio.get_running_loop() is loop:
                        _resolve_cmd(kind, raw)
                        return
                except RuntimeError:
                    pass
                loop.call_soon_threadsafe(_resolve_cmd, kind, raw)

            if self._has_char(client, CMD_RESP_1_UUID):
                try:
                    await self._start_notify_resilient(client, CMD_RESP_1_UUID, on_resp1)
                    subscribed_resp1 = True
                except Exception as e:
                    if self.debug:
                        self._log(f"[{side}] cmd resp notify warning: {e}")

            if self._has_char(client, REPORT_05_UUID):
                step = "stage_a_notify_05"
                def on_r05(_s, d, st_side=side):
                    nonlocal report05_seen
                    report05_seen = True
                    if established and use_report_05:
                        self._dispatch_packet(st_side, d, is_report_05=True)

                await self._start_notify_resilient(client, REPORT_05_UUID, on_r05)
                subscribed_r05 = True

                step = "stage_a_cmds_14"
                if self._has_char(client, CMD_WRITE_UUID):
                    for idx, cmd_pkt in enumerate(build_official_cmd14_init_commands()):
                        if not client.is_connected:
                            raise RuntimeError("Stage A 发送初始化命令时已断开")
                        ft = 0.55 if idx == 0 else (0.9 if self._resp1_seen[side] else 0.20)
                        await self._send_cmd14_ack(
                            client,
                            side,
                            cmd_pkt,
                            first_timeout=ft,
                            retry_timeout=0.9,
                            max_reject_retries=2,
                        )

                step = "stage_a_wait_05"
                wait_end = time.monotonic() + 0.75
                while client.is_connected and not report05_seen and time.monotonic() < wait_end:
                    await asyncio.sleep(0.05)

                if not client.is_connected:
                    raise RuntimeError("Stage A 等待 Report 0x05 期间已断开")

            # Stage B: Fallback to NYXI / Report 0x07·0x08 (0x000E + 0x0016)
            if not report05_seen:
                if subscribed_r05:
                    try:
                        await client.stop_notify(REPORT_05_UUID)
                    except Exception:
                        pass
                    subscribed_r05 = False

                self._log(f"[{side}] 未收到 Report 0x05，回退至 NYXI / Report 0x07·0x08 协议...")

                # 1. Write Switch 2 init byte (0x0005 = 01 00), non-fatal
                step = "init_0005"
                try:
                    await client.write_gatt_char(INIT_CHAR_UUID, b"\x01\x00", response=True)
                except Exception as e:
                    if self.debug:
                        self._log(f"[{side}] init char write warning: {e}")

                # 2. Subscribe command responses (ignore 0xEA keepalive)
                step = "notify_resp"
                if not subscribed_resp1:
                    await self._start_notify_resilient(client, CMD_RESP_1_UUID, ignore_cb)
                    subscribed_resp1 = True
                for opt_uuid in (uuids["resp2"], OTHER_NOTIFY_1_UUID, OTHER_NOTIFY_2_UUID):
                    try:
                        await client.start_notify(opt_uuid, ignore_cb)
                    except Exception:
                        pass

                # 3. Official Switch 2 init sequence over handle 0x0016 (vib+cmd)
                step = "init_cmds"
                async def send_cmd_16(cmd_id: int, sub_id: int, payload: bytes = b""):
                    if not client.is_connected:
                        raise RuntimeError("Stage B 发送初始化命令时已断开")
                    hdr = bytes([cmd_id, 0x91, 0x01, sub_id, 0x00, len(payload), 0x00, 0x00])
                    buf = b"\x00" * 17 + hdr + payload
                    await client.write_gatt_char(uuids["vib_cmd"], buf, response=False)
                    await asyncio.sleep(0.06)

                await send_cmd_16(0x07, 0x01)
                await send_cmd_16(0x10, 0x01)
                await send_cmd_16(0x16, 0x01)
                await send_cmd_16(0x0A, 0x02, bytes([0x03, 0, 0, 0]))
                await send_cmd_16(0x09, 0x07, bytes([0x01, 0, 0, 0, 0, 0, 0, 0]))
                await send_cmd_16(0x0C, 0x02, bytes([0x37, 0, 0, 0]))
                await send_cmd_16(0x11, 0x03)
                await send_cmd_16(0x11, 0x01)
                await send_cmd_16(0x0C, 0x04, bytes([0x37, 0, 0, 0]))

                # 4. Write report rate descriptor (0x0010 = 85 00), non-fatal
                step = "rate_desc"
                for svc in getattr(client, "services", None) or ():
                    for ch in getattr(svc, "characteristics", None) or ():
                        if str(getattr(ch, "uuid", "")).lower() == uuids["report"].lower():
                            for desc in getattr(ch, "descriptors", None) or ():
                                if str(getattr(desc, "uuid", "")).lower() == RATE_DESC_UUID.lower():
                                    try:
                                        await client.write_gatt_descriptor(desc.handle, b"\x85\x00")
                                    except Exception as e:
                                        if self.debug:
                                            self._log(f"[{side}] rate desc warning: {e}")

                # 5. Subscribe to side-specific report (0x07 for L / 0x08 for R) before publishing active state
                step = "notify_report"
                def on_r0708(_s, d, st_side=side):
                    if established and not use_report_05:
                        self._dispatch_packet(st_side, d, is_report_05=False)

                await self._start_notify_resilient(client, uuids["report"], on_r0708)
                if not client.is_connected:
                    raise RuntimeError("握手期间连接已关闭")

            use_report_05 = report05_seen
            self.report_mode[side] = "0x05" if use_report_05 else ("0x07" if side == "L" else "0x08")
            self._last_mouse_abs[side] = None
            self._official_battery_pct[side] = -1
            self._official_charging[side] = False
            self._official_battery_ts[side] = 0.0
            self.battery_pct[side] = -1
            self.charging[side] = False
            self._last_pkt_ts[side] = 0.0
            self._low_hz_streak[side] = 0
            self._imu_alive[side] = False
            self._imu_retry_count[side] = 0
            self._imu_last_retry_at[side] = 0.0
            self.motion_decoders[side].reset()
            self.clients[side] = client
            self.connected[side] = True
            self.addresses[side] = addr
            self.packet_count[side] = 0
            self._hz_count[side] = 0
            self._hz_time[side] = time.monotonic()
            established = True

            if self.on_connect is not None and self.loop is not None:
                self.on_connect(side, client, self.loop, addr)
            if self._scan_state_changed is not None:
                self._scan_state_changed.set()
            mode_label = "官方 Joy-Con 2 · Report 0x05" if use_report_05 else "Report 0x07/0x08"
            self._log(f"[{side}] BLE 连接成功！模式：{mode_label} ({addr})")
            asyncio.create_task(self._optimize_win_ble(client, side))
        except Exception as e:
            established = False
            self._release_ble_param_req(side)
            self._log(f"[{side}] 连接失败 (步骤={step}): {e}")
            self._cooldown_until[side] = time.monotonic() + 2.0
            self.connected[side] = False
            self.clients[side] = None
            self.addresses[side] = ""
            self.report_mode[side] = ""
            self._last_mouse_abs[side] = None
            if client is not None:
                try:
                    await client.disconnect()
                except Exception:
                    pass
        finally:
            self.connecting.discard(side)

    async def _health_watchdog(self, stop_event: asyncio.Event) -> None:
        while not stop_event.is_set():
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=1.0)
                break
            except asyncio.TimeoutError:
                pass
            now = time.monotonic()
            for side in ("L", "R"):
                if not self.connected.get(side):
                    continue
                client = self.clients.get(side)
                if client is None or not getattr(client, "is_connected", False):
                    continue
                if self._last_pkt_ts[side] > 0.0 and (now - self._last_pkt_ts[side]) > 1.5:
                    self.hz[side] = 0.0
                if self.report_mode.get(side) == "0x05" and (now - self._official_battery_ts[side]) >= 90.0:
                    await self._sample_official_power_info(client, side, timeout=0.5)
                if (
                    self.report_mode.get(side) == "0x05"
                    and not self._imu_alive[side]
                    and self.packet_count[side] >= 5
                    and self._imu_retry_count[side] < 4
                    and (now - self._imu_last_retry_at[side]) >= 2.5
                ):
                    self._imu_retry_count[side] += 1
                    self._imu_last_retry_at[side] = now
                    await self._ensure_official_imu_enabled(client, side, reason="watchdog")

            if sys.platform != "win32":
                self._asym_streak = 0
                for side in ("L", "R"):
                    self._low_hz_streak[side] = 0
                continue

            locked_sides = [
                s
                for s in ("L", "R")
                if self.connected.get(s)
                and self.clients.get(s) is not None
                and getattr(self.clients.get(s), "is_connected", False)
                and self._ble_param_reqs.get(s) is not None
            ]
            for s in ("L", "R"):
                if s not in locked_sides:
                    self._low_hz_streak[s] = 0

            if not locked_sides:
                self._asym_streak = 0
                continue

            # 1. Proactive 75s joint refresh (keeps L & R synchronized on Intel AX201)
            if any(
                self._ble_param_acquired_at[s] > 0.0 and (now - self._ble_param_acquired_at[s]) >= 75.0
                for s in locked_sides
            ):
                await self._bounce_throughput_locks_joint(locked_sides, reason="proactive")
                for s in locked_sides:
                    self._low_hz_streak[s] = 0
                self._asym_streak = 0
                continue

            # 2. Reactive <30Hz drop auto-heal (joint refresh)
            triggered_drop_side: Optional[str] = None
            for s in locked_sides:
                if (
                    0.0 < self.conn_interval_ms[s] <= 20.0
                    and (now - self._ble_param_acquired_at[s]) >= 8.0
                    and self.hz[s] < 30.0
                ):
                    self._low_hz_streak[s] += 1
                    if self._low_hz_streak[s] >= 2 and (now - self._last_bounce_at[s]) >= 12.0:
                        triggered_drop_side = s
                else:
                    self._low_hz_streak[s] = 0

            if triggered_drop_side is not None:
                s = triggered_drop_side
                for side in locked_sides:
                    self._low_hz_streak[side] = 0
                self._asym_streak = 0
                self._log(
                    f"[{s}] 检测到蓝牙回报率异常跌落 ({self.hz[s]:.1f}Hz @ "
                    f"{self.conn_interval_ms[s]:.1f}ms)，自动联合刷新高吞吐连接参数..."
                )
                await self._bounce_throughput_locks_joint(locked_sides, reason="rate_drop")
                continue

            # 3. Severe L/R asymmetry auto-rebalance (joint refresh)
            if (
                len(locked_sides) == 2
                and self.sync_ble_rate
                and all(0.0 < self.conn_interval_ms[s] <= 20.0 for s in ("L", "R"))
                and min(now - self._ble_param_acquired_at[s] for s in ("L", "R")) >= 8.0
            ):
                hz_l = self.hz["L"]
                hz_r = self.hz["R"]
                lo, hi = min(hz_l, hz_r), max(hz_l, hz_r)
                if lo > 0.0 and lo < 95.0 and hi > 145.0 and (hi / lo) >= 2.0:
                    self._asym_streak += 1
                    if self._asym_streak >= 4 and (now - self._last_asym_bounce_at) >= 30.0:
                        self._asym_streak = 0
                        self._last_asym_bounce_at = now
                        self._log(
                            f"[BLE] 检测到左右回报率明显失衡 (L={hz_l:.0f}Hz / R={hz_r:.0f}Hz)，"
                            "执行双边联合高吞吐刷新..."
                        )
                        await self._bounce_throughput_locks_joint(["L", "R"], reason="asymmetry")
                else:
                    self._asym_streak = 0
            else:
                self._asym_streak = 0

    async def run(self, stop_event: asyncio.Event) -> None:
        self.loop = asyncio.get_running_loop()
        self._scan_state_changed = asyncio.Event()
        watchdog_task = asyncio.create_task(self._health_watchdog(stop_event))

        async def _wait_until_changed():
            self._scan_state_changed.clear()
            t_stop = asyncio.create_task(stop_event.wait())
            t_chg = asyncio.create_task(self._scan_state_changed.wait())
            _done, pending = await asyncio.wait(
                {t_stop, t_chg},
                return_when=asyncio.FIRST_COMPLETED,
            )
            for p in pending:
                p.cancel()

        try:
            while not stop_event.is_set():
                if self.connected["L"] and self.connected["R"]:
                    # Pause BLE scanning while both halves are active to free radio airtime
                    await _wait_until_changed()
                    continue

                pending_devs: dict[str, object] = {}
                found_ev = asyncio.Event()

                def on_adv(device, adv):
                    if stop_event.is_set():
                        return
                    mfg = adv.manufacturer_data or {}
                    data = mfg.get(NINTENDO_BLE_MFG_ID)
                    if not data or len(data) < 7:
                        return
                    vid = int.from_bytes(data[3:5], "little")
                    pid = int.from_bytes(data[5:7], "little")
                    if vid != NINTENDO_VID:
                        return
                    if pid == PID_JOYCON2_L:
                        side = "L"
                    elif pid == PID_JOYCON2_R:
                        side = "R"
                    else:
                        return
                    if self.connected[side] or side in self.connecting or side in pending_devs:
                        return
                    if time.monotonic() < self._cooldown_until[side]:
                        return
                    pending_devs[side] = device
                    found_ev.set()

                async with BleakScanner(detection_callback=on_adv):
                    while not stop_event.is_set() and not pending_devs:
                        if self.connected["L"] and self.connected["R"]:
                            break
                        t_stop = asyncio.create_task(stop_event.wait())
                        t_found = asyncio.create_task(found_ev.wait())
                        _done, pending_tasks = await asyncio.wait(
                            {t_stop, t_found},
                            timeout=0.5,
                            return_when=asyncio.FIRST_COMPLETED,
                        )
                        for p in pending_tasks:
                            p.cancel()

                    # Brief window to catch the peer half's advertisement before stopping scanner
                    if pending_devs and not stop_event.is_set():
                        other_missing = any(
                            not self.connected[s] and s not in pending_devs for s in ("L", "R")
                        )
                        if other_missing:
                            await asyncio.sleep(0.35)

                # Connect outside BleakScanner sequentially to avoid Windows GATT radio contention
                for side in ("L", "R"):
                    if stop_event.is_set():
                        break
                    dev = pending_devs.get(side)
                    if dev is not None and not self.connected[side]:
                        await self._connect_side(side, dev)
        finally:
            watchdog_task.cancel()
            try:
                await watchdog_task
            except asyncio.CancelledError:
                pass
            except Exception:
                pass
            await self.disconnect_all()

    async def disconnect_all(self) -> None:
        for side in ("L", "R"):
            self._release_ble_param_req(side)
            client = self.clients.get(side)
            if client and client.is_connected:
                try:
                    await asyncio.wait_for(client.disconnect(), timeout=2.0)
                except Exception:
                    pass
            self.clients[side] = None
            self.connected[side] = False
            self.report_mode[side] = ""
            self._last_mouse_abs[side] = None
            self._official_battery_pct[side] = -1
            self._official_charging[side] = False
            self._official_battery_ts[side] = 0.0
            self._resp1_seen[side] = False
            self._imu_alive[side] = False
            self._imu_retry_count[side] = 0
            self._imu_last_retry_at[side] = 0.0
            self._cmd_waiters[side]["cmd_id"] = None
            self._cmd_waiters[side]["sub_id"] = None
            self._cmd_waiters[side]["fut"] = None
            self.battery_pct[side] = -1
            self.charging[side] = False
            self._last_pkt_ts[side] = 0.0
            self._low_hz_streak[side] = 0
        self._asym_streak = 0
