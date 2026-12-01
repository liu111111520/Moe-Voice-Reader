from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QGraphicsProxyWidget, QGraphicsView, QToolTip


class ScaledView(QGraphicsView):
    """Keep an interactive widget canvas at a uniform scale, including fonts."""
    def __init__(self,scene,parent):
        super().__init__(scene,parent)
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setRenderHints(QPainter.RenderHint.Antialiasing|QPainter.RenderHint.TextAntialiasing|QPainter.RenderHint.SmoothPixmapTransform)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if self.scene(): self.fitInView(self.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)

    def viewportEvent(self, event):
        if event.type() == QEvent.Type.ToolTip:
            proxy = self.itemAt(event.pos())
            if isinstance(proxy, QGraphicsProxyWidget):
                canvas_pos = proxy.mapFromScene(self.mapToScene(event.pos())).toPoint()
                child = proxy.widget().childAt(canvas_pos)
                if child and child.toolTip():
                    scene_rect = proxy.mapToScene(proxy.subWidgetRect(child))
                    viewport_rect = self.mapFromScene(scene_rect).boundingRect()
                    QToolTip.showText(event.globalPos(), child.toolTip(), self.viewport(), viewport_rect)
                    return True
        return super().viewportEvent(event)
