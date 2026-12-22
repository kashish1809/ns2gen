"""Tkinter GUI for ns2gen. Standard library only."""
from __future__ import annotations

import copy
import json
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, ttk

from .geometry import (PATTERNS, BoxGrid, Viewport, dist_point_segment, lan_bus, nice_step, offset_segment, place_nodes,
                       position_at, trim_segment, zoom_offset)
from .history import History
from .model import (
    ANTENNAS, CHANNELS, IFQ_TYPES, LL_TYPES, MAC_TYPES, PHY_TYPES, PROP_MODELS,
    AGENT_TYPES, QUEUE_TYPES, RADIO_80211B, RADIO_PARAMS, ROUTING, TCP_VARIANTS, UDP_APPS, App as Application, Flow, Link, Movement, Scene,
    LAN_MACS, LAN_QUEUES, Lan, agent_apps, agent_peers,
)
from .tclgen import NAM_COLORS, agent_colors, generate, radio_errors, script, validate
from .graphwin import GraphWindow
from .radio import ranges
from .awkrun import EXAMPLE as AWK_EXAMPLE, run_awk
from .tclimport import import_tcl
from .trace import analyze_file, read_xy
from . import icons, prefs, theme
from .helpwin import AboutWindow, HelpWindow, draw_logo
from .helptext import ISSUES_URL, PROJECT_URL

NODE_R = 15
FLOW_OFFSET = 14
HIT_PX = 6
TOOLS = [
    ("select", "Select / Move"),
    ("pan", "Hand / Pan"),
    ("node", "Add Node"),
    ("link", "Add Link"),
    ("lan", "Add LAN"),
    ("tcp", "TCP Flow (FTP)"),
    ("udp", "UDP Flow"),
    ("ping", "Ping"),
    ("agent", "Add Agent"),
    ("connect", "Connect Agents"),
    ("app", "Add Application"),
    ("delete", "Delete"),
]
TOOL_GROUPS = [("Select", ["select", "pan"]), ("Build", ["node", "link", "lan"]),
               ("Traffic", ["tcp", "udp", "ping", "agent", "connect", "app"]), ("Edit", ["delete"])]
TOOL_HINTS = {
    "select": "Click to select, drag nodes to move. Delete key removes selection.",
    "pan": "Drag to move the view. Mouse wheel zooms; Ctrl+0 fits the topology.",
    "node": "Click on the canvas to add a node.",
    "link": "Click two nodes to connect them.",
    "lan": "Click the nodes of the LAN, then click empty space to make it. Esc cancels.",
    "tcp": "Click source node, then destination node.",
    "udp": "Click source node, then destination node.",
    "ping": "Click source node, then destination node.",
    "agent": "Pick the agent type above, then click a node.",
    "connect": "Click the sending agent, then the receiving agent (TCP to TCPSink, UDP to Null, Ping to Ping).",
    "app": "Click an agent to put an application on it.",
    "delete": "Click a node, link, flow, agent or application to delete it.",
}
TOOL_CURSORS = {"select": "arrow", "pan": "fleur", "node": "crosshair", "link": "crosshair", "lan": "crosshair",
                "tcp": "crosshair", "udp": "crosshair", "ping": "crosshair", "agent": "crosshair",
                "connect": "crosshair", "app": "crosshair", "delete": "X_cursor"}
AGENT_SHORT = {"TCP": "TCP", "TCPSink": "Sink", "TCPSink/Sack1": "Sink/S1"}
DEFAULT_SIZE = {"wired": (800.0, 600.0), "wireless": (500.0, 500.0)}


# ---------------------------------------------------------------------------
# generic modal form dialog
# ---------------------------------------------------------------------------
class FormDialog(tk.Toplevel):
    def __init__(self, parent, title, fields, validator=None):
        super().__init__(parent)
        self.title(title)
        self.transient(parent)
        self.resizable(False, False)
        self.result = None
        self.vars = {}
        self.validator = validator
        body = ttk.Frame(self, padding=12)
        body.pack()
        for r, (key, label, kind, default, values) in enumerate(fields):
            ttk.Label(body, text=label).grid(row=r, column=0, sticky="w", pady=3, padx=(0, 8))
            if kind == "combo":
                var = tk.StringVar(value=str(default))
                w = ttk.Combobox(body, textvariable=var, values=values, state="readonly", width=30)
            elif kind == "check":
                var = tk.BooleanVar(value=bool(default))
                w = ttk.Checkbutton(body, variable=var)
            else:
                var = tk.StringVar(value=str(default))
                w = ttk.Entry(body, textvariable=var, width=32)
            w.grid(row=r, column=1, sticky="ew", pady=3)
            self.vars[key] = var
        btns = ttk.Frame(self, padding=(12, 0, 12, 12))
        btns.pack(fill="x")
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side="right", padx=4)
        ttk.Button(btns, text="OK", style="Accent.TButton", command=self.ok).pack(side="right")
        self.bind("<Return>", lambda e: self.ok())
        self.bind("<Escape>", lambda e: self.destroy())
        self.wait_visibility()
        self.grab_set()

    def ok(self):
        values = {k: v.get() for k, v in self.vars.items()}
        if self.validator:
            err = self.validator(values)
            if err:
                messagebox.showerror("Invalid value", err, parent=self)
                return
        self.result = values
        self.destroy()


def ask_form(parent, title, fields, validator=None):
    dlg = FormDialog(parent, title, fields, validator)
    parent.wait_window(dlg)
    return dlg.result


def fmt(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


# ---------------------------------------------------------------------------
# main window
# ---------------------------------------------------------------------------
class App(tk.Tk):
    def __init__(self, path=None):
        super().__init__()
        self.geometry("1280x760")
        self.minsize(900, 560)
        self.prefs = prefs.load_prefs()
        self.theme_choice = tk.StringVar(value=prefs.theme_choice(self.prefs))  # system, light or dark
        self.th = theme.apply(self, prefs.resolve_dark(self.theme_choice.get()))
        self.title("ns2gen")
        self.font_bold = tkfont.nametofont("TkDefaultFont").copy()
        self.font_bold.configure(weight="bold")

        self.scene = Scene()
        self.path = None
        self.dirty = False
        self.history = History()
        self.tool = tk.StringVar(value="select")
        self.sel = None            # ("node"|"link"|"flow", object)
        self.pending = None        # first node id of a two-click tool
        self.drag_node = None
        self._drag_snap = None
        self.vp = None
        self.hit_links = []
        self.hit_flows = []
        self.prop_refresh = []
        self.show_range = tk.BooleanVar(value=True)         # wireless only, display only
        self.show_connectivity = tk.BooleanVar(value=True)
        self.preview_t = tk.DoubleVar(value=0.0)            # wireless movement preview time
        # view only, not saved: zoom factor over fit-to-window, pan offset in pixels
        self.zoom, self.ox, self.oy = 1.0, 0.0, 0.0
        self._pan_from = None
        self.show = {k: tk.BooleanVar(value=k != "coords")
                     for k in ("grid", "nodes", "links", "link_labels", "flow_labels", "agents", "apps",
                               "paths", "coords", "cs")}
        self.show["cs"].set(False)
        self.hit_agents = []
        self.hit_apps = []
        self.pending_agent = None  # first agent id of the Connect tool
        self.pending_lan = []      # nodes picked so far with the LAN tool
        self.hit_lans = []
        # settings for the next new link, agent and application (option bar)
        self.opt = {k: tk.StringVar(value=v) for k, v in (
            ("type", "duplex-link"), ("queue", "DropTail"), ("bandwidth", "1Mb"), ("delay", "10ms"),
            ("queue_limit", ""), ("agent", "TCP"), ("app", "automatic"),
            ("lan_bw", "1Mb"), ("lan_delay", "40ms"), ("lan_mac", "Mac/802_3"))}
        self.playing = False

        self._menu_watch = None
        self._redraw_job = None   # one redraw per burst of events (request_redraw)
        self._details_job = None  # TCL preview and Properties refresh after a drag step
        self._dragged = False
        self._build_menu()
        self._build_ui()
        self._bind_keys()
        self.protocol("WM_DELETE_WINDOW", self.quit_app)
        self.bind_class("Menu", "<Map>", self.watch_menus, add="+")
        self._theme_checked = 0.0
        self.bind("<FocusIn>", self.check_system_theme, add="+")
        if path:
            self.open_path(path)
        self.refresh_all()

    # ------------------------------------------------------------------ UI
    def _build_menu(self):
        m = tk.Menu(self)
        f = tk.Menu(m, tearoff=0)
        f.add_command(label="New", accelerator="Ctrl+N", command=self.new)
        f.add_command(label="New wired scenario", command=lambda: self.new("wired"))
        f.add_command(label="New wireless scenario", command=lambda: self.new("wireless"))
        f.add_command(label="New window", command=self.new_window)
        f.add_command(label="Paste TCL code...", accelerator="Ctrl+Shift+V", command=self.paste_tcl)
        f.add_command(label="Import TCL file...", command=self.import_tcl_file)
        f.add_command(label="Open...", accelerator="Ctrl+O", command=self.open)
        f.add_command(label="Save", accelerator="Ctrl+S", command=self.save)
        f.add_command(label="Save As...", command=self.save_as)
        f.add_separator()
        f.add_command(label="Export TCL...", accelerator="Ctrl+E", command=self.export_tcl)
        f.add_separator()
        f.add_command(label="Quit", accelerator="Ctrl+Q", command=self.quit_app)
        m.add_cascade(label="File", menu=f)
        e = tk.Menu(m, tearoff=0)
        e.add_command(label="Undo", accelerator="Ctrl+Z", command=self.undo)
        e.add_command(label="Redo", accelerator="Ctrl+Y", command=self.redo)
        e.add_separator()
        e.add_command(label="Delete selection", accelerator="Del", command=self.delete_selection)
        e.add_separator()
        e.add_command(label="Add nodes (chain, grid, random)...", command=self.add_nodes)
        e.add_separator()
        e.add_command(label="Use ns2gen's TCL instead of the pasted script", command=self.drop_source)
        m.add_cascade(label="Edit", menu=e)
        v = tk.Menu(m, tearoff=0)
        v.add_checkbutton(label="Show radio range (wireless)", variable=self.show_range, command=self.redraw)
        v.add_checkbutton(label="Show connectivity (wireless)", variable=self.show_connectivity,
                          command=self.redraw)
        v.add_separator()
        for key, label in (("grid", "Grid"), ("nodes", "Nodes"), ("links", "Links"), ("agents", "Agents"),
                           ("apps", "Applications"), ("cs", "Interference range (wireless)"), ("link_labels", "Link bandwidth and delay"),
                           ("flow_labels", "Flow labels"), ("paths", "Movement paths (wireless)"),
                           ("coords", "Node coordinates")):
            v.add_checkbutton(label=label, variable=self.show[key], command=self.redraw)
        v.add_separator()
        v.add_command(label="Zoom in", accelerator="Ctrl+=", command=lambda: self.zoom_by(1.25))
        v.add_command(label="Zoom out", accelerator="Ctrl+-", command=lambda: self.zoom_by(0.8))
        v.add_command(label="Fit to window", accelerator="Ctrl+0", command=self.fit_view)
        v.add_separator()
        v.add_command(label="Full screen", accelerator="F11", command=self.toggle_fullscreen)
        v.add_command(label="Show or hide side panel", accelerator="Ctrl+B", command=self.toggle_panel)
        v.add_separator()
        tm = tk.Menu(v, tearoff=0)
        for value, label in (("system", "Same as the desktop"), ("light", "Light"), ("dark", "Dark")):
            tm.add_radiobutton(label=label, value=value, variable=self.theme_choice, command=self.apply_theme)
        v.add_cascade(label="Theme", menu=tm)
        v.add_command(label="Switch light / dark", accelerator="Ctrl+Shift+D", command=self.toggle_dark)
        m.add_cascade(label="View", menu=v)
        s = tk.Menu(m, tearoff=0)
        s.add_command(label="Simulation settings...", accelerator="Ctrl+,", command=self.edit_settings)
        s.add_command(label="Wireless radio and traces...", command=self.edit_radio)
        s.add_command(label="Use NSG2 802.11b radio values", command=self.use_80211b)
        s.add_command(label="Load wireless preset...", command=self.load_preset)
        s.add_command(label="Save wireless preset...", command=self.save_preset)
        s.add_separator()
        s.add_command(label="Run with ns2", accelerator="Ctrl+R", command=self.run_ns)
        s.add_command(label="Analyze trace file...", command=self.analyze_trace)
        s.add_command(label="Plot cwnd or xgraph files...", command=self.plot_files)
        m.add_cascade(label="Simulation", menu=s)
        h = tk.Menu(m, tearoff=0)
        h.add_command(label="ns2gen Help", accelerator="F1", command=self.show_help)
        h.add_command(label="Getting started", command=lambda: self.show_help("Getting started"))
        h.add_command(label="Keyboard and mouse", command=lambda: self.show_help("Keyboard and mouse"))
        h.add_command(label="Troubleshooting", command=lambda: self.show_help("Troubleshooting"))
        h.add_separator()
        h.add_command(label="Project page", command=lambda: webbrowser.open(PROJECT_URL))
        h.add_command(label="Report a problem", command=lambda: webbrowser.open(ISSUES_URL))
        h.add_separator()
        h.add_command(label="About ns2gen", command=self.about)
        m.add_cascade(label="Help", menu=h)
        self.config(menu=m)

    def _build_ui(self):
        self.status = ttk.Label(self, anchor="w", style="Status.TLabel")
        self.status.pack(side="bottom", fill="x")
        ttk.Separator(self).pack(side="bottom", fill="x")

        root = ttk.Frame(self)
        root.pack(fill="both", expand=True)

        tb = ttk.Frame(root, padding=(8, 10, 8, 10), style="Side.TFrame")
        tb.pack(side="left", fill="y")
        ttk.Separator(root, orient="vertical").pack(side="left", fill="y")
        brand = ttk.Frame(tb, style="Side.TFrame")
        brand.pack(fill="x", pady=(0, 6))
        self.logo = tk.Canvas(brand, width=22, height=22, highlightthickness=0, borderwidth=0,
                              background=self.th["surface"])
        draw_logo(self.logo, 22)
        self.logo.pack(side="left", padx=(4, 8))
        ttk.Label(brand, text="ns2gen", style="Brand.TLabel").pack(side="left")
        labels = dict(TOOLS)
        self.tool_buttons = {}
        self.make_tool_icons()
        for group, keys in TOOL_GROUPS:
            ttk.Label(tb, text=group.upper(), style="Section.TLabel").pack(anchor="w", padx=4, pady=(8, 2))
            if group == "Select":  # icons, like the arrow and hand of other drawing programs
                row = ttk.Frame(tb, style="Side.TFrame")
                row.pack(fill="x")
                for key in keys:
                    rb = ttk.Radiobutton(row, value=key, variable=self.tool, command=self.on_tool_change,
                                         style="Icon.Toolbutton", cursor="hand2",
                                         image=self.tool_icon_spec(key))
                    rb.pack(side="left", padx=(0, 4))
                    theme.Tooltip(rb, f"{labels[key]}\n{TOOL_HINTS[key]}")
                    self.tool_buttons[key] = rb
                continue
            for key in keys:
                rb = ttk.Radiobutton(tb, text=labels[key], value=key, variable=self.tool,
                                     command=self.on_tool_change, style="Toolbutton", cursor="hand2")
                rb.pack(fill="x", pady=0)
                self.tool_buttons[key] = rb
            if group == "Build":
                ttk.Button(tb, text="Add Nodes...", style="Side.TButton", command=self.add_nodes).pack(fill="x", pady=(2, 0))
        actions = ttk.Frame(tb, style="Side.TFrame")
        actions.pack(side="bottom", fill="x")
        ttk.Button(actions, text="Settings...", command=self.edit_settings).pack(fill="x", pady=2)
        ttk.Button(actions, text="Export TCL...", command=self.export_tcl).pack(fill="x", pady=2)
        ttk.Button(actions, text="Run with ns2", style="Accent.TButton", command=self.run_ns).pack(fill="x", pady=(2, 0))

        top = ttk.Frame(root, padding=(4, 2))
        top.pack(side="top", fill="x")
        self.panel_btn = ttk.Button(top, text="Hide panel", width=10, style="Small.TButton", command=self.toggle_panel)
        self.panel_btn.pack(side="right", padx=4)
        ttk.Button(top, text="Full screen", width=0, style="Small.TButton",
                   command=self.toggle_fullscreen).pack(side="right")
        ttk.Button(top, text="Help", width=0, style="Small.TButton", command=self.show_help).pack(side="right", padx=(0, 4))
        self.theme_btn = ttk.Button(top, width=0, style="Small.TButton", command=self.toggle_dark, cursor="hand2")
        self.theme_btn.pack(side="right", padx=(0, 4))
        theme.Tooltip(self.theme_btn, "Switch light / dark (Ctrl+Shift+D)\nView > Theme can follow the desktop")
        self.set_theme_button()
        self.optbar = ttk.Frame(top, padding=(4, 4))
        self.optbar.pack(side="left", fill="x", expand=True)
        pw = ttk.PanedWindow(root, orient="horizontal")
        pw.pack(side="left", fill="both", expand=True)

        left = ttk.Frame(pw)
        pw.add(left, weight=3)
        self.timebar = ttk.Frame(left, padding=(4, 2))
        self.play_btn = ttk.Button(self.timebar, text="Play", width=6, command=self.toggle_play)
        self.play_btn.pack(side="left")
        self.time_scale = ttk.Scale(self.timebar, from_=0, to=5, variable=self.preview_t,
                                    command=lambda _v: self.request_redraw())
        self.time_scale.pack(side="left", fill="x", expand=True, padx=6)
        self.time_label = ttk.Label(self.timebar, width=14)
        self.time_label.pack(side="left")
        self.canvas = tk.Canvas(left, bg=self.th["canvas"], highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)

        side = ttk.PanedWindow(pw, orient="vertical")
        pw.add(side, weight=2)
        self.pw, self.side = pw, side
        props_box = ttk.LabelFrame(side, text="Properties", padding=(4, 4, 0, 4))
        side.add(props_box, weight=1)
        self.props_frame = self.scroll_area(props_box)  # long panels (a TCP agent) scroll
        tabs = ttk.Notebook(side)
        side.add(tabs, weight=1)
        prev = ttk.Frame(tabs, padding=4)
        tabs.add(prev, text="TCL preview")
        self.tabs, self.prev_tab = tabs, prev
        self.build_awk_tab(tabs)
        # the divider is placed once, when the panel first shows; after that it stays where the
        # user puts it (switching tabs used to move it)
        self._sash_placed = False
        side.bind("<Configure>", self.place_sash, add="+")

        bar = ttk.Frame(prev)
        bar.pack(side="bottom", fill="x", pady=(4, 0))
        ttk.Button(bar, text="Copy TCL", command=self.copy_tcl).pack(side="right")
        self.preview = tk.Text(prev, wrap="none", width=44, height=14, font="TkFixedFont", state="disabled")
        ys = ttk.Scrollbar(prev, orient="vertical", command=self.preview.yview)
        xs = ttk.Scrollbar(prev, orient="horizontal", command=self.preview.xview)
        self.preview.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        xs.pack(side="bottom", fill="x")
        ys.pack(side="right", fill="y")
        self.preview.pack(side="left", fill="both", expand=True)

        c = self.canvas
        c.bind("<Configure>", lambda e: self.request_redraw())
        c.bind("<Button-1>", self.on_press)
        c.bind("<B1-Motion>", self.on_drag)
        c.bind("<ButtonRelease-1>", self.on_release)
        c.bind("<Motion>", self.on_motion)
        c.bind("<Delete>", lambda e: self.delete_selection())
        c.bind("<BackSpace>", lambda e: self.delete_selection())
        c.bind("<Escape>", lambda e: self.cancel_pending())
        c.bind("<Button-3>", self.popup)
        c.bind("<Double-Button-1>", self.on_double)
        c.bind("<Button-2>", self.pan_start)                       # middle button pans with any tool
        c.bind("<B2-Motion>", self.pan_move)
        c.bind("<ButtonRelease-2>", lambda e: self.pan_end())
        c.bind("<Button-4>", lambda e: self.zoom_by(1.15, e.x, e.y))  # X11 wheel: small steps feel smooth
        c.bind("<Button-5>", lambda e: self.zoom_by(1 / 1.15, e.x, e.y))
        c.bind("<MouseWheel>", lambda e: self.zoom_by(1.15 if e.delta > 0 else 1 / 1.15, e.x, e.y))

    def _bind_keys(self):
        for seq, fn in (
            ("<Control-n>", self.new), ("<Control-o>", self.open), ("<Control-s>", self.save),
            ("<Control-e>", self.export_tcl), ("<Control-q>", self.quit_app),
            ("<Control-z>", self.undo), ("<Control-y>", self.redo),
            ("<Control-r>", self.run_ns), ("<Control-V>", self.paste_tcl), ("<Control-comma>", self.edit_settings),
            ("<Control-equal>", lambda: self.zoom_by(1.25)), ("<Control-plus>", lambda: self.zoom_by(1.25)),
            ("<Control-minus>", lambda: self.zoom_by(0.8)), ("<Control-0>", self.fit_view),
            ("<F11>", self.toggle_fullscreen), ("<Control-b>", self.toggle_panel), ("<F1>", self.show_help),
            ("<Control-D>", self.toggle_dark),
        ):
            self.bind(seq, lambda e, fn=fn: fn())

    # ----------------------------------------------------------- state mgmt
    def snapshot(self) -> str:
        return json.dumps(self.scene.to_dict())

    def pool(self, kind: str) -> list:
        sc = self.scene
        return {"node": sc.nodes, "link": sc.links, "lan": sc.lans, "flow": sc.flows,
                "agent": sc.agents, "app": sc.apps}[kind]

    def sel_key(self):
        """The selection as (kind, id or index), to find it again in a restored scene."""
        if not self.sel:
            return None
        kind, obj = self.sel
        if kind in ("node", "agent"):
            return kind, obj.id
        pool = self.pool(kind)
        return next(((kind, i, len(pool)) for i, o in enumerate(pool) if o is obj), None)

    def find_sel(self, key):
        if key is None:
            return None
        kind = key[0]
        if kind in ("node", "agent"):
            obj = (self.scene.node_by_id if kind == "node" else self.scene.agent_by_id)(key[1])
        else:  # lists that kept their length still hold the same item at that index
            pool = self.pool(kind)
            obj = pool[key[1]] if len(pool) == key[2] else None
        return (kind, obj) if obj is not None else None

    def restore(self, snap: str):
        """Undo and redo: new scene, same view, same selection when it still exists."""
        key = self.sel_key()
        old = self.scene.settings
        self.scene = Scene.from_dict(json.loads(snap))
        new = self.scene.settings
        self.sel = self.find_sel(key)
        self.pending = None
        self.pending_agent = None
        self.pending_lan = []
        self.drag_node = None
        self.dirty = True
        same_area = (old.mode, old.width, old.height) == (new.mode, new.width, new.height)
        self.refresh_all(keep_view=same_area)

    def undo(self):
        snap = self.history.undo(self.snapshot())
        if snap:
            self.restore(snap)

    def redo(self):
        snap = self.history.redo(self.snapshot())
        if snap:
            self.restore(snap)

    def push(self):
        self.history.push(self.snapshot())

    def changed(self):
        dropped = self.check_source()
        self.dirty = True
        self.update_title()
        self.redraw()
        self.refresh_preview()
        self.sync_props()
        if dropped:
            self.status_msg("The diagram changed, so the TCL is ns2gen's now, not the pasted script. "
                            "Ctrl+Z brings the script back.")

    def check_source(self) -> bool:
        """Drop the pasted script once the diagram no longer matches it. True when dropped."""
        sc = self.scene
        if sc.source_tcl and sc.tcl_key() != self._source_key:
            sc.source_tcl = ""
            return True
        return False

    def drop_source(self):
        if not self.scene.source_tcl:
            self.status_msg("This scene has no pasted script: its TCL is already ns2gen's.")
            return
        self.push()
        self.scene.source_tcl = ""
        self.changed()

    def refresh_all(self, keep_view: bool = False):
        self._source_key = self.scene.tcl_key() if self.scene.source_tcl else None
        if not keep_view or self.awk_text.get("1.0", "end-1c") != self.scene.settings.awk:
            self.awk_load_text()
        if not keep_view:
            self.zoom, self.ox, self.oy = 1.0, 0.0, 0.0  # new file or settings: fit the topology
            self._fit_pending = True                      # fit once the canvas has its size
            self.playing = False
            self.preview_t.set(0.0)
        self.update_title()
        self.update_tools()
        self.redraw()
        self.refresh_preview()
        self.build_props()

    def update_title(self):
        name = os.path.basename(self.path) if self.path else "Untitled"
        self.title(f"{'*' if self.dirty else ''}{name} - ns2gen")

    def update_tools(self):
        wireless = self.scene.settings.mode == "wireless"
        for key in ("link", "lan"):
            self.tool_buttons[key].state(["disabled"] if wireless else ["!disabled"])
        if wireless and self.tool.get() in ("link", "lan"):
            self.tool.set("select")
        self.on_tool_change()

    def status_msg(self, text: str):
        self.status.configure(text=text)

    def build_optbar(self):
        """Settings for the next object of the current tool, like NSG2's panel above the scene."""
        for w in self.optbar.winfo_children():
            w.destroy()
        t = self.tool.get()
        rows = {"link": [("Link type", "type", ["duplex-link", "simplex-link"]), ("Queue", "queue", QUEUE_TYPES),
                         ("Capacity", "bandwidth", None), ("Delay", "delay", None),
                         ("Queue size", "queue_limit", None)],
                "lan": [("Capacity", "lan_bw", None), ("Delay", "lan_delay", None), ("MAC", "lan_mac", LAN_MACS)],
                "agent": [("Agent type", "agent", AGENT_TYPES)],
                "app": [("Application", "app", ["automatic", "FTP", "CBR", "Exponential", "Pareto", "Ping"])]}
        fields = rows.get(t)
        if not fields:
            ttk.Label(self.optbar, text=TOOL_HINTS.get(t, "")).pack(side="left")
            return
        for label, key, values in fields:
            ttk.Label(self.optbar, text=label).pack(side="left", padx=(0, 3))
            if values:
                w = ttk.Combobox(self.optbar, textvariable=self.opt[key], values=values, state="readonly", width=10)
            else:
                w = ttk.Entry(self.optbar, textvariable=self.opt[key], width=6)
            w.pack(side="left", padx=(0, 8))

    def on_tool_change(self):
        self.pending = None
        self.pending_agent = None
        self.pending_lan = []
        self.build_optbar()
        t = self.tool.get()
        self.canvas.configure(cursor=TOOL_CURSORS.get(t, "arrow"))
        self.status_msg(TOOL_HINTS.get(t, ""))
        self.redraw()

    def cancel_pending(self):
        self.pending = None
        self.pending_agent = None
        self.pending_lan = []
        self.canvas.delete("rubber")
        self.redraw()

    def set_sel(self, sel):
        self.sel = sel
        self.redraw()
        self.after_idle(self.build_props)

    # -------------------------------------------------------------- drawing
    def request_redraw(self):
        """Redraw once when Tk is idle: a burst of mouse or resize events gives one redraw."""
        if self._redraw_job is None:
            self._redraw_job = self.after_idle(self._idle_redraw)

    def _idle_redraw(self):
        self._redraw_job = None
        self.redraw()

    def redraw(self):
        if self._redraw_job is not None:  # drawing now makes a pending idle redraw useless
            self.after_cancel(self._redraw_job)
            self._redraw_job = None
        c = self.canvas
        c.delete("all")
        th = self.th
        w, h = c.winfo_width(), c.winfo_height()
        sc = self.scene
        s = sc.settings
        if getattr(self, "_fit_pending", False) and c.winfo_width() > 100:
            self.fit_view()  # calls redraw again with the fitted view
            return
        self.vp = vp = self.make_viewport(self.zoom, self.ox, self.oy)
        step = nice_step(vp.scale)
        if s.mode == "wired":  # wired positions are only a drawing: no edges, grid everywhere
            x0, y0, x1, y1 = 0, 0, c.winfo_width(), c.winfo_height()
            c.create_rectangle(x0, y0, x1, y1, outline="", fill=th["canvas"])
            (wx0, wy1), (wx1, wy0) = vp.to_world(x0, y0), vp.to_world(x1, y1)
        else:
            x0, y0 = vp.to_canvas(0, s.height)
            x1, y1 = vp.to_canvas(s.width, 0)
            c.create_rectangle(x0, y0, x1, y1, outline=th["area_border"], fill=th["area"])
            wx0, wy0, wx1, wy1 = 0.0, 0.0, s.width, s.height
        if self.show["grid"].get():
            gx = math.floor(wx0 / step + 1) * step
            while gx < wx1:
                px, _ = vp.to_canvas(gx, 0)
                c.create_line(px, y0, px, y1, fill=th["grid"])
                gx += step
            gy = math.floor(wy0 / step + 1) * step
            while gy < wy1:
                _, py = vp.to_canvas(0, gy)
                c.create_line(x0, py, x1, py, fill=th["grid"])
                gy += step
        info = f"{s.width:g} x {s.height:g}  (grid {step:g})"
        rng = ranges(s) if s.mode == "wireless" else None
        if rng:
            info += f"   range {rng[0]:.1f} m, carrier sense {rng[1]:.1f} m"
        elif s.mode == "wireless":
            info += "   range: not shown for this propagation model or radio values"
        if s.mode == "wired":
            info = f"grid {step:g}"
        c.create_text(x1 - 6, y1 + 12 if s.mode == "wireless" else y1 - 10, anchor="e", fill=th["info"], text=info)

        self.hit_links = []
        self.hit_flows = []
        wired = s.mode == "wired"
        self.update_timebar()
        pos = {n.id: vp.to_canvas(*self.world_pos(n)) for n in sc.nodes}

        self.hit_lans = []
        # boxes already used on the canvas: agents and labels placed later keep clear of them
        taken = BoxGrid()
        for x, y in pos.values():
            taken.add((x - NODE_R - 3, y - NODE_R - 3, x + NODE_R + 3, y + NODE_R + 3))
        if wired:
            self.draw_lans(pos)
            for l in (sc.links if self.show["links"].get() else []):
                if l.a not in pos or l.b not in pos:
                    continue
                ax, ay = pos[l.a]
                bx, by = pos[l.b]
                selected = self.sel is not None and self.sel[1] is l
                c.create_line(ax, ay, bx, by, width=4 if selected else 2,
                              fill=th["selected"] if selected else self.tk_color(l.color, th["link"]),
                              arrow=None if l.duplex else "last")
                if self.show["link_labels"].get():
                    self.draw_link_label(ax, ay, bx, by, f"{l.bandwidth}, {l.delay}", taken)
                self.hit_links.append((l, (ax, ay, bx, by)))
        else:
            if rng:
                self.draw_range(rng[0], pos)
                if self.show["cs"].get():
                    rp = rng[1] * vp.scale
                    for cx, cy in pos.values():
                        c.create_oval(cx - rp, cy - rp, cx + rp, cy + rp, outline=th["cs"], dash=(2, 5))
            for n in (sc.nodes if self.show["paths"].get() else []):
                pts = [vp.to_canvas(n.x, n.y)]
                for m in sorted((m for m in sc.movements if m.node == n.id), key=lambda m: m.time):
                    pts.append(vp.to_canvas(m.x, m.y))
                    mx, my = pts[-1]
                    c.create_rectangle(mx - 3, my - 3, mx + 3, my + 3, outline=th["path"])
                    c.create_text(mx + 6, my - 8, anchor="w", fill=th["path"],
                                  text=f"t={m.time:g}s v={m.speed:g}")
                if len(pts) > 1:
                    flat = [v for p in pts for v in p]
                    c.create_line(*flat, dash=(2, 3), fill=th["path"], arrow="last")

        counts = {}
        flow_labels = []
        for i, f in enumerate(sc.flows):
            if f.src not in pos or f.dst not in pos:
                continue
            key = (f.src, f.dst)
            j = counts.get(key, 0)
            counts[key] = j + 1
            d = (FLOW_OFFSET if wired else 0) + j * 8
            ax, ay = pos[f.src]
            bx, by = pos[f.dst]
            seg = trim_segment(*offset_segment(ax, ay, bx, by, d), NODE_R)
            selected = self.sel is not None and self.sel[1] is f
            color = self.th.named(NAM_COLORS[i % len(NAM_COLORS)].lower())
            c.create_line(*seg, dash=(6, 3), width=3 if selected else 2, fill=color, arrow="last")
            if self.show["flow_labels"].get():
                flow_labels.append((seg, color, "Ping" if f.proto == "Ping" else f"{f.proto}/{f.app}",
                                    ((ax + bx) / 2, (ay + by) / 2)))
            self.hit_flows.append((f, seg))

        self.draw_agents(pos, taken)
        for seg, color, text, middle in flow_labels:
            self.place_label(seg, text, color, taken, middle)
        for n in (sc.nodes if self.show["nodes"].get() else []):
            cx, cy = pos[n.id]
            selected = self.sel is not None and self.sel[1] is n
            fill = th["pending"] if self.pending == n.id or n.id in self.pending_lan else th["node"]
            c.create_oval(cx - NODE_R, cy - NODE_R, cx + NODE_R, cy + NODE_R, fill=fill,
                          outline=th["selected"] if selected else th["node_line"], width=3 if selected else 1.5)
            c.create_text(cx, cy, text=str(n.id), font=self.font_bold, fill=th["node_text"])
            below = [n.label] if n.label else []
            if self.show["coords"].get():
                wx, wy = self.world_pos(n)
                below.append(f"({wx:g}, {wy:g})" if not self.previewing() else f"({wx:.1f}, {wy:.1f})")
            if below:
                c.create_text(cx, cy + NODE_R + 4, anchor="n", text="\n".join(below), fill=th["label"])

    def tk_color(self, name: str, default: str) -> str:
        """name when Tk knows the colour (lightened on a dark canvas), else default."""
        if not name:
            return default
        try:
            self.winfo_rgb(name)
            return self.th.named(name)
        except tk.TclError:
            return default

    def draw_lans(self, pos):
        """A LAN as a thick bus with a line down (or up) from each member, like nam draws it."""
        c, vp = self.canvas, self.vp
        for lan in (self.scene.lans if self.show["links"].get() else []):
            members = [pos[n] for n in lan.nodes if n in pos]
            bx, by = vp.to_canvas(lan.x, lan.y)
            vertical, seg = lan_bus(members, bx, by)
            selected = self.sel is not None and self.sel[1] is lan
            col = self.th["selected"] if selected else self.th["link"]
            for px, py in members:
                c.create_line(px, py, *((bx, py) if vertical else (px, by)), fill=col, width=2)
            c.create_line(*seg, fill=col, width=7 if selected else 5, capstyle="round")
            if self.show["link_labels"].get():
                c.create_text(*((bx, seg[3] + 8) if vertical else (seg[2] + 8, by)),
                              anchor="n" if vertical else "w", fill=self.th["label"], font="TkSmallCaptionFont",
                              text=f"LAN {lan.bandwidth}, {lan.delay}")
            self.hit_lans.append((lan, seg))

    def place_label(self, seg, text, color, taken, middle=None):
        """A flow label beside its arrow, at the first spot along it that is free: on the side
        away from the link it runs beside, else the side towards the top of the screen."""
        c = self.canvas
        ax, ay, bx, by = seg
        length = math.hypot(bx - ax, by - ay) or 1.0
        nx, ny = -(by - ay) / length, (bx - ax) / length
        mx, my = (ax + bx) / 2, (ay + by) / 2
        if middle is not None and math.hypot(mx - middle[0], my - middle[1]) > 1:
            if (mx - middle[0]) * nx + (my - middle[1]) * ny < 0:
                nx, ny = -nx, -ny
        elif ny > 0:
            nx, ny = -nx, -ny
        item = c.create_text(0, 0, text=text, fill=color)
        best = None
        for t in (0.5, 0.38, 0.62, 0.27, 0.73, 0.18):
            for side, dist in ((1, 10), (-1, 10)):
                x = ax + (bx - ax) * t + side * dist * nx
                y = ay + (by - ay) * t + side * dist * ny
                c.coords(item, x, y)
                box = c.bbox(item)
                cover = taken.covered(box)
                if cover == 0:
                    taken.add(box)
                    return
                if best is None or cover < best[0]:
                    best = (cover, x, y, box)
        c.coords(item, best[1], best[2])
        taken.add(best[3])

    def draw_agents(self, pos, taken=None):
        """Agents as boxes around their node, applications as ovals further out, kept clear of
        the nodes, the link labels and each other."""
        c, sc, th = self.canvas, self.scene, self.th
        self.hit_agents, self.hit_apps = [], []
        self.half_width = {}
        taken = BoxGrid() if taken is None else taken
        if not self.show["agents"].get():
            return
        font = tkfont.nametofont("TkSmallCaptionFont")

        def half(text, least):
            return max(least, font.measure(text) / 2 + 7)

        at = {}
        used = self.used_angles(pos)
        for a in sc.agents:
            if a.node not in pos:
                continue
            text = AGENT_SHORT.get(a.type, a.type.replace("TCP/", ""))
            hw = half(text, 21)
            nx, ny = pos[a.node]
            angles = self.ranked_angles(used.setdefault(a.node, []))
            spot = None
            for r in (50, 70, 92):
                for ang in angles[:8]:
                    x, y = nx + r * math.cos(ang), ny + r * math.sin(ang)
                    if not taken.overlaps((x - hw - 2, y - 11, x + hw + 2, y + 11)):
                        spot = (x, y, ang)
                        break
                if spot:
                    break
            if spot is None:
                ang = angles[0]
                spot = (nx + 50 * math.cos(ang), ny + 50 * math.sin(ang), ang)
            x, y, ang = spot
            used[a.node].append(ang)
            taken.add((x - hw - 2, y - 11, x + hw + 2, y + 11))
            at[a.id] = (x, y, ang, text, hw)
        colors = agent_colors(sc)
        for a in sc.agents:
            if a.id in at and a.peer in at:
                color = self.tk_color(colors.get(a.id, "").lower(), th["tether"])
                c.create_line(*trim_segment(*at[a.id][:2], *at[a.peer][:2], 14), fill=color, dash=(4, 2), arrow="last")
        apps_at = []
        for a in sc.agents:
            if a.id not in at:
                continue
            x, y, ang, text, hw = at[a.id]
            c.create_line(*pos[a.node], x, y, fill=th["tether"])
            apps = [p for p in sc.apps if p.agent == a.id] if self.show["apps"].get() else []
            step = 0.0
            for k, p in enumerate(apps):
                label = {"Exponential": "Exp"}.get(p.type, p.type)
                phw = half(label, 18)
                for extra in (0, 20, 40, 60):
                    d = step + extra
                    ax, ay = x + (46 + d) * math.cos(ang), y + (30 + 0.6 * d) * math.sin(ang)
                    box = (ax - phw - 2, ay - 11, ax + phw + 2, ay + 11)
                    if not taken.overlaps(box):
                        break
                step = d + 40
                taken.add(box)
                c.create_line(x, y, ax, ay, fill=th["tether"])
                apps_at.append((p, ax, ay, label, phw))
            on = self.sel is not None and self.sel[1] is a
            c.create_rectangle(x - hw, y - 9, x + hw, y + 9, fill=th["pending"] if self.pending_agent == a.id else th["agent"],
                               outline=th["selected"] if on else th["agent_line"], width=2 if on else 1)
            c.create_text(x, y, text=text, font="TkSmallCaptionFont", fill=th["text"])
            self.hit_agents.append((a, x, y))
            self.half_width[id(a)] = hw
        for p, x, y, label, phw in apps_at:
            on = self.sel is not None and self.sel[1] is p
            c.create_oval(x - phw, y - 9, x + phw, y + 9, fill=th["app"], outline=th["selected"] if on else th["app_line"],
                          width=2 if on else 1)
            c.create_text(x, y, text=label, font="TkSmallCaptionFont", fill=th["text"])
            self.hit_apps.append((p, x, y))
            self.half_width[id(p)] = phw

    def used_angles(self, pos):
        """Screen directions already taken at each node by links and flows."""
        used = {}
        pairs = [(l.a, l.b) for l in self.scene.links] if self.scene.settings.mode == "wired" else []
        pairs += [(f.src, f.dst) for f in self.scene.flows]
        for a, b in pairs:
            if a in pos and b in pos and pos[a] != pos[b]:
                (ax, ay), (bx, by) = pos[a], pos[b]
                used.setdefault(a, []).append(math.atan2(by - ay, bx - ax))
                used.setdefault(b, []).append(math.atan2(ay - by, ax - bx))
        for lan in self.scene.lans if self.scene.settings.mode == "wired" and self.vp else []:
            bx, by = self.vp.to_canvas(lan.x, lan.y)
            vertical, _ = lan_bus([pos[n] for n in lan.nodes if n in pos], bx, by)
            for n in lan.nodes:
                if n in pos and (pos[n][0] != bx if vertical else pos[n][1] != by):
                    d = (bx - pos[n][0], 0) if vertical else (0, by - pos[n][1])
                    used.setdefault(n, []).append(math.atan2(d[1], d[0]))
        return used

    @staticmethod
    def ranked_angles(used):
        """Directions around a node, the freest first (straight up wins ties)."""
        def gap(t):
            return min((abs(math.remainder(t - u, 2 * math.pi)) for u in used), default=math.pi)
        candidates = [math.radians(-90 + 15 * k) for k in range(24)]
        return sorted(candidates, key=lambda t: (-round(gap(t), 3), abs(math.remainder(t + math.pi / 2, 2 * math.pi))))

    @staticmethod
    def free_angle(used):
        """The direction farthest from every used one; straight up when nothing is used."""
        def gap(t):
            return min((abs(math.remainder(t - u, 2 * math.pi)) for u in used), default=math.pi)
        candidates = [math.radians(-90 + 15 * k) for k in range(24)]
        return max(candidates, key=lambda t: (round(gap(t), 3), -abs(math.remainder(t + math.pi / 2, 2 * math.pi))))

    def draw_link_label(self, ax, ay, bx, by, text, taken=None):
        """Text on the link, on a small patch of canvas colour turned to the link's angle, so the
        flows beside the link never cross it. A short link shows only the bandwidth; one too short
        for that shows nothing."""
        c = self.canvas
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        if length < 1:
            return
        room = length - 2 * NODE_R - 16
        font = tkfont.nametofont("TkSmallCaptionFont")
        if font.measure(text) > room:
            text = text.split(",")[0]
            if font.measure(text) > room:
                return
        deg = -math.degrees(math.atan2(dy, dx))
        if deg > 90 or deg < -90:  # keep the text upright
            deg -= 180 if deg > 0 else -180
        x, y = (ax + bx) / 2, (ay + by) / 2
        ux, uy = dx / length, dy / length
        hw, hh = font.measure(text) / 2 + 4, font.metrics("linespace") / 2
        patch = [v for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))
                 for v in (x + sx * hw * ux - sy * hh * uy, y + sx * hw * uy + sy * hh * ux)]
        bg = self.th["canvas"] if self.scene.settings.mode == "wired" else self.th["area"]
        c.create_polygon(*patch, fill=bg, outline="")
        try:
            c.create_text(x, y, text=text, fill=self.th["label"], angle=deg, font="TkSmallCaptionFont")
        except tk.TclError:  # Tk without rotated text
            c.create_text(x, y, text=text, fill=self.th["label"], font="TkSmallCaptionFont")
        if taken is not None:
            taken.add((min(patch[0::2]), min(patch[1::2]), max(patch[0::2]), max(patch[1::2])))

    # ------------------------------------------------------- zoom and pan
    def toggle_fullscreen(self):
        self.attributes("-fullscreen", not self.attributes("-fullscreen"))
        self.after(150, self.fit_view)

    def toggle_panel(self):
        """Hide the Properties / TCL / AWK panel to give the canvas the whole width."""
        if str(self.side) in self.pw.panes():
            self.pw.forget(self.side)
            self.panel_btn.configure(text="Show panel")
        else:
            self.pw.add(self.side, weight=2)
            self.panel_btn.configure(text="Hide panel")
        self.after(150, self.fit_view)

    def make_viewport(self, zoom, ox, oy):
        s = self.scene.settings
        return Viewport(s.width, s.height, max(self.canvas.winfo_width(), 100),
                        max(self.canvas.winfo_height(), 100), zoom=zoom, ox=ox, oy=oy)

    def zoom_by(self, factor, cx=None, cy=None):
        """Zoom around canvas pixel (cx, cy), the canvas centre by default."""
        if self.vp is None:
            return
        if cx is None:
            cx, cy = self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2
        zoom = min(max(self.zoom * factor, 0.25), 40.0)
        self.ox, self.oy = zoom_offset(self.vp, cx, cy, self.make_viewport(zoom, 0, 0))
        self.zoom = zoom
        self.request_redraw()

    def fit_view(self):
        """Wired: fill the canvas with the nodes. Wireless: show the whole topology."""
        self.zoom, self.ox, self.oy = 1.0, 0.0, 0.0
        nodes = self.scene.nodes
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if self.scene.settings.mode == "wired" and nodes and w > 100 and h > 100:
            base = self.make_viewport(1.0, 0, 0)
            xs = [n.x for n in nodes] + [lan.x for lan in self.scene.lans]
            ys = [n.y for n in nodes] + [lan.y for lan in self.scene.lans]
            # pixels around the nodes: room for agent boxes and applications when there are any
            room = 140 if self.scene.agents and self.show["agents"].get() else 70
            bw, bh = max(max(xs) - min(xs), 1.0), max(max(ys) - min(ys), 1.0)
            self.zoom = max(0.25, min(4.0, (w - 2 * room) / (bw * base.scale), (h - 2 * room) / (bh * base.scale)))
            vp = self.make_viewport(self.zoom, 0, 0)
            cx, cy = vp.to_canvas((max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2)
            self.ox, self.oy = w / 2 - cx, h / 2 - cy
        self._fit_pending = False
        self.redraw()

    def pan_start(self, e):
        self._pan_from = (e.x, e.y)

    def pan_move(self, e):
        if self._pan_from is None:
            return
        self.ox += e.x - self._pan_from[0]
        self.oy += e.y - self._pan_from[1]
        self._pan_from = (e.x, e.y)
        self.request_redraw()

    def pan_end(self):
        self._pan_from = None

    # ------------------------------------------------- movement preview
    def previewing(self) -> bool:
        return self.scene.settings.mode == "wireless" and self.preview_t.get() > 0

    def world_pos(self, n):
        """Node position at the preview time (start position when not previewing)."""
        if not self.previewing():
            return n.x, n.y
        moves = [(m.time, m.x, m.y, m.speed) for m in self.scene.movements if m.node == n.id]
        return position_at(n.x, n.y, moves, self.preview_t.get())

    def update_timebar(self):
        s = self.scene.settings
        if s.mode != "wireless":
            self.timebar.pack_forget()
            self.playing = False
            return
        if not self.timebar.winfo_manager():  # pack once; repacking would re-trigger <Configure>
            self.timebar.pack(side="bottom", fill="x", before=self.canvas)
        stop = max(s.stop_time, 0.001)
        self.time_scale.configure(to=stop)
        if self.preview_t.get() > stop:
            self.preview_t.set(stop)
        self.time_label.configure(text=f"t = {self.preview_t.get():.2f} s")
        self.play_btn.configure(text="Pause" if self.playing else "Play")

    def toggle_play(self):
        self.playing = not self.playing
        if self.playing and self.preview_t.get() >= self.scene.settings.stop_time:
            self.preview_t.set(0.0)
        self.redraw()
        if self.playing:
            self.after(50, self.play_tick)

    def play_tick(self):
        if not self.playing:
            return
        stop = self.scene.settings.stop_time
        t = min(self.preview_t.get() + stop / 200, stop)  # whole run plays in about 10 s
        self.preview_t.set(t)
        if t >= stop:
            self.playing = False
        self.request_redraw()
        if self.playing:
            self.after(50, self.play_tick)

    def draw_range(self, r: float, pos):
        """Range circles and in-range pairs at the preview time (display only)."""
        c, vp, nodes = self.canvas, self.vp, self.scene.nodes
        if self.show_connectivity.get():
            at = {n.id: self.world_pos(n) for n in nodes}
            for i, a in enumerate(nodes):
                for b in nodes[i + 1:]:
                    (ax, ay), (bx, by) = at[a.id], at[b.id]
                    if (ax - bx) ** 2 + (ay - by) ** 2 <= r * r:
                        c.create_line(*pos[a.id], *pos[b.id], fill=self.th["conn"], width=2)
        if self.show_range.get():
            rp = r * vp.scale
            for n in nodes:
                cx, cy = pos[n.id]
                c.create_oval(cx - rp, cy - rp, cx + rp, cy + rp, outline=self.th["range"], dash=(4, 4))

    def add_nodes(self):
        s = self.scene.settings
        rng = ranges(s) if s.mode == "wireless" else None
        step = round(rng[0] * 0.8, 1) if rng else round(s.width / 10, 1)  # wireless: chain stays connected
        fields = [("pattern", "Pattern", "combo", "Horizontal chain", PATTERNS),
                  ("count", "Number of nodes", "entry", "5", None),
                  ("x0", "Start X", "entry", fmt(round(s.width * 0.1, 1)), None),
                  ("y0", "Start Y", "entry", fmt(round(s.height * 0.1, 1)), None),
                  ("dx", "Spacing X", "entry", fmt(step), None),
                  ("dy", "Spacing Y", "entry", fmt(step), None),
                  ("cols", "Columns (grid)", "entry", "3", None)]

        def positions(v):
            return place_nodes(v["pattern"], int(v["count"]), float(v["x0"]), float(v["y0"]),
                               float(v["dx"]), float(v["dy"]), int(v["cols"]), s.width, s.height)

        def check(v):
            try:
                int(v["count"]), int(v["cols"]), [float(v[k]) for k in ("x0", "y0", "dx", "dy")]
            except ValueError:
                return "Count and columns must be whole numbers; the rest must be numbers."
            try:
                pts = positions(v)
            except ValueError as e:
                return str(e)
            if len(pts) > 500:
                return "Add at most 500 nodes at once."
            if any(not (0 <= x <= s.width and 0 <= y <= s.height) for x, y in pts):
                return f"Some nodes would fall outside the {s.width:g} x {s.height:g} topology."
            return None

        r = ask_form(self, "Add nodes", fields, check)
        if not r:
            return
        self.push()
        for x, y in positions(r):
            self.scene.add_node(x, y)
        self.changed()

    def hit(self, cx, cy):
        widths = getattr(self, "half_width", {})
        for kind, items, w in (("app", self.hit_apps, 18), ("agent", self.hit_agents, 21)):
            for obj, x, y in reversed(items):
                if abs(x - cx) <= widths.get(id(obj), w) and abs(y - cy) <= 9:
                    return (kind, obj)
        for n in reversed(self.scene.nodes):
            px, py = self.vp.to_canvas(*self.world_pos(n))
            if (px - cx) ** 2 + (py - cy) ** 2 <= (NODE_R + 2) ** 2:
                return ("node", n)
        for lan, seg in self.hit_lans:
            if dist_point_segment(cx, cy, *seg) <= HIT_PX + 2:
                return ("lan", lan)
        for f, seg in self.hit_flows:
            if dist_point_segment(cx, cy, *seg) <= HIT_PX:
                return ("flow", f)
        for l, seg in self.hit_links:
            if dist_point_segment(cx, cy, *seg) <= HIT_PX:
                return ("link", l)
        return None

    # ------------------------------------------------------------- mouse
    def on_press(self, e):
        self.canvas.focus_set()
        if self.vp is None:
            return
        t = self.tool.get()
        if t == "pan":
            self.pan_start(e)
            return
        hit = self.hit(e.x, e.y)
        if t == "select":
            self.set_sel(hit)
            if hit and hit[0] == "node" and self.previewing():
                self.status_msg("Showing nodes at t = %g s. Move the time slider to 0 to drag them."
                                % round(self.preview_t.get(), 2))
            elif hit and hit[0] in ("node", "lan"):  # a LAN's bus moves like a node
                self.drag_node = hit[1]
                self._drag_snap = self.snapshot()
        elif t == "node":
            if hit and hit[0] == "node":
                self.set_sel(hit)
                return
            x, y = self.vp.clamp(*self.vp.to_world(e.x, e.y))
            self.push()
            n = self.scene.add_node(float(round(x)), float(round(y)))
            self.sel = ("node", n)
            self.changed()
            self.after_idle(self.build_props)
        elif t == "link":
            self.two_click(hit, self.make_link)
        elif t == "lan":
            self.click_lan(hit)
        elif t in ("tcp", "udp", "ping"):
            self.two_click(hit, lambda a, b: self.make_flow(a, b, t))
        elif t == "agent":
            if hit and hit[0] == "node":
                self.push()
                a = self.scene.add_agent(hit[1].id, self.opt["agent"].get())
                self.sel = ("agent", a)
                self.changed()
                self.after_idle(self.build_props)
        elif t == "connect":
            self.click_connect(hit)
        elif t == "app":
            if hit and hit[0] == "agent":
                self.add_app(hit[1])
        elif t == "delete":
            if hit:
                self.delete_object(hit)

    def click_connect(self, hit):
        if not hit or hit[0] != "agent":
            self.cancel_pending()
            return
        a = hit[1]
        if self.pending_agent is None:
            if not agent_peers(a.type):
                self.status_msg(f"A {a.type} agent only receives. Click the sending agent first.")
                return
            self.pending_agent = a.id
            self.status_msg(f"Now click a {' or '.join(agent_peers(a.type))} agent on another node (Esc to cancel).")
            self.redraw()
            return
        src, self.pending_agent = self.scene.agent_by_id(self.pending_agent), None
        if src is None or src is a:
            self.cancel_pending()
        elif a.type not in agent_peers(src.type):
            self.cancel_pending()
            self.status_msg(f"{src.type} cannot connect to {a.type}.")
        else:
            self.push()
            src.peer = a.id
            self.sel = ("agent", src)
            self.changed()
            self.after_idle(self.build_props)

    def add_app(self, agent):
        kinds = agent_apps(agent.type)
        kind = self.opt["app"].get()
        if kind == "automatic":
            kind = kinds[0] if kinds else ""
        if kind not in kinds:
            self.status_msg(f"A {agent.type} agent can carry: {', '.join(kinds) or 'nothing'}.")
            return
        st = self.scene.settings.stop_time
        self.push()
        p = Application(agent.id, kind, round(st * 0.2, 2), round(st * 0.8, 2),
                        interval=1.0 if kind == "Ping" else None)
        self.scene.apps.append(p)
        self.sel = ("app", p)
        self.changed()
        self.after_idle(self.build_props)

    # ------------------------------------------------- right-click menus
    def on_double(self, e):
        hit = self.hit(e.x, e.y) if self.vp else None
        if self.tool.get() == "select" and hit and hit[0] == "link":
            self.drag_node = None
            self.setup_link(hit[1])

    def popup(self, e):
        hit = self.hit(e.x, e.y) if self.vp else None
        if not hit:
            return
        kind, obj = hit
        self.set_sel(hit)
        m = tk.Menu(self, tearoff=0)
        if kind == "link":
            m.add_command(label="Setup...", command=lambda: self.setup_link(obj))
            m.add_command(label="Reverse direction", command=lambda: self.reverse_link(obj))
        elif kind == "node" and self.scene.settings.mode == "wireless":
            m.add_command(label="Waypoint", command=lambda: self.add_movement(obj))
        elif kind == "agent":
            m.add_command(label="Add application", command=lambda: self.add_app(obj))
            if obj.peer is not None:
                m.add_command(label="Disconnect", command=lambda: self.disconnect_agent(obj))
        m.add_command(label="Delete", command=lambda: self.delete_object(hit))
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()

    def disconnect_agent(self, a):
        self.push()
        a.peer = None
        self.changed()
        self.after_idle(self.build_props)

    def reverse_link(self, l):
        self.push()
        l.a, l.b = l.b, l.a
        self.changed()
        self.after_idle(self.build_props)

    def setup_link(self, l):
        ids = [str(n.id) for n in self.scene.nodes]
        fields = [("a", "From node", "combo", l.a, ids), ("b", "To node", "combo", l.b, ids),
                  ("type", "Link type", "combo", "duplex-link" if l.duplex else "simplex-link",
                   ["duplex-link", "simplex-link"]),
                  ("queue", "Queue type", "combo", l.queue, QUEUE_TYPES),
                  ("bandwidth", "Capacity (e.g. 10Mb)", "entry", l.bandwidth, None),
                  ("delay", "Propagation delay (e.g. 10ms)", "entry", l.delay, None),
                  ("queue_limit", "Queue size (blank = default)", "entry", fmt(l.queue_limit), None)]

        def make(v):
            q = v["queue_limit"].strip()
            return Link(int(v["a"]), int(v["b"]), v["bandwidth"].strip(), v["delay"].strip(), v["queue"],
                        v["type"] == "duplex-link", int(q) if q else None, l.color)

        def check(v):
            try:
                new = make(v)
            except ValueError:
                return "Queue size must be a whole number."
            other = self.scene.find_link(new.a, new.b)
            if other is not None and other is not l:
                return "Those nodes are already linked."
            trial = Scene(nodes=self.scene.nodes, links=[new])
            return "\n".join(x for x in validate(trial) if x.startswith("Link ")) or None

        r = ask_form(self, "Link parameters setup", fields, check)
        if r:
            self.push()
            l.__dict__.update(make(r).__dict__)
            self.changed()
            self.after_idle(self.build_props)

    def on_drag(self, e):
        if self._pan_from is not None:
            self.pan_move(e)
            return
        if self.drag_node is None or self.vp is None:
            return
        if self._drag_snap is not None:
            self.history.push(self._drag_snap)
            self._drag_snap = None
        x, y = self.vp.clamp(*self.vp.to_world(e.x, e.y))
        x, y = float(round(x)), float(round(y))
        if (self.drag_node.x, self.drag_node.y) == (x, y):
            return
        self.drag_node.x, self.drag_node.y = x, y
        self._dragged = True
        # while dragging only the drawing follows the mouse; the TCL and Properties catch up
        # when the mouse rests or is released
        self.request_redraw()
        if self._details_job is not None:
            self.after_cancel(self._details_job)
        self._details_job = self.after(150, self._drag_details)

    def _drag_details(self):
        self._details_job = None
        self.refresh_preview()
        self.sync_props()

    def on_release(self, e):
        self.pan_end()
        if self._details_job is not None:
            self.after_cancel(self._details_job)
            self._details_job = None
        if self._dragged:
            self._dragged = False
            self.changed()
        self.drag_node = None
        self._drag_snap = None

    def on_motion(self, e):
        self.canvas.delete("rubber")
        if self.pending is None or self.vp is None:
            return
        n = self.scene.node_by_id(self.pending)
        if n is None:
            return
        ax, ay = self.vp.to_canvas(n.x, n.y)
        self.canvas.create_line(ax, ay, e.x, e.y, dash=(3, 3), fill=self.th["path"], tags="rubber")

    def two_click(self, hit, action):
        if not hit or hit[0] != "node":
            self.cancel_pending()
            return
        n = hit[1]
        if self.pending is None:
            self.pending = n.id
            self.status_msg("Now click the second node (Esc to cancel).")
            self.redraw()
        elif self.pending == n.id:
            self.cancel_pending()
        else:
            a, self.pending = self.pending, None
            action(a, n.id)

    def make_link(self, a, b):
        existing = self.scene.find_link(a, b)
        if existing:
            self.status_msg("Those nodes are already linked.")
            self.set_sel(("link", existing))
            return
        self.push()
        q = self.opt["queue_limit"].get().strip()
        l = Link(a, b, self.opt["bandwidth"].get().strip(), self.opt["delay"].get().strip(), self.opt["queue"].get(),
                 self.opt["type"].get() == "duplex-link", int(q) if q.isdigit() else None)
        self.scene.links.append(l)
        self.sel = ("link", l)
        self.changed()
        self.after_idle(self.build_props)

    def click_lan(self, hit):
        if hit and hit[0] == "node":
            nid = hit[1].id
            if nid in self.pending_lan:
                self.pending_lan.remove(nid)
            else:
                self.pending_lan.append(nid)
            picked = " ".join(str(n) for n in self.pending_lan) or "none"
            self.status_msg(f"LAN nodes: {picked}. Click empty space to make the LAN, Esc to cancel.")
            self.redraw()
        elif hit and hit[0] == "lan":
            self.set_sel(hit)
        elif len(self.pending_lan) >= 2:
            self.make_lan(self.pending_lan)
        else:
            self.status_msg("Click at least two nodes first, then empty space.")

    def make_lan(self, members):
        nodes = [n for n in (self.scene.node_by_id(i) for i in members) if n]
        cx, cy = sum(n.x for n in nodes) / len(nodes), sum(n.y for n in nodes) / len(nodes)
        if max(abs(n.y - cy) for n in nodes) < 30:  # nodes in a row: hang the bus below them
            cy -= 60
        elif max(abs(n.x - cx) for n in nodes) < 30:  # in a column: put it beside them
            cx += 60
        self.push()
        lan = Lan(list(members), self.opt["lan_bw"].get().strip(), self.opt["lan_delay"].get().strip(),
                  self.opt["lan_mac"].get(), x=float(round(cx)), y=float(round(cy)))
        self.scene.lans.append(lan)
        self.pending_lan = []
        self.sel = ("lan", lan)
        self.changed()
        self.after_idle(self.build_props)

    def make_flow(self, a, b, kind):
        st = self.scene.settings.stop_time
        start, stop = round(st * 0.2, 2), round(st * 0.8, 2)
        self.push()
        if kind == "tcp":
            f = Flow(a, b, "TCP", "TCP", "FTP", start, stop)
        elif kind == "ping":
            f = Flow(a, b, "Ping", app="Ping", start=start, stop=stop, interval=1.0)
        else:
            f = Flow(a, b, "UDP", app="CBR", start=start, stop=stop)
        self.scene.flows.append(f)
        self.sel = ("flow", f)
        self.changed()
        self.after_idle(self.build_props)

    # ------------------------------------------------------------ deleting
    def delete_object(self, sel):
        kind, obj = sel
        self.push()
        sc = self.scene
        if kind == "node":
            sc.remove_node(obj.id)
        elif kind == "link":
            sc.links = [l for l in sc.links if l is not obj]
        elif kind == "lan":
            sc.lans = [x for x in sc.lans if x is not obj]
        elif kind == "flow":
            sc.flows = [f for f in sc.flows if f is not obj]
        elif kind == "agent":
            sc.remove_agent(obj.id)
        elif kind == "app":
            sc.apps = [p for p in sc.apps if p is not obj]
        if self.sel is not None and (self.sel[1] is obj or kind in ("node", "agent")):
            self.sel = None
        self.changed()
        self.after_idle(self.build_props)

    def delete_selection(self):
        if self.sel:
            self.delete_object(self.sel)

    # -------------------------------------------------- properties panel
    def sync_props(self):
        for fn in self.prop_refresh:
            fn()

    def place_sash(self, _event=None):
        h = self.side.winfo_height()
        if self._sash_placed or h < 200:
            return
        self._sash_placed = True
        self.side.sashpos(0, int(h * 0.55))

    def scroll_area(self, parent) -> ttk.Frame:
        """A frame that scrolls up and down when its content is taller than the space."""
        c = tk.Canvas(parent, highlightthickness=0, borderwidth=0, background=self.th["bg"])
        bar = ttk.Scrollbar(parent, orient="vertical", command=c.yview)
        inner = ttk.Frame(c)
        win = c.create_window(0, 0, window=inner, anchor="nw")
        c.configure(yscrollcommand=bar.set)
        c.pack(side="left", fill="both", expand=True)

        def resize(_e=None):
            c.itemconfigure(win, width=c.winfo_width())
            c.configure(scrollregion=(0, 0, c.winfo_width(), max(inner.winfo_reqheight(), c.winfo_height())))
            if inner.winfo_reqheight() > c.winfo_height() + 1:
                if not bar.winfo_ismapped():
                    bar.pack(side="right", fill="y", before=c)
            elif bar.winfo_ismapped():
                bar.pack_forget()
                c.yview_moveto(0)

        c.bind("<Configure>", resize)
        inner.bind("<Configure>", resize)
        self.props_canvas = c

        def wheel(e):
            try:
                w = self.winfo_containing(e.x_root, e.y_root)
            except (KeyError, tk.TclError):  # Tk's own popups (a combobox list) are not Python widgets
                return
            while w is not None and w is not c:
                w = w.master
            if w is c and bar.winfo_ismapped():
                step = -1 if (getattr(e, "num", 0) == 4 or getattr(e, "delta", 0) > 0) else 1
                c.yview_scroll(step * 2, "units")

        for seq in ("<Button-4>", "<Button-5>", "<MouseWheel>"):
            self.bind_all(seq, wheel, add="+")
        return inner

    def build_props(self):
        self.props_canvas.yview_moveto(0)
        for w in self.props_frame.winfo_children():
            w.destroy()
        self.prop_refresh = []
        if not self.sel:
            ttk.Label(self.props_frame, wraplength=300, justify="left",
                      text="Nothing selected.\nUse the tools on the left to add nodes, links "
                           "and flows, then select an item to edit it.").pack(anchor="w", padx=4, pady=4)
            return
        kind, obj = self.sel
        grid = ttk.Frame(self.props_frame)
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)
        self.pf = grid
        row = 0
        wireless = self.scene.settings.mode == "wireless"

        if kind == "node":
            self.add_static(row, "Node", f"{obj.id}"); row += 1
            self.add_entry(row, "Label", self.getter(obj, "label"), self.setter(obj, "label", str)); row += 1
            self.add_entry(row, "X", self.getter(obj, "x"), self.setter(obj, "x", float)); row += 1
            self.add_entry(row, "Y", self.getter(obj, "y"), self.setter(obj, "y", float)); row += 1
        elif kind == "link":
            self.add_static(row, "Link", f"{obj.a} - {obj.b}"); row += 1
            self.add_entry(row, "Bandwidth", self.getter(obj, "bandwidth"), self.setter(obj, "bandwidth", str)); row += 1
            self.add_entry(row, "Delay", self.getter(obj, "delay"), self.setter(obj, "delay", str)); row += 1
            self.add_combo(row, "Queue", QUEUE_TYPES, self.getter(obj, "queue"), self.setter(obj, "queue", str)); row += 1
            self.add_entry(row, "Queue limit", self.getter(obj, "queue_limit"),
                           self.setter(obj, "queue_limit", int, allow_empty=True)); row += 1
            self.add_entry(row, "Color (nam)", self.getter(obj, "color"), self.setter(obj, "color", str)); row += 1
            self.add_check(row, "Duplex", obj, "duplex"); row += 1
            ttk.Button(grid, text="Setup...", command=lambda: self.setup_link(obj)).grid(
                row=row, column=1, sticky="e", padx=4, pady=4)
        elif kind == "lan":
            self.add_static(row, "LAN", f"{len(obj.nodes)} nodes, bus at ({fmt(obj.x)}, {fmt(obj.y)})"); row += 1
            self.add_entry(row, "Nodes", lambda: " ".join(str(n) for n in obj.nodes),
                           self.setter(obj, "nodes", lambda v: [int(x) for x in v.replace(",", " ").split()])); row += 1
            self.add_entry(row, "Bandwidth", self.getter(obj, "bandwidth"), self.setter(obj, "bandwidth", str)); row += 1
            self.add_entry(row, "Delay", self.getter(obj, "delay"), self.setter(obj, "delay", str)); row += 1
            self.add_combo(row, "MAC", LAN_MACS, self.getter(obj, "mac"), self.setter(obj, "mac", str)); row += 1
            self.add_combo(row, "Queue", LAN_QUEUES, self.getter(obj, "queue"), self.setter(obj, "queue", str)); row += 1
        elif kind == "flow":
            self.add_static(row, "Flow", f"{obj.src} -> {obj.dst}"); row += 1
            if obj.proto == "TCP":
                self.add_static(row, "Type", f"{obj.proto} / {obj.app}"); row += 1
                self.add_combo(row, "TCP variant", TCP_VARIANTS, self.getter(obj, "tcp_variant"),
                               self.setter(obj, "tcp_variant", str)); row += 1
                # blank = ns2 default
                for name, label, conv in (("window", "Window", int), ("tcp_packet_size", "Packet size", int),
                                          ("max_cwnd", "Max cwnd", int), ("window_init", "Initial window", int),
                                          ("tcp_tick", "TCP tick (s)", float), ("max_burst", "Max burst", int)):
                    self.add_entry(row, label, self.getter(obj, name),
                                   self.setter(obj, name, conv, allow_empty=True)); row += 1
            elif obj.proto == "Ping":
                self.add_static(row, "Type", "Ping"); row += 1
                self.add_entry(row, "Interval (s)", self.getter(obj, "interval"),
                               self.setter(obj, "interval", float, allow_empty=True)); row += 1
            else:
                set_app = self.setter(obj, "app", str)

                def change_app(v, set_app=set_app):
                    set_app(v)
                    self.after_idle(self.build_props)  # fields depend on the app

                self.add_combo(row, "Application", UDP_APPS, self.getter(obj, "app"), change_app); row += 1
                row = self.traffic_fields(row, obj, obj.app)
            self.add_entry(row, "Start (s)", self.getter(obj, "start"), self.setter(obj, "start", float)); row += 1
            self.add_entry(row, "Stop (s)", self.getter(obj, "stop"), self.setter(obj, "stop", float)); row += 1

        elif kind == "agent":
            self.add_static(row, "Agent", f"{obj.id} on node {obj.node}"); row += 1

            def change_type(v):
                if v != obj.type:
                    self.push()
                    obj.type = v
                    self.changed()
                    self.after_idle(self.build_props)  # fields depend on the type

            self.add_combo(row, "Type", AGENT_TYPES, self.getter(obj, "type"), change_type); row += 1
            self.add_static(row, "Connected to", "none" if obj.peer is None else f"agent {obj.peer}"); row += 1
            names = [("packet_size", "Packet size", int)] if obj.type in ("UDP", "Ping") else []
            if obj.type in TCP_VARIANTS:
                names = [("packet_size", "Packet size", int), ("window", "Window", int), ("max_cwnd", "Max cwnd", int),
                         ("window_init", "Initial window", int), ("tcp_tick", "TCP tick (s)", float),
                         ("max_burst", "Max burst", int)]
            for name, label, conv in names:  # blank = ns2 default
                self.add_entry(row, label, self.getter(obj, name),
                               self.setter(obj, name, conv, allow_empty=True)); row += 1
            if obj.type in TCP_VARIANTS + ["UDP", "Ping"]:
                self.add_entry(row, "Color (nam)", self.getter(obj, "color"), self.setter(obj, "color", str)); row += 1
            if obj.type in TCP_VARIANTS:  # "time cwnd" lines every 0.1 s, plotted after a run
                self.add_entry(row, "cwnd file", self.getter(obj, "cwnd_file"), self.setter(obj, "cwnd_file", str))
                row += 1
        elif kind == "app":
            agent = self.scene.agent_by_id(obj.agent)
            self.add_static(row, "Application", f"on agent {obj.agent}"); row += 1
            set_type = self.setter(obj, "type", str)

            def change_kind(v):
                set_type(v)
                self.after_idle(self.build_props)

            self.add_combo(row, "Type", agent_apps(agent.type) if agent else [], self.getter(obj, "type"),
                           change_kind); row += 1
            if obj.type in UDP_APPS:
                row = self.traffic_fields(row, obj, obj.type)
            elif obj.type == "Ping":
                # a list like "0.1 0.2 0.5" replaces start, stop and interval
                self.add_entry(row, "Send times (s)", lambda: " ".join(fmt(float(t)) for t in obj.times),
                               self.setter(obj, "times", lambda v: [float(t) for t in v.replace(",", " ").split()]))
                row += 1
                self.add_entry(row, "Interval (s)", self.getter(obj, "interval"),
                               self.setter(obj, "interval", float, allow_empty=True)); row += 1
            self.add_entry(row, "Start (s)", self.getter(obj, "start"), self.setter(obj, "start", float)); row += 1
            self.add_entry(row, "Stop (s)", self.getter(obj, "stop"), self.setter(obj, "stop", float)); row += 1

        if kind == "node" and wireless:
            self.build_movements(obj)
        ttk.Button(self.props_frame, text="Delete", command=self.delete_selection).pack(anchor="e", pady=(8, 0))

    def traffic_fields(self, row, obj, kind) -> int:
        """CBR, Exponential and Pareto settings of a flow or an application."""
        self.add_entry(row, "Packet size", self.getter(obj, "packet_size"),
                       self.setter(obj, "packet_size", int)); row += 1
        self.add_entry(row, "Rate", self.getter(obj, "rate"), self.setter(obj, "rate", str)); row += 1
        if kind == "CBR":
            self.add_entry(row, "Interval (s)", self.getter(obj, "interval"),
                           self.setter(obj, "interval", float, allow_empty=True)); row += 1
            self.add_check(row, "Random", obj, "random"); row += 1
        else:
            self.add_entry(row, "Burst time (s)", self.getter(obj, "burst_time"),
                           self.setter(obj, "burst_time", float)); row += 1
            self.add_entry(row, "Idle time (s)", self.getter(obj, "idle_time"),
                           self.setter(obj, "idle_time", float)); row += 1
            if kind == "Pareto":
                self.add_entry(row, "Shape", self.getter(obj, "shape"), self.setter(obj, "shape", float)); row += 1
        return row

    def add_movement(self, node) -> bool:
        last = max((m.time for m in self.scene.movements if m.node == node.id), default=0.0)
        fields = [("time", "Time (s)", "entry", fmt(last + 1.0), None),
                  ("x", "Target X", "entry", fmt(node.x), None),
                  ("y", "Target Y", "entry", fmt(node.y), None),
                  ("speed", "Speed (m/s)", "entry", "5", None)]

        def check(v):
            try:
                [float(v[k]) for k in ("time", "x", "y", "speed")]
            except ValueError:
                return "All values must be numbers."
            return None

        r = ask_form(self, "Add movement", fields, check)
        if r:
            self.push()
            self.scene.movements.append(Movement(node.id, float(r["time"]), float(r["x"]),
                                                 float(r["y"]), float(r["speed"])))
            self.changed()
            self.after_idle(self.build_props)
        return bool(r)

    def build_movements(self, node):
        box = ttk.LabelFrame(self.props_frame, text="Movements", padding=4)
        box.pack(fill="both", expand=True, pady=(8, 0))
        cols = ("time", "x", "y", "speed")
        tv = ttk.Treeview(box, columns=cols, show="headings", height=4)
        for col in cols:
            tv.heading(col, text=col)
            tv.column(col, width=60, anchor="center")
        tv.pack(fill="both", expand=True)

        def fill():
            tv.delete(*tv.get_children())
            for i, m in enumerate(self.scene.movements):
                if m.node == node.id:
                    tv.insert("", "end", iid=str(i), values=(fmt(m.time), fmt(m.x), fmt(m.y), fmt(m.speed)))

        def add():
            if self.add_movement(node):
                fill()

        def remove():
            picked = tv.selection()
            if not picked:
                return
            self.push()
            drop = {int(i) for i in picked}
            self.scene.movements = [m for i, m in enumerate(self.scene.movements) if i not in drop]
            self.changed()
            fill()

        bar = ttk.Frame(box)
        bar.pack(fill="x", pady=(4, 0))
        ttk.Button(bar, text="Add...", command=add).pack(side="left")
        ttk.Button(bar, text="Remove", command=remove).pack(side="left", padx=4)
        fill()

    # field helpers -------------------------------------------------------
    def getter(self, obj, name):
        return lambda: fmt(getattr(obj, name))

    def setter(self, obj, name, conv, allow_empty=False):
        def set_(text):
            text = text.strip()
            try:
                val = None if (allow_empty and text == "") else conv(text)
            except ValueError:
                self.status_msg(f"Bad value for {name}: '{text}'")
                return False
            if getattr(obj, name) == val:
                return True
            self.push()
            setattr(obj, name, val)
            self.changed()
            return True
        return set_

    def add_static(self, row, label, text):
        ttk.Label(self.pf, text=label).grid(row=row, column=0, sticky="w", padx=4, pady=2)
        ttk.Label(self.pf, text=text, font=self.font_bold).grid(row=row, column=1, sticky="w", padx=4, pady=2)

    def add_entry(self, row, label, get, set_):
        ttk.Label(self.pf, text=label).grid(row=row, column=0, sticky="w", padx=4, pady=2)
        var = tk.StringVar(value=get())
        ent = ttk.Entry(self.pf, textvariable=var, width=16)
        ent.grid(row=row, column=1, sticky="ew", padx=4, pady=2)

        def commit(_e=None):
            if var.get() == get():
                return
            if not set_(var.get()):
                var.set(get())

        ent.bind("<Return>", commit)
        ent.bind("<FocusOut>", commit)
        self.prop_refresh.append(lambda: var.set(get()))

    def add_combo(self, row, label, values, get, set_):
        ttk.Label(self.pf, text=label).grid(row=row, column=0, sticky="w", padx=4, pady=2)
        var = tk.StringVar(value=get())
        cb = ttk.Combobox(self.pf, textvariable=var, values=values, state="readonly", width=16)
        cb.grid(row=row, column=1, sticky="ew", padx=4, pady=2)
        cb.bind("<<ComboboxSelected>>", lambda e: set_(var.get()))
        self.prop_refresh.append(lambda: var.set(get()))

    def add_check(self, row, label, obj, name):
        var = tk.BooleanVar(value=bool(getattr(obj, name)))

        def toggle():
            self.push()
            setattr(obj, name, bool(var.get()))
            self.changed()

        ttk.Checkbutton(self.pf, text=label, variable=var, command=toggle).grid(
            row=row, column=0, columnspan=2, sticky="w", padx=4, pady=2)

    # ------------------------------------------------------------ preview
    # ------------------------------------------------------------ AWK tab
    def build_awk_tab(self, tabs):
        """AWK code run on the trace file, like `exec awk -f x.awk x.tr` in coursework scripts."""
        f = ttk.Frame(tabs, padding=4)
        tabs.add(f, text="AWK")
        self.awk_tab = f
        self.awk_trusted = False   # code from an opened file runs only after the user edits or runs it
        self.last_trace = None
        bar = ttk.Frame(f)
        bar.pack(side="top", fill="x", pady=(0, 4))
        for text, cmd in (("Run on trace", self.awk_run), ("Example", self.awk_example),
                          ("Load .awk...", self.awk_load), ("Save .awk...", self.awk_save)):
            ttk.Button(bar, text=text, command=cmd).pack(side="left", padx=(0, 4))
        ttk.Label(f, text="Runs on the trace after each Run with ns2. Output:").pack(side="bottom", anchor="w")
        self.awk_out = tk.Text(f, width=44, height=4, wrap="word", font="TkFixedFont", state="disabled")
        self.awk_out.pack(side="bottom", fill="x")
        self.awk_text = tk.Text(f, wrap="none", width=44, height=8, font="TkFixedFont", undo=True)
        self.awk_text.pack(side="top", fill="both", expand=True)
        self.awk_text.bind("<<Modified>>", self.awk_modified)
        self.awk_text.bind("<FocusOut>", lambda e: self.awk_commit())

    def awk_modified(self, _e=None):
        if self.awk_text.edit_modified():
            self.awk_trusted = True  # typed by the user
            self.awk_text.edit_modified(False)

    def awk_load_text(self):
        """Show the scene's AWK code without trusting it."""
        self.awk_text.delete("1.0", "end")
        self.awk_text.insert("1.0", self.scene.settings.awk)
        self.awk_text.edit_modified(False)
        self.awk_text.edit_reset()

    def awk_commit(self):
        code = self.awk_text.get("1.0", "end-1c")
        if code != self.scene.settings.awk:
            self.push()
            self.scene.settings.awk = code
            self.changed()

    def awk_show(self, text):
        self.awk_out.configure(state="normal")
        self.awk_out.delete("1.0", "end")
        self.awk_out.insert("1.0", text)
        self.awk_out.configure(state="disabled")

    def awk_example(self):
        self.awk_text.delete("1.0", "end")
        self.awk_text.insert("1.0", AWK_EXAMPLE)
        self.awk_commit()

    def awk_load(self):
        p = filedialog.askopenfilename(parent=self, filetypes=[("AWK script", "*.awk"), ("All files", "*.*")])
        if not p:
            return
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as fh:
                code = fh.read()
        except OSError as e:
            messagebox.showerror("Cannot open", str(e), parent=self)
            return
        self.awk_text.delete("1.0", "end")
        self.awk_text.insert("1.0", code)
        self.awk_commit()

    def awk_save(self):
        self.awk_commit()
        p = filedialog.asksaveasfilename(parent=self, defaultextension=".awk", filetypes=[("AWK script", "*.awk")])
        if p:
            try:
                with open(p, "w", encoding="utf-8") as fh:
                    fh.write(self.scene.settings.awk)
            except OSError as e:
                messagebox.showerror("Cannot save", str(e), parent=self)

    def awk_run(self):
        self.awk_commit()
        if not self.scene.settings.awk.strip():
            self.awk_show("Type AWK code above, or press Example.")
            return
        self.awk_trusted = True
        trace = self.last_trace
        if not trace or not os.path.isfile(trace):
            trace = filedialog.askopenfilename(parent=self, title="Trace file to run the AWK code on",
                                               filetypes=[("ns2 trace", "*.tr"), ("All files", "*.*")])
            if not trace:
                return
            self.last_trace = trace
        self.awk_show(f"{os.path.basename(trace)}:\n{run_awk(self.scene.settings.awk, trace)}")

    def refresh_preview(self):
        sc = self.scene
        errs = validate(sc)
        if sc.source_tcl:
            text = sc.source_tcl  # shown and exported exactly as pasted
        elif errs:
            text = "# Cannot generate TCL yet. Fix these first:\n" + "\n".join(f"#  - {e}" for e in errs) + "\n"
        else:
            text = generate(sc)
        if hasattr(self, "tabs"):
            self.tabs.tab(self.prev_tab, text="TCL (pasted script)" if sc.source_tcl else "TCL preview")
        top = self.preview.yview()[0]
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        self.preview.insert("1.0", text)
        self.preview.configure(state="disabled")
        self.preview.yview_moveto(top)
        lans = f"{len(sc.lans)} LAN{'s' if len(sc.lans) != 1 else ''}, " if sc.lans else ""
        summary = (f"{sc.settings.mode}  |  {len(sc.nodes)} nodes, {len(sc.links)} links, {lans}"
                   f"{len(sc.flows)} flows")
        if errs:
            summary += f"  |  {len(errs)} problem(s)"
        if sc.source_tcl:
            summary += "  |  TCL: the pasted script, unchanged"
        self.status_msg(summary)

    def copy_tcl(self):
        errs = [] if self.scene.source_tcl else validate(self.scene)  # a pasted script goes out as it is
        if errs:
            messagebox.showerror("Cannot copy", "\n".join(errs), parent=self)
            return
        self.clipboard_clear()
        self.clipboard_append(script(self.scene))
        self.status_msg("TCL copied to clipboard.")

    # ------------------------------------------------------------ settings
    def edit_settings(self):
        s = self.scene.settings
        fields = [
            ("mode", "Mode", "combo", s.mode, ["wired", "wireless"]),
            ("stop_time", "Stop time (s)", "entry", fmt(s.stop_time), None),
            ("trace_file", "Trace file", "entry", s.trace_file, None),
            ("nam_file", "NAM file", "entry", s.nam_file, None),
            ("run_nam", "Open NAM when done", "check", s.run_nam, None),
            ("run_xgraph", "Open xgraph with the cwnd files", "check", s.run_xgraph, None),
            ("width", "Topology width", "entry", fmt(s.width), None),
            ("height", "Topology height", "entry", fmt(s.height), None),
            ("routing", "Routing (wireless)", "combo", s.routing, ROUTING),
            ("mac", "MAC (wireless)", "combo", s.mac, MAC_TYPES),
            ("prop", "Propagation (wireless)", "combo", s.prop, PROP_MODELS),
            ("ifq", "Interface queue (wireless)", "combo", s.ifq, IFQ_TYPES),
            ("ifq_len", "Queue length (wireless)", "entry", fmt(s.ifq_len), None),
            ("antenna", "Antenna (wireless)", "combo", s.antenna, ANTENNAS),
            ("phy", "Phy (wireless)", "combo", s.phy, PHY_TYPES),
            ("channel", "Channel (wireless)", "combo", s.channel, CHANNELS),
            ("ll", "Link layer (wireless)", "combo", s.ll, LL_TYPES),
        ]

        def check(v):
            try:
                if float(v["stop_time"]) <= 0 or float(v["width"]) <= 0 or float(v["height"]) <= 0:
                    return "Stop time and topology size must be > 0."
                int(v["ifq_len"])
            except ValueError:
                return "Stop time, size and queue length must be numbers."
            return None

        r = ask_form(self, "Simulation settings", fields, check)
        if not r:
            return
        self.push()
        old_w, old_h, old_mode = s.width, s.height, s.mode
        s.mode = r["mode"]
        s.stop_time = float(r["stop_time"])
        s.trace_file, s.nam_file = r["trace_file"].strip(), r["nam_file"].strip()
        s.run_nam, s.run_xgraph = bool(r["run_nam"]), bool(r["run_xgraph"])
        s.width, s.height = float(r["width"]), float(r["height"])
        if s.mode != old_mode and (s.width, s.height) == (old_w, old_h):
            s.width, s.height = DEFAULT_SIZE[s.mode]
        s.routing, s.mac, s.prop, s.ifq = r["routing"], r["mac"], r["prop"], r["ifq"]
        s.ifq_len = int(r["ifq_len"])
        s.antenna, s.phy, s.channel, s.ll = r["antenna"], r["phy"], r["channel"], r["ll"]
        rx, ry = s.width / old_w, s.height / old_h
        if rx != 1 or ry != 1:
            for n in self.scene.nodes:
                n.x, n.y = round(n.x * rx, 2), round(n.y * ry, 2)
            for m in self.scene.movements:
                m.x, m.y = round(m.x * rx, 2), round(m.y * ry, 2)
        self.sel = None
        self.dirty = True
        dropped = self.check_source()
        self.refresh_all()
        if dropped:
            self.status_msg("The settings changed, so the TCL is ns2gen's now, not the pasted script. "
                            "Ctrl+Z brings the script back.")

    def edit_radio(self):
        s = self.scene.settings
        traces = [("agent_trace", "Agent trace"), ("router_trace", "Router trace"),
                  ("mac_trace", "MAC trace"), ("movement_trace", "Movement trace")]
        fields = [(k, label, "check", getattr(s, k), None) for k, label in traces]
        # blank = ns2 default, not written to the script
        fields += [(name, f"{name} ({note})", "entry", s.radio.get(name, ""), None)
                   for name, _, note in RADIO_PARAMS]

        def radio_of(v):
            return {name: v[name].strip() for name, _, _ in RADIO_PARAMS if v[name].strip()}

        r = ask_form(self, "Wireless radio and traces (blank = ns2 default)", fields,
                     lambda v: "\n".join(radio_errors(radio_of(v))) or None)
        if not r:
            return
        self.push()
        for k, _ in traces:
            setattr(s, k, bool(r[k]))
        s.radio = radio_of(r)
        self.changed()

    def use_80211b(self):
        self.push()
        self.scene.settings.radio = dict(RADIO_80211B)
        self.changed()
        self.status_msg("Radio set to NSG2 802.11b values: range is about 22.5 m, place nodes closer.")

    def load_preset(self):
        p = filedialog.askopenfilename(parent=self, filetypes=[("Wireless preset", "*.json"), ("All", "*")])
        if not p:
            return
        try:
            with open(p, "r", encoding="utf-8") as fh:
                d = json.load(fh)
            if not isinstance(d, dict):
                raise ValueError("A preset file must hold a JSON object.")
            trial = copy.deepcopy(self.scene.settings)
            trial.apply_preset(d)  # fails before touching the scene
        except (OSError, ValueError) as e:
            messagebox.showerror("Cannot load preset", str(e), parent=self)
            return
        self.push()
        self.scene.settings.apply_preset(d)
        self.changed()
        self.status_msg(f"Loaded wireless preset {os.path.basename(p)}")

    def save_preset(self):
        p = filedialog.asksaveasfilename(parent=self, defaultextension=".json",
                                         filetypes=[("Wireless preset", "*.json")])
        if not p:
            return
        try:
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(self.scene.settings.preset(), fh, indent=2)
        except OSError as e:
            messagebox.showerror("Cannot save preset", str(e), parent=self)
            return
        self.status_msg(f"Saved wireless preset {os.path.basename(p)}")

    # --------------------------------------------------------------- files
    def confirm_discard(self) -> bool:
        if not self.dirty:
            return True
        ans = messagebox.askyesnocancel("Unsaved changes", "Save changes first?", parent=self)
        if ans is None:
            return False
        if ans:
            return self.save()
        return True

    def new_window(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, [root, os.environ.get("PYTHONPATH")])))
        subprocess.Popen([sys.executable, "-m", "ns2gen"], env=env, start_new_session=True)

    # -------------------------------------------------------- TCL import
    def paste_tcl(self, initial=""):
        """Paste an ns2 script, get the diagram. Undo brings back the previous scene."""
        win = tk.Toplevel(self)
        win.title("Paste TCL code")
        win.geometry("760x560")
        ttk.Label(win, padding=(8, 6), text="Paste an ns2 script (NSG2, ns2gen or hand-written), "
                                            "then press Make diagram.").pack(anchor="w")
        bar = ttk.Frame(win, padding=(8, 0, 8, 8))
        bar.pack(side="bottom", fill="x")
        report = tk.Text(win, height=7, wrap="word", font="TkFixedFont", state="disabled")
        report.pack(side="bottom", fill="x", padx=8)
        code = tk.Text(win, wrap="none", font="TkFixedFont", undo=True)
        code.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        code.insert("1.0", initial)
        code.focus_set()

        def show(text):
            report.configure(state="normal")
            report.delete("1.0", "end")
            report.insert("1.0", text)
            report.configure(state="disabled")

        def make():
            r = import_tcl(code.get("1.0", "end-1c"))
            if not r.scene.nodes:
                show("No nodes found. The script needs lines like: set n0 [$ns node]")
                return
            self.push()
            self.scene, self.sel, self.dirty = r.scene, None, True
            self.refresh_all()
            errs = validate(self.scene)
            lines = [f"Made a diagram with {len(r.scene.nodes)} nodes, {len(r.scene.links)} links, "
                     f"{len(r.scene.agents)} agents, {len(r.scene.apps)} applications. Ctrl+Z undoes it."]
            if r.scene.lans:
                n = len(r.scene.lans)
                lines[0] = lines[0].replace(" links,", f" links, {n} LAN{'s' if n != 1 else ''},")
            if r.notes:
                lines.append("\nNotes:")
                lines += [f"  {x}" for x in r.notes]
            if r.skipped:
                lines.append(f"\nLeft out ({len(r.skipped)} lines ns2gen does not handle):")
                lines += [f"  {x}" for x in r.skipped]
            if errs:
                lines.append("\nCheck these in the diagram:")
                lines += [f"  {e}" for e in errs]
            show("\n".join(lines))

        def load():
            p = filedialog.askopenfilename(parent=win, filetypes=[("TCL script", "*.tcl"), ("All files", "*.*")])
            if p:
                try:
                    with open(p, "r", encoding="utf-8", errors="replace") as fh:
                        text = fh.read()
                except OSError as e:
                    show(f"Cannot open the file: {e}")
                    return
                code.delete("1.0", "end")
                code.insert("1.0", text)
                make()

        ttk.Button(bar, text="Make diagram", command=make).pack(side="left")
        ttk.Button(bar, text="Load .tcl file...", command=load).pack(side="left", padx=6)
        ttk.Button(bar, text="Close", command=win.destroy).pack(side="right")
        return win, code, make

    def import_tcl_file(self):
        p = filedialog.askopenfilename(parent=self, filetypes=[("TCL script", "*.tcl"), ("All files", "*.*")])
        if not p:
            return
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError as e:
            messagebox.showerror("Cannot open", str(e), parent=self)
            return
        _win, _code, make = self.paste_tcl(text)
        make()

    def new(self, mode="wired"):
        if not self.confirm_discard():
            return
        self.scene = Scene()
        self.scene.settings.mode = mode
        self.scene.settings.width, self.scene.settings.height = DEFAULT_SIZE[mode]
        self.path = None
        self.dirty = False
        self.sel = None
        self.history.clear()
        self.refresh_all()

    def open(self):
        if not self.confirm_discard():
            return
        p = filedialog.askopenfilename(parent=self, filetypes=[("ns2gen scene", "*.json"), ("All files", "*.*")])
        if p:
            self.open_path(p)

    def open_path(self, p):
        try:
            self.scene = Scene.load(p)
        except (OSError, ValueError, KeyError, TypeError) as e:
            messagebox.showerror("Cannot open", f"{p}\n\n{e}", parent=self)
            return
        self.path = p
        self.dirty = False
        self.sel = None
        self.history.clear()
        self.awk_trusted = False  # AWK code from a file can call system(); run it only on request
        self.last_trace = None
        self.refresh_all()

    def save(self) -> bool:
        if not self.path:
            return self.save_as()
        try:
            self.scene.save(self.path)
        except OSError as e:
            messagebox.showerror("Cannot save", str(e), parent=self)
            return False
        self.dirty = False
        self.update_title()
        return True

    def save_as(self) -> bool:
        p = filedialog.asksaveasfilename(parent=self, defaultextension=".json",
                                         filetypes=[("ns2gen scene", "*.json")])
        if not p:
            return False
        self.path = p
        return self.save()

    def export_tcl(self):
        errs = [] if self.scene.source_tcl else validate(self.scene)
        if errs:
            messagebox.showerror("Cannot export", "Fix these first:\n\n" + "\n".join(errs), parent=self)
            return
        base = os.path.splitext(os.path.basename(self.path))[0] if self.path else "scenario"
        p = filedialog.asksaveasfilename(parent=self, defaultextension=".tcl", initialfile=base + ".tcl",
                                         filetypes=[("TCL script", "*.tcl")])
        if not p:
            return
        try:
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(script(self.scene))
        except OSError as e:
            messagebox.showerror("Cannot export", str(e), parent=self)
            return
        self.status_msg(f"Exported {p}. Run with: ns {os.path.basename(p)}")

    def quit_app(self):
        if self.confirm_discard():
            self.destroy()

    # ------------------------------------------------------------- run ns2
    def run_ns(self):
        errs = [] if self.scene.source_tcl else validate(self.scene)
        if errs:
            messagebox.showerror("Cannot run", "Fix these first:\n\n" + "\n".join(errs), parent=self)
            return
        exe = shutil.which("ns")
        if not exe:
            messagebox.showinfo(
                "ns2 not found",
                "The 'ns' program is not in PATH.\nTo set up ns2 and nam, run ns2gen-setup-ns2 in a "
                "terminal\n(or packaging/install.sh --with-ns2 from the source folder), then try again.\nYou can still use File > Export TCL.", parent=self)
            return
        workdir = tempfile.mkdtemp(prefix="ns2gen-")
        tcl = os.path.join(workdir, "scenario.tcl")
        run_scene = copy.deepcopy(self.scene)
        run_scene.settings.run_xgraph = False  # the container has no xgraph: plot here after the run
        if self.scene.source_tcl:
            # the pasted script runs as it is, except xgraph: the container has none, ns2gen plots instead
            text = re.sub(r"(?m)^(\s*)(exec xgraph\b)", r"\1# \2", self.scene.source_tcl)
        else:
            text = generate(run_scene)
        with open(tcl, "w", encoding="utf-8") as fh:
            fh.write(text)
        colors = agent_colors(self.scene)
        cwnd = [(a.cwnd_file, colors.get(a.id, "")) for a in self.scene.agents if a.cwnd_file]
        for name in [self.scene.settings.trace_file, self.scene.settings.nam_file] + [f for f, _ in cwnd]:
            folder = os.path.dirname(os.path.realpath(os.path.join(workdir, name)))
            if folder.startswith(os.path.realpath(workdir) + os.sep):  # ns2 does not create subfolders
                os.makedirs(folder, exist_ok=True)
        win = tk.Toplevel(self)
        win.title("ns2 output")
        txt = tk.Text(win, width=90, height=24, font="TkFixedFont")
        txt.pack(fill="both", expand=True)
        txt.insert("end", f"$ ns scenario.tcl   (in {workdir})\n\nrunning...\n")
        self.awk_commit()
        awk_code = self.scene.settings.awk if self.awk_trusted else ""
        awk_untrusted = bool(self.scene.settings.awk.strip()) and not self.awk_trusted
        results = queue.Queue()

        def work():
            log = os.path.join(workdir, "ns.log")
            try:
                with open(log, "w") as lf:
                    p = subprocess.run([exe, tcl], cwd=workdir, stdout=lf, stderr=subprocess.STDOUT, timeout=300)
                with open(log, "r", errors="replace") as lf:
                    out = lf.read()
                trace = os.path.join(workdir, self.scene.settings.trace_file)
                if p.returncode == 0 and os.path.isfile(trace):
                    out += f"\n--- analysis of {self.scene.settings.trace_file}\n{analyze_file(trace)}"
                    self.last_trace = trace
                    if awk_code.strip():
                        out += f"\n--- AWK output\n{run_awk(awk_code, trace)}"
                    elif awk_untrusted:
                        out += "\n--- AWK code from the opened file was not run. Press Run on trace in the AWK tab.\n"
                series = []
                for name, color in cwnd:
                    path = os.path.join(workdir, name)
                    if p.returncode == 0 and os.path.isfile(path):
                        series.append((name, color.lower(), read_xy(path)))
                results.put((p.returncode, out, series))
            except subprocess.TimeoutExpired:
                results.put((-1, "Timed out after 300 s.", []))
            except OSError as e:
                results.put((-1, str(e), []))

        def poll():
            try:
                code, out, series = results.get_nowait()
            except queue.Empty:
                if win.winfo_exists():
                    win.after(200, poll)
                return
            if win.winfo_exists():
                txt.insert("end", f"{out}\nexit code {code}\nfiles are in {workdir}\n")
                txt.see("end")
            if series:
                self.show_graph("cwnd: " + ", ".join(n for n, _, _ in series), series)
                if self.scene.settings.run_xgraph and shutil.which("xgraph"):
                    subprocess.Popen(["xgraph"] + [n for n, _, _ in series], cwd=workdir,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        threading.Thread(target=work, daemon=True).start()
        win.after(200, poll)

    def show_graph(self, title, series):
        series = [(name, self.tk_color(color, ""), pts) for name, color, pts in series]
        return GraphWindow(self, title, series)

    def plot_files(self):
        """Plot "x y" files like xgraph does, e.g. the cwnd files of a run."""
        paths = filedialog.askopenfilenames(parent=self, title="Plot cwnd or xgraph files")
        if not paths:
            return
        try:
            series = [(os.path.basename(p), "", read_xy(p)) for p in paths]
        except OSError as e:
            messagebox.showerror("Cannot read", str(e), parent=self)
            return
        self.show_graph("Plot: " + ", ".join(n for n, _, _ in series), series)

    def analyze_trace(self):
        p = filedialog.askopenfilename(parent=self, title="Analyze ns2 trace file",
                                       filetypes=[("ns2 trace", "*.tr"), ("All", "*")])
        if not p:
            return
        win = tk.Toplevel(self)
        win.title(f"Trace analysis: {os.path.basename(p)}")
        txt = tk.Text(win, width=100, height=30, font="TkFixedFont", wrap="none")
        txt.pack(fill="both", expand=True)
        txt.insert("end", f"{p}\n\nreading...\n")
        results = queue.Queue()

        def work():
            try:
                results.put(analyze_file(p))
            except OSError as e:
                results.put(f"Cannot read the file: {e}\n")

        def poll():
            try:
                text = results.get_nowait()
            except queue.Empty:
                if win.winfo_exists():
                    win.after(100, poll)
                return
            if win.winfo_exists():
                txt.delete("3.0", "end")
                txt.insert("end", text)

        threading.Thread(target=work, daemon=True).start()
        win.after(100, poll)

    def about(self):
        AboutWindow(self)

    # ------------------------------------------------------ open menus
    # Tk closes a dropdown only on a click or Esc. On Wayland (XWayland) it is not told when
    # the user switches to another app, so the menu stayed on screen. While one is open,
    # check that ns2gen still has the focus and close the menu the way Esc does if not.
    def watch_menus(self, _event=None):
        if self._menu_watch is None:
            self._menu_watch = self.after(300, self._check_menus)

    def open_menus(self) -> list:
        found = []

        def walk(w):
            for c in self.tk.splitlist(self.tk.call("winfo", "children", w)):
                c = str(c)
                if (str(self.tk.call("winfo", "class", c)) == "Menu" and self.tk.call("winfo", "ismapped", c)
                        and str(self.tk.call(c, "cget", "-type")) != "menubar"):
                    found.append(c)
                walk(c)
        walk(".")
        return found

    def _check_menus(self):
        self._menu_watch = None
        menus = self.open_menus()
        if not menus:
            return
        if str(self.tk.call("focus")) == "":  # another application has the focus
            try:
                self.tk.call("tk::MenuUnpost", max(menus, key=len))  # the deepest menu: unposts all
            except tk.TclError:
                pass
            for m in self.open_menus():  # anything left (a popup menu)
                try:
                    self.tk.call(m, "unpost")
                except tk.TclError:
                    pass
            return
        self._menu_watch = self.after(300, self._check_menus)

    def show_help(self, topic: str = ""):
        win = getattr(self, "help_win", None)
        if win is not None and win.winfo_exists():
            win.destroy()  # reopen on the asked page
        self.help_win = HelpWindow(self, topic, TOOLS, TOOL_HINTS)

    TOOL_ICONS = {"select": "pointer", "pan": "hand"}

    def make_tool_icons(self):
        """Icons in the theme's text colour, and in the accent colour for the picked tool."""
        self.icon_images = {}
        for key, shape in self.TOOL_ICONS.items():
            self.icon_images[key] = tuple(
                tk.PhotoImage(master=self, data=icons.png_base64(shape, 20, self.th[c])) for c in ("text", "accent"))

    def tool_icon_spec(self, key):
        plain, picked = self.icon_images[key]
        return (plain, "selected", picked)

    def toggle_dark(self):
        """The top bar button: pick the other of light and dark, whatever the desktop uses."""
        self.theme_choice.set("light" if self.th.dark else "dark")
        self.apply_theme()

    def set_theme_button(self):
        """A moon in light mode (click for dark), a sun in dark mode."""
        self.theme_btn_img = tk.PhotoImage(master=self, data=icons.png_base64(
            "sun" if self.th.dark else "moon", 16, self.th["text"]))
        self.theme_btn.configure(image=self.theme_btn_img)

    def check_system_theme(self, _event=None):
        """With the theme set to follow the desktop, pick up a change when the window gets focus."""
        now = time.monotonic()
        if self.theme_choice.get() != "system" or now - self._theme_checked < 3:
            return
        self._theme_checked = now
        if prefs.system_dark() != self.th.dark:
            self.apply_theme(save=False)

    def apply_theme(self, save: bool = True):
        if save:
            self.prefs["theme"] = self.theme_choice.get()
            self.prefs.pop("dark", None)
            prefs.save_prefs(self.prefs)
        dark = prefs.resolve_dark(self.theme_choice.get())
        if dark == self.th.dark:
            return
        self.th = theme.apply(self, dark)
        self.set_theme_button()
        self.make_tool_icons()
        for key in self.TOOL_ICONS:
            self.tool_buttons[key].configure(image=self.tool_icon_spec(key))
        theme.restyle_tree(self, self.th)
        self.canvas.configure(background=self.th["canvas"])
        self.props_canvas.configure(background=self.th["bg"])
        self.logo.configure(background=self.th["surface"])
        for w in self.winfo_children():
            if isinstance(w, GraphWindow):
                w.recolor()
        self.redraw()


def run(path=None):
    App(path).mainloop()
