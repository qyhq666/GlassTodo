"""The panel surface. Blur only the corresponding part of GNOME's wallpaper."""
from math import exp
from pathlib import Path

from gi.repository import Gio
from PIL import Image, ImageEnhance, ImageFilter, ImageOps
from PyQt5.QtCore import QObject, QPointF, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import (QBrush, QColor, QImage, QLinearGradient, QPainter,
                         QPainterPath, QPen, QPixmap, QRadialGradient)


def gradient(rect, *colors):
    brush = QLinearGradient(rect.topLeft(), rect.bottomRight())
    for pos, color in colors:
        brush.setColorAt(pos, QColor(color))
    return brush


def rounded(rect, radius):
    outline = QPainterPath()
    outline.addRoundedRect(QRectF(rect), radius, radius)
    return outline


class Wallpaper(QObject):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.background = Gio.Settings.new("org.gnome.desktop.background")
        self.interface = Gio.Settings.new("org.gnome.desktop.interface")
        self.background.connect("changed", self._reload)
        self.interface.connect("changed::color-scheme", self._reload)
        self._reload()

    def _reload(self, *_):
        key = "picture-uri-dark" if self.interface.get_string("color-scheme") == "prefer-dark" else "picture-uri"
        uri = self.background.get_string(key)
        self.style = self.background.get_string("picture-options")
        self.image = None
        path = Gio.File.new_for_uri(uri).get_path() if uri else None
        if path and Path(path).is_file() and self.style in ("zoom", "stretched", "scaled", "spanned"):
            try:
                with Image.open(path) as source:
                    source.thumbnail((1280, 1280))
                    self.image = ImageOps.exif_transpose(source).convert("RGB")
            except (OSError, ValueError, Image.DecompressionBombError):
                pass  # Solid colors, slideshows and unreadable files use translucent glass.
        self.changed.emit()

    def sample(self, screen, box):
        if self.image is None:
            return None
        geo = screen.virtualGeometry() if self.style == "spanned" else screen.geometry()
        w, h = self.image.size
        sx, sy = geo.width() / w, geo.height() / h
        if self.style != "stretched":
            sx = sy = (min if self.style == "scaled" else max)(sx, sy)
        x = (box.x() - geo.x() - (geo.width() - w * sx) / 2) / sx
        y = (box.y() - geo.y() - (geo.height() - h * sy) / 2) / sy
        bw, bh = box.width() / sx, box.height() / sy
        if x < 0 or y < 0 or x + bw > w + 1 or y + bh > h + 1:
            return None
        # Expand by the blur radius so strong shapes don't leave dark seams.
        pad = 36
        left, top = max(0, int(x) - pad), max(0, int(y) - pad)
        section = self.image.crop((left, top, min(w, int(x+bw)+pad), min(h, int(y+bh)+pad)))
        section = section.filter(ImageFilter.GaussianBlur(max(2, 17 / sx)))
        part = section.crop((round(x-left), round(y-top), round(x+bw-left), round(y+bh-top)))
        part = ImageEnhance.Color(part).enhance(.32)
        return QImage(part.tobytes(), *part.size, part.width * 3, QImage.Format_RGB888).copy()


def panel(size, rect, sample):
    """Cache the expensive paint work until the panel moves or the wallpaper changes."""
    pixmap = QPixmap(size)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    box, radius = QRectF(rect), 28
    shape = rounded(box, radius)
    p.setPen(Qt.NoPen)
    for n in range(17, 0, -1):
        alpha = int(10 * exp(-n*n / 110))
        p.fillPath(rounded(box.adjusted(-n, -n+5, n, n+5), radius+n), QColor(20, 35, 58, alpha))
    p.setClipPath(shape)
    if sample is not None:
        p.setOpacity(.88)
        # The edge bends a slightly wider field of the wallpaper into the panel.
        outer = shape
        for inset, zoom in [(2, 0), (4, 3), (7, 5), (None, 6)]:
            inner = (rounded(box.adjusted(inset, inset, -inset, -inset), radius-inset)
                     if inset is not None else QPainterPath())
            p.setClipPath(outer.subtracted(inner))
            p.drawImage(box.adjusted(-zoom, -zoom, zoom, zoom), sample)
            outer = inner
        p.setClipPath(shape)
        p.setOpacity(1)
    # Blue-grey frost, with cooler light along the lower edge.
    p.fillPath(shape, gradient(box, (0, "#d5e0efff"), (.38, "#bfc7ddf6"),
                               (.78, "#b4bcd4ef"), (1, "#cfc6d9ef")))
    for center, width, color in (
        (box.topLeft() + QPointF(36, -12), 260, "#7fffffff"),
        (box.bottomRight() - QPointF(10, 30), 236, "#76b4ccea"),
        (box.bottomLeft(), 235, "#64c8dbf3"),
    ):
        glow = QRadialGradient(center, width)
        glow.setColorAt(0, QColor(color))
        edge = QColor(color)
        edge.setAlpha(0)
        glow.setColorAt(1, edge)
        p.fillPath(shape, glow)

    # The two opposing highlights suggest the bevel of a curved glass edge.
    p.setClipping(False)
    p.setBrush(Qt.NoBrush)
    for inset, width, colors in (
        (0.8, 1.6, [(0, "#faffffff"), (.43, "#8affffff"), (.67, "#53ffffff"), (1, "#edffffff")]),
        (2.3, 1.4, [(0, "#92ffffff"), (.38, "#0effffff"), (.86, "#20577599"), (1, "#4effffff")]),
        (4.2, 2.3, [(0, "#64ffffff"), (.57, "#04ffffff"), (1, "#48ffffff")]),
    ):
        p.setPen(QPen(QBrush(gradient(box, *colors)), width))
        p.drawRoundedRect(box.adjusted(inset, inset, -inset, -inset), radius-inset, radius-inset)
    p.end()
    return pixmap
