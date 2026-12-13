from __future__ import annotations
import ctypes
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

if os.name == 'nt':
    from ctypes import wintypes

from PySide6.QtCore import QEvent, QEventLoop, QObject, QTimer, Qt, Signal
from PySide6.QtGui import QHelpEvent
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QApplication, QPushButton, QSystemTrayIcon, QToolTip, QWidget

from reader_app.config import ConfigStore, ReaderError, VOICE, VOICE_PRESETS
from reader_app.diagnostics import offline_sample_mp3
from reader_app.storage import Library, audio_key
from reader_app.text import Message
from reader_app.window import ReaderWindow
from reader_app.win32 import NativeControls, WM_HOTKEY

APP = QApplication.instance() or QApplication([])
APP.setQuitOnLastWindowClosed(False)
SAMPLE = offline_sample_mp3()


def wait_for(condition, timeout=5000):
    end = time.monotonic() + timeout / 1000
    while not condition() and time.monotonic() < end:
        loop = QEventLoop(); QTimer.singleShot(20, loop.quit); loop.exec()
    return condition()


class FakeApi(QObject):
    notice = Signal(str)
    def __init__(self):
        super().__init__(); self.calls=[]; self.voice_calls=[]; self.epoch=0; self.pending=0; self.maximum=0
        self.delays=[]; self.fail_at=None; self.failure_kind=''; self.fail_kind='network'
        self.failure_status = None; self.fail_status = None; self.audio = SAMPLE
    def cancel(self): self.epoch+=1; self.pending=0
    def set_proxy(self): pass
    def synthesize(self, text, voice, success, failure, *, force_price=False):
        epoch=self.epoch; self.calls.append(text); self.voice_calls.append(voice); self.pending+=1; self.maximum=max(self.maximum,self.pending)
        call_number=len(self.calls)
        def finish():
            if epoch == self.epoch:
                self.pending-=1
                if call_number==self.fail_at:
                    self.failure_status = self.fail_status
                    self.failure_kind=self.fail_kind; failure('模拟网络中断' if self.fail_kind=='network' else '免费服务 HTTP 402，已停止')
                else:
                    self.failure_status = None
                    self.failure_kind = ''
                    success(self.audio, {})
        QTimer.singleShot(self.delays.pop(0) if self.delays else 70,finish)


class GuiTests(unittest.TestCase):
    def setUp(self):
        base=Path(__file__).resolve().parents[1]/'test-results'; base.mkdir(exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(prefix='desktop-gui-',dir=base)
        self.home=Path(self.tmp.name); self.cfg=ConfigStore(self.home)
        self.cfg.settings.volume=0; self.cfg.save(); self.api=FakeApi(); self.reads=[]
        self.probe = FakeApi()
        self.window=ReaderWindow(self.cfg,api=self.api,model_probe=self.probe,register_hotkeys=False,tray=False,clipboard_reader=self.clipboard)
        self.window.show_floating(); self.errors=[]; self.window.engine.error.connect(self.errors.append)
        self.addCleanup(self.cleanup)
    def clipboard(self): self.reads.append(True); return '第一段回答。'
    def cleanup(self):
        self.window.quit_app(); wait_for(lambda:self.window.closed)
        APP.processEvents(); self.window.deleteLater(); APP.processEvents(); self.tmp.cleanup()

    def test_speaker_icon_settings_layout_and_sticky_save_bar(self):
        self.assertFalse(self.reads); self.assertFalse(self.api.calls)
        self.assertTrue(self.window.floating.isVisible())
        self.assertFalse(self.window.isVisible())
        self.assertEqual(self.window.tabs.count(), 2)
        self.assertFalse(self.window.floating.clipboard_button.icon().isNull())
        self.assertIn('朗读剪贴板', self.window.floating.clipboard_button.toolTip())
        self.window.show_settings()
        self.assertTrue(self.window.save_button.isVisibleTo(self.window.settings_tab))
        self.assertFalse(self.window.advanced_panel.isVisible())
        self.window.advanced_toggle.setChecked(True)
        self.assertTrue(self.window.advanced_panel.isVisible())
        self.window.advanced_toggle.setChecked(False)
        self.assertFalse(self.window.advanced_panel.isVisible())

        # Quick paste-and-save guide reads clipboard once and triggers model check.
        self.window.open_from_launcher(check_on_launch=True)
        self.window.clipboard_reader = lambda: '  FISH_API_KEY="pasted-key-demo"  '
        self.window.paste_and_save_key()
        self.assertEqual(ConfigStore(self.home).get_key(), 'pasted-key-demo')
        self.assertEqual(self.probe.calls, ['你好。'])
        self.assertTrue(wait_for(lambda: self.window.floating.model_status.text() == '模型可用'))
        APP.processEvents()
        self.assertLess(self.window.floating.time.height(), 60)
        self.assertGreaterEqual(self.window.floating.sentence.height(), 150)

    def test_developer_dubbing_exports_mp3_and_srt_and_supports_cancel(self):
        self.cfg.set_key('offline-dub-key'); self.cfg.save()
        self.window.show_dubbing()
        self.assertIs(self.window.tabs.currentWidget(), self.window.dubbing_tab)
        non_default_voice = VOICE_PRESETS[1][1]
        self.window.dub_voice_combo.setCurrentIndex(self.window.dub_voice_combo.findData(non_default_voice))
        self.window.dub_text.setPlainText('大家好，这是第一段视频配音。这是第二段配音内容！')
        self.assertIn('2 段', self.window.dub_stats.text())
        out_mp3 = self.home / 'exports' / 'demo-video.mp3'
        self.window.dub_gap.setValue(0.5)
        self.window.export_dubbing(out_mp3)
        self.assertTrue(self.window.dub_cancel_button.isVisible())
        self.assertTrue(wait_for(lambda: not self.window.dub_controller.running))
        self.assertTrue(out_mp3.is_file())
        out_srt = out_mp3.with_suffix('.srt')
        self.assertTrue(out_srt.is_file())
        from reader_app.audio import inspect_mp3
        info = inspect_mp3(out_mp3.read_bytes())
        self.assertGreater(info['duration_ms'], 28000)
        srt_text = out_srt.read_text(encoding='utf-8')
        self.assertIn('大家好，这是第一段视频配音。', srt_text)
        self.assertIn('这是第二段配音内容！', srt_text)
        self.assertTrue(self.window.dub_preview_button.isEnabled())
        self.assertEqual(self.window.floating.model_status.text(), '模型可用')
        calls_before_preview = len(self.api.calls)
        self.window.preview_dubbing()
        self.assertTrue(wait_for(lambda: self.window.engine.player.position() > 50))
        self.assertEqual(len(self.api.calls), calls_before_preview)
        self.window.engine.stop()

        # Cancellation halts remaining synthesis without writing file.
        self.api.delays = [300, 300]
        cancel_mp3 = self.home / 'exports' / 'cancelled.mp3'
        self.window.dub_text.setPlainText('未缓存的新句子一。未缓存的新句子二。')
        self.window.export_dubbing(cancel_mp3)
        self.window.dub_controller.cancel()
        self.assertFalse(self.window.dub_controller.running)
        self.assertFalse(cancel_mp3.exists())

    def test_new_launch_checks_model_once_and_guides_missing_key(self):
        self.window.open_from_launcher(check_on_launch=True)
        self.assertTrue(self.window.isVisible())
        self.assertIs(self.window.tabs.currentWidget(), self.window.settings_tab)
        self.assertIs(self.window.focusWidget(), self.window.key_input)
        self.assertEqual(self.window.floating.model_status.text(), '请添加 Key')
        self.assertFalse(self.probe.calls)
        self.window.close()
        self.window.open_from_launcher()
        self.assertTrue(self.window.isVisible())
        self.assertFalse(self.probe.calls)
        self.window.key_input.setText('offline-key-test')
        self.window.save_settings()
        self.assertFalse(self.window.recheck_button.isEnabled())
        self.assertEqual(self.probe.calls, ['你好。'])
        self.assertTrue(wait_for(lambda: self.window.floating.model_status.text() == '模型可用'))
        self.assertTrue(self.window.recheck_button.isEnabled())
        self.window.open_from_launcher()
        self.assertEqual(self.probe.calls, ['你好。'])
        self.assertEqual(ConfigStore(self.home).get_key(), 'offline-key-test')
        self.assertFalse(self.reads)
        self.assertFalse(self.api.calls)
        self.assertEqual(self.window.library.stats()['count'], 0)

    def test_playback_synthesis_updates_model_status_and_key_controls(self):
        self.cfg.set_key('offline-playback-key'); self.cfg.save()
        self.window._refresh_key_status()
        self.assertTrue(self.window.clear_key_button.isEnabled())
        self.assertIn('已保存', self.window.key_status.text())
        self.window._model_status('pending', '模型状态待确认', '上次检测超时')
        self.assertTrue(self.window.floating.model_detail_label.isVisible())
        self.window.read_clipboard()
        self.assertTrue(wait_for(lambda: self.window.floating.model_status.text() == '模型可用'))
        self.assertFalse(self.window.floating.model_detail_label.isVisible())
        self.window.clear_saved_key()
        self.assertFalse(self.window.clear_key_button.isEnabled())
        self.assertEqual(self.window.floating.model_status.text(), '请添加 Key')

    def test_settings_inline_error_dirty_badge_and_test_voice_guard(self):
        self.cfg.set_key('offline-preview-key'); self.cfg.save()
        self.window._refresh_key_status()
        self.window._update_dirty_state()
        self.window.show_settings()
        self.assertIn('已保存', self.window.dirty_badge.text())
        self.window.voice_preset.setCurrentIndex(self.window.voice_preset.findData(VOICE_PRESETS[-1][1]))
        self.assertIn('未保存', self.window.dirty_badge.text())
        self.window.safe(self.window.test_voice)
        self.assertTrue(self.window.settings_error.isVisible())
        self.assertIn('尚未保存', self.window.settings_error.text())
        self.window.save_settings()
        self.assertFalse(self.window.settings_error.isVisible())
        self.assertIn('已保存', self.window.dirty_badge.text())
        self.window.test_voice()
        self.assertTrue(wait_for(lambda: bool(self.api.calls)))
        # Idle move_sentence should not auto-start TTS.
        self.window.engine.stop()
        calls_before = len(self.api.calls)
        self.window.engine.load([Message('assistant', '第一句。第二句。')])
        self.window.engine.move_sentence(1)
        self.assertFalse(self.window.engine.active)
        self.assertEqual(self.window.engine.index, 1)
        self.assertEqual(len(self.api.calls), calls_before)

    def test_market_links_and_voice_presets(self):
        window = self.window
        self.assertEqual(window.voice_input.text(), VOICE)
        self.assertEqual(window.voice_preset.currentData(), VOICE)
        self.assertEqual(window.voice_preset.count(), 5)
        links = ["https://fish.audio/app/voice-library/"] + [
            f"https://fish.audio/m/{voice_id}/" for _, voice_id in VOICE_PRESETS
        ]
        with patch('reader_app.window.QDesktopServices.openUrl') as open_url:
            for action in window.voice_market_button.menu().actions():
                action.trigger()
            self.assertEqual([call.args[0].toString() for call in open_url.call_args_list], links)

        for name, voice_id in VOICE_PRESETS:
            window.voice_preset.setCurrentIndex(window.voice_preset.findData(voice_id))
            self.assertEqual(window.voice_input.text(), voice_id)
            window.save_settings()
            self.assertEqual(ConfigStore(self.home).settings.voice_id, voice_id)
            self.assertEqual(window.voice_label.text(), f"当前音色：{name}")

    def test_read_clipboard_uses_selected_voice(self):
        window = self.window
        _, voice_id = VOICE_PRESETS[-1]
        window.voice_preset.setCurrentIndex(window.voice_preset.findData(voice_id))
        self.assertEqual(self.cfg.settings.voice_id, VOICE)
        window.save_settings()
        window.read_clipboard()
        self.assertTrue(wait_for(lambda: bool(self.api.voice_calls)))
        self.assertEqual(self.api.voice_calls[0], voice_id)

    def test_custom_voice_survives_switching_to_preset(self):
        window = self.window
        custom_voice = '1' * 32
        window.voice_input.setText(custom_voice)
        self.assertEqual(window.voice_preset.currentText(), "自定义音色")
        window.save_settings()
        saved = ConfigStore(self.home).settings
        self.assertEqual((saved.voice_id, saved.custom_voice_id), (custom_voice, custom_voice))

        window.voice_input.setText('invalid')
        with self.assertRaises(ReaderError):
            window.save_settings()
        self.assertEqual(ConfigStore(self.home).settings.voice_id, custom_voice)

        window.voice_input.setText(custom_voice)
        window.voice_preset.setCurrentIndex(window.voice_preset.findData(VOICE))
        self.assertEqual(window.voice_input.text(), VOICE)
        window.save_settings()
        saved = ConfigStore(self.home).settings
        self.assertEqual((saved.voice_id, saved.custom_voice_id), (VOICE, custom_voice))

        reopened = ReaderWindow(ConfigStore(self.home), api=FakeApi(), model_probe=FakeApi(),
                                register_hotkeys=False, tray=False)
        self.addCleanup(reopened.quit_app)
        reopened.voice_preset.setCurrentIndex(reopened.voice_preset.findData(""))
        self.assertEqual(reopened.voice_input.text(), custom_voice)
        reopened.save_settings()
        self.assertEqual(ConfigStore(self.home).settings.voice_id, custom_voice)

    def test_model_check_distinguishes_rejection_auth_transient_and_invalid_audio(self):
        self.cfg.set_key('offline-key-test'); self.cfg.save()
        for status, kind, label in (
            (402, 'policy', '免费模型不可用'),
            (None, 'priced', '免费模型不可用'),
            (429, 'rate_limit', '模型状态待确认'),
            (503, 'service', '模型状态待确认'),
            (401, 'policy', '请检查 Key'),
        ):
            with self.subTest(status=status, kind=kind):
                self.probe.fail_at = len(self.probe.calls) + 1
                self.probe.fail_status = status
                self.probe.fail_kind = kind
                self.window.check_model()
                self.assertEqual(self.window.floating.model_status.text(), '正在检测模型')
                self.assertTrue(wait_for(lambda: self.window.floating.model_status.text() == label))
        self.probe.audio = b'invalid mp3'
        self.window.check_model()
        self.assertTrue(wait_for(lambda: self.window.floating.model_status.text() == '模型状态待确认'))
        self.assertFalse(self.api.calls)

    def test_player_opens_settings_by_icon_and_closing_settings_keeps_playing(self):
        window = self.window
        player = window.floating
        window.library.put(audio_key('第一段回答。', VOICE), SAMPLE)
        player.clipboard_button.click()
        self.assertTrue(wait_for(lambda: window.engine.player.position() > 100))
        self.assertEqual(len(self.reads), 1)
        window.tabs.setCurrentWidget(window.dubbing_tab)
        self.assertEqual(player.settings_button.text(), '')
        self.assertFalse(player.settings_button.icon().isNull())
        self.assertEqual(player.settings_button.toolTip(), '设置')
        player.settings_button.click()
        self.assertTrue(window.isVisible())
        self.assertIs(window.tabs.currentWidget(), window.settings_tab)
        self.assertTrue(player.isVisible())
        self.assertTrue(player.control_fits(player.settings_button))
        if os.name == 'nt':
            user = ctypes.WinDLL('user32')
            user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
            user.GetWindow.restype = wintypes.HWND
            settings_hwnd = int(window.winId())
            above = user.GetWindow(int(player.winId()), 3)  # GW_HWNDPREV
            while above and above != settings_hwnd:
                above = user.GetWindow(above, 3)
            self.assertEqual(above, settings_hwnd)
        window.close()
        self.assertFalse(window.isVisible())
        self.assertTrue(player.isVisible())
        self.assertTrue(window.engine.active)
        self.assertFalse(self.api.calls)

    @unittest.skipUnless(os.name == 'nt', 'Windows Win32 HWND/tray restore test')
    def test_taskbar_minimize_with_tray_enabled_and_native_restore(self):
        window = self.window
        player = window.floating
        self.cfg.set_key('offline-native-restore-key')
        self.cfg.save()
        window._create_tray()
        self.assertTrue(window.closes_to_tray())
        user = ctypes.WinDLL('user32')
        user.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        user.GetWindow.restype = wintypes.HWND
        user.IsIconic.argtypes = [wintypes.HWND]
        user.IsWindowVisible.argtypes = [wintypes.HWND]
        user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        hwnd = int(player.winId())
        self.assertTrue(user.GetWindowLongW(hwnd, -16) & 0x00020000)  # WS_MINIMIZEBOX
        self.assertFalse(user.GetWindowLongW(hwnd, -20) & 0x00000080)  # WS_EX_TOOLWINDOW
        self.assertFalse(user.GetWindow(hwnd, 4))  # GW_OWNER
        window.library.put(audio_key('第一段回答。', VOICE), SAMPLE)
        player.clipboard_button.click()
        self.assertTrue(wait_for(lambda: window.engine.player.position() > 100))
        self.assertTrue(user.PostMessageW(hwnd, 0x0112, 0xF020, 0))  # WM_SYSCOMMAND / SC_MINIMIZE
        self.assertTrue(wait_for(lambda: user.IsIconic(hwnd)))
        position = window.engine.player.position()
        self.assertTrue(wait_for(lambda: window.engine.player.position() > position))
        self.assertTrue(player.isVisible() and user.IsWindowVisible(hwnd))
        self.assertTrue(user.IsIconic(hwnd))
        self.assertTrue(user.PostMessageW(hwnd, 0x0112, 0xF120, 0))  # WM_SYSCOMMAND / SC_RESTORE
        self.assertTrue(wait_for(lambda: player.isVisible() and not player.isMinimized()))
        self.assertTrue(user.GetWindowLongW(hwnd, -20) & 0x00000008)  # WS_EX_TOPMOST
        player.showMinimized()
        self.assertTrue(player.isMinimized())
        self.assertTrue(user.PostMessageW(hwnd, window.native.show_message, 0, 0))
        self.assertTrue(wait_for(lambda: player.isVisible() and not player.isMinimized()))
        self.assertFalse(window.isVisible())
        self.assertFalse(self.probe.calls)
        self.assertEqual(player.model_status.text(), '模型待检测')

    def test_close_to_tray_and_restore_without_stopping(self):
        window = self.window
        player = window.floating
        window._create_tray()
        window.library.put(audio_key('第一段回答。', VOICE), SAMPLE)
        player.clipboard_button.click()
        self.assertTrue(wait_for(lambda: window.engine.player.position() > 100))
        player.close()
        self.assertTrue(wait_for(lambda: not player.isVisible()))
        position = window.engine.player.position()
        self.assertTrue(wait_for(lambda: window.engine.player.position() > position))
        next(action for action in window.tray_menu.actions() if action.text() == '基本设置').trigger()
        self.assertTrue(window.isVisible())
        self.assertFalse(player.isVisible())
        window.close()
        self.assertFalse(window.closed)
        window.tray.activated.emit(QSystemTrayIcon.ActivationReason.Trigger)
        self.assertTrue(player.isVisible())
        self.assertFalse(player.isMinimized())
        self.assertFalse(window.isVisible())

    def test_real_mp3_decode_pause_resume_speed_and_persistent_position(self):
        self.window.read_clipboard()
        engine=self.window.engine
        self.assertTrue(wait_for(lambda: engine.player.position()>250))
        engine.pause_toggle(); position=engine.player.position()
        self.assertEqual(engine.state,'paused')
        wait_for(lambda:False,150); self.assertLess(abs(engine.player.position()-position),80)
        self.window.floating.speed.setValue(15); self.assertEqual(engine.player.playbackRate(),1.5)
        engine.pause_toggle(); self.assertTrue(wait_for(lambda:engine.player.position()>position+100))
        engine.player.setPosition(3200); engine.pause_toggle(); engine.stop()
        saved=self.window.library.load_progress(engine.document)
        self.assertGreaterEqual(saved[1],3000)
        engine.start(); self.assertTrue(wait_for(lambda:engine.player.position()>=3000))
        self.assertEqual(len(self.api.calls),1); self.assertFalse(self.errors)

    def test_sequential_lookahead_cancel_and_stale_callback(self):
        engine=self.window.engine
        engine.load([Message('assistant',''.join(f'第{i}句内容。' for i in range(120)))])
        self.assertGreater(len(engine.segments),3)
        engine.start(); self.assertEqual(len(self.api.calls),1)
        self.assertTrue(wait_for(lambda:engine.player.position()>100))
        engine.player.setPosition(2000)
        self.assertTrue(wait_for(lambda:len(self.api.calls)>=3 and engine.fetching is None))
        generated=len(self.api.calls)
        wait_for(lambda:False,100); self.assertEqual(len(self.api.calls),generated)
        engine.player.setPosition(engine.player.duration()-80)
        self.assertTrue(wait_for(lambda:engine.index==1))
        self.assertEqual(self.api.calls[:2],[s.text for s in engine.segments[:2]])
        self.assertEqual(self.api.maximum,1)
        engine.player.setPosition(2000)
        engine.stop(); wait_for(lambda:False,150)
        self.assertFalse(engine.active); self.assertFalse(engine.ready); self.assertEqual(engine.fetching,None)
        self.assertEqual(engine.player.source().toString(),''); self.assertFalse(self.errors)

    def test_cache_survives_new_library_and_avoids_api(self):
        text='纯缓存播放。'; key=audio_key(text,VOICE)
        self.window.library.put(key,SAMPLE)
        self.window.engine.load([Message('assistant',text)]); self.window.engine.start()
        self.assertTrue(wait_for(lambda:self.window.engine.player.position()>100))
        self.assertFalse(self.api.calls)
        self.window.engine.stop()
        second=Library(self.home)
        try: self.assertIsNotNone(second.get(key))
        finally: second.close()

    def test_playback_progress_resumes_after_stop_and_reopen(self):
        engine = self.window.engine
        engine.load([Message('assistant', '第一句。')])
        engine.start()
        self.assertTrue(wait_for(lambda: engine.player.position() > 100))
        engine.player.setPosition(2000)
        engine.pause_toggle()
        engine.stop()
        engine.start()
        self.assertTrue(wait_for(lambda: engine.player.position() >= 1900))
        self.assertEqual(len(self.api.calls), 1)

    @unittest.skipUnless(os.name == 'nt', 'Windows RegisterHotKey / WM_HOTKEY test')
    def test_native_hotkey_registration_conflict_and_dispatch(self):
        calls=[]
        first=NativeControls(self.window,lambda:calls.append('R'),lambda:calls.append('P'),lambda:calls.append('S'))
        APP.installNativeEventFilter(first)
        try:
            self.assertFalse(first.unavailable,'兼容快捷键注册失败')
            from PySide6.QtWidgets import QWidget
            other=QWidget()
            duplicate=NativeControls(other,lambda:None,lambda:None,lambda:None)
            try: self.assertEqual(len(duplicate.conflicts),3)
            finally: duplicate.close(); other.close()
            user=ctypes.WinDLL('user32'); user.PostMessageW.argtypes=[wintypes.HWND,wintypes.UINT,wintypes.WPARAM,wintypes.LPARAM]
            for identifier in (1,2,3): user.PostMessageW(int(self.window.winId()),WM_HOTKEY,identifier,0)
            self.assertTrue(wait_for(lambda:len(calls)==3)); self.assertEqual(calls,['R','P','S'])
        finally: first.close(); APP.removeNativeEventFilter(first)

    def test_floating_half_speed_navigation_and_exact_cached_time(self):
        engine=self.window.engine
        text='第一句回听。第二句切换。第三句结束。'
        from reader_app.text import build_segments
        for segment in build_segments([Message('assistant',text)]):
            self.window.library.put(audio_key(segment.text,VOICE),SAMPLE)
        snapshots=[]; engine.changed.connect(snapshots.append)
        engine.load([Message('assistant',text)]); engine.start()
        self.assertTrue(wait_for(lambda:engine.player.position()>100))
        floating=self.window.floating
        self.assertTrue(floating.isVisible())
        self.assertFalse(snapshots[-1]['total_estimated']); self.assertNotIn('≈',floating.time.text())
        floating.speed.setValue(5)
        self.assertEqual(engine.player.playbackRate(),.5)
        self.assertTrue(wait_for(lambda:ConfigStore(self.home).settings.speed==.5))
        floating.toggle.click(); self.assertTrue(engine.paused)
        floating.next.click()
        self.assertEqual(engine.index,1); self.assertTrue(engine.paused)
        self.assertTrue(wait_for(lambda:engine.player.duration()>1000))
        self.assertGreaterEqual(snapshots[-1]['elapsed_ms'],14000)
        floating.previous.click(); self.assertEqual(engine.index,0)
        self.assertTrue(engine.paused); self.assertEqual(engine.restore_ms,0)
        floating.toggle.click(); self.assertTrue(wait_for(lambda:engine.player.position()>100))
        self.window.hide(); self.assertTrue(floating.isVisible())
        floating.hide(); self.assertFalse(floating.isVisible())
        engine._emit(); self.assertFalse(floating.isVisible())
        self.window.show_floating(); self.assertTrue(floating.isVisible())
        self.assertFalse(self.api.calls)

    def test_lyrics_and_transport_follow_playback_and_paused_navigation(self):
        window = self.window
        floating = window.floating
        engine = window.engine
        engine.load([Message('assistant', '第一句在这里。第二句在这里。第三句在这里。')])
        for segment in engine.segments:
            window.library.put(audio_key(segment.text, VOICE), SAMPLE)
        view = floating.sentence
        toggle = floating.toggle

        self.assertFalse(floating.previous.isEnabled())
        self.assertTrue(floating.next.isEnabled())
        self.assertEqual(toggle.toolTip(), '播放')
        toggle.click()
        self.assertTrue(wait_for(lambda: engine.player.position() > 100))
        self.assertTrue(toggle.toolTip().startswith('暂停'))
        engine.player.setPosition(engine.player.duration() - 50)
        self.assertTrue(wait_for(lambda: 0 < view.position < 1))
        self.assertTrue(wait_for(lambda: view.position == 1))
        self.assertEqual(view.accessibleName(), '第二句在这里。')

        toggle.click()
        self.assertTrue(toggle.toolTip().startswith('继续朗读'))
        floating.previous.click()
        self.assertTrue(engine.paused)
        self.assertTrue(wait_for(lambda: 0 < view.position < 1))
        self.assertTrue(wait_for(lambda: view.position == 0))
        floating.stop.click()
        self.assertFalse(engine.active)
        self.assertFalse(toggle.icon().isNull())
        self.assertFalse(toggle.text())
        self.assertEqual(toggle.toolTip(), '播放')
        self.assertFalse(self.api.calls)

    def test_transport_tooltips_are_forwarded_from_scaled_floating_view(self):
        self.window.engine.load([Message('assistant', '第一句。第二句。')])
        floating = self.window.floating
        floating.resize(100, 100)
        floating.present()
        APP.processEvents()
        button = floating.next
        view = floating.view
        position = view.mapFromScene(floating.proxy.mapToScene(floating.proxy.subWidgetRect(button).center()))
        event = QHelpEvent(QEvent.Type.ToolTip, position, view.viewport().mapToGlobal(position))
        with patch.object(QToolTip, 'showText') as show_tip:
            APP.sendEvent(view.viewport(), event)
        self.assertEqual(show_tip.call_args.args[1], '下一句')
        self.assertTrue(show_tip.call_args.args[3].contains(position))

    @unittest.skipUnless(os.name == 'nt', 'Windows HWND z-order / WS_EX_TOPMOST test')
    def test_restore_floating_recovers_native_visibility_and_topmost_order(self):
        floating = self.window.floating
        user = ctypes.WinDLL('user32')
        user.IsWindowVisible.argtypes = [wintypes.HWND]
        user.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        user.GetWindow.restype = wintypes.HWND
        user.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *([ctypes.c_int] * 4), wintypes.UINT]
        hwnd = int(floating.winId())
        flags = 0x0001 | 0x0002 | 0x0010  # Keep size, position and focus.

        self.assertTrue(user.SetWindowPos(hwnd, -2, 0, 0, 0, 0, flags | 0x0080))
        self.assertFalse(user.IsWindowVisible(hwnd))
        self.assertFalse(user.GetWindowLongW(hwnd, -20) & 0x0008)
        self.window.show_floating()
        self.assertTrue(user.IsWindowVisible(hwnd))
        self.assertTrue(user.GetWindowLongW(hwnd, -20) & 0x0008)

        cover = QWidget(None, Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        self.addCleanup(cover.close)
        cover.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        cover.setGeometry(floating.geometry())
        cover.show()
        cover_hwnd = int(cover.winId())
        self.assertTrue(user.SetWindowPos(cover_hwnd, -1, 0, 0, 0, 0, flags))

        def is_above(first, second):
            current = user.GetWindow(second, 3)  # GW_HWNDPREV
            while current and current != first:
                current = user.GetWindow(current, 3)
            return current == first

        self.assertTrue(is_above(cover_hwnd, hwnd))
        self.window.show_floating()
        self.assertTrue(is_above(hwnd, cover_hwnd))

    def test_restore_floating_recovers_minimized_and_offscreen_windows(self):
        floating = self.window.floating
        self.window.show_floating()
        original_position = floating.pos()
        floating.showMinimized()
        if os.name == 'nt' or sys.platform == 'darwin' or wait_for(lambda: floating.isMinimized(), 400):
            self.assertTrue(floating.isMinimized())
            self.window.show_floating()
            self.assertFalse(floating.isMinimized())
        else:
            self.window.show_floating()
        self.assertTrue(floating.isVisible())
        if os.name == 'nt' or sys.platform == 'darwin':
            self.assertEqual(floating.pos(), original_position)

        right_edge = max(screen.geometry().right() for screen in APP.screens())
        floating.move(right_edge + 500, original_position.y())
        self.assertFalse(any(screen.geometry().intersects(floating.frameGeometry()) for screen in APP.screens()))
        self.window.show_floating()
        self.assertTrue(self.window.screen().availableGeometry().contains(floating.frameGeometry().topLeft()))

    def test_floating_resizes_in_both_directions_and_keeps_size_on_reopen(self):
        floating=self.window.floating
        avail=self.window.screen().availableGeometry()
        target_w=min(640, max(520, avail.width()-60))
        target_h=min(610, max(585, avail.height()-60))
        floating.resize(target_w,target_h); floating.present()
        wait_for(lambda:floating.width()>480 and floating.height()>580 and floating.content_scale>1.0, 1500)
        APP.processEvents()
        enlarged=(floating.width(),floating.height())
        enlarged_scale=floating.content_scale
        self.assertGreater(enlarged[0],480); self.assertGreater(enlarged[1],580)
        floating.hide(); APP.processEvents()
        wait_for(lambda:False, 60)
        floating.present()
        wait_for(lambda:False, 160)
        wait_for(lambda:(floating.width(),floating.height())==enlarged, 1000)
        APP.processEvents()
        self.assertEqual((floating.width(),floating.height()),enlarged)
        floating.resize(100,100)
        wait_for(lambda:floating.width()<enlarged[0] and floating.height()<enlarged[1] and floating.content_scale<enlarged_scale, 2000)
        APP.processEvents()
        self.assertGreaterEqual(floating.width(),436); self.assertGreaterEqual(floating.height(),528)
        self.assertGreaterEqual(floating.sentence.font().pixelSize()*floating.content_scale,14)
        self.assertLess(floating.content_scale,enlarged_scale)
        self.assertAlmostEqual(floating.view.transform().m11(),floating.view.transform().m22())
        self.assertLess(floating.width(),enlarged[0]); self.assertLess(floating.height(),enlarged[1])
        self.assertTrue(floating.size_grip.isVisible())
        for control in (floating.previous,floating.next,floating.toggle,floating.stop,floating.speed):
            self.assertTrue(floating.control_fits(control))

    def test_scaled_mouse_input_volume_and_gap_persistence(self):
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt
        floating=self.window.floating; self.window.engine.audio.setMuted(True)
        floating.resize(320,360); floating.present(); APP.processEvents()
        center=floating.proxy.mapToScene(floating.proxy.subWidgetRect(floating.volume).center())
        pos=floating.view.mapFromScene(center)
        QTest.mouseClick(floating.view.viewport(),Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,pos)
        self.assertGreater(floating.volume.value(),0) # Hit testing at scaled coordinates.
        floating.volume.setValue(43)
        self.assertAlmostEqual(self.window.engine.audio.volume(),.43,places=2)
        floating.volume.setValue(12)
        floating.sentence_gap.setValue(2)
        self.assertTrue(wait_for(lambda:ConfigStore(self.home).settings.sentence_gap_seconds==2))
        self.assertEqual(ConfigStore(self.home).settings.volume,12)
        self.assertFalse(self.api.calls)

    def test_half_second_steps_save_and_actual_timer(self):
        gap = self.window.floating.sentence_gap
        gap.setValue(0); gap.stepUp()
        self.assertEqual(gap.value(), .5)
        gap.stepUp(); self.assertEqual(gap.value(), 1.)
        gap.stepUp(); self.assertEqual(gap.value(), 1.5)
        self.assertTrue(wait_for(lambda:ConfigStore(self.home).settings.sentence_gap_seconds==1.5))
        engine=self._start_cached_sentences(); engine.set_sentence_gap(.5)
        engine.player.setPosition(engine.player.duration()-40)
        self.assertTrue(wait_for(lambda:engine.gap_pending)); started=time.monotonic()
        self.assertTrue(wait_for(lambda:engine.current_loaded))
        self.assertGreaterEqual(time.monotonic()-started,.4)
        self.assertLess(time.monotonic()-started,1.)
        self.assertFalse(self.api.calls)

    def _start_cached_sentences(self):
        from reader_app.text import build_segments
        text='测试第一句。测试第二句。测试第三句。'
        for segment in build_segments([Message('assistant',text)]):
            self.window.library.put(audio_key(segment.text,VOICE),SAMPLE)
        self.window.engine.load([Message('assistant',text)]); self.window.engine.start()
        self.assertTrue(wait_for(lambda:self.window.engine.player.position()>100))
        return self.window.engine

    def test_real_sentence_gap_is_one_second_independent_of_speed(self):
        engine=self._start_cached_sentences(); engine.set_speed(1.5); engine.set_sentence_gap(1)
        engine.player.setPosition(engine.player.duration()-50)
        self.assertTrue(wait_for(lambda:engine.gap_pending))
        started=time.monotonic(); self.assertFalse(engine.current_loaded)
        wait_for(lambda:False,350)
        self.assertEqual(engine.index,1); self.assertFalse(engine.current_loaded)
        self.assertTrue(wait_for(lambda:engine.current_loaded))
        self.assertGreaterEqual(time.monotonic()-started,.9)
        self.assertLess(time.monotonic()-started,2.)
        self.assertFalse(self.api.calls)

    def test_paused_gap_keeps_remaining_time_and_live_edit_can_disable_it(self):
        engine=self._start_cached_sentences(); engine.set_sentence_gap(2)
        engine.player.setPosition(engine.player.duration()-40)
        self.assertTrue(wait_for(lambda:engine.gap_pending)); wait_for(lambda:False,200)
        engine.pause_toggle(); remaining=engine._gap_left()
        wait_for(lambda:False,400)
        self.assertTrue(engine.paused); self.assertEqual(engine._gap_left(),remaining)
        engine.pause_toggle(); wait_for(lambda:False,200)
        self.assertTrue(engine.gap_pending); self.assertFalse(engine.current_loaded)
        self.window.floating.sentence_gap.setValue(0)
        self.assertTrue(wait_for(lambda:engine.current_loaded))
        self.assertFalse(engine.gap_pending)

    def test_stop_or_seek_cancels_old_gap_and_never_revives_playback(self):
        engine=self._start_cached_sentences(); engine.set_sentence_gap(1)
        engine.player.setPosition(engine.player.duration()-40)
        self.assertTrue(wait_for(lambda:engine.gap_pending))
        engine.move_sentence(1)
        self.assertEqual(engine.index,2); self.assertFalse(engine.gap_pending)
        self.assertTrue(wait_for(lambda:engine.player.position()>100))
        engine.stop(); wait_for(lambda:False,1100)
        self.assertFalse(engine.active); self.assertFalse(engine.gap_timer.isActive())
        self.assertTrue(engine.player.source().isEmpty())

    def test_first_sentence_starts_before_slow_second_and_buffer_builds_independently(self):
        self.api.delays=[20,2800,20,20]
        engine=self.window.engine
        engine.load([Message('assistant','第一句。第二句。第三句。第四句。')]); engine.start()
        self.assertTrue(wait_for(lambda:engine.player.position()>80,2500))
        self.assertEqual(engine.index,0); self.assertNotIn(1,engine.ready)
        self.assertTrue(wait_for(lambda:2 in engine.ready))
        self.assertEqual(engine.index,0) # Third prepared while FIRST is playing.
        self.assertEqual(self.api.maximum,1)
        self.assertLessEqual(len(self.api.calls),3)
        self.assertGreater(engine._buffer()[0],30)

    def test_pause_stops_growth_and_speed_changes_refill_in_real_seconds(self):
        engine=self.window.engine
        engine.load([Message('assistant','第一句。第二句。第三句。第四句。第五句。')]); engine.start()
        self.assertTrue(wait_for(lambda:engine.fetching is None and len(engine.ready)>=3))
        before=engine._buffer()[0]
        engine.pause_toggle(); count=len(self.api.calls)
        wait_for(lambda:False,160); self.assertEqual(len(self.api.calls),count)
        engine.set_speed(1.5); self.assertAlmostEqual(engine._buffer()[0],before/1.5,delta=.15)
        engine.pause_toggle()
        self.assertTrue(wait_for(lambda:len(self.api.calls)>count))
        engine.stop(); count=len(self.api.calls); wait_for(lambda:False,150)
        self.assertEqual(len(self.api.calls),count); self.assertFalse(engine.ready)

    def test_transient_failure_drains_buffer_and_requires_manual_retry(self):
        self.api.fail_at=3
        engine=self.window.engine
        engine.load([Message('assistant','第一句。第二句。第三句。第四句。')]); engine.start()
        self.assertTrue(wait_for(lambda:bool(engine.fetch_error)))
        self.assertTrue(engine.active); self.assertEqual(engine.state,'playing')
        APP.processEvents()
        self.assertTrue(self.window.floating.control_fits(self.window.floating.retry))
        self.assertTrue(self.window.floating.control_fits(self.window.floating.toggle))
        count=len(self.api.calls); wait_for(lambda:False,180)
        self.assertEqual(len(self.api.calls),count); self.assertFalse(self.errors)
        engine.player.setPosition(engine.player.duration()-50)
        self.assertTrue(wait_for(lambda:engine.index==1 and engine.player.position()>80))
        self.assertEqual(len(self.api.calls),count)
        self.api.fail_at=None; self.window.floating.retry.click()
        self.assertTrue(wait_for(lambda:2 in engine.ready))
        self.assertFalse(engine.fetch_error); self.assertTrue(engine.active)

    def test_price_or_payment_error_stops_immediately_even_with_buffer(self):
        self.api.fail_at=3; self.api.fail_kind='policy'
        engine=self.window.engine
        engine.load([Message('assistant','第一句。第二句。第三句。第四句。')]); engine.start()
        self.assertTrue(wait_for(lambda:engine.state=='error'))
        self.assertFalse(engine.active); self.assertFalse(engine.ready)
        self.assertTrue(self.errors); self.assertEqual(len(self.api.calls),3)

    def test_rebuffer_waits_for_sufficient_audio_then_recovers(self):
        engine=self.window.engine
        engine.set_sentence_gap(0)
        self.api.delays=[20,1500,70,70,70]
        engine.load([Message('assistant','第一句。第二句。第三句。第四句。第五句。')]); engine.start()
        self.assertTrue(wait_for(lambda:engine.player.position()>80))
        # Force an underrun while the second request is pending. Raising the
        # recovery threshold exercises accumulation across multiple real MP3s.
        engine.policy.RECOVERY_SECONDS=30
        engine.player.setPosition(engine.player.duration()-40)
        self.assertTrue(wait_for(lambda:engine.rebuffering))
        self.assertGreaterEqual(engine.policy.target,40)
        self.assertTrue(wait_for(lambda:1 in engine.ready))
        self.assertFalse(engine.current_loaded)
        self.assertTrue(wait_for(lambda:engine.index==1 and engine.current_loaded))
        self.assertFalse(engine.rebuffering)
        self.assertGreaterEqual(len(engine.ready),3)

    def test_producer_respects_queue_count_cap(self):
        engine=self.window.engine
        for name,cap in (('MAX_SEGMENTS',2),('MAX_BYTES',len(SAMPLE)*1.5)):
            with self.subTest(cap=name):
                engine.load([Message('assistant',f'{name}第一句。{name}第二句。{name}第三句。{name}第四句。')])
                setattr(engine.policy,name,cap); before=len(self.api.calls); engine.start()
                self.assertTrue(wait_for(lambda:len(engine.ready)==2 and engine.fetching is None))
                wait_for(lambda:False,160)
                self.assertEqual(len(self.api.calls),before+2)

    def test_unknown_total_is_marked_estimated_until_all_audio_exists(self):
        engine=self.window.engine; snapshots=[]; engine.changed.connect(snapshots.append)
        engine.load([Message('assistant','第一句。第二句。')])
        self.assertTrue(snapshots[-1]['total_estimated'])
        self.assertIn('≈',self.window.floating.time.text())
        engine.start(); self.assertTrue(wait_for(lambda:engine.current_loaded))
        self.assertTrue(snapshots[-1]['total_estimated'])
        engine.player.setPosition(2000)
        self.assertTrue(wait_for(lambda:len(engine.durations)==2))
        self.assertFalse(snapshots[-1]['total_estimated'])
        self.assertNotIn('≈',self.window.floating.time.text())
        self.window.clear_cache()
        self.assertTrue(wait_for(lambda:self.window.library.stats()['count']==0))
        self.assertTrue(snapshots[-1]['total_estimated'])
        self.assertIn('≈',self.window.floating.time.text())

    def test_next_sentence_cancels_pending_generation_and_preserves_order(self):
        engine=self.window.engine
        engine.load([Message('assistant','第一句。第二句。第三句。')]); engine.start()
        self.assertEqual(self.api.calls,['第一句。'])
        engine.move_sentence(1)
        engine.pause_toggle()
        self.assertTrue(wait_for(lambda:engine.current_loaded))
        self.assertEqual(engine.index,1)
        self.assertEqual(self.api.calls,['第一句。','第二句。'])
        self.assertNotIn(0,engine.ready)
        self.assertEqual(engine.segments[engine.index].text,'第二句。')

    def test_startup_cleanup_preserves_key_settings_and_progress(self):
        self.cfg.set_key('offline-cleanup-test-key'); self.cfg.save()
        cipher=self.cfg.settings.key_cipher
        self.window.library.put(audio_key('清理。',VOICE),SAMPLE)
        self.window.library.save_progress('saved-progress',2,1600)
        self.cfg.settings.clear_cache_on_start_and_exit = False
        self.window.quit_app(); self.assertTrue(wait_for(lambda:self.window.closed))
        self.window.deleteLater(); APP.processEvents()
        self.window=ReaderWindow(ConfigStore(self.home),api=self.api,register_hotkeys=False,tray=False)
        self.assertEqual(self.window.library.stats()['count'],0)
        self.assertEqual(self.window.library.load_progress('saved-progress'),(2,1600,0))
        self.assertEqual(self.window.config.settings.key_cipher,cipher)
        self.assertEqual(self.window.config.get_key(),'offline-cleanup-test-key')

    def test_exit_cleanup_releases_audio_and_removes_owned_orphans_only(self):
        self.cfg.settings.clear_cache_on_start_and_exit=True; self.cfg.save()
        text='退出清理测试。'
        self.window.library.put(audio_key(text,VOICE),SAMPLE)
        directory=self.window.library.directory
        (directory/('f'*64+'.part')).write_bytes(b'interrupted')
        unrelated=directory/'notes.txt'; unrelated.write_text('keep')
        self.window.engine.load([Message('assistant',text)]); self.window.engine.start()
        self.assertTrue(wait_for(lambda:self.window.engine.player.position()>100))
        doc=self.window.engine.document
        self.window.quit_app(); self.assertTrue(wait_for(lambda:self.window.closed))
        library=Library(self.home)
        try:
            self.assertEqual(library.stats()['count'],0)
            self.assertIsNotNone(library.load_progress(doc))
        finally: library.close()
        self.assertFalse(list(directory.glob('*.mp3'))); self.assertFalse(list(directory.glob('*.part')))
        self.assertTrue(unrelated.is_file()); self.assertTrue(self.cfg.path.is_file())


if __name__=='__main__': unittest.main(verbosity=2)
