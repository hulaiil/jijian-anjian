"""添加 / 编辑动作的弹窗。表单根据动作类型的字段定义自动生成。"""

from __future__ import annotations

import re
import tkinter as tk
import uuid
from tkinter import messagebox, ttk

from .. import win_input
from ..models import ACTION_SPECS, Action, default_params
from ..win_input import InputError
from . import theme
from .picker import CoordinatePicker

_KEYSYM_MAP = {
    "Return": "enter",
    "KP_Enter": "enter",
    "Escape": "esc",
    "BackSpace": "backspace",
    "Tab": "tab",
    "space": "space",
    "Delete": "delete",
    "Insert": "insert",
    "Home": "home",
    "End": "end",
    "Prior": "pageup",
    "Next": "pagedown",
    "Up": "up",
    "Down": "down",
    "Left": "left",
    "Right": "right",
    "minus": "-",
    "equal": "=",
    "bracketleft": "[",
    "bracketright": "]",
    "backslash": "\\",
    "semicolon": ";",
    "apostrophe": "'",
    "comma": ",",
    "period": ".",
    "slash": "/",
    "grave": "`",
}

_MODIFIER_KEYSYMS = {
    "Control_L": "ctrl",
    "Control_R": "ctrl",
    "Shift_L": "shift",
    "Shift_R": "shift",
    "Alt_L": "alt",
    "Alt_R": "alt",
    "Win_L": "win",
    "Win_R": "win",
}

_COORD_TYPES = {"mouse_click", "mouse_move", "mouse_drag", "mouse_hold"}


class ActionDialog(tk.Toplevel):
    def __init__(self, master, action: Action | None = None):
        super().__init__(master)
        self.withdraw()
        self.result: Action | None = None
        self._origin = action
        self._editing = action is not None
        self._action_id = action.id if action else None
        self._enabled = action.enabled if action else True

        self.type_key = action.type if action else "mouse_click"
        self._params = dict(action.params) if action else default_params(self.type_key)
        self._vars: dict[str, tk.Variable] = {}
        self._texts: dict[str, tk.Text] = {}
        self._choice_maps: dict[str, dict] = {}
        self._recording = False
        self._mods: set[str] = set()

        self.title("编辑动作" if self._editing else "添加动作")
        self.configure(bg=theme.CARD)
        self.resizable(False, False)
        self.transient(master)
        self.protocol("WM_DELETE_WINDOW", self._cancel)

        self._build()
        self._render_fields()
        self._center(master)
        self.deiconify()
        try:
            self.grab_set()
            self.focus_force()
        except tk.TclError:
            pass

    # -- 构建 ------------------------------------------------------------- #
    def _build(self) -> None:
        outer = tk.Frame(self, bg=theme.CARD, padx=20, pady=16)
        outer.pack(fill="both", expand=True)

        headline = "编辑动作" if self._editing else "添加动作"
        tk.Label(outer, text=headline, bg=theme.CARD, fg=theme.TEXT, font=(theme.FONT, 13, "bold")).pack(anchor="w")
        self.desc_label = tk.Label(
            outer, text="", bg=theme.CARD, fg=theme.MUTED, font=theme.F_SMALL, justify="left", wraplength=420
        )
        self.desc_label.pack(anchor="w", pady=(2, 0))

        type_row = tk.Frame(outer, bg=theme.CARD)
        type_row.pack(fill="x", pady=(14, 0))
        tk.Label(type_row, text="动作类型", bg=theme.CARD, fg=theme.MUTED, width=11, anchor="w", font=theme.F_SMALL).pack(
            side="left"
        )
        self._label_to_key = {spec.label: key for key, spec in ACTION_SPECS.items()}
        self.type_combo = ttk.Combobox(
            type_row,
            values=[spec.label for spec in ACTION_SPECS.values()],
            state="readonly",
            width=24,
            font=theme.F_BASE,
        )
        self.type_combo.set(ACTION_SPECS[self.type_key].label)
        self.type_combo.pack(side="left")
        self.type_combo.bind("<<ComboboxSelected>>", self._on_type_changed)

        tk.Frame(outer, bg=theme.BORDER, height=1).pack(fill="x", pady=(14, 0))

        self.form = tk.Frame(outer, bg=theme.CARD)
        self.form.pack(fill="x", pady=(10, 0))
        self.form.columnconfigure(1, weight=1)

        tk.Frame(outer, bg=theme.BORDER, height=1).pack(fill="x", pady=(14, 0))

        bottom = tk.Frame(outer, bg=theme.CARD)
        bottom.pack(fill="x", pady=(12, 0))
        tk.Label(bottom, text="执行后延迟(ms)", bg=theme.CARD, fg=theme.MUTED, width=13, anchor="w", font=theme.F_SMALL).grid(
            row=0, column=0, sticky="w"
        )
        delay_value = self._origin.delay_ms if self._origin else ACTION_SPECS[self.type_key].default_delay
        self.delay_var = tk.StringVar(value=str(delay_value))
        ttk.Spinbox(bottom, from_=0, to=600000, increment=50, textvariable=self.delay_var, width=8).grid(
            row=0, column=1, sticky="w"
        )
        tk.Label(
            bottom, text="该动作执行完后的额外停顿，实际间隔还会叠加全局间隔", bg=theme.CARD, fg=theme.MUTED, font=theme.F_SMALL
        ).grid(row=0, column=2, sticky="w", padx=(10, 0))

        tk.Label(bottom, text="备注", bg=theme.CARD, fg=theme.MUTED, width=13, anchor="w", font=theme.F_SMALL).grid(
            row=1, column=0, sticky="w", pady=(8, 0)
        )
        self.note_var = tk.StringVar(value=self._origin.note if self._origin else "")
        note_entry = ttk.Entry(bottom, textvariable=self.note_var, width=42)
        note_entry.grid(row=1, column=1, columnspan=2, sticky="ew", pady=(8, 0))
        bottom.columnconfigure(2, weight=1)

        footer = tk.Frame(outer, bg=theme.CARD)
        footer.pack(fill="x", pady=(16, 0))
        ttk.Button(footer, text="确定", style="Accent.TButton", command=self._commit).pack(side="right")
        ttk.Button(footer, text="取消", command=self._cancel).pack(side="right", padx=(0, 8))

        self.bind("<Return>", lambda _e: self._commit())
        self.bind("<Escape>", lambda _e: self._cancel())

    def _render_fields(self) -> None:
        for child in self.form.winfo_children():
            child.destroy()
        self._vars.clear()
        self._texts.clear()
        self._choice_maps.clear()

        spec = ACTION_SPECS[self.type_key]
        self.desc_label.configure(text=spec.desc)

        for row, field in enumerate(spec.fields):
            tk.Label(
                self.form, text=field.label, bg=theme.CARD, fg=theme.MUTED, width=11, anchor="w", font=theme.F_SMALL
            ).grid(row=row, column=0, sticky="w", pady=4)
            widget = self._make_widget(field)
            widget.grid(row=row, column=1, sticky="ew", pady=4)
            if field.hint:
                tk.Label(
                    self.form,
                    text=field.hint,
                    bg=theme.CARD,
                    fg=theme.MUTED,
                    font=(theme.FONT, 8),
                    anchor="w",
                ).grid(row=row, column=2, sticky="w", padx=(10, 0))

        if self.type_key in _COORD_TYPES:
            self._add_pick_row(len(spec.fields))
        self.form.columnconfigure(1, weight=1)

    def _make_widget(self, field) -> tk.Widget:
        value = self._params.get(field.key, field.default)

        if field.kind == "choice":
            mapping = {label: val for val, label in field.options}
            self._choice_maps[field.key] = mapping
            var = tk.StringVar(value=dict(field.options).get(value, field.options[0][1]))
            self._vars[field.key] = var
            return ttk.Combobox(self.form, values=[label for _, label in field.options], state="readonly", textvariable=var, width=12)

        if field.kind == "multiline":
            holder = tk.Frame(self.form, bg=theme.CARD)
            text = tk.Text(
                holder,
                height=4,
                width=36,
                wrap="word",
                bg="#FFFFFF",
                fg=theme.TEXT,
                relief="flat",
                highlightthickness=1,
                highlightbackground=theme.BORDER,
                highlightcolor=theme.ACCENT,
                font=theme.F_BASE,
                padx=6,
                pady=4,
            )
            text.insert("1.0", str(value or ""))
            text.pack(fill="both", expand=True)
            self._texts[field.key] = text
            return holder

        var = tk.StringVar(value=str(value if value is not None else ""))
        self._vars[field.key] = var

        if field.kind == "int":
            low = field.minimum if field.minimum is not None else -99999
            high = field.maximum if field.maximum is not None else 99999
            return ttk.Spinbox(self.form, from_=low, to=high, increment=1, textvariable=var, width=field.width)

        if field.kind == "key":
            holder = tk.Frame(self.form, bg=theme.CARD)
            entry = ttk.Entry(holder, textvariable=var, width=field.width)
            entry.pack(side="left", fill="x", expand=True)
            self.rec_btn = ttk.Button(holder, text="录制", width=6, command=self._start_record)
            self.rec_btn.pack(side="left", padx=(8, 0))
            return holder

        return ttk.Entry(self.form, textvariable=var, width=max(field.width, 24))

    def _add_pick_row(self, row: int) -> None:
        box = tk.Frame(self.form, bg=theme.CARD)
        box.grid(row=row, column=0, columnspan=3, sticky="w", pady=(8, 0))
        if self.type_key == "mouse_drag":
            ttk.Button(box, text="取起点", command=lambda: self._pick(("x1", "y1"))).pack(side="left")
            ttk.Button(box, text="取终点", command=lambda: self._pick(("x2", "y2"))).pack(side="left", padx=(6, 0))
        else:
            ttk.Button(box, text="屏幕取点", command=lambda: self._pick(("x", "y"))).pack(side="left")
        tk.Label(
            box, text="打开全屏覆盖层，单击目标位置即自动填入坐标", bg=theme.CARD, fg=theme.MUTED, font=theme.F_SMALL
        ).pack(side="left", padx=(10, 0))

    # -- 交互 ------------------------------------------------------------- #
    def _on_type_changed(self, _event=None) -> None:
        label = self.type_combo.get()
        new_key = self._label_to_key.get(label)
        if not new_key or new_key == self.type_key:
            return
        self.type_key = new_key
        self._params = default_params(new_key)
        self.delay_var.set(str(ACTION_SPECS[new_key].default_delay))
        self._render_fields()

    def _pick(self, keys: tuple[str, str]) -> None:
        def done(result):
            if not result:
                self.lift()
                return
            x, y = result
            for key, value in zip(keys, (x, y)):
                if key in self._vars:
                    self._vars[key].set(str(value))
            self.lift()
            self.focus_force()

        CoordinatePicker(self, done)

    def _start_record(self) -> None:
        self._recording = True
        self._mods.clear()
        self.rec_btn.configure(text="请按键…")
        self.bind("<KeyPress>", self._on_key_press)
        self.bind("<KeyRelease>", self._on_key_release)

    def _stop_record(self) -> None:
        self._recording = False
        try:
            self.unbind("<KeyPress>")
            self.unbind("<KeyRelease>")
        except tk.TclError:
            pass
        if hasattr(self, "rec_btn") and self.rec_btn.winfo_exists():
            self.rec_btn.configure(text="录制")

    def _on_key_press(self, event):
        keysym = event.keysym
        if keysym == "Escape":
            self._stop_record()
            return "break"
        if keysym in _MODIFIER_KEYSYMS:
            self._mods.add(_MODIFIER_KEYSYMS[keysym])
            return "break"

        name = self._keysym_to_name(keysym, event.char)
        if not name:
            return "break"
        order = [mod for mod in ("ctrl", "shift", "alt", "win") if mod in self._mods]
        combo = "+".join(order + [name])
        self._vars["combo"].set(combo)
        self._stop_record()
        return "break"

    def _on_key_release(self, event):
        mod = _MODIFIER_KEYSYMS.get(event.keysym)
        if mod:
            self._mods.discard(mod)
        return "break"

    @staticmethod
    def _keysym_to_name(keysym: str, char: str) -> str | None:
        if len(keysym) == 1 and keysym.isprintable():
            return keysym.lower()
        if keysym in _KEYSYM_MAP:
            return _KEYSYM_MAP[keysym]
        if re.fullmatch(r"F([1-9]|1[0-9]|2[0-4])", keysym):
            return keysym.lower()
        if char and char.isprintable() and char.strip():
            return char.lower()
        return None

    # -- 提交 ------------------------------------------------------------- #
    def _commit(self) -> None:
        spec = ACTION_SPECS[self.type_key]
        params: dict = {}

        for field in spec.fields:
            if field.kind == "multiline":
                value = self._texts[field.key].get("1.0", "end-1c")
            elif field.kind == "choice":
                label = self._vars[field.key].get()
                value = self._choice_maps[field.key].get(label, field.default)
            else:
                raw = self._vars[field.key].get().strip()
                if field.kind == "int":
                    try:
                        value = int(raw)
                    except ValueError:
                        self._warn(f"「{field.label}」需要填写整数，当前是「{raw}」")
                        return
                    if field.minimum is not None and value < field.minimum:
                        self._warn(f"「{field.label}」不能小于 {field.minimum}")
                        return
                    if field.maximum is not None and value > field.maximum:
                        self._warn(f"「{field.label}」不能大于 {field.maximum}")
                        return
                else:
                    value = raw
            params[field.key] = value

        if self.type_key == "key_press":
            try:
                params["combo"] = win_input.validate_combo(params.get("combo", ""))
            except InputError as exc:
                self._warn(str(exc))
                return
        if self.type_key == "key_hold":
            try:
                params["combo"] = win_input.validate_combo(params.get("combo", ""), allow_modifier_only=True)
            except InputError as exc:
                self._warn(str(exc))
                return
        if self.type_key == "text_input" and not params.get("text", ""):
            self._warn("文本内容不能为空")
            return
        if self.type_key == "mouse_wheel" and int(params.get("delta", 0)) == 0:
            self._warn("滚动量不能为 0")
            return

        if self.type_key in _COORD_TYPES:
            points = [("x", "y")] if self.type_key != "mouse_drag" else [("x1", "y1"), ("x2", "y2")]
            for x_key, y_key in points:
                if not win_input.point_in_screen(int(params[x_key]), int(params[y_key])):
                    if not messagebox.askyesno(
                        "坐标超出屏幕范围",
                        f"坐标 ({params[x_key]}, {params[y_key]}) 不在当前屏幕内，仍然保存吗？",
                        parent=self,
                    ):
                        return

        try:
            delay = int(self.delay_var.get())
        except ValueError:
            self._warn("「执行后延迟」需要填写整数")
            return
        if delay < 0 or delay > 600000:
            self._warn("「执行后延迟」需在 0 ~ 600000 毫秒之间")
            return

        self.result = Action(
            type=self.type_key,
            params=params,
            delay_ms=delay,
            enabled=self._enabled,
            note=self.note_var.get().strip(),
            id=self._action_id or uuid.uuid4().hex[:8],
        )
        self._stop_record()
        self.destroy()

    def _warn(self, message: str) -> None:
        messagebox.showwarning("参数有误", message, parent=self)

    def _cancel(self) -> None:
        self._stop_record()
        self.result = None
        self.destroy()

    def _center(self, master) -> None:
        self.update_idletasks()
        width = max(520, self.winfo_reqwidth())
        height = self.winfo_reqheight()
        self.geometry(f"{width}x{height}")
        self.update_idletasks()
        x = master.winfo_rootx() + (master.winfo_width() - width) // 2
        y = master.winfo_rooty() + max(40, (master.winfo_height() - height) // 3)
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    @classmethod
    def show(cls, master, action: Action | None = None) -> Action | None:
        dialog = cls(master, action)
        master.wait_window(dialog)
        return dialog.result
