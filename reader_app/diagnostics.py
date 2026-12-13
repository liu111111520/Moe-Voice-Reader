"""Offline packaged-app diagnostic. Uses a fixture and never reads clipboard."""
from __future__ import annotations
import ctypes
import json
import os
from pathlib import Path
import sys
import time
if os.name == 'nt':
    from ctypes import wintypes
from PySide6.QtCore import QObject, QEventLoop, QTimer, Signal
from PySide6.QtWidgets import QApplication, QSystemTrayIcon
from .config import ConfigStore, VOICE
from .storage import audio_key
from .window import ReaderWindow
from .win32 import WM_HOTKEY
from .text import Message,build_segments

def check_connection(home:Path,output:Path):
    from .network import FishClient
    app=QApplication.instance(); client=FishClient(ConfigStore(home))
    report={'passed':False}; finished=False
    def complete(error=None):
        nonlocal finished
        if finished: return
        finished=True
        if error: report['error']=error
        report['tts_attempts']=client.tts_attempts
        output.parent.mkdir(parents=True,exist_ok=True)
        output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        client.cancel(); app.exit(1 if error else 0)
    def price_ok(policy):
        report['policy']=policy
        def wallet_ok(wallet):
            report['wallet']=wallet; report['passed']=True; complete()
        client.wallet(wallet_ok,complete)
    QTimer.singleShot(0,lambda:client.check_price(price_ok,complete))
    QTimer.singleShot(100000,lambda:complete('连接检查超时'))
    return app.exec()

class OfflineApi(QObject):
    notice=Signal(str)
    def __init__(self): super().__init__(); self.calls=0
    def cancel(self): pass
    def set_proxy(self): pass
    def synthesize(self,_text,_voice,_success,failure):
        self.calls+=1; failure('自检禁止网络，缺少测试缓存。')


def offline_sample_mp3() -> bytes:
    """Generate 14.4 seconds of silent MPEG-1 Layer III audio at 48 kHz."""
    frame_header = bytes.fromhex("ff fb 94 c4")
    silent_frame = frame_header + bytes(384 - len(frame_header))
    return silent_frame * 600

def wait_for(condition,timeout=6000):
    end=time.monotonic()+timeout/1000
    while not condition() and time.monotonic()<end:
        loop=QEventLoop(); QTimer.singleShot(25,loop.quit); loop.exec()
    if not condition(): raise RuntimeError('播放器自检等待超时')

def run(output:Path):
    output=output.resolve(); output.parent.mkdir(parents=True,exist_ok=True)
    fixture=output.parent/(output.stem+'-fixture'); fixture.mkdir(exist_ok=True)
    cfg=ConfigStore(fixture); cfg.settings.volume=0; cfg.settings.speed=1.; cfg.settings.restore_progress=False; cfg.save()
    api=OfflineApi(); text='第一句离线测试。第二句离线测试。第三句离线测试。第四句离线测试。第五句离线测试。'
    window=ReaderWindow(cfg,api=api,clipboard_reader=lambda:text)
    window.engine.audio.setMuted(True)
    report={'passed':False,'platform':sys.platform,'network_calls':0}; errors=[]; window.engine.error.connect(errors.append)
    try:
        sample = offline_sample_mp3()
        for segment in build_segments([Message('assistant',text)]):
            window.library.put(audio_key(segment.text,VOICE), sample)
        window.show_floating(); QApplication.processEvents()
        floating = window.floating
        report['player_only_at_start'] = floating.isVisible() and not window.isVisible()
        floating.settings_button.click()
        report['settings_opens_to_settings_tab'] = window.isVisible() and window.tabs.currentWidget() is window.settings_tab
        report['settings_icon_only'] = not floating.settings_button.text() and not floating.settings_button.icon().isNull()
        window.close()
        if not all(report[key] for key in ('player_only_at_start', 'settings_opens_to_settings_tab', 'settings_icon_only')):
            raise RuntimeError('悬浮播放器启动或设置入口自检失败')
        report['tray_available']=window.tray is not None
        report['hotkeys_registered']=list(window.native.registered)
        report['hotkey_compatibility']=window.native.fallback
        report['hotkeys_unavailable']=window.native.unavailable
        if window.native.unavailable: raise RuntimeError('快捷键无法启用')
        if os.name == 'nt':
            user=ctypes.WinDLL('user32'); user.PostMessageW.argtypes=[wintypes.HWND,wintypes.UINT,wintypes.WPARAM,wintypes.LPARAM]
            def hotkey(number): user.PostMessageW(int(floating.winId()),WM_HOTKEY,number,0)
        else:
            def hotkey(number):
                if number == 1: floating.clipboard_button.click()
                elif number == 2: floating.toggle.click()
                elif number == 3: floating.stop.click()
        hotkey(1); wait_for(lambda:window.engine.player.position()>250)
        wait_for(lambda:len(window.engine.ready)>=3)
        report['producer_ahead_of_current']=window.engine.index==0 and 2 in window.engine.ready
        report['buffer_seconds']=round(window.engine._buffer()[0],1)
        report['buffer_target_seconds']=window.engine.policy.target
        if not report['producer_ahead_of_current']: raise RuntimeError('独立缓冲调度未通过')
        report['decoded_duration_ms']=window.engine.player.duration()
        hotkey(2); wait_for(lambda:window.engine.paused)
        report['pause']=window.engine.state=='paused'
        window.floating.speed.setValue(5); report['minimum_speed']=window.engine.player.playbackRate()
        report['floating_visible']=window.floating.isVisible()
        report['timeline_display']=window.floating.time.text()
        window.floating.next.click(); wait_for(lambda:window.engine.index==1 and window.engine.current_loaded)
        report['next_sentence']=window.engine.index==1
        window.floating.previous.click(); wait_for(lambda:window.engine.index==0 and window.engine.current_loaded)
        report['previous_sentence']=window.engine.index==0
        report['navigation_stayed_paused']=window.engine.paused
        floating.speed.setValue(15); report['speed']=window.engine.player.playbackRate()
        hotkey(2); wait_for(lambda:window.engine.state=='playing')
        report['resume']=True
        avail=window.screen().availableGeometry()
        target_w=min(640, max(520, avail.width()-60))
        target_h=min(610, max(585, avail.height()-60))
        floating.resize(target_w,target_h); QApplication.processEvents()
        enlarge_deadline = time.monotonic() + 1.0
        while (floating.width() <= 480 or floating.height() <= 580) and time.monotonic() < enlarge_deadline:
            loop = QEventLoop(); QTimer.singleShot(25, loop.quit); loop.exec()
        enlarged_w, enlarged_h = floating.width(), floating.height()
        report['floating_enlarges']=enlarged_w>480 and enlarged_h>580
        large_scale=floating.content_scale
        floating.grab().save(str(output.parent/(output.stem+'-floating-large.png')))
        floating.resize(100,100); QApplication.processEvents()
        shrink_deadline = time.monotonic() + 1.0
        while (floating.width() >= enlarged_w or floating.height() >= enlarged_h or floating.content_scale >= large_scale) and time.monotonic() < shrink_deadline:
            loop = QEventLoop(); QTimer.singleShot(25, loop.quit); loop.exec()
        report['floating_shrinks']=floating.width()<enlarged_w and floating.height()<enlarged_h
        report['minimum_window_size']=[floating.width(),floating.height()]
        report['minimum_effective_text_px']=round(floating.sentence.font().pixelSize()*floating.content_scale,2)
        report['readability_floor']=report['minimum_effective_text_px']>=14
        report['floating_controls_fit']=all(floating.control_fits(control) for control in (floating.clipboard_button,floating.settings_button,floating.previous,floating.next,floating.toggle,floating.stop,floating.speed,floating.volume,floating.sentence_gap,floating.model_status))
        report['proportional_content_scaling']=floating.content_scale<large_scale
        floating.volume.setValue(37); report['volume_applied']=window.config.settings.volume==37 and abs(window.engine.audio.volume()-.37)<.01
        floating.sentence_gap.setValue(1.5); report['gap_applied']=window.config.settings.sentence_gap_seconds==1.5
        floating.grab().save(str(output.parent/(output.stem+'-floating-small.png')))
        from PySide6.QtGui import QPalette
        report['dark_palette']=QApplication.palette().color(QPalette.ColorRole.Base).lightness()<60
        if not all(report[k] for k in ('floating_enlarges','floating_shrinks','floating_controls_fit','dark_palette','proportional_content_scaling','volume_applied','gap_applied','readability_floor')):
            raise RuntimeError('悬浮窗缩放或深色主题自检失败')
        floating.resize(480,580); QApplication.processEvents()
        window.floating.grab().save(str(output.parent/(output.stem+'-floating.png')))
        window.engine.audio.setMuted(True)
        floating.settings_button.click()
        for index,name in ((0,'settings'),(1,'preview')):
            window.tabs.setCurrentIndex(index); QApplication.processEvents()
            window.grab().save(str(output.parent/(output.stem+'-'+name+'.png')))
        window.close()
        floating.showMinimized()
        if os.name == 'nt':
            wait_for(lambda: floating.isMinimized() and floating.isVisible())
            user.IsIconic.argtypes = [wintypes.HWND]
            user.IsWindowVisible.argtypes = [wintypes.HWND]
            hwnd = int(floating.winId())
            position = window.engine.player.position()
            wait_for(lambda: window.engine.player.position() > position)
            report['keeps_taskbar_window'] = bool(user.IsIconic(hwnd) and user.IsWindowVisible(hwnd))
            report['minimized_during_playback'] = window.engine.active and not window.engine.paused
            user.PostMessageW(hwnd, 0x0112, 0xF120, 0)  # WM_SYSCOMMAND / SC_RESTORE
            wait_for(lambda: floating.isVisible() and not floating.isMinimized())
            report['restore_player'] = floating.isVisible() and not floating.isMinimized()
        else:
            QApplication.processEvents()
            position = window.engine.player.position()
            wait_for(lambda: window.engine.player.position() > position)
            report['keeps_taskbar_window'] = floating.isVisible()
            report['minimized_during_playback'] = window.engine.active and not window.engine.paused
            floating.present()
            wait_for(lambda: floating.isVisible() and not floating.isMinimized())
            report['restore_player'] = floating.isVisible() and not floating.isMinimized()
        if not report['keeps_taskbar_window'] or not report['minimized_during_playback']:
            raise RuntimeError('悬浮窗最小化或恢复自检失败')
        window.engine.set_sentence_gap(.5)
        window.engine.player.setPosition(window.engine.player.duration()-40)
        wait_for(lambda:window.engine.gap_pending)
        gap_started=time.monotonic()
        wait_for(lambda:not window.engine.gap_pending and window.engine.current_loaded)
        report['gap_elapsed_seconds']=round(time.monotonic()-gap_started,2)
        report['sentence_gap_timing']=.4<=report['gap_elapsed_seconds']<1.5
        if not report['sentence_gap_timing']: raise RuntimeError('句间停顿计时未通过')
        hotkey(3); wait_for(lambda:not window.engine.active)
        report['stop']=window.engine.player.source().isEmpty()
        # Exercise the occupied-chord callback without sending keys to any app.
        if os.name == 'nt' and window.native.hook:
            native=window.native; key=next(iter(native.fallback_keys))
            data=native.keyboard_data(key,0,0,0,0)
            original=native.user.GetAsyncKeyState
            try:
                native.user.GetAsyncKeyState=lambda vk:0x8000 if vk in (0x11,0x12) else 0
                report['compat_keydown_consumed']=native.hook_callback(0,0x100,ctypes.addressof(data))==1
                report['compat_keyup_consumed']=native.hook_callback(0,0x101,ctypes.addressof(data))==1
            finally: native.user.GetAsyncKeyState=original
            QApplication.processEvents(); window.engine.stop()
        if window.tray:
            floating.close(); QApplication.processEvents(); report['close_to_tray']=not floating.isVisible()
            window.tray.activated.emit(QSystemTrayIcon.ActivationReason.Trigger)
            report['restore_window']=floating.isVisible() and not window.isVisible()
        report['network_calls']=api.calls
        if api.calls or errors: raise RuntimeError('离线自检错误')
        report['passed']=True
    except Exception as error:
        report['error']=str(error)
    finally:
        window.quit_app()
        output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return 0 if report['passed'] else 1
