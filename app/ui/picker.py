"""全屏取点覆盖层：移动鼠标定位，单击取坐标，Esc 取消。"""

from __future__ import annotations

import tkinter as tk

from .. import win_input
from . import theme

DIM = "#0A1424"


class CoordinatePicker(tk.Toplevel):
    def __init__(self, master, on_done):
        super().__init__(master)
        self._on_done = on_done

        left, top, width, height = win_input.virtual_screen()
        if left < 0 or top < 0:  # 覆盖层放在主屏，避免负坐标定位异常
            left, top = 0, 0
            width, height = win_input.primary_screen_size()

        self.geometry(f"{width}x{height}+{left}+{top}")
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        try:
            self.attributes("-alpha", 0.55)
        except tk.TclError:
            pass

        self._width = width
        self._height = height
        self.canvas = tk.Canvas(self, bg=DIM, highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)

        # 顶部提示条
        self.canvas.create_rectangle(0, 0, width, 62, fill="#0B1526", outline="")
        self.canvas.create_rectangle(0, 60, width, 62, fill="#4F8DFF", outline="")
        self.canvas.create_text(
            width / 2,
            30,
            text="移动鼠标到目标位置，单击左键拾取坐标    ·    Esc 取消",
            fill="#FFFFFF",
            font=(theme.FONT, 13, "bold"),
        )

        # 十字准线
        self._line_h = self.canvas.create_line(0, 0, width, 0, fill="#FFFFFF", width=1)
        self._line_v = self.canvas.create_line(0, 0, 0, height, fill="#FFFFFF", width=1)
        self._label_bg = self.canvas.create_rectangle(0, 0, 0, 0, fill="#16233A", outline="#6FA5FF")
        self._label = self.canvas.create_text(
            0, 0, text="", anchor="nw", fill="#FFFFFF", font=(theme.FONT_MONO, 14, "bold")
        )

        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Button-1>", self._on_click)
        self.bind("<Escape>", lambda _e: self._close(None))
        self.bind_all("<Escape>", lambda _e: self._close(None))

        self.after(30, self._activate)
        self._on_motion_at(*win_input.get_cursor_pos())

    def _activate(self) -> None:
        try:
            self.focus_force()
            self.grab_set()
        except tk.TclError:
            pass

    # -- 交互 ------------------------------------------------------------- #
    def _on_motion(self, event) -> None:
        self._on_motion_at(event.x, event.y)

    def _on_motion_at(self, x: int, y: int) -> None:
        self.canvas.coords(self._line_h, 0, y, self._width, y)
        self.canvas.coords(self._line_v, x, 0, x, self._height)
        text = f"({x}, {y})"
        offset_x, offset_y = 16, 16
        if x > self._width - 150:
            offset_x = -110
        if y > self._height - 60:
            offset_y = -40
        self.canvas.coords(self._label, x + offset_x, y + offset_y)
        self.canvas.itemconfigure(self._label, text=text)
        bbox = self.canvas.bbox(self._label)
        if bbox:
            self.canvas.coords(self._label_bg, bbox[0] - 6, bbox[1] - 3, bbox[2] + 6, bbox[3] + 3)
            self.canvas.tag_raise(self._label)

    def _on_click(self, event) -> None:
        self._close((event.x_root, event.y_root))

    def _close(self, result) -> None:
        try:
            self.unbind_all("<Escape>")
        except tk.TclError:
            pass
        try:
            self.grab_release()
        except tk.TclError:
            pass
        callback, self._on_done = self._on_done, None
        self.destroy()
        if callback:
            callback(result)
