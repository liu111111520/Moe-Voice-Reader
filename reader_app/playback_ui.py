from __future__ import annotations

from functools import lru_cache
from html import escape
from math import ceil, cos, floor, radians, sin

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QTextLayout, QTextOption
from PySide6.QtWidgets import QProgressBar, QPushButton, QSizePolicy, QWidget

from .text import Segment


class SentenceView(QWidget):
    """Keep the selected sentence centered, with its immediate neighbors in view."""

    def __init__(self, placeholder, minimum_height):
        super().__init__()
        self.setObjectName("sentenceView")
        self.setMinimumHeight(minimum_height)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.placeholder = placeholder
        self.setAccessibleName(placeholder)
        self.segments: list[Segment] = []
        self.index = -1
        self.position = -1.0
        self.scroll = QVariantAnimation(self)
        self.scroll.setDuration(290)
        self.scroll.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.scroll.valueChanged.connect(self._set_position)

    def show_sentence(self, segments: list[Segment], index: int):
        same_document = self.segments is segments
        if same_document and self.index == index:
            return
        self.scroll.stop()
        self.segments = segments
        self.index = index
        text = segments[index].text if index >= 0 else ""
        self.setAccessibleName(text or self.placeholder)
        self.setToolTip(f"<p>{escape(text)}</p>" if text else "")
        if same_document and self.isVisible() and 0 < abs(index - self.position) <= 2:
            self.scroll.setStartValue(self.position)
            self.scroll.setEndValue(float(index))
            self.scroll.start()
        else:
            self._set_position(float(index))

    def _set_position(self, position: float):
        self.position = position
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        frame = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QColor("#383243"))
        painter.setBrush(QColor("#211e2a"))
        painter.drawRoundedRect(frame, 12, 12)

        if not self.segments:
            painter.setPen(QColor("#b3a8c3"))
            painter.drawText(frame.adjusted(18, 0, -18, 0), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.placeholder)
            return

        center = frame.center().y()
        spacing = frame.height() * 0.33
        band_height = frame.height() * 0.47
        band = QRectF(7, center - band_height / 2, frame.width() - 14, band_height)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#342841"))
        painter.drawRoundedRect(band, 8, 8)
        painter.setClipRect(frame.adjusted(1, 2, -1, -2))

        start = max(0, floor(self.position) - 1)
        end = min(len(self.segments), ceil(self.position) + 2)
        for index in range(start, end):
            offset = index - self.position
            distance = abs(offset)
            emphasis = max(0.0, 1.0 - distance)
            opacity = max(0.0, 1.0 - max(0.0, distance - 1.0) / 0.52)
            if opacity == 0:
                continue

            height = frame.height() * (0.19 + 0.25 * emphasis)
            text_bounds = QRectF(24, center + offset * spacing - height / 2, frame.width() - 48, height)
            painter.save()
            painter.setOpacity(opacity)
            font = self.font()
            base_size = font.pixelSize() if font.pixelSize() > 0 else 17
            font.setPixelSize(base_size + round(3 * emphasis))
            painter.setFont(font)
            painter.setPen(QColor(
                165 + round(81 * emphasis),
                155 + round(77 * emphasis),
                180 + round(69 * emphasis),
            ))
            self._draw_sentence(painter, self.segments[index].text, text_bounds)
            painter.restore()

    @staticmethod
    def _draw_sentence(painter, text, bounds):
        font = painter.font()
        metrics = QFontMetricsF(font, painter.device())
        max_lines = max(1, floor((bounds.height() + 1) / metrics.lineSpacing()))
        layout = QTextLayout(text, font, painter.device())
        option = QTextOption()
        option.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(option)
        lines = []
        layout.beginLayout()
        for _ in range(max_lines):
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(bounds.width())
            lines.append(line)
        layout.endLayout()

        if not lines:
            return
        last = lines[-1]
        # QTextLine positions use UTF-16 code units, including for emoji.
        utf16 = text.encode("utf-16-le")
        overflow = 2 * (last.textStart() + last.textLength()) < len(utf16)
        top = bounds.center().y() - len(lines) * metrics.lineSpacing() / 2
        for i, line in enumerate(lines):
            y = top + i * metrics.lineSpacing()
            if i == len(lines) - 1 and overflow:
                remaining = utf16[2 * line.textStart():].decode("utf-16-le")
                elided = metrics.elidedText(remaining, Qt.TextElideMode.ElideRight, bounds.width())
                painter.drawText(QPointF(bounds.center().x() - metrics.horizontalAdvance(elided) / 2,
                                         y + metrics.ascent()), elided)
            else:
                line.draw(painter, QPointF(bounds.left(), y))


class ClickableProgressBar(QProgressBar):
    seek_requested = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.width() > 0:
            ratio = max(0.0, min(1.0, event.position().x() / self.width()))
            self.seek_requested.emit(ratio)
            event.accept()
            return
        super().mousePressEvent(event)


class PlayerButton(QPushButton):
    def __init__(self, action, callback, primary=False):
        super().__init__()
        self.setProperty("transport", True)
        self.setProperty("transportPrimary", primary)
        self.setFixedSize(QSize(46, 46) if primary else QSize(39, 39))
        self.setIconSize(QSize(24, 24) if primary else QSize(21, 21))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(callback)
        self.action = None
        self.set_action(action)

    def update_toggle(self, active, paused):
        self.set_action(("resume" if paused else "pause") if active else "play")

    def set_action(self, action):
        if self.action == action:
            return
        self.action = action
        icon, label, shortcut = {
            "previous": ("previous", "上一句", ""),
            "play": ("play", "播放", ""),
            "pause": ("pause", "暂停", "Ctrl+Alt+P"),
            "resume": ("play", "继续朗读", "Ctrl+Alt+P"),
            "next": ("next", "下一句", ""),
            "stop": ("stop", "停止", "Ctrl+Alt+S"),
            "clipboard": ("clipboard", "朗读剪贴板内容", "Ctrl+Alt+R"),
            "settings": ("settings", "设置", ""),
        }[action]
        self.setIcon(_player_icon(icon))
        self.setAccessibleName(label)
        self.setToolTip(f"{label}（{shortcut}）" if shortcut else label)


@lru_cache(maxsize=7)
def _player_icon(action):
    icon = QIcon()
    for mode, color in ((QIcon.Mode.Normal, "#f5eafc"), (QIcon.Mode.Disabled, "#777181")):
        pixmap = QPixmap(48, 48)
        pixmap.fill(Qt.GlobalColor.transparent)
        pixmap.setDevicePixelRatio(2)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        if action == "stop":
            painter.drawRoundedRect(QRectF(6, 6, 12, 12), 1.4, 1.4)
        elif action == "pause":
            painter.drawRoundedRect(QRectF(6, 5, 4, 14), 1, 1)
            painter.drawRoundedRect(QRectF(14, 5, 4, 14), 1, 1)
        elif action == "play":
            painter.drawPolygon(QPolygonF([QPointF(8, 4), QPointF(20, 12), QPointF(8, 20)]))
        elif action == "clipboard":
            speaker = QPolygonF([
                QPointF(4.0, 9.2),
                QPointF(8.2, 9.2),
                QPointF(13.4, 4.8),
                QPointF(13.4, 19.2),
                QPointF(8.2, 14.8),
                QPointF(4.0, 14.8),
            ])
            painter.drawPolygon(speaker)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(color), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(QRectF(12.2, 8.2, 6.2, 7.6), -50 * 16, 100 * 16)
            painter.drawArc(QRectF(13.6, 5.2, 8.2, 13.6), -52 * 16, 104 * 16)
        elif action == "settings":
            points = []
            for tooth in range(8):
                for angle, radius in ((-22.5, 7.8), (-11, 7.8), (-11, 10), (11, 10), (11, 7.8)):
                    theta = radians(tooth * 45 + angle)
                    points.append(QPointF(12 + radius * cos(theta), 12 + radius * sin(theta)))
            gear = QPainterPath()
            gear.addPolygon(QPolygonF(points))
            gear.closeSubpath()
            gear.addEllipse(QRectF(8.5, 8.5, 7, 7))
            painter.drawPath(gear)
        else:
            if action == "previous":
                painter.translate(24, 0)
                painter.scale(-1, 1)
            painter.drawPolygon(QPolygonF([QPointF(5, 5), QPointF(16, 12), QPointF(5, 19)]))
            painter.drawRoundedRect(QRectF(16.5, 5, 2.5, 14), 0.8, 0.8)
        painter.end()
        icon.addPixmap(pixmap, mode)
    return icon
