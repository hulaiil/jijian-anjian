"""全局热键：窗口最小化时也能紧急停止。"""

from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_NOREPEAT = 0x4000
MOD_CONTROL = 0x0002
VK_F8 = 0x77
VK_F9 = 0x78
VK_F10 = 0x79
VK_F12 = 0x7B

user32.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
user32.UnregisterHotKey.restype = wintypes.BOOL
user32.GetMessageW.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT)
user32.GetMessageW.restype = ctypes.c_int
user32.PostThreadMessageW.argtypes = (wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
user32.PostThreadMessageW.restype = wintypes.BOOL


class GlobalHotkey:
    """在独立线程里注册一个系统级热键（默认 F12）。"""

    def __init__(
        self,
        vk: int = VK_F12,
        modifiers: int = 0,
        label: str = "F12",
        hotkey_id: int = 1,
        callback=None,
    ):
        self.vk = vk
        self.modifiers = modifiers
        self.label = label
        self.hotkey_id = hotkey_id
        self.callback = callback
        self.registered = False
        self._ready = threading.Event()
        self._thread: threading.Thread | None = None
        self._thread_id = 0

    def start(self, timeout: float = 1.0) -> bool:
        if self._thread and self._thread.is_alive():
            return self.registered
        self._ready.clear()
        self._thread = threading.Thread(target=self._loop, name="global-hotkey", daemon=True)
        self._thread.start()
        self._ready.wait(timeout)
        return self.registered

    def stop(self) -> None:
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self._thread_id = 0
        self.registered = False

    def _loop(self) -> None:
        self._thread_id = int(kernel32.GetCurrentThreadId())
        ok = user32.RegisterHotKey(None, self.hotkey_id, self.modifiers | MOD_NOREPEAT, self.vk)
        self.registered = bool(ok)
        self._ready.set()
        if not ok:
            return

        message = wintypes.MSG()
        try:
            while True:
                ret = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
                if ret in (0, -1):
                    break
                if message.message == WM_HOTKEY and self.callback:
                    try:
                        self.callback()
                    except Exception:
                        pass
        finally:
            user32.UnregisterHotKey(None, self.hotkey_id)
            self.registered = False
