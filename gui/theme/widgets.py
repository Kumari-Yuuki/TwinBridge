"""Custom themed Qt widgets for Steam Classic and Liquid Glass control surfaces."""

from __future__ import annotations

from typing import Callable, Iterable, Optional

from PyQt6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QTimer, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from core.i18n import tr

from .backdrop import paint_floating_glass_panel, paint_grouped_card, sync_windows_menu_backdrop
from .tokens import (
    ThemeTokens,
    _lerp_color,
    _parse_color,
    get_theme_tokens,
)

class AmbientGlassRoot(QWidget):
    """Window canvas with cached QPixmap layer & DWM Acrylic transparency support."""

    def __init__(self, tokens: Optional[ThemeTokens] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("RootWindow")
        self._tokens = tokens or get_theme_tokens()
        self._dwm_active = False
        self._bg_cache: Optional[QPixmap] = None
        self._bg_key: Optional[tuple] = None

    def set_dwm_active(self, active: bool) -> None:
        b = bool(active)
        if b != self._dwm_active:
            self._dwm_active = b
            self._bg_cache = None
            self.update()

    def apply_tokens(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self._bg_cache = None
        self.update()

    def set_theme(self, theme: str) -> None:
        self.apply_tokens(get_theme_tokens(theme, self._tokens.color_mode, self._tokens.glass_variant))

    def _ensure_bg_cache(self) -> QPixmap:
        w, h = max(1, self.width()), max(1, self.height())
        dpr = max(1.0, float(self.devicePixelRatioF()))
        t = self._tokens
        key = (w, h, dpr, t.ui_theme, t.is_dark, t.glass_variant, self._dwm_active)
        if self._bg_cache is not None and self._bg_key == key:
            return self._bg_cache

        pm = QPixmap(int(round(w * dpr)), int(round(h * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0, 0, w, h)

        if not t.is_glass:
            p.fillRect(rect, QColor(t.bg_window))
        elif self._dwm_active:
            # Let Windows 11 DWM Acrylic / Mica shine directly through the translucent veil
            p.fillRect(rect, _parse_color(t.canvas_veil))
            if t.glass_variant == "clear":
                if t.is_dark:
                    blooms = (
                        (w * 0.08, h * 0.16, max(w, h) * 0.38, QColor(10, 132, 255, 42)),
                        (w * 0.90, h * 0.12, max(w, h) * 0.34, QColor(94, 92, 230, 30)),
                        (w * 0.12, h * 0.88, max(w, h) * 0.34, QColor(48, 209, 88, 20)),
                    )
                else:
                    blooms = (
                        (w * 0.08, h * 0.14, max(w, h) * 0.40, QColor(0, 122, 255, 36)),
                        (w * 0.90, h * 0.10, max(w, h) * 0.36, QColor(129, 140, 248, 28)),
                        (w * 0.14, h * 0.86, max(w, h) * 0.36, QColor(52, 199, 89, 22)),
                    )
            else:
                if t.is_dark:
                    blooms = ((w * 0.08, h * 0.18, max(w, h) * 0.36, QColor(10, 132, 255, 34)),)
                else:
                    blooms = ((w * 0.08, h * 0.16, max(w, h) * 0.38, QColor(0, 122, 255, 28)),)
            for bx, by, rad, col in blooms:
                g = QRadialGradient(QPointF(bx, by), rad)
                g.setColorAt(0.0, col)
                g.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
                p.fillRect(rect, QBrush(g))
        else:
            # Rich atmospheric fallback for Win10 or when OS transparency is disabled
            p.fillRect(rect, QColor(t.bg_window))
            if t.is_dark:
                blooms = (
                    (w * 0.10, h * 0.18, max(w, h) * 0.46, QColor(10, 132, 255, 78 if t.glass_variant == "clear" else 42)),
                    (w * 0.86, h * 0.16, max(w, h) * 0.42, QColor(94, 92, 230, 58 if t.glass_variant == "clear" else 30)),
                    (w * 0.62, h * 0.86, max(w, h) * 0.44, QColor(45, 212, 191, 44 if t.glass_variant == "clear" else 22)),
                )
            else:
                blooms = (
                    (w * 0.10, h * 0.16, max(w, h) * 0.48, QColor(56, 189, 248, 86 if t.glass_variant == "clear" else 40)),
                    (w * 0.84, h * 0.20, max(w, h) * 0.44, QColor(129, 140, 248, 66 if t.glass_variant == "clear" else 28)),
                    (w * 0.64, h * 0.86, max(w, h) * 0.42, QColor(52, 211, 153, 42 if t.glass_variant == "clear" else 20)),
                )
            for bx, by, rad, col in blooms:
                g = QRadialGradient(QPointF(bx, by), rad)
                g.setColorAt(0.0, col)
                g.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
                p.fillRect(rect, QBrush(g))

        p.end()
        self._bg_cache = pm
        self._bg_key = key
        return pm

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        # CompositionMode_Source prevents alpha accumulation across partial repaints on WA_TranslucentBackground
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.drawPixmap(0, 0, self._ensure_bg_cache())
        p.end()


class FloatingSidebarFrame(QFrame):
    """Left sidebar: docked Steam rail or cached macOS Tahoe Liquid Glass panel with gliding active pill."""

    def __init__(self, tokens: Optional[ThemeTokens] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._tokens = tokens or get_theme_tokens()
        self.setObjectName("NavRail")
        self._panel_cache: Optional[QPixmap] = None
        self._panel_key: Optional[tuple] = None
        self._active_btn: Optional[QWidget] = None
        self._pill_y: float = 0.0
        self._pill_h: float = 0.0
        self._pill_start_y: float = 0.0
        self._pill_start_h: float = 0.0
        self._pill_target_y: float = 0.0
        self._pill_target_h: float = 0.0

        self._pill_anim = QVariantAnimation(self)
        self._pill_anim.setDuration(185)
        self._pill_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._pill_anim.setStartValue(0.0)
        self._pill_anim.setEndValue(1.0)
        self._pill_anim.valueChanged.connect(self._on_pill_step)

    def _on_pill_step(self, val) -> None:
        t = float(val)
        self._pill_y = self._pill_start_y + (self._pill_target_y - self._pill_start_y) * t
        self._pill_h = self._pill_start_h + (self._pill_target_h - self._pill_start_h) * t
        self.update()

    def set_active_button(self, btn: Optional[QWidget], animate: bool = True) -> None:
        self._active_btn = btn
        if btn is None:
            return
        geo = btn.geometry()
        if geo.height() <= 0:
            return
        ty, th = float(geo.y()), float(geo.height())
        if not animate or not self.isVisible() or self._pill_h <= 0.0:
            self._pill_anim.stop()
            self._pill_y, self._pill_h = ty, th
            self._pill_target_y, self._pill_target_h = ty, th
            self.update()
            return
        if abs(ty - self._pill_target_y) < 0.5 and abs(th - self._pill_target_h) < 0.5:
            return
        self._pill_anim.stop()
        self._pill_start_y, self._pill_start_h = self._pill_y, self._pill_h
        self._pill_target_y, self._pill_target_h = ty, th
        self._pill_anim.start()

    def sync_pill_geometry(self) -> None:
        if self._active_btn is not None and self._active_btn.geometry().height() > 0:
            geo = self._active_btn.geometry()
            ny, nh = float(geo.y()), float(geo.height())
            changed = abs(ny - self._pill_y) >= 0.5 or abs(nh - self._pill_h) >= 0.5
            self._pill_anim.stop()
            self._pill_y, self._pill_h = ny, nh
            self._pill_target_y, self._pill_target_h = ny, nh
            if changed:
                self.update()

    def apply_tokens(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self._panel_cache = None
        self.sync_pill_geometry()
        self.update()

    def set_theme(self, theme: str) -> None:
        self.apply_tokens(get_theme_tokens(theme, self._tokens.color_mode, self._tokens.glass_variant))

    def resizeEvent(self, ev) -> None:
        self._panel_cache = None
        super().resizeEvent(ev)
        self.sync_pill_geometry()

    def _ensure_panel_cache(self) -> QPixmap:
        w, h = max(1, self.width()), max(1, self.height())
        dpr = max(1.0, float(self.devicePixelRatioF()))
        t = self._tokens
        key = (w, h, dpr, t.is_dark, t.glass_variant)
        if self._panel_cache is not None and self._panel_key == key:
            return self._panel_cache
        pm = QPixmap(int(round(w * dpr)), int(round(h * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        inset = QRectF(0, 0, w, h).adjusted(12.0, 12.0, -12.0, -16.0)
        paint_floating_glass_panel(p, inset, t, radius=20.0)
        p.end()
        self._panel_cache = pm
        self._panel_key = key
        return pm

    def paintEvent(self, ev) -> None:
        if not self._tokens.is_glass:
            super().paintEvent(ev)
            if self._active_btn is not None and self._pill_h > 0.0:
                p = QPainter(self)
                p.setPen(Qt.PenStyle.NoPen)
                bar_w = max(1.0, float(self.width()) - 1.0)
                bar_r = QRectF(0.0, self._pill_y, bar_w, self._pill_h)
                grad = QLinearGradient(bar_r.left(), bar_r.top(), bar_r.right(), bar_r.top())
                if self._tokens.is_dark:
                    grad.setColorAt(0.0, QColor(26, 159, 255, 72))
                    grad.setColorAt(1.0, QColor(26, 159, 255, 20))
                else:
                    grad.setColorAt(0.0, QColor(2, 132, 199, 46))
                    grad.setColorAt(1.0, QColor(2, 132, 199, 15))
                p.fillRect(bar_r, QBrush(grad))
                p.fillRect(QRectF(0.0, self._pill_y, 3.0, self._pill_h), QColor(self._tokens.accent))
                p.end()
            return
        p = QPainter(self)
        p.drawPixmap(0, 0, self._ensure_panel_cache())
        # Gliding translucent active navigation capsule
        if self._active_btn is not None and self._pill_h > 0.0:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            bx = float(self._active_btn.geometry().x())
            bw = float(self._active_btn.geometry().width())
            pill_r = QRectF(bx, self._pill_y, bw, self._pill_h)
            fill = _parse_color(self._tokens.nav_active_bg)
            border = _parse_color(self._tokens.nav_active_border)
            p.setBrush(fill)
            p.setPen(QPen(border, 1.0) if border.alpha() > 0 else Qt.PenStyle.NoPen)
            p.drawRoundedRect(pill_r, 10.0, 10.0)
        p.end()


class GlassChromeFrame(QFrame):
    """Docked top header bar used in Steam Classic mode."""

    def __init__(self, edge: str = "bottom", theme: str = "steam", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._edge = edge
        self._tokens = get_theme_tokens(theme)

    def apply_tokens(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self.update()

    def set_theme(self, theme: str) -> None:
        self.apply_tokens(get_theme_tokens(theme, self._tokens.color_mode, self._tokens.glass_variant))




class SteamCard(QFrame):
    """Content section: bordered card in Steam; calm frosted Inset Grouped container in Liquid Glass."""

    def __init__(self, title: str = "", subtitle: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("SteamCard")
        self._tokens = get_theme_tokens()
        self.body_layout = QVBoxLayout(self)
        self.body_layout.setContentsMargins(18, 16, 18, 16)
        self.body_layout.setSpacing(10)
        self._title_lbl: Optional[QLabel] = None
        self._sub_lbl: Optional[QLabel] = None
        if title:
            self._title_lbl = QLabel(title)
            self._title_lbl.setObjectName("CardTitle")
            self.body_layout.addWidget(self._title_lbl)
        if subtitle:
            self._sub_lbl = QLabel(subtitle)
            self._sub_lbl.setObjectName("CardSubtitle")
            self._sub_lbl.setWordWrap(True)
            self.body_layout.addWidget(self._sub_lbl)

    def set_texts(self, title: str, subtitle: str = "") -> None:
        if self._title_lbl is not None:
            self._title_lbl.setText(title)
        if self._sub_lbl is not None:
            self._sub_lbl.setText(subtitle)
            self._sub_lbl.setVisible(bool(subtitle))
        elif subtitle:
            self._sub_lbl = QLabel(subtitle)
            self._sub_lbl.setObjectName("CardSubtitle")
            self._sub_lbl.setWordWrap(True)
            insert_at = 1 if self._title_lbl is not None else 0
            self.body_layout.insertWidget(insert_at, self._sub_lbl)

    def _refresh_row_dividers(self) -> None:
        rows: list[SteamSettingRow] = []
        for i in range(self.body_layout.count()):
            item = self.body_layout.itemAt(i)
            w = item.widget() if item is not None else None
            if isinstance(w, SteamSettingRow):
                rows.append(w)
        for idx, row in enumerate(rows):
            row.set_is_last(idx == len(rows) - 1)

    def apply_tokens(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        if tokens.is_glass:
            self.body_layout.setContentsMargins(18, 16, 18, 14)
            self.body_layout.setSpacing(4)
        else:
            self.body_layout.setContentsMargins(18, 16, 18, 16)
            self.body_layout.setSpacing(10)
        self._refresh_row_dividers()
        self.update()

    def set_theme(self, theme: str) -> None:
        self.apply_tokens(get_theme_tokens(theme, self._tokens.color_mode, self._tokens.glass_variant))

    def paintEvent(self, ev) -> None:
        if self._tokens.is_glass:
            p = QPainter(self)
            paint_grouped_card(p, QRectF(self.rect()), self._tokens, radius=14.0)
            p.end()
            return
        super().paintEvent(ev)


class SteamToggle(QCheckBox):
    """Smoothly animated Apple / SteamOS capsule switch with liquid press stretch."""

    def __init__(self, checked: bool = False, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._tokens = get_theme_tokens()
        self._pos = 1.0 if checked else 0.0
        self._press = 0.0

        self._pos_anim = QVariantAnimation(self)
        self._pos_anim.setDuration(175)
        self._pos_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._pos_anim.valueChanged.connect(self._set_pos)

        self._press_anim = QVariantAnimation(self)
        self._press_anim.setDuration(90)
        self._press_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._press_anim.valueChanged.connect(self._set_press)

        self.setChecked(checked)
        self.toggled.connect(self._on_toggled_anim)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(46, 26)

    def _set_pos(self, val) -> None:
        self._pos = float(val)
        self.update()

    def _set_press(self, val) -> None:
        self._press = float(val)
        self.update()

    def _on_toggled_anim(self, checked: bool) -> None:
        target = 1.0 if checked else 0.0
        if not self.isVisible() or self.signalsBlocked():
            self._pos_anim.stop()
            self._pos = target
            self.update()
            return
        self._pos_anim.stop()
        self._pos_anim.setStartValue(self._pos)
        self._pos_anim.setEndValue(target)
        self._pos_anim.start()

    def setChecked(self, checked: bool) -> None:
        super().setChecked(checked)
        if not self.isVisible() or self.signalsBlocked():
            self._pos_anim.stop()
            self._pos = 1.0 if checked else 0.0
            self.update()

    def mousePressEvent(self, ev) -> None:
        if ev.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._press_anim.stop()
            self._press_anim.setStartValue(self._press)
            self._press_anim.setEndValue(1.0)
            self._press_anim.start()
        super().mousePressEvent(ev)

    def mouseReleaseEvent(self, ev) -> None:
        self._press_anim.stop()
        self._press_anim.setStartValue(self._press)
        self._press_anim.setEndValue(0.0)
        self._press_anim.start()
        super().mouseReleaseEvent(ev)

    def apply_tokens(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self.update()

    def set_theme(self, theme: str) -> None:
        self.apply_tokens(get_theme_tokens(theme, self._tokens.color_mode, self._tokens.glass_variant))

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        off_col = _parse_color(self._tokens.switch_off)
        on_col = QColor(self._tokens.accent)
        track = _lerp_color(off_col, on_col, self._pos)
        if not self.isEnabled():
            track.setAlpha(int(track.alpha() * 0.42))

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track)
        if self._tokens.is_glass:
            p.drawRoundedRect(QRectF(0, 1, w, h - 2), (h - 2) / 2.0, (h - 2) / 2.0)
            knob_d = h - 6.0
            stretch = 3.5 * self._press
            kw = knob_d + stretch
            kx = 3.0 + self._pos * (w - kw - 6.0)
            p.setBrush(QColor(0, 0, 0, 48))
            p.drawRoundedRect(QRectF(kx, 4.2, kw, knob_d), knob_d / 2.0, knob_d / 2.0)
            p.setBrush(QColor("#FFFFFF"))
            p.drawRoundedRect(QRectF(kx, 3.0, kw, knob_d), knob_d / 2.0, knob_d / 2.0)
        else:
            p.drawRoundedRect(QRectF(0, 2, w, h - 4), (h - 4) / 2.0, (h - 4) / 2.0)
            knob_d = h - 8.0
            stretch = 2.5 * self._press
            kw = knob_d + stretch
            kx = 4.0 + self._pos * (w - kw - 8.0)
            p.setBrush(QColor("#FFFFFF") if self.isEnabled() else QColor("#94A3B8"))
            p.drawRoundedRect(QRectF(kx, 4.0, kw, knob_d), knob_d / 2.0, knob_d / 2.0)
        p.end()


class SteamSlider(QWidget):
    """Horizontal slider with tabular value readout and one-click reset."""

    valueChangedFloat = pyqtSignal(float)

    def __init__(
        self,
        minimum: float,
        maximum: float,
        step: float,
        value: float,
        default_value: float,
        formatter: Optional[Callable[[float], str]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._min = float(minimum)
        self._max = float(maximum)
        self._step = float(step)
        self._default = float(default_value)
        self._scale = max(1, int(round(1.0 / self._step)))
        self._fmt = formatter or (lambda v: f"{v:.2f}")
        self._tokens = get_theme_tokens()

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setObjectName("SteamRange")
        self.slider.setMinimum(int(round(self._min * self._scale)))
        self.slider.setMaximum(int(round(self._max * self._scale)))
        self.slider.setSingleStep(1)
        self.slider.setFixedWidth(200)

        self.val_label = QLabel()
        self.val_label.setObjectName("SliderVal")
        self.val_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.val_label.setFixedWidth(74)

        self.reset_btn = QPushButton(tr("common.default"))
        self.reset_btn.setProperty("class", "SteamSecondary")
        self.reset_btn.setFixedWidth(62)
        self.reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        lay.addWidget(self.slider)
        lay.addWidget(self.val_label)
        lay.addWidget(self.reset_btn)

        self.slider.valueChanged.connect(self._on_int_changed)
        self.reset_btn.clicked.connect(lambda: self.set_float_value(self._default, emit=True))
        self.set_float_value(value, emit=False)

    def set_reset_text(self, text: str) -> None:
        self.reset_btn.setText(text)

    def apply_tokens(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens

    def set_theme(self, theme: str) -> None:
        self.apply_tokens(get_theme_tokens(theme, self._tokens.color_mode, self._tokens.glass_variant))

    def _on_int_changed(self, raw: int) -> None:
        v = raw / float(self._scale)
        self.val_label.setText(self._fmt(v))
        self.valueChangedFloat.emit(v)

    def value_float(self) -> float:
        return self.slider.value() / float(self._scale)

    def set_float_value(self, value: float, emit: bool = False) -> None:
        clamped = max(self._min, min(self._max, float(value)))
        raw = int(round(clamped * self._scale))
        if not emit:
            self.slider.blockSignals(True)
        self.slider.setValue(raw)
        self.val_label.setText(self._fmt(raw / float(self._scale)))
        if not emit:
            self.slider.blockSignals(False)


class _SegmentedTrack(QFrame):
    """Paints segmented control track + smoothly gliding active thumb pill."""

    def __init__(self, owner: "SteamSegmented") -> None:
        super().__init__(owner)
        self._owner = owner

    def paintEvent(self, _ev) -> None:
        o = self._owner
        t = o._tokens
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        outer_r = 9.0 if t.is_glass else 2.0
        thumb_r = 6.0 if t.is_glass else 1.0
        p.setBrush(_parse_color(t.seg_track))
        p.setPen(Qt.PenStyle.NoPen if t.is_glass else QPen(_parse_color(t.card_border), 1.0))
        p.drawRoundedRect(r, outer_r, outer_r)

        if o._thumb_w > 0.0:
            tr = QRectF(o._thumb_x, 3.0, o._thumb_w, max(1.0, self.height() - 6.0))
            if t.is_glass and not t.is_dark:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(0, 0, 0, 22))
                p.drawRoundedRect(tr.translated(0, 1.0), 6.0, 6.0)
            p.setBrush(_parse_color(t.seg_active_bg))
            bd = _parse_color(t.seg_active_border)
            p.setPen(QPen(bd, 1.0) if bd.alpha() > 0 else Qt.PenStyle.NoPen)
            p.drawRoundedRect(tr, thumb_r, thumb_r)
        p.end()


class SteamSegmented(QWidget):
    """Capsule segmented control with gliding active thumb animation."""

    choiceChanged = pyqtSignal(str)

    def __init__(
        self,
        options: Iterable[tuple[str, str]],
        current_key: str,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._buttons: dict[str, QPushButton] = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._tokens = get_theme_tokens()
        self._current_key = current_key

        self._thumb_x = 0.0
        self._thumb_w = 0.0
        self._start_x = 0.0
        self._start_w = 0.0
        self._target_x = 0.0
        self._target_w = 0.0

        self._thumb_anim = QVariantAnimation(self)
        self._thumb_anim.setDuration(190)
        self._thumb_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._thumb_anim.setStartValue(0.0)
        self._thumb_anim.setEndValue(1.0)
        self._thumb_anim.valueChanged.connect(self._on_thumb_step)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self._frame = _SegmentedTrack(self)
        inner = QHBoxLayout(self._frame)
        inner.setContentsMargins(3, 3, 3, 3)
        inner.setSpacing(2)

        for key, text in options:
            btn = QPushButton(text, self._frame)
            btn.setObjectName("SegBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _chk, k=key: self._on_btn_clicked(k))
            self._group.addButton(btn)
            self._buttons[key] = btn
            inner.addWidget(btn)

        lay.addWidget(self._frame)
        self.set_current(current_key, emit=False, animate=False)

    def _on_btn_clicked(self, key: str) -> None:
        self._current_key = key
        self._move_thumb(key, animate=True)
        self.choiceChanged.emit(key)

    def _on_thumb_step(self, val) -> None:
        u = float(val)
        self._thumb_x = self._start_x + (self._target_x - self._start_x) * u
        self._thumb_w = self._start_w + (self._target_w - self._start_w) * u
        self._frame.update()

    def _move_thumb(self, key: str, animate: bool) -> None:
        btn = self._buttons.get(key)
        if btn is None:
            return
        geo = btn.geometry()
        if geo.width() <= 0:
            return
        tx, tw = float(geo.x()), float(geo.width())
        if not animate or not self.isVisible() or self._thumb_w <= 0.0:
            self._thumb_anim.stop()
            self._thumb_x, self._thumb_w = tx, tw
            self._target_x, self._target_w = tx, tw
            self._frame.update()
            return
        if abs(tx - self._target_x) < 0.5 and abs(tw - self._target_w) < 0.5:
            return
        self._thumb_anim.stop()
        self._start_x, self._start_w = self._thumb_x, self._thumb_w
        self._target_x, self._target_w = tx, tw
        self._thumb_anim.start()

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self._move_thumb(self._current_key, animate=False)

    def showEvent(self, ev) -> None:
        super().showEvent(ev)
        self._move_thumb(self._current_key, animate=False)

    def set_option_labels(self, labels: dict[str, str]) -> None:
        for key, text in labels.items():
            btn = self._buttons.get(key)
            if btn is not None:
                btn.setText(text)
        if self._frame.layout() is not None:
            self._frame.layout().invalidate()
            self._frame.layout().activate()
        self.updateGeometry()
        self._move_thumb(self._current_key, animate=False)
        QTimer.singleShot(0, lambda: self._move_thumb(self._current_key, animate=False))

    def apply_tokens(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self._frame.update()

    def set_theme(self, theme: str) -> None:
        self.apply_tokens(get_theme_tokens(theme, self._tokens.color_mode, self._tokens.glass_variant))

    def set_current(self, key: str, emit: bool = False, animate: bool = False) -> None:
        btn = self._buttons.get(key)
        if btn is None:
            return
        self._current_key = key
        if not emit:
            btn.blockSignals(True)
        btn.setChecked(True)
        if not emit:
            btn.blockSignals(False)
        self._move_thumb(key, animate=animate)


class SteamSettingRow(QWidget):
    """Settings row: bordered box in Steam; borderless row with 1px inset hairline separator in Liquid Glass."""

    def __init__(
        self,
        title: str,
        subtitle: str,
        control: QWidget,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("SettingRow")
        self._tokens = get_theme_tokens()
        self._is_last = False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(14)

        txt = QVBoxLayout()
        txt.setSpacing(2)
        self._title_lbl = QLabel(title)
        self._title_lbl.setObjectName("RowTitle")
        self._sub_lbl = QLabel(subtitle)
        self._sub_lbl.setObjectName("RowSub")
        self._sub_lbl.setWordWrap(True)
        txt.addWidget(self._title_lbl)
        if subtitle:
            txt.addWidget(self._sub_lbl)

        lay.addLayout(txt, stretch=1)
        lay.addWidget(control, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.apply_tokens(self._tokens)

    def set_texts(self, title: str, subtitle: str = "") -> None:
        self._title_lbl.setText(title)
        self._sub_lbl.setText(subtitle)
        self._sub_lbl.setVisible(bool(subtitle))

    def set_is_last(self, is_last: bool) -> None:
        if self._is_last != bool(is_last):
            self._is_last = bool(is_last)
            self.update()

    def apply_tokens(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        if tokens.is_glass:
            self.layout().setContentsMargins(4, 9, 4, 9)
        else:
            self.layout().setContentsMargins(14, 10, 14, 10)
        self.update()

    def set_theme(self, theme: str) -> None:
        self.apply_tokens(get_theme_tokens(theme, self._tokens.color_mode, self._tokens.glass_variant))

    def paintEvent(self, ev) -> None:
        if self._tokens.is_glass:
            if not self._is_last:
                p = QPainter(self)
                p.setPen(QPen(_parse_color(self._tokens.separator), 1.0))
                p.drawLine(QPointF(4, self.height() - 0.5), QPointF(self.width() - 4, self.height() - 0.5))
                p.end()
            return
        super().paintEvent(ev)


class _AnimatedCheckBadge(QWidget):
    """Smoothly interpolated circular checkmark badge without QSS churn."""

    def __init__(self, owner: "AppearancePreviewCard") -> None:
        super().__init__(owner)
        self._owner = owner
        self.setFixedSize(20, 20)

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        t = self._owner._sel_t
        tok = self._owner._tokens
        r = QRectF(1.0, 1.0, 18.0, 18.0)

        accent = QColor(tok.accent)
        border_col = _lerp_color(QColor(tok.text_tertiary), accent, t)
        fill_col = QColor(accent.red(), accent.green(), accent.blue(), int(round(255 * t)))
        p.setBrush(fill_col)
        p.setPen(QPen(border_col, 1.4 if t < 0.99 else 0.0))
        p.drawEllipse(r)

        if t > 0.08:
            ck = QColor(255, 255, 255, int(round(255 * min(1.0, t * 1.2))))
            p.setPen(QPen(ck, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawLine(QPointF(6.0, 10.2), QPointF(8.7, 13.0))
            p.drawLine(QPointF(8.7, 13.0), QPointF(14.2, 7.2))
        p.end()


class AppearancePreviewCard(QFrame):
    """macOS System Settings-style interactive visual thumbnail card with smooth hover/selection fade."""

    clicked = pyqtSignal(str)

    def __init__(
        self,
        key: str,
        title: str,
        subtitle: str,
        preview_kind: str,  # "style_glass" | "style_steam" | "mode_dark" | "mode_light" | "mode_system"
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.key = key
        self._preview_kind = preview_kind
        self._selected = False
        self._tokens = get_theme_tokens()
        self._hover_t = 0.0
        self._sel_t = 0.0
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(146)

        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(140)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._set_hover_t)

        self._sel_anim = QVariantAnimation(self)
        self._sel_anim.setDuration(180)
        self._sel_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._sel_anim.valueChanged.connect(self._set_sel_t)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        self._thumb = _MiniWindowThumb(preview_kind)
        lay.addWidget(self._thumb)

        row = QHBoxLayout()
        row.setContentsMargins(2, 0, 2, 0)
        txt = QVBoxLayout()
        txt.setSpacing(1)
        self._title_lbl = QLabel(title)
        self._title_lbl.setObjectName("PreviewTitle")
        self._sub_lbl = QLabel(subtitle)
        self._sub_lbl.setObjectName("PreviewSub")
        self._sub_lbl.setWordWrap(True)
        txt.addWidget(self._title_lbl)
        txt.addWidget(self._sub_lbl)
        row.addLayout(txt, stretch=1)

        self._check_badge = _AnimatedCheckBadge(self)
        row.addWidget(self._check_badge, alignment=Qt.AlignmentFlag.AlignVCenter)
        lay.addLayout(row)

    def _set_hover_t(self, val) -> None:
        self._hover_t = float(val)
        self.update()

    def _set_sel_t(self, val) -> None:
        self._sel_t = float(val)
        self._check_badge.update()
        self.update()

    def enterEvent(self, ev) -> None:
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_t)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        super().enterEvent(ev)

    def leaveEvent(self, ev) -> None:
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_t)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        super().leaveEvent(ev)

    def set_texts(self, title: str, subtitle: str) -> None:
        self._title_lbl.setText(title)
        self._sub_lbl.setText(subtitle)

    def set_selected(self, selected: bool, animate: bool = True) -> None:
        sel = bool(selected)
        self._selected = sel
        target = 1.0 if sel else 0.0
        if not animate or not self.isVisible():
            self._sel_anim.stop()
            self._sel_t = target
            self._check_badge.update()
            self.update()
            return
        self._sel_anim.stop()
        self._sel_anim.setStartValue(self._sel_t)
        self._sel_anim.setEndValue(target)
        self._sel_anim.start()

    def apply_tokens(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self._thumb.apply_tokens(tokens)
        self._check_badge.update()
        self.update()

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        radius = 12.0 if self._tokens.is_glass else 2.0

        base = _parse_color(self._tokens.bg_inset)
        accent = QColor(self._tokens.accent)
        hover_col = _parse_color(self._tokens.bg_hover)
        fill = _lerp_color(base, hover_col, self._hover_t * 0.55)
        if self._sel_t > 0.01:
            sel_tint = QColor(accent.red(), accent.green(), accent.blue(), 22 if self._tokens.is_dark else 16)
            fill = _lerp_color(fill, sel_tint, self._sel_t * 0.7)

        border = _lerp_color(_parse_color(self._tokens.card_border), accent, self._sel_t)
        pen_w = 1.0 + 1.0 * self._sel_t
        p.setBrush(fill)
        p.setPen(QPen(border, pen_w))
        p.drawRoundedRect(r, radius, radius)
        p.end()

    def mousePressEvent(self, ev) -> None:
        if ev.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.key)
        super().mousePressEvent(ev)


class _MiniWindowThumb(QWidget):
    def __init__(self, kind: str) -> None:
        super().__init__()
        self._kind = kind
        self._tokens = get_theme_tokens()
        self.setFixedHeight(78)

    def apply_tokens(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self.update()

    def _draw_mini_ui(self, p: QPainter, rect: QRectF, is_glass: bool, is_dark: bool) -> None:
        if is_glass:
            bg = QColor("#0E1C33") if is_dark else QColor("#CFE5FA")
            sb = QColor(42, 48, 66, 150) if is_dark else QColor(255, 255, 255, 160)
            card = QColor(26, 30, 42, 185) if is_dark else QColor(255, 255, 255, 200)
            accent = QColor("#0A84FF") if is_dark else QColor("#007AFF")
            line = QColor(255, 255, 255, 58) if is_dark else QColor(255, 255, 255, 160)
        else:
            bg = QColor("#0E141B") if is_dark else QColor("#E8EDF3")
            sb = QColor("#171D25") if is_dark else QColor("#D7DFE9")
            card = QColor("#1E252F") if is_dark else QColor("#FFFFFF")
            accent = QColor("#1A9FFF") if is_dark else QColor("#0284C7")
            line = QColor("#2B3544") if is_dark else QColor("#CBD5E1")

        p.fillRect(rect, bg)
        if is_glass:
            g = QRadialGradient(QPointF(rect.x() + rect.width() * 0.20, rect.y() + rect.height() * 0.22), rect.width() * 0.7)
            g.setColorAt(0.0, QColor(56, 189, 248, 120 if not is_dark else 95))
            g.setColorAt(1.0, QColor(56, 189, 248, 0))
            p.fillRect(rect, QBrush(g))
            sb_r = QRectF(rect.x() + 6, rect.y() + 6, rect.width() * 0.28, rect.height() - 12)
            p.setBrush(sb)
            p.setPen(QPen(line, 0.9))
            p.drawRoundedRect(sb_r, 6, 6)
            p.setBrush(accent)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(sb_r.x() + 5, sb_r.y() + 8, sb_r.width() - 10, 8), 3, 3)
            rx = sb_r.right() + 8
            rw = rect.right() - rx - 6
            p.setBrush(card)
            p.setPen(QPen(line, 0.8))
            p.drawRoundedRect(QRectF(rx, rect.y() + 14, rw, 22), 5, 5)
            p.drawRoundedRect(QRectF(rx, rect.y() + 42, rw, 28), 5, 5)
            p.setBrush(accent)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(rect.right() - 14, rect.y() + 25), 4, 4)
        else:
            hdr_col = QColor("#101720") if is_dark else QColor("#CBD5E1")
            hdr = QRectF(rect.x(), rect.y(), rect.width(), 17)
            p.fillRect(hdr, hdr_col)
            p.fillRect(QRectF(rect.x(), hdr.bottom(), rect.width() * 0.30, rect.height() - 17), sb)
            p.setPen(QPen(line, 0.8))
            p.drawLine(QPointF(rect.x(), hdr.bottom()), QPointF(rect.right(), hdr.bottom()))
            p.drawLine(QPointF(rect.x() + rect.width() * 0.30, hdr.bottom()), QPointF(rect.x() + rect.width() * 0.30, rect.bottom()))
            p.setBrush(accent)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRect(QRectF(rect.x() + 6, 6, 26, 5))
            p.fillRect(QRectF(rect.x(), 24, rect.width() * 0.30, 9), accent)
            rx = rect.x() + rect.width() * 0.30 + 9
            rw = rect.right() - rx - 8
            p.setBrush(card)
            p.setPen(QPen(accent, 1.2))
            p.drawRect(QRectF(rx, 24, rw, 22))
            p.setPen(QPen(line, 0.9))
            p.drawRect(QRectF(rx, 51, rw, 19))

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect())
        thumb_r = 8.0 if self._tokens.is_glass else 2.0
        clip = QPainterPath()
        clip.addRoundedRect(r, thumb_r, thumb_r)
        p.setClipPath(clip)

        if self._kind == "style_glass":
            self._draw_mini_ui(p, r, is_glass=True, is_dark=False)
        elif self._kind == "style_steam":
            self._draw_mini_ui(p, r, is_glass=False, is_dark=True)
        elif self._kind == "mode_dark":
            self._draw_mini_ui(p, r, is_glass=True, is_dark=True)
        elif self._kind == "mode_light":
            self._draw_mini_ui(p, r, is_glass=True, is_dark=False)
        else:
            p.save()
            p.setClipRect(QRectF(r.x(), r.y(), r.width() * 0.5, r.height()), Qt.ClipOperation.IntersectClip)
            self._draw_mini_ui(p, r, is_glass=True, is_dark=False)
            p.restore()
            p.save()
            p.setClipRect(QRectF(r.x() + r.width() * 0.5, r.y(), r.width() * 0.5, r.height()), Qt.ClipOperation.IntersectClip)
            self._draw_mini_ui(p, r, is_glass=True, is_dark=True)
            p.restore()

        p.setClipping(False)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(128, 128, 128, 55), 1.0))
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), thumb_r, thumb_r)
        p.end()


class ThemedTrayMenu(QMenu):
    """Dual-style taskbar tray menu with Win11 DWM Acrylic/Mica or sharp Steam corners."""

    def __init__(self, tokens: Optional[ThemeTokens] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("TrayMenu")
        # Omit FramelessWindowHint so Qt6 does not set WS_EX_LAYERED, keeping Win11 DWM Acrylic active
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._tokens: ThemeTokens = tokens or get_theme_tokens()
        self._dwm_active = False
        self._dwm_rounded = False

    def sync_backdrop(self) -> bool:
        self._dwm_active, self._dwm_rounded = sync_windows_menu_backdrop(int(self.winId()), self._tokens)
        return self._dwm_active

    def apply_tokens(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        if self.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
            self.sync_backdrop()
        self.update()

    def showEvent(self, ev) -> None:
        super().showEvent(ev)
        self.sync_backdrop()
        self.update()

    def paintEvent(self, ev) -> None:
        t = self._tokens
        rect = QRectF(self.rect())
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if t.is_glass:
            if self._dwm_active:
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
                if not t.is_dark and t.glass_variant == "clear":
                    body = QLinearGradient(rect.topLeft(), rect.bottomRight())
                    body.setColorAt(0.0, QColor(255, 255, 255, 158))
                    body.setColorAt(1.0, QColor(244, 248, 255, 126))
                    p.fillRect(rect, QBrush(body))
                elif not t.is_dark:
                    p.fillRect(rect, QColor(252, 252, 254, 224))
                elif t.glass_variant == "clear":
                    body = QLinearGradient(rect.topLeft(), rect.bottomRight())
                    body.setColorAt(0.0, QColor(44, 50, 66, 158))
                    body.setColorAt(1.0, QColor(24, 28, 38, 128))
                    p.fillRect(rect, QBrush(body))
                else:
                    p.fillRect(rect, QColor(30, 32, 40, 226))
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
                sheen_h = min(42.0, rect.height() * 0.22)
                sheen_a = (104 if not t.is_dark else 38) if t.glass_variant == "clear" else (58 if not t.is_dark else 20)
                sheen = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.top() + sheen_h)
                sheen.setColorAt(0.0, QColor(255, 255, 255, sheen_a))
                sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
                p.fillRect(QRectF(rect.left(), rect.top(), rect.width(), sheen_h), QBrush(sheen))
            else:
                # Opaque atmospheric Liquid Glass fallback (Win11 DWMWCP_ROUND clips corners cleanly with zero black artifacts)
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
                body = QLinearGradient(rect.topLeft(), rect.bottomRight())
                if not t.is_dark and t.glass_variant == "clear":
                    body.setColorAt(0.0, QColor("#F6FAFF"))
                    body.setColorAt(1.0, QColor("#E9F2FC"))
                elif not t.is_dark:
                    body.setColorAt(0.0, QColor("#F8F9FC"))
                    body.setColorAt(1.0, QColor("#F0F2F7"))
                elif t.glass_variant == "clear":
                    body.setColorAt(0.0, QColor("#222838"))
                    body.setColorAt(1.0, QColor("#161A26"))
                else:
                    body.setColorAt(0.0, QColor("#1E2028"))
                    body.setColorAt(1.0, QColor("#181A22"))
                p.fillRect(rect, QBrush(body))
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
                w, h = rect.width(), rect.height()
                if not t.is_dark and t.glass_variant == "clear":
                    g1 = QRadialGradient(QPointF(w * 0.16, h * 0.14), max(w, h) * 0.65)
                    g1.setColorAt(0.0, QColor(56, 189, 248, 34))
                    g1.setColorAt(1.0, QColor(56, 189, 248, 0))
                    p.fillRect(rect, QBrush(g1))
                    g2 = QRadialGradient(QPointF(w * 0.88, h * 0.86), max(w, h) * 0.55)
                    g2.setColorAt(0.0, QColor(129, 140, 248, 22))
                    g2.setColorAt(1.0, QColor(129, 140, 248, 0))
                    p.fillRect(rect, QBrush(g2))
                    sheen_a = 140
                elif not t.is_dark:
                    sheen_a = 95
                elif t.glass_variant == "clear":
                    g1 = QRadialGradient(QPointF(w * 0.16, h * 0.14), max(w, h) * 0.65)
                    g1.setColorAt(0.0, QColor(10, 132, 255, 40))
                    g1.setColorAt(1.0, QColor(10, 132, 255, 0))
                    p.fillRect(rect, QBrush(g1))
                    sheen_a = 30
                else:
                    sheen_a = 18
                sheen_h = min(42.0, h * 0.22)
                sheen = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.top() + sheen_h)
                sheen.setColorAt(0.0, QColor(255, 255, 255, sheen_a))
                sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
                p.fillRect(QRectF(rect.left(), rect.top(), w, sheen_h), QBrush(sheen))
                if not self._dwm_rounded:
                    rim_col = QColor(0, 0, 0, 26) if not t.is_dark else QColor(255, 255, 255, 34)
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(rim_col, 1.0))
                    p.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))
        else:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            bg = QColor("#1B222C") if t.is_dark else QColor("#FFFFFF")
            p.fillRect(rect, bg)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            bd = QColor("#323E4F") if t.is_dark else QColor("#C2CDDA")
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(bd, 1.0))
            p.drawRect(rect.adjusted(0.5, 0.5, -0.5, -0.5))
        p.end()
        super().paintEvent(ev)
