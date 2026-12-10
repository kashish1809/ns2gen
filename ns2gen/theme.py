"""Colours, fonts and ttk styles for the ns2gen windows, light and dark.

GUI only (imports tkinter). Canvas code asks the Theme for colours by name, so a new
look is a change here, not in the drawing code.
"""
from __future__ import annotations

import json
import os
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

LIGHT = {
    # window
    "bg": "#eef0f3", "surface": "#ffffff", "sunken": "#e4e7ec", "border": "#cfd4db",
    "text": "#1f2328", "muted": "#667085", "accent": "#1d4ed8", "accent_hover": "#1e40af",
    "accent_text": "#ffffff", "accent_soft": "#dbe6ff", "select_bg": "#c7d8ff",
    "code_bg": "#f7f8fa", "code_fg": "#1f2328",
    # canvas
    "canvas": "#f9fafb", "grid": "#e9ecf0", "area": "#ffffff", "area_border": "#c3c8d0",
    "info": "#8a919c", "node": "#e3eefc", "node_line": "#334155", "node_text": "#0f172a",
    "pending": "#ffe08a", "link": "#4b5563", "label": "#475569", "selected": "#1d4ed8",
    "agent": "#fff3e0", "agent_line": "#e07b00", "app": "#e8f5e9", "app_line": "#2e7d32",
    "tether": "#b0b6bf", "conn": "#81c784", "range": "#a5d6a7", "cs": "#ef9a9a", "path": "#98a0aa",
    # graph window
    "plot_grid": "#e6e8eb", "plot_frame": "#8a919c",
}

DARK = {
    "bg": "#1e1f22", "surface": "#2b2d31", "sunken": "#35373c", "border": "#43464d",
    "text": "#e3e5e8", "muted": "#9aa0a8", "accent": "#4c8dff", "accent_hover": "#6ea2ff",
    "accent_text": "#ffffff", "accent_soft": "#263a5e", "select_bg": "#2f4a7a",
    "code_bg": "#232428", "code_fg": "#dcdfe4",
    "canvas": "#1a1b1e", "grid": "#26282c", "area": "#202226", "area_border": "#4a4e55",
    "info": "#7d848e", "node": "#22344d", "node_line": "#c9d3e0", "node_text": "#f1f5f9",
    "pending": "#8a6d1f", "link": "#aeb4bd", "label": "#b8c0cc", "selected": "#6ea2ff",
    "agent": "#3a2c1a", "agent_line": "#ffa94d", "app": "#1f3324", "app_line": "#69c07a",
    "tether": "#5b616a", "conn": "#4f9d5c", "range": "#3f7d4a", "cs": "#a35a5a", "path": "#7d848e",
    "plot_grid": "#2c2e33", "plot_frame": "#7d848e",
}

# nam colour names drawn on a dark canvas: the plain Tk colours are too dark to read there
DARK_NAMED = {
    "blue": "#6ea8ff", "navy": "#7b9cff", "red": "#ff6b6b", "green": "#5fd17a", "darkgreen": "#5fd17a",
    "black": "#e3e5e8", "purple": "#c792ea", "brown": "#d7a26b", "magenta": "#ff79c6",
    "orange": "#ffab40", "gray": "#b0b6bf", "grey": "#b0b6bf", "maroon": "#ff8a80",
    "darkblue": "#7b9cff", "darkred": "#ff8a80", "#d32f2f": "#ff6b6b", "#1565c0": "#6ea8ff",
    "#6a1b9a": "#c792ea", "#5d4037": "#d7a26b", "#00838f": "#4dd0e1",
}

UI_FONTS = ("Inter", "Cantarell", "Noto Sans", "Ubuntu", "DejaVu Sans")
MONO_FONTS = ("JetBrains Mono", "Fira Code", "Noto Sans Mono", "Ubuntu Mono", "DejaVu Sans Mono")


class Theme:
    def __init__(self, dark: bool):
        self.dark = dark
        self.c = dict(DARK if dark else LIGHT)

    def __getitem__(self, key: str) -> str:
        return self.c[key]

    def named(self, name: str) -> str:
        """A colour name from the scene (nam colours) as drawn on this theme's canvas."""
        return DARK_NAMED.get(name.lower(), name) if self.dark else name


# ------------------------------------------------------------------ preferences
def prefs_path() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "ns2gen", "prefs.json")


def load_prefs() -> dict:
    try:
        with open(prefs_path(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_prefs(prefs: dict) -> None:
    try:
        os.makedirs(os.path.dirname(prefs_path()), exist_ok=True)
        with open(prefs_path(), "w", encoding="utf-8") as fh:
            json.dump(prefs, fh, indent=1)
    except OSError:
        pass  # preferences are a convenience: never stop the app over them


# ------------------------------------------------------------------ styles
def _fonts(root: tk.Misc) -> None:
    families = set(tkfont.families(root))
    ui = next((f for f in UI_FONTS if f in families), None)
    mono = next((f for f in MONO_FONTS if f in families), None)
    for name, size, weight in (("TkDefaultFont", 10, "normal"), ("TkTextFont", 10, "normal"),
                               ("TkMenuFont", 10, "normal"), ("TkHeadingFont", 10, "bold"),
                               ("TkCaptionFont", 11, "bold"), ("TkSmallCaptionFont", 9, "normal"),
                               ("TkTooltipFont", 9, "normal")):
        f = tkfont.nametofont(name)
        f.configure(size=size, weight=weight, **({"family": ui} if ui else {}))
    fixed = tkfont.nametofont("TkFixedFont")
    fixed.configure(size=10, **({"family": mono} if mono else {}))


def apply(root: tk.Tk, dark: bool) -> Theme:
    """Set fonts, option database and ttk styles on root. Call again to switch."""
    th = Theme(dark)
    c = th.c
    if not getattr(root, "_ns2gen_fonts", False):
        _fonts(root)
        root._ns2gen_fonts = True
    small = tkfont.nametofont("TkSmallCaptionFont").actual()
    section_font = (small["family"], 8, "bold")

    # plain Tk widgets: menus, text areas, list boxes, new windows
    for pattern, value in (
        ("*Toplevel.background", c["bg"]),
        ("*Menu.background", c["surface"]), ("*Menu.foreground", c["text"]),
        ("*Menu.activeBackground", c["accent"]), ("*Menu.activeForeground", c["accent_text"]),
        ("*Menu.selectColor", c["accent"]), ("*Menu.relief", "flat"), ("*Menu.activeBorderWidth", 0),
        ("*Menu.borderWidth", 1), ("*Menu.disabledForeground", c["muted"]),
        ("*Text.background", c["code_bg"]), ("*Text.foreground", c["code_fg"]),
        ("*Text.insertBackground", c["text"]), ("*Text.selectBackground", c["select_bg"]),
        ("*Text.selectForeground", c["text"]), ("*Text.relief", "flat"), ("*Text.borderWidth", 0),
        ("*Text.highlightThickness", 1), ("*Text.highlightBackground", c["border"]),
        ("*Text.highlightColor", c["accent"]), ("*Text.padX", 8), ("*Text.padY", 6),
        ("*Listbox.background", c["surface"]), ("*Listbox.foreground", c["text"]),
        ("*Listbox.selectBackground", c["accent"]), ("*Listbox.selectForeground", c["accent_text"]),
        ("*Listbox.relief", "flat"), ("*Listbox.highlightThickness", 0),
        ("*TCombobox*Listbox.background", c["surface"]), ("*TCombobox*Listbox.foreground", c["text"]),
        ("*TCombobox*Listbox.selectBackground", c["accent"]),
        ("*TCombobox*Listbox.selectForeground", c["accent_text"]),
    ):
        root.option_add(pattern, value)
    root.configure(background=c["bg"])

    s = ttk.Style(root)
    try:
        s.theme_use("clam")
    except tk.TclError:
        return th
    s.configure(".", background=c["bg"], foreground=c["text"], fieldbackground=c["surface"],
                bordercolor=c["border"], lightcolor=c["bg"], darkcolor=c["bg"], troughcolor=c["sunken"],
                focuscolor=c["accent"], selectbackground=c["select_bg"], selectforeground=c["text"],
                insertcolor=c["text"], arrowcolor=c["muted"], relief="flat")
    s.map(".", foreground=[("disabled", c["muted"])])
    s.configure("TFrame", background=c["bg"])
    s.configure("Side.TFrame", background=c["surface"])
    s.configure("Card.TFrame", background=c["surface"])
    s.configure("TLabel", background=c["bg"], foreground=c["text"])
    s.configure("Side.TLabel", background=c["surface"])
    s.configure("Card.TLabel", background=c["surface"])
    s.configure("Muted.TLabel", foreground=c["muted"])
    s.configure("Section.TLabel", background=c["surface"], foreground=c["muted"], font=section_font)
    s.configure("Brand.TLabel", background=c["surface"], foreground=c["text"], font=("TkCaptionFont"))
    s.configure("Title.TLabel", font=(small["family"], 16, "bold"))
    s.configure("Status.TLabel", background=c["surface"], foreground=c["muted"], padding=(10, 4))

    # buttons
    s.configure("TButton", background=c["surface"], foreground=c["text"], bordercolor=c["border"],
                lightcolor=c["surface"], darkcolor=c["surface"], padding=(10, 4), relief="raised",
                borderwidth=1, focusthickness=0, anchor="center")
    s.map("TButton", background=[("pressed", c["sunken"]), ("active", c["sunken"])],
          bordercolor=[("focus", c["accent"])],
          lightcolor=[("active", c["sunken"])], darkcolor=[("active", c["sunken"])])
    s.configure("Accent.TButton", background=c["accent"], foreground=c["accent_text"], bordercolor=c["accent"],
                lightcolor=c["accent"], darkcolor=c["accent"])
    s.map("Accent.TButton", background=[("pressed", c["accent_hover"]), ("active", c["accent_hover"])],
          lightcolor=[("active", c["accent_hover"])], darkcolor=[("active", c["accent_hover"])],
          bordercolor=[("active", c["accent_hover"])], foreground=[("disabled", c["muted"])])
    s.configure("Side.TButton", background=c["surface"], anchor="w", padding=(10, 4), relief="flat",
                bordercolor=c["surface"], borderwidth=0)
    s.map("Side.TButton", bordercolor=[("active", c["sunken"])])
    s.configure("Small.TButton", padding=(8, 2))
    s.configure("Link.TButton", background=c["bg"], foreground=c["accent"], bordercolor=c["bg"],
                lightcolor=c["bg"], darkcolor=c["bg"], padding=(2, 0))
    s.map("Link.TButton", background=[("active", c["bg"])], foreground=[("active", c["accent_hover"])],
          lightcolor=[("active", c["bg"])], darkcolor=[("active", c["bg"])], bordercolor=[("active", c["bg"])])
    # tool buttons: flat rows that light up when picked
    s.configure("Toolbutton", background=c["surface"], foreground=c["text"], anchor="w", padding=(10, 4),
                relief="flat", borderwidth=0, focusthickness=0, lightcolor=c["surface"], darkcolor=c["surface"],
                bordercolor=c["surface"])
    s.configure("Icon.Toolbutton", padding=(12, 5), anchor="center")
    s.map("Toolbutton",
          background=[("selected", c["accent_soft"]), ("active", c["sunken"])],
          foreground=[("selected", c["accent"])],
          lightcolor=[("selected", c["accent_soft"]), ("active", c["sunken"])],
          darkcolor=[("selected", c["accent_soft"]), ("active", c["sunken"])],
          bordercolor=[("selected", c["accent_soft"]), ("active", c["sunken"])])

    # inputs
    for w in ("TEntry", "TCombobox", "TSpinbox"):
        s.configure(w, fieldbackground=c["surface"], foreground=c["text"], bordercolor=c["border"],
                    lightcolor=c["surface"], darkcolor=c["surface"], padding=(6, 3), insertcolor=c["text"],
                    arrowsize=13)
        s.map(w, bordercolor=[("focus", c["accent"])], lightcolor=[("focus", c["accent"])],
              fieldbackground=[("readonly", c["surface"]), ("disabled", c["bg"])],
              foreground=[("disabled", c["muted"])],
              selectbackground=[("readonly", c["surface"])], selectforeground=[("readonly", c["text"])])
    s.configure("TCombobox", background=c["surface"])
    s.map("TCombobox", background=[("active", c["sunken"])])
    for w in ("TCheckbutton", "TRadiobutton"):
        s.configure(w, background=c["bg"], foreground=c["text"], indicatorbackground=c["surface"],
                    indicatorforeground=c["accent"], focusthickness=0, upperbordercolor=c["border"],
                    lowerbordercolor=c["border"])
        s.map(w, background=[("active", c["bg"])], indicatorbackground=[("selected", c["surface"])])

    # containers
    s.configure("TLabelframe", background=c["bg"], bordercolor=c["border"], lightcolor=c["bg"],
                darkcolor=c["bg"], relief="solid", borderwidth=1)
    s.configure("TLabelframe.Label", background=c["bg"], foreground=c["muted"],
                font=tkfont.nametofont("TkHeadingFont"))
    s.configure("TNotebook", background=c["bg"], bordercolor=c["border"], lightcolor=c["bg"],
                darkcolor=c["bg"], tabmargins=(0, 4, 0, 0))
    s.configure("TNotebook.Tab", background=c["bg"], foreground=c["muted"], padding=(12, 4),
                bordercolor=c["border"], lightcolor=c["bg"], darkcolor=c["bg"])
    s.map("TNotebook.Tab", background=[("selected", c["surface"]), ("active", c["sunken"])],
          foreground=[("selected", c["text"])], lightcolor=[("selected", c["surface"])],
          expand=[("selected", (0, 0, 0, 0))])
    s.configure("TPanedwindow", background=c["border"])
    s.configure("Sash", sashthickness=5, gripcount=0, background=c["bg"], lightcolor=c["bg"],
                darkcolor=c["bg"], bordercolor=c["bg"])
    s.configure("TSeparator", background=c["border"])
    s.configure("Treeview", background=c["surface"], fieldbackground=c["surface"], foreground=c["text"],
                bordercolor=c["border"], lightcolor=c["surface"], darkcolor=c["surface"], rowheight=24)
    s.map("Treeview", background=[("selected", c["accent"])], foreground=[("selected", c["accent_text"])])
    s.configure("Treeview.Heading", background=c["bg"], foreground=c["muted"], bordercolor=c["border"],
                lightcolor=c["bg"], darkcolor=c["bg"], relief="flat")
    s.map("Treeview.Heading", background=[("active", c["sunken"])])
    for w in ("Vertical.TScrollbar", "Horizontal.TScrollbar"):
        s.configure(w, background=c["sunken"], troughcolor=c["bg"], bordercolor=c["bg"], lightcolor=c["sunken"],
                    darkcolor=c["sunken"], arrowcolor=c["muted"], gripcount=0, arrowsize=12, relief="flat")
        s.map(w, background=[("active", c["border"])], lightcolor=[("active", c["border"])],
              darkcolor=[("active", c["border"])])
    s.configure("Horizontal.TScale", background=c["accent"], troughcolor=c["sunken"], bordercolor=c["border"],
                lightcolor=c["sunken"], darkcolor=c["sunken"], sliderlength=14, gripcount=0)
    s.map("Horizontal.TScale", background=[("active", c["accent_hover"])])
    s.configure("Horizontal.TProgressbar", background=c["accent"], troughcolor=c["sunken"],
                bordercolor=c["bg"], lightcolor=c["accent"], darkcolor=c["accent"])
    return th


class Tooltip:
    """A small label under a widget while the pointer rests on it."""

    def __init__(self, widget: tk.Misc, text: str, delay: int = 450):
        self.widget, self.text, self.delay = widget, text, delay
        self.win = None
        self.job = None
        widget.bind("<Enter>", self.schedule, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")

    def schedule(self, _event=None):
        self.hide()
        self.job = self.widget.after(self.delay, self.show)

    def show(self):
        self.job = None
        th = getattr(self.widget.winfo_toplevel(), "th", None) or Theme(False)
        self.win = tk.Toplevel(self.widget)
        self.win.wm_overrideredirect(True)
        tk.Label(self.win, text=self.text, background=th["text"], foreground=th["surface"], padx=8, pady=3,
                 font="TkTooltipFont", justify="left").pack()
        x = self.widget.winfo_rootx() + self.widget.winfo_width() // 2
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.win.wm_geometry(f"+{x}+{y}")

    def hide(self, _event=None):
        if self.job:
            self.widget.after_cancel(self.job)
            self.job = None
        if self.win is not None:
            self.win.destroy()
            self.win = None


def restyle_tree(widget: tk.Misc, th: Theme) -> None:
    """Recolour plain Tk widgets that already exist (the option database only reaches new ones)."""
    c = th.c
    try:
        if isinstance(widget, tk.Text):
            widget.configure(background=c["code_bg"], foreground=c["code_fg"], insertbackground=c["text"],
                             selectbackground=c["select_bg"], selectforeground=c["text"],
                             highlightbackground=c["border"], highlightcolor=c["accent"])
        elif isinstance(widget, tk.Menu):
            widget.configure(background=c["surface"], foreground=c["text"], activebackground=c["accent"],
                             activeforeground=c["accent_text"], selectcolor=c["accent"],
                             disabledforeground=c["muted"])
        elif isinstance(widget, tk.Listbox):
            widget.configure(background=c["surface"], foreground=c["text"], selectbackground=c["accent"],
                             selectforeground=c["accent_text"])
        elif isinstance(widget, (tk.Toplevel, tk.Tk)):
            widget.configure(background=c["bg"])
    except tk.TclError:
        pass
    for child in widget.winfo_children():
        restyle_tree(child, th)
    if isinstance(widget, (tk.Tk, tk.Toplevel)):
        menu = widget.cget("menu")
        if menu:
            restyle_menu(widget.nametowidget(menu), th)


def restyle_menu(menu: tk.Menu, th: Theme) -> None:
    restyle_tree(menu, th)
    try:
        end = menu.index("end")
    except tk.TclError:
        return
    for i in range(0 if end is None else end + 1):
        if menu.type(i) == "cascade":
            sub = menu.entrycget(i, "menu")
            if sub:
                restyle_menu(menu.nametowidget(sub), th)
