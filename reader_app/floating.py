from __future__ import annotations

import sys
from PySide6.QtCore import QRect, QSize, QTimer, Qt
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import QApplication,QHBoxLayout,QLabel,QPushButton,QSlider,QSizePolicy,QVBoxLayout,QWidget,QSizeGrip,QDoubleSpinBox,QGraphicsScene
from . import APP_NAME, VERSION
from .playback_ui import ClickableProgressBar, PlayerButton, SentenceView
from .theme import dark_titlebar
from .scaling import ScaledView
from .win32 import show_topmost


def clock_text(milliseconds):
    seconds=max(0,round(milliseconds/1000))
    return f"{seconds//3600}:{seconds//60%60:02d}:{seconds%60:02d}" if seconds>=3600 else f"{seconds//60:02d}:{seconds%60:02d}"


def timeline_text(state):
    elapsed=("≈" if state["elapsed_estimated"] else "")+clock_text(state["elapsed_ms"])
    total=("≈" if state["total_estimated"] else "")+clock_text(state["total_ms"])
    return f"{elapsed}  |  {total}"


class FloatingPlayer(QWidget):
    CANVAS_WIDTH=480
    CANVAS_HEIGHT=580
    MIN_WIDTH=436
    MIN_HEIGHT=528

    def __init__(self,main):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint |
                         Qt.WindowType.WindowMinimizeButtonHint | Qt.WindowType.WindowCloseButtonHint)
        self.main=main
        self.setStyleSheet(main.styleSheet())
        self.setWindowTitle(f"{APP_NAME} {VERSION}")
        self.setWindowIcon(main.windowIcon())
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMinimumSize(self.MIN_WIDTH,self.MIN_HEIGHT)
        self.resize(self.CANVAS_WIDTH,self.CANVAS_HEIGHT)
        self.placed=False
        self.canvas=QWidget(); self.canvas.setObjectName('floatingCanvas')
        self.canvas.setFixedSize(self.CANVAS_WIDTH,self.CANVAS_HEIGHT)
        self.canvas.setStyleSheet(main.styleSheet()+"""
QWidget#floatingCanvas,QWidget#floatingCanvas QWidget{font-size:15px;font-weight:500}
QWidget#floatingCanvas QPushButton,QWidget#floatingCanvas QDoubleSpinBox{font-size:15px;font-weight:600}
QWidget#floatingCanvas QLabel#hint{font-size:13px;color:#c0bbcb;font-weight:500}
QWidget#floatingCanvas QLabel#floatingCaption{font-size:16px;font-weight:600;color:#ebe5f3}
QWidget#floatingCanvas QWidget#sentenceView{font-size:17px;font-weight:550}
""")
        box=QVBoxLayout(self.canvas); box.setContentsMargins(16,12,16,14); box.setSpacing(9)
        row=QHBoxLayout(); self.caption=QLabel("准备朗读"); self.caption.setObjectName('floatingCaption'); row.addWidget(self.caption,1)
        self.clipboard_button = PlayerButton("clipboard", lambda: main.safe(main.read_clipboard))
        self.settings_button = PlayerButton("settings", main.show_settings)
        row.addWidget(self.clipboard_button)
        row.addWidget(self.settings_button)
        box.addLayout(row)
        hotkey_hint = "⌘+⌥+R" if sys.platform == "darwin" else "Ctrl+Alt+R"
        self.sentence = SentenceView(f"复制回答后，点击喇叭图标或按 {hotkey_hint}", 132)
        box.addWidget(self.sentence, 1)
        info_box = QVBoxLayout()
        info_box.setContentsMargins(0, 0, 0, 0)
        info_box.setSpacing(2)
        self.time=QLabel("00:00  |  00:00"); self.time.setStyleSheet("font-size:24px;color:#c5a8e6;font-weight:650"); info_box.addWidget(self.time)
        self.hint=QLabel("原速音频时长（不含停顿）"); self.hint.setObjectName("hint"); self.hint.setWordWrap(True); info_box.addWidget(self.hint)
        self.buffer_label=QLabel(); self.buffer_label.setWordWrap(True); self.buffer_label.setObjectName('hint'); info_box.addWidget(self.buffer_label)
        box.addLayout(info_box)
        self.error_label = QLabel()
        self.error_label.setTextFormat(Qt.TextFormat.PlainText)
        self.error_label.setWordWrap(True)
        self.error_label.setMaximumHeight(68)
        self.error_label.setStyleSheet("color:#f2b4c7;font-size:13px")
        box.addWidget(self.error_label)
        self.error_label.hide()
        self.error_timer = QTimer(self)
        self.error_timer.setSingleShot(True)
        self.error_timer.timeout.connect(self.error_label.hide)
        self.retry=QPushButton("恢复后台生成"); self.retry.clicked.connect(lambda:main.safe(main.engine.retry_generation)); box.addWidget(self.retry); self.retry.hide()
        self.progress = ClickableProgressBar(); self.progress.setRange(0, 1000)
        self.progress.setToolTip("点击进度条可跳转到对应句子")
        self.progress.seek_requested.connect(lambda ratio: main.safe(lambda: main.engine.seek_ratio(ratio)))
        box.addWidget(self.progress)
        row = QHBoxLayout()
        row.setSpacing(11)
        self.previous = PlayerButton("previous", lambda: main.safe(lambda: main.engine.move_sentence(-1)))
        self.toggle = PlayerButton("play", lambda: main.safe(main.play_pause), primary=True)
        self.next = PlayerButton("next", lambda: main.safe(lambda: main.engine.move_sentence(1)))
        self.stop = PlayerButton("stop", lambda: main.safe(main.engine.stop))
        row.addStretch()
        for button in (self.previous, self.toggle, self.next, self.stop):
            row.addWidget(button, alignment=Qt.AlignmentFlag.AlignVCenter)
        row.addStretch()
        box.addLayout(row)
        row=QHBoxLayout(); row.addWidget(QLabel("语速"))
        self.speed=QSlider(Qt.Orientation.Horizontal); self.speed.setRange(5,15)
        self.speed.setValue(round(main.config.settings.speed*10))
        self.speed.valueChanged.connect(main.set_speed_value)
        row.addWidget(self.speed,1); self.speed_label=QLabel(); row.addWidget(self.speed_label); box.addLayout(row)
        row=QHBoxLayout(); row.addWidget(QLabel("音量"))
        self.volume=QSlider(Qt.Orientation.Horizontal); self.volume.setRange(0,100); self.volume.setValue(main.config.settings.volume)
        self.volume.valueChanged.connect(main.set_volume_value)
        row.addWidget(self.volume,1); self.volume_label=QLabel(); row.addWidget(self.volume_label); box.addLayout(row)
        row=QHBoxLayout(); row.addWidget(QLabel("句间停顿"))
        self.sentence_gap=QDoubleSpinBox(); self.sentence_gap.setDecimals(1); self.sentence_gap.setRange(0,60); self.sentence_gap.setSingleStep(.5)
        self.sentence_gap.setSuffix(" 秒"); self.sentence_gap.setValue(main.config.settings.sentence_gap_seconds)
        self.sentence_gap.valueChanged.connect(main.set_gap_value)
        row.addWidget(self.sentence_gap); row.addStretch(); box.addLayout(row)
        self.model_row = QHBoxLayout()
        self.model_row.setSpacing(8)
        self.model_status = QPushButton()
        self.model_status.setIconSize(QSize(10, 10))
        self.model_status.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.model_status.clicked.connect(main.show_model_settings)
        self.model_status.setStyleSheet("QPushButton {padding: 4px 9px; font-size: 13px;}")
        self.model_row.addWidget(self.model_status)
        self.model_detail_label = QLabel()
        self.model_detail_label.setObjectName("hint")
        self.model_detail_label.setTextFormat(Qt.TextFormat.PlainText)
        self.model_detail_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.model_row.addWidget(self.model_detail_label, 1)
        self.model_row.addStretch(0)
        box.addLayout(self.model_row)
        self.scene=QGraphicsScene(self); self.proxy=self.scene.addWidget(self.canvas)
        self.scene.setSceneRect(0,0,self.CANVAS_WIDTH,self.CANVAS_HEIGHT)
        self.view=ScaledView(self.scene,self)
        outer=QVBoxLayout(self); outer.setContentsMargins(0,0,0,0); outer.addWidget(self.view)
        self.size_grip=QSizeGrip(self)
        self.size_grip.setStyleSheet('QSizeGrip{background:transparent;border-right:2px solid #a48bbd;border-bottom:2px solid #a48bbd}')
        self.size_grip.raise_()
        self._shortcuts = []
        for sequence, action in (
            ("Ctrl+Alt+R", lambda: main.safe(main.read_clipboard)),
            ("Space", lambda: main.safe(main.play_pause)),
            ("Escape", lambda: main.safe(main.engine.stop)),
        ):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(action)
            self._shortcuts.append(shortcut)

    def set_model_status(self, state, label, detail):
        colors = {"available": "#70d7a2", "unavailable": "#f18f9d", "pending": "#a9a6bb"}
        dot = QPixmap(20, 20)
        dot.setDevicePixelRatio(2)
        dot.fill(Qt.GlobalColor.transparent)
        painter = QPainter(dot)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colors[state]))
        painter.drawEllipse(0, 0, 10, 10)
        painter.end()
        self.model_status.setIcon(QIcon(dot))
        self.model_status.setText(label)
        self.model_status.setToolTip(detail)
        self.model_status.setAccessibleDescription(detail)
        if state == "available":
            self.model_detail_label.clear()
            self.model_detail_label.hide()
            self.model_row.setStretch(2, 1)
        else:
            short = detail.split(" · ", 1)[-1]
            metrics = self.model_detail_label.fontMetrics()
            self.model_detail_label.setText(metrics.elidedText(short, Qt.TextElideMode.ElideRight, 260))
            self.model_detail_label.setToolTip(detail)
            self.model_detail_label.show()
            self.model_row.setStretch(2, 0)

    @property
    def content_scale(self):
        return self.view.transform().m11()

    def control_fits(self,control):
        polygon=self.proxy.mapToScene(self.proxy.subWidgetRect(control))
        rect=self.view.mapFromScene(polygon).boundingRect()
        return self.view.viewport().rect().adjusted(-1,-1,1,1).contains(rect)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'size_grip'):
            self.size_grip.setGeometry(self.width()-19,self.height()-19,16,16); self.size_grip.raise_()

    def present(self):
        if self.isMinimized():
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        if not self.placed or not self._has_reachable_title_bar():
            available = self.main.screen().availableGeometry()
            frame = self.frameGeometry()
            self.move(max(available.left(), available.right() - frame.width() - 20),
                      max(available.top(), available.bottom() - frame.height() - 30))
            self.placed = True
        self.show()
        show_topmost(self)

    def _has_reachable_title_bar(self):
        frame = self.frameGeometry()
        title = QRect(frame.x(), frame.y(), frame.width(), 24)
        for screen in QApplication.screens():
            overlap = screen.availableGeometry().intersected(title)
            if overlap.width() >= min(96, title.width()) and overlap.height() >= 16:
                return True
        return False

    def showEvent(self,event):
        super().showEvent(event); dark_titlebar(self)

    def show_error(self, message):
        self.error_label.setText(message)
        self.error_label.setToolTip(message)
        self.error_label.show()
        self.error_timer.start(15000)

    def update_state(self,state):
        engine=self.main.engine
        names={"loading":"正在准备","playing":"正在朗读","gap":"句间停顿","paused":"已暂停","stopped":"已停止","completed":"朗读完成","error":"朗读出错"}
        caption = names.get(state['state'], '准备朗读')
        if state['total']:
            caption += f" · 第 {state['segment']} / {state['total']} 句"
        self.caption.setText(caption)
        self.sentence.show_sentence(engine.segments, state["segment"] - 1)
        self.time.setText(timeline_text(state))
        self.hint.setText("未生成部分为估算 · 原速时长（不含停顿）" if state["total_estimated"] else "原速音频时长（不含停顿）")
        self.buffer_label.setText(state["buffer_summary"])
        self.retry.setVisible(bool(state["generation_error"]))
        self.retry.setToolTip(state["generation_error"])
        self.progress.setValue(round(min(1,state['elapsed_ms']/max(1,state['total_ms']))*1000))
        self.toggle.update_toggle(engine.active, engine.paused)
        self.toggle.setEnabled(bool(state["total"]))
        self.previous.setEnabled(state["can_previous"]); self.next.setEnabled(state["can_next"])
        self.stop.setEnabled(engine.active)
        self.speed.blockSignals(True); self.speed.setValue(round(state['speed']*10)); self.speed.blockSignals(False)
        self.speed_label.setText(f"{state['speed']:.1f}×")
        self.volume.blockSignals(True); self.volume.setValue(state['volume']); self.volume.blockSignals(False)
        self.volume_label.setText(f"{state['volume']}%")
        self.sentence_gap.blockSignals(True); self.sentence_gap.setValue(state['sentence_gap_seconds']); self.sentence_gap.blockSignals(False)

    def closeEvent(self,event):
        event.ignore()
        if self.main.closes_to_tray():
            self.hide()
        else:
            self.main.quit_app()
