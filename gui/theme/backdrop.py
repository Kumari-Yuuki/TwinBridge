"""Windows 11 DWM Acrylic/Mica backdrop sync and Liquid Glass surface painters."""

from __future__ import annotations

import ctypes
import sys

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient

from .tokens import ThemeTokens, _parse_color, detect_windows_transparency_enabled

class _MARGINS(ctypes.Structure):
    _fields_ = [
        ("cxLeftWidth", ctypes.c_int),
        ("cxRightWidth", ctypes.c_int),
        ("cyTopHeight", ctypes.c_int),
        ("cyBottomHeight", ctypes.c_int),
    ]


def sync_windows_backdrop(hwnd: int, tokens: ThemeTokens) -> bool:
    """Apply real Windows 11 DWM Acrylic (Clear) / Mica (Tinted) backdrop & titlebar polarity.

    Returns True when hardware translucent backdrop is active on the HWND.
    """
    if sys.platform != "win32" or not hwnd:
        return False
    dwm = ctypes.windll.dwmapi
    try:
        dark_val = ctypes.c_int(1 if tokens.is_dark else 0)
        dwm.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),
            20,  # DWMWA_USE_IMMERSIVE_DARK_MODE
            ctypes.byref(dark_val),
            ctypes.sizeof(dark_val),
        )
    except Exception:
        pass

    want_dwm_glass = bool(tokens.is_glass and detect_windows_transparency_enabled())
    if want_dwm_glass:
        try:
            margins = _MARGINS(-1, -1, -1, -1)
            hr_m = dwm.DwmExtendFrameIntoClientArea(ctypes.c_void_p(hwnd), ctypes.byref(margins))
            col_none = ctypes.c_uint32(0xFFFFFFFE)  # DWMWA_COLOR_NONE
            dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 35, ctypes.byref(col_none), 4)
            # Clear -> 3 (DWMSBT_TRANSIENTWINDOW Desktop Acrylic), Tinted -> 2 (DWMSBT_MAINWINDOW Mica)
            preferred = 3 if tokens.glass_variant == "clear" else 2
            val = ctypes.c_int(preferred)
            hr_b = dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 38, ctypes.byref(val), 4)
            if hr_b != 0 and preferred != 3:
                val = ctypes.c_int(3)
                hr_b = dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 38, ctypes.byref(val), 4)
            return hr_m == 0 and hr_b == 0
        except Exception:
            return False

    try:
        margins = _MARGINS(0, 0, 0, 0)
        dwm.DwmExtendFrameIntoClientArea(ctypes.c_void_p(hwnd), ctypes.byref(margins))
        none_type = ctypes.c_int(1)  # DWMSBT_NONE
        dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 38, ctypes.byref(none_type), 4)
        bg_hex = tokens.bg_header if not tokens.is_glass else tokens.bg_window
        c = QColor(bg_hex)
        colorref = ctypes.c_uint32(c.red() | (c.green() << 8) | (c.blue() << 16))
        dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 35, ctypes.byref(colorref), 4)
    except Exception:
        pass
    return False


def sync_windows_titlebar(hwnd: int, is_dark: bool, bg_hex: str = "") -> None:
    """Sync native Windows 10/11 titlebar polarity and caption color."""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        dark_val = ctypes.c_int(1 if is_dark else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),
            20,
            ctypes.byref(dark_val),
            ctypes.sizeof(dark_val),
        )
    except Exception:
        pass
    if bg_hex and bg_hex != "transparent":
        try:
            c = QColor(bg_hex)
            colorref = ctypes.c_uint32(c.red() | (c.green() << 8) | (c.blue() << 16))
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(hwnd),
                35,
                ctypes.byref(colorref),
                ctypes.sizeof(colorref),
            )
        except Exception:
            pass


def enable_windows_dark_titlebar(hwnd: int) -> None:
    sync_windows_titlebar(hwnd, is_dark=True)


def paint_soft_shadow(p: QPainter, rect: QRectF, radius: float, max_alpha: int) -> None:
    if max_alpha <= 0:
        return
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    for spread, dy, frac in ((10.0, 4.0, 0.24), (6.0, 2.4, 0.38), (3.0, 1.2, 0.56)):
        sr = rect.adjusted(-spread, -spread + dy, spread, spread + dy)
        p.setBrush(QColor(0, 0, 0, max(1, int(round(max_alpha * frac)))))
        p.drawRoundedRect(sr, radius + spread * 0.7, radius + spread * 0.7)
    p.restore()


def paint_floating_glass_panel(
    p: QPainter,
    rect: QRectF,
    tokens: ThemeTokens,
    radius: float = 20.0,
) -> None:
    """True HIG Liquid Glass layer strictly for floating navigation chrome (no glass-on-glass)."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    paint_soft_shadow(p, rect, radius, tokens.shadow_alpha)

    path = QPainterPath()
    r = rect.adjusted(0.5, 0.5, -0.5, -0.5)
    path.addRoundedRect(r, radius, radius)

    fill_col = _parse_color(tokens.sidebar_fill)
    if tokens.glass_variant == "clear":
        # Subtle diagonal refractive body gradient so the glass reads crystalline over Acrylic
        body = QLinearGradient(r.topLeft(), r.bottomRight())
        top_c = QColor(
            min(255, fill_col.red() + (18 if not tokens.is_dark else 26)),
            min(255, fill_col.green() + (18 if not tokens.is_dark else 30)),
            min(255, fill_col.blue() + (22 if not tokens.is_dark else 42)),
            min(255, fill_col.alpha() + (26 if not tokens.is_dark else 22)),
        )
        bot_c = QColor(
            fill_col.red(),
            fill_col.green(),
            fill_col.blue(),
            max(0, fill_col.alpha() - 18),
        )
        body.setColorAt(0.0, top_c)
        body.setColorAt(0.55, fill_col)
        body.setColorAt(1.0, bot_c)
        p.fillPath(path, QBrush(body))
    else:
        p.fillPath(path, QBrush(fill_col))

    # Lensing sheen along top edge
    p.save()
    p.setClipPath(path)
    sheen_h = min(72.0, r.height() * 0.16)
    sheen = QLinearGradient(r.left(), r.top(), r.left(), r.top() + sheen_h)
    top_spec = _parse_color(tokens.sidebar_rim_top)
    sheen_a = (112 if not tokens.is_dark else 46) if tokens.glass_variant == "clear" else (64 if not tokens.is_dark else 24)
    sheen.setColorAt(0.0, QColor(255, 255, 255, sheen_a))
    sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.fillRect(QRectF(r.left(), r.top(), r.width(), sheen_h), QBrush(sheen))
    p.restore()

    # Dual-corner Fresnel specular rim
    border_col = _parse_color(tokens.sidebar_border)
    rim = QLinearGradient(r.topLeft(), r.bottomRight())
    rim.setColorAt(0.0, top_spec)
    rim.setColorAt(0.28, border_col)
    rim.setColorAt(0.76, border_col)
    if tokens.glass_variant == "clear":
        bot_catch = QColor(255, 255, 255, 130 if not tokens.is_dark else 72)
        rim.setColorAt(1.0, bot_catch)
    else:
        rim.setColorAt(1.0, border_col)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QBrush(rim), 1.1 if tokens.glass_variant == "clear" else 1.0))
    p.drawPath(path)
    p.restore()


def paint_grouped_card(
    p: QPainter,
    rect: QRectF,
    tokens: ThemeTokens,
    radius: float = 14.0,
    active: bool = False,
    accent: Optional[QColor] = None,
) -> None:
    """Calm macOS Inset Grouped frosted surface (zero glass-on-glass glare)."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    r = rect.adjusted(0.5, 0.5, -0.5, -0.5)
    if not tokens.is_dark:
        paint_soft_shadow(p, r, radius, 10 if tokens.glass_variant == "clear" else 8)
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    p.fillPath(path, QBrush(_parse_color(tokens.bg_group)))

    if active and accent is not None:
        p.setPen(QPen(QColor(accent), 1.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
    else:
        if tokens.glass_variant == "clear" and not tokens.is_dark:
            # Subtle crisp outer hairline + inner top highlight so translucent white cards read cleanly
            p.setPen(QPen(QColor(0, 0, 0, 18), 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            inner = QPainterPath()
            inner.addRoundedRect(r.adjusted(1.0, 1.0, -1.0, -1.0), max(2.0, radius - 1.0), max(2.0, radius - 1.0))
            p.setPen(QPen(QColor(255, 255, 255, 118), 0.9))
            p.drawPath(inner)
        else:
            p.setPen(QPen(_parse_color(tokens.card_border), 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
    p.restore()




def composite_over_desktop_backdrop(pm: QPixmap, is_dark: bool) -> QPixmap:
    """Composite a translucent window grab over a realistic soft-focus desktop wallpaper."""
    w, h = pm.width(), pm.height()
    dpr = pm.devicePixelRatio()
    out = QPixmap(w, h)
    out.setDevicePixelRatio(dpr)
    lw, lh = w / dpr, h / dpr
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    if is_dark:
        base = QLinearGradient(0, 0, lw, lh)
        base.setColorAt(0.0, QColor("#0B1628"))
        base.setColorAt(0.45, QColor("#101F3A"))
        base.setColorAt(1.0, QColor("#09111E"))
        p.fillRect(QRectF(0, 0, lw, lh), QBrush(base))
        orbs = (
            (lw * 0.14, lh * 0.20, max(lw, lh) * 0.42, QColor(14, 165, 233, 140)),
            (lw * 0.80, lh * 0.22, max(lw, lh) * 0.38, QColor(99, 102, 241, 130)),
            (lw * 0.62, lh * 0.82, max(lw, lh) * 0.44, QColor(20, 184, 166, 115)),
            (lw * 0.20, lh * 0.84, max(lw, lh) * 0.34, QColor(59, 130, 246, 110)),
        )
    else:
        base = QLinearGradient(0, 0, lw, lh)
        base.setColorAt(0.0, QColor("#C6E4FF"))
        base.setColorAt(0.48, QColor("#DEE6FF"))
        base.setColorAt(1.0, QColor("#FDEBD8"))
        p.fillRect(QRectF(0, 0, lw, lh), QBrush(base))
        orbs = (
            (lw * 0.12, lh * 0.18, max(lw, lh) * 0.44, QColor(56, 189, 248, 165)),
            (lw * 0.82, lh * 0.24, max(lw, lh) * 0.40, QColor(129, 140, 248, 135)),
            (lw * 0.66, lh * 0.82, max(lw, lh) * 0.42, QColor(251, 191, 36, 105)),
            (lw * 0.26, lh * 0.82, max(lw, lh) * 0.36, QColor(45, 212, 191, 115)),
        )
    for ox, oy, rad, col in orbs:
        g = QRadialGradient(QPointF(ox, oy), rad)
        g.setColorAt(0.0, col)
        g.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
        p.fillRect(QRectF(0, 0, lw, lh), QBrush(g))

    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    p.drawPixmap(0, 0, pm)
    p.end()
    return out
