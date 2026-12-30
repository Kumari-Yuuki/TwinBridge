"""Reusable layout helpers, crossfade transitions, and overview cards for MainWindow."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.bridge_service import SideTelemetry
from core.i18n import tr
from core.runtime_paths import is_frozen

from .theme import (
    ThemeTokens,
    _lerp_color,
    get_theme_tokens,
    paint_grouped_card,
)

def _make_scroll_page(content: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(content)
    return area


def _relaunch_as_admin() -> None:
    if sys.platform != "win32":
        return
    if is_frozen():
        exe = sys.executable
        params = " ".join(f'"{a}"' for a in sys.argv[1:])
    else:
        exe = sys.executable
        script = str(Path(__file__).resolve().parents[1] / "gui_main.py")
        params = " ".join([f'"{script}"'] + [f'"{a}"' for a in sys.argv[1:]])
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
    if rc > 32:
        app = QApplication.instance()
        if app is not None:
            for w in app.topLevelWidgets():
                quit_fn = getattr(w, "quit_safely", None)
                if callable(quit_fn):
                    quit_fn()
                    return
            app.quit()


class _CrossfadeOverlay(QWidget):
    """Non-interactive translucent overlay for silky page & appearance crossfades."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._old_pm: Optional[QPixmap] = None
        self._new_pm: Optional[QPixmap] = None
        self._progress: float = 0.0
        self._slide_px: float = 0.0
        self._hidden_widget: Optional[QWidget] = None
        self._bg_color: Optional[QColor] = None
        self._opaque_crossfade: bool = False

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(170)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._on_step)
        self._anim.finished.connect(self._on_finished)
        self.hide()

    def _on_step(self, val) -> None:
        self._progress = float(val)
        self.update()

    def _restore_hidden(self) -> None:
        if self._hidden_widget is not None:
            try:
                self._hidden_widget.show()
            except RuntimeError:
                pass
            self._hidden_widget = None

    def _on_finished(self) -> None:
        self._restore_hidden()
        self._old_pm = None
        self._new_pm = None
        self.hide()

    def start_transition(
        self,
        old_pm: QPixmap,
        new_pm: QPixmap,
        rect,
        duration_ms: int = 170,
        slide_px: float = 0.0,
        hide_widget: Optional[QWidget] = None,
        bg_color: Optional[QColor] = None,
        opaque_crossfade: bool = False,
    ) -> None:
        self._anim.stop()
        self._restore_hidden()
        self._old_pm = old_pm
        self._new_pm = new_pm
        self._progress = 0.0
        self._slide_px = float(slide_px)
        self._hidden_widget = hide_widget
        self._bg_color = bg_color
        self._opaque_crossfade = bool(opaque_crossfade)
        if self._hidden_widget is not None:
            self._hidden_widget.hide()
        self.setGeometry(rect)
        self.raise_()
        self.show()
        self._anim.setDuration(duration_ms)
        self._anim.start()

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        t = self._progress
        if self._bg_color is not None:
            p.fillRect(self.rect(), self._bg_color)
        if self._opaque_crossfade:
            if self._old_pm is not None:
                p.setOpacity(1.0)
                p.drawPixmap(QPointF(0.0, 0.0), self._old_pm)
            if self._new_pm is not None:
                p.setOpacity(min(1.0, max(0.0, t)))
                p.drawPixmap(QPointF(0.0, 0.0), self._new_pm)
        else:
            if self._old_pm is not None:
                p.setOpacity(max(0.0, 1.0 - t))
                dy_old = -self._slide_px * 0.55 * t if self._slide_px else 0.0
                p.drawPixmap(QPointF(0.0, dy_old), self._old_pm)
            if self._new_pm is not None:
                p.setOpacity(min(1.0, t))
                dy_new = self._slide_px * (1.0 - t) if self._slide_px else 0.0
                p.drawPixmap(QPointF(0.0, dy_new), self._new_pm)
        p.end()


def _render_widget_layer(
    widget: QWidget,
    flags=QWidget.RenderFlag.DrawChildren,
    bg_color: Optional[QColor] = None,
) -> QPixmap:
    w, h = max(1, widget.width()), max(1, widget.height())
    dpr = max(1.0, float(widget.devicePixelRatioF()))
    pm = QPixmap(int(round(w * dpr)), int(round(h * dpr)))
    pm.setDevicePixelRatio(dpr)
    pm.fill(bg_color if bg_color is not None else Qt.GlobalColor.transparent)
    widget.render(pm, flags=flags)
    return pm


class _ModeCard(QFrame):
    clicked = pyqtSignal(str)

    def __init__(self, mode_key: str, badge: str, title: str, bullets: list[str]) -> None:
        super().__init__()
        self.mode_key = mode_key
        self._tokens: ThemeTokens = get_theme_tokens()
        self._active = False
        self._hover_t = 0.0
        self._active_t = 0.0
        self._last_state: Optional[tuple] = None
        self.setObjectName("ModeCard")
        self.setProperty("active", "false")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(140)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._set_hover_t)

        self._active_anim = QVariantAnimation(self)
        self._active_anim.setDuration(180)
        self._active_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._active_anim.valueChanged.connect(self._set_active_t)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(7)

        top = QHBoxLayout()
        self.badge_lbl = QLabel(badge)
        self.badge_lbl.setObjectName("ModeBadge")
        self.state_lbl = QLabel(tr("mode.standby"))
        top.addWidget(self.badge_lbl)
        top.addStretch()
        top.addWidget(self.state_lbl)
        lay.addLayout(top)

        self._title_lbl = QLabel(title)
        self._title_lbl.setObjectName("ModeTitle")
        lay.addWidget(self._title_lbl)

        self._bullet_lbls: list[QLabel] = []
        for b in bullets:
            lbl = QLabel(f"• {b}")
            lbl.setObjectName("ModeBullet")
            lbl.setWordWrap(True)
            self._bullet_lbls.append(lbl)
            lay.addWidget(lbl)

        self.action_btn = QPushButton(tr("mode.btn_switch"))
        self.action_btn.setProperty("class", "SteamPrimary")
        self.action_btn.clicked.connect(lambda: self.clicked.emit(self.mode_key))
        lay.addSpacing(4)
        lay.addWidget(self.action_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        self.apply_tokens(self._tokens)

    def set_content(self, badge: str, title: str, bullets: list[str]) -> None:
        self.badge_lbl.setText(badge)
        self._title_lbl.setText(title)
        for lbl, txt in zip(self._bullet_lbls, bullets):
            lbl.setText(f"• {txt}")
        self._last_state = None

    def _set_hover_t(self, val) -> None:
        self._hover_t = float(val)
        self.update()

    def _set_active_t(self, val) -> None:
        self._active_t = float(val)
        self.update()

    def enterEvent(self, ev) -> None:
        if self._tokens.is_glass:
            self._hover_anim.stop()
            self._hover_anim.setStartValue(self._hover_t)
            self._hover_anim.setEndValue(1.0)
            self._hover_anim.start()
        super().enterEvent(ev)

    def leaveEvent(self, ev) -> None:
        if self._tokens.is_glass:
            self._hover_anim.stop()
            self._hover_anim.setStartValue(self._hover_t)
            self._hover_anim.setEndValue(0.0)
            self._hover_anim.start()
        super().leaveEvent(ev)

    def apply_tokens(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self._last_state = None
        self.update()

    def set_theme(self, theme: str) -> None:
        self.apply_tokens(get_theme_tokens(theme, self._tokens.color_mode, self._tokens.glass_variant))

    def paintEvent(self, ev) -> None:
        if self._tokens.is_glass:
            p = QPainter(self)
            r = QRectF(self.rect()).adjusted(0.8, 0.8, -0.8, -0.8)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            accent = QColor(self._tokens.accent)
            base_idle = (
                QColor(255, 255, 255, 16 if self._tokens.glass_variant == "clear" else 10)
                if self._tokens.is_dark
                else QColor(0, 0, 0, 12 if self._tokens.glass_variant == "clear" else 8)
            )
            hover_fill = (
                QColor(255, 255, 255, 28)
                if self._tokens.is_dark
                else QColor(0, 0, 0, 20)
            )
            active_fill = QColor(accent.red(), accent.green(), accent.blue(), 26 if self._tokens.is_dark else 20)
            fill = _lerp_color(_lerp_color(base_idle, hover_fill, self._hover_t), active_fill, self._active_t)
            p.setBrush(fill)
            if self._active_t > 0.02:
                bd = QColor(accent.red(), accent.green(), accent.blue(), int(round(255 * self._active_t)))
                p.setPen(QPen(bd, 1.6))
            else:
                p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(r, 11.0, 11.0)
            p.end()
            return
        super().paintEvent(ev)

    def set_state(self, active: bool, ready: bool, switching: bool) -> None:
        key = (bool(active), bool(ready), bool(switching), self._tokens.ui_theme, self._tokens.is_dark, self._tokens.glass_variant)
        if key == self._last_state:
            return
        prev_active = self._active
        self._last_state = key
        self._active = bool(active)

        target_t = 1.0 if self._active else 0.0
        if not self.isVisible():
            self._active_anim.stop()
            self._active_t = target_t
        else:
            self._active_anim.stop()
            self._active_anim.setStartValue(self._active_t)
            self._active_anim.setEndValue(target_t)
            self._active_anim.start()

        if (prev_active != self._active or self.property("active") != ("true" if active else "false")) and not self._tokens.is_glass:
            self.setProperty("active", "true" if active else "false")
            self.style().unpolish(self)
            self.style().polish(self)
        else:
            self.setProperty("active", "true" if active else "false")

        t = self._tokens
        ok_fg = "#15803D" if (t.is_glass and not t.is_dark) else t.success
        warn_fg = "#92400E" if (t.is_glass and not t.is_dark) else t.warning
        if active:
            if switching:
                self.state_lbl.setText(tr("mode.switching"))
                self.state_lbl.setStyleSheet(f"color: {warn_fg}; font-size: 12px; font-weight: 600;")
            elif ready:
                self.state_lbl.setText(tr("mode.active"))
                self.state_lbl.setStyleSheet(f"color: {ok_fg}; font-size: 12px; font-weight: 600;")
            else:
                self.state_lbl.setText(tr("mode.error"))
                self.state_lbl.setStyleSheet(f"color: {t.danger}; font-size: 12px; font-weight: 600;")
            self.action_btn.setText(tr("mode.btn_active"))
            self.action_btn.setEnabled(False)
        else:
            self.state_lbl.setText(tr("mode.standby"))
            self.state_lbl.setStyleSheet(f"color: {t.text_secondary}; font-size: 12px; font-weight: 500;")
            self.action_btn.setText(tr("mode.btn_switch"))
            self.action_btn.setEnabled(not switching)
        self.update()

    def mousePressEvent(self, ev) -> None:
        if ev.button() == Qt.MouseButton.LeftButton and self.action_btn.isEnabled():
            self.clicked.emit(self.mode_key)
        super().mousePressEvent(ev)


class _SideStatusCard(QFrame):
    def __init__(self, side: str, accent: str) -> None:
        super().__init__()
        self.side = side
        self.accent = accent
        self._tokens: ThemeTokens = get_theme_tokens()
        self._connected = False
        self._last_pill_key: Optional[tuple] = None
        self._last_meta: str = ""
        self._last_pkt: str = ""
        self.setObjectName("SideStatusCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(6)

        head = QHBoxLayout()
        self._dot_lbl = QLabel("●")
        self._dot_lbl.setObjectName(f"SideDot{side}")
        self._title_lbl = QLabel(tr("side.left_title") if side == "L" else tr("side.right_title"))
        self._title_lbl.setObjectName(f"SideTitle{side}")
        self.pill = QLabel(tr("side.idle"))
        head.addWidget(self._dot_lbl)
        head.addWidget(self._title_lbl)
        head.addStretch()
        head.addWidget(self.pill)
        lay.addLayout(head)

        self.meta_lbl = QLabel(tr("side.meta_fmt", addr="--", hz="-- Hz", bat="--"))
        self.meta_lbl.setObjectName("SideMeta")
        self.meta_lbl.setWordWrap(True)
        self.pkt_lbl = QLabel(tr("side.pkt_fmt", pkts=0, rx=2048, ry=2048))
        self.pkt_lbl.setObjectName("SidePkt")
        self.pkt_lbl.setWordWrap(True)
        lay.addWidget(self.meta_lbl)
        lay.addWidget(self.pkt_lbl)

    def retranslate_ui(self) -> None:
        self._title_lbl.setText(tr("side.left_title") if self.side == "L" else tr("side.right_title"))
        self._last_pill_key = None
        self._last_meta = ""
        self._last_pkt = ""

    def apply_tokens(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self._last_pill_key = None
        self.update()

    def set_theme(self, theme: str) -> None:
        self.apply_tokens(get_theme_tokens(theme, self._tokens.color_mode, self._tokens.glass_variant))

    def paintEvent(self, ev) -> None:
        if self._tokens.is_glass:
            p = QPainter(self)
            paint_grouped_card(
                p,
                QRectF(self.rect()),
                self._tokens,
                radius=14.0,
                active=False,
            )
            p.end()
            return
        super().paintEvent(ev)

    def update_side(self, st: SideTelemetry) -> None:
        self._connected = bool(st.connected)
        t = self._tokens
        if st.connected:
            state_kind = "connected"
        elif st.connecting:
            state_kind = "connecting"
        else:
            state_kind = "idle"
        pill_key = (state_kind, t.ui_theme, t.is_dark, t.glass_variant)
        if pill_key != self._last_pill_key:
            self._last_pill_key = pill_key
            ok_fg = "#15803D" if (t.is_glass and not t.is_dark) else t.success
            warn_fg = "#92400E" if (t.is_glass and not t.is_dark) else t.warning
            pill_r = 10 if t.is_glass else 2
            if state_kind == "connected":
                self.pill.setText(tr("side.connected"))
                bg = "rgba(48,209,88,0.16)" if t.is_dark else "rgba(22,163,74,0.13)"
                self.pill.setStyleSheet(
                    f"background-color: {bg}; color: {ok_fg}; border: none; border-radius: {pill_r}px; padding: 3px 10px; font-size: 11px; font-weight: 600;"
                )
            elif state_kind == "connecting":
                self.pill.setText(tr("side.handshaking"))
                bg = "rgba(255,159,10,0.16)" if t.is_dark else "rgba(217,119,6,0.13)"
                self.pill.setStyleSheet(
                    f"background-color: {bg}; color: {warn_fg}; border: none; border-radius: {pill_r}px; padding: 3px 10px; font-size: 11px; font-weight: 600;"
                )
            else:
                self.pill.setText(tr("side.idle"))
                bg = "rgba(120,120,128,0.16)" if t.is_glass else t.bg_inset
                self.pill.setStyleSheet(
                    f"background-color: {bg}; color: {t.text_secondary}; border: none; border-radius: {pill_r}px; padding: 3px 10px; font-size: 11px; font-weight: 600;"
                )

        addr = st.address or "--"
        if st.connected and st.hz > 0:
            hz_txt = (
                f"{st.hz:4.0f} Hz ({st.conn_interval_ms:.0f}ms)"
                if st.conn_interval_ms > 0
                else f"{st.hz:4.0f} Hz"
            )
        else:
            hz_txt = "-- Hz"
        if st.battery_pct >= 0:
            bat_txt = f"{st.battery_pct}%{tr('side.charging_tag') if st.charging else ''}"
        else:
            bat_txt = "--"
        meta = tr("side.meta_fmt", addr=addr, hz=hz_txt, bat=bat_txt)
        pkt = tr("side.pkt_fmt", pkts=st.packets, rx=st.raw_x, ry=st.raw_y)
        if meta != self._last_meta:
            self._last_meta = meta
            self.meta_lbl.setText(meta)
        if pkt != self._last_pkt:
            self._last_pkt = pkt
            self.pkt_lbl.setText(pkt)



__all__ = [
    "_make_scroll_page",
    "_relaunch_as_admin",
    "_CrossfadeOverlay",
    "_render_widget_layer",
    "_ModeCard",
    "_SideStatusCard",
]
