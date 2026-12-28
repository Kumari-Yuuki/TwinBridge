"""Desktop GUI entrypoint for NYXI Hyperion 3 Ultra PC Bridge (source & frozen Admin .exe)."""

from __future__ import annotations

import argparse
import atexit
import ctypes
import json
import sys
import time
from pathlib import Path

from core.config_store import load_config
from core.device_cleanup import count_own_devices, is_admin
from core.env_config import env_str, load_dotenv
from core.jc2_protocol import QuatMotionDecoder, parse_report_07_left, parse_report_08_right
from core.runtime_paths import config_path, is_frozen, resolve_hidmaestro_assets


def _set_win_process_hints() -> None:
    if sys.platform != "win32":
        return
    try:
        if ctypes.windll.winmm.timeBeginPeriod(1) == 0:
            atexit.register(ctypes.windll.winmm.timeEndPeriod, 1)
    except Exception:
        pass
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("NYXI.Hyperion3Ultra.PCBridge")
    except Exception:
        pass


def _run_smoke_test(smoke_out: str | None) -> int:
    from PyQt6.QtWidgets import QApplication
    from core.bridge_service import BridgeService
    from core.config_store import BridgeConfig
    from gui.main_window import MainWindow

    winrt_ok = False
    try:
        import winrt.windows.devices.bluetooth  # noqa: F401
        import bleak  # noqa: F401
        winrt_ok = True
    except Exception:
        winrt_ok = False

    vigem_ok = False
    try:
        import vgamepad  # noqa: F401
        vigem_ok = True
    except Exception:
        vigem_ok = False

    hm_ok = False
    hm_detail = ""
    try:
        dotnet_exe, hm_dll, _, profiles_dir = resolve_hidmaestro_assets()
        hm_ok = Path(dotnet_exe).exists() and Path(hm_dll).exists() and Path(profiles_dir).exists()
        hm_detail = hm_dll
    except Exception as exc:
        hm_detail = str(exc)

    app = QApplication.instance() or QApplication(sys.argv[:1])
    cfg = BridgeConfig(mode="xbox", minimize_to_tray=False)
    svc = BridgeService(config=cfg, enable_ble=False, save_changes=False)
    svc.start()

    # Wait briefly for Xbox backend initialization
    deadline = time.time() + 5.0
    while time.time() < deadline:
        if svc.get_snapshot().backend_ready:
            break
        time.sleep(0.05)

    win = MainWindow(svc)
    win.show()

    left_pkt = bytes.fromhex(
        "00200000000008800000000000001e8990080c00b3ad0002bafd0001335f8000"
        "008d080000350900003d0a0000000000000000000000000000000000000000"
    )
    right_pkt = bytes.fromhex(
        "0020020000000880000000000000001e2661120c005f62050243010281d73980"
        "000014fb000097090000330c00000000000000000000000000000000000000"
    )
    f_l = parse_report_07_left(left_pkt, QuatMotionDecoder())
    f_r = parse_report_08_right(right_pkt, QuatMotionDecoder())
    if f_l is not None:
        svc.inject_test_frame(f_l)
    if f_r is not None:
        svc.inject_test_frame(f_r)

    total_tabs = win.stack.count()
    tabs_rendered = 0
    for idx in range(total_tabs):
        win.select_page(idx)
        win._on_tick()
        QApplication.processEvents()
        pm = win.grab()
        if not pm.isNull() and pm.width() > 200 and pm.height() > 200:
            tabs_rendered += 1

    win._force_quit = True
    win.close()
    svc.stop()

    rem = count_own_devices()
    report = {
        "ok": bool(winrt_ok and vigem_ok and hm_ok and tabs_rendered == total_tabs and rem == 0),
        "frozen": is_frozen(),
        "is_admin": is_admin(),
        "winrt_ble_ok": winrt_ok,
        "vigem_ok": vigem_ok,
        "hidmaestro_assets_ok": hm_ok,
        "hidmaestro_detail": hm_detail,
        "tabs_rendered": tabs_rendered,
        "remaining_pnp_devices": rem,
    }
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if smoke_out:
        out_path = Path(smoke_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(payload, encoding="utf-8")
    else:
        print(payload)
    return 0 if report["ok"] else 1


def main() -> int:
    _set_win_process_hints()

    # Optional CLI passthrough so hyperion3_pc CLI arguments still work if passed with --cli
    if "--cli" in sys.argv:
        sys.argv = [sys.argv[0]] + [a for a in sys.argv[1:] if a != "--cli"]
        from hyperion3_pc import main as cli_main
        cli_main()
        return 0

    parser = argparse.ArgumentParser(description="NYXI Hyperion 3 Ultra PC Bridge GUI")
    parser.add_argument("--mode", choices=["joycon1", "xbox"], default=None, help="启动后默认模式")
    parser.add_argument("--env-file", default=None, help="指定 .env 配置文件路径")
    parser.add_argument("--config", default=None, help="指定 config.json 路径")
    parser.add_argument("--port", type=int, default=None, help="指定 HmBridge 本地 TCP 端口 (默认 3250)")
    parser.add_argument("--smoke-test", action="store_true", help="离线自检并渲染所有 UI 页面后退出")
    parser.add_argument("--smoke-out", default=None, help="将自检 JSON 结果写入指定文件")
    args, qt_args = parser.parse_known_args()

    load_dotenv(Path(args.env_file) if args.env_file else None)

    if args.smoke_test:
        return _run_smoke_test(args.smoke_out)

    from PyQt6.QtWidgets import QApplication
    from core.bridge_service import BridgeService
    from gui.main_window import MainWindow

    app = QApplication([sys.argv[0]] + qt_args)
    cfg_path = Path(args.config) if args.config else None
    effective_cfg_path = cfg_path if cfg_path is not None else config_path()
    cfg = load_config(cfg_path)
    if args.mode in ("joycon1", "xbox"):
        cfg.mode = args.mode
    elif not effective_cfg_path.exists():
        env_mode = env_str("HYPERION_DEFAULT_MODE").lower()
        if env_mode in ("joycon1", "xbox"):
            cfg.mode = env_mode

    service = BridgeService(
        config=cfg,
        enable_ble=True,
        save_changes=True,
        config_file=cfg_path,
        hm_port=args.port,
    )
    window = MainWindow(service)
    window.show()
    service.start()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
