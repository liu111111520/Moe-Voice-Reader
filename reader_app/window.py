from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFormLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QPlainTextEdit,
    QPushButton, QSpinBox, QSplitter, QStackedWidget, QSystemTrayIcon, QTabWidget, QScrollArea,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .config import ConfigStore, MODEL, VOICE_PRESETS, VOICE_PRESET_NAMES, ReaderError, validate_voice_id
from .audio import inspect_mp3
from .network import FishClient
from .player import PlaybackEngine
from .storage import Library
from .text import Message, load_conversation, validate_text
from .win32 import NativeControls, show_topmost
from .floating import FloatingPlayer
from . import APP_NAME, VERSION
from .theme import apply_dark_palette,dark_titlebar

STYLE = """
QWidget{background:#1b1d25;color:#e0ddea;font-family:'Microsoft YaHei UI';font-size:13px}QMainWindow,QWidget#root{background:#15171e}
QLabel{background:transparent}QLabel#hint{color:#aaa7bb;font-size:11px}
QPushButton{background:#292c38;border:1px solid #454252;color:#d4c3e6;border-radius:8px;padding:9px 15px;font-weight:550}
QPushButton:hover{background:#373143}QPushButton:disabled{color:#777686;background:#22242d}QPushButton#primary{background:#76538b;color:#f3edf7;border-color:#9872ad}QPushButton#primary:hover{background:#89639e}
QWidget#sentenceView{font-size:17px;font-weight:550}
QPushButton[transport="true"]{padding:0;background:#292633;border:1px solid #48404f;border-radius:11px}
QPushButton[transport="true"]:hover{background:#3c3248;border-color:#766186}
QPushButton[transport="true"]:pressed{background:#32283d}
QPushButton[transportPrimary="true"]{background:#76538b;border:1px solid #a581b9;border-radius:23px}
QPushButton[transportPrimary="true"]:hover{background:#8a64a1;border-color:#c4a1d4}
QPushButton[transportPrimary="true"]:pressed{background:#664777}
QPushButton[transport="true"]:focus{border:2px solid #cbb0e6}
QPushButton[transport="true"]:disabled{background:#26242e;border-color:#393541}
QTabWidget::pane{background:#1b1d25;border:1px solid #363947;border-radius:10px}QTabBar::tab{padding:11px 23px;border:none;color:#aaa7bb}QTabBar::tab:selected{color:#d3b7ef;border-bottom:3px solid #ac83c8}
QPlainTextEdit,QLineEdit,QSpinBox,QDoubleSpinBox,QComboBox,QTableWidget{background:#171920;color:#e0ddea;border:1px solid #3a3d4b;border-radius:7px;padding:7px;selection-background-color:#654d79;selection-color:#f3edf7}
QLineEdit,QSpinBox,QDoubleSpinBox,QComboBox{min-height:22px}QScrollArea{border:none;background:#1b1d25}
QHeaderView::section{background:#292c38;color:#c5b3d5;padding:8px;border:none}QTableWidget{gridline-color:#363947}QSlider::groove:horizontal{height:5px;background:#3a3d4b;border-radius:2px}QSlider::sub-page:horizontal{background:#ab84c4;border-radius:2px}QSlider::handle:horizontal{background:#c7a6e0;border:none;width:13px;margin:-4px 0;border-radius:6px}
QProgressBar{border:none;background:#363947;border-radius:4px;max-height:8px;text-align:center;color:transparent}QProgressBar::chunk{background:#b18bcd;border-radius:4px}
QCheckBox{spacing:7px;color:#c7bfd2}QStatusBar{background:#191b23;color:#b4a8c3}QToolTip{background:#292c38;color:#e0ddea;border:1px solid #5a4d67;padding:5px}
QMenu{background:#22252f;border:1px solid #454252}QMenu::item:selected{background:#544260}QSizeGrip{background:transparent}
"""


def app_icon():
    pix = QPixmap(64, 64); pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix); painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#9565a1")); painter.setPen(Qt.PenStyle.NoPen); painter.drawRoundedRect(2, 2, 60, 60, 17, 17)
    painter.setPen(QColor("#ffffff")); painter.setFont(QFont("Segoe UI", 31)); painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, "♫"); painter.end()
    return QIcon(pix)


class ReaderWindow(QMainWindow):
    def __init__(self, config: ConfigStore, *, api=None, model_probe=None, register_hotkeys=True, tray=True, clipboard_reader=None):
        super().__init__()
        apply_dark_palette(QApplication.instance())
        self.config = config
        self.library = Library(config.home, config.settings.cache_limit_mb)
        if config.settings.clear_cache_on_start_and_exit and not config.load_error:
            self.library.prune(clear=True)
        self.api = api or FishClient(config, self)
        self.model_probe = model_probe or FishClient(config, self)
        self.engine = PlaybackEngine(config, self.library, self.api, self)
        self.clipboard_reader = clipboard_reader or (lambda: QApplication.clipboard().text())
        self.messages = []
        self.both = False
        self.import_messages = []
        self.import_path = None
        self.closed = False
        self._shutdown_pending = False
        self._was_active = False
        self.last_state = ""
        self.tray = None
        self.native = None
        self.setWindowTitle(f"{APP_NAME} {VERSION} · 设置")
        self.setWindowIcon(app_icon())
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.resize(820, 690); self.setMinimumSize(680, 490)
        self.setStyleSheet(STYLE)
        self._build()
        self.settings_save_timer=QTimer(self); self.settings_save_timer.setSingleShot(True)
        self.settings_save_timer.timeout.connect(lambda:self.safe(self.config.save))
        self.floating=FloatingPlayer(self)
        self.model_check_timer = QTimer(self)
        self.model_check_timer.setSingleShot(True)
        self.model_check_timer.timeout.connect(self._model_check_timed_out)
        self._model_status("pending", "模型待检测", "启动时自动核对，也可以在设置中重新检测。")
        self.engine.changed.connect(self._state)
        self.engine.error.connect(self._error)
        if tray and QSystemTrayIcon.isSystemTrayAvailable(): self._create_tray()
        self.native = NativeControls(self.floating, lambda: self.safe(self.read_clipboard),
                                     lambda: self.safe(self.engine.pause_toggle), lambda: self.safe(self.engine.stop),
                                     show=self.open_from_launcher, register_hotkeys=register_hotkeys)
        QApplication.instance().installNativeEventFilter(self.native)
        if register_hotkeys:
            self.hotkey_status.setText("Ctrl+Alt+R 朗读 · Ctrl+Alt+P 暂停/继续 · Ctrl+Alt+S 停止")
            if self.native.fallback:
                self.hotkey_status.setText(self.hotkey_status.text()+"　|　占用兼容："+"、".join(self.native.fallback))
            if self.native.unavailable:
                self.hotkey_status.setText("快捷键无法启用："+"、".join(self.native.unavailable)+"；请用界面按钮。")
                self.statusBar().showMessage(self.hotkey_status.text())
        self.cache_timer = QTimer(self); self.cache_timer.setInterval(5000); self.cache_timer.timeout.connect(self.refresh_cache); self.cache_timer.start()
        self.refresh_cache(); self._update_voice()
        self.engine._emit()
        if config.load_error: self._error(config.load_error)

    def button(self, text, callback, primary=False):
        widget = QPushButton(text)
        if primary: widget.setObjectName("primary")
        widget.clicked.connect(lambda _checked=False: self.safe(callback))
        return widget

    def safe(self, callback):
        try: callback()
        except (ReaderError, OSError, ValueError) as error: self._error(str(error))

    def _build(self):
        root = QWidget(); root.setObjectName("root"); self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 12, 16, 8)
        self.tabs = QTabWidget()
        self.settings_tab = self._settings_tab()
        self.reading_tab = self._reading_tab()
        self.tabs.addTab(self.settings_tab, "设置与缓存")
        self.tabs.addTab(self.reading_tab, "剪贴板预览")
        layout.addWidget(self.tabs)

    def _reading_tab(self):
        tab = QWidget(); box = QVBoxLayout(tab)
        self.restore_import_button = self.button("恢复上次导入", self.restore_import)
        self.restore_import_button.setVisible(bool(self.config.settings.last_import))
        box.addWidget(self.restore_import_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.reading_pages = QStackedWidget()
        self.clipboard_panel = self._clipboard_panel()
        self.conversation_panel = self._conversation_panel()
        self.reading_pages.addWidget(self.clipboard_panel)
        self.reading_pages.addWidget(self.conversation_panel)
        box.addWidget(self.reading_pages)
        return tab

    def _clipboard_panel(self):
        tab = QWidget(); box = QVBoxLayout(tab)
        hint = QLabel("先在 ChatGPT 点击回答的复制按钮，再按 Ctrl+Alt+R。程序不会监听剪贴板变化。")
        hint.setObjectName("hint"); hint.setWordWrap(True); box.addWidget(hint)
        self.preview = QPlainTextEdit(); self.preview.setReadOnly(True); self.preview.setPlaceholderText("触发读取后，文字会显示在这里。启动程序不会读取剪贴板。")
        box.addWidget(self.preview)
        row = QHBoxLayout()
        row.addWidget(self.button("只读取到预览", lambda: self.read_clipboard(play=False)))
        row.addWidget(self.button("从头播放", lambda: self.engine.start(from_beginning=True)))
        row.addWidget(QLabel("从第")); self.segment_start = QSpinBox(); self.segment_start.setRange(1, 1); row.addWidget(self.segment_start); row.addWidget(QLabel("句"))
        row.addWidget(self.button("从此句开始", lambda: self.engine.start(selected_segment=self.segment_start.value() - 1)))
        row.addStretch(); box.addLayout(row)
        return tab

    def _conversation_panel(self):
        tab = QWidget(); box = QVBoxLayout(tab)
        row = QHBoxLayout()
        row.addWidget(self.button("返回剪贴板预览", lambda: self.reading_pages.setCurrentWidget(self.clipboard_panel)))
        self.mode = QComboBox(); self.mode.addItems(["只朗读 GPT 回答", "双方完整对话"]); row.addWidget(self.mode); row.addStretch(); box.addLayout(row)
        self.import_note = QLabel(); self.import_note.setTextFormat(Qt.TextFormat.PlainText)
        self.import_note.setObjectName("hint"); self.import_note.setWordWrap(True); box.addWidget(self.import_note)
        split = QSplitter(Qt.Orientation.Horizontal)
        self.table = QTableWidget(0, 2); self.table.setHorizontalHeaderLabels(["角色", "消息预览"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows); self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers); self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._selected_message)
        split.addWidget(self.table)
        self.message_preview = QPlainTextEdit(); self.message_preview.setReadOnly(True); split.addWidget(self.message_preview)
        split.setStretchFactor(0, 1); split.setStretchFactor(1, 1); box.addWidget(split)
        buttons = QHBoxLayout(); buttons.addWidget(self.button("从所选消息开始", self.play_selected, True)); buttons.addWidget(self.button("按当前模式继续 / 播放", self.play_import)); buttons.addStretch(); box.addLayout(buttons)
        return tab

    def _settings_tab(self):
        tab = QWidget(); layout = QVBoxLayout(tab); form = QFormLayout(); form.setVerticalSpacing(10)
        layout.setContentsMargins(16, 12, 16, 12)
        row = QHBoxLayout()
        self.voice_label = QLabel()
        row.addWidget(self.voice_label)
        row.addStretch()
        row.addWidget(self.button("重新检测模型", self.check_model))
        layout.addLayout(row)
        self.connection = QLabel("连接尚未检查")
        self.connection.setObjectName("hint")
        self.connection.setTextFormat(Qt.TextFormat.PlainText)
        self.connection.setWordWrap(True)
        layout.addWidget(self.connection)
        self.key_input = QLineEdit(); self.key_input.setEchoMode(QLineEdit.EchoMode.Password); self.key_input.setPlaceholderText("已保存时留空可保持原 Key；仅在本地填写")
        form.addRow("Fish API Key", self.key_input)
        key_link = QLabel('<a href="https://fish.audio/app/api-keys">在 Fish Audio 获取 API Key</a>，粘贴后点击「保存本地设置」。')
        key_link.setOpenExternalLinks(True); key_link.setWordWrap(True)
        key_link.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        form.addRow("", key_link)
        saved_voice = self.config.settings.voice_id
        self._custom_voice_draft = self.config.settings.custom_voice_id
        self.voice_preset = QComboBox()
        for name, voice_id in VOICE_PRESETS:
            self.voice_preset.addItem(name, voice_id)
        self.voice_preset.addItem("自定义音色", "")
        form.addRow("选择音色", self.voice_preset)
        self.voice_input = QLineEdit(saved_voice)
        self.voice_input.setPlaceholderText("粘贴 Fish Audio 音色 ID")
        form.addRow("音色 reference_id", self.voice_input)
        self._sync_voice_preset(saved_voice)
        self.voice_preset.currentIndexChanged.connect(self._choose_voice_preset)
        self.voice_input.textChanged.connect(self._sync_voice_preset)
        voice_choices = QHBoxLayout()
        self.voice_market_button = QPushButton("音色市场")
        market = QMenu(self.voice_market_button)
        market.addAction("浏览 Fish Audio 音色库", lambda: QDesktopServices.openUrl(QUrl("https://fish.audio/app/voice-library/")))
        for name, voice_id in VOICE_PRESETS:
            market.addAction(f"查看「{name}」",
                             lambda checked=False, value=voice_id: QDesktopServices.openUrl(QUrl(f"https://fish.audio/m/{value}/")))
        self.voice_market_button.setMenu(market)
        voice_choices.addWidget(self.voice_market_button)
        voice_choices.addStretch()
        form.addRow("", voice_choices)
        voice_hint = QLabel("选一个内置音色，或直接粘贴其他音色 ID，再点「保存本地设置」。会记住最近保存的自定义音色。")
        voice_hint.setWordWrap(True)
        form.addRow("", voice_hint)
        self.cache_limit = QSpinBox(); self.cache_limit.setRange(64, 10240); self.cache_limit.setSuffix(" MB"); self.cache_limit.setValue(self.config.settings.cache_limit_mb); form.addRow("缓存空间上限", self.cache_limit)
        self.restore_check = QCheckBox("重复朗读相同内容时从保存的位置继续"); self.restore_check.setChecked(self.config.settings.restore_progress); form.addRow("播放进度", self.restore_check)
        self.tray_check = QCheckBox("关闭播放器时收起到系统托盘"); self.tray_check.setChecked(self.config.settings.close_to_tray); form.addRow("后台运行", self.tray_check)
        self.proxy_check = QCheckBox("使用已有 Windows 系统代理，不修改系统设置"); self.proxy_check.setChecked(self.config.settings.use_system_proxy); form.addRow("网络", self.proxy_check)
        self.floating_check=QCheckBox("朗读开始时自动显示置顶悬浮播放器"); self.floating_check.setChecked(self.config.settings.floating_player); form.addRow("悬浮窗",self.floating_check)
        self.cleanup_cache = QCheckBox("启动和彻底退出时清空音频缓存")
        self.cleanup_cache.setChecked(self.config.settings.clear_cache_on_start_and_exit)
        form.addRow("自动清理", self.cleanup_cache)
        layout.addLayout(form)
        row = QHBoxLayout(); row.addWidget(self.button("保存本地设置", self.save_settings, True)); row.addWidget(self.button("测试已保存音色", self.test_voice)); row.addStretch(); layout.addLayout(row)
        self.cache_label = QLabel(); self.cache_label.setWordWrap(True); layout.addWidget(self.cache_label)
        row = QHBoxLayout(); row.addWidget(self.button("清空音频缓存", self.clear_cache)); row.addWidget(self.button("打开缓存目录", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.library.directory))))); row.addStretch(); layout.addLayout(row)
        policy = QLabel("检测模型时，在官方价格表确认 $0 后尝试合成一句固定测试文字。\n程序不会改用付费模型或自动重试。实际用量请以 Fish Audio 账单为准。")
        policy.setWordWrap(True); policy.setObjectName("hint"); layout.addWidget(policy)
        self.hotkey_status = QLabel("全局快捷键未启用")
        self.hotkey_status.setObjectName("hint")
        self.hotkey_status.setWordWrap(True)
        layout.addWidget(self.hotkey_status)
        layout.addStretch()
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(tab)
        return scroll

    def _sync_voice_preset(self, value):
        voice_id = value.strip()
        index = self.voice_preset.findData(voice_id)
        if voice_id not in VOICE_PRESET_NAMES:
            self._custom_voice_draft = value
        with QSignalBlocker(self.voice_preset):
            self.voice_preset.setCurrentIndex(index if index >= 0 else self.voice_preset.findData(""))

    def _choose_voice_preset(self, index):
        if index < 0:
            return
        voice_id = self.voice_preset.itemData(index)
        self.voice_input.setText(voice_id or self._custom_voice_draft)
        if not voice_id:
            self.voice_input.setFocus()
            self.voice_input.selectAll()

    def _update_voice(self):
        label = VOICE_PRESET_NAMES.get(self.config.settings.voice_id, "自定义音色")
        self.voice_label.setText(f"当前音色：{label}")

    def read_clipboard(self, play=True):
        text = self.clipboard_reader()
        validate_text(text)
        self.preview.setPlainText(text); self.messages = [Message("assistant", text)]; self.both = False
        self.reading_pages.setCurrentWidget(self.clipboard_panel)
        self.engine.load(self.messages)
        self.segment_start.setRange(1, max(1, len(self.engine.segments)))
        if play: self.engine.start()

    def play_pause(self):
        if self.engine.active:
            self.engine.pause_toggle()
        else:
            self.engine.start()

    def import_file(self, file: Path):
        self.import_messages, warning = load_conversation(Path(file)); self.import_path = Path(file)
        self.config.settings.last_import = str(self.import_path); self.config.save()
        self.restore_import_button.show()
        self.table.setRowCount(len(self.import_messages))
        for index, message in enumerate(self.import_messages):
            self.table.setItem(index, 0, QTableWidgetItem("用户" if message.role == "user" else "GPT"))
            self.table.setItem(index, 1, QTableWidgetItem(message.text.replace("\n", " ")[:100]))
        if self.import_messages: self.table.selectRow(0)
        self.import_note.setText(f"{self.import_path.name} · {len(self.import_messages)} 条消息。" + warning)
        self.reading_pages.setCurrentWidget(self.conversation_panel)
        self._show_panel(self.reading_tab)

    def restore_import(self):
        if not self.config.settings.last_import: raise ReaderError("还没有导入记录。")
        self.import_file(Path(self.config.settings.last_import))

    def _selected_message(self):
        row = self.table.currentRow()
        if 0 <= row < len(self.import_messages): self.message_preview.setPlainText(self.import_messages[row].text)

    def _prepare_import(self):
        if not self.import_messages: raise ReaderError("请先导入 TXT 或 Markdown 对话。")
        self.messages, self.both = self.import_messages, self.mode.currentIndex() == 1
        self.engine.load(self.messages, self.both)
        self.segment_start.setRange(1, max(1, len(self.engine.segments)))

    def play_import(self):
        self._prepare_import(); self.engine.start()

    def play_selected(self):
        row = self.table.currentRow()
        if row < 0: raise ReaderError("请先选择一条消息。")
        self._prepare_import(); self.engine.start(selected_message=row)

    def save_settings(self):
        voice_id = self.voice_input.text().strip()
        validate_voice_id(voice_id)
        self.engine.stop()
        settings = self.config.settings
        old_model_settings = (settings.key_cipher, settings.voice_id, settings.use_system_proxy)
        if self.key_input.text().strip(): self.config.set_key(self.key_input.text())
        settings.model = MODEL; settings.voice_id = voice_id
        if voice_id not in VOICE_PRESET_NAMES:
            settings.custom_voice_id = voice_id
        settings.cache_limit_mb = self.cache_limit.value(); settings.restore_progress = self.restore_check.isChecked()
        settings.close_to_tray = self.tray_check.isChecked(); settings.use_system_proxy = self.proxy_check.isChecked()
        settings.floating_player=self.floating_check.isChecked()
        settings.clear_cache_on_start_and_exit = self.cleanup_cache.isChecked()
        self.config.load_error = ""; self.config.save(); self.key_input.clear()
        self.library.limit_mb = settings.cache_limit_mb; self.library.prune(); self.api.set_proxy()
        if self.messages: self.engine.load(self.messages, self.both)
        self._update_voice(); self.refresh_cache()
        if old_model_settings != (settings.key_cipher, settings.voice_id, settings.use_system_proxy):
            self._cancel_model_check()
            self.model_probe.set_proxy()
            self._prepare_model_check()
        self.statusBar().showMessage("设置已保存。Key 通过当前 Windows 用户的 DPAPI 加密。", 10000)

    def set_speed_value(self,value):
        self.engine.set_speed(value/10)
        self.settings_save_timer.start(400)

    def set_volume_value(self,value):
        self.engine.set_volume(value); self.settings_save_timer.start(400)

    def set_gap_value(self,value):
        self.engine.set_sentence_gap(round(value*2)/2); self.settings_save_timer.start(400)

    def show_floating(self):
        if not self._shutdown_pending:
            self.floating.present()

    def show_settings(self):
        self._show_panel(self.settings_tab)

    def _show_panel(self, panel):
        self.tabs.setCurrentWidget(panel)
        player_visible = self.floating.isVisible() and not self.floating.isMinimized()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, player_visible)
        self.winId()
        self.windowHandle().setTransientParent(self.floating.windowHandle() if player_visible else None)
        self.showNormal()
        if player_visible:
            show_topmost(self)
        else:
            self.raise_()
        self.activateWindow()

    def open_from_launcher(self, *, check_on_launch=False):
        if self._shutdown_pending:
            return
        self.show_floating()
        if check_on_launch:
            self.check_model(guide_key=True)
        elif not self.model_check_timer.isActive():
            self._prepare_model_check(guide_key=True)

    def show_model_settings(self):
        self.show_settings()
        if self.model_key_needed:
            self.key_input.setFocus(Qt.FocusReason.OtherFocusReason)

    def _model_status(self, state, label, detail, *, key_needed=False):
        self.model_key_needed = key_needed
        self.connection.setText(f"{MODEL} · {label} · {detail}")
        self.floating.set_model_status(state, label, f"{MODEL} · {detail}")

    def _prepare_model_check(self, *, guide_key=False):
        try:
            self.config.get_key()
        except ReaderError as error:
            self._model_status("pending", "请添加 Key", str(error), key_needed=True)
            if guide_key:
                self.show_model_settings()
            return False
        if self.model_key_needed or not guide_key:
            self._model_status("pending", "模型待检测", "可在设置中手动检测，或直接开始朗读。")
        return True

    def check_model(self, *, guide_key=False):
        if self._shutdown_pending or self.model_check_timer.isActive() or not self._prepare_model_check(guide_key=guide_key):
            return
        self._model_status("pending", "正在检测模型", "核对官方免费价格并尝试合成一句测试文字。")
        self.model_check_timer.start(25000)
        self.model_probe.synthesize("你好。", self.config.settings.voice_id, self._model_check_passed, self._model_check_failed)

    def _model_check_passed(self, audio, _response):
        self.model_check_timer.stop()
        try:
            inspect_mp3(audio)
        except ReaderError:
            self._model_status("pending", "模型状态待确认", "Fish Audio 返回的测试音频无效。")
            return
        self._model_status("available", "模型可用", "官方价格为 $0，已成功生成测试音频。")

    def _model_check_failed(self, message):
        self.model_check_timer.stop()
        status = self.model_probe.failure_status
        if status in (401, 403):
            self._model_status("pending", "请检查 Key", message, key_needed=True)
        elif self.model_probe.failure_kind == "priced" or status == 402:
            self._model_status("unavailable", "免费模型不可用", message)
        else:
            self._model_status("pending", "模型状态待确认", message)

    def _cancel_model_check(self):
        self.model_check_timer.stop()
        self.model_probe.cancel()

    def _model_check_timed_out(self):
        self._cancel_model_check()
        self._model_status("pending", "模型状态待确认", "本次检测超时，可在设置中重新检测。")

    def test_voice(self):
        sample = self.config.home / "test-text.txt"
        text = sample.read_text(encoding="utf-8-sig").strip() if sample.is_file() else "你好呀！我是你的朗读助手，很高兴陪你一起学习。"
        self.messages, self.both = [Message("assistant", text)], False
        self.engine.load(self.messages); self.preview.setPlainText(text); self.engine.start(from_beginning=True)

    def clear_cache(self):
        self.engine.stop()
        QTimer.singleShot(250, lambda: self.safe(self._clear_cache_now))

    def _clear_cache_now(self):
        if self._shutdown_pending or self.closed: return
        removed = self.library.prune(clear=True); self.refresh_cache()
        self.engine.durations.clear(); self.engine._timeline_dirty=True; self.engine._emit()
        self.statusBar().showMessage(f"已删除 {removed} 段缓存；Key、原始试听文件和播放进度保留。", 10000)

    def refresh_cache(self):
        if self.closed: return
        data = self.library.stats()
        self.cache_label.setText(f"音频缓存：{data['bytes']/1048576:.2f} MB / {data['limit_mb']} MB · {data['count']} 段\n{data['directory']}")

    def _state(self, state):
        self.floating.update_state(state)
        if self.engine.active and not self._was_active and self.config.settings.floating_player:
            self.show_floating()
        self._was_active = self.engine.active
        if state["state"] != self.last_state:
            self.last_state = state["state"]; self.refresh_cache()

    def _error(self, message):
        self.statusBar().showMessage(message)
        self.floating.show_error(message)
        if self.tray and not self.isVisible() and (not self.floating.isVisible() or self.floating.isMinimized()):
            self.tray.showMessage(APP_NAME, message, QSystemTrayIcon.MessageIcon.Warning, 8000)

    def closes_to_tray(self):
        return self.tray is not None and self.config.settings.close_to_tray

    def _create_tray(self):
        self.tray = QSystemTrayIcon(self.windowIcon(), self); self.tray.setToolTip(f"{APP_NAME} · Ctrl+Alt+R")
        menu = QMenu()
        for text, callback in [("打开悬浮播放器", self.show_floating), ("设置", self.show_settings), ("朗读剪贴板", self.read_clipboard), ("暂停 / 继续", self.engine.pause_toggle), ("停止", self.engine.stop), ("退出程序", self.quit_app)]:
            action = QAction(text, menu); action.triggered.connect(lambda _checked=False, fn=callback: self.safe(fn)); menu.addAction(action)
        self.tray.setContextMenu(menu)
        self.tray_menu = menu
        self.tray.activated.connect(lambda reason: self.show_floating() if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        self.tray.show()

    def showEvent(self,event):
        super().showEvent(event); dark_titlebar(self)

    def quit_app(self):
        if self._shutdown_pending:
            return
        self._shutdown_pending = True
        self._cancel_model_check()
        self.engine.stop()
        self.engine.save_timer.stop(); self.cache_timer.stop()
        if self.settings_save_timer.isActive():
            self.settings_save_timer.stop(); self.safe(self.config.save)
        if self.native: self.native.close(); QApplication.instance().removeNativeEventFilter(self.native)
        if self.tray: self.tray.hide()
        self.floating.hide()
        self.hide()
        if self.config.settings.clear_cache_on_start_and_exit:
            QTimer.singleShot(250,self._finish_close)
        else:
            self._finish_close()

    def _finish_close(self):
        if self.closed: return
        if self.config.settings.clear_cache_on_start_and_exit: self.library.prune(clear=True)
        self.library.close(); self.closed=True; self.floating.deleteLater()
        QApplication.instance().quit()
