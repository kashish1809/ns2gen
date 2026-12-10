"""Help and About windows. GUI only (imports tkinter)."""
from __future__ import annotations

import platform
import shutil
import sys
import tkinter as tk
import tkinter.font as tkfont
import webbrowser
from tkinter import ttk

from . import __version__
from .helptext import ISSUES_URL, PROJECT_URL, pages, parse


def _theme(widget):
    return getattr(widget.winfo_toplevel(), "th", None) or getattr(widget, "th", None)


def draw_logo(c: tk.Canvas, size: int) -> None:
    """The ns2gen icon (packaging/ns2gen.svg) drawn on a canvas: three linked nodes on blue."""
    k = size / 128
    c.create_rectangle(0, 0, size, size, fill="#0d47a1", outline="")
    pts = [(32, 40), (96, 40), (64, 92)]
    for (ax, ay), (bx, by) in ((pts[0], pts[1]), (pts[0], pts[2]), (pts[1], pts[2])):
        c.create_line(ax * k, ay * k, bx * k, by * k, fill="#ffffff", width=max(1, 5 * k), capstyle="round")
    for x, y in pts:
        r = 13 * k
        c.create_oval(x * k - r, y * k - r, x * k + r, y * k + r, fill="#ffe082", outline="#ffffff",
                      width=max(1, 4 * k))


class HelpWindow(tk.Toplevel):
    """Topics on the left, the page on the right, with a search box."""

    def __init__(self, app, topic: str = "", tools=(), hints=None):
        super().__init__(app)
        self.title("ns2gen Help")
        self.geometry("900x620")
        self.minsize(640, 420)
        self.pages = pages(tools, hints)
        th = _theme(app)

        side = ttk.Frame(self, style="Side.TFrame", padding=(10, 12))
        side.pack(side="left", fill="y")
        ttk.Label(side, text="Help", style="Brand.TLabel").pack(anchor="w", pady=(0, 8))
        self.query = tk.StringVar()
        search = ttk.Entry(side, textvariable=self.query, width=24)
        search.pack(fill="x", pady=(0, 8))
        self.query.trace_add("write", lambda *_: self.fill_topics())
        self.topics = tk.Listbox(side, activestyle="none", exportselection=False, width=24,
                                 font="TkDefaultFont", borderwidth=0)
        self.topics.pack(fill="both", expand=True)
        self.topics.bind("<<ListboxSelect>>", lambda e: self.show_selected())
        if th:
            self.topics.configure(background=th["surface"], foreground=th["text"],
                                  selectbackground=th["accent_soft"], selectforeground=th["accent"])
        ttk.Separator(self, orient="vertical").pack(side="left", fill="y")

        body = ttk.Frame(self, padding=(0, 0))
        body.pack(side="left", fill="both", expand=True)
        bar = ttk.Frame(body, padding=(12, 8))
        bar.pack(side="bottom", fill="x")
        ttk.Button(bar, text="Close", command=self.destroy).pack(side="right")
        ttk.Button(bar, text="Project page", command=lambda: webbrowser.open(PROJECT_URL)).pack(side="left")
        ttk.Button(bar, text="Report a problem", command=lambda: webbrowser.open(ISSUES_URL)).pack(
            side="left", padx=6)
        self.text = tk.Text(body, wrap="word", padx=24, pady=16, highlightthickness=0, cursor="arrow",
                            spacing1=2, spacing3=2)
        ys = ttk.Scrollbar(body, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=ys.set)
        ys.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self._tags(th)

        self.bind("<Escape>", lambda e: self.destroy())
        self.shown = []
        self.fill_topics()
        names = [t for t, _ in self.pages]
        self.select(names.index(topic) if topic in names else 0)
        search.focus_set()

    def _tags(self, th):
        base = tkfont.nametofont("TkDefaultFont").actual()
        fam, size = base["family"], base["size"]
        mono = tkfont.nametofont("TkFixedFont").actual()["family"]
        t = self.text
        surface = th["surface"] if th else "#ffffff"
        t.configure(background=surface, font=(fam, size + 1))
        t.tag_configure("h1", font=(fam, size + 9, "bold"), spacing1=4, spacing3=10,
                        foreground=th["text"] if th else "black")
        t.tag_configure("h2", font=(fam, size + 3, "bold"), spacing1=14, spacing3=4,
                        foreground=th["accent"] if th else "#1d4ed8")
        t.tag_configure("bold", font=(fam, size + 1, "bold"))
        t.tag_configure("code", font=(mono, size), background=th["sunken"] if th else "#eeeeee")
        t.tag_configure("bullet", lmargin1=8, lmargin2=26)
        t.tag_configure("para", lmargin1=0, lmargin2=0)
        t.tag_configure("gap", font=(fam, 3), spacing1=0, spacing3=0)
        t.tag_configure("hit", background="#ffe08a", foreground="#1f2328")

    def fill_topics(self):
        q = self.query.get().strip().lower()
        self.shown = [i for i, (title, body) in enumerate(self.pages) if not q or q in body.lower()]
        self.topics.delete(0, "end")
        for i in self.shown:
            self.topics.insert("end", "  " + self.pages[i][0])
        if self.shown:
            self.topics.selection_set(0)
            self.render(self.shown[0])
        else:
            self.render(None)

    def select(self, index: int):
        if index in self.shown:
            row = self.shown.index(index)
            self.topics.selection_clear(0, "end")
            self.topics.selection_set(row)
            self.topics.see(row)
            self.render(index)

    def show_selected(self):
        sel = self.topics.curselection()
        if sel:
            self.render(self.shown[sel[0]])

    def render(self, index):
        t = self.text
        t.configure(state="normal")
        t.delete("1.0", "end")
        if index is None:
            t.insert("end", "No help page mentions that.", ("para",))
        else:
            for kind, spans in parse(self.pages[index][1]):
                if kind == "gap":
                    t.insert("end", "\n", ("gap",))
                    continue
                if kind == "bullet":
                    t.insert("end", "•  ", ("bullet",))
                for style, text in spans:
                    tags = (kind,) + ((style,) if style else ())
                    t.insert("end", text, tags)
                t.insert("end", "\n", (kind,))
            q = self.query.get().strip()
            if q:
                start = "1.0"
                while True:
                    start = t.search(q, start, "end", nocase=True)
                    if not start:
                        break
                    end = f"{start}+{len(q)}c"
                    t.tag_add("hit", start, end)
                    start = end
        t.configure(state="disabled")
        t.yview_moveto(0)


class AboutWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.title("About ns2gen")
        self.resizable(False, False)
        self.transient(app)
        th = _theme(app)
        body = ttk.Frame(self, padding=(28, 24, 28, 16))
        body.pack(fill="both", expand=True)

        logo = tk.Canvas(body, width=72, height=72, highlightthickness=0, borderwidth=0,
                         background=th["bg"] if th else "#eeeeee")
        draw_logo(logo, 72)
        logo.grid(row=0, column=0, rowspan=3, sticky="n", padx=(0, 18))
        ttk.Label(body, text="ns2gen", style="Title.TLabel").grid(row=0, column=1, sticky="w")
        ttk.Label(body, text=f"Version {__version__}", style="Muted.TLabel").grid(row=1, column=1, sticky="w")
        ttk.Label(body, text="Draw a network, get an ns2 TCL script. Paste a script, get the diagram.",
                  wraplength=360, justify="left").grid(row=2, column=1, sticky="w", pady=(8, 0))

        info = ttk.Frame(body)
        info.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(18, 0))
        ns = shutil.which("ns")
        rows = [("License", "MIT"),
                ("Python", platform.python_version()),
                ("Tk", str(app.tk.call("info", "patchlevel"))),
                ("ns2", ns or "not found (Export TCL still works)"),
                ("System", f"{platform.system()} {platform.release()}")]
        for r, (k, v) in enumerate(rows):
            ttk.Label(info, text=k, style="Muted.TLabel").grid(row=r, column=0, sticky="w", padx=(0, 14), pady=1)
            ttk.Label(info, text=v).grid(row=r, column=1, sticky="w", pady=1)
        link = ttk.Button(info, text=PROJECT_URL.replace("https://", ""), style="Link.TButton",
                          command=lambda: webbrowser.open(PROJECT_URL), cursor="hand2")
        link.grid(row=len(rows), column=0, columnspan=2, sticky="w", pady=(10, 0))
        ttk.Label(info, text="Inspired by NSG2. Not affiliated with the ns2 project.",
                  style="Muted.TLabel").grid(row=len(rows) + 1, column=0, columnspan=2, sticky="w", pady=(4, 0))

        self.details = "\n".join(f"{k}: {v}" for k, v in [("ns2gen", __version__)] + rows) + \
            f"\nExecutable: {sys.executable}"
        bar = ttk.Frame(self, padding=(28, 0, 28, 18))
        bar.pack(fill="x")
        ttk.Button(bar, text="Close", style="Accent.TButton", command=self.destroy).pack(side="right")
        self.copy_btn = ttk.Button(bar, text="Copy version info", command=self.copy)
        self.copy_btn.pack(side="right", padx=8)
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Return>", lambda e: self.destroy())

    def copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.details)
        self.copy_btn.configure(text="Copied")
