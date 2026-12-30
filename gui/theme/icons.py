"""Vector navigation glyphs and flat split-controller app icon / .ico generator."""

from __future__ import annotations

import struct
from pathlib import Path

from PyQt6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

_ICON_CACHE: dict[tuple[str, str, int], QIcon] = {}


def make_nav_icon(kind: str, color: QColor, size: int = 18) -> QIcon:
    """Memoized minimal SF-Symbol inspired 1.55px vector glyph for sidebar destinations."""
    key = (kind, color.name(QColor.NameFormat.HexArgb), size)
    cached = _ICON_CACHE.get(key)
    if cached is not None:
        return cached

    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(dpr, dpr)
    pen = QPen(color, 1.55, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    if kind == "overview":
        for rx, ry in ((2.5, 2.5), (10.0, 2.5), (2.5, 10.0), (10.0, 10.0)):
            p.drawRoundedRect(QRectF(rx, ry, 5.5, 5.5), 1.5, 1.5)
    elif kind == "input":
        p.drawRoundedRect(QRectF(2.0, 4.5, 14.0, 9.0), 4.0, 4.0)
        p.drawLine(QPointF(5.5, 9.0), QPointF(8.3, 9.0))
        p.drawLine(QPointF(6.9, 7.6), QPointF(6.9, 10.4))
        p.setBrush(color)
        p.drawEllipse(QPointF(11.4, 8.2), 0.7, 0.7)
        p.drawEllipse(QPointF(13.0, 9.8), 0.7, 0.7)
    elif kind == "calibration":
        p.drawEllipse(QPointF(9.0, 9.0), 6.2, 6.2)
        p.drawLine(QPointF(9.0, 1.8), QPointF(9.0, 4.5))
        p.drawLine(QPointF(9.0, 13.5), QPointF(9.0, 16.2))
        p.drawLine(QPointF(1.8, 9.0), QPointF(4.5, 9.0))
        p.drawLine(QPointF(13.5, 9.0), QPointF(16.2, 9.0))
        p.setBrush(color)
        p.drawEllipse(QPointF(9.0, 9.0), 1.6, 1.6)
    elif kind == "rumble":
        p.drawLine(QPointF(3.0, 9.0), QPointF(3.0, 9.0))
        p.drawLine(QPointF(6.0, 6.0), QPointF(6.0, 12.0))
        p.drawLine(QPointF(9.0, 3.2), QPointF(9.0, 14.8))
        p.drawLine(QPointF(12.0, 6.0), QPointF(12.0, 12.0))
        p.drawLine(QPointF(15.0, 9.0), QPointF(15.0, 9.0))
    elif kind == "appearance":
        p.drawEllipse(QPointF(9.0, 9.0), 6.2, 6.2)
        p.drawEllipse(QPointF(9.0, 9.0), 3.0, 3.0)
        half = QPainterPath()
        half.moveTo(9.0, 2.8)
        half.arcTo(QRectF(2.8, 2.8, 12.4, 12.4), 90.0, 180.0)
        half.closeSubpath()
        p.fillPath(half, QColor(color.red(), color.green(), color.blue(), 80))
    elif kind == "diagnostics":
        p.drawRoundedRect(QRectF(2.2, 3.2, 13.6, 11.6), 2.8, 2.8)
        p.drawLine(QPointF(4.6, 9.2), QPointF(6.8, 9.2))
        p.drawLine(QPointF(6.8, 9.2), QPointF(8.2, 6.2))
        p.drawLine(QPointF(8.2, 6.2), QPointF(10.0, 12.2))
        p.drawLine(QPointF(10.0, 12.2), QPointF(11.4, 9.2))
        p.drawLine(QPointF(11.4, 9.2), QPointF(13.4, 9.2))
    elif kind == "globe":
        p.drawEllipse(QPointF(9.0, 9.0), 6.4, 6.4)
        p.drawEllipse(QPointF(9.0, 9.0), 2.8, 6.4)
        p.drawLine(QPointF(2.8, 9.0), QPointF(15.2, 9.0))
    p.end()
    pm.setDevicePixelRatio(dpr)
    icon = QIcon(pm)
    _ICON_CACHE[key] = icon
    return icon


def _draw_menu_glyph_pixmap(kind: str, color: QColor, size: int) -> QPixmap:
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.fill(Qt.GlobalColor.transparent)
    if kind == "blank":
        pm.setDevicePixelRatio(dpr)
        return pm
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(dpr, dpr)
    k = float(size) / 16.0
    p.setBrush(Qt.BrushStyle.NoBrush)

    if kind == "check":
        pen = QPen(color, 1.8 * k, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.drawLine(QPointF(3.2 * k, 8.2 * k), QPointF(6.5 * k, 11.4 * k))
        p.drawLine(QPointF(6.5 * k, 11.4 * k), QPointF(12.8 * k, 4.8 * k))
    elif kind == "window":
        pen = QPen(color, 1.4 * k, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.drawRect(QRectF(2.2 * k, 2.8 * k, 11.6 * k, 10.4 * k))
        p.drawLine(QPointF(2.2 * k, 5.8 * k), QPointF(13.8 * k, 5.8 * k))
    elif kind == "rumble":
        pen = QPen(color, 1.5 * k, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        for bx, y0, y1 in (
            (2.6, 7.8, 8.2),
            (5.3, 5.2, 10.8),
            (8.0, 2.8, 13.2),
            (10.7, 5.2, 10.8),
            (13.4, 7.8, 8.2),
        ):
            p.drawLine(QPointF(bx * k, y0 * k), QPointF(bx * k, y1 * k))
    elif kind == "power":
        pen = QPen(color, 1.5 * k, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.drawArc(QRectF(3.0 * k, 3.4 * k, 10.0 * k, 10.0 * k), 135 * 16, 270 * 16)
        p.drawLine(QPointF(8.0 * k, 2.2 * k), QPointF(8.0 * k, 7.6 * k))
    elif kind == "globe":
        pen = QPen(color, 1.35 * k, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.drawEllipse(QPointF(8.0 * k, 8.0 * k), 5.6 * k, 5.6 * k)
        p.drawEllipse(QPointF(8.0 * k, 8.0 * k), 2.4 * k, 5.6 * k)
        p.drawLine(QPointF(2.6 * k, 8.0 * k), QPointF(13.4 * k, 8.0 * k))

    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def make_menu_icon(
    kind: str,
    normal_color: QColor,
    active_color: QColor | None = None,
    size: int = 16,
) -> QIcon:
    """Memoized 16px vector icon for tray menus with crisp white hover/selected variant."""
    active_col = active_color if active_color is not None else QColor("#FFFFFF")
    key = (
        "menu",
        kind,
        normal_color.name(QColor.NameFormat.HexArgb),
        active_col.name(QColor.NameFormat.HexArgb),
        size,
    )
    cached = _ICON_CACHE.get(key)
    if cached is not None:
        return cached

    icon = QIcon()
    pm_norm = _draw_menu_glyph_pixmap(kind, normal_color, size)
    icon.addPixmap(pm_norm, QIcon.Mode.Normal, QIcon.State.Off)
    if kind == "blank":
        icon.addPixmap(pm_norm, QIcon.Mode.Active, QIcon.State.Off)
        icon.addPixmap(pm_norm, QIcon.Mode.Selected, QIcon.State.Off)
    else:
        pm_act = _draw_menu_glyph_pixmap(kind, active_col, size)
        icon.addPixmap(pm_act, QIcon.Mode.Active, QIcon.State.Off)
        icon.addPixmap(pm_act, QIcon.Mode.Selected, QIcon.State.Off)
    _ICON_CACHE[key] = icon
    return icon


def _rounded_shell_path(x: float, y: float, w: float, h: float, r_tl: float, r_tr: float, r_br: float, r_bl: float) -> QPainterPath:
    path = QPainterPath()
    path.moveTo(x + r_tl, y)
    path.lineTo(x + w - r_tr, y)
    path.arcTo(QRectF(x + w - 2.0 * r_tr, y, 2.0 * r_tr, 2.0 * r_tr), 90.0, -90.0)
    path.lineTo(x + w, y + h - r_br)
    path.arcTo(QRectF(x + w - 2.0 * r_br, y + h - 2.0 * r_br, 2.0 * r_br, 2.0 * r_br), 0.0, -90.0)
    path.lineTo(x + r_bl, y + h)
    path.arcTo(QRectF(x, y + h - 2.0 * r_bl, 2.0 * r_bl, 2.0 * r_bl), 270.0, -90.0)
    path.lineTo(x, y + r_tl)
    path.arcTo(QRectF(x, y, 2.0 * r_tl, 2.0 * r_tl), 180.0, -90.0)
    path.closeSubpath()
    return path


def draw_controller_icon_pixmap(size: int) -> QPixmap:
    """Render the flat vector split-controller wireless bridge icon at exact pixel size."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    k = float(size) / 512.0

    # Squircle container with diagonal flat sheen facet and crisp inner border
    squircle = QPainterPath()
    squircle.addRoundedRect(QRectF(24 * k, 24 * k, 464 * k, 464 * k), 112 * k, 112 * k)
    p.save()
    p.setClipPath(squircle)
    p.fillRect(QRectF(24 * k, 24 * k, 464 * k, 464 * k), QColor("#121826"))
    sheen = QPainterPath()
    sheen.moveTo(24 * k, 376 * k)
    sheen.lineTo(24 * k, 136 * k)
    sheen.arcTo(QRectF(24 * k, 24 * k, 224 * k, 224 * k), 180.0, -90.0)
    sheen.lineTo(376 * k, 24 * k)
    sheen.closeSubpath()
    p.fillPath(sheen, QColor("#182135"))
    p.restore()

    border_w = max(1.0, 6 * k)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#26334D"), border_w))
    p.drawRoundedRect(QRectF(27 * k, 27 * k, 458 * k, 458 * k), 109 * k, 109 * k)

    # Left controller (L - Cyan)
    left_shell = _rounded_shell_path(84 * k, 102 * k, 118 * k, 308 * k, 60 * k, 14 * k, 14 * k, 60 * k)
    p.save()
    p.setClipPath(left_shell)
    p.fillPath(left_shell, QColor("#00C6E6"))
    p.fillRect(QRectF(188 * k, 102 * k, 14 * k, 308 * k), QColor("#0097B8"))
    p.restore()

    # Right controller (R - Coral Red)
    right_shell = _rounded_shell_path(310 * k, 102 * k, 118 * k, 308 * k, 14 * k, 60 * k, 60 * k, 14 * k)
    p.save()
    p.setClipPath(right_shell)
    p.fillPath(right_shell, QColor("#FF4D4D"))
    p.fillRect(QRectF(310 * k, 102 * k, 14 * k, 308 * k), QColor("#D63338"))
    p.restore()

    # Analog sticks (always visible, scaled sharply)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#121826"))
    stick_r = 30 * k if size >= 32 else 32 * k
    cap_r = 12 * k if size >= 32 else 13 * k
    p.drawEllipse(QPointF(140 * k, 196 * k), stick_r, stick_r)
    p.drawEllipse(QPointF(372 * k, 316 * k), stick_r, stick_r)
    p.setBrush(QColor("#00E0FF"))
    p.drawEllipse(QPointF(140 * k, 196 * k), cap_r, cap_r)
    p.setBrush(QColor("#FF7A7A"))
    p.drawEllipse(QPointF(372 * k, 316 * k), cap_r, cap_r)

    # Fine button details (D-pad, ABXY, minus, plus) at >= 48px
    if size >= 48:
        p.setBrush(QColor("#121826"))
        p.drawRoundedRect(QRectF(156 * k, 132 * k, 22 * k, 6 * k), 3 * k, 3 * k)
        p.drawRoundedRect(QRectF(334 * k, 132 * k, 22 * k, 6 * k), 3 * k, 3 * k)
        p.drawRoundedRect(QRectF(342 * k, 124 * k, 6 * k, 22 * k), 3 * k, 3 * k)
        btn_r = 10.5 * k
        for dx, dy in ((0, -25), (0, 25), (-25, 0), (25, 0)):
            p.drawEllipse(QPointF((140 + dx) * k, (316 + dy) * k), btn_r, btn_r)
            p.drawEllipse(QPointF((372 + dx) * k, (196 + dy) * k), btn_r, btn_r)

    # Center wireless bridge emblem
    cx, cy = 256 * k, 256 * k
    p.setBrush(Qt.BrushStyle.NoBrush)
    if size >= 32:
        arc_w = max(1.2, 9 * k)
        r_out = 39 * k
        pen_out = QPen(QColor("#38BDF8"), arc_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen_out)
        rect_out = QRectF(cx - r_out, cy - r_out, 2 * r_out, 2 * r_out)
        p.drawArc(rect_out, -40 * 16, 80 * 16)
        p.drawArc(rect_out, 140 * 16, 80 * 16)

        r_in = 22 * k
        pen_in = QPen(QColor("#F8FAFC"), arc_w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen_in)
        rect_in = QRectF(cx - r_in, cy - r_in, 2 * r_in, 2 * r_in)
        p.drawArc(rect_in, -36 * 16, 72 * 16)
        p.drawArc(rect_in, 144 * 16, 72 * 16)
        node_r = 9 * k
    else:
        r_mid = 30 * k
        pen_mid = QPen(QColor("#38BDF8"), max(1.1, 14 * k), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen_mid)
        rect_mid = QRectF(cx - r_mid, cy - r_mid, 2 * r_mid, 2 * r_mid)
        p.drawArc(rect_mid, -42 * 16, 84 * 16)
        p.drawArc(rect_mid, 138 * 16, 84 * 16)
        node_r = max(1.2, 13 * k)

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#F8FAFC"))
    p.drawEllipse(QPointF(cx, cy), node_r, node_r)

    p.end()
    return pm


def build_app_icon() -> QIcon:
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(draw_controller_icon_pixmap(sz))
    return icon


def save_app_ico(ico_path: Path) -> Path:
    sizes = (16, 32, 48, 64, 256)
    blobs: list[tuple[int, bytes]] = []
    for sz in sizes:
        pm = draw_controller_icon_pixmap(sz)
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        pm.save(buf, "PNG")
        blobs.append((sz, bytes(buf.data())))

    ico_path.parent.mkdir(parents=True, exist_ok=True)
    header = struct.pack("<HHH", 0, 1, len(blobs))
    dir_entries = bytearray()
    offset = 6 + 16 * len(blobs)
    for sz, data in blobs:
        dim = 0 if sz >= 256 else sz
        dir_entries.extend(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset))
        offset += len(data)
    with open(ico_path, "wb") as f:
        f.write(header)
        f.write(dir_entries)
        for _, data in blobs:
            f.write(data)
    return ico_path
