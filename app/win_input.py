"""Windows 输入模拟层：鼠标、键盘、屏幕坐标（纯 ctypes，无需第三方库）。

对外只暴露 InputError 与几个动作函数，界面层和执行引擎都通过这里落到系统调用。
"""

from __future__ import annotations

import ctypes
import re
import time
from ctypes import wintypes
from dataclasses import dataclass

user32 = ctypes.WinDLL("user32", use_last_error=True)

# --------------------------------------------------------------------------- #
# 常量
# --------------------------------------------------------------------------- #
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong


class InputError(Exception):
    """输入注入失败或参数非法。"""


# --------------------------------------------------------------------------- #
# SendInput 结构体
# --------------------------------------------------------------------------- #
class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT
user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
user32.MapVirtualKeyW.restype = wintypes.UINT
user32.SetCursorPos.argtypes = (ctypes.c_int, ctypes.c_int)
user32.SetCursorPos.restype = wintypes.BOOL
user32.GetSystemMetrics.argtypes = (ctypes.c_int,)
user32.GetSystemMetrics.restype = ctypes.c_int


def _send(*inputs: INPUT) -> None:
    count = len(inputs)
    array = (INPUT * count)(*inputs)
    sent = user32.SendInput(count, array, ctypes.sizeof(INPUT))
    if sent != count:
        raise InputError("系统拒绝了输入注入，目标窗口可能是管理员权限或已锁定")


def _send_mouse(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> None:
    item = INPUT(type=INPUT_MOUSE)
    item.mi = MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)
    _send(item)


def _send_key(vk: int, flags: int, scan: int = 0) -> None:
    item = INPUT(type=INPUT_KEYBOARD)
    item.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
    _send(item)


def _scan_code(vk: int) -> int:
    try:
        return int(user32.MapVirtualKeyW(vk, 0)) & 0xFF
    except Exception:
        return 0


# --------------------------------------------------------------------------- #
# DPI 与屏幕
# --------------------------------------------------------------------------- #
def enable_dpi_awareness() -> None:
    """必须在创建 Tk 窗口前调用，保证坐标与物理像素一致。"""
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)  # PER_MONITOR_AWARE
        return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


def get_cursor_pos() -> tuple[int, int]:
    point = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(point)):
        raise InputError("读取鼠标坐标失败")
    return int(point.x), int(point.y)


def virtual_screen() -> tuple[int, int, int, int]:
    """返回虚拟桌面 (left, top, width, height)，多屏也覆盖。"""
    left = int(user32.GetSystemMetrics(SM_XVIRTUALSCREEN))
    top = int(user32.GetSystemMetrics(SM_YVIRTUALSCREEN))
    width = int(user32.GetSystemMetrics(SM_CXVIRTUALSCREEN))
    height = int(user32.GetSystemMetrics(SM_CYVIRTUALSCREEN))
    if width <= 0 or height <= 0:
        width, height = 1920, 1080
    return left, top, width, height


def primary_screen_size() -> tuple[int, int]:
    return int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))


def get_foreground_title() -> str:
    """当前前台窗口标题，用于日志里判断按键究竟发给了谁。"""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ""
    length = int(user32.GetWindowTextLengthW(hwnd))
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def point_in_screen(x: int, y: int) -> bool:
    left, top, width, height = virtual_screen()
    return left <= x < left + width and top <= y < top + height


def assert_point(x: int, y: int) -> None:
    if not point_in_screen(int(x), int(y)):
        left, top, width, height = virtual_screen()
        raise InputError(
            f"坐标 ({x}, {y}) 不在屏幕范围内（当前 {width}×{height}，起点 {left},{top}）"
        )


# --------------------------------------------------------------------------- #
# 鼠标
# --------------------------------------------------------------------------- #
_BUTTON_FLAGS = {
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}


def move_to(x: int, y: int, duration_ms: int = 0) -> None:
    x, y = int(x), int(y)
    assert_point(x, y)
    if duration_ms <= 0:
        if not user32.SetCursorPos(x, y):
            raise InputError(f"鼠标移动失败：({x}, {y})")
        return

    start_x, start_y = get_cursor_pos()
    steps = max(8, min(120, int(duration_ms / 8) + 1))
    step_delay = max(0.0, duration_ms / 1000.0 / steps)
    for index in range(1, steps + 1):
        t = index / steps
        eased = 1 - (1 - t) ** 3  # ease-out，终点更稳
        cur_x = int(round(start_x + (x - start_x) * eased))
        cur_y = int(round(start_y + (y - start_y) * eased))
        user32.SetCursorPos(cur_x, cur_y)
        if step_delay:
            time.sleep(step_delay)
    user32.SetCursorPos(x, y)


def click(x: int, y: int, button: str = "left", clicks: int = 1) -> None:
    down, up = _BUTTON_FLAGS.get(button, _BUTTON_FLAGS["left"])
    clicks = max(1, min(3, int(clicks)))
    move_to(x, y, 0)
    time.sleep(0.02)
    for _ in range(clicks):
        _send_mouse(down)
        time.sleep(0.03)
        _send_mouse(up)
        if clicks > 1:
            time.sleep(0.06)


def drag(x1: int, y1: int, x2: int, y2: int, duration_ms: int = 400) -> None:
    x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
    assert_point(x1, y1)
    assert_point(x2, y2)
    move_to(x1, y1, 0)
    time.sleep(0.05)
    _send_mouse(MOUSEEVENTF_LEFTDOWN)
    try:
        steps = max(10, min(160, int(max(duration_ms, 120) / 8)))
        step_delay = max(0.0, duration_ms / 1000.0 / steps)
        for index in range(1, steps + 1):
            t = index / steps
            user32.SetCursorPos(int(round(x1 + (x2 - x1) * t)), int(round(y1 + (y2 - y1) * t)))
            if step_delay:
                time.sleep(step_delay)
    finally:
        time.sleep(0.05)
        _send_mouse(MOUSEEVENTF_LEFTUP)


def wheel(delta: int) -> None:
    delta = int(delta)
    if delta == 0:
        return
    _send_mouse(MOUSEEVENTF_WHEEL, 0, 0, delta)


def mouse_down(x: int, y: int, button: str = "left") -> None:
    down, _ = _BUTTON_FLAGS.get(button, _BUTTON_FLAGS["left"])
    move_to(x, y, 0)
    time.sleep(0.02)
    _send_mouse(down)


def mouse_up(button: str = "left") -> None:
    _, up = _BUTTON_FLAGS.get(button, _BUTTON_FLAGS["left"])
    _send_mouse(up)


def _wait_interruptible(duration_ms: int, should_continue=None) -> bool:
    """分片等待，期间可被停止打断；返回 False 表示被打断。"""
    deadline = time.perf_counter() + max(0, duration_ms) / 1000.0
    while True:
        if should_continue and not should_continue():
            return False
        remain = deadline - time.perf_counter()
        if remain <= 0:
            return True
        time.sleep(min(remain, 0.02))


def mouse_hold(x: int, y: int, button: str = "left", duration_ms: int = 1000, should_continue=None) -> bool:
    """在坐标按住鼠标键一段时间，无论正常结束还是被中断都会松开。"""
    mouse_down(x, y, button)
    try:
        return _wait_interruptible(duration_ms, should_continue)
    finally:
        mouse_up(button)


# --------------------------------------------------------------------------- #
# 键盘
# --------------------------------------------------------------------------- #
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_LWIN = 0x5B

_MODIFIERS = {
    "ctrl": VK_CONTROL,
    "control": VK_CONTROL,
    "ctl": VK_CONTROL,
    "shift": VK_SHIFT,
    "alt": VK_MENU,
    "win": VK_LWIN,
    "meta": VK_LWIN,
    "cmd": VK_LWIN,
}

_KEYS: dict[str, int] = {
    "backspace": 0x08,
    "back": 0x08,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "pause": 0x13,
    "capslock": 0x14,
    "pageup": 0x21,
    "pgup": 0x21,
    "pagedown": 0x22,
    "pgdn": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "insert": 0x2D,
    "ins": 0x2D,
    "delete": 0x2E,
    "del": 0x2E,
    "printscreen": 0x2C,
    "prtsc": 0x2C,
    "numlock": 0x90,
    "scrolllock": 0x91,
    "apps": 0x5D,
    "menu": 0x5D,
    "numpad0": 0x60,
    "numpad1": 0x61,
    "numpad2": 0x62,
    "numpad3": 0x63,
    "numpad4": 0x64,
    "numpad5": 0x65,
    "numpad6": 0x66,
    "numpad7": 0x67,
    "numpad8": 0x68,
    "numpad9": 0x69,
    "numpad*": 0x6A,
    "numpad+": 0x6B,
    "numpad-": 0x6D,
    "numpad.": 0x6E,
    "numpad/": 0x6F,
    ";": 0xBA,
    "=": 0xBB,
    "+": 0xBB,
    "*": 0x6A,
    ",": 0xBC,
    "-": 0xBD,
    ".": 0xBE,
    "/": 0xBF,
    "`": 0xC0,
    "[": 0xDB,
    "\\": 0xDC,
    "]": 0xDD,
    "'": 0xDE,
}

# 中文别名，降低填写门槛
_ALIASES = {
    "回车": "enter",
    "确认": "enter",
    "空格": "space",
    "退格": "backspace",
    "删除": "delete",
    "制表": "tab",
    "上档": "shift",
    "换挡": "shift",
    "控制": "ctrl",
    "控制键": "ctrl",
    "方向键上": "up",
    "方向键下": "down",
    "方向键左": "left",
    "方向键右": "right",
    "上方向键": "up",
    "下方向键": "down",
    "左方向键": "left",
    "右方向键": "right",
}

_EXTENDED_VKS = {
    0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28,  # 翻页/方向
    0x2D, 0x2E, 0x2C,  # insert delete printscreen
    0x5B, 0x5C, 0x5D,  # win / apps
    0x6F, 0x90,  # numpad/ numlock
}


@dataclass
class KeyStroke:
    vk: int
    name: str
    extended: bool
    is_modifier: bool


def _normalize_key(token: str) -> KeyStroke:
    raw = token.strip().lower()
    if not raw:
        raise InputError("组合键中存在空项")
    raw = _ALIASES.get(raw, raw)

    if raw in _MODIFIERS:
        vk = _MODIFIERS[raw]
        return KeyStroke(vk, raw, False, True)

    if len(raw) == 1:
        ch = raw
        if "a" <= ch <= "z":
            vk = ord(ch.upper())
        elif "0" <= ch <= "9":
            vk = ord(ch)
        elif ch in _KEYS:
            vk = _KEYS[ch]
        else:
            raise InputError(f"无法识别的按键：{token}")
        return KeyStroke(vk, ch, vk in _EXTENDED_VKS, False)

    if raw.startswith("f") and raw[1:].isdigit() and 1 <= int(raw[1:]) <= 24:
        return KeyStroke(0x70 + int(raw[1:]) - 1, raw, False, False)

    if raw in _KEYS:
        vk = _KEYS[raw]
        return KeyStroke(vk, raw, vk in _EXTENDED_VKS, False)

    raise InputError(f"无法识别的按键：{token}")


def _expand_token(token: str) -> list[KeyStroke]:
    """把一个片段解析成按键；`00`、`123` 这类连写会拆成多个按键依次按下。"""
    token = token.strip()
    if not token:
        raise InputError("组合键中存在空项")

    try:
        return [_normalize_key(token)]
    except InputError as first_error:
        if len(token) > 1:
            singles: list[KeyStroke] = []
            for char in token:
                try:
                    singles.append(_normalize_key(char))
                except InputError:
                    raise first_error
            if all(not s.is_modifier for s in singles):
                return singles
        raise


def parse_combo(combo: str, allow_modifier_only: bool = False) -> list[KeyStroke]:
    text = (combo or "").strip()
    if not text:
        raise InputError("组合键不能为空")

    text = re.sub(r"\s+", "+", text)  # 允许用空格分隔多个按键
    if text.endswith("++"):
        parts = [p for p in text[:-2].split("+") if p.strip()] + ["+"]
    else:
        parts = [p for p in text.split("+") if p.strip()]

    strokes: list[KeyStroke] = []
    for part in parts:
        strokes.extend(_expand_token(part))

    if not allow_modifier_only and not any(not s.is_modifier for s in strokes):
        raise InputError("组合键缺少主按键，例如 ctrl+s 中的 s")
    return strokes


def _key_label(stroke: KeyStroke) -> str:
    if stroke.vk == VK_CONTROL:
        return "ctrl"
    if stroke.vk == VK_SHIFT:
        return "shift"
    if stroke.vk == VK_MENU:
        return "alt"
    if stroke.vk == VK_LWIN:
        return "win"
    return stroke.name


def validate_combo(combo: str, allow_modifier_only: bool = False) -> str:
    """校验并返回规范化后的写法，非法时抛 InputError。"""
    strokes = parse_combo(combo, allow_modifier_only=allow_modifier_only)
    if [s.vk for s in strokes] == [VK_CONTROL, VK_MENU, 0x2E]:
        raise InputError("ctrl+alt+delete 是系统保留组合键，不允许模拟")
    return "+".join(_key_label(s) for s in strokes)


def press_combo(combo: str) -> str:
    strokes = parse_combo(combo)
    mods = [s for s in strokes if s.is_modifier]
    keys = [s for s in strokes if not s.is_modifier]

    if [s.vk for s in strokes] == [VK_CONTROL, VK_MENU, 0x2E]:
        raise InputError("ctrl+alt+delete 是系统保留组合键，不允许模拟")

    for mod in mods:
        _send_key(mod.vk, 0)
    time.sleep(0.01)
    for key in keys:
        flag = KEYEVENTF_EXTENDEDKEY if key.extended else 0
        _send_key(key.vk, flag, _scan_code(key.vk))
        time.sleep(0.02)
        _send_key(key.vk, flag | KEYEVENTF_KEYUP, _scan_code(key.vk))
        time.sleep(0.01)
    for mod in reversed(mods):
        _send_key(mod.vk, KEYEVENTF_KEYUP)
    return validate_combo(combo)


def key_hold(combo: str, duration_ms: int = 1000, should_continue=None, repeat_ms: int = 30) -> bool:
    """按住按键（或组合键）一段时间，结束时一定全部松开。

    组合键里的多个主按键会同时按下，例如 w+d 表示两个键一起按住；
    也可以只按住修饰键，例如 shift。
    repeat_ms > 0 时，按住期间会按该间隔重复发送 keydown（模拟键盘连发）——
    真实键盘按住会自动连发，而 SendInput 不会，很多程序靠连发判断“仍在按住”。
    返回 False 表示等待期间被停止打断。
    """
    strokes = parse_combo(combo, allow_modifier_only=True)
    mods = [s for s in strokes if s.is_modifier]
    keys = [s for s in strokes if not s.is_modifier]

    if [s.vk for s in strokes] == [VK_CONTROL, VK_MENU, 0x2E]:
        raise InputError("ctrl+alt+delete 是系统保留组合键，不允许模拟")

    repeat_ms = max(0, int(repeat_ms))
    pressed: list[tuple[KeyStroke, int]] = []
    for mod in mods:
        _send_key(mod.vk, 0)
    try:
        for key in keys:
            flag = KEYEVENTF_EXTENDEDKEY if key.extended else 0
            _send_key(key.vk, flag, _scan_code(key.vk))
            pressed.append((key, flag))
            time.sleep(0.01)

        deadline = time.perf_counter() + max(0, duration_ms) / 1000.0
        next_repeat = time.perf_counter() + repeat_ms / 1000.0 if repeat_ms else float("inf")
        while True:
            if should_continue and not should_continue():
                return False
            now = time.perf_counter()
            if now >= next_repeat:
                for key, flag in pressed:
                    _send_key(key.vk, flag, _scan_code(key.vk))
                next_repeat = max(now, next_repeat) + repeat_ms / 1000.0
            remain = deadline - now
            if remain <= 0:
                return True
            time.sleep(min(remain, 0.01))
    finally:
        for key, flag in reversed(pressed):
            _send_key(key.vk, flag | KEYEVENTF_KEYUP, _scan_code(key.vk))
            time.sleep(0.005)
        for mod in reversed(mods):
            _send_key(mod.vk, KEYEVENTF_KEYUP)


def type_text(text: str, interval_ms: int = 12) -> int:
    count = 0
    interval = max(0, int(interval_ms)) / 1000.0
    for ch in text:
        if ch == "\n":
            _send_key(0x0D, 0, _scan_code(0x0D))
            _send_key(0x0D, KEYEVENTF_KEYUP, _scan_code(0x0D))
        else:
            code = ord(ch)
            if code > 0xFFFF:  # 超出 BMP 的字符拆成代理对
                code -= 0x10000
                high = 0xD800 + (code >> 10)
                low = 0xDC00 + (code & 0x3FF)
                for unit in (high, low):
                    _send_key(0, KEYEVENTF_UNICODE, unit)
                    _send_key(0, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, unit)
            else:
                _send_key(0, KEYEVENTF_UNICODE, code)
                _send_key(0, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, code)
        count += 1
        if interval:
            time.sleep(interval)
    return count
