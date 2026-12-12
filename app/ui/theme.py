"""统一的界面配色与 ttk 样式。"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

BG = "#F4F6FA"
CARD = "#FFFFFF"
BORDER = "#DCE2EC"
TEXT = "#1B2430"
MUTED = "#6B7A8D"
ACCENT = "#2F6FED"
ACCENT_DARK = "#2559C9"
ACCENT_SOFT = "#E8F0FF"
OK = "#1E9E6A"
WARN = "#C07615"
ERROR = "#D64545"
ROW_ALT = "#FAFBFD"
ROW_RUN = "#FFF3D4"
ROW_ERR = "#FDECEC"
DISABLED_FG = "#AEB8C6"

FONT = "Microsoft YaHei UI"
FONT_MONO = "Consolas"

F_SMALL = (FONT, 9)
F_BASE = (FONT, 10)
F_BOLD = (FONT, 9, "bold")
F_TITLE = (FONT, 16, "bold")
F_SUB = (FONT, 9)
F_VALUE = (FONT_MONO, 12, "bold")


def card(parent, **kwargs) -> tk.Frame:
    """带 1px 描边的白色卡片容器。"""
    return tk.Frame(
        parent,
        bg=CARD,
        bd=0,
        highlightbackground=BORDER,
        highlightcolor=BORDER,
        highlightthickness=1,
        **kwargs,
    )


def apply_theme(root: tk.Misc) -> ttk.Style:
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    root.option_add("*Font", F_BASE)
    root.option_add("*TCombobox*Listbox.font", F_BASE)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", "#FFFFFF")

    style.configure(".", font=F_BASE, background=BG, foreground=TEXT)
    style.configure("TFrame", background=BG)
    style.configure("Card.TFrame", background=CARD)
    style.configure("Line.TFrame", background=BORDER)

    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Card.TLabel", background=CARD, foreground=TEXT)
    style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=F_SMALL)
    style.configure("CardMuted.TLabel", background=CARD, foreground=MUTED, font=F_SMALL)
    style.configure("Title.TLabel", background=BG, foreground=TEXT, font=F_TITLE)
    style.configure("Sub.TLabel", background=BG, foreground=MUTED, font=F_SUB)
    style.configure("Section.TLabel", background=CARD, foreground=TEXT, font=(FONT, 10, "bold"))
    style.configure("Value.TLabel", background=CARD, foreground=ACCENT, font=F_VALUE)

    # 按钮
    style.configure(
        "TButton",
        background="#F5F7FB",
        foreground=TEXT,
        bordercolor="#D7DEEA",
        focusthickness=0,
        relief="flat",
        padding=(10, 5),
        font=F_SMALL,
    )
    style.map(
        "TButton",
        background=[("active", "#E9EFF8"), ("pressed", "#DDE5F2"), ("disabled", "#F5F7FA")],
        foreground=[("disabled", DISABLED_FG)],
        bordercolor=[("active", "#C3CEE0")],
    )
    style.configure(
        "Accent.TButton",
        background=ACCENT,
        foreground="#FFFFFF",
        bordercolor=ACCENT,
        relief="flat",
        padding=(14, 8),
        font=(FONT, 10, "bold"),
    )
    style.map(
        "Accent.TButton",
        background=[("active", ACCENT_DARK), ("pressed", "#1F4CC0"), ("disabled", "#AFC4EE")],
        foreground=[("disabled", "#F2F5FB")],
        bordercolor=[("disabled", "#AFC4EE")],
    )
    style.configure(
        "Danger.TButton",
        background="#FFFFFF",
        foreground=ERROR,
        bordercolor="#E7C3C3",
        relief="flat",
        padding=(14, 8),
        font=(FONT, 10, "bold"),
    )
    style.map(
        "Danger.TButton",
        background=[("active", "#FDECEC"), ("pressed", "#F9DCDC"), ("disabled", "#F7F8FA")],
        foreground=[("disabled", DISABLED_FG)],
    )
    style.configure("Ghost.TButton", background=CARD, bordercolor=CARD, foreground=MUTED, padding=(6, 3), font=F_SMALL)
    style.map("Ghost.TButton", background=[("active", "#F1F4F9")], foreground=[("active", TEXT)])

    # 输入控件
    style.configure(
        "TEntry",
        fieldbackground="#FFFFFF",
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        padding=5,
        insertcolor=TEXT,
    )
    style.map("TEntry", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)])
    style.configure(
        "TSpinbox",
        fieldbackground="#FFFFFF",
        bordercolor=BORDER,
        arrowcolor=MUTED,
        padding=4,
        arrowsize=12,
    )
    style.map("TSpinbox", bordercolor=[("focus", ACCENT)], lightcolor=[("focus", ACCENT)])
    style.configure(
        "TCombobox",
        fieldbackground="#FFFFFF",
        bordercolor=BORDER,
        arrowcolor=MUTED,
        padding=4,
        relief="flat",
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", "#FFFFFF")],
        bordercolor=[("focus", ACCENT)],
        lightcolor=[("focus", ACCENT)],
    )
    style.configure("TCheckbutton", background=CARD, foreground=TEXT, font=F_SMALL, focuscolor=CARD)
    style.map("TCheckbutton", background=[("active", CARD)], foreground=[("disabled", DISABLED_FG)])

    # 表格
    style.configure(
        "Treeview",
        background=CARD,
        fieldbackground=CARD,
        foreground=TEXT,
        rowheight=28,
        borderwidth=0,
        relief="flat",
        font=F_SMALL,
    )
    style.configure(
        "Treeview.Heading",
        background="#EEF2F8",
        foreground=MUTED,
        relief="flat",
        borderwidth=0,
        padding=(6, 6),
        font=F_BOLD,
    )
    style.map("Treeview.Heading", background=[("active", "#E5EBF4")])
    style.map("Treeview", background=[("selected", ACCENT_SOFT)], foreground=[("selected", TEXT)])
    style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])

    # 滚动条
    style.configure(
        "Vertical.TScrollbar",
        background="#D6DDE8",
        troughcolor=CARD,
        bordercolor=CARD,
        arrowcolor=MUTED,
        width=10,
        relief="flat",
    )
    style.map("Vertical.TScrollbar", background=[("active", "#BFC9D8")])
    style.configure("TSeparator", background=BORDER)
    return style
