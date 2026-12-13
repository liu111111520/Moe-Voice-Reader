from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import sys

from PySide6.QtCore import QSignalBlocker, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import APP_NAME, VERSION
from .audio import inspect_mp3
from .config import (
    ConfigStore,
    DEFAULT_HOME,
    MODEL,
    ReaderError,
    VOICE_PRESETS,
    VOICE_PRESET_NAMES,
    key_storage_label,
    validate_voice_id,
)
from .dubbing import DubbingController
from .floating import FloatingPlayer
from .network import FishClient
from .player import PlaybackEngine
from .storage import Library
from .text import Message, build_segments, load_conversation, validate_text
from .theme import apply_dark_palette, dark_titlebar
from .win32 import NativeControls, show_topmost

STYLE = """
QWidget{background:#1b1d25;color:#e0ddea;font-family:'Microsoft YaHei UI','PingFang SC','Hiragino Sans GB','Noto Sans CJK SC','WenQuanYi Micro Hei',sans-serif;font-size:13px}
QMainWindow,QWidget#root{background:#15171e}
QLabel{background:transparent}
QLabel#hint{color:#aaa7bb;font-size:11px}
QLabel#cardTitle{color:#f0e9f8;font-size:14px;font-weight:650}
QLabel#explainBox{background:#262938;border:1px solid #3f4359;border-radius:8px;padding:9px 11px;color:#d6d0e4;font-size:12px}
QFrame#card{background:#20232e;border:1px solid #353848;border-radius:10px}
QWidget#stickyBar{background:#1a1c25;border-top:1px solid #363947}
QPushButton{background:#292c38;border:1px solid #454252;color:#d4c3e6;border-radius:8px;padding:8px 14px;font-weight:550}
QPushButton:hover{background:#373143}
QPushButton:disabled{color:#777686;background:#22242d}
QPushButton#primary{background:#76538b;color:#f3edf7;border-color:#9872ad;font-weight:650}
QPushButton#primary:hover{background:#89639e}
QPushButton#linkToggle{background:transparent;border:none;color:#c3a6e5;text-align:left;padding:4px 2px;font-weight:600}
QPushButton#linkToggle:hover{color:#e2cff7}
QWidget#sentenceView{font-size:17px;font-weight:550}
QPushButton[transport="true"]{padding:0;background:#292633;border:1px solid #48404f;border-radius:11px}
QPushButton[transport="true"]:hover{background:#3c3248;border-color:#766186}
QPushButton[transport="true"]:pressed{background:#32283d}
QPushButton[transportPrimary="true"]{background:#76538b;border:1px solid #a581b9;border-radius:23px}
QPushButton[transportPrimary="true"]:hover{background:#8a64a1;border-color:#c4a1d4}
QPushButton[transportPrimary="true"]:pressed{background:#664777}
QPushButton[transport="true"]:focus{border:2px solid #cbb0e6}
QPushButton[transport="true"]:disabled{background:#26242e;border-color:#393541}
QTabWidget::pane{background:#1b1d25;border:1px solid #363947;border-radius:10px}
QTabBar::tab{padding:10px 22px;border:none;color:#aaa7bb;font-weight:550}
QTabBar::tab:selected{color:#d3b7ef;border-bottom:3px solid #ac83c8}
QPlainTextEdit,QLineEdit,QSpinBox,QDoubleSpinBox,QComboBox{background:#171920;color:#e0ddea;border:1px solid #3a3d4b;border-radius:7px;padding:7px;selection-background-color:#654d79;selection-color:#f3edf7}
QLineEdit,QSpinBox,QDoubleSpinBox,QComboBox{min-height:22px}
QScrollArea{border:none;background:transparent}
QSlider::groove:horizontal{height:5px;background:#3a3d4b;border-radius:2px}
QSlider::sub-page:horizontal{background:#ab84c4;border-radius:2px}
QSlider::handle:horizontal{background:#c7a6e0;border:none;width:13px;margin:-4px 0;border-radius:6px}
QProgressBar{border:none;background:#363947;border-radius:4px;max-height:8px;text-align:center;color:transparent}
QProgressBar::chunk{background:#b18bcd;border-radius:4px}
QCheckBox{spacing:7px;color:#c7bfd2}
QStatusBar{background:#191b23;color:#b4a8c3}
QToolTip{background:#292c38;color:#e0ddea;border:1px solid #5a4d67;padding:5px}
QMenu{background:#22252f;border:1px solid #454252}
QMenu::item:selected{background:#544260}
QSizeGrip{background:transparent}
"""


def app_icon():
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#9565a1"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(2, 2, 60, 60, 17, 17)
    painter.setPen(QColor("#ffffff"))
    icon_font = QFont("Segoe UI" if os.name == "nt" else "")
    icon_font.setPointSize(31)
    painter.setFont(icon_font)
    painter.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, "♫")
    painter.end()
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
        self.dub_api = api or FishClient(config, self)
        self.engine = PlaybackEngine(config, self.library, self.api, self)
        self.dub_controller = DubbingController(self.library, self.dub_api, self)
        self.clipboard_reader = clipboard_reader or (lambda: QApplication.clipboard().text())
        self.messages = []
        self.both = False
        self.last_dub_result = None
        self.last_dub_dir = config.home / "exports"
        self.closed = False
        self._shutdown_pending = False
        self._was_active = False
        self.last_state = ""
        self.tray = None
        self.native = None
        self.setWindowTitle(f"{APP_NAME} {VERSION} · 设置与配音")
        self.setWindowIcon(app_icon())
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.resize(840, 810)
        self.setMinimumSize(680, 520)
        self.setStyleSheet(STYLE)
        self._build()
        self.settings_save_timer = QTimer(self)
        self.settings_save_timer.setSingleShot(True)
        self.settings_save_timer.timeout.connect(lambda: self.safe(self.config.save))
        self.floating = FloatingPlayer(self)
        self.model_check_timer = QTimer(self)
        self.model_check_timer.setSingleShot(True)
        self.model_check_timer.timeout.connect(self._model_check_timed_out)
        self.model_probe.notice.connect(self._on_model_probe_notice)
        self._model_status("pending", "模型待检测", "启动时自动核对，也可以在设置中重新检测。")
        self.engine.changed.connect(self._state)
        self.engine.error.connect(self._error)
        self.engine.synthesis_succeeded.connect(self._on_playback_synthesis_succeeded)
        self.engine.synthesis_failed.connect(self._on_playback_synthesis_failed)
        self.dub_controller.progress.connect(self._on_dub_progress)
        self.dub_controller.finished.connect(self._on_dub_finished)
        self.dub_controller.failed.connect(self._on_dub_failed)
        self.dub_controller.cancelled.connect(self._on_dub_cancelled)
        if tray and QSystemTrayIcon.isSystemTrayAvailable():
            self._create_tray()
        self.native = NativeControls(
            self.floating,
            lambda: self.safe(self.read_clipboard),
            lambda: self.safe(self.engine.pause_toggle),
            lambda: self.safe(self.engine.stop),
            show=self.open_from_launcher,
            register_hotkeys=register_hotkeys,
        )
        if os.name == "nt":
            QApplication.instance().installNativeEventFilter(self.native)
        if os.name != "nt":
            if sys.platform == "darwin":
                self.hotkey_status.setText("窗口内快捷键：⌘+⌥+R 朗读剪贴板 · 空格 暂停/继续 · Esc 停止（可通过菜单栏图标随时唤起）")
            else:
                self.hotkey_status.setText("窗口内快捷键：Ctrl+Alt+R 朗读剪贴板 · 空格 暂停/继续 · Esc 停止（可通过系统托盘随时唤起）")
        elif register_hotkeys:
            self.hotkey_status.setText("Ctrl+Alt+R 朗读 · Ctrl+Alt+P 暂停/继续 · Ctrl+Alt+S 停止")
            if self.native.fallback:
                self.hotkey_status.setText(self.hotkey_status.text() + "　|　占用兼容：" + "、".join(self.native.fallback))
            if self.native.unavailable:
                self.hotkey_status.setText("快捷键无法启用：" + "、".join(self.native.unavailable) + "；请用界面按钮。")
                self.statusBar().showMessage(self.hotkey_status.text())
        self.cache_timer = QTimer(self)
        self.cache_timer.setInterval(5000)
        self.cache_timer.timeout.connect(self.refresh_cache)
        self.cache_timer.start()
        self.refresh_cache()
        self._update_voice()
        self._refresh_key_status()
        self._sync_dub_voices()
        self._update_dirty_state()
        self.engine._emit()
        if config.load_error:
            self._error(config.load_error)

    def button(self, text, callback, primary=False):
        widget = QPushButton(text)
        if primary:
            widget.setObjectName("primary")
        widget.clicked.connect(lambda _checked=False: self.safe(callback))
        return widget

    def safe(self, callback):
        try:
            callback()
        except (ReaderError, OSError, ValueError) as error:
            self._error(str(error))

    def _build(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 12, 16, 8)
        self.tabs = QTabWidget()
        self.settings_tab = self._settings_tab()
        self.dubbing_tab = self._dubbing_tab()
        self.tabs.addTab(self.settings_tab, "基本设置")
        self.tabs.addTab(self.dubbing_tab, "开发者配音")
        layout.addWidget(self.tabs)

    def _make_card(self):
        card = QFrame()
        card.setObjectName("card")
        box = QVBoxLayout(card)
        box.setContentsMargins(12, 9, 12, 9)
        box.setSpacing(7)
        return card, box

    def _settings_tab(self):
        outer = QWidget()
        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        self.settings_error = QLabel()
        self.settings_error.setTextFormat(Qt.TextFormat.PlainText)
        self.settings_error.setWordWrap(True)
        self.settings_error.setStyleSheet(
            "background:#2e1d27;color:#f4b8cb;border:1px solid #6b384b;border-radius:8px;padding:8px 11px;"
        )
        self.settings_error.hide()
        layout.addWidget(self.settings_error)

        # 顶部状态卡
        status_card, status_box = self._make_card()
        row = QHBoxLayout()
        self.voice_label = QLabel()
        self.voice_label.setObjectName("cardTitle")
        row.addWidget(self.voice_label)
        row.addStretch()
        self.recheck_button = self.button("重新检测模型", self.check_model)
        row.addWidget(self.recheck_button)
        status_box.addLayout(row)
        self.connection = QLabel("连接尚未检查")
        self.connection.setObjectName("hint")
        self.connection.setTextFormat(Qt.TextFormat.PlainText)
        self.connection.setWordWrap(True)
        status_box.addWidget(self.connection)
        layout.addWidget(status_card)

        # 卡片 1：Fish Audio 免费 API Key 说明与 2 步引导
        key_card, key_box = self._make_card()
        key_title = QLabel("Fish Audio 免费通行证（API Key）")
        key_title.setObjectName("cardTitle")
        key_box.addWidget(key_title)
        explain = QLabel(
            "<div style='line-height:1.5'>"
            "<b style='color:#70d7a2'>完全免费 · 不需要在 Fish Audio 充值一分钱！</b><br>"
            "本软件纯本地运行、无中转服务器也不收取任何费用；语音由 Fish Audio 官方免费大模型 "
            "<code>s3-pro-free</code> 直接生成，官网仅用个人免费 Key 做防滥用登记（全程零充值、零绑卡，"
            f"Key 仅通过{key_storage_label()}保存在你本机）。<br>"
            "<span style='color:#c9c2dc'>官方价格表原文：</span>"
            "<code>s3-pro-free | $0.00 / M UTF-8 bytes</code>"
            "（<i>\"Try S3 Pro for free: send model: s3-pro-free. It is the same model at $0\"</i>）"
            " · <a style='color:#c3a6e5' href='https://docs.fish.audio/developer-guide/models-pricing/pricing-and-rate-limits'>查看官方 $0 免费公告 ↗</a><br>"
            "<span style='color:#b8b2cc'>程序每次合成前都会核对官方 $0 价格表，绝不切换到付费模型；因官网需本人验证无法后台代注册，按下方两步 30 秒即可完成：</span>"
            "</div>"
        )
        explain.setObjectName("explainBox")
        explain.setTextFormat(Qt.TextFormat.RichText)
        explain.setOpenExternalLinks(True)
        explain.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextBrowserInteraction
            | Qt.TextInteractionFlag.LinksAccessibleByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByKeyboard
        )
        explain.setWordWrap(True)
        key_box.addWidget(explain)

        key_form = QFormLayout()
        key_form.setVerticalSpacing(8)
        self.key_input = QLineEdit()
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_input.setPlaceholderText("粘贴你的 Fish Audio API Key（已保存时留空可保持不变）")
        self.key_input.textChanged.connect(self._update_dirty_state)
        self.key_input.returnPressed.connect(lambda: self.safe(self.save_settings))
        key_row = QHBoxLayout()
        key_row.addWidget(self.key_input, 1)
        self.key_toggle_button = self.button("显示", self._toggle_key_visibility)
        self.clear_key_button = self.button("清除 Key", self.clear_saved_key)
        key_row.addWidget(self.key_toggle_button)
        key_row.addWidget(self.clear_key_button)
        key_form.addRow("API Key", key_row)

        self.key_status = QLabel()
        self.key_status.setObjectName("hint")
        key_form.addRow("", self.key_status)

        guide_row = QHBoxLayout()
        self.open_key_page_button = self.button(
            "① 打开 Fish Audio 获取免费 Key",
            lambda: QDesktopServices.openUrl(QUrl("https://fish.audio/app/api-keys")),
        )
        self.paste_key_button = self.button("② 从剪贴板一键粘贴并保存", self.paste_and_save_key, True)
        guide_row.addWidget(self.open_key_page_button)
        guide_row.addWidget(self.paste_key_button)
        guide_row.addStretch()
        key_form.addRow("快速引导", guide_row)

        key_step_hint = QLabel("在官网登录后点「Create API Key」复制，回到这里点第 ② 步即可自动保存并校验模型。")
        key_step_hint.setObjectName("hint")
        key_step_hint.setWordWrap(True)
        key_form.addRow("", key_step_hint)
        key_box.addLayout(key_form)
        layout.addWidget(key_card)

        # 卡片 2：音色选择
        voice_card, voice_box = self._make_card()
        voice_title = QLabel("朗读音色")
        voice_title.setObjectName("cardTitle")
        voice_box.addWidget(voice_title)
        voice_form = QFormLayout()
        voice_form.setVerticalSpacing(8)

        saved_voice = self.config.settings.voice_id
        self._custom_voice_draft = self.config.settings.custom_voice_id
        self.voice_preset = QComboBox()
        for name, voice_id in VOICE_PRESETS:
            self.voice_preset.addItem(name, voice_id)
        self.voice_preset.addItem("自定义音色", "")

        self.voice_market_button = QPushButton("音色市场")
        market = QMenu(self.voice_market_button)
        market.addAction("浏览 Fish Audio 音色库", lambda: QDesktopServices.openUrl(QUrl("https://fish.audio/app/voice-library/")))
        for name, voice_id in VOICE_PRESETS:
            market.addAction(
                f"查看「{name}」",
                lambda checked=False, value=voice_id: QDesktopServices.openUrl(QUrl(f"https://fish.audio/m/{value}/")),
            )
        self.voice_market_button.setMenu(market)

        preset_row = QHBoxLayout()
        preset_row.addWidget(self.voice_preset, 1)
        preset_row.addWidget(self.voice_market_button)
        voice_form.addRow("选择音色", preset_row)

        self.voice_input = QLineEdit(saved_voice)
        self.voice_input.setPlaceholderText("粘贴 32 位 Fish Audio 音色 reference_id")
        self.voice_input.returnPressed.connect(lambda: self.safe(self.save_settings))
        voice_form.addRow("音色 ID", self.voice_input)

        self._sync_voice_preset(saved_voice)
        self.voice_preset.currentIndexChanged.connect(self._choose_voice_preset)
        self.voice_input.textChanged.connect(self._sync_voice_preset)
        self.voice_input.textChanged.connect(self._update_dirty_state)

        voice_hint = QLabel("切换预设或填入自定义音色 ID 后，点击下方常驻「保存设置」即可生效。会自动记住上次的自定义音色。")
        voice_hint.setObjectName("hint")
        voice_hint.setWordWrap(True)
        voice_form.addRow("", voice_hint)
        voice_box.addLayout(voice_form)
        layout.addWidget(voice_card)

        # 折叠高级选项（断点续播、置顶悬浮窗、启停清缓存等均作为默认常开能力隐藏）
        self.advanced_toggle = QPushButton("▸ 高级选项（代理、托盘与缓存管理，通常无需修改）")
        self.advanced_toggle.setObjectName("linkToggle")
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setChecked(False)
        self.advanced_toggle.toggled.connect(self._toggle_advanced)
        layout.addWidget(self.advanced_toggle)

        self.advanced_panel, adv_box = self._make_card()
        self.advanced_panel.setVisible(False)
        adv_form = QFormLayout()
        adv_form.setVerticalSpacing(8)
        self.tray_check = QCheckBox("关闭播放器时收起到系统托盘")
        self.tray_check.setChecked(self.config.settings.close_to_tray)
        self.tray_check.toggled.connect(self._update_dirty_state)
        adv_form.addRow("后台运行", self.tray_check)
        self.proxy_check = QCheckBox("使用系统代理设置，不修改系统网络配置")
        self.proxy_check.setChecked(self.config.settings.use_system_proxy)
        self.proxy_check.toggled.connect(self._update_dirty_state)
        adv_form.addRow("网络代理", self.proxy_check)
        adv_box.addLayout(adv_form)

        defaults_note = QLabel("已默认启用：自动置顶悬浮播放器 · 断点续播 · 启动与彻底退出时自动清空临时缓存。")
        defaults_note.setObjectName("hint")
        defaults_note.setWordWrap(True)
        adv_box.addWidget(defaults_note)

        self.cache_label = QLabel()
        self.cache_label.setObjectName("hint")
        self.cache_label.setWordWrap(True)
        adv_box.addWidget(self.cache_label)

        cache_row = QHBoxLayout()
        cache_row.addWidget(self.button("清空音频缓存", self.clear_cache))
        cache_row.addWidget(
            self.button("打开缓存目录", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.library.directory))))
        )
        cache_row.addStretch()
        adv_box.addLayout(cache_row)

        self.hotkey_status = QLabel("全局快捷键未启用")
        self.hotkey_status.setObjectName("hint")
        self.hotkey_status.setWordWrap(True)
        adv_box.addWidget(self.hotkey_status)
        layout.addWidget(self.advanced_panel)
        layout.addStretch()

        self.settings_scroll = QScrollArea()
        self.settings_scroll.setWidgetResizable(True)
        self.settings_scroll.setWidget(content)
        outer_layout.addWidget(self.settings_scroll, 1)

        # 底部常驻保存栏（永远固定在可视区底部）
        sticky = QWidget()
        sticky.setObjectName("stickyBar")
        bar = QHBoxLayout(sticky)
        bar.setContentsMargins(14, 10, 14, 10)
        bar.setSpacing(10)
        self.dirty_badge = QLabel()
        self.dirty_badge.setWordWrap(True)
        bar.addWidget(self.dirty_badge, 1)
        self.test_voice_button = self.button("试听已保存音色", self.test_voice)
        self.save_button = self.button("保存设置", self.save_settings, True)
        bar.addWidget(self.test_voice_button)
        bar.addWidget(self.save_button)
        outer_layout.addWidget(sticky)
        return outer

    def _dubbing_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        banner = QLabel(
            "开发者配音模式 · 输入台词或导入脚本，一键合成整段 MP3 配音并同步生成 SRT 字幕；"
            "支持通过下方命令行让任意 AI 视频生成工具直接调用。"
        )
        banner.setObjectName("explainBox")
        banner.setWordWrap(True)
        layout.addWidget(banner)

        tool_row = QHBoxLayout()
        self.dub_import_button = self.button("导入台词 (.txt/.md)", self.import_dubbing_script)
        self.dub_from_clipboard_button = self.button("从剪贴板填入", self.fill_dubbing_from_clipboard)
        self.dub_clear_button = self.button("清空", lambda: self.dub_text.clear())
        tool_row.addWidget(self.dub_import_button)
        tool_row.addWidget(self.dub_from_clipboard_button)
        tool_row.addWidget(self.dub_clear_button)
        tool_row.addStretch()
        self.dub_stats = QLabel("0 字 · 0 段")
        self.dub_stats.setObjectName("hint")
        tool_row.addWidget(self.dub_stats)
        layout.addLayout(tool_row)

        self.dub_text = QPlainTextEdit()
        self.dub_text.setPlaceholderText("在此输入或粘贴视频配音台词，每句话会自动按停顿无缝拼接为完整 MP3 音频并生成 SRT 时间轴字幕…")
        self.dub_text.textChanged.connect(self._update_dub_stats)
        layout.addWidget(self.dub_text, 1)

        opts = QHBoxLayout()
        opts.addWidget(QLabel("配音音色"))
        self.dub_voice_combo = QComboBox()
        opts.addWidget(self.dub_voice_combo, 1)
        opts.addWidget(QLabel("段间停顿"))
        self.dub_gap = QDoubleSpinBox()
        self.dub_gap.setDecimals(1)
        self.dub_gap.setRange(0.0, 10.0)
        self.dub_gap.setSingleStep(0.5)
        self.dub_gap.setSuffix(" 秒")
        self.dub_gap.setValue(0.5)
        opts.addWidget(self.dub_gap)
        self.dub_export_srt = QCheckBox("同步导出 SRT 字幕")
        self.dub_export_srt.setChecked(True)
        opts.addWidget(self.dub_export_srt)
        layout.addLayout(opts)

        self.dub_progress = QProgressBar()
        self.dub_progress.setRange(0, 100)
        self.dub_progress.setValue(0)
        self.dub_progress.hide()
        layout.addWidget(self.dub_progress)

        self.dub_status = QLabel("就绪：复用本地缓存与免费模型 s3-pro-free。")
        self.dub_status.setObjectName("hint")
        self.dub_status.setTextFormat(Qt.TextFormat.PlainText)
        self.dub_status.setWordWrap(True)
        layout.addWidget(self.dub_status)

        actions = QHBoxLayout()
        self.dub_export_button = self.button("生成并导出 MP3", lambda: self.export_dubbing(), True)
        self.dub_cancel_button = self.button("取消导出", self.dub_controller.cancel)
        self.dub_cancel_button.setVisible(False)
        self.dub_preview_button = self.button("在播放器试听", self.preview_dubbing)
        self.dub_preview_button.setEnabled(False)
        self.dub_open_dir_button = self.button("打开导出目录", self.open_dubbing_dir)
        actions.addWidget(self.dub_export_button)
        actions.addWidget(self.dub_cancel_button)
        actions.addWidget(self.dub_preview_button)
        actions.addWidget(self.dub_open_dir_button)
        actions.addStretch()
        layout.addLayout(actions)

        cli_card, cli_box = self._make_card()
        cli_title = QLabel("AI 视频脚本自动化调用命令（无头模式，直接产出 MP3 + SRT）")
        cli_title.setObjectName("hint")
        cli_box.addWidget(cli_title)
        cli_row = QHBoxLayout()
        self.dub_cli_preview = QLineEdit()
        self.dub_cli_preview.setReadOnly(True)
        default_cli_bin = "FishVoiceReader.exe" if os.name == "nt" else "python3 desktop_main.py"
        exe_cmd = f'"{Path(sys.executable).resolve()}"' if getattr(sys, "frozen", False) else default_cli_bin
        home_arg = "" if self.config.home == DEFAULT_HOME.resolve() else f' --home "{self.config.home}"'
        prefix = "& " if os.name == "nt" and getattr(sys, "frozen", False) else ""
        self.dub_cli_preview.setText(
            f'{prefix}{exe_cmd}{home_arg} --dub-input script.txt --dub-output voiceover.mp3 --dub-gap 0.5'
        )
        self.dub_copy_cli_button = self.button("复制命令", self._copy_dub_cli)
        cli_row.addWidget(self.dub_cli_preview, 1)
        cli_row.addWidget(self.dub_copy_cli_button)
        cli_box.addLayout(cli_row)
        layout.addWidget(cli_card)
        return tab

    def _toggle_advanced(self, checked: bool):
        self.advanced_panel.setVisible(checked)
        self.advanced_toggle.setText(
            ("▾ " if checked else "▸ ") + "高级选项（代理、托盘与缓存管理，通常无需修改）"
        )
        if checked:
            QTimer.singleShot(0, lambda: self.settings_scroll.ensureWidgetVisible(self.advanced_panel))

    def _toggle_key_visibility(self):
        hidden = self.key_input.echoMode() == QLineEdit.EchoMode.Password
        self.key_input.setEchoMode(QLineEdit.EchoMode.Normal if hidden else QLineEdit.EchoMode.Password)
        self.key_toggle_button.setText("隐藏" if hidden else "显示")

    def _refresh_key_status(self):
        has_key = bool(self.config.settings.key_cipher)
        self.clear_key_button.setEnabled(has_key)
        if has_key:
            self.key_status.setText(f"✓ 状态：已保存本地 Key（{key_storage_label()}），留空保存将继续沿用")
            self.key_status.setStyleSheet("color:#70d7a2;font-size:11px")
        else:
            self.key_status.setText("○ 状态：尚未保存 API Key（按下方两步获取并粘贴即可）")
            self.key_status.setStyleSheet("color:#e5b567;font-size:11px")

    def _update_dirty_state(self):
        s = self.config.settings
        dirty = (
            bool(self.key_input.text().strip())
            or self.voice_input.text().strip() != s.voice_id
            or self.tray_check.isChecked() != s.close_to_tray
            or self.proxy_check.isChecked() != s.use_system_proxy
        )
        if dirty:
            self.dirty_badge.setText("● 有未保存的更改，请点击右侧「保存设置」使其生效")
            self.dirty_badge.setStyleSheet("color:#f0c36d;font-size:12px;font-weight:600")
        else:
            self.dirty_badge.setText("✓ 当前设置已保存并生效")
            self.dirty_badge.setStyleSheet("color:#8ecfa9;font-size:12px")

    def paste_and_save_key(self):
        raw = self.clipboard_reader() or ""
        cleaned = raw.strip()
        if cleaned.upper().startswith("FISH_API_KEY="):
            cleaned = cleaned.split("=", 1)[1].strip()
        cleaned = cleaned.strip("\"'")
        if not cleaned or not cleaned.isascii() or any(ch.isspace() for ch in cleaned):
            raise ReaderError("剪贴板里没有有效的 Fish Audio API Key，请先在官网复制 Key。")
        if cleaned.startswith("http://") or cleaned.startswith("https://"):
            raise ReaderError("剪贴板里看起来是网址而不是 API Key，请先复制 Key 字符串。")
        self.key_input.setText(cleaned)
        self.save_settings()

    def clear_saved_key(self):
        self.engine.stop()
        self._cancel_model_check()
        self.config.clear_key()
        self.config.load_error = ""
        self.config.save()
        self.key_input.clear()
        self.settings_error.hide()
        self._refresh_key_status()
        self._update_dirty_state()
        self._prepare_model_check(guide_key=False)
        self.statusBar().showMessage("已清除本地保存的 API Key。", 8000)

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

    def _sync_dub_voices(self):
        current_data = self.dub_voice_combo.currentData() if self.dub_voice_combo.count() else None
        with QSignalBlocker(self.dub_voice_combo):
            self.dub_voice_combo.clear()
            for name, vid in VOICE_PRESETS:
                self.dub_voice_combo.addItem(name, vid)
            custom = self.config.settings.custom_voice_id
            active = self.config.settings.voice_id
            if active not in VOICE_PRESET_NAMES:
                self.dub_voice_combo.addItem(f"当前自定义 ({active[:8]}…)", active)
            elif custom and custom not in VOICE_PRESET_NAMES:
                self.dub_voice_combo.addItem(f"已保存自定义 ({custom[:8]}…)", custom)
            target = current_data if current_data and self.dub_voice_combo.findData(current_data) >= 0 else active
            idx = self.dub_voice_combo.findData(target)
            if idx >= 0:
                self.dub_voice_combo.setCurrentIndex(idx)

    def _update_dub_stats(self):
        raw = self.dub_text.toPlainText()
        if not raw.strip():
            self.dub_stats.setText("0 字 · 0 段")
            return
        try:
            segs = build_segments([Message("assistant", raw)], both=False)
            self.dub_stats.setText(f"{len(raw.strip())} 字 · {len(segs)} 段")
        except ReaderError:
            self.dub_stats.setText(f"{len(raw.strip())} 字")

    def import_dubbing_script(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择配音台词文件",
            str(self.config.home),
            "文本或 Markdown (*.txt *.md *.markdown)",
        )
        if not file_path:
            return
        messages, _warning = load_conversation(Path(file_path))
        joined = "\n\n".join(m.text for m in messages if m.role == "assistant") or "\n\n".join(m.text for m in messages)
        self.dub_text.setPlainText(joined)
        self.dub_status.setText(f"已导入台词文件：{Path(file_path).name}")

    def fill_dubbing_from_clipboard(self):
        text = self.clipboard_reader() or ""
        validate_text(text)
        self.dub_text.setPlainText(text)
        self.dub_status.setText("已从剪贴板填入台词。")

    def export_dubbing(self, output_path: Path | None = None):
        if self.dub_controller.running:
            raise ReaderError("正在导出配音，请稍候。")
        text = self.dub_text.toPlainText()
        validate_text(text)
        self.config.get_key()
        voice_id = self.dub_voice_combo.currentData() or self.config.settings.voice_id
        validate_voice_id(voice_id)
        if output_path is None:
            self.last_dub_dir.mkdir(parents=True, exist_ok=True)
            default_name = f"dub-{datetime.now().strftime('%Y%m%d-%H%M%S')}.mp3"
            chosen, _ = QFileDialog.getSaveFileName(
                self,
                "导出配音 MP3",
                str(self.last_dub_dir / default_name),
                "MP3 音频 (*.mp3)",
            )
            if not chosen:
                return
            output_path = Path(chosen)
        self.last_dub_dir = Path(output_path).resolve().parent
        self.dub_export_button.setEnabled(False)
        self.dub_cancel_button.setVisible(True)
        self.dub_preview_button.setEnabled(False)
        self.dub_progress.setValue(0)
        self.dub_progress.show()
        self.settings_error.hide()
        self.dub_controller.start(
            text,
            voice_id,
            Path(output_path),
            gap_seconds=self.dub_gap.value(),
            export_srt=self.dub_export_srt.isChecked(),
        )

    def _on_dub_progress(self, current: int, total: int, message: str):
        self.dub_progress.setValue(round(current / max(1, total) * 100))
        self.dub_status.setText(message)

    def _on_dub_finished(self, result: dict):
        self.last_dub_result = result
        self.dub_export_button.setEnabled(True)
        self.dub_cancel_button.setVisible(False)
        self.dub_preview_button.setEnabled(True)
        self.dub_progress.setValue(100)
        seconds = result["duration_ms"] / 1000
        srt_note = f" + {Path(result['output_srt']).name}" if result.get("output_srt") else ""
        self.dub_status.setText(
            f"导出成功：{Path(result['output_mp3']).name}{srt_note} · 共 {result['segments']} 段 · {seconds:.1f} 秒"
            f"（缓存命中 {result['cached_hits']} 段）"
        )
        self.statusBar().showMessage(f"配音已导出到 {result['output_mp3']}", 10000)
        if result.get("synthesized", 0) > 0:
            self._on_playback_synthesis_succeeded()

    def _on_dub_failed(self, message: str):
        self.dub_export_button.setEnabled(True)
        self.dub_cancel_button.setVisible(False)
        self.dub_status.setText(f"导出失败：{message}")
        self._error(message)

    def _on_dub_cancelled(self):
        self.dub_export_button.setEnabled(True)
        self.dub_cancel_button.setVisible(False)
        self.dub_progress.hide()
        self.dub_status.setText("已取消本次配音导出。")

    def preview_dubbing(self):
        if not self.last_dub_result:
            raise ReaderError("请先生成并导出一段配音。")
        out_file = Path(self.last_dub_result["output_mp3"])
        inspect_mp3(out_file.read_bytes())
        timeline = self.last_dub_result.get("timeline") or []
        voice_id = self.last_dub_result.get("voice_id") or self.config.settings.voice_id
        msgs = [Message("assistant", item["text"]) for item in timeline if item.get("text")]
        if not msgs:
            text = self.dub_text.toPlainText().strip()
            if text:
                msgs = [Message("assistant", text)]
        if msgs:
            self.messages = msgs
            self.both = False
            self.engine.load(self.messages, voice_id=voice_id)
            self.engine.start(from_beginning=True)

    def open_dubbing_dir(self):
        target = Path(self.last_dub_result["output_mp3"]).parent if self.last_dub_result else self.last_dub_dir
        target.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def _copy_dub_cli(self):
        QApplication.clipboard().setText(self.dub_cli_preview.text())
        self.statusBar().showMessage("已复制 AI 视频自动化配音命令到剪贴板。", 6000)

    def read_clipboard(self, play=True):
        text = self.clipboard_reader()
        validate_text(text)
        self.messages = [Message("assistant", text)]
        self.both = False
        self.engine.load(self.messages)
        if play:
            self.engine.start()

    def play_pause(self):
        if self.engine.active:
            self.engine.pause_toggle()
        else:
            self.engine.start()

    def save_settings(self):
        voice_id = self.voice_input.text().strip()
        validate_voice_id(voice_id)
        self.engine.stop()
        settings = self.config.settings
        old_model_settings = (settings.key_cipher, settings.voice_id, settings.use_system_proxy)
        if self.key_input.text().strip():
            self.config.set_key(self.key_input.text())
        settings.model = MODEL
        settings.voice_id = voice_id
        if voice_id not in VOICE_PRESET_NAMES:
            settings.custom_voice_id = voice_id
        settings.close_to_tray = self.tray_check.isChecked()
        settings.use_system_proxy = self.proxy_check.isChecked()
        self.config.load_error = ""
        self.config.save()
        self.key_input.clear()
        self.settings_error.hide()
        self.library.limit_mb = settings.cache_limit_mb
        self.library.prune()
        self.api.set_proxy()
        self.dub_api.set_proxy()
        if self.messages:
            self.engine.load(self.messages, self.both)
        self._update_voice()
        self._refresh_key_status()
        self._sync_dub_voices()
        self._update_dirty_state()
        self.refresh_cache()
        if old_model_settings != (settings.key_cipher, settings.voice_id, settings.use_system_proxy):
            self._cancel_model_check()
            self.model_probe.set_proxy()
            self.check_model(guide_key=False)
        self.statusBar().showMessage(f"设置已保存并生效。Key 已通过{key_storage_label()}保存。", 10000)

    def set_speed_value(self, value):
        self.engine.set_speed(value / 10)
        self.settings_save_timer.start(400)

    def set_volume_value(self, value):
        self.engine.set_volume(value)
        self.settings_save_timer.start(400)

    def set_gap_value(self, value):
        self.engine.set_sentence_gap(round(value * 2) / 2)
        self.settings_save_timer.start(400)

    def show_floating(self):
        if not self._shutdown_pending:
            self.floating.present()

    def show_settings(self):
        self._show_panel(self.settings_tab)

    def show_dubbing(self):
        self._show_panel(self.dubbing_tab)

    def _show_panel(self, panel):
        self.tabs.setCurrentWidget(panel)
        player_visible = self.floating.isVisible() and not self.floating.isMinimized()
        currently_topmost = bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        if currently_topmost != player_visible:
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, player_visible)
            self.winId()
        if self.windowHandle():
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
        colors = {"available": "#70d7a2", "unavailable": "#f18f9d", "pending": "#b9b4cb"}
        self.connection.setText(f"{MODEL} · {label} · {detail}")
        self.connection.setStyleSheet(f"color:{colors.get(state, '#b9b4cb')};font-size:11px")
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

    def _set_checking_ui(self, checking: bool):
        self.recheck_button.setEnabled(not checking)
        self.recheck_button.setText("正在检测…" if checking else "重新检测模型")

    def _on_model_probe_notice(self, message: str):
        if self.model_check_timer.isActive():
            self._model_status("pending", "正在检测模型", message)

    def _on_playback_synthesis_succeeded(self):
        if self.model_check_timer.isActive():
            self._cancel_model_check()
        self._model_status("available", "模型可用", "官方价格为 $0，本次已成功生成音频。")

    def _on_playback_synthesis_failed(self, message: str, kind: str, status):
        if self.model_check_timer.isActive():
            self._cancel_model_check()
        self._apply_model_failure(message, kind, status)

    def _apply_model_failure(self, message: str, kind: str, status):
        if status in (401, 403):
            self._model_status("pending", "请检查 Key", message, key_needed=True)
        elif kind == "priced" or status == 402:
            self._model_status("unavailable", "免费模型不可用", message)
        else:
            self._model_status("pending", "模型状态待确认", message)

    def check_model(self, *, guide_key=False):
        if self._shutdown_pending or self.model_check_timer.isActive() or not self._prepare_model_check(guide_key=guide_key):
            return
        self._set_checking_ui(True)
        self._model_status("pending", "正在检测模型", "核对官方免费价格并尝试合成一句测试文字。")
        self.model_check_timer.start(90000)
        try:
            self.model_probe.synthesize(
                "你好。", self.config.settings.voice_id, self._model_check_passed, self._model_check_failed, force_price=True
            )
        except TypeError:
            self.model_probe.synthesize("你好。", self.config.settings.voice_id, self._model_check_passed, self._model_check_failed)

    def _model_check_passed(self, audio, _response):
        self.model_check_timer.stop()
        self._set_checking_ui(False)
        try:
            inspect_mp3(audio)
        except ReaderError:
            self._model_status("pending", "模型状态待确认", "Fish Audio 返回的测试音频无效。")
            return
        self._model_status("available", "模型可用", "官方价格为 $0，已成功生成测试音频。")

    def _model_check_failed(self, message):
        self.model_check_timer.stop()
        self._set_checking_ui(False)
        self._apply_model_failure(message, self.model_probe.failure_kind, self.model_probe.failure_status)

    def _cancel_model_check(self):
        self.model_check_timer.stop()
        self._set_checking_ui(False)
        self.model_probe.cancel()

    def _model_check_timed_out(self):
        self._cancel_model_check()
        self._model_status("pending", "模型状态待确认", "本次检测超时（超过 90 秒），可在设置中重新检测。")

    def test_voice(self):
        if self.voice_input.text().strip() != self.config.settings.voice_id:
            raise ReaderError("当前选择的音色尚未保存，请先点击「保存设置」后再试听。")
        sample = self.config.home / "test-text.txt"
        text = sample.read_text(encoding="utf-8-sig").strip() if sample.is_file() else "你好呀！我是你的朗读助手，很高兴陪你一起学习。"
        self.messages = [Message("assistant", text)]
        self.both = False
        self.engine.load(self.messages)
        self.engine.start(from_beginning=True)

    def clear_cache(self):
        self.engine.stop()
        QTimer.singleShot(250, lambda: self.safe(self._clear_cache_now))

    def _clear_cache_now(self):
        if self._shutdown_pending or self.closed:
            return
        removed = self.library.prune(clear=True)
        self.refresh_cache()
        self.engine.durations.clear()
        self.engine._timeline_dirty = True
        self.engine._emit()
        self.statusBar().showMessage(f"已删除 {removed} 段缓存；Key、原始试听文件和播放进度保留。", 10000)

    def refresh_cache(self):
        if self.closed:
            return
        data = self.library.stats()
        self.cache_label.setText(f"音频缓存：{data['bytes']/1048576:.2f} MB / {data['limit_mb']} MB · {data['count']} 段\n{data['directory']}")

    def _state(self, state):
        self.floating.update_state(state)
        if self.engine.active and not self._was_active and self.config.settings.floating_player:
            self.show_floating()
        self._was_active = self.engine.active
        if state["state"] != self.last_state:
            self.last_state = state["state"]
            self.refresh_cache()

    def _error(self, message):
        self.statusBar().showMessage(message)
        if self.isVisible():
            self.settings_error.setText(message)
            self.settings_error.show()
        self.floating.show_error(message)
        if self.tray and not self.isVisible() and (not self.floating.isVisible() or self.floating.isMinimized()):
            self.tray.showMessage(APP_NAME, message, QSystemTrayIcon.MessageIcon.Warning, 8000)

    def closes_to_tray(self):
        return self.tray is not None and self.config.settings.close_to_tray

    def _create_tray(self):
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        hotkey_hint = "⌘+⌥+R" if sys.platform == "darwin" else "Ctrl+Alt+R"
        self.tray.setToolTip(f"{APP_NAME} · {hotkey_hint}")
        menu = QMenu()
        for text, callback in [
            ("打开悬浮播放器", self.show_floating),
            ("基本设置", self.show_settings),
            ("开发者配音", self.show_dubbing),
            ("朗读剪贴板", self.read_clipboard),
            ("暂停 / 继续", self.engine.pause_toggle),
            ("停止", self.engine.stop),
            ("退出程序", self.quit_app),
        ]:
            action = QAction(text, menu)
            action.triggered.connect(lambda _checked=False, fn=callback: self.safe(fn))
            menu.addAction(action)
        self.tray.setContextMenu(menu)
        self.tray_menu = menu
        self.tray.activated.connect(
            lambda reason: self.show_floating()
            if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick)
            else None
        )
        self.tray.show()

    def showEvent(self, event):
        super().showEvent(event)
        dark_titlebar(self)

    def quit_app(self):
        if self._shutdown_pending:
            return
        self._shutdown_pending = True
        self._cancel_model_check()
        self.dub_controller.cancel()
        self.engine.stop()
        self.engine.save_timer.stop()
        self.cache_timer.stop()
        if self.settings_save_timer.isActive():
            self.settings_save_timer.stop()
            self.safe(self.config.save)
        if self.native:
            self.native.close()
            if os.name == "nt":
                QApplication.instance().removeNativeEventFilter(self.native)
        if self.tray:
            self.tray.hide()
        self.floating.hide()
        self.hide()
        if self.config.settings.clear_cache_on_start_and_exit:
            QTimer.singleShot(250, self._finish_close)
        else:
            self._finish_close()

    def _finish_close(self):
        if self.closed:
            return
        if self.config.settings.clear_cache_on_start_and_exit:
            self.library.prune(clear=True)
        self.library.close()
        self.closed = True
        self.floating.deleteLater()
        QApplication.instance().quit()
