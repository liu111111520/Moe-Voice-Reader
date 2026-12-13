from __future__ import annotations

import ctypes
import os
from pathlib import Path

from PySide6.QtCore import QAbstractNativeEventFilter, QDir, QLockFile, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket

if os.name == "nt":
    from ctypes import wintypes

WM_HOTKEY = 0x0312
MODIFIERS = 0x0001 | 0x0002 | 0x4000
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040


def show_topmost(window):
    if os.name == "nt":
        set_position = ctypes.WinDLL("user32").SetWindowPos
        set_position.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, wintypes.UINT]
        set_position.restype = wintypes.BOOL
        flags = SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_SHOWWINDOW
        if set_position(int(window.winId()), HWND_TOPMOST, 0, 0, 0, 0, flags):
            return
    window.raise_()


class NativeControls(QAbstractNativeEventFilter):
    def __init__(self, window, read, pause, stop, *, show=None, register_hotkeys=True):
        super().__init__()
        self.window = window
        self.callbacks = {1: read, 2: pause, 3: stop} if register_hotkeys else {}
        self.show = show
        self.registered = []
        self.conflicts = []
        self.fallback = []
        self.unavailable = []
        self.hook = None
        self.consumed = set()
        self.user = ctypes.WinDLL("user32", use_last_error=True) if os.name == "nt" else None
        if self.user:
            self.user.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
            self.user.RegisterHotKey.restype = wintypes.BOOL
            self.user.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
            self.user.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
            self.user.RegisterWindowMessageW.restype = wintypes.UINT
            self.show_message = self.user.RegisterWindowMessageW("FishDesktopReader.Show.v1")
            if register_hotkeys:
                for identifier, letter in ((1, "R"), (2, "P"), (3, "S")):
                    if self.user.RegisterHotKey(int(window.winId()), identifier, MODIFIERS, ord(letter)): self.registered.append(identifier)
                    else: self.conflicts.append(f"Ctrl+Alt+{letter}")
            if self.conflicts:
                self._install_fallback()

    def _install_fallback(self):
        # Official Windows low-level hotkey handling, only for occupied chords.
        # No text recording, clipboard access, or injection into other apps.
        class KeyboardData(ctypes.Structure):
            _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
                        ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]
        self.keyboard_data = KeyboardData
        self.fallback_keys = {ord(letter): identifier for identifier, letter in ((1,"R"),(2,"P"),(3,"S")) if f"Ctrl+Alt+{letter}" in self.conflicts}
        callback_type = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        self.user.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        self.user.CallNextHookEx.restype = ctypes.c_ssize_t
        self.user.GetAsyncKeyState.argtypes = [ctypes.c_int]
        self.user.GetAsyncKeyState.restype = ctypes.c_short
        def process(code, message, pointer):
            if code >= 0:
                key = ctypes.cast(pointer, ctypes.POINTER(KeyboardData)).contents.vkCode
                down = message in (0x100, 0x104)
                up = message in (0x101, 0x105)
                if up and key in self.consumed:
                    self.consumed.discard(key); return 1
                if down and key in self.fallback_keys:
                    held = lambda vk: bool(self.user.GetAsyncKeyState(vk) & 0x8000)
                    if key in self.consumed: return 1
                    if held(0x11) and held(0x12) and not any(held(vk) for vk in (0x10,0x5b,0x5c)):
                        self.consumed.add(key)
                        QTimer.singleShot(0,self.callbacks[self.fallback_keys[key]])
                        return 1
            return self.user.CallNextHookEx(None,code,message,pointer)
        self.hook_callback = callback_type(process)
        self.user.SetWindowsHookExW.argtypes = [ctypes.c_int, callback_type, wintypes.HINSTANCE, wintypes.DWORD]
        self.user.SetWindowsHookExW.restype = ctypes.c_void_p
        kernel = ctypes.WinDLL("kernel32"); kernel.GetModuleHandleW.argtypes=[wintypes.LPCWSTR]; kernel.GetModuleHandleW.restype=wintypes.HMODULE
        self.hook = self.user.SetWindowsHookExW(13,self.hook_callback,kernel.GetModuleHandleW(None),0)
        if self.hook: self.fallback = list(self.conflicts)
        else: self.unavailable = list(self.conflicts)

    def nativeEventFilter(self, event_type, message):
        if self.user:
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and int(msg.wParam) in self.callbacks:
                QTimer.singleShot(0, self.callbacks[int(msg.wParam)])
                return True, 0
            if self.show and msg.message == self.show_message and msg.hWnd == int(self.window.winId()):
                QTimer.singleShot(0, self.show)
                return True, 0
        return False, 0

    def close(self):
        if self.user:
            for identifier in self.registered: self.user.UnregisterHotKey(int(self.window.winId()), identifier)
            if self.hook:
                self.user.UnhookWindowsHookEx.argtypes=[ctypes.c_void_p]
                self.user.UnhookWindowsHookEx(self.hook); self.hook=None
        self.registered.clear()


class SingleInstance:
    DEFAULT_SERVER = "MoeVoiceReader.SingleInstance.v1"

    def __init__(self, name="Local\\FishDesktopReader.v1", server_name=DEFAULT_SERVER):
        self.handle = None
        self.already_running = False
        self.server_name = server_name
        self._lock = None
        self._server = None
        if os.name == "nt":
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
            kernel.CreateMutexW.restype = wintypes.HANDLE
            self.handle = kernel.CreateMutexW(None, False, name)
            self.already_running = ctypes.get_last_error() == 183
            self.kernel = kernel
            return
        lock_path = Path(QDir.tempPath()) / f"{server_name}.lock"
        self._lock = QLockFile(str(lock_path))
        self._lock.setStaleLockTime(0)
        self.already_running = not self._lock.tryLock(100)

    def listen(self, callback):
        if os.name == "nt" or self.already_running or self._server is not None:
            return
        QLocalServer.removeServer(self.server_name)
        server = QLocalServer()
        if server.listen(self.server_name):
            def on_connection():
                while server.hasPendingConnections():
                    conn = server.nextPendingConnection()
                    if conn:
                        conn.readAll()
                        conn.close()
                        conn.deleteLater()
                QTimer.singleShot(0, callback)
            server.newConnection.connect(on_connection)
            self._server = server
        else:
            server.deleteLater()

    def close(self):
        if self.handle:
            self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            self.kernel.CloseHandle(self.handle)
            self.handle = None
        if self._server is not None:
            self._server.close()
            self._server.deleteLater()
            self._server = None
            QLocalServer.removeServer(self.server_name)
        if self._lock is not None:
            if self._lock.isLocked():
                self._lock.unlock()
            self._lock = None

    @staticmethod
    def show_existing(server_name=DEFAULT_SERVER):
        if os.name == "nt":
            user = ctypes.WinDLL("user32")
            user.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
            user.RegisterWindowMessageW.restype = wintypes.UINT
            user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user.PostMessageW(0xffff, user.RegisterWindowMessageW("FishDesktopReader.Show.v1"), 0, 0)
            return
        sock = QLocalSocket()
        sock.connectToServer(server_name)
        if sock.waitForConnected(500):
            sock.write(b"SHOW\n")
            sock.waitForBytesWritten(500)
            sock.disconnectFromServer()
        sock.deleteLater()
