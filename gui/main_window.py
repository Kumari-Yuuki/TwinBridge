"""Main Steam-Controller-Settings-inspired PyQt6 window and system tray integration."""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QEvent, QSize, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QAction, QCloseEvent, QColor, QDesktopServices, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from core import __version__
from core.bridge_service import BridgeService, BridgeSnapshot
from core.config_store import BridgeConfig
from core.device_cleanup import count_own_devices, is_admin
from core.runtime_paths import resolve_hidmaestro_assets, search_roots

from .steam_theme import (
    AmbientGlassRoot,
    AppearancePreviewCard,
    FloatingSidebarFrame,
    GlassChromeFrame,
    SteamCard,
    SteamSegmented,
    SteamSettingRow,
    SteamSlider,
    SteamToggle,
    ThemeTokens,
    ThemedTrayMenu,
    VALID_COLOR_MODES,
    VALID_GLASS_VARIANTS,
    VALID_UI_THEMES,
    _parse_color,
    build_app_icon,
    build_theme_stylesheet,
    get_theme_tokens,
    make_menu_icon,
    make_nav_icon,
    sync_windows_backdrop,
)
from .widgets_visualizer import ControllerDiagramWidget, ImuVisualizerWidget, StickScopeWidget
from .window_components import (
    _CrossfadeOverlay,
    _ModeCard,
    _SideStatusCard,
    _make_scroll_page,
    _relaunch_as_admin,
    _render_widget_layer,
)

_EXTRA_BTN_LABELS = [
    ("ls", "左摇杆按下 (L3)"),
    ("rs", "右摇杆按下 (R3)"),
    ("a", "Xbox A 键"),
    ("b", "Xbox B 键"),
    ("x", "Xbox X 键"),
    ("y", "Xbox Y 键"),
    ("lb", "左肩键 (LB)"),
    ("rb", "右肩键 (RB)"),
    ("none", "禁用"),
]


_NAV_DEFS = [
    ("overview", "1. 概览与模式", "概览与模式"),
    ("input", "2. 按键与输入测试", "输入测试"),
    ("calibration", "3. 摇杆与陀螺仪校准", "摇杆与体感"),
    ("rumble", "4. HD震动与按键映射", "震动与映射"),
    ("appearance", "5. 外观与皮肤", "外观与皮肤"),
    ("diagnostics", "6. 系统诊断与日志", "系统诊断"),
]

REPO_URL = "https://github.com/Kumari-Yuuki/TwinBridge"
ISSUES_URL = "https://github.com/Kumari-Yuuki/TwinBridge/issues"
SPONSOR_URL = "https://github.com/Kumari-Yuuki/TwinBridge#sponsor"
KOFI_URL = "https://ko-fi.com/kumariyuuki"


def _resolve_sponsor_asset(filename: str) -> Optional[Path]:
    for root in search_roots():
        cand = root / "assets" / filename
        if cand.is_file():
            return cand
    return None


class SponsorDialog(QDialog):
    """Theme-aware voluntary sponsorship dialog with Ko-fi & privacy-stripped QR codes."""

    def __init__(
        self,
        tokens: ThemeTokens,
        open_url,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._tokens = tokens
        self._open_url = open_url
        self.setWindowTitle("支持 TwinBridge")
        self.setModal(True)
        self.setMinimumWidth(460)

        win_radius = 14 if tokens.is_glass else 0
        card_radius = 12 if tokens.is_glass else 2
        btn_radius = 8 if tokens.is_glass else 2
        dlg_bg = "#1C2130" if (tokens.is_glass and tokens.is_dark) else (
            "#F3F6FB" if (tokens.is_glass and not tokens.is_dark) else tokens.bg_group
        )
        self.setStyleSheet(
            f"""
            QDialog {{
                background: {dlg_bg};
                color: {tokens.text_primary};
                border: 1px solid {tokens.card_border};
                border-radius: {win_radius}px;
            }}
            QLabel {{
                background: transparent;
                color: {tokens.text_primary};
            }}
            QFrame#QrTile {{
                background: #FFFFFF;
                border: 1px solid {tokens.card_border};
                border-radius: {card_radius}px;
            }}
            QPushButton[class="SteamPrimary"] {{
                background: {tokens.accent};
                color: #FFFFFF;
                border: 1px solid {tokens.accent};
                border-radius: {btn_radius}px;
                padding: 8px 16px;
                font-weight: 600;
            }}
            QPushButton[class="SteamPrimary"]:hover {{
                background: {tokens.accent_hover};
            }}
            QPushButton[class="SteamSecondary"] {{
                background: {tokens.bg_inset};
                color: {tokens.text_primary};
                border: 1px solid {tokens.card_border};
                border-radius: {btn_radius}px;
                padding: 8px 14px;
            }}
            QPushButton[class="SteamSecondary"]:hover {{
                background: {tokens.bg_hover};
            }}
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(14)

        title = QLabel("支持 TwinBridge ☕")
        title.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {tokens.text_primary};")
        root.addWidget(title)

        sub = QLabel(
            "TwinBridge 基于 GPL-3.0 完全免费开源。赞赏纯属自愿，全部功能始终免费开放；"
            "如果它帮到了你，欢迎扫码或通过 Ko-fi 支持后续维护。"
        )
        sub.setWordWrap(True)
        sub.setStyleSheet(f"font-size: 12px; color: {tokens.text_secondary};")
        root.addWidget(sub)

        qr_row = QHBoxLayout()
        qr_row.setSpacing(14)
        self.wechat_pixmap = self._add_qr_tile(qr_row, "sponsor-wechat.png", "微信支付")
        self.alipay_pixmap = self._add_qr_tile(qr_row, "sponsor-alipay.png", "支付宝")
        root.addLayout(qr_row)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        self.btn_kofi = QPushButton("Ko-fi 海外赞赏 ☕")
        self.btn_kofi.setProperty("class", "SteamPrimary")
        self.btn_kofi.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_kofi.setToolTip(KOFI_URL)
        self.btn_kofi.clicked.connect(lambda: self._open_url(KOFI_URL))

        self.btn_github_sponsor = QPushButton("GitHub 赞赏页")
        self.btn_github_sponsor.setProperty("class", "SteamSecondary")
        self.btn_github_sponsor.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_github_sponsor.setToolTip(SPONSOR_URL)
        self.btn_github_sponsor.clicked.connect(lambda: self._open_url(SPONSOR_URL))

        btn_close = QPushButton("关闭")
        btn_close.setProperty("class", "SteamSecondary")
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(self.accept)

        btns.addWidget(self.btn_kofi)
        btns.addWidget(self.btn_github_sponsor)
        btns.addStretch()
        btns.addWidget(btn_close)
        root.addLayout(btns)

    def _add_qr_tile(self, parent_layout: QHBoxLayout, filename: str, caption_text: str) -> QPixmap:
        tile = QFrame()
        tile.setObjectName("QrTile")
        tile_lay = QVBoxLayout(tile)
        tile_lay.setContentsMargins(12, 12, 12, 10)
        tile_lay.setSpacing(6)

        img_lbl = QLabel()
        img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        img_lbl.setFixedSize(172, 172)
        path = _resolve_sponsor_asset(filename)
        pm = QPixmap(str(path)) if path is not None else QPixmap()
        if not pm.isNull():
            img_lbl.setPixmap(
                pm.scaled(
                    168,
                    168,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        else:
            img_lbl.setText("未找到二维码")
            img_lbl.setStyleSheet("color: #6B7280; font-size: 12px;")

        cap = QLabel(caption_text)
        cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cap.setStyleSheet("color: #111827; font-size: 12.5px; font-weight: 600;")

        tile_lay.addWidget(img_lbl, alignment=Qt.AlignmentFlag.AlignCenter)
        tile_lay.addWidget(cap)
        parent_layout.addWidget(tile, stretch=1)
        return pm


class MainWindow(QMainWindow):
    """Dual-style (Steam Classic / Apple Liquid Glass macOS Tahoe HIG) PyQt6 control center."""

    _diagUpdated = pyqtSignal(dict)

    def __init__(self, service: BridgeService) -> None:
        super().__init__()
        self.service = service
        self._cfg: BridgeConfig = BridgeConfig(**vars(service.config)).sanitized()
        self._ui_theme: str = self._cfg.ui_theme if self._cfg.ui_theme in VALID_UI_THEMES else "steam"
        self._color_mode: str = self._cfg.color_mode if self._cfg.color_mode in VALID_COLOR_MODES else "dark"
        self._glass_variant: str = self._cfg.glass_variant if self._cfg.glass_variant in VALID_GLASS_VARIANTS else "clear"
        self._tokens: ThemeTokens = get_theme_tokens(self._ui_theme, self._color_mode, self._glass_variant)
        self._app_icon: QIcon = build_app_icon()
        self._force_quit = False
        self._last_log_seq = -1
        self._last_log_lines: list[str] = []
        self._last_hdr_mode_txt = ""
        self._last_hdr_side_state: dict[str, Optional[tuple]] = {"L": None, "R": None}
        self._last_hdr_side_txt: dict[str, str] = {"L": "", "R": ""}
        self._last_live_gyro: Optional[str] = None
        self._last_live_mouse: Optional[bool] = None
        self._last_vis_fp: Optional[tuple] = None
        self._last_nav_icon_key: Optional[tuple] = None
        self._diag_cache: Optional[dict] = None
        self._diag_busy = False
        self._diagUpdated.connect(self._apply_diagnostics_result)

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("TwinBridge")
        self.setWindowIcon(self._app_icon)
        self.resize(1180, 780)
        self.setMinimumSize(980, 660)

        self._root = AmbientGlassRoot(self._tokens)
        self.setCentralWidget(self._root)
        self._qss_keys: dict[int, tuple[str, bool, str]] = {}

        root_lay = QVBoxLayout(self._root)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        # Docked full-width header (Steam mode only)
        self._header_bar = self._build_header()
        root_lay.addWidget(self._header_bar)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self._nav_rail = self._build_sidebar()
        body.addWidget(self._nav_rail)

        # Right content column (hosts borderless macOS toolbar in Liquid Glass mode)
        self._content_col = QWidget()
        self._content_col.setObjectName("ContentCol")
        self._content_col.setStyleSheet("QWidget#ContentCol { background: transparent; }")
        content_lay = QVBoxLayout(self._content_col)
        content_lay.setContentsMargins(0, 0, 0, 0)
        content_lay.setSpacing(0)

        self._mac_toolbar = self._build_mac_toolbar()
        content_lay.addWidget(self._mac_toolbar)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_page_overview())
        self.stack.addWidget(self._build_page_input_test())
        self.stack.addWidget(self._build_page_calibration())
        self.stack.addWidget(self._build_page_rumble_mapping())
        self.stack.addWidget(self._build_page_appearance())
        self.stack.addWidget(self._build_page_diagnostics())
        content_lay.addWidget(self.stack, stretch=1)

        body.addWidget(self._content_col, stretch=1)
        root_lay.addLayout(body, stretch=1)

        self._page_overlay = _CrossfadeOverlay(self._content_col)
        self._root_overlay = _CrossfadeOverlay(self._root)
        self._token_widgets = [
            w
            for w in self.findChildren(QWidget)
            if w not in (self._root, self._header_bar, self._nav_rail)
            and callable(getattr(w, "apply_tokens", None))
        ]

        self._nav_buttons[0].setChecked(True)
        self._nav_rail.set_active_button(self._nav_buttons[0], animate=False)
        self._setup_tray()

        self._save_debounce = QTimer(self)
        self._save_debounce.setSingleShot(True)
        self._save_debounce.setInterval(250)
        self._save_debounce.timeout.connect(self.service.flush_config)

        self.apply_appearance(
            ui_theme=self._ui_theme,
            color_mode=self._color_mode,
            glass_variant=self._glass_variant,
            persist=False,
            animate=False,
        )

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_tick)
        self._update_timer_cadence()
        self._timer.start()
        self._on_tick()
        self._refresh_diagnostics_checks_async()

    def _build_header(self) -> GlassChromeFrame:
        bar = GlassChromeFrame(edge="bottom", theme=self._ui_theme)
        bar.setObjectName("HeaderBar")
        bar.setFixedHeight(60)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(18, 8, 18, 8)
        lay.setSpacing(10)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(self._app_icon.pixmap(32, 32))
        lay.addWidget(icon_lbl)

        title_box = QVBoxLayout()
        title_box.setSpacing(1)
        self._hdr_title = QLabel("TwinBridge 控制器中心")
        self._hdr_title.setObjectName("HdrTitle")
        self._hdr_sub = QLabel("官方 Joy-Con 2 & NYXI Hyperion 3 Ultra · 6轴IMU + HD震动2")
        self._hdr_sub.setObjectName("HdrSub")
        title_box.addWidget(self._hdr_title)
        title_box.addWidget(self._hdr_sub)
        lay.addLayout(title_box)
        lay.addStretch()

        self.hdr_mode_pill = QLabel("模式: Joy-Con 1")
        self.hdr_mode_pill.setObjectName("HdrModePill")
        self.hdr_l_pill = QLabel("L: 未连接")
        self.hdr_r_pill = QLabel("R: 未连接")

        if is_admin():
            self._admin_widget: QWidget = QLabel("🛡 管理员")
            self._admin_widget.setObjectName("AdminOkPill")
        else:
            btn = QPushButton("⚠ 管理员重启")
            btn.setObjectName("AdminWarnPill")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(_relaunch_as_admin)
            self._admin_widget = btn

        lay.addWidget(self.hdr_mode_pill)
        lay.addWidget(self.hdr_l_pill)
        lay.addWidget(self.hdr_r_pill)
        lay.addWidget(self._admin_widget)
        return bar

    def _build_mac_toolbar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("MacToolbar")
        bar.setFixedHeight(58)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(24, 14, 24, 4)
        lay.setSpacing(8)

        self._mac_title_lbl = QLabel("概览与模式")
        self._mac_title_lbl.setObjectName("MacTitle")
        lay.addWidget(self._mac_title_lbl)
        lay.addStretch()

        self._mac_mode_pill = QLabel("Joy-Con 1")
        self._mac_mode_pill.setObjectName("MacModePill")
        self._mac_l_pill = QLabel("L 待唤醒")
        self._mac_r_pill = QLabel("R 待唤醒")
        if is_admin():
            self._mac_admin_widget: QWidget = QLabel("管理员")
            self._mac_admin_widget.setObjectName("AdminOkPill")
        else:
            btn = QPushButton("提权重启")
            btn.setObjectName("AdminWarnPill")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(_relaunch_as_admin)
            self._mac_admin_widget = btn

        lay.addWidget(self._mac_mode_pill)
        lay.addWidget(self._mac_l_pill)
        lay.addWidget(self._mac_r_pill)
        lay.addWidget(self._mac_admin_widget)
        return bar

    def _build_sidebar(self) -> FloatingSidebarFrame:
        rail = FloatingSidebarFrame(self._tokens)
        rail.setFixedWidth(226)
        self._nav_rail_lay = QVBoxLayout(rail)
        self._nav_rail_lay.setContentsMargins(12, 16, 12, 14)
        self._nav_rail_lay.setSpacing(4)

        # Compact brand identity block shown inside floating sidebar in Liquid Glass mode
        self._sb_brand = QWidget()
        sb_bl = QHBoxLayout(self._sb_brand)
        sb_bl.setContentsMargins(8, 2, 8, 10)
        sb_bl.setSpacing(9)
        sb_ico = QLabel()
        sb_ico.setPixmap(self._app_icon.pixmap(26, 26))
        sb_txt = QVBoxLayout()
        sb_txt.setSpacing(0)
        self._sb_brand_title = QLabel("TwinBridge")
        self._sb_brand_title.setObjectName("SbBrandTitle")
        self._sb_brand_sub = QLabel("macOS Tahoe 风格")
        self._sb_brand_sub.setObjectName("SbBrandSub")
        sb_txt.addWidget(self._sb_brand_title)
        sb_txt.addWidget(self._sb_brand_sub)
        sb_bl.addWidget(sb_ico)
        sb_bl.addLayout(sb_txt, stretch=1)
        self._nav_rail_lay.addWidget(self._sb_brand)

        self._nav_sec_lbl = QLabel("控制器设置")
        self._nav_sec_lbl.setObjectName("NavSecLbl")
        self._nav_rail_lay.addWidget(self._nav_sec_lbl)

        self._nav_buttons: list[QPushButton] = []
        for idx, (icon_kind, steam_txt, _mac_txt) in enumerate(_NAV_DEFS):
            btn = QPushButton(steam_txt)
            btn.setObjectName("NavItem")
            btn.setCheckable(True)
            btn.setIconSize(QSize(17, 17))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _chk, i=idx: self.select_page(i, animate=True))
            self._nav_buttons.append(btn)
            self._nav_rail_lay.addWidget(btn)

        self._nav_rail_lay.addStretch()

        self._sb_footer = QWidget()
        self._sb_footer_lay = QVBoxLayout(self._sb_footer)
        self._sb_footer_lay.setContentsMargins(0, 0, 0, 0)
        self._sb_footer_lay.setSpacing(6)

        recal_btn = QPushButton("重置摇杆 / 零偏")
        recal_btn.setProperty("class", "SteamSecondary")
        recal_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        recal_btn.clicked.connect(self.service.recalibrate)
        self._sb_footer_lay.addWidget(recal_btn)

        quit_btn = QPushButton("安全断开并退出")
        quit_btn.setProperty("class", "SteamDanger")
        quit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        quit_btn.clicked.connect(self.quit_safely)
        self._sb_footer_lay.addWidget(quit_btn)
        self._nav_rail_lay.addWidget(self._sb_footer)
        return rail

    def showEvent(self, ev) -> None:
        super().showEvent(ev)
        dwm_ok = sync_windows_backdrop(int(self.winId()), self._tokens)
        self._root.set_dwm_active(dwm_ok)
        self._nav_rail.sync_pill_geometry()
        self._update_timer_cadence()

    def _update_timer_cadence(self) -> None:
        if not hasattr(self, "_timer"):
            return
        if not self.isVisible() or self.isMinimized():
            interval = 250
        elif self.stack.currentIndex() in (1, 2):
            interval = 16
        else:
            interval = 80
        if self._timer.interval() != interval:
            self._timer.setInterval(interval)

    def select_page(self, idx: int, animate: bool = False) -> None:
        if not (0 <= idx < self.stack.count()):
            return
        old_idx = self.stack.currentIndex()
        can_anim = bool(animate and self.isVisible() and idx != old_idx and self.stack.height() > 20)

        t = self._tokens
        bg_col = None if t.is_glass else QColor(t.bg_window)
        old_pm: Optional[QPixmap] = None
        if can_anim:
            if self._page_overlay.isVisible():
                old_pm = _render_widget_layer(
                    self._page_overlay,
                    flags=QWidget.RenderFlag.DrawWindowBackground | QWidget.RenderFlag.DrawChildren,
                    bg_color=bg_col,
                )
            else:
                old_w = self.stack.currentWidget()
                old_vp = old_w.viewport() if isinstance(old_w, QScrollArea) else old_w
                if old_vp is not None:
                    old_pm = _render_widget_layer(old_vp, bg_color=bg_col)

        qss_key = (t.ui_theme, t.is_dark, t.glass_variant)
        self._ensure_widget_qss(self.stack.widget(idx), build_theme_stylesheet(t), qss_key)

        self.stack.setCurrentIndex(idx)
        for i, b in enumerate(self._nav_buttons):
            b.setChecked(i == idx)
        self._mac_title_lbl.setText(_NAV_DEFS[idx][2])
        self._nav_rail.set_active_button(self._nav_buttons[idx], animate=animate)
        self._refresh_nav_icons()
        self._last_vis_fp = None
        self._update_timer_cadence()
        if idx == 5:
            self._refresh_diagnostics_checks_async()

        if can_anim and old_pm is not None:
            new_w = self.stack.currentWidget()
            new_vp = new_w.viewport() if isinstance(new_w, QScrollArea) else new_w
            if new_vp is not None:
                # Flush only non-painting polish/layout events so the new page never flashes before the overlay
                for ev_type in (QEvent.Type.PolishRequest, QEvent.Type.Polish, QEvent.Type.LayoutRequest):
                    QApplication.sendPostedEvents(None, int(ev_type))
                if isinstance(new_w, QScrollArea) and new_w.widget() is not None:
                    inner = new_w.widget()
                    if inner.layout() is not None:
                        inner.layout().activate()
                if new_w.layout() is not None:
                    new_w.layout().activate()
                QApplication.sendPostedEvents(None, int(QEvent.Type.LayoutRequest))
                new_pm = _render_widget_layer(new_vp, bg_color=bg_col)
                if t.is_glass:
                    direction = 1.0 if idx > old_idx else -1.0
                    self._page_overlay.start_transition(
                        old_pm,
                        new_pm,
                        self.stack.geometry(),
                        duration_ms=165,
                        slide_px=6.0 * direction,
                        hide_widget=new_vp,
                        bg_color=None,
                        opaque_crossfade=False,
                    )
                else:
                    self._page_overlay.start_transition(
                        old_pm,
                        new_pm,
                        self.stack.geometry(),
                        duration_ms=145,
                        slide_px=0.0,
                        hide_widget=new_vp,
                        bg_color=bg_col,
                        opaque_crossfade=True,
                    )

    def _refresh_nav_icons(self) -> None:
        t = self._tokens
        cur = self.stack.currentIndex()
        key = (cur, t.is_glass, t.accent, t.text_secondary)
        if key == self._last_nav_icon_key:
            return
        self._last_nav_icon_key = key
        for i, btn in enumerate(self._nav_buttons):
            kind, steam_txt, mac_txt = _NAV_DEFS[i]
            btn.setText(mac_txt if t.is_glass else steam_txt)
            if t.is_glass:
                icon_col = QColor(t.accent) if i == cur else QColor(t.text_secondary)
                btn.setIcon(make_nav_icon(kind, icon_col, 17))
            else:
                btn.setIcon(QIcon())

    def _build_page_overview(self) -> QScrollArea:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 24)
        lay.setSpacing(16)

        # Left & Right BLE status cards
        cards_row = QHBoxLayout()
        cards_row.setSpacing(14)
        self.side_card_l = _SideStatusCard("L", "#00C3E3")
        self.side_card_r = _SideStatusCard("R", "#FF5440")
        cards_row.addWidget(self.side_card_l)
        cards_row.addWidget(self.side_card_r)
        lay.addLayout(cards_row)

        # Mode switcher
        mode_card = SteamCard(
            "虚拟输出模式切换 (Steam / 原生模拟)",
            "支持在线无缝热切换：无需关闭窗口或重连蓝牙即可在 Joy-Con (L/R) 与 Xbox 360 Pro 间切换。",
        )
        mode_row = QHBoxLayout()
        mode_row.setSpacing(14)

        self.mode_card_jc1 = _ModeCard(
            "joycon1",
            "HIDMaestro · VID 057E / PID 2006·2007",
            "Nintendo Switch Joy-Con (L/R) 原生模式",
            [
                "模拟两只独立真机描述符 Joy-Con 1 (170B)，Steam 自动组合为 Joy-Con (L/R)",
                "viiper 摇杆标定：中心 2048 / 行程 2047 / 物理拉伸 900 / 死区 96",
                "完整 6 轴 IMU (SDL 全 6 个传感器可用) + HD 震动 2，适合 Steam / 模拟器",
            ],
        )
        self.mode_card_xbox = _ModeCard(
            "xbox",
            "ViGEmBus Pro · XInput 增强",
            "Xbox 360 Pro 增强模式",
            [
                "兼容几乎所有 PC/Steam 游戏，无需额外配置即可直接开玩",
                "独家 3 子帧 HD 震动 2 左右立体声合成 + 2D 真正圆形摇杆死区",
                "支持 C 键体感瞄准 (off/ads/always)、C+R 光学鼠标、Capture 截图、SR 连发",
            ],
        )
        self.mode_card_jc1.clicked.connect(self._on_mode_requested)
        self.mode_card_xbox.clicked.connect(self._on_mode_requested)
        mode_row.addWidget(self.mode_card_jc1)
        mode_row.addWidget(self.mode_card_xbox)
        mode_card.body_layout.addLayout(mode_row)

        self.backend_err_banner = QLabel()
        self.backend_err_banner.setObjectName("BackendErrBanner")
        self.backend_err_banner.setWordWrap(True)
        self.backend_err_banner.setVisible(False)
        mode_card.body_layout.addWidget(self.backend_err_banner)
        lay.addWidget(mode_card)

        # Quick actions & pairing guide
        guide = SteamCard("连接说明与快捷操作")
        self._guide_tip_lbl = QLabel(
            "1. 官方 Joy-Con 2 请长按滑轨内侧 SYNC 键 3 秒至跑马灯闪烁；NYXI Hyperion 3 Ultra 轻按任意键唤醒即可自动连接；\n"
            "2. 本程序只建立轻量 GATT 通信，绝不发送 0x15 覆写配对信息，原本配对好的 Switch 2 主机可随时无缝切回；\n"
            "3. Xbox 模式下快捷键：短按 C 键循环体感瞄准，按住 C + R 开关桌面光学鼠标，截图键映射为 Steam F12。"
        )
        self._guide_tip_lbl.setObjectName("GuideTip")
        self._guide_tip_lbl.setWordWrap(True)
        guide.body_layout.addWidget(self._guide_tip_lbl)
        guide.body_layout.addSpacing(4)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 6, 0, 6)
        btn_row.setSpacing(10)
        b_recal = QPushButton("立即归零摇杆与陀螺仪")
        b_recal.setProperty("class", "SteamPrimary")
        b_recal.setCursor(Qt.CursorShape.PointingHandCursor)
        b_recal.clicked.connect(self.service.recalibrate)
        b_rumble = QPushButton("测试双侧 HD 震动")
        b_rumble.setProperty("class", "SteamSecondary")
        b_rumble.setCursor(Qt.CursorShape.PointingHandCursor)
        b_rumble.clicked.connect(lambda: self.service.test_rumble("stereo"))
        b_disc = QPushButton("断开当前蓝牙手柄")
        b_disc.setProperty("class", "SteamSecondary")
        b_disc.setCursor(Qt.CursorShape.PointingHandCursor)
        b_disc.clicked.connect(self.service.disconnect_ble)
        btn_row.addWidget(b_recal)
        btn_row.addWidget(b_rumble)
        btn_row.addWidget(b_disc)
        btn_row.addStretch()

        self._guide_sep = QFrame()
        self._guide_sep.setObjectName("GuideSep")
        self._guide_sep.setFixedHeight(1)
        guide.body_layout.addWidget(self._guide_sep)
        guide.body_layout.addLayout(btn_row)

        self.tg_sync_ble_rate = SteamToggle(self._cfg.sync_ble_rate)
        self.tg_sync_ble_rate.toggled.connect(self._sync_config_from_controls)
        guide.body_layout.addWidget(
            SteamSettingRow(
                "左右手柄回报率同步锁定（推荐开启）",
                "开启后自动将左右手柄对齐到相同 BLE 连接间隔（15ms / ~67Hz），保证双手手感一致；关闭后左手可独立跑原生 10ms (100Hz)",
                self.tg_sync_ble_rate,
            )
        )
        lay.addWidget(guide)

        lay.addStretch()
        return _make_scroll_page(page)

    def _build_page_input_test(self) -> QScrollArea:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 24)
        lay.setSpacing(14)

        diag_card = SteamCard(
            "设备输入与按键实时测试",
            "按下手柄任意键、肩键、背键 (GL/GR)、侧键 (SL/SR) 或拨动摇杆，下方矢量图示将实时点亮。",
        )
        self.diagram_widget = ControllerDiagramWidget()
        diag_card.body_layout.addWidget(self.diagram_widget)
        lay.addWidget(diag_card)

        scope_card = SteamCard("双摇杆输出监视器 (橙圈=原始12位读数, 蓝/红实心点=校准后输出)")
        self.scope_test = StickScopeWidget(compact=False)
        scope_card.body_layout.addWidget(self.scope_test)
        lay.addWidget(scope_card)

        lay.addStretch()
        return _make_scroll_page(page)

    def _build_page_calibration(self) -> QScrollArea:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 24)
        lay.setSpacing(14)

        cal_card = SteamCard(
            "摇杆行程与死区标定",
            "所有滑块修改都会即时应用到底层驱动并自动保存到 config.json。",
        )
        self.scope_cal = StickScopeWidget(compact=True)
        cal_card.body_layout.addWidget(self.scope_cal)

        self.sl_phys_travel = SteamSlider(500, 1600, 10, self._cfg.phys_travel, 900, lambda v: f"{int(round(v))} LSB")
        self.sl_jc1_deadband = SteamSlider(0, 400, 4, self._cfg.stick_deadband, 96, lambda v: f"{int(round(v))} LSB")
        self.sl_xbox_deadzone = SteamSlider(0.0, 0.30, 0.01, self._cfg.deadzone, 0.02, lambda v: f"{v:.2f}")
        self.sl_xbox_curve = SteamSlider(0.50, 2.20, 0.05, self._cfg.response_curve, 1.00, lambda v: f"{v:.2f}")

        for sl in (self.sl_phys_travel, self.sl_jc1_deadband, self.sl_xbox_deadzone, self.sl_xbox_curve):
            sl.valueChangedFloat.connect(self._sync_config_from_slider)

        cal_card.body_layout.addWidget(
            SteamSettingRow("物理行程标定 (phys_travel)", "双模式通用：严格按设定行程缩放至 100% 满幅（默认 900；调小如 750 摇杆更灵敏）", self.sl_phys_travel)
        )
        cal_card.body_layout.addWidget(
            SteamSettingRow("Joy-Con 1 中心死区 (12-bit LSB)", "viiper 方案默认 96；若完全无漂移可调小至 48", self.sl_jc1_deadband)
        )
        cal_card.body_layout.addWidget(
            SteamSettingRow("Xbox 2D 圆形径向死区", "真圆形极坐标死区，避免十字方向吸附，推荐 0.02（0.00 为零软件死区）", self.sl_xbox_deadzone)
        )
        cal_card.body_layout.addWidget(
            SteamSettingRow("Xbox 摇杆响应曲线指数 (Gamma)", "1.00=线性，>1.00 中心更细腻，适合 FPS 精准微调", self.sl_xbox_curve)
        )

        recal_btn = QPushButton("立即重新捕获静止中心与陀螺仪零偏")
        recal_btn.setProperty("class", "SteamPrimary")
        recal_btn.clicked.connect(self.service.recalibrate)
        cal_card.body_layout.addWidget(recal_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(cal_card)

        imu_card = SteamCard(
            "6 轴 IMU 传感器监视与 Xbox 体感瞄准",
            "Joy-Con 1 模式下原生直通 6 轴数据到 Steam/SDL；Xbox 模式下支持体感映射右摇杆或桌面鼠标。",
        )
        self.imu_widget = ImuVisualizerWidget()
        imu_card.body_layout.addWidget(self.imu_widget)

        self.seg_gyro_mode = SteamSegmented([("off", "关闭"), ("ads", "仅 ZL 开镜"), ("always", "常开")], self._cfg.gyro_aim)
        self.seg_gyro_target = SteamSegmented([("stick", "映射右摇杆"), ("mouse", "桌面相对鼠标")], self._cfg.gyro_target)
        self.sl_gyro_sens = SteamSlider(0.5, 8.0, 0.1, self._cfg.gyro_sens, 2.5, lambda v: f"{v:.1f}x")
        self.sl_gyro_anti_dz = SteamSlider(0.0, 0.35, 0.01, self._cfg.gyro_anti_deadzone, 0.14, lambda v: f"{v:.2f}")

        self.seg_gyro_mode.choiceChanged.connect(self._sync_config_from_controls)
        self.seg_gyro_target.choiceChanged.connect(self._sync_config_from_controls)
        self.sl_gyro_sens.valueChangedFloat.connect(self._sync_config_from_slider)
        self.sl_gyro_anti_dz.valueChangedFloat.connect(self._sync_config_from_slider)

        imu_card.body_layout.addWidget(
            SteamSettingRow("Xbox 体感瞄准模式 (手柄短按 C 键可切换)", "支持随时在手柄上通过 C 键切换并触发触觉点击提示", self.seg_gyro_mode)
        )
        imu_card.body_layout.addWidget(
            SteamSettingRow("Xbox 体感输出目标", "映射右摇杆兼容所有手柄游戏；桌面相对鼠标适合直接射击/桌面", self.seg_gyro_target)
        )
        imu_card.body_layout.addWidget(
            SteamSettingRow("体感瞄准灵敏度", "数值越大转动视角越快（默认 2.5x）", self.sl_gyro_sens)
        )
        imu_card.body_layout.addWidget(
            SteamSettingRow("右摇杆反死区 (Anti-Deadzone)", "抵消游戏内置摇杆死区，提升体感小幅度瞄准跟手度", self.sl_gyro_anti_dz)
        )
        lay.addWidget(imu_card)

        lay.addStretch()
        return _make_scroll_page(page)

    def _build_page_rumble_mapping(self) -> QScrollArea:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 24)
        lay.setSpacing(14)

        rumble_card = SteamCard(
            "HD 震动 2 测试工作室 & 触觉合成",
            "GATT 0x0012 3 子帧高刷新 HD 震动引擎；Xbox 模式下支持将双马达信号升频为立体声瞬态冲击。",
        )
        self.tg_rumble = SteamToggle(self._cfg.enable_rumble)
        self.tg_rumble.toggled.connect(self._sync_config_from_controls)
        rumble_card.body_layout.addWidget(
            SteamSettingRow("全局启用 HD 震动 2 反馈", "关闭后将主动发送零振幅制动帧并静音 LRA", self.tg_rumble)
        )

        self.seg_xbox_rumble = SteamSegmented(
            [("hd_stereo", "左右分频立体声"), ("hd_mono", "双频混合"), ("basic", "基础低频")],
            self._cfg.xbox_rumble_mode,
        )
        self.seg_xbox_rumble.choiceChanged.connect(self._sync_config_from_controls)
        rumble_card.body_layout.addWidget(
            SteamSettingRow("Xbox 震动合成算法", "hd_stereo：左重低频浑厚冲击 / 右高频清脆纹理 + 12ms 瞬态击发", self.seg_xbox_rumble)
        )

        test_row = QHBoxLayout()
        test_row.setSpacing(10)
        for kind, text in (
            ("left", "左手柄 HD 脉冲"),
            ("right", "右手柄 HD 脉冲"),
            ("stereo", "双侧立体声瞬态冲击"),
            ("click", "LRA 清脆点击Cue"),
        ):
            b = QPushButton(text)
            b.setProperty("class", "SteamSecondary")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c, k=kind: self.service.test_rumble(k))
            test_row.addWidget(b)
        test_row.addStretch()
        rumble_card.body_layout.addLayout(test_row)
        lay.addWidget(rumble_card)

        map_card = SteamCard(
            "Xbox 模式按键布局、光学鼠标与背键映射",
            "以下设置在 Xbox 360 Pro 模式下即时生效；Joy-Con 1 模式保持 Switch 原生键值透传。",
        )
        self.seg_layout = SteamSegmented(
            [("xbox", "Xbox 物理位置 (下=A, 右=B)"), ("nintendo", "任天堂文字 (A=A, B=B)")],
            "nintendo" if self._cfg.nintendo_layout else "xbox",
        )
        self.seg_layout.choiceChanged.connect(self._sync_config_from_controls)
        map_card.body_layout.addWidget(
            SteamSettingRow("ABXY 键位映射规则", "推荐默认 Xbox 物理位置以保持菜单确认/返回手感一致", self.seg_layout)
        )

        self.cb_gl_map = QComboBox()
        self.cb_gr_map = QComboBox()
        for code, label in _EXTRA_BTN_LABELS:
            self.cb_gl_map.addItem(label, code)
            self.cb_gr_map.addItem(label, code)
        self.cb_gl_map.setCurrentIndex(max(0, self.cb_gl_map.findData(self._cfg.gl_map)))
        self.cb_gr_map.setCurrentIndex(max(0, self.cb_gr_map.findData(self._cfg.gr_map)))
        self.cb_gl_map.currentIndexChanged.connect(self._sync_config_from_controls)
        self.cb_gr_map.currentIndexChanged.connect(self._sync_config_from_controls)

        map_card.body_layout.addWidget(
            SteamSettingRow("GL 左背键自定义映射", "仅支持独立背键报文的官方 Switch 2 握把/Pro 生效；NYXI Hyperion 3 Ultra 请用手柄板载 T + GL 或 KeyLinker 映射", self.cb_gl_map)
        )
        map_card.body_layout.addWidget(
            SteamSettingRow("GR 右背键自定义映射", "仅独立背键报文生效（体感常开时兼作暂停键）；NYXI Hyperion 3 Ultra 请用手柄板载 T + GR 或 KeyLinker 映射", self.cb_gr_map)
        )

        self.tg_optical_mouse = SteamToggle(self._cfg.optical_mouse)
        self.tg_optical_mouse.toggled.connect(self._sync_config_from_controls)
        self.sl_mouse_sens = SteamSlider(0.10, 2.00, 0.05, self._cfg.optical_mouse_sens, 0.45, lambda v: f"{v:.2f}x")
        self.sl_mouse_sens.valueChangedFloat.connect(self._sync_config_from_slider)

        map_card.body_layout.addWidget(
            SteamSettingRow("右手光学鼠标模式 (手柄按 C+R 快速开关)", "开启后右手柄滑桌面即控制光标，R=左键 / ZR=右键 / R3=中键 / 右摇杆=滚轮", self.tg_optical_mouse)
        )
        map_card.body_layout.addWidget(
            SteamSettingRow("光学鼠标指针灵敏度", "控制光学传感器相对位移到桌面像素的倍率", self.sl_mouse_sens)
        )

        self.tg_sr_turbo = SteamToggle(self._cfg.sr_turbo)
        self.tg_sr_turbo.toggled.connect(self._sync_config_from_controls)
        map_card.body_layout.addWidget(
            SteamSettingRow("SR 侧键 15Hz 按住连发 (Hold-Turbo)", "按住任一侧 SR 键时，同步按下的动作/肩键/扳机自动 15Hz 连发", self.tg_sr_turbo)
        )
        lay.addWidget(map_card)

        lay.addStretch()
        return _make_scroll_page(page)

    def _build_page_appearance(self) -> QScrollArea:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 16, 24, 24)
        lay.setSpacing(14)

        style_card = SteamCard(
            "界面设计语言",
            "两种风格拥有各自完整的布局结构、控件质感与圆角体系，切换后立即生效并自动保存。",
        )
        s_row = QHBoxLayout()
        s_row.setSpacing(12)
        self.card_style_glass = AppearancePreviewCard(
            "liquid_glass",
            "Apple 液态玻璃",
            "macOS Tahoe 26 规范：悬浮玻璃侧栏 + 分组列表 + 零玻璃叠玻璃",
            "style_glass",
        )
        self.card_style_steam = AppearancePreviewCard(
            "steam",
            "Steam 经典",
            "Big Picture 控制器中心：停靠式顶栏与侧栏，高对比卡片布局",
            "style_steam",
        )
        self.card_style_glass.clicked.connect(lambda k: self.apply_appearance(ui_theme=k, persist=True, animate=True))
        self.card_style_steam.clicked.connect(lambda k: self.apply_appearance(ui_theme=k, persist=True, animate=True))
        s_row.addWidget(self.card_style_glass)
        s_row.addWidget(self.card_style_steam)
        style_card.body_layout.addLayout(s_row)
        lay.addWidget(style_card)

        mode_card = SteamCard(
            "明暗外观",
            "深色与浅色外观同时适用于「Apple 液态玻璃」与「Steam 经典」两种风格，并同步 Windows 标题栏。",
        )
        m_row = QHBoxLayout()
        m_row.setSpacing(12)
        self.card_mode_light = AppearancePreviewCard(
            "light", "浅色模式", "日光浅灰画布与白色分组面板", "mode_light"
        )
        self.card_mode_dark = AppearancePreviewCard(
            "dark", "深色模式", "低眩光中性石墨暗色画布", "mode_dark"
        )
        self.card_mode_sys = AppearancePreviewCard(
            "system", "跟随系统", "自动读取 Windows 应用明暗偏好", "mode_system"
        )
        for c in (self.card_mode_light, self.card_mode_dark, self.card_mode_sys):
            c.clicked.connect(lambda k: self.apply_appearance(color_mode=k, persist=True, animate=True))
            m_row.addWidget(c)
        mode_card.body_layout.addLayout(m_row)
        lay.addWidget(mode_card)

        mat_card = SteamCard(
            "液态玻璃材质",
            "对应 macOS Tahoe 26.1「系统设置 → 外观 → 液态玻璃」中的 Clear / Tinted 选项。",
        )
        self.seg_glass_variant = SteamSegmented(
            [("clear", "通透 (Clear)"), ("tinted", "柔和对比 (Tinted)")],
            self._glass_variant,
        )
        self.seg_glass_variant.choiceChanged.connect(
            lambda k: self.apply_appearance(glass_variant=k, persist=True, animate=True)
        )
        mat_card.body_layout.addWidget(
            SteamSettingRow(
                "悬浮侧栏玻璃不透明度",
                "通透模式保留更多背景光晕折射；柔和对比模式提高侧栏文字对比度",
                self.seg_glass_variant,
            )
        )
        self._appearance_summary_lbl = QLabel("")
        self._appearance_summary_lbl.setObjectName("AppearanceSummary")
        mat_card.body_layout.addWidget(
            SteamSettingRow(
                "当前生效配置",
                "实时解析后的界面语言、明暗极性与材质档位",
                self._appearance_summary_lbl,
            )
        )
        lay.addWidget(mat_card)

        lay.addStretch()
        return _make_scroll_page(page)

    def _build_page_diagnostics(self) -> QScrollArea:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 24)
        lay.setSpacing(14)

        env_card = SteamCard("Windows 环境与驱动组件自检")
        self.diag_labels: dict[str, QLabel] = {}
        for key, title in (
            ("admin", "Windows 管理员权限"),
            ("dotnet", "内置 .NET 10 运行时 & HIDMaestro (HmBridge)"),
            ("vigem", "ViGEmBus 虚拟总线客户端"),
            ("pnp", "当前虚拟 Joy-Con PnP 设备节点 (VID_057E&PID_2006/2007)"),
        ):
            val_lbl = QLabel("检测中...")
            val_lbl.setStyleSheet("font-weight: 700; color: #94A3B8;")
            self.diag_labels[key] = val_lbl
            env_card.body_layout.addWidget(SteamSettingRow(title, "", val_lbl))

        self.tg_tray = SteamToggle(self._cfg.minimize_to_tray)
        self.tg_tray.toggled.connect(self._sync_config_from_controls)
        env_card.body_layout.addWidget(
            SteamSettingRow("点击关闭按钮时最小化到系统托盘", "关闭后点击右上角 X 将立即安全清理并退出程序", self.tg_tray)
        )

        acts = QHBoxLayout()
        acts.setSpacing(10)
        b_refresh = QPushButton("刷新自检")
        b_refresh.setProperty("class", "SteamSecondary")
        b_refresh.clicked.connect(self._refresh_diagnostics_checks_async)
        b_vigem = QPushButton("一键安装 ViGEmBus 驱动（仅 Xbox 模式）")
        b_vigem.setProperty("class", "SteamSecondary")
        b_vigem.clicked.connect(self._on_install_vigembus)
        b_clean = QPushButton("一键清理残留虚拟手柄节点")
        b_clean.setProperty("class", "SteamDanger")
        b_clean.clicked.connect(self.service.cleanup_ghost_devices_async)
        acts.addWidget(b_refresh)
        acts.addWidget(b_vigem)
        acts.addWidget(b_clean)
        acts.addStretch()
        env_card.body_layout.addLayout(acts)
        lay.addWidget(env_card)

        log_card = SteamCard("实时运行日志")
        self.log_console = QPlainTextEdit()
        self.log_console.setObjectName("LogConsole")
        self.log_console.setReadOnly(True)
        self.log_console.setMinimumHeight(240)
        log_card.body_layout.addWidget(self.log_console)

        log_btns = QHBoxLayout()
        b_clr = QPushButton("清空日志")
        b_clr.setProperty("class", "SteamSecondary")
        b_clr.clicked.connect(self.service.clear_logs)
        b_copy = QPushButton("复制日志")
        b_copy.setProperty("class", "SteamSecondary")
        b_copy.clicked.connect(lambda: QApplication.clipboard().setText(self.log_console.toPlainText()))
        log_btns.addWidget(b_clr)
        log_btns.addWidget(b_copy)
        log_btns.addStretch()
        log_card.body_layout.addLayout(log_btns)
        lay.addWidget(log_card)

        self.about_card = SteamCard(
            "关于 TwinBridge",
            "原生 Windows 10/11 蓝牙 LE 分体手柄桥接工具 · 基于 GPL-3.0 协议免费开源",
        )
        license_badge = QLabel("GPL-3.0")
        license_badge.setObjectName("ModeBadge")
        self.about_card.body_layout.addWidget(
            SteamSettingRow(
                f"TwinBridge v{__version__}",
                "开源免费软件。如果 TwinBridge 对你有帮助，欢迎给项目点 Star 或自愿赞赏支持持续维护。",
                license_badge,
            )
        )

        about_btns = QHBoxLayout()
        about_btns.setContentsMargins(0, 4, 0, 0)
        about_btns.setSpacing(10)
        self.btn_about_repo = QPushButton("GitHub 主页")
        self.btn_about_repo.setProperty("class", "SteamSecondary")
        self.btn_about_repo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_about_repo.setToolTip(REPO_URL)
        self.btn_about_repo.clicked.connect(lambda: self._open_external_url(REPO_URL))

        self.btn_about_issues = QPushButton("反馈问题")
        self.btn_about_issues.setProperty("class", "SteamSecondary")
        self.btn_about_issues.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_about_issues.setToolTip(ISSUES_URL)
        self.btn_about_issues.clicked.connect(lambda: self._open_external_url(ISSUES_URL))

        self.btn_about_sponsor = QPushButton("支持项目 ☕")
        self.btn_about_sponsor.setProperty("class", "SteamSecondary")
        self.btn_about_sponsor.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_about_sponsor.setToolTip("查看微信支付 / 支付宝赞赏码与 Ko-fi 链接")
        self.btn_about_sponsor.clicked.connect(self._show_sponsor_dialog)

        about_btns.addWidget(self.btn_about_repo)
        about_btns.addWidget(self.btn_about_issues)
        about_btns.addWidget(self.btn_about_sponsor)
        about_btns.addStretch()
        self.about_card.body_layout.addLayout(about_btns)
        lay.addWidget(self.about_card)

        lay.addStretch()
        return _make_scroll_page(page)

    def _build_sponsor_dialog(self) -> SponsorDialog:
        return SponsorDialog(self._tokens, self._open_external_url, parent=self)

    def _show_sponsor_dialog(self) -> None:
        dlg = self._build_sponsor_dialog()
        dlg.exec()

    def _open_external_url(self, url: str) -> bool:
        ok = QDesktopServices.openUrl(QUrl(url))
        if not ok:
            self.service.append_log(f"[About] 无法打开外部链接: {url}")
        return ok

    def _collect_diagnostics_dict(self) -> dict:
        admin_ok = is_admin()
        try:
            dotnet_exe, hm_dll, _, _ = resolve_hidmaestro_assets()
            dotnet_res = (True, f"✓ 就绪 ({Path(dotnet_exe).name} / {Path(hm_dll).name})")
        except Exception as exc:
            dotnet_res = (False, f"✕ 缺失: {exc}")
        try:
            import vgamepad  # noqa: F401
            vigem_res = (True, "✓ ViGEmClient.dll 已加载")
        except Exception as exc:
            vigem_res = (False, f"✕ 不可用: {exc}")
        pnp_cnt = count_own_devices()
        return {"admin": admin_ok, "dotnet": dotnet_res, "vigem": vigem_res, "pnp": pnp_cnt}

    def _apply_diagnostics_result(self, res: dict) -> None:
        self._diag_busy = False
        self._diag_cache = res
        self._restyle_diagnostics_labels()

    def _restyle_diagnostics_labels(self) -> None:
        if "admin" not in self.diag_labels or self._diag_cache is None:
            return
        res = self._diag_cache
        t = self._tokens
        ok_fg = "#15803D" if (t.is_glass and not t.is_dark) else t.success
        warn_fg = "#92400E" if (t.is_glass and not t.is_dark) else t.warning
        if res["admin"]:
            self.diag_labels["admin"].setText("✓ 已激活 (Administrator)")
            self.diag_labels["admin"].setStyleSheet(f"color: {ok_fg}; font-weight: 700;")
        else:
            self.diag_labels["admin"].setText("✕ 非管理员（创建 Joy-Con 1 会触发 UAC）")
            self.diag_labels["admin"].setStyleSheet(f"color: {warn_fg}; font-weight: 700;")
        ok_dn, msg_dn = res["dotnet"]
        self.diag_labels["dotnet"].setText(msg_dn)
        self.diag_labels["dotnet"].setStyleSheet(f"color: {ok_fg if ok_dn else t.danger}; font-weight: 700;")
        ok_vg, msg_vg = res["vigem"]
        self.diag_labels["vigem"].setText(msg_vg)
        self.diag_labels["vigem"].setStyleSheet(f"color: {ok_fg if ok_vg else t.danger}; font-weight: 700;")
        cnt = int(res["pnp"])
        self.diag_labels["pnp"].setText(f"{cnt} 个节点")
        self.diag_labels["pnp"].setStyleSheet(
            f"color: {t.accent_text}; font-weight: 700;" if cnt > 0 else f"color: {t.text_secondary}; font-weight: 700;"
        )

    def _on_install_vigembus(self) -> None:
        url = "https://github.com/nefarius/ViGEmBus/releases/download/v1.22.0/ViGEmBus_1.22.0_x64_x86_arm64.exe"
        page_url = "https://github.com/nefarius/ViGEmBus/releases/tag/v1.22.0"
        dest = Path(tempfile.gettempdir()) / "ViGEmBus_1.22.0_x64_x86_arm64.exe"

        def _work() -> None:
            try:
                if not (dest.exists() and dest.stat().st_size > 1_000_000):
                    self.service.append_log("[ViGEmBus] 正在下载官方驱动安装包 v1.22.0 ...")
                    req = urllib.request.Request(url, headers={"User-Agent": "TwinBridge-Installer"})
                    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as out:
                        while True:
                            chunk = resp.read(65536)
                            if not chunk:
                                break
                            out.write(chunk)
                self.service.append_log(f"[ViGEmBus] 下载完成，正在启动安装向导: {dest}")
                os.startfile(str(dest))
            except Exception as exc:
                self.service.append_log(f"[ViGEmBus] 自动下载失败 ({exc})，已为你打开官方发布页...")
                try:
                    os.startfile(page_url)
                except Exception:
                    pass

        threading.Thread(target=_work, daemon=True, name="install-vigembus").start()

    def _refresh_diagnostics_checks_async(self) -> None:
        if self._diag_busy:
            return
        self._diag_busy = True

        def _work() -> None:
            res = self._collect_diagnostics_dict()
            try:
                self._diagUpdated.emit(res)
            except RuntimeError:
                pass

        threading.Thread(target=_work, daemon=True, name="diag-checks").start()

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(self._app_icon, self)
        self.tray.setToolTip("TwinBridge — 分体蓝牙手柄桥接工具")
        menu = ThemedTrayMenu(self._tokens, self)
        self._tray_menu = menu
        self._last_tray_state_key: Optional[tuple] = None

        act_show = QAction("显示主界面", self)
        act_jc1 = QAction("切换到 Joy-Con (L/R) 模式", self)
        act_xb = QAction("切换到 Xbox 360 Pro 模式", self)
        act_rumble = QAction("测试双侧 HD 震动", self)
        act_quit = QAction("安全清理并退出", self)

        act_show.triggered.connect(self._restore_from_tray)
        act_jc1.triggered.connect(lambda: self._on_mode_requested("joycon1"))
        act_xb.triggered.connect(lambda: self._on_mode_requested("xbox"))
        act_rumble.triggered.connect(lambda: self.service.test_rumble("stereo"))
        act_quit.triggered.connect(self.quit_safely)

        menu.addAction(act_show)
        menu.addSeparator()
        menu.addAction(act_jc1)
        menu.addAction(act_xb)
        menu.addSeparator()
        act_theme_steam = QAction("皮肤：Steam 经典", self)
        act_theme_glass = QAction("皮肤：Apple 液态玻璃", self)
        act_mode_light = QAction("外观：浅色模式", self)
        act_mode_dark = QAction("外观：深色模式", self)
        act_mode_sys = QAction("外观：跟随系统", self)
        act_theme_steam.triggered.connect(lambda: self.apply_appearance(ui_theme="steam", persist=True, animate=True))
        act_theme_glass.triggered.connect(lambda: self.apply_appearance(ui_theme="liquid_glass", persist=True, animate=True))
        act_mode_light.triggered.connect(lambda: self.apply_appearance(color_mode="light", persist=True, animate=True))
        act_mode_dark.triggered.connect(lambda: self.apply_appearance(color_mode="dark", persist=True, animate=True))
        act_mode_sys.triggered.connect(lambda: self.apply_appearance(color_mode="system", persist=True, animate=True))
        menu.addAction(act_theme_glass)
        menu.addAction(act_theme_steam)
        menu.addAction(act_mode_light)
        menu.addAction(act_mode_dark)
        menu.addAction(act_mode_sys)
        menu.addSeparator()
        menu.addAction(act_rumble)
        menu.addSeparator()
        menu.addAction(act_quit)

        self._tray_act_show = act_show
        self._tray_mode_acts = {"joycon1": act_jc1, "xbox": act_xb}
        self._tray_theme_acts = {"liquid_glass": act_theme_glass, "steam": act_theme_steam}
        self._tray_color_acts = {"light": act_mode_light, "dark": act_mode_dark, "system": act_mode_sys}
        self._tray_act_rumble = act_rumble
        self._tray_act_quit = act_quit

        menu.aboutToShow.connect(self._on_tray_about_to_show)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _refresh_tray_menu_state(self, mode: Optional[str] = None) -> None:
        if not hasattr(self, "_tray_menu"):
            return
        cur_mode = mode if mode is not None else self.service.get_snapshot(include_logs=False).mode
        t = self._tokens
        state_key = (cur_mode, t.ui_theme, t.is_dark, t.glass_variant, self._color_mode)
        if state_key == self._last_tray_state_key:
            return
        self._last_tray_state_key = state_key
        white = QColor("#FFFFFF")
        accent = QColor(t.accent)
        ico_check = make_menu_icon("check", accent, white)
        ico_blank = make_menu_icon("blank", accent, white)
        self._tray_act_show.setIcon(make_menu_icon("window", QColor(t.text_primary), white))
        for key, act in self._tray_mode_acts.items():
            act.setIcon(ico_check if cur_mode == key else ico_blank)
        for key, act in self._tray_theme_acts.items():
            act.setIcon(ico_check if self._ui_theme == key else ico_blank)
        for key, act in self._tray_color_acts.items():
            act.setIcon(ico_check if self._color_mode == key else ico_blank)
        self._tray_act_rumble.setIcon(make_menu_icon("rumble", QColor(t.text_secondary), white))
        self._tray_act_quit.setIcon(make_menu_icon("power", QColor(t.danger), white))

    def _on_tray_about_to_show(self) -> None:
        qss_key = (self._tokens.ui_theme, self._tokens.is_dark, self._tokens.glass_variant)
        self._ensure_widget_qss(self._tray_menu, build_theme_stylesheet(self._tokens), qss_key)
        self._refresh_tray_menu_state()
        self._tray_menu.sync_backdrop()
        self._tray_menu.adjustSize()

    def _restore_from_tray(self) -> None:
        self.showNormal()
        self.activateWindow()
        self.raise_()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._restore_from_tray()

    def _ensure_widget_qss(
        self,
        widget: Optional[QWidget],
        qss: str,
        qss_key: tuple[str, bool, str],
    ) -> None:
        if widget is None:
            return
        wid = id(widget)
        if self._qss_keys.get(wid) != qss_key:
            widget.setStyleSheet(qss)
            self._qss_keys[wid] = qss_key

    def apply_appearance(
        self,
        ui_theme: Optional[str] = None,
        color_mode: Optional[str] = None,
        glass_variant: Optional[str] = None,
        persist: bool = True,
        animate: bool = False,
    ) -> None:
        if ui_theme is not None and ui_theme in VALID_UI_THEMES:
            self._ui_theme = ui_theme
        if color_mode is not None and color_mode in VALID_COLOR_MODES:
            self._color_mode = color_mode
        if glass_variant is not None and glass_variant in VALID_GLASS_VARIANTS:
            self._glass_variant = glass_variant

        can_anim = bool(animate and self.isVisible() and self._root.height() > 20)
        old_pm = _render_widget_layer(self._root) if can_anim else None

        t = get_theme_tokens(self._ui_theme, self._color_mode, self._glass_variant)
        self._tokens = t
        style_title = "Apple 液态玻璃" if t.is_glass else "Steam 经典"
        pol_title = "深色" if t.is_dark else "浅色"

        self.setUpdatesEnabled(False)
        try:
            self.setWindowTitle(f"TwinBridge — {style_title} · {pol_title}")
            dwm_ok = sync_windows_backdrop(int(self.winId()), t)
            self._root.set_dwm_active(dwm_ok)

            # Dual architectural chrome: Steam docked top header vs macOS Tahoe floating sidebar + content title
            self._header_bar.setVisible(not t.is_glass)
            self._mac_toolbar.setVisible(t.is_glass)
            self._sb_brand.setVisible(t.is_glass)
            if t.is_glass:
                self._nav_rail.setFixedWidth(244)
                self._nav_rail_lay.setContentsMargins(22, 24, 22, 26)
                self._nav_rail_lay.setSpacing(4)
                self._sb_footer_lay.setContentsMargins(0, 0, 0, 0)
                self._nav_sec_lbl.setText("导航")
            else:
                self._nav_rail.setFixedWidth(215)
                self._nav_rail_lay.setContentsMargins(0, 14, 0, 14)
                self._nav_rail_lay.setSpacing(2)
                self._sb_footer_lay.setContentsMargins(12, 0, 12, 0)
                self._nav_sec_lbl.setText("控制器设置")

            qss = build_theme_stylesheet(t)
            qss_key = (t.ui_theme, t.is_dark, t.glass_variant)
            self._ensure_widget_qss(self._nav_rail, qss, qss_key)
            self._ensure_widget_qss(self._mac_toolbar if t.is_glass else self._header_bar, qss, qss_key)
            self._ensure_widget_qss(self.stack.currentWidget(), qss, qss_key)
            if hasattr(self, "_tray_menu"):
                self._tray_menu.apply_tokens(t)
                self._ensure_widget_qss(self._tray_menu, qss, qss_key)

            self._root.apply_tokens(t)
            self._header_bar.apply_tokens(t)
            self._nav_rail.apply_tokens(t)

            # Header / toolbar title text (styles come from consolidated top-level QSS)
            self._mac_title_lbl.setText(_NAV_DEFS[self.stack.currentIndex()][2])

            for w in self._token_widgets:
                w.apply_tokens(t)

            # Reset dirty-state caches so header/side pills pick up the new theme immediately
            self._last_hdr_side_state = {"L": None, "R": None}
            self._last_hdr_mode_txt = ""
            self._last_nav_icon_key = None
            self._last_vis_fp = None

            self.card_style_glass.set_selected(self._ui_theme == "liquid_glass", animate=animate)
            self.card_style_steam.set_selected(self._ui_theme == "steam", animate=animate)
            self.card_mode_light.set_selected(self._color_mode == "light", animate=animate)
            self.card_mode_dark.set_selected(self._color_mode == "dark", animate=animate)
            self.card_mode_sys.set_selected(self._color_mode == "system", animate=animate)
            self.seg_glass_variant.set_current(self._glass_variant, emit=False, animate=animate)
            self.seg_glass_variant.setEnabled(t.is_glass)
            g_txt = "通透 Clear" if self._glass_variant == "clear" else "柔和 Tinted"
            cm_txt = {"dark": "深色", "light": "浅色", "system": f"跟随系统 ({pol_title})"}[self._color_mode]
            self._appearance_summary_lbl.setText(f"{style_title} · {cm_txt}" + (f" · {g_txt}" if t.is_glass else ""))

            self._refresh_nav_icons()
            self._restyle_diagnostics_labels()
            snap = self.service.get_snapshot(include_logs=False)
            if hasattr(self, "_tray_menu"):
                self._refresh_tray_menu_state(mode=snap.mode)
            self._update_header(snap)
            self.side_card_l.update_side(snap.left)
            self.side_card_r.update_side(snap.right)
            self.mode_card_jc1.set_state(snap.mode == "joycon1", snap.backend_ready, snap.switching_mode)
            self.mode_card_xbox.set_state(snap.mode == "xbox", snap.backend_ready, snap.switching_mode)
            self._nav_rail_lay.activate()
            self._nav_rail.sync_pill_geometry()
        finally:
            self.setUpdatesEnabled(True)

        self.update()
        if can_anim and old_pm is not None:
            new_pm = _render_widget_layer(self._root)
            self._root_overlay.start_transition(
                old_pm,
                new_pm,
                self._root.rect(),
                duration_ms=190,
                slide_px=0.0,
            )

        if persist:
            changed = (
                self._cfg.ui_theme != self._ui_theme
                or self._cfg.color_mode != self._color_mode
                or self._cfg.glass_variant != self._glass_variant
            )
            if changed:
                self._cfg.ui_theme = self._ui_theme
                self._cfg.color_mode = self._color_mode
                self._cfg.glass_variant = self._glass_variant
                self.service.apply_config(self._cfg, persist_now=True)

    def _on_mode_requested(self, mode_key: str) -> None:
        self._cfg.mode = "joycon1" if mode_key == "joycon1" else "xbox"
        self.service.apply_config(self._cfg, persist_now=True)

    def _read_controls_into_cfg(self) -> None:
        self._cfg.phys_travel = int(round(self.sl_phys_travel.value_float()))
        self._cfg.stick_deadband = int(round(self.sl_jc1_deadband.value_float()))
        self._cfg.deadzone = float(self.sl_xbox_deadzone.value_float())
        self._cfg.response_curve = float(self.sl_xbox_curve.value_float())

        for key in ("off", "ads", "always"):
            if self.seg_gyro_mode._buttons[key].isChecked():
                self._cfg.gyro_aim = key
                break
        for key in ("stick", "mouse"):
            if self.seg_gyro_target._buttons[key].isChecked():
                self._cfg.gyro_target = key
                break
        self._cfg.gyro_sens = float(self.sl_gyro_sens.value_float())
        self._cfg.gyro_anti_deadzone = float(self.sl_gyro_anti_dz.value_float())

        self._cfg.enable_rumble = bool(self.tg_rumble.isChecked())
        for key in ("hd_stereo", "hd_mono", "basic"):
            if self.seg_xbox_rumble._buttons[key].isChecked():
                self._cfg.xbox_rumble_mode = key
                break
        self._cfg.nintendo_layout = bool(self.seg_layout._buttons["nintendo"].isChecked())
        self._cfg.gl_map = str(self.cb_gl_map.currentData() or "ls")
        self._cfg.gr_map = str(self.cb_gr_map.currentData() or "rs")
        self._cfg.optical_mouse = bool(self.tg_optical_mouse.isChecked())
        self._cfg.optical_mouse_sens = float(self.sl_mouse_sens.value_float())
        self._cfg.sr_turbo = bool(self.tg_sr_turbo.isChecked())
        self._cfg.sync_ble_rate = bool(self.tg_sync_ble_rate.isChecked())
        self._cfg.minimize_to_tray = bool(self.tg_tray.isChecked())

    def _sync_config_from_slider(self, *_args) -> None:
        self._read_controls_into_cfg()
        self.service.apply_config(self._cfg, persist_now=False)
        self._save_debounce.start()

    def _sync_config_from_controls(self, *_args) -> None:
        self._read_controls_into_cfg()
        self.service.apply_config(self._cfg, persist_now=True)

    def _on_tick(self) -> None:
        if not self.isVisible() or self.isMinimized():
            self._update_timer_cadence()
            return

        page_idx = self.stack.currentIndex()
        snap = self.service.get_snapshot(include_logs=(page_idx == 5), since_log_seq=self._last_log_seq)
        self._update_header(snap)

        # Sync live toggles triggered from physical controller chords (C / C+R) only when changed
        if snap.mode == "xbox":
            if snap.live_gyro_mode != self._last_live_gyro:
                self._last_live_gyro = snap.live_gyro_mode
                self._cfg.gyro_aim = snap.live_gyro_mode
                self.seg_gyro_mode.set_current(snap.live_gyro_mode, emit=False, animate=True)
            if snap.live_optical_mouse != self._last_live_mouse:
                self._last_live_mouse = snap.live_optical_mouse
                self._cfg.optical_mouse = snap.live_optical_mouse
                self.tg_optical_mouse.blockSignals(True)
                self.tg_optical_mouse.setChecked(snap.live_optical_mouse)
                self.tg_optical_mouse.blockSignals(False)

        if page_idx == 0:
            self.side_card_l.update_side(snap.left)
            self.side_card_r.update_side(snap.right)
            self.mode_card_jc1.set_state(snap.mode == "joycon1", snap.backend_ready, snap.switching_mode)
            self.mode_card_xbox.set_state(snap.mode == "xbox", snap.backend_ready, snap.switching_mode)
            if snap.backend_error:
                err_txt = f"后端提示：{snap.backend_error}"
                if self.backend_err_banner.text() != err_txt:
                    self.backend_err_banner.setText(err_txt)
                if not self.backend_err_banner.isVisible():
                    self.backend_err_banner.setVisible(True)
            elif self.backend_err_banner.isVisible():
                self.backend_err_banner.setVisible(False)
        elif page_idx == 1:
            dz = (self._cfg.stick_deadband / float(self._cfg.phys_travel)) if snap.mode == "joycon1" else self._cfg.deadzone
            fp = (
                1,
                snap.left.raw_x, snap.left.raw_y, round(snap.left.out_x, 3), round(snap.left.out_y, 3),
                snap.right.raw_x, snap.right.raw_y, round(snap.right.out_x, 3), round(snap.right.out_y, 3),
                snap.right.mouse_dx, snap.right.mouse_dy,
                snap.left.buttons, snap.right.buttons,
                snap.left.connected, snap.right.connected,
                snap.mode, round(dz, 4), self._cfg.phys_travel, self._cfg.nintendo_layout,
                snap.live_optical_mouse,
            )
            if fp != self._last_vis_fp:
                self._last_vis_fp = fp
                self.diagram_widget.update_snapshot(snap, self._cfg.nintendo_layout)
                self.scope_test.update_state(snap, dz, self._cfg.phys_travel)
        elif page_idx == 2:
            dz = (self._cfg.stick_deadband / float(self._cfg.phys_travel)) if snap.mode == "joycon1" else self._cfg.deadzone
            fp = (
                2,
                snap.left.raw_x, snap.left.raw_y, round(snap.left.out_x, 3), round(snap.left.out_y, 3),
                snap.right.raw_x, snap.right.raw_y, round(snap.right.out_x, 3), round(snap.right.out_y, 3),
                snap.left.imu_raw, snap.right.imu_raw,
                snap.left.connected, snap.right.connected,
                snap.mode, round(dz, 4), self._cfg.phys_travel,
                snap.live_gyro_mode, snap.live_gyro_bias,
            )
            if fp != self._last_vis_fp:
                self._last_vis_fp = fp
                self.scope_cal.update_state(snap, dz, self._cfg.phys_travel)
                self.imu_widget.update_snapshot(snap)
        elif page_idx == 5:
            if snap.log_seq != self._last_log_seq:
                prev_len = len(self._last_log_lines)
                if (
                    self._last_log_seq >= 0
                    and len(snap.logs) > prev_len
                    and snap.logs[:prev_len] == self._last_log_lines
                ):
                    self.log_console.appendPlainText("\n".join(snap.logs[prev_len:]))
                else:
                    self.log_console.setPlainText("\n".join(snap.logs))
                self._last_log_lines = list(snap.logs)
                self._last_log_seq = snap.log_seq
                sb = self.log_console.verticalScrollBar()
                sb.setValue(sb.maximum())

    def _update_header(self, snap: BridgeSnapshot) -> None:
        t = self._tokens
        mname = "Joy-Con (L/R)" if snap.mode == "joycon1" else "Xbox 360 Pro"
        if snap.switching_mode:
            mode_txt = f"切换中: {mname}..."
        elif snap.backend_ready:
            mode_txt = f"{mname} ✓"
        else:
            mode_txt = f"{mname} (初始化)"
        if mode_txt != self._last_hdr_mode_txt:
            self._last_hdr_mode_txt = mode_txt
            self.hdr_mode_pill.setText(f"模式: {mode_txt}")
            self._mac_mode_pill.setText(mode_txt)

        for side, pills, st in (
            ("L", (self.hdr_l_pill, self._mac_l_pill), snap.left),
            ("R", (self.hdr_r_pill, self._mac_r_pill), snap.right),
        ):
            if st.connected:
                hz = f"{st.hz:.0f}Hz" if st.hz > 0 else "在线"
                bat = f" {st.battery_pct}%{'⚡' if st.charging else ''}" if st.battery_pct >= 0 else ""
                txt = f"{side}: ● {hz}{bat}"
                state_kind = "connected"
            elif st.connecting:
                txt = f"{side}: 握手中"
                state_kind = "connecting"
            else:
                txt = f"{side}: 待唤醒"
                state_kind = "idle"

            if txt != self._last_hdr_side_txt[side]:
                self._last_hdr_side_txt[side] = txt
                for pill in pills:
                    pill.setText(txt)

            s_key = (state_kind, t.ui_theme, t.is_dark, t.glass_variant)
            if s_key != self._last_hdr_side_state[side]:
                self._last_hdr_side_state[side] = s_key
                if state_kind == "connected":
                    col = t.cyan_l if side == "L" else t.coral_r
                    qc = _parse_color(col)
                    bg = f"rgba({qc.red()},{qc.green()},{qc.blue()},0.15)"
                    border = "none" if t.is_glass else f"1px solid {col}"
                elif state_kind == "connecting":
                    col = t.warning
                    bg = "rgba(255,159,10,0.14)" if t.is_dark else "rgba(217,119,6,0.12)"
                    border = "none" if t.is_glass else f"1px solid {t.warning}"
                else:
                    col = t.text_secondary
                    bg = "rgba(120,120,128,0.15)" if t.is_glass else t.bg_inset
                    border = "none" if t.is_glass else f"1px solid {t.card_border}"
                css = f"background-color: {bg}; color: {col}; border: {border}; border-radius: {11 if t.is_glass else 2}px; padding: 4px 10px; font-size: 11.5px; font-weight: 600;"
                for pill in pills:
                    pill.setStyleSheet(css)

    def quit_safely(self) -> None:
        self._force_quit = True
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._force_quit and self._cfg.minimize_to_tray and self.tray.isVisible():
            event.ignore()
            self.hide()
            self.tray.showMessage(
                "TwinBridge",
                "程序已最小化到系统托盘并保持后台运行，右键托盘图标可安全退出。",
                QSystemTrayIcon.MessageIcon.Information,
                2500,
            )
            return

        self._timer.stop()
        if self._save_debounce.isActive():
            self._save_debounce.stop()
            self.service.flush_config()
        self.hide()
        QApplication.processEvents()
        try:
            self.service.stop()
        finally:
            try:
                self.tray.hide()
            except Exception:
                pass
        event.accept()
        app = QApplication.instance()
        if app is not None:
            app.quit()
