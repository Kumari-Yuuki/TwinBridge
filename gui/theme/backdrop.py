"""Windows 11 DWM Acrylic/Mica backdrop sync and Liquid Glass surface painters."""

from __future__ import annotations

import ctypes
import math
import sys
from functools import lru_cache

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


def sync_windows_menu_backdrop(hwnd: int, tokens: ThemeTokens) -> tuple[bool, bool]:
    """Sync Windows 11 DWM Acrylic/Mica & corner preference for popup tray menus.

    Returns ``(dwm_backdrop_active, dwm_rounded_active)``.
    """
    if sys.platform != "win32" or not hwnd:
        return (False, False)
    dwm = ctypes.windll.dwmapi
    hwnd_p = ctypes.c_void_p(hwnd)
    try:
        dark_val = ctypes.c_int(1 if tokens.is_dark else 0)
        dwm.DwmSetWindowAttribute(hwnd_p, 20, ctypes.byref(dark_val), ctypes.sizeof(dark_val))
    except Exception:
        pass

    if tokens.is_glass:
        dwm_rounded = False
        try:
            corner_round = ctypes.c_int(2)  # DWMWCP_ROUND
            hr_c = dwm.DwmSetWindowAttribute(hwnd_p, 33, ctypes.byref(corner_round), 4)
            dwm_rounded = hr_c == 0
        except Exception:
            pass
        if detect_windows_transparency_enabled():
            try:
                margins = _MARGINS(-1, -1, -1, -1)
                hr_m = dwm.DwmExtendFrameIntoClientArea(hwnd_p, ctypes.byref(margins))
                b_default = ctypes.c_uint32(0xFFFFFFFF)  # DWMWA_COLOR_DEFAULT
                dwm.DwmSetWindowAttribute(hwnd_p, 34, ctypes.byref(b_default), 4)
                preferred = 3 if tokens.glass_variant == "clear" else 2
                val = ctypes.c_int(preferred)
                hr_b = dwm.DwmSetWindowAttribute(hwnd_p, 38, ctypes.byref(val), 4)
                if hr_b != 0 and preferred != 3:
                    val = ctypes.c_int(3)
                    hr_b = dwm.DwmSetWindowAttribute(hwnd_p, 38, ctypes.byref(val), 4)
                return (hr_m == 0 and hr_b == 0, dwm_rounded)
            except Exception:
                return (False, dwm_rounded)
        try:
            margins = _MARGINS(0, 0, 0, 0)
            dwm.DwmExtendFrameIntoClientArea(hwnd_p, ctypes.byref(margins))
            none_type = ctypes.c_int(1)  # DWMSBT_NONE
            dwm.DwmSetWindowAttribute(hwnd_p, 38, ctypes.byref(none_type), 4)
            b_col = ctypes.c_uint32(0xFFFFFFFF if dwm_rounded else 0xFFFFFFFE)
            dwm.DwmSetWindowAttribute(hwnd_p, 34, ctypes.byref(b_col), 4)
        except Exception:
            pass
        return (False, dwm_rounded)

    # Steam Classic: flat surface, DWMSBT_NONE, forced 0px square corners, single custom 1px border
    try:
        margins = _MARGINS(0, 0, 0, 0)
        dwm.DwmExtendFrameIntoClientArea(hwnd_p, ctypes.byref(margins))
        none_type = ctypes.c_int(1)  # DWMSBT_NONE
        dwm.DwmSetWindowAttribute(hwnd_p, 38, ctypes.byref(none_type), 4)
        corner_square = ctypes.c_int(1)  # DWMWCP_DONOTROUND
        dwm.DwmSetWindowAttribute(hwnd_p, 33, ctypes.byref(corner_square), 4)
        col_none = ctypes.c_uint32(0xFFFFFFFE)  # DWMWA_COLOR_NONE
        dwm.DwmSetWindowAttribute(hwnd_p, 34, ctypes.byref(col_none), 4)
    except Exception:
        pass
    return (False, False)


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


@lru_cache(maxsize=16)
def _gaussian_shadow_stops(max_alpha: int) -> tuple[tuple[float, int], ...]:
    """Precomputed normalized Gaussian falloff stops for smooth, banding-free drop shadows."""
    k = 4.2
    steps = 12
    e_k = math.exp(-k)
    denom = 1.0 - e_k
    out: list[tuple[float, int]] = []
    for i in range(steps + 1):
        t = i / steps
        w = (math.exp(-k * t * t) - e_k) / denom
        out.append((t, max(0, min(255, int(round(max_alpha * w))))))
    out[-1] = (1.0, 0)
    return tuple(out)


def paint_soft_shadow(p: QPainter, rect: QRectF, radius: float, max_alpha: int) -> None:
    """Analytic 8-tile Gaussian gradient shadow clipped outside the rounded panel interior."""
    if max_alpha <= 0:
        return
    inset_s = 1.5
    dy = 2.0
    spread = 11.5
    sr = rect.adjusted(inset_s, inset_s + dy, -inset_s, -inset_s + dy)
    if sr.width() <= 0.0 or sr.height() <= 0.0:
        return
    r = max(0.0, min(float(radius) - inset_s, sr.width() * 0.5, sr.height() * 0.5))
    s = float(spread)
    dev = p.device()
    dpr = max(1.0, float(dev.devicePixelRatioF())) if dev is not None else 1.0
    snap = lambda v: round(v * dpr) / dpr

    x0, y0, x1, y1 = sr.left(), sr.top(), sr.right(), sr.bottom()
    cx_l = snap(x0 + r)
    cx_r = snap(x1 - r)
    cy_t = snap(y0 + r)
    cy_b = snap(y1 - r)
    if cx_r < cx_l:
        cx_l = cx_r = snap((x0 + x1) * 0.5)
    if cy_b < cy_t:
        cy_t = cy_b = snap((y0 + y1) * 0.5)
    ox0, oy0, ox1, oy1 = snap(x0 - s), snap(y0 - s), snap(x1 + s), snap(y1 + s)

    stops = _gaussian_shadow_stops(int(max_alpha))
    peak_col = QColor(0, 0, 0, stops[0][1])

    p.save()
    outer_clip = QPainterPath()
    outer_clip.addRect(QRectF(ox0 - 1.0, oy0 - 1.0, (ox1 - ox0) + 2.0, (oy1 - oy0) + 2.0))
    panel_cut = QPainterPath()
    panel_r = rect.adjusted(0.5, 0.5, -0.5, -0.5)
    pr = max(0.0, min(float(radius), panel_r.width() * 0.5, panel_r.height() * 0.5))
    panel_cut.addRoundedRect(panel_r, pr, pr)
    p.setClipPath(outer_clip.subtracted(panel_cut))
    p.setPen(Qt.PenStyle.NoPen)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    def _apply_stops(grad, u0: float = 0.0) -> None:
        if u0 > 0.0:
            grad.setColorAt(0.0, peak_col)
            grad.setColorAt(u0, peak_col)
        for t, a in stops:
            grad.setColorAt(min(1.0, u0 + t * (1.0 - u0)), QColor(0, 0, 0, a))

    # Optional center fallback for tiny radii where the bottom shift extends below the panel edge
    if cy_b > rect.bottom() - 1.0 and cx_r > cx_l and cy_b > cy_t:
        p.fillRect(QRectF(cx_l, cy_t, cx_r - cx_l, cy_b - cy_t), peak_col)

    if cx_r > cx_l:
        g_top = QLinearGradient(0.0, y0, 0.0, y0 - s)
        _apply_stops(g_top)
        p.fillRect(QRectF(cx_l, oy0, cx_r - cx_l, cy_t - oy0), QBrush(g_top))

        g_bot = QLinearGradient(0.0, y1, 0.0, y1 + s)
        _apply_stops(g_bot)
        p.fillRect(QRectF(cx_l, cy_b, cx_r - cx_l, oy1 - cy_b), QBrush(g_bot))

    if cy_b > cy_t:
        g_left = QLinearGradient(x0, 0.0, x0 - s, 0.0)
        _apply_stops(g_left)
        p.fillRect(QRectF(ox0, cy_t, cx_l - ox0, cy_b - cy_t), QBrush(g_left))

        g_right = QLinearGradient(x1, 0.0, x1 + s, 0.0)
        _apply_stops(g_right)
        p.fillRect(QRectF(cx_r, cy_t, ox1 - cx_r, cy_b - cy_t), QBrush(g_right))

    rr = r + s
    u0 = r / rr if rr > 0.0 else 0.0
    corners = (
        (QPointF(x0 + r, y0 + r), QRectF(ox0, oy0, cx_l - ox0, cy_t - oy0)),
        (QPointF(x1 - r, y0 + r), QRectF(cx_r, oy0, ox1 - cx_r, cy_t - oy0)),
        (QPointF(x0 + r, y1 - r), QRectF(ox0, cy_b, cx_l - ox0, oy1 - cy_b)),
        (QPointF(x1 - r, y1 - r), QRectF(cx_r, cy_b, ox1 - cx_r, oy1 - cy_b)),
    )
    for center, qrect in corners:
        if qrect.width() > 0.0 and qrect.height() > 0.0:
            rg = QRadialGradient(center, rr)
            _apply_stops(rg, u0=u0)
            p.fillRect(qrect, QBrush(rg))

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
            p.setPen(QPen(QColor(0, 0, 0, 24), 1.0))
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
