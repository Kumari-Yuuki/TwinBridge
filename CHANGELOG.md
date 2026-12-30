# Changelog

All notable changes to **TwinBridge** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.2.0] - 2026-12-30

### Added
- **Full English localization & zero-dependency i18n (`core/i18n.py`)**: Translated all 6 tabs, dialogs (including `SponsorDialog`), system tray menu, controller/IMU visualizers, diagnostics, and user-facing service/path error messages across 264 verified bilingual keys using official Nintendo / Xbox / Steam / Apple terminology and community conventions.
- **Live bilingual switching (`zh_CN` ↔ `en_US`) without restart**: Defaults to `language = "system"` (auto-detecting Windows display language) with 3-tier access — top **Display Language** card in Tab 5 (**Appearance & Language**), top-bar globe quick-toggle pill (`#LangSwitchBtn`, showing `EN` / `中文`), and system tray quick toggle.
- **Refreshed bilingual README screenshots**: Updated Chinese README screenshots for v1.1.0+ styling & dual-theme tray menu (`tray_menu_dual.webp`) and added full English screenshots (`*_en.webp`) to `README.en.md`.
- **Automated i18n verification**: Added catalog completeness & `{placeholder}` parity checks in `tests/verify_all.py` plus live bilingual switching and strict zero-CJK-leak scans across all tabs, tray menu, and `SponsorDialog` in `tests/verify_gui.py`.

### Fixed
- **Qt `&` mnemonic escaping (`_qt_btn_text`)**: Escaped literal `&` as `&&` on `QPushButton` and `QAction` labels (keeping `QLabel` unescaped) so English navigation items and action buttons render ampersands cleanly instead of swallowing them.
- **Steam Classic charging status clipping**: Shortened English `side.meta_fmt` to `Bat:` and enabled word wrapping on `_SideStatusCard.meta_lbl` / `pkt_lbl` so `Bat: 100% ⚡ Charging` fits without truncation.
- **`SponsorDialog` lifecycle cleanup**: Detached and scheduled immediate disposal (`setParent(None)` + `deleteLater()`) after modal close so closed dialogs and QR pixmaps do not linger in the main window's object tree.

## [1.1.0] - 2026-12-28

### Fixed
- **Power Info battery & charging bug**: Fixed `decode_power_byte` treating `level` as `/9` instead of `/8` (causing full batteries to display `89%`) and ignoring `bit 0` external power state (`0x20`/`0x21` now accurately show `100%` with a `⚡` charging indicator in the header pill).
- **Liquid Glass light-mode artifacts & sidebar shadow**: Eliminated unclipped square corner remnants on rounded translucent cards in Light mode and replaced the banded 3-step floating sidebar drop shadow with a smooth, cached 8-tile device-pixel-snapped Gaussian shadow (zero per-frame overhead and zero interior bleed).
- **Steam Classic navigation & transition polish**: Added smooth gliding sidebar highlight and removed `QApplication.processEvents()` flicker during page switches, using an opaque ClearType-preserving crossfade overlay.

### Added & Changed
- **Dual-theme system tray menu (`ThemedTrayMenu`)**: Tracks active skin automatically — Windows 11 `DWMWCP_ROUND` Acrylic/Mica backdrop (with solid atmospheric fallback when OS transparency is disabled) for Liquid Glass, and crisp `0px` right-angled frame with active checkmarks for Steam Classic.
- **Steam Classic right-angled redesign**: Aligned card, button, badge, and sidebar corners (`0px`/`2px`) with Steam desktop Settings geometry.
- **Core & `.NET 10` performance optimizations**: Reduced hot-path allocations, improved thread safety, and updated `HmBridge` build & test coverage.
- **Voluntary sponsorship integration**: Added `.github/FUNDING.yml`, activated Ko-fi (`https://ko-fi.com/kumariyuuki`) and privacy-stripped WeChat Pay / Alipay QR codes in bilingual READMEs, and added an in-app **SponsorDialog** under the Diagnostics → About TwinBridge card.

## [1.0.0] - 2026-12-25

### Added
- **Dual-protocol BLE engine**: Automatic handshake for Switch 2 Joy-Con 2 (`Report 0x05`, verified `cmd_id` + `sub_id` ACKs, feature mask `0x37`, IMU self-heal) with fallback to NYXI Hyperion 3 Ultra (`Report 0x07/0x08`).
- **Dual virtual controller backends** with live hot-swap:
  - **Joy-Con (L/R)** via `HIDMaestro.Core` (`MIT`) + original `HmBridge` (`GPL-3.0-or-later`), exposing `VID 057E / PID 2006·2007`, viiper stick calibration, 6-axis IMU (all 6 SDL sensors), and HD Rumble 2.
  - **Xbox 360 Pro** via optional `ViGEmBus v1.22.0` (with 1-click installer in Diagnostics tab), 3-subframe stereo HD Rumble (`hd_stereo`), 2D radial deadzone/curve, gyro aiming, optical mouse (`C+R`), `F12` capture, `GL/GR` remapping, and ~15 Hz `SR` hold-turbo.
- **6-page dual-theme PyQt6 control center**: Real-time switching between Steam Classic and Liquid Glass, Dark / Light / System polarity, and Clear / Tinted materials.
- **Stability optimizations**: Official Joy-Con 2 battery calibration via `0x000E` `NOTIFY` sampling every 90s, and Intel AX201 joint `ThroughputOptimized` bounce-refresh watchdog (`75s` proactive, `<30 Hz` self-heal, asymmetry rebalance).
- **Flat vector branding & bilingual docs**: New flat SVG/PNG/ICO logo, real GUI showcase screenshots, and side-by-side Simplified Chinese (`README.md`, default) & English (`README.en.md`) documentation.
- **Modular architecture & repository standards**: Extracted pure packet parser (`core/jc2_packets.py`), backend protocol interface (`core/backend_base.py`), `gui/theme/` subpackage, `gui/window_components.py`, `pyproject.toml`, GitHub Actions CI, issue/PR templates, `CONTRIBUTING.md`, `SECURITY.md`, and `CHANGELOG.md`.

### Licensing & Compliance
- Licensed under **GNU GPL v3.0** (`LICENSE`), compatible with PyQt6.
- Includes verbatim MIT, BSD-2-Clause (`usbip-win2`), and BSD-3-Clause (`DsHidMini`) notices in `THIRD_PARTY_NOTICES.md`.
- Clear non-affiliation and trademark disclaimers regarding Nintendo Co., Ltd. and NYXI.
