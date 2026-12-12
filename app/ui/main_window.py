"""主窗口：动作列表、参数面板、运行控制、日志与状态。"""

from __future__ import annotations

import os
import queue
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from .. import engine, mq_export, storage, win_input
from ..hotkey import MOD_CONTROL, VK_F8, VK_F9, VK_F10, VK_F12, GlobalHotkey
from ..models import ERROR_POLICY_OPTIONS, Action, Sequence, sample_sequence
from . import theme
from .action_dialog import ActionDialog
from .picker import CoordinatePicker

ERROR_LABELS = {label: value for value, label in ERROR_POLICY_OPTIONS}
ERROR_VALUES = {value: label for value, label in ERROR_POLICY_OPTIONS}


def _fmt_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / 1024 / 1024:.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size} B"


def _window_icon() -> str | None:
    """打包后图标随 exe 解压到 _MEIPASS，源码运行时在项目 assets 下。"""
    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "assets" / "icon.ico")
    candidates.append(storage.BASE_DIR / "assets" / "icon.ico")
    for path in candidates:
        if path.exists():
            return str(path)
    return None


class MainWindow(tk.Tk):
    def __init__(self):
        super().__init__()
        theme.apply_theme(self)
        self.title("按键序列工具 · 桌面动作面板")
        icon = _window_icon()
        if icon:
            try:
                self.iconbitmap(default=icon)
            except tk.TclError:
                pass
        screen_w, screen_h = win_input.primary_screen_size()
        width = min(1140, max(1020, screen_w - 120))
        height = min(870, max(720, screen_h - 120))
        self.geometry(f"{width}x{height}+{max(0, (screen_w - width) // 2)}+{max(0, (screen_h - height) // 2 - 20)}")
        self.minsize(1020, 720)
        self.configure(bg=theme.BG)

        storage.ensure_dirs()
        self.settings = storage.load_settings()
        self.sequence = Sequence()
        self.dirty = False
        self.events: queue.Queue = queue.Queue()
        self.runner: engine.Runner | None = None
        self.hotkeys: list[GlobalHotkey] = []
        self._hotkey_seq = 0
        self._run_state: dict[str, str] = {}
        self._edit_buttons: list[ttk.Button] = []
        self._running = False
        self._closing = False
        self._close_deadline = 0.0

        self._init_vars()
        self._build_menu()
        self._build_layout()
        self._load_initial()
        self._setup_hotkey()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(80, self._pump_events)
        self.after(200, self._tick_cursor)
        self._log("info", f"工作目录：{storage.BASE_DIR}")

    # ------------------------------------------------------------------ #
    # 变量
    # ------------------------------------------------------------------ #
    def _init_vars(self) -> None:
        s = self.settings
        self.name_var = tk.StringVar(value="未命名序列")
        self.global_delay_var = tk.StringVar(value=str(s.get("global_delay_ms", 200)))
        self.start_delay_var = tk.StringVar(value=str(s.get("start_delay_ms", 1500)))
        self.repeat_var = tk.StringVar(value=str(s.get("repeat", 1)))
        self.error_var = tk.StringVar(value=ERROR_VALUES.get(s.get("on_error", "stop"), "停止整个序列"))
        self.minimize_var = tk.BooleanVar(value=bool(s.get("minimize_on_run", False)))
        self.hotkey_var = tk.BooleanVar(value=bool(s.get("hotkey_f12", True)))

        self.status_text = tk.StringVar(value="空闲")
        self.progress_text = tk.StringVar(value="0 / 0")
        self.cursor_text = tk.StringVar(value="—")
        self.count_text = tk.StringVar(value="0 个动作")
        self.hint_text = tk.StringVar(value="")
        self.screen_text = tk.StringVar(value="")
        self.hotkey_text = tk.StringVar(value="热键 F9 开始 · F12 停止")
        self.start_key_text = tk.StringVar(value="F9")
        self.stop_key_text = tk.StringVar(value="F12")

    # ------------------------------------------------------------------ #
    # 菜单
    # ------------------------------------------------------------------ #
    def _build_menu(self) -> None:
        menubar = tk.Menu(self, tearoff=0)

        file_menu = tk.Menu(menubar, tearoff=0, font=theme.F_SMALL)
        file_menu.add_command(label="新建序列", command=self._new_sequence, accelerator="Ctrl+N")
        file_menu.add_command(label="保存序列", command=self._save, accelerator="Ctrl+S")
        file_menu.add_command(label="另存为…", command=self._save_as)
        file_menu.add_separator()
        file_menu.add_command(label="打开配置目录", command=lambda: self._open_folder(storage.CONFIG_DIR))
        file_menu.add_command(label="打开日志目录", command=lambda: self._open_folder(storage.LOG_DIR))
        file_menu.add_separator()
        file_menu.add_command(label="导出 MQ 脚本（移动版）", command=self._export_mq)
        file_menu.add_separator()
        file_menu.add_command(label="退出", command=self._on_close)
        menubar.add_cascade(label="文件", menu=file_menu)

        run_menu = tk.Menu(menubar, tearoff=0, font=theme.F_SMALL)
        run_menu.add_command(label="开始运行", command=self._start_run, accelerator="F9")
        run_menu.add_command(label="停止运行", command=self._stop_run, accelerator="F12")
        menubar.add_cascade(label="运行", menu=run_menu)

        help_menu = tk.Menu(menubar, tearoff=0, font=theme.F_SMALL)
        help_menu.add_command(label="使用说明", command=self._show_help)
        help_menu.add_command(label="关于", command=self._show_about)
        menubar.add_cascade(label="帮助", menu=help_menu)

        self.config(menu=menubar)
        self.bind_all("<Control-s>", lambda _e: self._save())
        self.bind_all("<Control-n>", lambda _e: self._new_sequence())
        self.bind_all("<F9>", lambda _e: self._start_run())
        self.bind_all("<Control-F9>", lambda _e: self._start_run())
        self.bind_all("<F12>", lambda _e: self._stop_run())
        self.bind_all("<Control-F12>", lambda _e: self._stop_run())

    # ------------------------------------------------------------------ #
    # 布局
    # ------------------------------------------------------------------ #
    def _build_layout(self) -> None:
        root = tk.Frame(self, bg=theme.BG)
        root.pack(fill="both", expand=True)

        self._build_header(root)
        self._build_statusbar(root)
        self._build_log(root)
        self._build_body(root)

    def _build_header(self, parent) -> None:
        header = tk.Frame(parent, bg=theme.BG)
        header.pack(fill="x", padx=16, pady=(14, 0))

        left = tk.Frame(header, bg=theme.BG)
        left.pack(side="left")
        tk.Label(left, text="按键序列工具", bg=theme.BG, fg=theme.TEXT, font=theme.F_TITLE).pack(anchor="w")
        tk.Label(
            left, text="屏幕取点 · 动作编排 · 一键回放", bg=theme.BG, fg=theme.MUTED, font=theme.F_SMALL
        ).pack(anchor="w")

        right = tk.Frame(header, bg=theme.BG)
        right.pack(side="right")
        self.new_btn = ttk.Button(right, text="＋ 新建空白", command=self._new_sequence)
        self.new_btn.pack(side="left", padx=(0, 14))

        tk.Label(right, text="序列名称", bg=theme.BG, fg=theme.MUTED, font=theme.F_SMALL).pack(side="left", padx=(0, 6))
        self.name_entry = ttk.Entry(right, textvariable=self.name_var, width=18)
        self.name_entry.pack(side="left")

        self.save_btn = ttk.Button(right, text="保存", command=self._save)
        self.save_btn.pack(side="left", padx=(8, 0))
        ttk.Button(right, text="另存为", command=self._save_as).pack(side="left", padx=(6, 0))

        tk.Label(right, text="打开", bg=theme.BG, fg=theme.MUTED, font=theme.F_SMALL).pack(side="left", padx=(14, 6))
        self.open_combo = ttk.Combobox(right, state="readonly", width=15)
        self.open_combo.pack(side="left")
        self.open_combo.bind("<<ComboboxSelected>>", self._on_open_selected)
        ttk.Button(right, text="刷新", style="Ghost.TButton", command=self._refresh_sequence_list).pack(
            side="left", padx=(4, 0)
        )

    def _build_body(self, parent) -> None:
        body = tk.Frame(parent, bg=theme.BG)
        body.pack(fill="both", expand=True, padx=16, pady=(12, 0))
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, minsize=326)

        self._build_actions_card(body)
        self._build_side_panel(body)

    def _build_actions_card(self, parent) -> None:
        card = theme.card(parent)
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        card.rowconfigure(1, weight=1)
        card.columnconfigure(0, weight=1)

        head = tk.Frame(card, bg=theme.CARD)
        head.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 6))
        tk.Label(head, text="动作列表", bg=theme.CARD, fg=theme.TEXT, font=(theme.FONT, 10, "bold")).pack(side="left")
        tk.Label(head, textvariable=self.count_text, bg=theme.CARD, fg=theme.MUTED, font=theme.F_SMALL).pack(
            side="left", padx=(10, 0)
        )
        tk.Label(
            head,
            text="双击编辑 · Delete 删除 · Ctrl+↑/↓ 排序",
            bg=theme.CARD,
            fg=theme.DISABLED_FG,
            font=(theme.FONT, 8),
        ).pack(side="right")

        table_wrap = tk.Frame(card, bg=theme.CARD)
        table_wrap.grid(row=1, column=0, sticky="nsew", padx=14)
        table_wrap.rowconfigure(0, weight=1)
        table_wrap.columnconfigure(0, weight=1)

        columns = ("idx", "kind", "detail", "delay", "state")
        self.tree = ttk.Treeview(table_wrap, columns=columns, show="headings", selectmode="extended")
        self.tree.heading("idx", text="#")
        self.tree.heading("kind", text="动作")
        self.tree.heading("detail", text="参数")
        self.tree.heading("delay", text="延迟(ms)")
        self.tree.heading("state", text="状态")
        self.tree.column("idx", width=44, minwidth=40, anchor="center", stretch=False)
        self.tree.column("kind", width=92, minwidth=80, anchor="w", stretch=False)
        self.tree.column("detail", width=420, minwidth=220, anchor="w")
        self.tree.column("delay", width=76, minwidth=70, anchor="center", stretch=False)
        self.tree.column("state", width=62, minwidth=56, anchor="center", stretch=False)
        self.tree.grid(row=0, column=0, sticky="nsew")

        scroll = ttk.Scrollbar(table_wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.grid(row=0, column=1, sticky="ns")

        self.tree.tag_configure("row0", background=theme.CARD)
        self.tree.tag_configure("row1", background=theme.ROW_ALT)
        self.tree.tag_configure("off0", background=theme.CARD, foreground=theme.DISABLED_FG)
        self.tree.tag_configure("off1", background=theme.ROW_ALT, foreground=theme.DISABLED_FG)
        self.tree.tag_configure("run", background=theme.ROW_RUN)
        self.tree.tag_configure("err", background=theme.ROW_ERR, foreground=theme.ERROR)

        self.tree.bind("<Double-1>", lambda _e: self._edit_action())
        self.tree.bind("<Delete>", lambda _e: self._delete_actions())
        self.tree.bind("<Control-Up>", lambda _e: self._move_action(-1))
        self.tree.bind("<Control-Down>", lambda _e: self._move_action(1))

        bar = tk.Frame(card, bg=theme.CARD)
        bar.grid(row=2, column=0, sticky="ew", padx=14, pady=(10, 4))

        add_btn = ttk.Button(bar, text="＋ 添加动作", command=self._add_action)
        add_btn.pack(side="left")
        edit_btn = ttk.Button(bar, text="编辑", command=self._edit_action)
        edit_btn.pack(side="left", padx=(8, 0))
        copy_btn = ttk.Button(bar, text="复制", command=self._duplicate_action)
        copy_btn.pack(side="left", padx=(6, 0))
        del_btn = ttk.Button(bar, text="删除", command=self._delete_actions)
        del_btn.pack(side="left", padx=(6, 0))
        clear_btn = ttk.Button(bar, text="清空动作", style="Ghost.TButton", command=self._clear_actions)
        clear_btn.pack(side="right")

        bar2 = tk.Frame(card, bg=theme.CARD)
        bar2.grid(row=3, column=0, sticky="ew", padx=14, pady=(0, 12))
        up_btn = ttk.Button(bar2, text="↑ 上移", command=lambda: self._move_action(-1))
        up_btn.pack(side="left")
        down_btn = ttk.Button(bar2, text="↓ 下移", command=lambda: self._move_action(1))
        down_btn.pack(side="left", padx=(6, 0))
        toggle_btn = ttk.Button(bar2, text="启用/禁用", command=self._toggle_enabled)
        toggle_btn.pack(side="left", padx=(6, 0))
        tk.Label(bar2, text="Ctrl / Shift 可多选", bg=theme.CARD, fg=theme.DISABLED_FG, font=(theme.FONT, 8)).pack(
            side="right"
        )

        self._edit_buttons = [add_btn, edit_btn, copy_btn, del_btn, up_btn, down_btn, toggle_btn, clear_btn]
        self._edit_buttons.append(self.new_btn)

    def _build_side_panel(self, parent) -> None:
        panel = tk.Frame(parent, bg=theme.BG)
        panel.grid(row=0, column=1, sticky="nsew")
        card = theme.card(panel)
        card.pack(fill="x")
        inner = tk.Frame(card, bg=theme.CARD)
        inner.pack(fill="x", padx=14, pady=10)
        self._section_run(inner)
        self._divider(inner)
        self._section_settings(inner)
        self._divider(inner)
        self._section_tools(inner)

    @staticmethod
    def _divider(parent) -> None:
        tk.Frame(parent, bg=theme.BORDER, height=1).pack(fill="x", pady=8)

    def _section_run(self, parent) -> None:
        head = tk.Frame(parent, bg=theme.CARD)
        head.pack(fill="x")
        tk.Label(head, text="运行控制", bg=theme.CARD, fg=theme.TEXT, font=(theme.FONT, 10, "bold")).pack(side="left")
        self.dot = tk.Label(head, text="●", bg=theme.CARD, fg=theme.MUTED, font=(theme.FONT, 11))
        self.dot.pack(side="right")
        tk.Label(head, textvariable=self.progress_text, bg=theme.CARD, fg=theme.MUTED, font=(theme.FONT, 8)).pack(
            side="right", padx=(0, 8)
        )

        self.status_label = tk.Label(
            parent, textvariable=self.status_text, bg=theme.CARD, fg=theme.TEXT, font=(theme.FONT, 12, "bold"), anchor="w"
        )
        self.status_label.pack(fill="x", pady=(4, 6))

        self.start_btn = ttk.Button(parent, text="▶  开始运行（F9）", style="Accent.TButton", command=self._start_run)
        self.start_btn.pack(fill="x")
        self.stop_btn = ttk.Button(parent, text="■  停止运行（F12）", style="Danger.TButton", command=self._stop_run)
        self.stop_btn.pack(fill="x", pady=(6, 0))
        self.stop_btn.state(["disabled"])

        opts = tk.Frame(parent, bg=theme.CARD)
        opts.pack(fill="x", pady=(8, 0))
        ttk.Checkbutton(opts, text="运行最小化", variable=self.minimize_var).pack(side="left")
        ttk.Checkbutton(opts, text="全局热键", variable=self.hotkey_var, command=self._on_hotkey_toggle).pack(side="right")

    def _section_settings(self, parent) -> None:
        tk.Label(parent, text="全局参数", bg=theme.CARD, fg=theme.TEXT, font=(theme.FONT, 10, "bold")).pack(anchor="w")

        grid = tk.Frame(parent, bg=theme.CARD)
        grid.pack(fill="x", pady=(6, 0))
        grid.columnconfigure(1, weight=1)

        def row(index, label, widget, hint=""):
            tk.Label(grid, text=label, bg=theme.CARD, fg=theme.MUTED, font=theme.F_SMALL, anchor="w").grid(
                row=index, column=0, sticky="w", pady=2
            )
            widget.grid(row=index, column=1, sticky="ew", padx=(10, 0), pady=2)
            if hint:
                tk.Label(grid, text=hint, bg=theme.CARD, fg=theme.DISABLED_FG, font=(theme.FONT, 8)).grid(
                    row=index, column=2, sticky="w", padx=(8, 0)
                )

        row(0, "全局间隔(ms)", ttk.Spinbox(grid, from_=0, to=10000, increment=50, textvariable=self.global_delay_var, width=8), "每步之间")
        row(1, "启动延迟(ms)", ttk.Spinbox(grid, from_=0, to=30000, increment=500, textvariable=self.start_delay_var, width=8), "切换窗口")
        row(2, "循环轮数", ttk.Spinbox(grid, from_=0, to=999, increment=1, textvariable=self.repeat_var, width=8), "0=无限")

        tk.Label(grid, text="出错处理", bg=theme.CARD, fg=theme.MUTED, font=theme.F_SMALL, anchor="w").grid(
            row=3, column=0, sticky="w", pady=2
        )
        self.error_combo = ttk.Combobox(
            grid, values=[label for _, label in ERROR_POLICY_OPTIONS], state="readonly", textvariable=self.error_var, width=12
        )
        self.error_combo.grid(row=3, column=1, sticky="w", padx=(10, 0), pady=2)

        tk.Label(
            parent, text="每步停顿 = 该步延迟 + 全局间隔", bg=theme.CARD, fg=theme.MUTED, font=(theme.FONT, 8)
        ).pack(anchor="w", pady=(2, 0))

    def _section_tools(self, parent) -> None:
        tk.Label(parent, text="坐标工具", bg=theme.CARD, fg=theme.TEXT, font=(theme.FONT, 10, "bold")).pack(anchor="w")

        line = tk.Frame(parent, bg=theme.CARD)
        line.pack(fill="x", pady=(4, 0))
        tk.Label(line, text="鼠标", bg=theme.CARD, fg=theme.MUTED, font=theme.F_SMALL).pack(side="left")
        tk.Label(line, textvariable=self.cursor_text, bg=theme.CARD, fg=theme.ACCENT, font=theme.F_VALUE).pack(
            side="left", padx=(8, 0)
        )

        btns = tk.Frame(parent, bg=theme.CARD)
        btns.pack(fill="x", pady=(6, 0))
        ttk.Button(btns, text="全屏取点", command=self._pick_and_copy).pack(side="left", fill="x", expand=True)
        ttk.Button(btns, text="复制坐标", command=self._copy_cursor).pack(
            side="left", fill="x", expand=True, padx=(6, 0)
        )

    def _build_log(self, parent) -> None:
        wrap = tk.Frame(parent, bg=theme.BG)
        wrap.pack(side="bottom", fill="x", padx=16, pady=(10, 0))
        card = theme.card(wrap)
        card.pack(fill="x")

        head = tk.Frame(card, bg=theme.CARD)
        head.pack(fill="x", padx=14, pady=(10, 4))
        tk.Label(head, text="运行日志", bg=theme.CARD, fg=theme.TEXT, font=(theme.FONT, 10, "bold")).pack(side="left")
        ttk.Button(head, text="清空日志", style="Ghost.TButton", command=self._clear_log).pack(side="right")
        ttk.Button(head, text="打开日志目录", style="Ghost.TButton", command=lambda: self._open_folder(storage.LOG_DIR)).pack(
            side="right", padx=(0, 6)
        )
        ttk.Button(head, text="清理缓存", style="Ghost.TButton", command=self._clean_cache).pack(
            side="right", padx=(0, 6)
        )

        text_wrap = tk.Frame(card, bg=theme.CARD)
        text_wrap.pack(fill="x", padx=14, pady=(0, 12))
        self.log_text = tk.Text(
            text_wrap,
            height=6,
            bg="#FBFCFE",
            fg=theme.TEXT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=theme.BORDER,
            font=(theme.FONT_MONO, 9),
            padx=8,
            pady=6,
            wrap="word",
            state="disabled",
        )
        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll = ttk.Scrollbar(text_wrap, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        log_scroll.pack(side="right", fill="y")

        self.log_text.tag_configure("info", foreground=theme.MUTED)
        self.log_text.tag_configure("ok", foreground=theme.OK)
        self.log_text.tag_configure("warn", foreground=theme.WARN)
        self.log_text.tag_configure("error", foreground=theme.ERROR)
        self.log_text.tag_configure("step", foreground=theme.ACCENT)

    def _build_statusbar(self, parent) -> None:
        bar = tk.Frame(parent, bg="#FFFFFF", highlightbackground=theme.BORDER, highlightthickness=1)
        bar.pack(side="bottom", fill="x")
        left = tk.Frame(bar, bg="#FFFFFF")
        left.pack(side="left", padx=14, pady=4)
        tk.Label(left, textvariable=self.hint_text, bg="#FFFFFF", fg=theme.MUTED, font=(theme.FONT, 8)).pack(side="left")

        right = tk.Frame(bar, bg="#FFFFFF")
        right.pack(side="right", padx=14, pady=4)
        left_w, left_h = win_input.primary_screen_size()
        self.screen_text.set(f"屏幕 {left_w}×{left_h}")
        tk.Label(right, textvariable=self.screen_text, bg="#FFFFFF", fg=theme.MUTED, font=(theme.FONT, 8)).pack(side="left")
        tk.Label(right, text="  |  ", bg="#FFFFFF", fg=theme.DISABLED_FG, font=(theme.FONT, 8)).pack(side="left")
        tk.Label(right, textvariable=self.hotkey_text, bg="#FFFFFF", fg=theme.DISABLED_FG, font=(theme.FONT, 8)).pack(
            side="left"
        )

    # ------------------------------------------------------------------ #
    # 数据装载与刷新
    # ------------------------------------------------------------------ #
    def _load_initial(self) -> None:
        self._refresh_sequence_list()
        names = list(self.open_combo["values"])
        last = str(self.settings.get("last_sequence") or "")
        if last and last in names:
            try:
                self._apply_sequence(storage.load_sequence(last))
                return
            except Exception as exc:
                self._log("warn", f"载入上次序列失败：{exc}")
        if names:
            try:
                self._apply_sequence(storage.load_sequence(names[0]))
                return
            except Exception as exc:
                self._log("warn", f"载入序列失败：{exc}")
        self._apply_sequence(sample_sequence())
        self._log("info", "已载入示例动作，可直接编辑，或点「清空」重新编排")

    def _apply_sequence(self, sequence: Sequence) -> None:
        self.sequence = sequence
        self.name_var.set(sequence.name)
        self._run_state.clear()
        self._refresh_tree()
        self.dirty = False
        self._set_status("idle", "空闲")
        self.progress_text.set("0 / 0")

    def _refresh_tree(self) -> None:
        selection = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        for index, action in enumerate(self.sequence.actions, start=1):
            self.tree.insert("", "end", iid=action.id, values=self._row_values(index, action))
            self._apply_tag(action.id, index)
        for item in selection:
            if self.tree.exists(item):
                self.tree.selection_add(item)

        total = len(self.sequence.actions)
        enabled = self.sequence.enabled_count
        self.count_text.set(f"{total} 个动作 · 启用 {enabled}")
        self.title(f"按键序列工具 · {self.sequence.name}{' *' if self.dirty else ''}")

    def _row_values(self, index: int, action: Action) -> tuple:
        return (
            index,
            action.type_label,
            action.summary(),
            action.delay_ms,
            "启用" if action.enabled else "禁用",
        )

    def _apply_tag(self, action_id: str, index: int) -> None:
        if not self.tree.exists(action_id):
            return
        action = self._action_by_id(action_id)
        state = self._run_state.get(action_id)
        if state == "run":
            tag = "run"
        elif state == "err":
            tag = "err"
        elif action and not action.enabled:
            tag = "off0" if index % 2 else "off1"
        else:
            tag = "row0" if index % 2 else "row1"
        self.tree.item(action_id, tags=(tag,))

    def _action_by_id(self, action_id: str) -> Action | None:
        for action in self.sequence.actions:
            if action.id == action_id:
                return action
        return None

    def _refresh_sequence_list(self) -> None:
        names = storage.list_sequences()
        self.open_combo["values"] = names
        if not names:
            self.open_combo.set("")
            self.open_combo.state(["disabled"])
            return
        self.open_combo.state(["!disabled"])
        if self.sequence.name in names:
            self.open_combo.set(self.sequence.name)
        else:
            self.open_combo.set("")

    # ------------------------------------------------------------------ #
    # 动作编辑
    # ------------------------------------------------------------------ #
    def _selected_ids(self) -> list[str]:
        return [item for item in self.tree.selection() if self.tree.exists(item)]

    def _require_selection(self) -> list[str]:
        ids = self._selected_ids()
        if not ids:
            self._flash("请先在列表中选择动作", "warn")
        return ids

    def _add_action(self) -> None:
        if self._running:
            return
        action = ActionDialog.show(self, None)
        if not action:
            return
        ids = self._selected_ids()
        if ids:
            position = self.sequence.actions.index(self._action_by_id(ids[-1])) + 1
        else:
            position = len(self.sequence.actions)
        self.sequence.actions.insert(position, action)
        self._mark_dirty()
        self._refresh_tree()
        self.tree.selection_set(action.id)
        self.tree.see(action.id)
        self._flash(f"已添加：{action.type_label}")

    def _edit_action(self) -> None:
        if self._running:
            return
        ids = self._require_selection()
        if not ids:
            return
        if len(ids) > 1:
            messagebox.showinfo("提示", "编辑动作时请只选择一条", parent=self)
            return
        action = self._action_by_id(ids[0])
        updated = ActionDialog.show(self, action)
        if not updated:
            return
        index = self.sequence.actions.index(action)
        self.sequence.actions[index] = updated
        self._mark_dirty()
        self._refresh_tree()
        self.tree.selection_set(updated.id)
        self.tree.see(updated.id)
        self._flash("已更新动作")

    def _duplicate_action(self) -> None:
        if self._running:
            return
        ids = self._require_selection()
        if not ids:
            return
        new_ids = []
        for action_id in ids:
            action = self._action_by_id(action_id)
            clone = action.clone()
            index = self.sequence.actions.index(action) + 1
            self.sequence.actions.insert(index, clone)
            new_ids.append(clone.id)
        self._mark_dirty()
        self._refresh_tree()
        self.tree.selection_set(new_ids)
        self._flash(f"已复制 {len(new_ids)} 条动作")

    def _delete_actions(self) -> None:
        if self._running:
            return
        ids = self._require_selection()
        if not ids:
            return
        if len(ids) > 1 and not messagebox.askyesno("删除动作", f"确定删除选中的 {len(ids)} 条动作？", parent=self):
            return
        self.sequence.actions = [a for a in self.sequence.actions if a.id not in ids]
        self._mark_dirty()
        self._refresh_tree()
        self._flash(f"已删除 {len(ids)} 条动作")

    def _move_action(self, offset: int) -> None:
        if self._running:
            return
        ids = self._require_selection()
        if len(ids) != 1:
            if ids:
                self._flash("排序时请只选择一条动作", "warn")
            return
        action = self._action_by_id(ids[0])
        index = self.sequence.actions.index(action)
        target = index + offset
        if target < 0 or target >= len(self.sequence.actions):
            return
        self.sequence.actions[index], self.sequence.actions[target] = (
            self.sequence.actions[target],
            self.sequence.actions[index],
        )
        self._mark_dirty()
        self._refresh_tree()
        self.tree.selection_set(action.id)
        self.tree.see(action.id)

    def _toggle_enabled(self) -> None:
        if self._running:
            return
        ids = self._require_selection()
        if not ids:
            return
        for action_id in ids:
            action = self._action_by_id(action_id)
            action.enabled = not action.enabled
        self._mark_dirty()
        self._refresh_tree()
        self.tree.selection_set(ids)

    def _clear_actions(self) -> None:
        if self._running:
            return
        if not self.sequence.actions:
            return
        if not messagebox.askyesno("清空动作", "确定清空当前序列的所有动作？此操作可通过重新载入序列撤销。", parent=self):
            return
        self.sequence.actions.clear()
        self._mark_dirty()
        self._refresh_tree()
        self._flash("已清空动作列表", "warn")

    # ------------------------------------------------------------------ #
    # 序列存取
    # ------------------------------------------------------------------ #
    def _mark_dirty(self) -> None:
        self.dirty = True
        self.title(f"按键序列工具 · {self.sequence.name} *")

    def _confirm_discard(self) -> bool:
        if not self.dirty:
            return True
        answer = messagebox.askyesnocancel("未保存的修改", "当前序列有未保存的修改，是否先保存？", parent=self)
        if answer is None:
            return False
        if answer:
            return self._save()
        return True

    def _new_sequence(self) -> None:
        if self._running:
            return
        if not self._confirm_discard():
            return
        self._apply_sequence(Sequence(name="未命名序列"))
        self.name_var.set("未命名序列")
        self.dirty = False
        self.title("按键序列工具 · 未命名序列")
        self.open_combo.set("")
        self.progress_text.set("0 / 0")
        self.tree.focus_set()
        self._flash("已新建空白序列，点「＋ 添加动作」开始编排", "info")

    def _save(self) -> bool:
        name = self.name_var.get().strip()
        if not name:
            messagebox.showwarning("缺少名称", "请先填写序列名称", parent=self)
            return False
        self.sequence.name = storage.safe_name(name)
        self.name_var.set(self.sequence.name)
        try:
            path = storage.save_sequence(self.sequence)
        except Exception as exc:
            messagebox.showerror("保存失败", str(exc), parent=self)
            return False
        self.dirty = False
        self.title(f"按键序列工具 · {self.sequence.name}")
        self._refresh_sequence_list()
        self.open_combo.set(self.sequence.name)
        self._flash(f"已保存到 config/sequences/{path.name}", "ok")
        return True

    def _save_as(self) -> None:
        name = simpledialog.askstring("另存为", "新的序列名称：", initialvalue=self.name_var.get(), parent=self)
        if not name:
            return
        self.name_var.set(name)
        if self._save():
            self._flash(f"已另存为「{self.sequence.name}」", "ok")

    def _on_open_selected(self, _event=None) -> None:
        name = self.open_combo.get()
        if not name or name not in list(self.open_combo["values"]):
            return
        if self._running:
            messagebox.showinfo("提示", "请先停止当前运行", parent=self)
            return
        if not self._confirm_discard():
            self.open_combo.set(self.sequence.name)
            return
        try:
            sequence = storage.load_sequence(name)
        except Exception as exc:
            messagebox.showerror("载入失败", str(exc), parent=self)
            return
        self._apply_sequence(sequence)
        self.open_combo.set(sequence.name)
        self._log("ok", f"已载入序列「{sequence.name}」，共 {len(sequence.actions)} 个动作")

    # ------------------------------------------------------------------ #
    # 运行
    # ------------------------------------------------------------------ #
    def _collect_run_settings(self) -> engine.RunSettings:
        def parse_int(raw: str, label: str, low: int, high: int) -> int:
            try:
                value = int(str(raw).strip())
            except ValueError:
                raise ValueError(f"「{label}」需要填写整数")
            if value < low or value > high:
                raise ValueError(f"「{label}」需要在 {low} ~ {high} 之间")
            return value

        settings = engine.RunSettings(
            global_delay_ms=parse_int(self.global_delay_var.get(), "全局间隔", 0, 10000),
            start_delay_ms=parse_int(self.start_delay_var.get(), "启动延迟", 0, 30000),
            repeat=parse_int(self.repeat_var.get(), "循环轮数", 0, 999),
            on_error=ERROR_LABELS.get(self.error_var.get(), "stop"),
        )
        return settings

    def _save_settings(self, settings: engine.RunSettings | None = None) -> None:
        payload = {
            "global_delay_ms": int(self.global_delay_var.get() or 0),
            "start_delay_ms": int(self.start_delay_var.get() or 0),
            "repeat": int(self.repeat_var.get() or 0),
            "on_error": ERROR_LABELS.get(self.error_var.get(), "stop"),
            "last_sequence": self.sequence.name,
            "minimize_on_run": bool(self.minimize_var.get()),
            "hotkey_f12": bool(self.hotkey_var.get()),
        }
        if settings:
            payload.update(
                {
                    "global_delay_ms": settings.global_delay_ms,
                    "start_delay_ms": settings.start_delay_ms,
                    "repeat": settings.repeat,
                    "on_error": settings.on_error,
                }
            )
        try:
            storage.save_settings(payload)
            self.settings = payload
        except Exception:
            pass

    def _start_run(self) -> None:
        if self._running:
            return
        if self.sequence.enabled_count == 0:
            messagebox.showwarning("没有可执行的动作", "动作列表为空或全部为禁用状态，请先添加动作。", parent=self)
            return
        try:
            settings = self._collect_run_settings()
        except ValueError as exc:
            messagebox.showwarning("参数有误", str(exc), parent=self)
            return

        self._save_settings(settings)
        self._run_state.clear()
        self._refresh_tree()
        self.tree.selection_remove(*self.tree.selection())
        self._set_running(True)
        self.progress_text.set(f"0 / {self.sequence.enabled_count * max(1, settings.repeat)}")
        self._log("step", f"▶ 开始运行「{self.sequence.name}」")
        if self.minimize_var.get():
            self.iconify()

        self.runner = engine.Runner(self.sequence.actions, settings, self.events)
        self.runner.start()

    def _stop_run(self) -> None:
        if self.runner and self.runner.alive:
            self.runner.stop()
            self._set_status("stopping", "正在停止…")
            self._log("warn", "已发出停止指令")

    def _set_running(self, running: bool) -> None:
        self._running = running
        for button in self._edit_buttons:
            button.state(["disabled"] if running else ["!disabled"])
        self.start_btn.state(["disabled"] if running else ["!disabled"])
        self.stop_btn.state(["!disabled"] if running else ["disabled"])
        self.name_entry.state(["disabled"] if running else ["!disabled"])

    def _set_status(self, state: str, detail: str = "") -> None:
        palette = {
            "idle": (theme.MUTED, "空闲"),
            "running": (theme.ACCENT, "运行中"),
            "stopping": (theme.WARN, "正在停止"),
            "stopped": (theme.MUTED, "已停止"),
            "done": (theme.OK, "已完成"),
            "warning": (theme.WARN, "完成（有失败步骤）"),
            "error": (theme.ERROR, "运行出错"),
        }
        color, label = palette.get(state, (theme.MUTED, state))
        show_detail = state in ("done", "warning", "error") and detail
        self.dot.configure(fg=color)
        self.status_label.configure(fg=theme.TEXT if state == "idle" else color)
        self.status_text.set(detail if show_detail else label)
        self.hint_text.set(f"{label} · {detail}" if detail and detail != label else label)

    def _pump_events(self) -> None:
        try:
            while True:
                event = self.events.get_nowait()
                self._handle_event(event)
        except queue.Empty:
            pass
        self.after(80, self._pump_events)

    def _handle_event(self, event: tuple) -> None:
        kind = event[0]
        if kind == "log":
            self._log(event[1], event[2])
        elif kind == "state":
            self._set_status(event[1], event[2] if len(event) > 2 else "")
        elif kind == "step":
            action_id, status = event[1], event[2]
            self._run_state[action_id] = "run" if status == "running" else "err" if status == "error" else ""
            index = next((i for i, a in enumerate(self.sequence.actions, start=1) if a.id == action_id), 1)
            self._apply_tag(action_id, index)
            if self.tree.exists(action_id) and status == "running":
                self.tree.see(action_id)
        elif kind == "progress":
            done, total, round_no = event[1], event[2], event[3]
            self.progress_text.set(f"{done} / {total}   第 {round_no} 轮")
        elif kind == "finish":
            self._on_finish(event[1], event[2])
        elif kind == "hotkey_start":
            self._start_run()
        elif kind in ("hotkey_stop", "hotkey"):
            self._stop_run()

    def _on_finish(self, reason: str, elapsed: float) -> None:
        self._set_running(False)
        self.runner = None
        if self._closing:
            return
        if self.state() == "iconic":
            self.deiconify()
        self.lift()
        if reason == "done":
            self._log("ok", f"序列执行结束，用时 {elapsed:.2f} 秒")
        elif reason == "stopped":
            self._log("warn", "序列已停止")
        self.after(2500, self._clear_run_marks)

    def _clear_run_marks(self) -> None:
        if self._running:
            return
        self._run_state.clear()
        self._refresh_tree()

    # ------------------------------------------------------------------ #
    # 工具与日志
    # ------------------------------------------------------------------ #
    def _pick_and_copy(self) -> None:
        def done(result):
            if not result:
                self.lift()
                return
            x, y = result
            self._copy_to_clipboard(f"{x}, {y}")
            self.cursor_text.set(f"{x}, {y}")
            self.lift()
            self.focus_force()
            self._flash(f"已拾取坐标 ({x}, {y})，并复制到剪贴板", "ok")

        CoordinatePicker(self, done)

    def _copy_cursor(self) -> None:
        try:
            x, y = win_input.get_cursor_pos()
        except Exception as exc:
            self._flash(f"读取鼠标坐标失败：{exc}", "error")
            return
        self._copy_to_clipboard(f"{x}, {y}")
        self.cursor_text.set(f"{x}, {y}")
        self._flash(f"已复制当前坐标 ({x}, {y})", "ok")

    def _copy_to_clipboard(self, text: str) -> None:
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
        except tk.TclError:
            pass

    def _tick_cursor(self) -> None:
        try:
            x, y = win_input.get_cursor_pos()
            self.cursor_text.set(f"{x}, {y}")
        except Exception:
            pass
        self.after(160, self._tick_cursor)

    def _log(self, level: str, text: str) -> None:
        if not hasattr(self, "log_text"):
            return
        stamp = time.strftime("%H:%M:%S")
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"{stamp}  {text}\n", level)
        total = int(self.log_text.index("end-1c").split(".")[0])
        if total > 400:
            self.log_text.delete("1.0", f"{total - 400}.0")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _clean_cache(self) -> None:
        """清理运行日志与临时解压残留，不动序列 / 设置 / 导出脚本。"""
        stats = storage.cache_stats()
        log_count, log_bytes = stats["logs"]
        temp_count, temp_bytes = stats["temp"]
        total = log_bytes + temp_bytes
        if total == 0:
            self._flash("没有可清理的缓存", "info")
            return

        detail = (
            f"运行日志：{log_count} 个（{_fmt_size(log_bytes)}）\n"
            f"临时解压残留：{temp_count} 个（{_fmt_size(temp_bytes)}）"
        )
        if not messagebox.askyesno(
            "清理缓存",
            f"将清理以下内容：\n\n{detail}\n\n"
            "不会删除你的动作序列、设置和导出的脚本。\n\n确定清理吗？",
            parent=self,
        ):
            return

        freed, removed = storage.clean_cache()
        if removed == 0:
            self._flash("清理失败：文件可能正被占用", "warn")
            return
        self._flash(f"已清理 {removed} 项，释放 {_fmt_size(freed)}", "ok")
        self._log("ok", f"已清理缓存 {removed} 项，释放 {_fmt_size(freed)}")

    def _flash(self, message: str, level: str = "info") -> None:
        self._log(level, message)
        self.hint_text.set(message)
        self.after(3200, lambda: self.hint_text.set("") if self.hint_text.get() == message else None)

    def _open_folder(self, folder) -> None:
        try:
            os.startfile(folder)  # type: ignore[attr-defined]
        except Exception as exc:
            self._flash(f"打开目录失败：{exc}", "warn")

    def _export_mq(self) -> None:
        try:
            settings = self._collect_run_settings()
        except ValueError:
            settings = engine.RunSettings()
        try:
            path, warnings = mq_export.export_script(
                self.sequence, storage.EXPORT_DIR, settings.global_delay_ms, settings.repeat
            )
        except Exception as exc:
            messagebox.showerror("导出失败", str(exc), parent=self)
            return
        self._log("ok", f"已导出 MQ 脚本：exports/{path.name}")
        for warning in warnings:
            self._log("warn", warning)
        detail = "\n".join(f"· {w}" for w in warnings) if warnings else "无兼容性提示。"
        messagebox.showinfo(
            "导出完成",
            f"已生成按键精灵移动版脚本：\n{path}\n\n{detail}\n\n提示：坐标来自桌面取点，导入手机端后需按设备分辨率重新取点。",
            parent=self,
        )

    START_HOTKEYS = [(0, VK_F9, "F9"), (MOD_CONTROL, VK_F9, "Ctrl+F9"), (0, VK_F8, "F8")]
    STOP_HOTKEYS = [(0, VK_F12, "F12"), (MOD_CONTROL, VK_F12, "Ctrl+F12"), (0, VK_F10, "F10")]

    def _setup_hotkey(self) -> None:
        for hotkey in self.hotkeys:
            try:
                hotkey.stop()
            except Exception:
                pass
        self.hotkeys = []

        start_labels: list[str] = []
        stop_labels: list[str] = []
        if self.hotkey_var.get():
            start_labels = self._register_hotkeys(self.START_HOTKEYS, "hotkey_start", 2)
            stop_labels = self._register_hotkeys(self.STOP_HOTKEYS, "hotkey_stop", 2)

        self.start_key_text.set(" / ".join(start_labels) if start_labels else "F9")
        self.stop_key_text.set(" / ".join(stop_labels) if stop_labels else "F12")
        self.start_btn.configure(text=f"▶  开始运行（{self.start_key_text.get()}）")
        self.stop_btn.configure(text=f"■  停止运行（{self.stop_key_text.get()}）")
        self.hotkey_text.set(f"热键 {self.start_key_text.get()} 开始 · {self.stop_key_text.get()} 停止")

        if not self.hotkey_var.get():
            return
        if start_labels and stop_labels:
            self._log("info", f"全局热键就绪：{self.start_key_text.get()} 开始，{self.stop_key_text.get()} 停止")
        else:
            missing = []
            if not start_labels:
                missing.append("开始")
            if not stop_labels:
                missing.append("停止")
            self._log("warn", f"全局热键注册失败（{'、'.join(missing)}），可改用窗口内 F9 / F12 或按钮")

    def _register_hotkeys(self, candidates, event_kind: str, max_ok: int = 2) -> list[str]:
        labels: list[str] = []
        for modifiers, vk, label in candidates:
            if len(labels) >= max_ok:
                break
            self._hotkey_seq += 1
            hotkey = GlobalHotkey(
                vk=vk,
                modifiers=modifiers,
                label=label,
                hotkey_id=self._hotkey_seq,
                callback=lambda kind=event_kind: self.events.put((kind,)),
            )
            if hotkey.start():
                self.hotkeys.append(hotkey)
                labels.append(label)
            else:
                hotkey.stop()
        return labels

    def _on_hotkey_toggle(self) -> None:
        self._setup_hotkey()
        if not self.hotkey_var.get():
            self._flash("已关闭全局热键", "info")
        elif self.hotkeys:
            self._flash(f"全局热键已启用：{self.start_key_text.get()} 开始，{self.stop_key_text.get()} 停止", "info")
        else:
            self._flash("全局热键不可用，请改用窗口内 F9 / F12 或按钮", "warn")

    def _show_help(self) -> None:
        start_key = self.start_key_text.get()
        stop_key = self.stop_key_text.get()
        messagebox.showinfo(
            "使用说明",
            "1. 添加动作：点「＋ 添加动作」，选择类型后填写参数。\n"
            "   鼠标类动作可点「屏幕取点」，在全屏覆盖层上单击目标位置。\n"
            "2. 键盘动作在弹窗里点「录制」，按一下想要的组合键即可填入。\n"
            "3. 每步「执行后延迟」与「全局间隔」相加，才是这一步之后真正停顿的时间。\n"
            f"4. 点「开始运行」或按 {start_key} 开始；按 {stop_key} 随时停止（窗口最小化也有效）。\n"
            "5. 「＋ 新建空白」一键得到空列表（Ctrl+N）；「清空动作」只清动作、保留序列名。\n"
            "6. 序列保存在 config/sequences/，日志在 logs/，MQ 脚本导出到 exports/。\n"
            "7. 全局热键若被其他软件占用会自动换用备用键，结果会写进日志。",
            parent=self,
        )

    def _show_about(self) -> None:
        messagebox.showinfo(
            "关于",
            "按键序列工具 v1.0\n\n"
            "基于 Python + Tkinter 的桌面动作编排面板，纯 ctypes 调用系统输入 API，无第三方依赖。\n"
            f"项目目录：{storage.BASE_DIR}",
            parent=self,
        )

    def _on_close(self) -> None:
        if self._closing:
            return
        if not self._confirm_discard():
            return
        if self._running:
            if not messagebox.askyesno("正在运行", "序列正在运行，确定停止并退出？", parent=self):
                return
            if self.runner:
                self.runner.stop()
            self._closing = True
            self._close_deadline = time.time() + 3.0
            self.withdraw()
            self.after(80, self._wait_close)
            return
        self._finalize_close()

    def _wait_close(self) -> None:
        """等执行线程收尾；最多 3 秒，之后强制结束，避免留下后台进程。"""
        if self._running and time.time() < self._close_deadline:
            self.after(80, self._wait_close)
            return
        self._finalize_close()

    def _finalize_close(self) -> None:
        self._closing = True
        try:
            self._save_settings()
        except Exception:
            pass
        if self.hotkeys:
            for hotkey in self.hotkeys:
                try:
                    hotkey.stop()
                except Exception:
                    pass
            self.hotkeys = []
        try:
            self.destroy()
        except tk.TclError:
            pass


def run_app() -> None:
    app = MainWindow()
    app.mainloop()
