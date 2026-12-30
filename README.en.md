<div align="center">

<img src="https://cdn.jsdelivr.net/gh/Kumari-Yuuki/TwinBridge@main/assets/logo.png" alt="TwinBridge" width="132" height="132" />

# TwinBridge

**Split-Controller BLE Bridge for Windows**

Native Windows 10/11 Bluetooth LE bridge for Nintendo Switch 2 Joy-Con 2 (L/R) and NYXI Hyperion 3 Ultra — seamlessly presenting virtual **Joy-Con (L/R)** or **Xbox 360 Pro** controllers.

<p><a href="README.md">简体中文</a> &nbsp;|&nbsp; <b>English</b></p>

![Platform](https://img.shields.io/badge/Windows-10%2F11%20x64-0078D6?style=flat-square&logo=windows&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![.NET](https://img.shields.io/badge/.NET%2010-Bundled-512BD4?style=flat-square&logo=dotnet&logoColor=white)
![License](https://img.shields.io/badge/License-GPL--3.0-22C55E?style=flat-square)
![BLE Pairing](https://img.shields.io/badge/BLE-No%200x15%20Overwrite-00C6E6?style=flat-square&logo=bluetooth&logoColor=white)

[Features](#features) •
[Preview](#screenshots) •
[Architecture](#architecture) •
[Modes](#modes) •
[Quick Start](#quick-start) •
[Hotkeys](#hotkeys) •
[Advanced](#advanced) •
[FAQ](#faq) •
[Support](#sponsor) •
[License & Disclaimer](#license)

</div>

> [!TIP]
> **Zero-Config & Console Pairing Safe**: The Windows release zip bundles the `.NET 10` runtime and virtual bridge components — no `.env` files, Python, or manual .NET installs required. The BLE handshake **never sends `0x15` Bluetooth pairing commands**, preserving your existing Switch 2 console pairing records intact.

---

<a id="features"></a>
## ✨ Features

- **Dual-Protocol Native BLE Engine**
  - Negotiates official Switch 2 Joy-Con 2 `Report 0x05` first (per-command `cmd_id` + `sub_id` ACK validation, rejection retry, feature mask `0x37`, and automatic IMU re-enable when inactive).
  - Automatically falls back to NYXI Hyperion 3 Ultra `Report 0x07/0x08` streams when no `0x05` reports arrive.
- **Live Hot-Swappable Dual Virtual Backends**
  - **Joy-Con (L/R) (Default)**: Uses [HIDMaestro](https://github.com/hifihedgehog/HIDMaestro) to expose `VID 057E / PID 2006·2007` virtual controllers with 170-byte descriptors. SDL2 / SDL3 / Steam / emulators automatically combine them into `Joy-Con (L/R)` with **6 SDL sensors (6-axis IMU)** and **HD Rumble 2**.
  - **Xbox 360 Pro**: Powered by optional `ViGEmBus`, adding **3-subframe stereo HD Rumble synthesis (`hd_stereo`)**, **2D radial deadzone & curve**, **gyro aiming**, **optical mouse mode**, **`F12` capture**, **`GL/GR` remapping**, and **`SR` ~15 Hz hold-turbo**.
- **6-Page Dual-Theme Control Center (PyQt6)**
  - Real-time switching between **Steam Classic** and **Apple Liquid Glass**, with **Dark / Light / System** polarity and **Clear / Tinted** glass materials.
  - Six dedicated tabs: **Overview & Mode Switch**, **Input Tester**, **Stick & Gyro Calibration**, **HD Rumble & Mapping**, **Appearance & Language**, and **Diagnostics & Logs** (including one-click ViGEmBus install and stale virtual device cleanup).
  - Live **English / Simplified Chinese** bilingual switching (defaults to Windows display language, accessible via the top-bar globe button, **Appearance & Language** tab, and system tray menu).
- **Stability & Latency Engineering**
  - **Accurate Official Joy-Con 2 Battery Reporting**: Samples calibrated `Power Info` bytes via `0x000E` (`Report 0x07/0x08`) `NOTIFY` every 90 seconds, fixing false `0%` readings caused by `Report 0x05` voltage scaling.
  - **Intel AX201 Polling-Rate & Symmetry Watchdog**: Works around silent `ThroughputOptimized` throttling on certain Intel Bluetooth adapters (e.g., AX201 driver `22.10.0.2`) where rates drop `<15 Hz` after ~100s or diverge L vs R — performing joint dual-side refresh (`75s` proactive, `<30 Hz` self-heal, and severe asymmetry rebalance).

---

<a id="screenshots"></a>
## 🖼️ Interface Preview

<table>
  <tr>
    <td align="center" width="50%">
      <img src="https://cdn.jsdelivr.net/gh/Kumari-Yuuki/TwinBridge@main/assets/screenshots/steam_dark_overview_en.webp" alt="Steam Classic dark overview" /><br />
      <sub><b>Steam Classic (Dark)</b> · Right-angled desktop Settings layout, battery/charging telemetry & live switching</sub>
    </td>
    <td align="center" width="50%">
      <img src="https://cdn.jsdelivr.net/gh/Kumari-Yuuki/TwinBridge@main/assets/screenshots/lg_dark_overview_en.webp" alt="Liquid Glass dark overview" /><br />
      <sub><b>Liquid Glass (Dark)</b> · Translucent floating rail, smooth Gaussian shadow & dual-side telemetry</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="https://cdn.jsdelivr.net/gh/Kumari-Yuuki/TwinBridge@main/assets/screenshots/lg_light_overview_en.webp" alt="Liquid Glass light overview" /><br />
      <sub><b>Liquid Glass (Light)</b> · Artifact-free rounded cards, smooth sidebar shadow & bright frosted material</sub>
    </td>
    <td align="center" width="50%">
      <img src="https://cdn.jsdelivr.net/gh/Kumari-Yuuki/TwinBridge@main/assets/screenshots/lg_dark_input_en.webp" alt="Input tester page" /><br />
      <sub><b>Input Tester</b> · Real-time vector highlighting, sticks & IMU monitor</sub>
    </td>
  </tr>
  <tr>
    <td align="center" colspan="2">
      <img src="https://cdn.jsdelivr.net/gh/Kumari-Yuuki/TwinBridge@main/assets/screenshots/tray_menu_dual_en.webp" alt="Dual-theme system tray menu" width="860" /><br />
      <sub><b>Dual-Theme System Tray Menu (ThemedTrayMenu)</b> · Tracks active skin between rounded Liquid Glass (Light / Dark) and sharp Steam Classic</sub>
    </td>
  </tr>
</table>

---

<a id="architecture"></a>
## 🏗️ Architecture

```mermaid
flowchart LR
    HW["Switch 2 Joy-Con 2<br/>/ NYXI Hyperion 3 Ultra (L/R)"] -->|"BLE (no 0x15 pairing cmd)"| BLE["Dual-Protocol BLE Engine<br/>Report 0x05 / 0x07·0x08"]
    BLE --> WD["Battery & Rate Watchdog<br/>(0x000E + ThroughputOptimized)"]
    WD --> SVC["BridgeService<br/>(Live Hot-Swap & Telemetry)"]

    SVC -->|"Joy-Con 1 Mode (Default)"| JC["HmBridge (.NET 10, GPL-3.0)<br/>+ HIDMaestro.Core (MIT)"]
    SVC -->|"Xbox 360 Pro Mode"| XB["Xbox Pro Engine<br/>+ ViGEmBus (Optional)"]

    JC --> OUT1["Virtual Joy-Con (L/R)<br/>VID 057E / PID 2006·2007<br/>6-Axis IMU + HD Rumble 2"]
    XB --> OUT2["Virtual Xbox 360 Controller<br/>Stereo HD Rumble + Gyro + Mouse"]

    OUT1 --> APP["Steam / SDL2·SDL3 / Emulators"]
    OUT2 --> GAME["All Windows PC / XInput Games"]
```

---

<a id="modes"></a>
## ⚖️ Output Modes Comparison

| Feature | Joy-Con (L/R) (Default) | Xbox 360 Pro |
| :--- | :--- | :--- |
| **Virtual Device ID** | `VID 057E / PID 2006 (L) & 2007 (R)` | Standard XInput Xbox 360 Controller |
| **Runtime / Driver Deps** | **Bundled `.NET 10` + `HIDMaestro.Core` (zero setup)** | Requires `ViGEmBus v1.22.0` (1-click install in GUI) |
| **Stick Calibration** | viiper calibration (`center=2048 / travel=2047 / phys=900 / deadband=96`) | 2D radial deadzone (`0.0–0.3`) + response curve (`0.5–2.2`) |
| **Gyro / 6-Axis IMU** | Native 6 SDL sensors (L/R accelerometer + gyroscope) | Gyro aiming (stick or relative mouse; `off / ads / always`) |
| **Haptics / Rumble** | Native HD Rumble 2 passthrough | 3-subframe synthesis: `hd_stereo` (default) / `hd_mono` / `basic` |
| **Standout Extras** | Native Steam / emulator recognition, 170B real descriptors | Optical mouse, `F12` capture, `GL/GR` remap, `SR` 15 Hz turbo, ABXY toggle |
| **Best For** | Steam Input, Switch / multi-platform emulators, motion games | XInput-only PC games, gyro-assisted shooters |

---

<a id="quick-start"></a>
## 🚀 Quick Start

### Option A: Zero-Config Release Package (Recommended)

> No `.env` file, no Python installation, and no manual .NET runtime setup required.

1. Download **`Hyperion3PC-win-x64.zip`** from GitHub Releases and extract the entire archive to a folder.
2. Double-click **`Hyperion3PC.exe`** and grant **Administrator** permission (required to create virtual controller devices).
3. Wake your controllers to connect automatically:
   - **NYXI Hyperion 3 Ultra**: Press any button on both sides to wake and auto-connect.
   - **Switch 2 Joy-Con 2**: Hold the **SYNC** button on each inner rail for **3 seconds** on first connection; afterward, press any button to reconnect.

- **Joy-Con (L/R) mode** works out of the box with Steam, SDL2/SDL3 apps, and emulators.
- **Xbox 360 Pro mode**: If `ViGEmBus` is not yet installed, open tab 6 (**Diagnostics & Logs**) and click **"One-Click Install ViGEmBus"** to download and launch the official installer automatically.

### Option B: Run from Source (`start.bat` Auto-Bootstrap)

After downloading or extracting the source code, simply double-click **[start.bat](start.bat)**:
- On first launch it locates Python, creates `.venv`, installs [requirements.txt](requirements.txt), and launches the GUI automatically.
- CLI launchers are also included: **[start_joycon1.bat](start_joycon1.bat)** (Joy-Con 1 mode) and **[start_xbox.bat](start_xbox.bat)** (Xbox 360 Pro mode).

### System Requirements

| Requirement | Minimum |
| :--- | :--- |
| **OS** | Windows 10 / Windows 11 (64-bit) |
| **Privileges** | Administrator (required only for creating virtual HID/USB-IP devices) |
| **Bluetooth** | BLE 5.0+ adapter (updating Intel AX201 drivers to a newer release is recommended) |
| **From Source** | Python 3.12+ (not required when using the release `.exe`) |
| **Optional (Xbox Mode)** | [ViGEmBus](https://github.com/nefarius/ViGEmBus) `v1.22.0` (1-click install inside GUI) |

---

<a id="hotkeys"></a>
## 🎮 Xbox 360 Pro Hotkeys & Mapping

| Button / Chord | Action |
| :--- | :--- |
| **`C` (short press)** | Cycle gyro aim mode: `off` → `ads` (active while holding ZL) → `always` |
| **`C + R`** | Toggle right-side **optical mouse mode** (with haptic click cues) |
| **`Capture`** | Send Win32 **`F12`** (Steam screenshot) |
| **`SR` (L/R side rail)** | Hold for ~`15 Hz` turbo fire (toggleable in GUI/CLI) |
| **`SL` (L/R side rail)** | Mapped to shoulder buttons `LB` / `RB` |
| **`GL` / `GR` (back buttons)** | Remappable to `ls / rs / a / b / x / y / lb / rb / none` (applies to controllers sending independent back-button reports; on NYXI Hyperion 3 Ultra, configure onboard `T + GL/GR` or KeyLinker) |
| **ABXY Layout** | Instant toggle between **Xbox physical** (bottom=A, right=B) and **Nintendo label** (A=A, B=B) |

---

<a id="advanced"></a>
## 🛠️ Advanced & Developer Guide

> For backward compatibility with existing scripts and configs, internal entry filenames (`hyperion3_pc.py`, `Hyperion3PC.spec`, `Hyperion3PC-win-x64.zip`) and `HYPERION_*` environment variables are preserved.

<details>
<summary><b>Manual Setup & CLI / GUI Arguments</b></summary>

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt      # Runtime dependencies
# pip install -r requirements-dev.txt  # Adds PyInstaller & PySDL2 (build / HW tests)

# Launch GUI
.\.venv\Scripts\pythonw.exe gui_main.py
.\.venv\Scripts\python.exe gui_main.py --mode xbox --config .\my_config.json --env-file .\.env --port 3250

# CLI - Joy-Con 1 (Default)
.\.venv\Scripts\python.exe hyperion3_pc.py --mode joycon1 --phys-travel 900 --stick-deadband 96 --port 3250

# CLI - Xbox 360 Pro (load config.json and override options)
.\.venv\Scripts\python.exe hyperion3_pc.py --mode xbox --use-config --deadzone 0.05 --response-curve 1.0 --xbox-rumble-mode hd_stereo

# CLI - Gyro & Optical Mouse example
.\.venv\Scripts\python.exe hyperion3_pc.py --mode xbox --gyro-aim ads --gyro-target stick --gyro-sens 2.5 --optical-mouse --no-sr-turbo --no-sync-ble-rate
```

> Pass `--smoke-test` to `gui_main.py` for an offline check of all 6 tabs and dependencies, or `--cli` to forward any `hyperion3_pc.py` arguments directly.

</details>

<details>
<summary><b>Optional Environment Variables (<code>.env</code>)</b></summary>

Regular users do not need a `.env` file. To customize paths or ports, copy [.env.example](.env.example) to `.env`:

| Variable | Default | Description |
| :--- | :--- | :--- |
| `HYPERION_DEFAULT_MODE` | `joycon1` | Default output mode when no `config.json` exists (`joycon1` / `xbox`) |
| `HYPERION_CONFIG_PATH` | `./config.json` | Custom `config.json` path |
| `HYPERION_LOG_PATH` | `./hyperion3_debug.log` | Custom debug log file path |
| `HYPERION_HMBRIDGE_PORT` | `3250` | Local TCP port for `HmBridge` |
| `HYPERION_DOTNET_PATH` | Auto-detect | Custom `dotnet.exe` path or directory |
| `HYPERION_HMBRIDGE_DIR` | `./hidmaestro_bridge/bin` | Custom `HmBridge` binary directory |
| `HYPERION_PROFILES_DIR` | `./hidmaestro_profiles` | Custom `joycon-l/r.json` descriptor directory |
| `HYPERION_DOTNET_DIR` | `./.dotnet` | `.NET` runtime directory copied by `build_exe.py` |
| `HYPERION_BUILD_SKIP_DOTNET` | `0` | Set to `1` to skip bundling `.NET` during build |
| `HYPERION_PYTHON` | Auto-detect | Override Python executable used by `start*.bat` |
| `HYPERION_SKIP_HW_TESTS` | `0` | Set to `1` to skip ViGEm / HIDMaestro / SDL2 hardware tests |
| `HYPERION_UI_PREVIEW_DIR` | Temp dir | Output folder for `tests/verify_gui.py` UI snapshots |

</details>

<details>
<summary><b>Building the Release Bundle & Rebuilding <code>HmBridge</code></b></summary>

```powershell
# Build full out-of-the-box release (bundles .NET 10, LICENSE & THIRD_PARTY_NOTICES.md)
.\.venv\Scripts\python.exe build_exe.py --zip

# Build slim package (skip bundled .NET 10; relies on system runtime)
.\.venv\Scripts\python.exe build_exe.py --distpath dist_lite --skip-dotnet

# Rebuild hidmaestro_bridge/src/HmBridge.csproj (requires .NET 10 SDK)
dotnet build -c Release -o hidmaestro_bridge/buildout hidmaestro_bridge/src/HmBridge.csproj
Copy-Item hidmaestro_bridge/buildout/HmBridge.* hidmaestro_bridge/bin/ -Force
Remove-Item hidmaestro_bridge/buildout -Recurse -Force
```

</details>

<details>
<summary><b>Running Automated Tests</b></summary>

```powershell
# Full live hardware verification (requires Admin, ViGEmBus, HIDMaestro & PySDL2)
.\.venv\Scripts\python.exe tests\verify_all.py
.\.venv\Scripts\python.exe tests\verify_gui.py

# Offline / CI unit tests (no hardware required)
$env:HYPERION_SKIP_HW_TESTS='1'; .\.venv\Scripts\python.exe tests\verify_all.py; .\.venv\Scripts\python.exe tests\verify_gui.py
```

</details>

<details>
<summary><b>Project Directory Structure</b></summary>

```text
TwinBridge/
├── .github/                    # GitHub Actions CI workflow, Issue Forms & PR template
├── assets/                     # Flat vector logo (logo.svg / logo.png / hyperion3.ico) & UI screenshots
├── core/                       # Pure packet layer, BLE engine, backend interface & virtual backends
│   ├── backend_base.py         #   ControllerBackend Strategy Protocol
│   ├── jc2_packets.py          #   Pure-Python packet defs, Report 0x05/0x07·0x08 & IMU math (no BLE deps)
│   ├── jc2_protocol.py         #   Async NyxiBleManager, 0x000E battery sampler & AX201 watchdog
│   ├── backend_joycon1.py      #   HIDMaestro virtual dual Joy-Con 1 backend
│   ├── backend_xbox.py         #   ViGEmBus Xbox 360 Pro backend (stereo HD rumble / gyro / optical mouse / turbo)
│   ├── bridge_service.py       #   Live hot-swap orchestration & snapshot telemetry
│   ├── config_store.py         #   JSON config persistence & sanitization
│   ├── i18n.py                 #   Zero-dependency ZH-CN / EN-US localization & OS language auto-detect
│   ├── rumble_hd.py            #   HD Rumble 2 encoding & dual-side scheduler
│   ├── xbox_hd_rumble.py       #   3-subframe stereo HD Rumble synthesizer for Xbox mode
│   ├── stick_cal.py / imu_proc.py  # viiper stick calibration & IMU axis transform
│   └── env_config.py / runtime_paths.py / device_cleanup.py
├── gui/                        # PyQt6 (GPL v3) dual-theme control center
│   ├── theme/                  #   Modular tokens, QSS cache, DWM backdrop painters, icons & themed widgets
│   ├── steam_theme.py          #   Backward-compatible facade re-exporting gui.theme
│   ├── window_components.py    #   Reusable cards, scroll helpers & crossfade transitions
│   ├── widgets_visualizer.py   #   Live vector controller diagram, stick scope & IMU visualizer
│   └── main_window.py          #   6-page main window & system tray integration
├── hidmaestro_bridge/          # src/: original GPL-3.0-or-later HmBridge; bin/: compiled output & HIDMaestro.Core.dll
├── hidmaestro_profiles/        # HIDMaestro (MIT) real descriptors: joycon-l.json / joycon-r.json
├── docs/PROTOCOL_REFERENCES.md # Protocol details, battery sampling & Intel AX201 stability notes
├── scripts/find_python.cmd     # Python environment locator
├── tools/                      # Standalone BLE scan / handshake / stream diagnostic probes
├── tests/                      # Protocol, GUI perf & live hardware verification suites
├── pyproject.toml              # PEP 621 metadata, Ruff & pytest configuration
├── gui_main.py / hyperion3_pc.py  # GUI (--smoke-test / --cli) & CLI entrypoints
├── build_exe.py / Hyperion3PC.spec  # PyInstaller build script (--zip)
├── start.bat / start_joycon1.bat / start_xbox.bat  # Windows bootstrap & quick-launch scripts
├── CONTRIBUTING.md / SECURITY.md / CHANGELOG.md    # Community & release docs
├── LICENSE / THIRD_PARTY_NOTICES.md                # GPL v3.0 & third-party notices
└── README.md / README.en.md                      # Bilingual documentation (ZH-CN default / EN)
```

</details>

---

<a id="faq"></a>
## ❓ FAQ & Troubleshooting

<details>
<summary><b>Will connecting to PC break my Switch 2 console pairing?</b></summary>

No. TwinBridge **never sends `0x15` Bluetooth pairing commands**, leaving the console pairing keys stored inside the controllers untouched. Once disconnected from PC, press any button to wake and reconnect straight back to your Switch 2.

</details>

<details>
<summary><b>Why does polling rate drop below 10 Hz after ~2 minutes, or become asymmetric (L vs R)?</b></summary>

Certain Windows Intel Bluetooth combo adapters (such as AX201 running driver `22.10.0.2`) silently throttle `ThroughputOptimized` connections after ~100 seconds while still reporting `15.0 ms` in OS APIs. TwinBridge includes a joint dual-side refresh watchdog (`75s` proactive refresh, `<30 Hz` recovery, and asymmetry rebalance). Updating the Intel Bluetooth driver to a newer release is also recommended.

</details>

<details>
<summary><b>Why did official Joy-Con 2 battery level previously read 0%?</b></summary>

Official Joy-Con 2 reports a different voltage scaling range in `Report 0x05` than standard Li-ion curves. TwinBridge periodically samples the firmware-calibrated `Power Info` byte via `0x000E` `NOTIFY` (every 90 seconds) to display accurate battery percentage and charging status.

</details>

<details>
<summary><b>Xbox 360 mode says ViGEmBus is missing — how do I fix it?</b></summary>

Open tab 6 (**Diagnostics & Logs**) in the GUI and click **"One-Click Install ViGEmBus"**. TwinBridge downloads the official `ViGEmBus v1.22.0` installer and launches its setup wizard; switch back to Xbox mode once installation finishes.

</details>

<details>
<summary><b>Why can't GL / GR on NYXI Hyperion 3 Ultra be remapped in software?</b></summary>

Software `GL / GR` remapping only applies to controllers that emit independent back-button bits in BLE reports. On NYXI Hyperion 3 Ultra, back buttons are handled onboard — configure them using `T + GL` / `T + GR` on the controller or via KeyLinker.

</details>

<details>
<summary><b>How do I remove leftover virtual Joy-Con nodes after an unexpected exit?</b></summary>

Relaunch TwinBridge as Administrator, open tab 6 (**Diagnostics & Logs**), and use the virtual device cleanup button to remove any lingering `VID 057E / PID 2006·2007` PnP nodes.

</details>

---

<a id="sponsor"></a>
## ☕ Support & Sponsorship

TwinBridge is free and open-source software licensed under **GPL-3.0**, maintained in spare time. If it saves you time pairing split controllers on Windows, consider leaving a ⭐ **Star** or supporting ongoing development:

- **International · Ko-fi**: [https://ko-fi.com/kumariyuuki](https://ko-fi.com/kumariyuuki)

<details>
<summary><b>WeChat Pay / Alipay QR Codes</b></summary>
<br/>
<div align="center">
<table>
  <tr>
    <td align="center">
      <img src="https://cdn.jsdelivr.net/gh/Kumari-Yuuki/TwinBridge@main/assets/sponsor-wechat.png" width="200" alt="WeChat Pay QR" /><br/>
      <sub><b>WeChat Pay</b></sub>
    </td>
    <td align="center">
      <img src="https://cdn.jsdelivr.net/gh/Kumari-Yuuki/TwinBridge@main/assets/sponsor-alipay.png" width="200" alt="Alipay QR" /><br/>
      <sub><b>Alipay</b></sub>
    </td>
  </tr>
</table>
</div>
</details>

> Sponsorship is entirely voluntary and comes with no commercial obligations; all features of TwinBridge remain free under GPL-3.0.

---

<a id="license"></a>
## 📜 License & Disclaimer

### Open-Source License
- TwinBridge source code (including the original C# bridge `HmBridge` under `hidmaestro_bridge/src/`) is licensed under the **[GNU General Public License v3.0 (GPL v3)](LICENSE)**, fully compatible with **PyQt6 (GPL v3)**.
- `HIDMaestro.Core.dll` and `joycon-l/r.json` originate from [HIDMaestro](https://github.com/hifihedgehog/HIDMaestro) (**MIT**, embedding `usbip-win2` under **BSD 2-Clause** and referencing `DsHidMini` under **BSD 3-Clause**).
- See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for complete third-party license texts and copyright notices.
- Community & project docs: [CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) · [CHANGELOG.md](CHANGELOG.md).

### Disclaimer & Trademark Notice
- **Non-Affiliation:** TwinBridge is an independent, unofficial community open-source interoperability tool. It is **not affiliated with, authorized, sponsored, maintained, or endorsed by Nintendo Co., Ltd. (任天堂株式会社), NYXI (星磁), or any of their subsidiaries or affiliates**.
- **Trademarks:** `Nintendo`, `Switch`, `Switch 2`, and `Joy-Con` are trademarks or registered trademarks of Nintendo Co., Ltd. `NYXI`, `星磁`, and `Hyperion` are trademarks of NYXI / 星磁 and their respective owners. `Xbox` and `Windows` (Microsoft), `Steam` (Valve), `Apple`, and all other product names mentioned are trademarks of their respective owners, referenced strictly for nominative compatibility description.
- **No Warranty / Limitation of Liability:** Consistent with Sections 15–16 of the [GNU GPL v3.0](LICENSE), this software is provided **"AS IS"**, without warranty of any kind, express or implied (including merchantability, fitness for a particular purpose, or non-infringement). In no event shall the authors or contributors be liable for any direct, indirect, incidental, special, or consequential damages arising out of or relating to the use or inability to use this software (including driver issues, Bluetooth instability, hardware damage, data loss, or third-party game/platform account actions).
- **Lawful Use & No Proprietary Assets:** This project contains no proprietary vendor firmware, cryptographic keys, or copyrighted hardware assets, and does not provide or encourage bypassing security controls, anti-cheat systems, or platform protections. Users are solely responsible for complying with applicable laws and third-party terms of service, and for evaluating the risks of virtual kernel-mode drivers (`usbip-win2` inside `HIDMaestro.Core.dll` and optional `ViGEmBus`).
- **Rights-Holder Inquiries:** If any rights holder believes content in this repository infringes their legal rights, please open an issue on GitHub so the maintainers can review and address it promptly.
