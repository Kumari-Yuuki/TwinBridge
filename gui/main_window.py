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
from core.config_store import BridgeConfig, VALID_LANGUAGES
from core.device_cleanup import count_own_devices, is_admin
from core.i18n import get_language, set_language, tr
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

_EXTRA_BTN_KEYS = [
    ("ls", "btn_map.ls"),
    ("rs", "btn_map.rs"),
    ("a", "btn_map.a"),
    ("b", "btn_map.b"),
    ("x", "btn_map.x"),
    ("y", "btn_map.y"),
    ("lb", "btn_map.lb"),
    ("rb", "btn_map.rb"),
    ("none", "btn_map.none"),
]


_NAV_DEFS = [
    ("overview", "nav.overview_steam", "nav.overview_mac"),
    ("input", "nav.input_steam", "nav.input_mac"),
    ("calibration", "nav.calibration_steam", "nav.calibration_mac"),
    ("rumble", "nav.rumble_steam", "nav.rumble_mac"),
    ("appearance", "nav.appearance_steam", "nav.appearance_mac"),
    ("diagnostics", "nav.diagnostics_steam", "nav.diagnostics_mac"),
]

REPO_URL = "https://github.com/Kumari-Yuuki/TwinBridge"
ISSUES_URL = "https://github.com/Kumari-Yuuki/TwinBridge/issues"
SPONSOR_URL = "https://github.com/Kumari-Yuuki/TwinBridge#sponsor"
KOFI_URL = "https://ko-fi.com/kumariyuuki"


def _qt_btn_text(text: str) -> str:
    """Escape literal ampersands so Qt buttons and actions don't parse them as mnemonics."""
    return text.replace("&", "&&")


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
        self.setWindowTitle(tr("sp.win_title"))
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

        title = QLabel(tr("sp.title"))
        title.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {tokens.text_primary};")
        root.addWidget(title)

        sub = QLabel(tr("sp.sub"))
        sub.setWordWrap(True)
        sub.setStyleSheet(f"font-size: 12px; color: {tokens.text_secondary};")
        root.addWidget(sub)

        qr_row = QHBoxLayout()
        qr_row.setSpacing(14)
        self.wechat_pixmap = self._add_qr_tile(qr_row, "sponsor-wechat.png", tr("sp.wechat"))
        self.alipay_pixmap = self._add_qr_tile(qr_row, "sponsor-alipay.png", tr("sp.alipay"))
        root.addLayout(qr_row)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        self.btn_kofi = QPushButton(_qt_btn_text(tr("sp.btn_kofi")))
        self.btn_kofi.setProperty("class", "SteamPrimary")
        self.btn_kofi.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_kofi.setToolTip(KOFI_URL)
        self.btn_kofi.clicked.connect(lambda: self._open_url(KOFI_URL))

        self.btn_github_sponsor = QPushButton(_qt_btn_text(tr("sp.btn_github")))
        self.btn_github_sponsor.setProperty("class", "SteamSecondary")
        self.btn_github_sponsor.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_github_sponsor.setToolTip(SPONSOR_URL)
        self.btn_github_sponsor.clicked.connect(lambda: self._open_url(SPONSOR_URL))

        btn_close = QPushButton(_qt_btn_text(tr("common.close")))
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
            img_lbl.setText(tr("sp.missing_qr"))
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
        self._language: str = self._cfg.language if self._cfg.language in VALID_LANGUAGES else "system"
        set_language(self._language)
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
        self._hdr_title = QLabel(tr("app.steam_title"))
        self._hdr_title.setObjectName("HdrTitle")
        self._hdr_sub = QLabel(tr("app.steam_sub"))
        self._hdr_sub.setObjectName("HdrSub")
        title_box.addWidget(self._hdr_title)
        title_box.addWidget(self._hdr_sub)
        lay.addLayout(title_box)
        lay.addStretch()

        self.hdr_mode_pill = QLabel(tr("hdr.mode_prefix", mode="Joy-Con 1"))
        self.hdr_mode_pill.setObjectName("HdrModePill")
        self.hdr_l_pill = QLabel(tr("hdr.side_idle_fmt", side="L"))
        self.hdr_r_pill = QLabel(tr("hdr.side_idle_fmt", side="R"))

        self._hdr_lang_btn = QPushButton(_qt_btn_text(tr("lang.quick_btn")))
        self._hdr_lang_btn.setObjectName("LangSwitchBtn")
        self._hdr_lang_btn.setIconSize(QSize(14, 14))
        self._hdr_lang_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hdr_lang_btn.setToolTip(tr("lang.quick_tip"))
        self._hdr_lang_btn.clicked.connect(self._toggle_language_quick)

        if is_admin():
            self._admin_widget: QWidget = QLabel(tr("hdr.admin_steam"))
            self._admin_widget.setObjectName("AdminOkPill")
        else:
            btn = QPushButton(_qt_btn_text(tr("hdr.relaunch_steam")))
            btn.setObjectName("AdminWarnPill")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(_relaunch_as_admin)
            self._admin_widget = btn

        lay.addWidget(self.hdr_mode_pill)
        lay.addWidget(self.hdr_l_pill)
        lay.addWidget(self.hdr_r_pill)
        lay.addWidget(self._hdr_lang_btn)
        lay.addWidget(self._admin_widget)
        return bar

    def _build_mac_toolbar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("MacToolbar")
        bar.setFixedHeight(58)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(24, 14, 24, 4)
        lay.setSpacing(8)

        self._mac_title_lbl = QLabel(tr(_NAV_DEFS[0][2]))
        self._mac_title_lbl.setObjectName("MacTitle")
        lay.addWidget(self._mac_title_lbl)
        lay.addStretch()

        self._mac_mode_pill = QLabel("Joy-Con 1")
        self._mac_mode_pill.setObjectName("MacModePill")
        self._mac_l_pill = QLabel(tr("hdr.side_idle_fmt", side="L"))
        self._mac_r_pill = QLabel(tr("hdr.side_idle_fmt", side="R"))

        self._mac_lang_btn = QPushButton(_qt_btn_text(tr("lang.quick_btn")))
        self._mac_lang_btn.setObjectName("LangSwitchBtn")
        self._mac_lang_btn.setIconSize(QSize(14, 14))
        self._mac_lang_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mac_lang_btn.setToolTip(tr("lang.quick_tip"))
        self._mac_lang_btn.clicked.connect(self._toggle_language_quick)

        if is_admin():
            self._mac_admin_widget: QWidget = QLabel(tr("hdr.admin_mac"))
            self._mac_admin_widget.setObjectName("AdminOkPill")
        else:
            btn = QPushButton(_qt_btn_text(tr("hdr.relaunch_mac")))
            btn.setObjectName("AdminWarnPill")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(_relaunch_as_admin)
            self._mac_admin_widget = btn

        lay.addWidget(self._mac_mode_pill)
        lay.addWidget(self._mac_l_pill)
        lay.addWidget(self._mac_r_pill)
        lay.addWidget(self._mac_lang_btn)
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
        self._sb_brand_sub = QLabel(tr("app.sb_brand_sub"))
        self._sb_brand_sub.setObjectName("SbBrandSub")
        sb_txt.addWidget(self._sb_brand_title)
        sb_txt.addWidget(self._sb_brand_sub)
        sb_bl.addWidget(sb_ico)
        sb_bl.addLayout(sb_txt, stretch=1)
        self._nav_rail_lay.addWidget(self._sb_brand)

        self._nav_sec_lbl = QLabel(tr("app.nav_sec_steam"))
        self._nav_sec_lbl.setObjectName("NavSecLbl")
        self._nav_rail_lay.addWidget(self._nav_sec_lbl)

        self._nav_buttons: list[QPushButton] = []
        for idx, (_icon_kind, steam_key, _mac_key) in enumerate(_NAV_DEFS):
            btn = QPushButton(_qt_btn_text(tr(steam_key)))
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

        self._sb_recal_btn = QPushButton(_qt_btn_text(tr("sb.recal")))
        self._sb_recal_btn.setProperty("class", "SteamSecondary")
        self._sb_recal_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sb_recal_btn.clicked.connect(self.service.recalibrate)
        self._sb_footer_lay.addWidget(self._sb_recal_btn)

        self._sb_quit_btn = QPushButton(_qt_btn_text(tr("sb.quit")))
        self._sb_quit_btn.setProperty("class", "SteamDanger")
        self._sb_quit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sb_quit_btn.clicked.connect(self.quit_safely)
        self._sb_footer_lay.addWidget(self._sb_quit_btn)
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
        self._mac_title_lbl.setText(tr(_NAV_DEFS[idx][2]))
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
        lang = get_language()
        key = (cur, t.is_glass, t.accent, t.text_secondary, lang)
        if key == self._last_nav_icon_key:
            return
        self._last_nav_icon_key = key
        for i, btn in enumerate(self._nav_buttons):
            kind, steam_key, mac_key = _NAV_DEFS[i]
            btn.setText(_qt_btn_text(tr(mac_key) if t.is_glass else tr(steam_key)))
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
        self._ov_mode_card = SteamCard(tr("ov.mode_title"), tr("ov.mode_sub"))
        mode_row = QHBoxLayout()
        mode_row.setSpacing(14)

        self.mode_card_jc1 = _ModeCard(
            "joycon1",
            tr("mode.jc1_badge"),
            tr("mode.jc1_title"),
            [tr("mode.jc1_b1"), tr("mode.jc1_b2"), tr("mode.jc1_b3")],
        )
        self.mode_card_xbox = _ModeCard(
            "xbox",
            tr("mode.xbox_badge"),
            tr("mode.xbox_title"),
            [tr("mode.xbox_b1"), tr("mode.xbox_b2"), tr("mode.xbox_b3")],
        )
        self.mode_card_jc1.clicked.connect(self._on_mode_requested)
        self.mode_card_xbox.clicked.connect(self._on_mode_requested)
        mode_row.addWidget(self.mode_card_jc1)
        mode_row.addWidget(self.mode_card_xbox)
        self._ov_mode_card.body_layout.addLayout(mode_row)

        self.backend_err_banner = QLabel()
        self.backend_err_banner.setObjectName("BackendErrBanner")
        self.backend_err_banner.setWordWrap(True)
        self.backend_err_banner.setVisible(False)
        self._ov_mode_card.body_layout.addWidget(self.backend_err_banner)
        lay.addWidget(self._ov_mode_card)

        # Quick actions & pairing guide
        self._ov_guide_card = SteamCard(tr("ov.guide_title"))
        self._guide_tip_lbl = QLabel(tr("ov.guide_tip"))
        self._guide_tip_lbl.setObjectName("GuideTip")
        self._guide_tip_lbl.setWordWrap(True)
        self._ov_guide_card.body_layout.addWidget(self._guide_tip_lbl)
        self._ov_guide_card.body_layout.addSpacing(4)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 6, 0, 6)
        btn_row.setSpacing(10)
        self._ov_btn_recal = QPushButton(_qt_btn_text(tr("ov.btn_recal")))
        self._ov_btn_recal.setProperty("class", "SteamPrimary")
        self._ov_btn_recal.setCursor(Qt.CursorShape.PointingHandCursor)
        self._ov_btn_recal.clicked.connect(self.service.recalibrate)
        self._ov_btn_rumble = QPushButton(_qt_btn_text(tr("ov.btn_rumble")))
        self._ov_btn_rumble.setProperty("class", "SteamSecondary")
        self._ov_btn_rumble.setCursor(Qt.CursorShape.PointingHandCursor)
        self._ov_btn_rumble.clicked.connect(lambda: self.service.test_rumble("stereo"))
        self._ov_btn_disc = QPushButton(_qt_btn_text(tr("ov.btn_disconnect")))
        self._ov_btn_disc.setProperty("class", "SteamSecondary")
        self._ov_btn_disc.setCursor(Qt.CursorShape.PointingHandCursor)
        self._ov_btn_disc.clicked.connect(self.service.disconnect_ble)
        btn_row.addWidget(self._ov_btn_recal)
        btn_row.addWidget(self._ov_btn_rumble)
        btn_row.addWidget(self._ov_btn_disc)
        btn_row.addStretch()

        self._guide_sep = QFrame()
        self._guide_sep.setObjectName("GuideSep")
        self._guide_sep.setFixedHeight(1)
        self._ov_guide_card.body_layout.addWidget(self._guide_sep)
        self._ov_guide_card.body_layout.addLayout(btn_row)

        self.tg_sync_ble_rate = SteamToggle(self._cfg.sync_ble_rate)
        self.tg_sync_ble_rate.toggled.connect(self._sync_config_from_controls)
        self._row_sync_ble = SteamSettingRow(tr("ov.sync_title"), tr("ov.sync_sub"), self.tg_sync_ble_rate)
        self._ov_guide_card.body_layout.addWidget(self._row_sync_ble)
        lay.addWidget(self._ov_guide_card)

        lay.addStretch()
        return _make_scroll_page(page)

    def _build_page_input_test(self) -> QScrollArea:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 24)
        lay.setSpacing(14)

        self._in_diag_card = SteamCard(tr("in.diag_title"), tr("in.diag_sub"))
        self.diagram_widget = ControllerDiagramWidget()
        self._in_diag_card.body_layout.addWidget(self.diagram_widget)
        lay.addWidget(self._in_diag_card)

        self._in_scope_card = SteamCard(tr("in.scope_title"))
        self.scope_test = StickScopeWidget(compact=False)
        self._in_scope_card.body_layout.addWidget(self.scope_test)
        lay.addWidget(self._in_scope_card)

        lay.addStretch()
        return _make_scroll_page(page)

    def _build_page_calibration(self) -> QScrollArea:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 24)
        lay.setSpacing(14)

        self._cal_card = SteamCard(tr("cal.card_title"), tr("cal.card_sub"))
        self.scope_cal = StickScopeWidget(compact=True)
        self._cal_card.body_layout.addWidget(self.scope_cal)

        self.sl_phys_travel = SteamSlider(500, 1600, 10, self._cfg.phys_travel, 900, lambda v: f"{int(round(v))} LSB")
        self.sl_jc1_deadband = SteamSlider(0, 400, 4, self._cfg.stick_deadband, 96, lambda v: f"{int(round(v))} LSB")
        self.sl_xbox_deadzone = SteamSlider(0.0, 0.30, 0.01, self._cfg.deadzone, 0.02, lambda v: f"{v:.2f}")
        self.sl_xbox_curve = SteamSlider(0.50, 2.20, 0.05, self._cfg.response_curve, 1.00, lambda v: f"{v:.2f}")

        for sl in (self.sl_phys_travel, self.sl_jc1_deadband, self.sl_xbox_deadzone, self.sl_xbox_curve):
            sl.valueChangedFloat.connect(self._sync_config_from_slider)

        self._row_phys = SteamSettingRow(tr("cal.phys_title"), tr("cal.phys_sub"), self.sl_phys_travel)
        self._row_jc1_db = SteamSettingRow(tr("cal.jc1_db_title"), tr("cal.jc1_db_sub"), self.sl_jc1_deadband)
        self._row_xbox_dz = SteamSettingRow(tr("cal.xbox_dz_title"), tr("cal.xbox_dz_sub"), self.sl_xbox_deadzone)
        self._row_xbox_curve = SteamSettingRow(tr("cal.xbox_curve_title"), tr("cal.xbox_curve_sub"), self.sl_xbox_curve)
        self._cal_card.body_layout.addWidget(self._row_phys)
        self._cal_card.body_layout.addWidget(self._row_jc1_db)
        self._cal_card.body_layout.addWidget(self._row_xbox_dz)
        self._cal_card.body_layout.addWidget(self._row_xbox_curve)

        self._cal_btn_recal = QPushButton(_qt_btn_text(tr("cal.btn_recal")))
        self._cal_btn_recal.setProperty("class", "SteamPrimary")
        self._cal_btn_recal.clicked.connect(self.service.recalibrate)
        self._cal_card.body_layout.addWidget(self._cal_btn_recal, alignment=Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(self._cal_card)

        self._imu_card = SteamCard(tr("cal.imu_title"), tr("cal.imu_sub"))
        self.imu_widget = ImuVisualizerWidget()
        self._imu_card.body_layout.addWidget(self.imu_widget)

        self.seg_gyro_mode = SteamSegmented(
            [("off", tr("cal.gyro_off")), ("ads", tr("cal.gyro_ads")), ("always", tr("cal.gyro_always"))],
            self._cfg.gyro_aim,
        )
        self.seg_gyro_target = SteamSegmented(
            [("stick", tr("cal.gyro_target_stick")), ("mouse", tr("cal.gyro_target_mouse"))],
            self._cfg.gyro_target,
        )
        self.sl_gyro_sens = SteamSlider(0.5, 8.0, 0.1, self._cfg.gyro_sens, 2.5, lambda v: f"{v:.1f}x")
        self.sl_gyro_anti_dz = SteamSlider(0.0, 0.35, 0.01, self._cfg.gyro_anti_deadzone, 0.14, lambda v: f"{v:.2f}")

        self.seg_gyro_mode.choiceChanged.connect(self._sync_config_from_controls)
        self.seg_gyro_target.choiceChanged.connect(self._sync_config_from_controls)
        self.sl_gyro_sens.valueChangedFloat.connect(self._sync_config_from_slider)
        self.sl_gyro_anti_dz.valueChangedFloat.connect(self._sync_config_from_slider)

        self._row_gyro_mode = SteamSettingRow(tr("cal.gyro_mode_title"), tr("cal.gyro_mode_sub"), self.seg_gyro_mode)
        self._row_gyro_target = SteamSettingRow(tr("cal.gyro_target_title"), tr("cal.gyro_target_sub"), self.seg_gyro_target)
        self._row_gyro_sens = SteamSettingRow(tr("cal.gyro_sens_title"), tr("cal.gyro_sens_sub"), self.sl_gyro_sens)
        self._row_gyro_anti = SteamSettingRow(tr("cal.gyro_anti_title"), tr("cal.gyro_anti_sub"), self.sl_gyro_anti_dz)
        self._imu_card.body_layout.addWidget(self._row_gyro_mode)
        self._imu_card.body_layout.addWidget(self._row_gyro_target)
        self._imu_card.body_layout.addWidget(self._row_gyro_sens)
        self._imu_card.body_layout.addWidget(self._row_gyro_anti)
        lay.addWidget(self._imu_card)

        lay.addStretch()
        return _make_scroll_page(page)

    def _build_page_rumble_mapping(self) -> QScrollArea:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 24)
        lay.setSpacing(14)

        self._rm_card = SteamCard(tr("rm.card_title"), tr("rm.card_sub"))
        self.tg_rumble = SteamToggle(self._cfg.enable_rumble)
        self.tg_rumble.toggled.connect(self._sync_config_from_controls)
        self._row_rumble_en = SteamSettingRow(tr("rm.enable_title"), tr("rm.enable_sub"), self.tg_rumble)
        self._rm_card.body_layout.addWidget(self._row_rumble_en)

        self.seg_xbox_rumble = SteamSegmented(
            [
                ("hd_stereo", tr("rm.algo_stereo")),
                ("hd_mono", tr("rm.algo_mono")),
                ("basic", tr("rm.algo_basic")),
            ],
            self._cfg.xbox_rumble_mode,
        )
        self.seg_xbox_rumble.choiceChanged.connect(self._sync_config_from_controls)
        self._row_rumble_algo = SteamSettingRow(tr("rm.algo_title"), tr("rm.algo_sub"), self.seg_xbox_rumble)
        self._rm_card.body_layout.addWidget(self._row_rumble_algo)

        test_row = QHBoxLayout()
        test_row.setSpacing(10)
        self._rm_test_btns: dict[str, QPushButton] = {}
        for kind, tkey in (
            ("left", "rm.test_left"),
            ("right", "rm.test_right"),
            ("stereo", "rm.test_stereo"),
            ("click", "rm.test_click"),
        ):
            b = QPushButton(_qt_btn_text(tr(tkey)))
            b.setProperty("class", "SteamSecondary")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c, k=kind: self.service.test_rumble(k))
            self._rm_test_btns[kind] = b
            test_row.addWidget(b)
        test_row.addStretch()
        self._rm_card.body_layout.addLayout(test_row)
        lay.addWidget(self._rm_card)

        self._map_card = SteamCard(tr("rm.map_title"), tr("rm.map_sub"))
        self.seg_layout = SteamSegmented(
            [("xbox", tr("rm.layout_xbox")), ("nintendo", tr("rm.layout_nintendo"))],
            "nintendo" if self._cfg.nintendo_layout else "xbox",
        )
        self.seg_layout.choiceChanged.connect(self._sync_config_from_controls)
        self._row_layout = SteamSettingRow(tr("rm.layout_title"), tr("rm.layout_sub"), self.seg_layout)
        self._map_card.body_layout.addWidget(self._row_layout)

        self.cb_gl_map = QComboBox()
        self.cb_gr_map = QComboBox()
        for code, tkey in _EXTRA_BTN_KEYS:
            label = tr(tkey)
            self.cb_gl_map.addItem(label, code)
            self.cb_gr_map.addItem(label, code)
        self.cb_gl_map.setCurrentIndex(max(0, self.cb_gl_map.findData(self._cfg.gl_map)))
        self.cb_gr_map.setCurrentIndex(max(0, self.cb_gr_map.findData(self._cfg.gr_map)))
        self.cb_gl_map.currentIndexChanged.connect(self._sync_config_from_controls)
        self.cb_gr_map.currentIndexChanged.connect(self._sync_config_from_controls)

        self._row_gl = SteamSettingRow(tr("rm.gl_title"), tr("rm.gl_sub"), self.cb_gl_map)
        self._row_gr = SteamSettingRow(tr("rm.gr_title"), tr("rm.gr_sub"), self.cb_gr_map)
        self._map_card.body_layout.addWidget(self._row_gl)
        self._map_card.body_layout.addWidget(self._row_gr)

        self.tg_optical_mouse = SteamToggle(self._cfg.optical_mouse)
        self.tg_optical_mouse.toggled.connect(self._sync_config_from_controls)
        self.sl_mouse_sens = SteamSlider(0.10, 2.00, 0.05, self._cfg.optical_mouse_sens, 0.45, lambda v: f"{v:.2f}x")
        self.sl_mouse_sens.valueChangedFloat.connect(self._sync_config_from_slider)

        self._row_mouse = SteamSettingRow(tr("rm.mouse_title"), tr("rm.mouse_sub"), self.tg_optical_mouse)
        self._row_mouse_sens = SteamSettingRow(tr("rm.mouse_sens_title"), tr("rm.mouse_sens_sub"), self.sl_mouse_sens)
        self._map_card.body_layout.addWidget(self._row_mouse)
        self._map_card.body_layout.addWidget(self._row_mouse_sens)

        self.tg_sr_turbo = SteamToggle(self._cfg.sr_turbo)
        self.tg_sr_turbo.toggled.connect(self._sync_config_from_controls)
        self._row_turbo = SteamSettingRow(tr("rm.turbo_title"), tr("rm.turbo_sub"), self.tg_sr_turbo)
        self._map_card.body_layout.addWidget(self._row_turbo)
        lay.addWidget(self._map_card)

        lay.addStretch()
        return _make_scroll_page(page)

    def _build_page_appearance(self) -> QScrollArea:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 16, 24, 24)
        lay.setSpacing(14)

        self.lang_card = SteamCard(tr("lang.card_title"), tr("lang.card_sub"))
        self.seg_language = SteamSegmented(
            [("system", tr("lang.system")), ("zh_CN", "简体中文"), ("en_US", "English")],
            self._language,
        )
        self.seg_language.choiceChanged.connect(lambda k: self.apply_language(k, persist=True, animate=True))
        self.row_language = SteamSettingRow(tr("lang.row_title"), tr("lang.row_sub"), self.seg_language)
        self.lang_card.body_layout.addWidget(self.row_language)
        lay.addWidget(self.lang_card)

        self._ap_style_card = SteamCard(tr("ap.style_title"), tr("ap.style_sub"))
        s_row = QHBoxLayout()
        s_row.setSpacing(12)
        self.card_style_glass = AppearancePreviewCard(
            "liquid_glass",
            tr("ap.glass_name"),
            tr("ap.glass_sub"),
            "style_glass",
        )
        self.card_style_steam = AppearancePreviewCard(
            "steam",
            tr("ap.steam_name"),
            tr("ap.steam_sub"),
            "style_steam",
        )
        self.card_style_glass.clicked.connect(lambda k: self.apply_appearance(ui_theme=k, persist=True, animate=True))
        self.card_style_steam.clicked.connect(lambda k: self.apply_appearance(ui_theme=k, persist=True, animate=True))
        s_row.addWidget(self.card_style_glass)
        s_row.addWidget(self.card_style_steam)
        self._ap_style_card.body_layout.addLayout(s_row)
        lay.addWidget(self._ap_style_card)

        self._ap_mode_card = SteamCard(tr("ap.mode_title"), tr("ap.mode_sub"))
        m_row = QHBoxLayout()
        m_row.setSpacing(12)
        self.card_mode_light = AppearancePreviewCard(
            "light", tr("ap.mode_light_name"), tr("ap.mode_light_sub"), "mode_light"
        )
        self.card_mode_dark = AppearancePreviewCard(
            "dark", tr("ap.mode_dark_name"), tr("ap.mode_dark_sub"), "mode_dark"
        )
        self.card_mode_sys = AppearancePreviewCard(
            "system", tr("ap.mode_sys_name"), tr("ap.mode_sys_sub"), "mode_system"
        )
        for c in (self.card_mode_light, self.card_mode_dark, self.card_mode_sys):
            c.clicked.connect(lambda k: self.apply_appearance(color_mode=k, persist=True, animate=True))
            m_row.addWidget(c)
        self._ap_mode_card.body_layout.addLayout(m_row)
        lay.addWidget(self._ap_mode_card)

        self._ap_mat_card = SteamCard(tr("ap.mat_title"), tr("ap.mat_sub"))
        self.seg_glass_variant = SteamSegmented(
            [("clear", tr("ap.mat_clear")), ("tinted", tr("ap.mat_tinted"))],
            self._glass_variant,
        )
        self.seg_glass_variant.choiceChanged.connect(
            lambda k: self.apply_appearance(glass_variant=k, persist=True, animate=True)
        )
        self._row_mat = SteamSettingRow(tr("ap.mat_row_title"), tr("ap.mat_row_sub"), self.seg_glass_variant)
        self._ap_mat_card.body_layout.addWidget(self._row_mat)
        self._appearance_summary_lbl = QLabel("")
        self._appearance_summary_lbl.setObjectName("AppearanceSummary")
        self._row_summary = SteamSettingRow(
            tr("ap.summary_title"), tr("ap.summary_sub"), self._appearance_summary_lbl
        )
        self._ap_mat_card.body_layout.addWidget(self._row_summary)
        lay.addWidget(self._ap_mat_card)

        lay.addStretch()
        return _make_scroll_page(page)

    def _build_page_diagnostics(self) -> QScrollArea:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 24)
        lay.setSpacing(14)

        self._dg_env_card = SteamCard(tr("dg.env_title"))
        self.diag_labels: dict[str, QLabel] = {}
        self._diag_rows: dict[str, SteamSettingRow] = {}
        for key, tkey in (
            ("admin", "dg.chk_admin"),
            ("dotnet", "dg.chk_dotnet"),
            ("vigem", "dg.chk_vigem"),
            ("pnp", "dg.chk_pnp"),
        ):
            val_lbl = QLabel(tr("dg.checking"))
            val_lbl.setStyleSheet("font-weight: 700; color: #94A3B8;")
            self.diag_labels[key] = val_lbl
            row = SteamSettingRow(tr(tkey), "", val_lbl)
            self._diag_rows[key] = row
            self._dg_env_card.body_layout.addWidget(row)

        self.tg_tray = SteamToggle(self._cfg.minimize_to_tray)
        self.tg_tray.toggled.connect(self._sync_config_from_controls)
        self._row_tray = SteamSettingRow(tr("dg.tray_title"), tr("dg.tray_sub"), self.tg_tray)
        self._dg_env_card.body_layout.addWidget(self._row_tray)

        acts = QHBoxLayout()
        acts.setSpacing(10)
        self._dg_btn_refresh = QPushButton(_qt_btn_text(tr("dg.btn_refresh")))
        self._dg_btn_refresh.setProperty("class", "SteamSecondary")
        self._dg_btn_refresh.clicked.connect(self._refresh_diagnostics_checks_async)
        self._dg_btn_vigem = QPushButton(_qt_btn_text(tr("dg.btn_vigem")))
        self._dg_btn_vigem.setProperty("class", "SteamSecondary")
        self._dg_btn_vigem.clicked.connect(self._on_install_vigembus)
        self._dg_btn_clean = QPushButton(_qt_btn_text(tr("dg.btn_clean")))
        self._dg_btn_clean.setProperty("class", "SteamDanger")
        self._dg_btn_clean.clicked.connect(self.service.cleanup_ghost_devices_async)
        acts.addWidget(self._dg_btn_refresh)
        acts.addWidget(self._dg_btn_vigem)
        acts.addWidget(self._dg_btn_clean)
        acts.addStretch()
        self._dg_env_card.body_layout.addLayout(acts)
        lay.addWidget(self._dg_env_card)

        self._dg_log_card = SteamCard(tr("dg.log_title"))
        self.log_console = QPlainTextEdit()
        self.log_console.setObjectName("LogConsole")
        self.log_console.setReadOnly(True)
        self.log_console.setMinimumHeight(240)
        self._dg_log_card.body_layout.addWidget(self.log_console)

        log_btns = QHBoxLayout()
        self._dg_btn_clr = QPushButton(_qt_btn_text(tr("dg.btn_clear_log")))
        self._dg_btn_clr.setProperty("class", "SteamSecondary")
        self._dg_btn_clr.clicked.connect(self.service.clear_logs)
        self._dg_btn_copy = QPushButton(_qt_btn_text(tr("dg.btn_copy_log")))
        self._dg_btn_copy.setProperty("class", "SteamSecondary")
        self._dg_btn_copy.clicked.connect(lambda: QApplication.clipboard().setText(self.log_console.toPlainText()))
        log_btns.addWidget(self._dg_btn_clr)
        log_btns.addWidget(self._dg_btn_copy)
        log_btns.addStretch()
        self._dg_log_card.body_layout.addLayout(log_btns)
        lay.addWidget(self._dg_log_card)

        self.about_card = SteamCard(tr("dg.about_title"), tr("dg.about_sub"))
        license_badge = QLabel("GPL-3.0")
        license_badge.setObjectName("ModeBadge")
        self._row_about = SteamSettingRow(
            f"TwinBridge v{__version__}",
            tr("dg.about_row_sub"),
            license_badge,
        )
        self.about_card.body_layout.addWidget(self._row_about)

        about_btns = QHBoxLayout()
        about_btns.setContentsMargins(0, 4, 0, 0)
        about_btns.setSpacing(10)
        self.btn_about_repo = QPushButton(_qt_btn_text(tr("dg.btn_repo")))
        self.btn_about_repo.setProperty("class", "SteamSecondary")
        self.btn_about_repo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_about_repo.setToolTip(REPO_URL)
        self.btn_about_repo.clicked.connect(lambda: self._open_external_url(REPO_URL))

        self.btn_about_issues = QPushButton(_qt_btn_text(tr("dg.btn_issues")))
        self.btn_about_issues.setProperty("class", "SteamSecondary")
        self.btn_about_issues.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_about_issues.setToolTip(ISSUES_URL)
        self.btn_about_issues.clicked.connect(lambda: self._open_external_url(ISSUES_URL))

        self.btn_about_sponsor = QPushButton(_qt_btn_text(tr("dg.btn_sponsor")))
        self.btn_about_sponsor.setProperty("class", "SteamSecondary")
        self.btn_about_sponsor.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_about_sponsor.setToolTip(tr("dg.btn_sponsor_tip"))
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
        try:
            dlg.exec()
        finally:
            dlg.setParent(None)
            dlg.deleteLater()

    def _open_external_url(self, url: str) -> bool:
        ok = QDesktopServices.openUrl(QUrl(url))
        if not ok:
            self.service.append_log(tr("dg.open_url_err_fmt", url=url))
        return ok

    def _collect_diagnostics_dict(self) -> dict:
        admin_ok = is_admin()
        try:
            dotnet_exe, hm_dll, _, _ = resolve_hidmaestro_assets()
            dotnet_res = (True, (Path(dotnet_exe).name, Path(hm_dll).name))
        except Exception as exc:
            dotnet_res = (False, str(exc))
        try:
            import vgamepad  # noqa: F401
            vigem_res = (True, "")
        except Exception as exc:
            vigem_res = (False, str(exc))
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
            self.diag_labels["admin"].setText(tr("dg.admin_ok"))
            self.diag_labels["admin"].setStyleSheet(f"color: {ok_fg}; font-weight: 700;")
        else:
            self.diag_labels["admin"].setText(tr("dg.admin_warn"))
            self.diag_labels["admin"].setStyleSheet(f"color: {warn_fg}; font-weight: 700;")
        ok_dn, info_dn = res["dotnet"]
        if ok_dn:
            self.diag_labels["dotnet"].setText(tr("dg.dotnet_ok_fmt", dotnet=info_dn[0], hm=info_dn[1]))
        else:
            self.diag_labels["dotnet"].setText(tr("dg.dotnet_missing_fmt", err=info_dn))
        self.diag_labels["dotnet"].setStyleSheet(f"color: {ok_fg if ok_dn else t.danger}; font-weight: 700;")
        ok_vg, info_vg = res["vigem"]
        if ok_vg:
            self.diag_labels["vigem"].setText(tr("dg.vigem_ok"))
        else:
            self.diag_labels["vigem"].setText(tr("dg.vigem_missing_fmt", err=info_vg))
        self.diag_labels["vigem"].setStyleSheet(f"color: {ok_fg if ok_vg else t.danger}; font-weight: 700;")
        cnt = int(res["pnp"])
        self.diag_labels["pnp"].setText(tr("dg.pnp_fmt", cnt=cnt))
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
                    self.service.append_log(tr("dg.vigem_dl"))
                    req = urllib.request.Request(url, headers={"User-Agent": "TwinBridge-Installer"})
                    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as out:
                        while True:
                            chunk = resp.read(65536)
                            if not chunk:
                                break
                            out.write(chunk)
                self.service.append_log(tr("dg.vigem_launch_fmt", path=dest))
                os.startfile(str(dest))
            except Exception as exc:
                self.service.append_log(tr("dg.vigem_fail_fmt", err=exc))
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
        self.tray.setToolTip(tr("app.tray_tooltip"))
        menu = ThemedTrayMenu(self._tokens, self)
        self._tray_menu = menu
        self._last_tray_state_key: Optional[tuple] = None

        act_show = QAction(_qt_btn_text(tr("tray.show")), self)
        act_jc1 = QAction(_qt_btn_text(tr("tray.mode_jc1")), self)
        act_xb = QAction(_qt_btn_text(tr("tray.mode_xbox")), self)
        act_rumble = QAction(_qt_btn_text(tr("tray.rumble")), self)
        act_lang = QAction(_qt_btn_text(tr("lang.tray_switch")), self)
        act_quit = QAction(_qt_btn_text(tr("tray.quit")), self)

        act_show.triggered.connect(self._restore_from_tray)
        act_jc1.triggered.connect(lambda: self._on_mode_requested("joycon1"))
        act_xb.triggered.connect(lambda: self._on_mode_requested("xbox"))
        act_rumble.triggered.connect(lambda: self.service.test_rumble("stereo"))
        act_lang.triggered.connect(self._toggle_language_quick)
        act_quit.triggered.connect(self.quit_safely)

        menu.addAction(act_show)
        menu.addSeparator()
        menu.addAction(act_jc1)
        menu.addAction(act_xb)
        menu.addSeparator()
        act_theme_steam = QAction(_qt_btn_text(tr("tray.theme_steam")), self)
        act_theme_glass = QAction(_qt_btn_text(tr("tray.theme_glass")), self)
        act_mode_light = QAction(_qt_btn_text(tr("tray.color_light")), self)
        act_mode_dark = QAction(_qt_btn_text(tr("tray.color_dark")), self)
        act_mode_sys = QAction(_qt_btn_text(tr("tray.color_system")), self)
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
        menu.addAction(act_lang)
        menu.addAction(act_rumble)
        menu.addSeparator()
        menu.addAction(act_quit)

        self._tray_act_show = act_show
        self._tray_mode_acts = {"joycon1": act_jc1, "xbox": act_xb}
        self._tray_theme_acts = {"liquid_glass": act_theme_glass, "steam": act_theme_steam}
        self._tray_color_acts = {"light": act_mode_light, "dark": act_mode_dark, "system": act_mode_sys}
        self._tray_act_lang = act_lang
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
        lang = get_language()
        state_key = (cur_mode, t.ui_theme, t.is_dark, t.glass_variant, self._color_mode, lang)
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
        self._tray_act_lang.setIcon(make_menu_icon("globe", QColor(t.text_secondary), white))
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
        style_title = tr("app.style_glass") if t.is_glass else tr("app.style_steam")
        pol_title = tr("app.polarity_dark") if t.is_dark else tr("app.polarity_light")

        self.setUpdatesEnabled(False)
        try:
            self.setWindowTitle(tr("app.win_title_fmt", style=style_title, polarity=pol_title))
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
                self._nav_sec_lbl.setText(tr("app.nav_sec_glass"))
            else:
                self._nav_rail.setFixedWidth(232)
                self._nav_rail_lay.setContentsMargins(0, 14, 0, 14)
                self._nav_rail_lay.setSpacing(2)
                self._sb_footer_lay.setContentsMargins(12, 0, 12, 0)
                self._nav_sec_lbl.setText(tr("app.nav_sec_steam"))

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

            # Header / toolbar title & globe icons
            self._mac_title_lbl.setText(tr(_NAV_DEFS[self.stack.currentIndex()][2]))
            globe_icon = make_nav_icon("globe", QColor(t.text_primary), 14)
            self._hdr_lang_btn.setIcon(globe_icon)
            self._mac_lang_btn.setIcon(globe_icon)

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
            g_txt = tr("app.glass_clear") if self._glass_variant == "clear" else tr("app.glass_tinted")
            cm_txt = {
                "dark": tr("app.summary_dark"),
                "light": tr("app.summary_light"),
                "system": tr("app.summary_system_fmt", polarity=pol_title),
            }[self._color_mode]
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

    def _toggle_language_quick(self) -> None:
        target = "en_US" if get_language() == "zh_CN" else "zh_CN"
        self.apply_language(target, persist=True, animate=True)

    def apply_language(
        self,
        language: str,
        persist: bool = True,
        animate: bool = False,
    ) -> None:
        lang_pref = language if language in VALID_LANGUAGES else "system"
        can_anim = bool(animate and self.isVisible() and self._root.height() > 20)
        old_pm = _render_widget_layer(self._root) if can_anim else None

        self._language = lang_pref
        set_language(lang_pref)
        self.setUpdatesEnabled(False)
        try:
            self.retranslate_ui()
        finally:
            self.setUpdatesEnabled(True)
        self.update()

        if can_anim and old_pm is not None:
            new_pm = _render_widget_layer(self._root)
            self._root_overlay.start_transition(
                old_pm,
                new_pm,
                self._root.rect(),
                duration_ms=170,
                slide_px=0.0,
            )

        if persist and self._cfg.language != lang_pref:
            self._cfg.language = lang_pref
            self.service.apply_config(self._cfg, persist_now=True)

    def retranslate_ui(self) -> None:
        t = self._tokens
        style_title = tr("app.style_glass") if t.is_glass else tr("app.style_steam")
        pol_title = tr("app.polarity_dark") if t.is_dark else tr("app.polarity_light")
        self.setWindowTitle(tr("app.win_title_fmt", style=style_title, polarity=pol_title))

        # Header & Mac toolbar
        self._hdr_title.setText(tr("app.steam_title"))
        self._hdr_sub.setText(tr("app.steam_sub"))
        self._mac_title_lbl.setText(tr(_NAV_DEFS[self.stack.currentIndex()][2]))
        globe_icon = make_nav_icon("globe", QColor(t.text_primary), 14)
        for btn in (self._hdr_lang_btn, self._mac_lang_btn):
            btn.setText(_qt_btn_text(tr("lang.quick_btn")))
            btn.setToolTip(tr("lang.quick_tip"))
            btn.setIcon(globe_icon)
        if is_admin():
            self._admin_widget.setText(tr("hdr.admin_steam"))
            self._mac_admin_widget.setText(tr("hdr.admin_mac"))
        else:
            self._admin_widget.setText(_qt_btn_text(tr("hdr.relaunch_steam")))
            self._mac_admin_widget.setText(_qt_btn_text(tr("hdr.relaunch_mac")))

        # Sidebar
        self._sb_brand_sub.setText(tr("app.sb_brand_sub"))
        self._nav_sec_lbl.setText(tr("app.nav_sec_glass") if t.is_glass else tr("app.nav_sec_steam"))
        self._sb_recal_btn.setText(_qt_btn_text(tr("sb.recal")))
        self._sb_quit_btn.setText(_qt_btn_text(tr("sb.quit")))
        self._last_nav_icon_key = None
        self._refresh_nav_icons()

        # Tab 1: Overview
        self.side_card_l.retranslate_ui()
        self.side_card_r.retranslate_ui()
        self._ov_mode_card.set_texts(tr("ov.mode_title"), tr("ov.mode_sub"))
        self.mode_card_jc1.set_content(
            tr("mode.jc1_badge"),
            tr("mode.jc1_title"),
            [tr("mode.jc1_b1"), tr("mode.jc1_b2"), tr("mode.jc1_b3")],
        )
        self.mode_card_xbox.set_content(
            tr("mode.xbox_badge"),
            tr("mode.xbox_title"),
            [tr("mode.xbox_b1"), tr("mode.xbox_b2"), tr("mode.xbox_b3")],
        )
        self._ov_guide_card.set_texts(tr("ov.guide_title"))
        self._guide_tip_lbl.setText(tr("ov.guide_tip"))
        self._ov_btn_recal.setText(_qt_btn_text(tr("ov.btn_recal")))
        self._ov_btn_rumble.setText(_qt_btn_text(tr("ov.btn_rumble")))
        self._ov_btn_disc.setText(_qt_btn_text(tr("ov.btn_disconnect")))
        self._row_sync_ble.set_texts(tr("ov.sync_title"), tr("ov.sync_sub"))

        # Tab 2: Input Test
        self._in_diag_card.set_texts(tr("in.diag_title"), tr("in.diag_sub"))
        self._in_scope_card.set_texts(tr("in.scope_title"))
        self.diagram_widget.update()
        self.scope_test.update()

        # Tab 3: Calibration
        self._cal_card.set_texts(tr("cal.card_title"), tr("cal.card_sub"))
        self._row_phys.set_texts(tr("cal.phys_title"), tr("cal.phys_sub"))
        self._row_jc1_db.set_texts(tr("cal.jc1_db_title"), tr("cal.jc1_db_sub"))
        self._row_xbox_dz.set_texts(tr("cal.xbox_dz_title"), tr("cal.xbox_dz_sub"))
        self._row_xbox_curve.set_texts(tr("cal.xbox_curve_title"), tr("cal.xbox_curve_sub"))
        self._cal_btn_recal.setText(_qt_btn_text(tr("cal.btn_recal")))
        self._imu_card.set_texts(tr("cal.imu_title"), tr("cal.imu_sub"))
        self.seg_gyro_mode.set_option_labels(
            {"off": tr("cal.gyro_off"), "ads": tr("cal.gyro_ads"), "always": tr("cal.gyro_always")}
        )
        self.seg_gyro_target.set_option_labels(
            {"stick": tr("cal.gyro_target_stick"), "mouse": tr("cal.gyro_target_mouse")}
        )
        self._row_gyro_mode.set_texts(tr("cal.gyro_mode_title"), tr("cal.gyro_mode_sub"))
        self._row_gyro_target.set_texts(tr("cal.gyro_target_title"), tr("cal.gyro_target_sub"))
        self._row_gyro_sens.set_texts(tr("cal.gyro_sens_title"), tr("cal.gyro_sens_sub"))
        self._row_gyro_anti.set_texts(tr("cal.gyro_anti_title"), tr("cal.gyro_anti_sub"))
        self.scope_cal.update()
        self.imu_widget.update()

        # Tab 4: Rumble & Mapping
        self._rm_card.set_texts(tr("rm.card_title"), tr("rm.card_sub"))
        self._row_rumble_en.set_texts(tr("rm.enable_title"), tr("rm.enable_sub"))
        self.seg_xbox_rumble.set_option_labels(
            {
                "hd_stereo": tr("rm.algo_stereo"),
                "hd_mono": tr("rm.algo_mono"),
                "basic": tr("rm.algo_basic"),
            }
        )
        self._row_rumble_algo.set_texts(tr("rm.algo_title"), tr("rm.algo_sub"))
        for kind, tkey in (
            ("left", "rm.test_left"),
            ("right", "rm.test_right"),
            ("stereo", "rm.test_stereo"),
            ("click", "rm.test_click"),
        ):
            self._rm_test_btns[kind].setText(_qt_btn_text(tr(tkey)))
        self._map_card.set_texts(tr("rm.map_title"), tr("rm.map_sub"))
        self.seg_layout.set_option_labels(
            {"xbox": tr("rm.layout_xbox"), "nintendo": tr("rm.layout_nintendo")}
        )
        self._row_layout.set_texts(tr("rm.layout_title"), tr("rm.layout_sub"))
        for cb in (self.cb_gl_map, self.cb_gr_map):
            cb.blockSignals(True)
            for i, (_code, tkey) in enumerate(_EXTRA_BTN_KEYS):
                cb.setItemText(i, tr(tkey))
            cb.blockSignals(False)
        self._row_gl.set_texts(tr("rm.gl_title"), tr("rm.gl_sub"))
        self._row_gr.set_texts(tr("rm.gr_title"), tr("rm.gr_sub"))
        self._row_mouse.set_texts(tr("rm.mouse_title"), tr("rm.mouse_sub"))
        self._row_mouse_sens.set_texts(tr("rm.mouse_sens_title"), tr("rm.mouse_sens_sub"))
        self._row_turbo.set_texts(tr("rm.turbo_title"), tr("rm.turbo_sub"))

        # Slider reset buttons
        reset_txt = tr("common.default")
        for sl in (
            self.sl_phys_travel,
            self.sl_jc1_deadband,
            self.sl_xbox_deadzone,
            self.sl_xbox_curve,
            self.sl_gyro_sens,
            self.sl_gyro_anti_dz,
            self.sl_mouse_sens,
        ):
            sl.set_reset_text(reset_txt)

        # Tab 5: Appearance & Language
        self.lang_card.set_texts(tr("lang.card_title"), tr("lang.card_sub"))
        self.row_language.set_texts(tr("lang.row_title"), tr("lang.row_sub"))
        self.seg_language.set_option_labels(
            {"system": tr("lang.system"), "zh_CN": tr("lang.zh_CN"), "en_US": tr("lang.en_US")}
        )
        self.seg_language.set_current(self._language, emit=False, animate=False)
        self._ap_style_card.set_texts(tr("ap.style_title"), tr("ap.style_sub"))
        self.card_style_glass.set_texts(tr("ap.glass_name"), tr("ap.glass_sub"))
        self.card_style_steam.set_texts(tr("ap.steam_name"), tr("ap.steam_sub"))
        self._ap_mode_card.set_texts(tr("ap.mode_title"), tr("ap.mode_sub"))
        self.card_mode_light.set_texts(tr("ap.mode_light_name"), tr("ap.mode_light_sub"))
        self.card_mode_dark.set_texts(tr("ap.mode_dark_name"), tr("ap.mode_dark_sub"))
        self.card_mode_sys.set_texts(tr("ap.mode_sys_name"), tr("ap.mode_sys_sub"))
        self._ap_mat_card.set_texts(tr("ap.mat_title"), tr("ap.mat_sub"))
        self.seg_glass_variant.set_option_labels(
            {"clear": tr("ap.mat_clear"), "tinted": tr("ap.mat_tinted")}
        )
        self._row_mat.set_texts(tr("ap.mat_row_title"), tr("ap.mat_row_sub"))
        self._row_summary.set_texts(tr("ap.summary_title"), tr("ap.summary_sub"))
        g_txt = tr("app.glass_clear") if self._glass_variant == "clear" else tr("app.glass_tinted")
        cm_txt = {
            "dark": tr("app.summary_dark"),
            "light": tr("app.summary_light"),
            "system": tr("app.summary_system_fmt", polarity=pol_title),
        }[self._color_mode]
        self._appearance_summary_lbl.setText(f"{style_title} · {cm_txt}" + (f" · {g_txt}" if t.is_glass else ""))

        # Tab 6: Diagnostics & About
        self._dg_env_card.set_texts(tr("dg.env_title"))
        for key, tkey in (
            ("admin", "dg.chk_admin"),
            ("dotnet", "dg.chk_dotnet"),
            ("vigem", "dg.chk_vigem"),
            ("pnp", "dg.chk_pnp"),
        ):
            self._diag_rows[key].set_texts(tr(tkey))
        self._row_tray.set_texts(tr("dg.tray_title"), tr("dg.tray_sub"))
        self._dg_btn_refresh.setText(_qt_btn_text(tr("dg.btn_refresh")))
        self._dg_btn_vigem.setText(_qt_btn_text(tr("dg.btn_vigem")))
        self._dg_btn_clean.setText(_qt_btn_text(tr("dg.btn_clean")))
        self._dg_log_card.set_texts(tr("dg.log_title"))
        self._dg_btn_clr.setText(_qt_btn_text(tr("dg.btn_clear_log")))
        self._dg_btn_copy.setText(_qt_btn_text(tr("dg.btn_copy_log")))
        self.about_card.set_texts(tr("dg.about_title"), tr("dg.about_sub"))
        self._row_about.set_texts(f"TwinBridge v{__version__}", tr("dg.about_row_sub"))
        self.btn_about_repo.setText(_qt_btn_text(tr("dg.btn_repo")))
        self.btn_about_issues.setText(_qt_btn_text(tr("dg.btn_issues")))
        self.btn_about_sponsor.setText(_qt_btn_text(tr("dg.btn_sponsor")))
        self.btn_about_sponsor.setToolTip(tr("dg.btn_sponsor_tip"))
        if self._diag_cache is None:
            for lbl in self.diag_labels.values():
                lbl.setText(tr("dg.checking"))
        else:
            self._restyle_diagnostics_labels()

        # Tray menu texts & dynamic status snapshot
        snap = self.service.get_snapshot(include_logs=False)
        if hasattr(self, "_tray_menu"):
            self.tray.setToolTip(tr("app.tray_tooltip"))
            self._tray_act_show.setText(_qt_btn_text(tr("tray.show")))
            self._tray_mode_acts["joycon1"].setText(_qt_btn_text(tr("tray.mode_jc1")))
            self._tray_mode_acts["xbox"].setText(_qt_btn_text(tr("tray.mode_xbox")))
            self._tray_theme_acts["liquid_glass"].setText(_qt_btn_text(tr("tray.theme_glass")))
            self._tray_theme_acts["steam"].setText(_qt_btn_text(tr("tray.theme_steam")))
            self._tray_color_acts["light"].setText(_qt_btn_text(tr("tray.color_light")))
            self._tray_color_acts["dark"].setText(_qt_btn_text(tr("tray.color_dark")))
            self._tray_color_acts["system"].setText(_qt_btn_text(tr("tray.color_system")))
            self._tray_act_lang.setText(_qt_btn_text(tr("lang.tray_switch")))
            self._tray_act_rumble.setText(_qt_btn_text(tr("tray.rumble")))
            self._tray_act_quit.setText(_qt_btn_text(tr("tray.quit")))
            self._last_tray_state_key = None
            self._refresh_tray_menu_state(mode=snap.mode)

        # Force refresh of dynamic header / overview telemetry
        self._last_hdr_mode_txt = ""
        self._last_hdr_side_txt = {"L": "", "R": ""}
        self._last_hdr_side_state = {"L": None, "R": None}
        self._last_vis_fp = None
        self._update_header(snap)
        self.side_card_l.update_side(snap.left)
        self.side_card_r.update_side(snap.right)
        self.mode_card_jc1.set_state(snap.mode == "joycon1", snap.backend_ready, snap.switching_mode)
        self.mode_card_xbox.set_state(snap.mode == "xbox", snap.backend_ready, snap.switching_mode)
        if snap.backend_error:
            self.backend_err_banner.setText(tr("mode.err_prefix", err=snap.backend_error))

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
                err_txt = tr("mode.err_prefix", err=snap.backend_error)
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
            mode_txt = tr("hdr.mode_switching", name=mname)
        elif snap.backend_ready:
            mode_txt = tr("hdr.mode_ready", name=mname)
        else:
            mode_txt = tr("hdr.mode_init", name=mname)
        if mode_txt != self._last_hdr_mode_txt:
            self._last_hdr_mode_txt = mode_txt
            self.hdr_mode_pill.setText(tr("hdr.mode_prefix", mode=mode_txt))
            self._mac_mode_pill.setText(mode_txt)

        for side, pills, st in (
            ("L", (self.hdr_l_pill, self._mac_l_pill), snap.left),
            ("R", (self.hdr_r_pill, self._mac_r_pill), snap.right),
        ):
            if st.connected:
                hz = f"{st.hz:.0f}Hz" if st.hz > 0 else tr("hdr.side_online")
                bat = f" {st.battery_pct}%{'⚡' if st.charging else ''}" if st.battery_pct >= 0 else ""
                txt = tr("hdr.side_connected_fmt", side=side, hz=hz, bat=bat)
                state_kind = "connected"
            elif st.connecting:
                txt = tr("hdr.side_connecting_fmt", side=side)
                state_kind = "connecting"
            else:
                txt = tr("hdr.side_idle_fmt", side=side)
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
                tr("app.tray_min_msg"),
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
