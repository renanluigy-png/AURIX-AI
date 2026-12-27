"""Shared AURIX visual identity for the HUD, setup dialog, taskbar and tray."""

from __future__ import annotations

import sys
from pathlib import Path

def asset_path(name: str) -> Path:
    """Resolve an asset in source mode or inside a PyInstaller one-file bundle."""
    bundle_root = getattr(sys, "_MEIPASS", None)
    candidates = []
    if bundle_root:
        candidates.append(Path(bundle_root) / "assets" / name)
    candidates.append(Path(__file__).resolve().parents[1] / "assets" / name)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0] if candidates else Path(name)


def _draw_fallback_mark(size: int):
    """Paint the brand mark when generated PNG assets are not available."""
    from PySide6.QtCore import Qt, QRectF
    from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen, QPixmap

    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    scale = size / 512.0
    painter.scale(scale, scale)

    bounds = QRectF(18, 18, 476, 476)
    background = QLinearGradient(20, 20, 490, 490)
    background.setColorAt(0.0, QColor("#142a45"))
    background.setColorAt(0.55, QColor("#101b34"))
    background.setColorAt(1.0, QColor("#211b45"))
    painter.setPen(QPen(QColor("#47748e"), 5))
    painter.setBrush(background)
    painter.drawRoundedRect(bounds, 108, 108)

    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(64, 222, 244, 170), 7))
    painter.drawEllipse(QRectF(84, 84, 344, 344))
    painter.save()
    painter.translate(256, 256)
    painter.rotate(-28)
    painter.setPen(QPen(QColor(143, 119, 255, 210), 8))
    painter.drawArc(QRectF(-185, -122, 370, 244), 18 * 16, 146 * 16)
    painter.restore()

    gradient = QLinearGradient(150, 350, 370, 140)
    gradient.setColorAt(0.0, QColor("#56e7ed"))
    gradient.setColorAt(0.5, QColor("#d8fbff"))
    gradient.setColorAt(1.0, QColor("#a68aff"))
    painter.setPen(QPen(QBrush(gradient), 34, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawLine(154, 356, 256, 140)
    painter.drawLine(256, 140, 358, 356)
    painter.setPen(QPen(QColor("#7ee8f4"), 25, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawLine(207, 262, 305, 262)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#f0fdff"))
    painter.drawEllipse(QRectF(243, 244, 26, 26))
    painter.end()
    return pixmap


def brand_pixmap(size: int = 64):
    """Return the current AURIX mark, scaled for a widget."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap

    path = asset_path("aurix-mark.png")
    pixmap = QPixmap(str(path)) if path.is_file() else QPixmap()
    if pixmap.isNull():
        pixmap = _draw_fallback_mark(max(32, int(size)))
    return pixmap.scaled(
        int(size),
        int(size),
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


def app_icon():
    """Return the same icon for the executable window, taskbar and notification tray."""
    from PySide6.QtGui import QIcon

    ico = asset_path("aurix.ico")
    if ico.is_file():
        icon = QIcon(str(ico))
        if not icon.isNull():
            return icon
    png = asset_path("aurix-mark.png")
    if png.is_file():
        icon = QIcon(str(png))
        if not icon.isNull():
            return icon
    return QIcon(_draw_fallback_mark(128))
