"""
NYXI Hyperion 3 Ultra (Switch 2 BLE) -> PC Controller Bridge

Supports two output modes:
  - joycon1 (default): Bridges L & R into two virtual Switch 1 Joy-Con (L/R)
    via HIDMaestro (VID 057E / PID 2006 & 2007) with 170-byte real profiles,
    viiper stick calibration (2048 / 2047 / 900), 6-axis IMU (all 6 SDL sensors),
    and HD Rumble 2.
  - xbox: Merges L & R into a single virtual Xbox 360 controller via ViGEmBus.
"""

from __future__ import annotations

import argparse
import asyncio
import atexit
import ctypes
import sys
from pathlib import Path

from core.backend_joycon1 import JoyCon1Backend
from core.backend_xbox import EXTRA_BUTTON_CHOICES, GYRO_MODES, XboxBackend
from core.config_store import BridgeConfig, load_config
from core.env_config import env_str, load_dotenv
from core.jc2_protocol import NyxiBleManager

if sys.platform == "win32":
    try:
        if ctypes.windll.winmm.timeBeginPeriod(1) == 0:
            atexit.register(ctypes.windll.winmm.timeEndPeriod, 1)
    except Exception:
        pass


async def _status_loop(ble: NyxiBleManager, stop_event: asyncio.Event, debug: bool) -> None:
    while not stop_event.is_set():
        await asyncio.sleep(3.0)
        if debug:
            continue
        parts = []
        for side in ("L", "R"):
            if ble.connected[side]:
                pct = ble.battery_pct[side]
                bat_str = f"电量~{pct}%" if pct >= 0 else "电量--"
                chg = "⚡" if ble.charging[side] else ""
                parts.append(f"{side}: 已连接 ({ble.hz[side]:4.0f}Hz, {bat_str}{chg})")
            elif side in ble.connecting:
                parts.append(f"{side}: 连接中...")
            else:
                parts.append(f"{side}: 等待唤醒")
        print("状态 | " + "  |  ".join(parts))


async def run_bridge(args: argparse.Namespace) -> None:
    root = Path(__file__).resolve().parent
    if args.mode == "joycon1":
        backend = JoyCon1Backend(
            project_root=root,
            phys_travel=args.phys_travel,
            stick_deadband=args.stick_deadband,
            enable_rumble=not args.no_rumble,
            port=args.port,
            debug=args.debug,
            auto_start=True,
        )
        if not backend._started:
            print("[错误] HIDMaestro 虚拟 Joy-Con 1 启动失败，请确认以管理员权限运行。")
            backend.close()
            return
    else:
        backend = XboxBackend(
            nintendo_layout=args.nintendo_layout,
            deadzone=args.deadzone,
            enable_rumble=not args.no_rumble,
            debug=args.debug,
            phys_travel=args.phys_travel,
            response_curve=args.response_curve,
            xbox_rumble_mode=args.xbox_rumble_mode,
            gyro_aim=args.gyro_aim,
            gyro_target=args.gyro_target,
            gyro_sens=args.gyro_sens,
            gyro_anti_deadzone=args.gyro_anti_deadzone,
            optical_mouse=args.optical_mouse,
            optical_mouse_sens=args.optical_mouse_sens,
            gl_map=args.gl_map,
            gr_map=args.gr_map,
            sr_turbo=not args.no_sr_turbo,
        )

    ble = NyxiBleManager(
        on_frame=backend.on_frame,
        on_connect=backend.on_connect,
        on_disconnect=backend.on_disconnect,
        debug=args.debug,
        sync_ble_rate=not args.no_sync_ble_rate,
    )

    print("============================================================")
    if args.mode == "joycon1":
        print("  NYXI Hyperion 3 Ultra -> 虚拟 Joy-Con (L/R) [HIDMaestro]")
        print("  设备标识 : VID 057E / PID 2006 (L) & 2007 (R) (170B 真机描述符)")
        print(f"  摇杆标定 : viiper (center=2048, travel=2047, phys={args.phys_travel}, deadband={args.stick_deadband})")
        print(f"  特性支持 : 6轴 IMU (6个SDL传感器) + HD震动2 ({'开启' if not args.no_rumble else '关闭'})")
    else:
        layout_name = "任天堂文字布局 (A=A, B=B)" if args.nintendo_layout else "Xbox 物理布局 (下=A, 右=B, 左=X, 上=Y)"
        print("  NYXI Hyperion 3 Ultra -> 虚拟 Xbox 360 手柄 [ViGEmBus Pro]")
        print(f"  按键布局 : {layout_name}")
        print(f"  摇杆标定 : 2D径向死区={args.deadzone:.2f} | 物理行程={args.phys_travel} | 曲线={args.response_curve:.2f}")
        print(f"  震动引擎 : {args.xbox_rumble_mode} ({'3子帧HD合成' if not args.no_rumble else '关闭'})")
        print(f"  体感瞄准 : {args.gyro_aim} -> {args.gyro_target} (短按 C 键循环切换 off/ads/always)")
        print("  快捷操作 : C+R=光学鼠标 | 截图键=F12 | GL/GR=L3/R3 | SL=LB/RB | SR=按住连发")
    print("  使用方式 : 轻按左右手柄任意键唤醒（或长按 SYNC 3秒）即可自动连接")
    print("  退出方式 : 按 Ctrl+C")
    print("============================================================\n")

    stop_event = asyncio.Event()
    status_task = asyncio.create_task(_status_loop(ble, stop_event, args.debug))
    try:
        await ble.run(stop_event)
    finally:
        stop_event.set()
        status_task.cancel()
        await ble.disconnect_all()
        backend.close()
        print("\n已安全断开所有手柄并清理虚拟控制器。")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="NYXI Hyperion 3 Ultra PC Controller Bridge")
    parser.add_argument("--env-file", default=None, help="指定 .env 配置文件路径")
    parser.add_argument("--config", default=None, help="从指定 config.json 加载默认参数")
    parser.add_argument("--use-config", action="store_true", help="使用默认 config.json 中的参数作为基础配置")
    parser.add_argument("--port", type=int, default=None, help="指定 HmBridge 本地 TCP 端口 (默认 3250)")
    parser.add_argument(
        "--mode",
        choices=["joycon1", "xbox"],
        default=None,
        help="输出模式：joycon1 (HIDMaestro 虚拟双 Joy-Con 1，默认) 或 xbox (ViGEmBus 虚拟 Xbox 360)",
    )
    parser.add_argument(
        "--phys-travel",
        type=int,
        default=None,
        help="物理行程标定值 (默认 900)",
    )
    parser.add_argument(
        "--stick-deadband",
        type=int,
        default=None,
        help="joycon1 模式摇杆死区 (12-bit LSB, 默认 96)",
    )
    parser.add_argument(
        "--nintendo-layout",
        action="store_true",
        default=None,
        help="xbox 模式下使用任天堂 ABXY 文字映射（默认是 Xbox 物理位置映射）",
    )
    parser.add_argument(
        "--deadzone",
        type=float,
        default=None,
        help="xbox 模式 2D 径向摇杆死区 (0.0~0.3, 默认 0.02)",
    )
    parser.add_argument(
        "--xbox-rumble-mode",
        choices=["hd_stereo", "hd_mono", "basic"],
        default=None,
        help="xbox 模式 HD 震动合成模式 (默认 hd_stereo 左右分频立体声)",
    )
    parser.add_argument(
        "--response-curve",
        type=float,
        default=None,
        help="xbox 模式摇杆响应曲线指数 (>1 更细腻, 默认 1.0 线性)",
    )
    parser.add_argument(
        "--gyro-aim",
        choices=list(GYRO_MODES),
        default=None,
        help="xbox 模式陀螺仪瞄准 (off / ads[ZL开镜] / always, 可在手柄上按 C 键切换)",
    )
    parser.add_argument(
        "--gyro-target",
        choices=["stick", "mouse"],
        default=None,
        help="xbox 模式陀螺仪输出目标 (stick=右摇杆 / mouse=桌面相对鼠标)",
    )
    parser.add_argument("--gyro-sens", type=float, default=None, help="陀螺仪瞄准灵敏度 (默认 2.5)")
    parser.add_argument("--gyro-anti-deadzone", type=float, default=None, help="陀螺仪映射右摇杆反死区 (默认 0.14)")
    parser.add_argument("--optical-mouse", action="store_true", default=None, help="启动时开启右手光学鼠标模式 (手柄按 C+R 切换)")
    parser.add_argument("--optical-mouse-sens", type=float, default=None, help="光学鼠标灵敏度 (默认 0.45)")
    parser.add_argument("--gl-map", choices=list(EXTRA_BUTTON_CHOICES), default=None, help="GL 背键映射 (默认 ls/L3)")
    parser.add_argument("--gr-map", choices=list(EXTRA_BUTTON_CHOICES), default=None, help="GR 背键映射 (默认 rs/R3)")
    parser.add_argument("--no-sr-turbo", action="store_true", default=None, help="禁用 SR 侧键按住 15Hz 连发")
    parser.add_argument("--no-sync-ble-rate", action="store_true", default=None, help="禁用双边 BLE 回报率同步锁定")
    parser.add_argument("--no-rumble", action="store_true", default=None, help="关闭震动反馈")
    parser.add_argument("--debug", action="store_true", help="打印实时原始数据")
    return parser


def _resolve_cli_defaults(args: argparse.Namespace) -> argparse.Namespace:
    if args.use_config or args.config:
        cfg = load_config(Path(args.config) if args.config else None)
    else:
        env_mode = env_str("HYPERION_DEFAULT_MODE").lower()
        cfg = BridgeConfig(
            mode=env_mode if env_mode in ("joycon1", "xbox") else "joycon1",
        ).sanitized()

    if args.mode is None:
        args.mode = cfg.mode
    if args.phys_travel is None:
        args.phys_travel = cfg.phys_travel
    if args.stick_deadband is None:
        args.stick_deadband = cfg.stick_deadband
    if args.nintendo_layout is None:
        args.nintendo_layout = cfg.nintendo_layout
    if args.deadzone is None:
        args.deadzone = cfg.deadzone
    if args.xbox_rumble_mode is None:
        args.xbox_rumble_mode = cfg.xbox_rumble_mode
    if args.response_curve is None:
        args.response_curve = cfg.response_curve
    if args.gyro_aim is None:
        args.gyro_aim = cfg.gyro_aim
    if args.gyro_target is None:
        args.gyro_target = cfg.gyro_target
    if args.gyro_sens is None:
        args.gyro_sens = cfg.gyro_sens
    if args.gyro_anti_deadzone is None:
        args.gyro_anti_deadzone = cfg.gyro_anti_deadzone
    if args.optical_mouse is None:
        args.optical_mouse = cfg.optical_mouse
    if args.optical_mouse_sens is None:
        args.optical_mouse_sens = cfg.optical_mouse_sens
    if args.gl_map is None:
        args.gl_map = cfg.gl_map
    if args.gr_map is None:
        args.gr_map = cfg.gr_map
    if args.no_sr_turbo is None:
        args.no_sr_turbo = not cfg.sr_turbo
    if args.no_sync_ble_rate is None:
        args.no_sync_ble_rate = not cfg.sync_ble_rate
    if args.no_rumble is None:
        args.no_rumble = not cfg.enable_rumble
    return args


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    load_dotenv(Path(args.env_file) if args.env_file else None)
    args = _resolve_cli_defaults(args)
    try:
        asyncio.run(run_bridge(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
