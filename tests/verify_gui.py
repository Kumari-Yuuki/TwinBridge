"""Verification suite for BridgeConfig, BridgeService mode hot-swap, and MainWindow Steam GUI."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import tempfile
import threading
import time
from contextlib import nullcontext
from types import SimpleNamespace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QImage, QPainter
from PyQt6.QtWidgets import QApplication

from core.backend_joycon1 import JoyCon1Backend
from core.backend_xbox import XboxBackend
from core.bridge_service import BridgeService
from core.config_store import BridgeConfig, load_config, save_config
from core.device_cleanup import count_own_devices
from core.env_config import env_bool, env_path
from core.jc2_protocol import (
    Ns2Bit,
    NyxiBleManager,
    QuatMotionDecoder,
    parse_report_07_left,
    parse_report_08_right,
)
from gui.main_window import ISSUES_URL, KOFI_URL, REPO_URL, SPONSOR_URL, MainWindow
from gui.steam_theme import (
    FloatingSidebarFrame,
    ThemedTrayMenu,
    build_theme_stylesheet,
    composite_over_desktop_backdrop,
    get_theme_tokens,
    paint_grouped_card,
    paint_soft_shadow,
)


def test_config_roundtrip() -> None:
    print("[1/3] Testing BridgeConfig JSON roundtrip & sanitization...")
    with tempfile.TemporaryDirectory() as tmp:
        cfg_file = Path(tmp) / "config.json"
        cfg = BridgeConfig(
            mode="xbox",
            enable_rumble=False,
            phys_travel=920,
            stick_deadband=64,
            nintendo_layout=True,
            deadzone=0.07,
            response_curve=1.35,
            xbox_rumble_mode="hd_mono",
            gyro_aim="ads",
            gyro_target="mouse",
            gyro_sens=3.8,
            gyro_anti_deadzone=0.18,
            optical_mouse=True,
            optical_mouse_sens=0.80,
            gl_map="x",
            gr_map="y",
            sr_turbo=False,
            sync_ble_rate=False,
            minimize_to_tray=True,
            ui_theme="liquid_glass",
            color_mode="light",
            glass_variant="tinted",
            language="en_US",
        )
        save_config(cfg, cfg_file)
        loaded = load_config(cfg_file)
        assert loaded == cfg, f"config mismatch: {loaded} != {cfg}"

        # Out-of-bounds values get clamped cleanly
        bad = BridgeConfig(
            mode="invalid",
            ui_theme="neon_pink",
            color_mode="sepia",
            glass_variant="frosty",
            language="fr_FR",
            phys_travel=100,
            deadzone=0.99,
            gyro_sens=99.0,
        ).sanitized()
        assert bad.mode == "joycon1"
        assert bad.ui_theme == "steam"
        assert bad.color_mode == "dark"
        assert bad.glass_variant == "clear"
        assert bad.language == "system"
        assert bad.phys_travel == 500
        assert bad.deadzone == 0.30
        assert bad.gyro_sens == 8.0
    print("  PASS: config roundtrip")


def test_liquid_glass_rounded_corners() -> None:
    print("  Testing Liquid Glass rounded-card corners & floating sidebar shadow clearance...")
    _ = QApplication.instance() or QApplication(sys.argv[:1])
    for cmode, gvar in (
        ("light", "clear"),
        ("light", "tinted"),
        ("dark", "clear"),
        ("dark", "tinted"),
    ):
        tok = get_theme_tokens("liquid_glass", cmode, gvar)
        img = QImage(320, 140, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        paint_grouped_card(p, QRectF(0, 0, 320, 140), tok, radius=14.0)
        p.end()
        for pt in (
            (0, 0), (1, 1), (2, 2),
            (319, 0), (318, 1),
            (0, 139), (1, 138),
            (319, 139), (318, 138),
        ):
            alpha = img.pixelColor(*pt).alpha()
            assert alpha == 0, f"paint_grouped_card({cmode}, {gvar}) non-zero alpha={alpha} at {pt}"

        sb = FloatingSidebarFrame(tok)
        sb.resize(244, 500)
        sb_img = sb._ensure_panel_cache().toImage()
        iw, ih = sb_img.width(), sb_img.height()
        for pt in (
            (0, 0), (iw - 1, 0),
            (0, ih - 1), (iw - 1, ih - 1),
            (0, ih // 2), (iw - 1, ih // 2),
            (iw // 2, 0), (iw // 2, ih - 1),
        ):
            alpha = sb_img.pixelColor(*pt).alpha()
            assert alpha == 0, f"FloatingSidebarFrame({cmode}, {gvar}) non-zero alpha={alpha} at {pt}"

    # Verify analytic Gaussian shadow has zero interior bleed, smooth monotonic ramps, and no tile seam
    sh_img = QImage(244, 500, QImage.Format.Format_ARGB32)
    sh_img.fill(Qt.GlobalColor.transparent)
    sp = QPainter(sh_img)
    paint_soft_shadow(sp, QRectF(12.0, 12.0, 220.0, 472.0), 20.0, 24)
    sp.end()
    assert sh_img.pixelColor(122, 248).alpha() == 0, "shadow bled into translucent panel interior"
    left_ramp = [sh_img.pixelColor(x, 250).alpha() for x in range(0, 12)]
    assert left_ramp[0] == 0 and left_ramp[-1] > 10, f"unexpected left shadow ramp: {left_ramp}"
    assert all(a <= b for a, b in zip(left_ramp, left_ramp[1:])), f"non-monotonic left ramp: {left_ramp}"
    assert max(b - a for a, b in zip(left_ramp, left_ramp[1:])) <= 5, f"banded left shadow step: {left_ramp}"
    bot_ramp = [sh_img.pixelColor(122, y).alpha() for y in range(485, 500)]
    assert bot_ramp[-1] == 0 and bot_ramp[0] > 10, f"unexpected bottom shadow ramp: {bot_ramp}"
    assert all(a >= b for a, b in zip(bot_ramp, bot_ramp[1:])), f"non-monotonic bottom ramp: {bot_ramp}"
    assert max(a - b for a, b in zip(bot_ramp, bot_ramp[1:])) <= 5, f"banded bottom shadow step: {bot_ramp}"
    seam_col = [sh_img.pixelColor(9, y).alpha() for y in range(31, 38)]
    assert max(abs(b - a) for a, b in zip(seam_col, seam_col[1:])) <= 2, f"visible corner/edge seam: {seam_col}"
    print("  PASS: Liquid Glass rounded corners & sidebar shadow clearance")


def test_steam_square_geometry() -> None:
    print("  Testing Steam Classic right-angled geometry & Liquid Glass preservation...")
    _ = QApplication.instance() or QApplication(sys.argv[:1])
    for cmode in ("dark", "light"):
        qss = build_theme_stylesheet(get_theme_tokens("steam", cmode, "clear"))
        for sel in (
            "QFrame#SteamCard, QFrame#SideStatusCard",
            "QFrame#ModeCard",
            "QWidget#SettingRow",
            "QPushButton#NavItem",
            "QPlainTextEdit#LogConsole",
            "\nQMenu {",
        ):
            idx = qss.find(sel)
            assert idx != -1, f"missing selector {sel} in steam/{cmode} QSS"
            block = qss[idx : qss.find("}", idx)]
            assert "border-radius: 0px;" in block, f"expected 0px radius for {sel} in steam/{cmode}: {block}"
        for sel in (
            'QPushButton[class="SteamPrimary"]',
            'QPushButton[class="SteamSecondary"]',
            "QComboBox {",
        ):
            idx = qss.find(sel)
            assert idx != -1, f"missing selector {sel} in steam/{cmode} QSS"
            block = qss[idx : qss.find("}", idx)]
            assert "border-radius: 2px;" in block, f"expected 2px radius for {sel} in steam/{cmode}: {block}"
        assert "border-left: 3px solid" in qss, f"missing left accent bar on active NavItem in steam/{cmode}"
        assert "QPushButton#NavItem:checked:hover" in qss, f"missing checked:hover guard in steam/{cmode}"
        tok = get_theme_tokens("steam", cmode, "clear")
        sb = FloatingSidebarFrame(tok)
        sb.setStyleSheet(qss)
        sb.resize(215, 220)
        from PyQt6.QtWidgets import QPushButton
        btn = QPushButton("1. 概览与模式", sb)
        btn.setObjectName("NavItem")
        btn.setCheckable(True)
        btn.setChecked(True)
        btn.setGeometry(0, 40, 215, 36)
        sb.set_active_button(btn, animate=False)
        sb_img = QImage(215, 220, QImage.Format.Format_ARGB32)
        sb_img.fill(Qt.GlobalColor.transparent)
        sb.render(sb_img)
        accent_px = sb_img.pixelColor(1, 58)
        exp_c = sb._tokens.accent.lower()
        assert accent_px.name().lower() == exp_c, f"steam/{cmode} sidebar accent bar got {accent_px.name()}, expected {exp_c}"

    for cmode in ("light", "dark"):
        qss = build_theme_stylesheet(get_theme_tokens("liquid_glass", cmode, "clear"))
        for sel in ("QPushButton#NavItem", "QPlainTextEdit#LogConsole", "\nQMenu {"):
            idx = qss.find(sel)
            assert idx != -1, f"missing selector {sel} in liquid_glass/{cmode} QSS"
            block = qss[idx : qss.find("}", idx)]
            assert "border-radius: 10px;" in block, f"expected 10px radius preserved for {sel} in liquid_glass/{cmode}: {block}"
        for sel in ('QPushButton[class="SteamPrimary"]', 'QPushButton[class="SteamSecondary"]'):
            idx = qss.find(sel)
            assert idx != -1, f"missing selector {sel} in liquid_glass/{cmode} QSS"
            block = qss[idx : qss.find("}", idx)]
            assert "border-radius: 8px;" in block, f"expected 8px radius preserved for {sel} in liquid_glass/{cmode}: {block}"
    print("  PASS: Steam Classic square geometry & Liquid Glass preservation")


def test_themed_tray_menu() -> None:
    print("  Testing ThemedTrayMenu dual-style QSS & corner alpha...")
    _ = QApplication.instance() or QApplication(sys.argv[:1])
    for cmode in ("light", "dark"):
        qss_g = build_theme_stylesheet(get_theme_tokens("liquid_glass", cmode, "clear"))
        idx = qss_g.find("QMenu#TrayMenu {")
        assert idx != -1, f"missing QMenu#TrayMenu in liquid_glass/{cmode}"
        block = qss_g[idx : qss_g.find("}", idx)]
        assert "background: transparent;" in block
        idx_i = qss_g.find("QMenu#TrayMenu::item {")
        block_i = qss_g[idx_i : qss_g.find("}", idx_i)]
        assert "border-radius: 6px;" in block_i
        assert "QMenu::separator" in qss_g

        qss_s = build_theme_stylesheet(get_theme_tokens("steam", cmode, "clear"))
        idx_si = qss_s.find("QMenu#TrayMenu::item {")
        block_si = qss_s[idx_si : qss_s.find("}", idx_si)]
        assert "border-radius: 0px;" in block_si
        assert "border-left: 3px solid transparent;" in block_si
        assert "QMenu#TrayMenu::item:selected" in qss_s

    for theme, cmode in (
        ("liquid_glass", "light"),
        ("liquid_glass", "dark"),
        ("steam", "dark"),
        ("steam", "light"),
    ):
        tok = get_theme_tokens(theme, cmode, "clear")
        menu = ThemedTrayMenu(tok)
        menu.setStyleSheet(build_theme_stylesheet(tok))
        menu.addAction("显示主界面")
        menu.addSeparator()
        menu.addAction("皮肤：Apple 液态玻璃")
        menu.addAction("皮肤：Steam 经典")
        menu.adjustSize()
        w, h = menu.width(), menu.height()
        img = QImage(w, h, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        menu.render(img)
        for pt in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1), (w // 2, h // 2)):
            alpha = img.pixelColor(*pt).alpha()
            assert alpha == 255, (
                f"ThemedTrayMenu({theme}, {cmode}) pixel {pt} alpha={alpha}, expected opaque 255"
            )
        ctr = img.pixelColor(w // 2, h // 2)
        if theme == "liquid_glass" and cmode == "light":
            assert ctr.blue() > ctr.red() >= 220, f"expected cool frosted white, got {(ctr.red(), ctr.green(), ctr.blue())}"
        elif theme == "steam" and cmode == "dark":
            assert (ctr.red(), ctr.green(), ctr.blue()) == (27, 34, 44), f"unexpected steam dark fill: {(ctr.red(), ctr.green(), ctr.blue())}"
            bd = img.pixelColor(0, h // 2)
            assert (bd.red(), bd.green(), bd.blue()) == (50, 62, 79), f"unexpected steam dark border: {(bd.red(), bd.green(), bd.blue())}"
        elif theme == "steam" and cmode == "light":
            assert (ctr.red(), ctr.green(), ctr.blue()) == (255, 255, 255), f"unexpected steam light fill: {(ctr.red(), ctr.green(), ctr.blue())}"
    print("  PASS: ThemedTrayMenu dual-style QSS & opaque fallback palette")


def test_bridge_service_hotswap_and_gui(preview_dir: Path | None = None) -> None:
    print("[2/3] Testing BridgeService hot-swap (xbox -> joycon1) & live UI rendering...")
    skip_hw = env_bool("HYPERION_SKIP_HW_TESTS", False)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    cfg = BridgeConfig(mode="xbox", enable_rumble=True, gyro_aim="ads", minimize_to_tray=False)
    svc = BridgeService(config=cfg, enable_ble=False, save_changes=False)

    if skip_hw:
        class _FakeGuiXboxPad:
            def register_notification(self, callback_function=None): pass
            def reset(self): pass
            def press_button(self, _b): pass
            def left_trigger(self, value=0): pass
            def right_trigger(self, value=0): pass
            def left_joystick_float(self, x_value_float=0.0, y_value_float=0.0): pass
            def right_joystick_float(self, x_value_float=0.0, y_value_float=0.0): pass
            def update(self): pass

        orig_build_backend = svc._build_backend

        def _fake_build(mode: str):
            if mode == "xbox":
                c = svc.config
                return XboxBackend(
                    nintendo_layout=c.nintendo_layout,
                    deadzone=c.deadzone,
                    enable_rumble=c.enable_rumble,
                    phys_travel=c.phys_travel,
                    response_curve=c.response_curve,
                    xbox_rumble_mode=c.xbox_rumble_mode,
                    gyro_aim=c.gyro_aim,
                    gyro_target=c.gyro_target,
                    gyro_sens=c.gyro_sens,
                    gyro_anti_deadzone=c.gyro_anti_deadzone,
                    optical_mouse=c.optical_mouse,
                    gl_map=c.gl_map,
                    gr_map=c.gr_map,
                    optical_mouse_sens=c.optical_mouse_sens,
                    sr_turbo=c.sr_turbo,
                    on_log=svc.append_log,
                    gamepad_factory=_FakeGuiXboxPad,
                )
            return orig_build_backend(mode)

        svc._build_backend = _fake_build

    svc.start()

    # Wait for Xbox backend ready
    deadline = time.time() + 5.0
    while time.time() < deadline:
        if svc.get_snapshot().backend_ready:
            break
        time.sleep(0.05)
    assert svc.get_snapshot().backend_ready, f"Xbox backend failed: {svc.get_snapshot().backend_error}"

    win = MainWindow(svc)
    win.show()

    # Feed real captured NYXI L & R frames
    left_pkt = bytes.fromhex(
        "00200000000008800000000000001e8990080c00b3ad0002bafd0001335f8000"
        "008d080000350900003d0a0000000000000000000000000000000000000000"
    )
    right_pkt = bytes.fromhex(
        "0020020000000880000000000000001e2661120c005f62050243010281d73980"
        "000014fb000097090000330c00000000000000000000000000000000000000"
    )
    dec_l = QuatMotionDecoder()
    dec_r = QuatMotionDecoder()
    fl = parse_report_07_left(left_pkt, dec_l)
    fr = parse_report_08_right(right_pkt, dec_r)
    assert fl is not None and fr is not None
    svc.inject_test_frame(fl)
    svc.inject_test_frame(fr)

    snap = svc.get_snapshot()
    assert snap.left.packets == 1 and snap.left.battery_pct == 100
    assert snap.right.packets == 1 and (snap.right.buttons & Ns2Bit.A)

    # Trigger UI slider / toggle updates
    win.sl_xbox_deadzone.set_float_value(0.08, emit=True)
    assert abs(svc.config.deadzone - 0.08) < 1e-6

    # Render all 6 tabs offscreen across all style × polarity × material combinations and capture QA snapshots
    target_preview = preview_dir if preview_dir is not None else env_path("HYPERION_UI_PREVIEW_DIR")
    tmp_ctx = tempfile.TemporaryDirectory(prefix="hyperion3_ui_") if target_preview is None else nullcontext(None)
    with tmp_ctx as tmp_dir:
        out_dir = Path(target_preview) if target_preview is not None else Path(tmp_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        save_map = {
            ("liquid_glass", "light", "clear", 0): "lg_light_overview.png",
            ("liquid_glass", "light", "tinted", 0): "lg_light_tinted_overview.png",
            ("liquid_glass", "light", "clear", 4): "lg_light_appearance.png",
            ("liquid_glass", "dark", "clear", 0): "lg_dark_overview.png",
            ("liquid_glass", "dark", "clear", 1): "lg_dark_input.png",
            ("steam", "dark", "clear", 0): "steam_dark_overview.png",
        }
        assert win.stack.count() == 6, f"expected 6 tabs including Appearance, got {win.stack.count()}"
        for theme, cmode, gvar in (
            ("liquid_glass", "light", "clear"),
            ("liquid_glass", "light", "tinted"),
            ("liquid_glass", "dark", "clear"),
            ("steam", "dark", "clear"),
            ("steam", "light", "clear"),
        ):
            win.apply_appearance(ui_theme=theme, color_mode=cmode, glass_variant=gvar, persist=True, animate=False)
            assert svc.config.ui_theme == theme and svc.config.color_mode == cmode and svc.config.glass_variant == gvar
            for idx in range(win.stack.count()):
                win.select_page(idx, animate=False)
                win._on_tick()
                QApplication.processEvents()
                pm = win.grab()
                assert not pm.isNull() and pm.width() >= 900
                fname = save_map.get((theme, cmode, gvar, idx))
                if fname:
                    out_pm = composite_over_desktop_backdrop(pm, is_dark=(cmode == "dark")) if theme == "liquid_glass" else pm
                    out_pm.save(str(out_dir / fname), "PNG")

    # Performance budget assertions (relaxed on shared 2-core CI VMs)
    ci_scale = 3.0 if os.environ.get("GITHUB_ACTIONS", "").lower() == "true" else 1.0
    t0 = time.perf_counter()
    _ = count_own_devices()
    pnp_ms = (time.perf_counter() - t0) * 1000.0
    print(f"  PERF: count_own_devices() = {pnp_ms:.2f} ms")
    assert pnp_ms < 100.0 * ci_scale, f"count_own_devices too slow: {pnp_ms:.2f} ms"

    win.select_page(0, animate=False)
    QApplication.processEvents()
    t0 = time.perf_counter()
    win.apply_appearance(ui_theme="liquid_glass", color_mode="dark", glass_variant="clear", persist=False, animate=False)
    app_ms = (time.perf_counter() - t0) * 1000.0
    print(f"  PERF: apply_appearance() = {app_ms:.2f} ms")
    assert app_ms < 90.0 * ci_scale, f"apply_appearance too slow: {app_ms:.2f} ms"

    t0 = time.perf_counter()
    for _ in range(30):
        win._on_tick()
    ticks_ms = (time.perf_counter() - t0) * 1000.0
    print(f"  PERF: 30x _on_tick() = {ticks_ms:.2f} ms")
    assert ticks_ms < 12.0 * ci_scale, f"30x _on_tick too slow: {ticks_ms:.2f} ms"

    # Interactive animation smoke tests (page slide/fade, theme crossfade, toggle, segmented thumb)
    win.apply_appearance(ui_theme="steam", color_mode="dark", glass_variant="clear", persist=False, animate=False)
    win.select_page(0, animate=False)
    QApplication.processEvents()
    win.select_page(4, animate=True)
    assert win._page_overlay.isVisible() and win._page_overlay._opaque_crossfade is True
    assert win._page_overlay._new_pm is not None and not win._page_overlay._new_pm.isNull()
    mid_img = QImage(max(1, win._page_overlay.width()), max(1, win._page_overlay.height()), QImage.Format.Format_ARGB32)
    mid_img.fill(Qt.GlobalColor.transparent)
    win._page_overlay._progress = 0.5
    win._page_overlay.render(mid_img)
    assert mid_img.pixelColor(mid_img.width() // 2, mid_img.height() // 2).alpha() == 255
    t_end = time.monotonic() + 0.25
    while time.monotonic() < t_end:
        QApplication.processEvents()
        time.sleep(0.01)

    win.select_page(1, animate=True)
    win.apply_appearance(ui_theme="liquid_glass", color_mode="light", glass_variant="clear", persist=False, animate=True)
    win.tg_sync_ble_rate.toggle()
    win.seg_glass_variant.set_current("tinted", emit=False, animate=True)
    t_end = time.monotonic() + 0.25
    while time.monotonic() < t_end:
        QApplication.processEvents()
        time.sleep(0.01)
    # Restore viewport visibility sanity & reset theme
    win.select_page(0, animate=False)
    win.apply_appearance(ui_theme="steam", color_mode="dark", glass_variant="clear", persist=True, animate=False)

    # Verify ThemedTrayMenu tracks theme switches cleanly
    assert isinstance(win._tray_menu, ThemedTrayMenu)
    win.apply_appearance(ui_theme="liquid_glass", color_mode="light", glass_variant="clear", persist=False, animate=False)
    assert win._tray_menu._tokens.is_glass and not win._tray_menu._tokens.is_dark
    win._on_tray_about_to_show()
    win.apply_appearance(ui_theme="steam", color_mode="dark", glass_variant="clear", persist=False, animate=False)
    assert not win._tray_menu._tokens.is_glass and win._tray_menu._tokens.is_dark
    win._on_tray_about_to_show()

    # Verify bilingual live switching & About TwinBridge / SponsorDialog (explicit locale for CI runners)
    import re
    from PyQt6.QtWidgets import QComboBox, QLabel, QPushButton

    cjk_re = re.compile(r"[\u4e00-\u9fff]")
    win.apply_language("zh_CN", persist=False, animate=False)
    win.select_page(5, animate=False)
    QApplication.processEvents()
    assert win.about_card is not None
    assert win.btn_about_repo.text() == "GitHub 主页"
    assert win.btn_about_issues.text() == "反馈问题"
    assert win.btn_about_sponsor.text() == "支持项目 ☕"
    assert win._nav_buttons[4].text() == "5. 外观与语言"
    assert KOFI_URL == "https://ko-fi.com/kumariyuuki", f"unexpected KOFI_URL: {KOFI_URL}"
    opened_urls: list[str] = []
    orig_open_url = win._open_external_url
    try:
        win._open_external_url = lambda url: (opened_urls.append(url), True)[1]
        win.btn_about_repo.click()
        win.btn_about_issues.click()
        dlg_zh = win._build_sponsor_dialog()
        try:
            assert not dlg_zh.wechat_pixmap.isNull(), "sponsor-wechat.png missing in SponsorDialog"
            assert not dlg_zh.alipay_pixmap.isNull(), "sponsor-alipay.png missing in SponsorDialog"
            assert dlg_zh.btn_kofi.text() == "Ko-fi 海外赞赏 ☕"
            dlg_zh.btn_kofi.click()
            dlg_zh.btn_github_sponsor.click()
        finally:
            dlg_zh.close()
            dlg_zh.setParent(None)
            dlg_zh.deleteLater()
            QApplication.processEvents()
    finally:
        win._open_external_url = orig_open_url
    assert opened_urls == [REPO_URL, ISSUES_URL, KOFI_URL, SPONSOR_URL], f"unexpected about URLs: {opened_urls}"

    # Switch live to English and verify zero leaked Chinese characters across all 6 tabs, tray menu, & SponsorDialog
    win.apply_language("en_US", persist=True, animate=False)
    assert svc.config.language == "en_US"
    assert win.btn_about_repo.text() == "GitHub Repo"
    assert win.btn_about_issues.text() == "Report Issue"
    assert win.btn_about_sponsor.text() == "Support ☕"
    assert win._nav_buttons[4].text() == "5. Appearance && Language"
    assert win._sb_quit_btn.text() == "Disconnect && Quit"
    assert win._tray_act_quit.text() == "Clean Up && Quit"
    assert win._hdr_lang_btn.text() == "中文" and win._mac_lang_btn.text() == "中文"
    assert win._tray_act_lang.text() == "Language: 简体中文"
    leaked: list[str] = []
    for tab_i in range(win.stack.count()):
        win.select_page(tab_i, animate=False)
        win._on_tick()
        QApplication.processEvents()
        for w in win.findChildren((QLabel, QPushButton, QComboBox)):
            if w in (win._hdr_lang_btn, win._mac_lang_btn):
                continue
            if isinstance(w, QComboBox):
                for ci in range(w.count()):
                    txt = w.itemText(ci)
                    if cjk_re.search(txt):
                        leaked.append(f"tab{tab_i}:combo:{txt}")
            else:
                txt = w.text()
                if txt == "简体中文":
                    continue
                if cjk_re.search(txt):
                    leaked.append(f"tab{tab_i}:{w.objectName()}:{txt}")
    for act in win._tray_menu.actions():
        if not act.isSeparator() and act is not win._tray_act_lang and cjk_re.search(act.text()):
            leaked.append(f"tray:{act.text()}")
    dlg_en = win._build_sponsor_dialog()
    try:
        assert dlg_en.btn_kofi.text() == "Support on Ko-fi ☕"
        for w in dlg_en.findChildren((QLabel, QPushButton)):
            if cjk_re.search(w.text()):
                leaked.append(f"sponsor:{w.text()}")
    finally:
        dlg_en.close()
        dlg_en.setParent(None)
        dlg_en.deleteLater()
        QApplication.processEvents()
    assert not leaked, f"Leaked Chinese text in en_US mode: {leaked}"

    # Verify quick language toggle persists cleanly
    win._toggle_language_quick()
    assert svc.config.language == "zh_CN" and win._hdr_lang_btn.text() == "EN"
    win._toggle_language_quick()
    assert svc.config.language == "en_US" and win._hdr_lang_btn.text() == "中文"
    print("  PASS: live bilingual switching & zero CJK leak in en_US mode")

    # Hot-swap to Joy-Con 1 (HIDMaestro)
    if skip_hw:
        print("  [SKIP] Joy-Con 1 HIDMaestro hot-swap (HYPERION_SKIP_HW_TESTS=1)")
    else:
        win._on_mode_requested("joycon1")
        deadline = time.time() + 25.0
        while time.time() < deadline:
            QApplication.processEvents()
            s = svc.get_snapshot()
            if s.mode == "joycon1" and not s.switching_mode and s.backend_ready:
                break
            time.sleep(0.1)

        s = svc.get_snapshot()
        assert s.mode == "joycon1" and s.backend_ready, f"JoyCon1 hot-swap failed: {s.backend_error}"
        assert count_own_devices() >= 2, "expected HIDMaestro virtual Joy-Con 1 PnP nodes"

        # Inject frame under active JoyCon1 mode
        svc.inject_test_frame(fl)
        svc.inject_test_frame(fr)
        win.select_page(0)
        win._on_tick()
        QApplication.processEvents()

    # Clean exit
    win.quit_safely()
    QApplication.processEvents()
    print("  PASS: BridgeService hot-swap & all 6 GUI tabs")


def test_ble_disconnect_guards_and_threading() -> None:
    print("[3/4] Testing BLE pre-handshake disconnect guard, non-blocking JoyCon1 push, & Xbox thread-safe on_connect...")
    import core.jc2_protocol as jc2_mod

    disconnects: list[tuple[str, str]] = []
    logs: list[str] = []

    class _FakeFailingClient:
        def __init__(self, _dev, disconnected_callback=None, timeout=15.0):
            self._disc = disconnected_callback
            self.is_connected = False

        async def connect(self) -> None:
            self.is_connected = True
            # Simulate GATT handshake failing after connect
            raise RuntimeError("simulated GATT error")

        async def write_gatt_char(self, *_a, **_kw) -> None:
            raise RuntimeError("simulated GATT write error")

        async def disconnect(self) -> None:
            self.is_connected = False
            if self._disc:
                self._disc(self)

    orig_client_cls = jc2_mod.BleakClient
    jc2_mod.BleakClient = _FakeFailingClient
    try:
        mgr = NyxiBleManager(
            on_frame=lambda _f: None,
            on_disconnect=lambda side, addr: disconnects.append((side, addr)),
            on_log=logs.append,
        )
        asyncio.run(mgr._connect_side("L", SimpleNamespace(address="AA:BB:CC:DD:EE:FF")))
    finally:
        jc2_mod.BleakClient = orig_client_cls

    assert not disconnects, f"spurious on_disconnect fired before handshake completed: {disconnects}"
    assert any("连接失败" in msg for msg in logs), f"expected error log via on_log, got: {logs}"

    # Verify JoyCon1Backend(auto_start=False).push_update() returns immediately without blocking
    jc1 = JoyCon1Backend(auto_start=False)
    t0 = time.monotonic()
    jc1.push_update()
    elapsed = time.monotonic() - t0
    assert elapsed < 0.05, f"push_update blocked unexpectedly: {elapsed:.3f}s"

    # Verify XboxBackend.on_connect can be called safely from a non-loop worker thread
    class _FakeXboxPad:
        def reset(self): pass
        def press_button(self, _b): pass
        def left_trigger(self, value=0): pass
        def right_trigger(self, value=0): pass
        def left_joystick_float(self, x_value_float=0.0, y_value_float=0.0): pass
        def right_joystick_float(self, x_value_float=0.0, y_value_float=0.0): pass
        def update(self): pass
        def register_notification(self, callback_function=None): pass

    xb = XboxBackend(enable_rumble=False, gamepad_factory=_FakeXboxPad)

    async def _run_loop_check() -> None:
        loop = asyncio.get_running_loop()
        worker = threading.Thread(
            target=lambda: xb.on_connect("L", object(), loop, "00:11:22:33:44:55"),
            daemon=True,
        )
        worker.start()
        worker.join(timeout=2.0)
        await asyncio.sleep(0.05)
        assert xb._ticker_task is not None
        xb.close()

    asyncio.run(_run_loop_check())
    print("  PASS: BLE disconnect guard & cross-thread safety")


def test_win_ble_interval_optimizer() -> None:
    print("[4/5] Testing WinRT BLE interval optimizer & L/R symmetric rate lock (sync_ble_rate)...")
    opt_logs: list[str] = []
    mgr = NyxiBleManager(on_frame=lambda _f: None, on_log=opt_logs.append, sync_ble_rate=True)

    class _FakeParamReq:
        def __init__(self, on_close) -> None:
            self.closed = False
            self._on_close = on_close

        def close(self) -> None:
            self.closed = True
            self._on_close()

    class _FakeRequester:
        def __init__(self, initial_units: int) -> None:
            self.initial = initial_units
            self.units = initial_units
            self.req_calls = 0
            self.reqs: list[_FakeParamReq] = []

        def get_connection_parameters(self):
            return SimpleNamespace(connection_interval=self.units)

        def request_preferred_connection_parameters(self, _params):
            self.req_calls += 1
            self.units = 12  # 15.0ms throughput_optimized
            req = _FakeParamReq(lambda: setattr(self, "units", self.initial))
            self.reqs.append(req)
            return req

    # Case 1: Only Left connected (interval=8 / 10ms) -> stays at native 10ms until Right connects
    req_l = _FakeRequester(8)
    client_l = SimpleNamespace(is_connected=True, _backend=SimpleNamespace(_requester=req_l))
    mgr.clients["L"] = client_l
    mgr.connected["L"] = True
    asyncio.run(mgr._optimize_win_ble(client_l, "L", initial_delay=0.0))
    assert req_l.req_calls == 0
    assert mgr.conn_interval_ms["L"] == 10.0

    # Case 2: Right connects at 60ms (48) -> R optimizes to 15ms AND L sync-locks to 15ms so L == R!
    req_r = _FakeRequester(48)
    client_r = SimpleNamespace(is_connected=True, _backend=SimpleNamespace(_requester=req_r))
    mgr.clients["R"] = client_r
    mgr.connected["R"] = True
    asyncio.run(mgr._optimize_win_ble(client_r, "R", initial_delay=0.0))
    assert req_r.req_calls == 1
    assert req_l.req_calls == 1
    assert mgr.conn_interval_ms["L"] == 15.0 and mgr.conn_interval_ms["R"] == 15.0

    # Case 3: Toggle sync_ble_rate=False -> L reverts to 10ms while R stays locked at 15ms
    mgr.sync_ble_rate = False
    asyncio.run(mgr.reconcile_ble_rates(wait_settle=0.0))
    assert mgr.conn_interval_ms["L"] == 10.0 and mgr.conn_interval_ms["R"] == 15.0
    assert mgr._ble_param_reqs["L"] is None and req_l.reqs[0].closed
    assert mgr._ble_param_reqs["R"] is not None

    # Case 4: Both L and R natively at 10ms (8) with sync_ble_rate=True -> neither downgraded
    mgr2 = NyxiBleManager(on_frame=lambda _f: None, sync_ble_rate=True)
    rl2, rr2 = _FakeRequester(8), _FakeRequester(8)
    cl2 = SimpleNamespace(is_connected=True, _backend=SimpleNamespace(_requester=rl2))
    cr2 = SimpleNamespace(is_connected=True, _backend=SimpleNamespace(_requester=rr2))
    mgr2.clients["L"], mgr2.clients["R"] = cl2, cr2
    mgr2.connected["L"], mgr2.connected["R"] = True, True
    asyncio.run(mgr2._optimize_win_ble(cl2, "L", initial_delay=0.0))
    asyncio.run(mgr2._optimize_win_ble(cr2, "R", initial_delay=0.0))
    assert rl2.req_calls == 0 and rr2.req_calls == 0
    assert mgr2.conn_interval_ms["L"] == 10.0 and mgr2.conn_interval_ms["R"] == 10.0

    # Case 5: Bounce ThroughputOptimized closes old handle, re-acquires new handle, refreshes timestamp
    prev_acq = mgr._ble_param_acquired_at["R"]
    bounced = asyncio.run(mgr._bounce_throughput_lock("R", reason="test", release_wait=0.0, acquire_wait=0.0))
    assert bounced, "expected _bounce_throughput_lock to return True"
    assert req_r.req_calls == 2, f"expected 2 req calls after bounce, got {req_r.req_calls}"
    assert req_r.reqs[0].closed and not req_r.reqs[1].closed
    assert mgr._ble_param_acquired_at["R"] >= prev_acq and mgr._ble_param_acquired_at["R"] > 0.0
    assert mgr.conn_interval_ms["R"] == 15.0

    # Releasing on disconnect closes R's retained WinRT handle cleanly
    mgr._release_ble_param_req("R")
    assert mgr._ble_param_reqs["R"] is None and mgr.conn_interval_ms["R"] == 0.0
    assert req_r.reqs[-1].closed

    # Case 6: Joint dual-side refresh closes BOTH old handles and aligns acquisition timestamps
    mgr_j = NyxiBleManager(on_frame=lambda _f: None, sync_ble_rate=True)
    rlj, rrj = _FakeRequester(48), _FakeRequester(48)
    clj = SimpleNamespace(is_connected=True, _backend=SimpleNamespace(_requester=rlj))
    crj = SimpleNamespace(is_connected=True, _backend=SimpleNamespace(_requester=rrj))
    mgr_j.clients["L"], mgr_j.clients["R"] = clj, crj
    mgr_j.connected["L"], mgr_j.connected["R"] = True, True
    asyncio.run(mgr_j._apply_throughput_lock(clj, "L", wait_settle=0.0))
    asyncio.run(mgr_j._apply_throughput_lock(crj, "R", wait_settle=0.0))
    mgr_j._ble_param_acquired_at["L"] = 10.0
    mgr_j._ble_param_acquired_at["R"] = 30.0
    joint_ok = asyncio.run(mgr_j._bounce_throughput_locks_joint(["L", "R"], reason="test", release_wait=0.0, acquire_wait=0.0))
    assert joint_ok
    assert rlj.req_calls == 2 and rrj.req_calls == 2
    assert rlj.reqs[0].closed and not rlj.reqs[1].closed
    assert rrj.reqs[0].closed and not rrj.reqs[1].closed
    assert abs(mgr_j._ble_param_acquired_at["L"] - mgr_j._ble_param_acquired_at["R"]) < 0.05
    assert mgr_j.conn_interval_ms["L"] == 15.0 and mgr_j.conn_interval_ms["R"] == 15.0
    mgr_j._release_ble_param_req("L")
    mgr_j._release_ble_param_req("R")
    print("  PASS: WinRT BLE symmetric sync lock & joint ThroughputOptimized bounce refresh")


def test_clean_shutdown() -> None:
    print("[5/5] Verifying zero lingering VID_057E&PID_2006/2007 PnP nodes...")
    rem = count_own_devices()
    assert rem == 0, f"expected 0 virtual Joy-Con 1 nodes after exit, got {rem}"
    print("  PASS: zero lingering virtual devices")


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify BridgeConfig, BridgeService, and MainWindow GUI")
    parser.add_argument("--preview-dir", default=None, help="可选：保存 UI 渲染截图的目录")
    args = parser.parse_args()

    preview_dir = Path(args.preview_dir) if args.preview_dir else None
    test_config_roundtrip()
    test_liquid_glass_rounded_corners()
    test_steam_square_geometry()
    test_themed_tray_menu()
    test_bridge_service_hotswap_and_gui(preview_dir=preview_dir)
    test_ble_disconnect_guards_and_threading()
    test_win_ble_interval_optimizer()
    if env_bool("HYPERION_SKIP_HW_TESTS", False):
        print("[5/5] [SKIP] PnP device cleanup check (HYPERION_SKIP_HW_TESTS=1)")
    else:
        test_clean_shutdown()
    print("\nALL GUI VERIFICATION CHECKS PASSED!")


if __name__ == "__main__":
    main()
