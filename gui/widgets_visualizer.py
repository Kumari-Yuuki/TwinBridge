"""Interactive Steam-style visualizers for buttons, sticks, IMU, and optical mouse."""

from __future__ import annotations

from collections import deque
from typing import Optional

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from core.bridge_service import BridgeSnapshot
from core.i18n import tr
from core.jc2_protocol import Ns2Bit

from .steam_theme import ThemeTokens, get_theme_tokens, _parse_color


def format_pressed_buttons(bits_l: int, bits_r: int) -> str:
    """Return human-readable list of currently held buttons on both halves."""
    names: list[str] = []
    checks = (
        (bits_l, Ns2Bit.UP, "↑"),
        (bits_l, Ns2Bit.DOWN, "↓"),
        (bits_l, Ns2Bit.LEFT, "←"),
        (bits_l, Ns2Bit.RIGHT, "→"),
        (bits_l, Ns2Bit.L, "L"),
        (bits_l, Ns2Bit.ZL, "ZL"),
        (bits_l, Ns2Bit.MINUS, "-"),
        (bits_l, Ns2Bit.LS, "L3"),
        (bits_l, Ns2Bit.CAPTURE, "Capture"),
        (bits_l, Ns2Bit.SL_L, "SL(L)"),
        (bits_l, Ns2Bit.SR_L, "SR(L)"),
        (bits_l, Ns2Bit.GL, "GL"),
        (bits_r, Ns2Bit.A, "A"),
        (bits_r, Ns2Bit.B, "B"),
        (bits_r, Ns2Bit.X, "X"),
        (bits_r, Ns2Bit.Y, "Y"),
        (bits_r, Ns2Bit.R, "R"),
        (bits_r, Ns2Bit.ZR, "ZR"),
        (bits_r, Ns2Bit.PLUS, "+"),
        (bits_r, Ns2Bit.RS, "R3"),
        (bits_r, Ns2Bit.HOME, "HOME"),
        (bits_r, Ns2Bit.C, "C"),
        (bits_r, Ns2Bit.SL_R, "SL(R)"),
        (bits_r, Ns2Bit.SR_R, "SR(R)"),
        (bits_r, Ns2Bit.GR, "GR"),
    )
    for mask, bit, label in checks:
        if mask & bit:
            names.append(label)
    return " · ".join(names) if names else tr("vis.no_buttons")


class ControllerDiagramWidget(QWidget):
    """Vector diagram of NYXI Hyperion 3 Ultra (L/R) highlighting all 25 inputs & sticks."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(378)
        self._snap: Optional[BridgeSnapshot] = None
        self._xbox_nintendo_layout = False
        self._tokens: ThemeTokens = get_theme_tokens()
        self._font_title = QFont("Microsoft YaHei UI", 9, QFont.Weight.Bold)
        self._font_btn = QFont("Microsoft YaHei UI", 8, QFont.Weight.Bold)
        self._font_btn_sm = QFont("Microsoft YaHei UI", 7, QFont.Weight.Bold)
        self._font_summary = QFont("Microsoft YaHei UI", 9, QFont.Weight.DemiBold)

    def apply_tokens(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self.update()

    def set_theme(self, theme: str) -> None:
        self.apply_tokens(get_theme_tokens(theme, self._tokens.color_mode, self._tokens.glass_variant))

    def update_snapshot(self, snap: BridgeSnapshot, xbox_nintendo_layout: bool = False) -> None:
        self._snap = snap
        self._xbox_nintendo_layout = xbox_nintendo_layout
        self.update()

    def _draw_btn(
        self,
        p: QPainter,
        rect: QRectF,
        label: str,
        active: bool,
        accent: QColor,
        circle: bool = True,
        sub_label: str = "",
    ) -> None:
        t = self._tokens
        if active:
            fill = QColor(accent)
            border = QColor("#FFFFFF") if t.is_dark else QColor(accent.darker(120))
            txt_col = QColor("#FFFFFF") if (t.is_glass or not t.is_dark) else QColor("#081018")
        else:
            fill = _parse_color(t.bg_group) if (t.is_glass and not t.is_dark) else (QColor("#282B36") if t.is_glass else QColor("#242E3C"))
            border = _parse_color(t.card_border)
            txt_col = QColor(t.text_primary)
        p.setBrush(fill)
        p.setPen(QPen(border, 1.4 if active else 1.0))
        if circle:
            p.drawEllipse(rect)
        else:
            p.drawRoundedRect(rect, 6.0 if t.is_glass else 2.0, 6.0 if t.is_glass else 2.0)

        p.setPen(txt_col)
        p.setFont(self._font_btn_sm if sub_label else self._font_btn)
        if sub_label:
            top_r = QRectF(rect.x(), rect.y() + 1, rect.width(), rect.height() * 0.56)
            bot_r = QRectF(rect.x(), rect.y() + rect.height() * 0.52, rect.width(), rect.height() * 0.44)
            p.drawText(top_r, Qt.AlignmentFlag.AlignCenter, label)
            p.setPen(QColor("#FFFFFF") if active else QColor(t.accent_text))
            p.drawText(bot_r, Qt.AlignmentFlag.AlignCenter, sub_label)
        else:
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        t = self._tokens

        if not t.is_glass:
            p.setBrush(_parse_color(t.bg_inset))
            p.setPen(QPen(_parse_color(t.card_border), 1.0))
            p.drawRect(QRectF(1, 1, w - 2, h - 2))

        snap = self._snap
        bl = snap.left.buttons if snap else 0
        br = snap.right.buttons if snap else 0
        l_conn = snap.left.connected if snap else False
        r_conn = snap.right.connected if snap else False
        is_xbox = snap is not None and snap.mode == "xbox"

        cyan = QColor(t.cyan_l)
        coral = QColor(t.coral_r)
        blue = QColor(t.accent)

        cx = w / 2.0
        half_w = min(226.0, w * 0.36)
        shell_top = 56.0
        shell_h = 256.0
        lx = cx - half_w - 30.0
        rx = cx + 30.0

        # Draw L & R ergonomic shells (clean matte/frosted shells, zero box-in-box clutter)
        shell_fill = _parse_color(t.bg_inset) if t.is_glass else (QColor("#FFFFFF") if not t.is_dark else QColor("#1B232E"))
        for side_x, side_color, conn, title in (
            (lx, cyan, l_conn, "LEFT  L"),
            (rx, coral, r_conn, "RIGHT  R"),
        ):
            # Dedicated header band cleanly above shoulder pills (y=8..28)
            p.setPen(side_color if conn else QColor(t.text_tertiary))
            p.setFont(self._font_title)
            p.drawText(QRectF(side_x, 8, half_w, 20), Qt.AlignmentFlag.AlignCenter, title)

            shell = QRectF(side_x, shell_top, half_w, shell_h)
            p.setBrush(shell_fill)
            p.setPen(QPen(side_color if conn else _parse_color(t.card_border), 1.6 if conn else 1.1))
            p.drawRoundedRect(shell, 28, 28)

            # Subtle side rail accent line
            p.setBrush(side_color if conn else _parse_color(t.separator))
            p.setPen(Qt.PenStyle.NoPen)
            bar_x = shell.right() - 5 if side_x == lx else shell.left() + 1
            p.drawRoundedRect(QRectF(bar_x, shell.top() + 30, 4, shell.height() - 60), 2, 2)

        # Left side controls — clean separation between header, shoulders, stick, d-pad, bottom, & inner rail SL/SR
        self._draw_btn(p, QRectF(lx + 18, 32, 66, 20), "ZL", bool(bl & Ns2Bit.ZL), cyan, False)
        self._draw_btn(p, QRectF(lx + 92, 32, 66, 20), "L", bool(bl & Ns2Bit.L), cyan, False)
        self._draw_btn(p, QRectF(lx + half_w - 60, shell_top + 16, 26, 18), "-", bool(bl & Ns2Bit.MINUS), cyan, False)

        # Left Analog Stick + L3
        l_sx, l_sy = lx + half_w * 0.42, shell_top + 66.0
        p.setBrush(_parse_color(t.bg_group))
        p.setPen(QPen(_parse_color(t.card_border), 1.4))
        p.drawEllipse(QPointF(l_sx, l_sy), 26, 26)
        ox_l = snap.left.out_x if snap else 0.0
        oy_l = snap.left.out_y if snap else 0.0
        knob_l = QPointF(l_sx + ox_l * 15.0, l_sy - oy_l * 15.0)
        p.setBrush(cyan if (bl & Ns2Bit.LS) else _parse_color(t.bg_inset))
        p.setPen(QPen(cyan if l_conn else _parse_color(t.card_border), 1.5))
        p.drawEllipse(knob_l, 14, 14)
        p.setPen(QColor("#FFFFFF") if (bl & Ns2Bit.LS) else QColor(t.text_primary))
        p.drawText(QRectF(knob_l.x() - 12, knob_l.y() - 9, 24, 18), Qt.AlignmentFlag.AlignCenter, "L3")

        # D-Pad
        dx, dy = lx + half_w * 0.42, shell_top + 152.0
        self._draw_btn(p, QRectF(dx - 13, dy - 38, 26, 24), "↑", bool(bl & Ns2Bit.UP), cyan, True)
        self._draw_btn(p, QRectF(dx - 13, dy + 14, 26, 24), "↓", bool(bl & Ns2Bit.DOWN), cyan, True)
        self._draw_btn(p, QRectF(dx - 39, dy - 12, 26, 24), "←", bool(bl & Ns2Bit.LEFT), cyan, True)
        self._draw_btn(p, QRectF(dx + 13, dy - 12, 26, 24), "→", bool(bl & Ns2Bit.RIGHT), cyan, True)

        # Capture & GL cleanly inside bottom margin; SL/SR mounted vertically on inner rail
        self._draw_btn(p, QRectF(lx + 24, shell_top + shell_h - 36, 46, 22), "GL", bool(bl & Ns2Bit.GL), blue, False)
        self._draw_btn(p, QRectF(lx + half_w - 92, shell_top + shell_h - 36, 44, 22), tr("vis.capture_short"), bool(bl & Ns2Bit.CAPTURE), cyan, False)
        self._draw_btn(p, QRectF(lx + half_w - 28, shell_top + 74, 22, 46), "SL", bool(bl & Ns2Bit.SL_L), cyan, False)
        self._draw_btn(p, QRectF(lx + half_w - 28, shell_top + 132, 22, 46), "SR", bool(bl & Ns2Bit.SR_L), cyan, False)

        # Right side controls
        self._draw_btn(p, QRectF(rx + half_w - 158, 32, 66, 20), "R", bool(br & Ns2Bit.R), coral, False)
        self._draw_btn(p, QRectF(rx + half_w - 84, 32, 66, 20), "ZR", bool(br & Ns2Bit.ZR), coral, False)
        self._draw_btn(p, QRectF(rx + 34, shell_top + 16, 26, 18), "+", bool(br & Ns2Bit.PLUS), coral, False)

        # ABXY diamond (larger 34px circles so mapping sub-labels read crisply)
        bx, by = rx + half_w * 0.58, shell_top + 70.0
        xb_n = is_xbox and not self._xbox_nintendo_layout
        self._draw_btn(p, QRectF(bx - 17, by - 48, 34, 34), "X", bool(br & Ns2Bit.X), coral, True, "→Y" if xb_n else "")
        self._draw_btn(p, QRectF(bx - 17, by + 14, 34, 34), "B", bool(br & Ns2Bit.B), coral, True, "→A" if xb_n else "")
        self._draw_btn(p, QRectF(bx - 50, by - 17, 34, 34), "Y", bool(br & Ns2Bit.Y), coral, True, "→X" if xb_n else "")
        self._draw_btn(p, QRectF(bx + 16, by - 17, 34, 34), "A", bool(br & Ns2Bit.A), coral, True, "→B" if xb_n else "")

        # Right Analog Stick + R3
        r_sx, r_sy = rx + half_w * 0.58, shell_top + 164.0
        p.setBrush(_parse_color(t.bg_group))
        p.setPen(QPen(_parse_color(t.card_border), 1.4))
        p.drawEllipse(QPointF(r_sx, r_sy), 26, 26)
        ox_r = snap.right.out_x if snap else 0.0
        oy_r = snap.right.out_y if snap else 0.0
        knob_r = QPointF(r_sx + ox_r * 15.0, r_sy - oy_r * 15.0)
        p.setBrush(coral if (br & Ns2Bit.RS) else _parse_color(t.bg_inset))
        p.setPen(QPen(coral if r_conn else _parse_color(t.card_border), 1.5))
        p.drawEllipse(knob_r, 14, 14)
        p.setPen(QColor("#FFFFFF") if (br & Ns2Bit.RS) else QColor(t.text_primary))
        p.drawText(QRectF(knob_r.x() - 12, knob_r.y() - 9, 24, 18), Qt.AlignmentFlag.AlignCenter, "R3")

        # HOME, C & GR cleanly inside bottom margin; SR/SL mounted vertically on inner rail
        self._draw_btn(p, QRectF(rx + 6, shell_top + 74, 22, 46), "SR", bool(br & Ns2Bit.SR_R), coral, False)
        self._draw_btn(p, QRectF(rx + 6, shell_top + 132, 22, 46), "SL", bool(br & Ns2Bit.SL_R), coral, False)
        self._draw_btn(p, QRectF(rx + 40, shell_top + shell_h - 36, 46, 22), "HOME", bool(br & Ns2Bit.HOME), coral, False)
        self._draw_btn(p, QRectF(rx + 94, shell_top + shell_h - 36, 30, 22), "C", bool(br & Ns2Bit.C), QColor(t.warning), False)
        self._draw_btn(p, QRectF(rx + half_w - 68, shell_top + shell_h - 36, 46, 22), "GR", bool(br & Ns2Bit.GR), blue, False)

        # Center status / Optical mouse badge
        if snap and snap.live_optical_mouse:
            mid_rect = QRectF(cx - 56, shell_top + 96, 112, 48)
            p.setBrush(_parse_color(t.bg_group))
            p.setPen(QPen(blue, 1.2))
            p.drawRoundedRect(mid_rect, 8 if t.is_glass else 2, 8 if t.is_glass else 2)
            p.setPen(QColor(t.accent_text))
            p.drawText(
                mid_rect,
                Qt.AlignmentFlag.AlignCenter,
                f"{tr('vis.optical_mouse_on')}\ndx={snap.right.mouse_dx} dy={snap.right.mouse_dy}",
            )

        # Bottom summary readout (hairline top divider in Liquid Glass — zero box-in-box!)
        bar_rect = QRectF(12, h - 38, w - 24, 28)
        if t.is_glass:
            p.setPen(QPen(_parse_color(t.separator), 1.0))
            p.drawLine(QPointF(4, h - 46), QPointF(w - 4, h - 46))
        else:
            p.setBrush(_parse_color(t.bg_group))
            p.setPen(QPen(_parse_color(t.card_border), 1.0))
            p.drawRoundedRect(bar_rect, 2, 2)
        p.setPen(QColor(t.text_primary))
        p.setFont(self._font_summary)
        p.drawText(bar_rect, Qt.AlignmentFlag.AlignCenter, tr("vis.pressed_fmt", buttons=format_pressed_buttons(bl, br)))
        p.end()


class StickScopeWidget(QWidget):
    """Dual circular calibration scopes displaying raw vs calibrated stick vectors."""

    def __init__(self, compact: bool = False, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._compact = compact
        self._tokens: ThemeTokens = get_theme_tokens()
        self.setMinimumHeight(185 if compact else 220)
        self._snap: Optional[BridgeSnapshot] = None
        self._deadzone_frac = 0.05
        self._phys_travel = 900.0
        self._trails: dict[str, deque[tuple[float, float]]] = {
            "L": deque(maxlen=18),
            "R": deque(maxlen=18),
        }
        self._font_title = QFont("Microsoft YaHei UI", 9, QFont.Weight.Bold)
        self._font_mono = QFont("Cascadia Mono", 8)

    def apply_tokens(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self.update()

    def set_theme(self, theme: str) -> None:
        self.apply_tokens(get_theme_tokens(theme, self._tokens.color_mode, self._tokens.glass_variant))

    def update_state(self, snap: BridgeSnapshot, deadzone_frac: float, phys_travel: float) -> None:
        self._snap = snap
        self._deadzone_frac = max(0.0, min(0.45, float(deadzone_frac)))
        self._phys_travel = max(200.0, float(phys_travel))
        self._trails["L"].append((snap.left.out_x, snap.left.out_y))
        self._trails["R"].append((snap.right.out_x, snap.right.out_y))
        self.update()

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        t = self._tokens
        if not t.is_glass:
            p.setBrush(_parse_color(t.bg_inset))
            p.setPen(QPen(_parse_color(t.card_border), 1.0))
            p.drawRect(QRectF(1, 1, w - 2, h - 2))

        snap = self._snap
        radius = min((w / 4.0) - 24.0, (h - 54.0) / 2.0)
        radius = max(42.0, radius)

        l_accent = QColor(t.cyan_l)
        r_accent = QColor(t.coral_r)
        amber = QColor(t.warning)
        configs = (
            ("L", tr("vis.left_stick"), w * 0.25, l_accent, snap.left if snap else None),
            ("R", tr("vis.right_stick"), w * 0.75, r_accent, snap.right if snap else None),
        )
        for key, title, cx, accent, st in configs:
            cy = (h - 14.0) / 2.0 + 4.0
            p.setPen(accent)
            p.setFont(self._font_title)
            p.drawText(QRectF(cx - 110, 6, 220, 20), Qt.AlignmentFlag.AlignCenter, title)

            p.setBrush(_parse_color(t.bg_group))
            p.setPen(QPen(_parse_color(t.card_border), 1.3))
            p.drawEllipse(QPointF(cx, cy), radius, radius)

            dz_r = radius * self._deadzone_frac
            if dz_r > 1.5:
                p.setBrush(QColor(amber.red(), amber.green(), amber.blue(), 34))
                p.setPen(QPen(amber, 1.0, Qt.PenStyle.DashLine))
                p.drawEllipse(QPointF(cx, cy), dz_r, dz_r)

            p.setPen(QPen(_parse_color(t.separator), 1.0))
            p.drawLine(QPointF(cx - radius, cy), QPointF(cx + radius, cy))
            p.drawLine(QPointF(cx, cy - radius), QPointF(cx, cy + radius))

            if st is not None:
                # Raw stick dot (amber hollow ring drawn OUTSIDE calibrated dot so always visible at center)
                raw_nx = max(-1.1, min(1.1, (st.raw_x - 2048) / self._phys_travel))
                raw_ny = max(-1.1, min(1.1, (st.raw_y - 2048) / self._phys_travel))
                raw_pt = QPointF(cx + raw_nx * radius, cy - raw_ny * radius)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(amber, 1.6))
                p.drawEllipse(raw_pt, 8.5, 8.5)

                trail = self._trails[key]
                n_trail = len(trail)
                for idx, (tx, ty) in enumerate(trail):
                    alpha = int(130 * (idx + 1) / max(1, n_trail))
                    c = QColor(accent)
                    c.setAlpha(alpha)
                    p.setBrush(c)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.drawEllipse(QPointF(cx + tx * radius, cy - ty * radius), 2.4, 2.4)

                cal_pt = QPointF(cx + st.out_x * radius, cy - st.out_y * radius)
                p.setPen(QPen(accent, 1.8))
                p.drawLine(QPointF(cx, cy), cal_pt)
                p.setBrush(accent)
                p.setPen(QPen(QColor("#FFFFFF"), 1.5))
                p.drawEllipse(cal_pt, 6, 6)

                info = f"Raw: ({st.raw_x},{st.raw_y}) -> Out: ({st.out_x:+.2f},{st.out_y:+.2f})"
            else:
                info = "Raw: (2048,2048) -> Out: (+0.00,+0.00)"

            p.setPen(QColor(t.text_secondary))
            p.setFont(self._font_mono)
            p.drawText(QRectF(cx - 145, h - 24, 290, 18), Qt.AlignmentFlag.AlignCenter, info)

        p.end()


class ImuVisualizerWidget(QWidget):
    """6-axis IMU attitude bars and rolling gyroscope waveform chart."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._tokens: ThemeTokens = get_theme_tokens()
        self.setMinimumHeight(210)
        self._snap: Optional[BridgeSnapshot] = None
        self._hist_gx: deque[float] = deque([0.0] * 110, maxlen=110)
        self._hist_gy: deque[float] = deque([0.0] * 110, maxlen=110)
        self._hist_gz: deque[float] = deque([0.0] * 110, maxlen=110)
        self._font_title = QFont("Microsoft YaHei UI", 9, QFont.Weight.Bold)
        self._font_label = QFont("Microsoft YaHei UI", 8)
        self._font_mono = QFont("Cascadia Mono", 8)

    def apply_tokens(self, tokens: ThemeTokens) -> None:
        self._tokens = tokens
        self.update()

    def set_theme(self, theme: str) -> None:
        self.apply_tokens(get_theme_tokens(theme, self._tokens.color_mode, self._tokens.glass_variant))

    def update_snapshot(self, snap: BridgeSnapshot) -> None:
        self._snap = snap
        st = snap.right if snap.right.connected else snap.left
        self._hist_gx.append(st.imu_raw[3] / 16.384)
        self._hist_gy.append(st.imu_raw[4] / 16.384)
        self._hist_gz.append(st.imu_raw[5] / 16.384)
        self.update()

    def _draw_center_bar(
        self,
        p: QPainter,
        rect: QRectF,
        label: str,
        val: float,
        max_abs: float,
        color: QColor,
        unit: str,
    ) -> None:
        t = self._tokens
        p.setPen(QColor(t.text_secondary))
        p.setFont(self._font_label)
        p.drawText(QRectF(rect.x(), rect.y(), 36, rect.height()), Qt.AlignmentFlag.AlignVCenter, label)

        bar = QRectF(rect.x() + 40, rect.y() + 4, rect.width() - 108, rect.height() - 8)
        p.setBrush(_parse_color(t.bg_group))
        p.setPen(QPen(_parse_color(t.separator), 1.0))
        p.drawRoundedRect(bar, 5 if t.is_glass else 0, 5 if t.is_glass else 0)

        mid_x = bar.center().x()
        frac = max(-1.0, min(1.0, val / max(1e-6, max_abs)))
        span = (bar.width() / 2.0) * abs(frac)
        if span >= 1.0:
            fill_r = QRectF(mid_x if frac >= 0 else mid_x - span, bar.y() + 1, span, bar.height() - 2)
            p.setBrush(color)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(fill_r, 4 if t.is_glass else 0, 4 if t.is_glass else 0)

        p.setPen(QColor(t.text_tertiary))
        p.drawLine(QPointF(mid_x, bar.top()), QPointF(mid_x, bar.bottom()))
        p.setPen(QColor(t.text_primary))
        p.setFont(self._font_mono)
        p.drawText(
            QRectF(bar.right() + 6, rect.y(), 62, rect.height()),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            f"{val:+.1f}{unit}",
        )

    def paintEvent(self, _ev) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        t = self._tokens
        if not t.is_glass:
            p.setBrush(_parse_color(t.bg_inset))
            p.setPen(QPen(_parse_color(t.card_border), 1.0))
            p.drawRect(QRectF(1, 1, w - 2, h - 2))

        snap = self._snap
        col_w = w * 0.29
        l_col = QColor(t.cyan_l)
        r_col = QColor(t.coral_r)
        for idx, (title, st, color) in enumerate((
            (tr("vis.imu_left"), snap.left if snap else None, l_col),
            (tr("vis.imu_right"), snap.right if snap else None, r_col),
        )):
            x0 = 14.0 + idx * (col_w + 12.0)
            p.setPen(color)
            p.setFont(self._font_title)
            p.drawText(QRectF(x0, 8, col_w, 18), Qt.AlignmentFlag.AlignLeft, title)
            imu = st.imu_raw if st else (0, 0, 4096, 0, 0, 0)
            axes = (
                ("Ax", imu[0] / 4096.0, 2.0, "G"),
                ("Ay", imu[1] / 4096.0, 2.0, "G"),
                ("Az", imu[2] / 4096.0, 2.0, "G"),
                ("Gx", imu[3] / 16.384, 250.0, "°/s"),
                ("Gy", imu[4] / 16.384, 250.0, "°/s"),
                ("Gz", imu[5] / 16.384, 250.0, "°/s"),
            )
            for row_i, (nm, val, lim, unit) in enumerate(axes):
                r = QRectF(x0, 32 + row_i * 27, col_w, 24)
                self._draw_center_bar(p, r, nm, val, lim, color, unit)

        chart_x = 14.0 + 2 * (col_w + 12.0) + 6.0
        chart_w = max(120.0, w - chart_x - 14.0)
        chart_rect = QRectF(chart_x, 32, chart_w, h - 62)

        p.setPen(QColor(t.text_primary))
        p.setFont(self._font_title)
        p.drawText(QRectF(chart_x, 8, chart_w, 18), Qt.AlignmentFlag.AlignLeft, tr("vis.gyro_wave"))

        p.setBrush(_parse_color(t.bg_group))
        p.setPen(QPen(_parse_color(t.separator), 1.0))
        p.drawRoundedRect(chart_rect, 8 if t.is_glass else 0, 8 if t.is_glass else 0)

        mid_y = chart_rect.center().y()
        p.setPen(QPen(_parse_color(t.separator), 1.0, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(chart_rect.left(), mid_y), QPointF(chart_rect.right(), mid_y))

        for series, col in (
            (self._hist_gx, QColor(t.accent)),
            (self._hist_gy, QColor(t.success)),
            (self._hist_gz, QColor(t.coral_r)),
        ):
            n = len(series)
            if n < 2:
                continue
            path = QPainterPath()
            for i, v in enumerate(series):
                px = chart_rect.left() + (chart_rect.width() * i / float(n - 1))
                norm = max(-1.0, min(1.0, v / 180.0))
                py = mid_y - norm * (chart_rect.height() * 0.44)
                if i == 0:
                    path.moveTo(px, py)
                else:
                    path.lineTo(px, py)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(col, 1.7))
            p.drawPath(path)

        bias = snap.live_gyro_bias if snap else (0.0, 0.0, 0.0)
        gmode = snap.live_gyro_mode if snap else "off"
        p.setPen(QColor(t.text_secondary))
        p.setFont(self._font_mono)
        p.drawText(
            QRectF(chart_x, h - 24, chart_w, 18),
            Qt.AlignmentFlag.AlignLeft,
            tr("vis.gyro_footer_fmt", mode=gmode, bx=bias[0], by=bias[1], bz=bias[2]),
        )
        p.end()
