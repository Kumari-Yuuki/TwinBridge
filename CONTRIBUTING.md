# Contributing to TwinBridge

Thank you for your interest in contributing to **TwinBridge**!

## Architecture Overview

TwinBridge follows a decoupled layered architecture:

1. **Pure Protocol & Math (`core/jc2_packets.py`, `core/stick_cal.py`, `core/imu_proc.py`, `core/rumble_hd.py`)**
   - Zero BLE / WinRT / OS dependencies in `core/jc2_packets.py`, allowing fast cross-platform unit testing.
2. **BLE Transport & Watchdog (`core/jc2_protocol.py`)**
   - `NyxiBleManager` handles discovery, dual-protocol handshake (`Report 0x05` / `0x07·0x08`), `0x000E` `Power Info` sampling, and joint `ThroughputOptimized` refresh for Intel Bluetooth stability.
3. **Output Strategy Backends (`core/backend_base.py`, `core/backend_joycon1.py`, `core/backend_xbox.py`)**
   - Every virtual output backend satisfies the `ControllerBackend` protocol (`on_frame`, `on_connect`, `on_disconnect`, `close`).
   - New backends (e.g., DualSense / Pro Controller) can be plugged into `BridgeService._build_backend()` without touching BLE or GUI code.
4. **Orchestration Service (`core/bridge_service.py`)**
   - Thread-safe facade bridging the `asyncio` BLE loop and the Qt event loop, supporting live hot-swap and snapshot telemetry.
5. **PyQt6 Presentation Layer (`gui/`)**
   - `gui/theme/` — modular tokens, QSS cache, DWM Acrylic/Mica backdrop painters, vector icons, and themed widgets (`gui/steam_theme.py` remains as a compatibility facade).
   - `gui/window_components.py` — reusable overview cards, scroll containers, and crossfade overlays.
   - `gui/main_window.py` — 6-page control center and system tray integration.
   - `gui/widgets_visualizer.py` — live vector controller diagram, stick scope, and IMU visualizer.

## Hard Safety Rule

> **Never send `0x15` Bluetooth pairing commands.** All handshakes must preserve the controller's existing Switch 2 console pairing records.

## Development Setup

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
```

## Verification Before Opening a PR

```powershell
# Compile check
python -m compileall -q core gui tools tests gui_main.py hyperion3_pc.py build_exe.py

# Pure packet module isolation check
python -c "import sys, core.jc2_packets, core.backend_base; assert 'bleak' not in sys.modules"

# Offline unit & GUI suite
$env:HYPERION_SKIP_HW_TESTS='1'
python tests/verify_all.py
python tests/verify_gui.py
```

When changing live BLE, HIDMaestro, or ViGEmBus code, also run `tests/verify_all.py` and `tests/verify_gui.py` as Administrator on Windows with real hardware when possible.

## License

By contributing to TwinBridge, you agree that your contributions will be licensed under the **GNU General Public License v3.0 (GPL-3.0-or-later)** (see [LICENSE](LICENSE)). Do not submit proprietary binaries, vendor firmware, or unlicensed third-party code.
