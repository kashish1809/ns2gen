"""A small xgraph stand-in: line plots of "x y" files (cwnd over time). Tkinter."""
from __future__ import annotations

import math
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from typing import List, Tuple

Series = Tuple[str, str, List[Tuple[float, float]]]  # name, Tk colour, points
PALETTE = ["#d32f2f", "#00a86b", "#1565c0", "#ef6c00", "#6a1b9a", "#5d4037", "#c2185b", "#00838f"]


def nice_ticks(lo: float, hi: float, count: int = 6) -> List[float]:
    """Round tick values covering lo..hi, about count of them."""
    if hi <= lo:
        hi = lo + 1.0
    raw = (hi - lo) / count
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    ticks = [round(math.floor(lo / step) * step, 10)]
    while ticks[-1] < hi - step * 1e-9:  # the last tick reaches past the highest value
        ticks.append(round(ticks[-1] + step, 10))
    return ticks


class GraphWindow(tk.Toplevel):
    def __init__(self, master, title: str, series: List[Series],
                 xlabel: str = "time (s)", ylabel: str = "cwnd (packets)"):
        super().__init__(master)
        self.title(title)
        self.geometry("820x520")
        self.series = [(name, color or PALETTE[i % len(PALETTE)], pts) for i, (name, color, pts) in enumerate(series)]
        self.xlabel, self.ylabel = xlabel, ylabel
        self.canvas = tk.Canvas(self, bg=self.col("area", "white"), highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        bar = ttk.Frame(self, padding=4)
        bar.pack(fill="x")
        ttk.Label(bar, text=f"{len(self.series)} lines").pack(side="left")
        ttk.Button(bar, text="Close", command=self.destroy).pack(side="right")
        self.canvas.bind("<Configure>", lambda e: self.redraw())

    def col(self, key: str, default: str) -> str:
        """A colour from the main window's theme (ns2gen/theme.py), if it has one."""
        th = getattr(self.master, "th", None)
        return th[key] if th else default

    def line_color(self, color: str) -> str:
        th = getattr(self.master, "th", None)
        return th.named(color) if th else color

    def recolor(self) -> None:
        self.canvas.configure(background=self.col("area", "white"))
        self.redraw()

    def redraw(self) -> None:
        c = self.canvas
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        font = tkfont.nametofont("TkDefaultFont")
        fg, grid, frame = self.col("text", "black"), self.col("plot_grid", "#e6e6e6"), self.col("plot_frame", "#888888")
        legend_w = max((font.measure(name) for name, _, _ in self.series), default=0) + 40
        left, right, top, bottom = 70, w - legend_w - 10, 20, h - 45
        pts = [p for _, _, ps in self.series for p in ps]
        if not pts or right - left < 50 or bottom - top < 50:
            c.create_text(w / 2, h / 2, text="No data in the files." if not pts else "", fill=fg)
            return
        xt = nice_ticks(min(min(x for x, _ in pts), 0.0), max(x for x, _ in pts))
        yt = nice_ticks(min(min(y for _, y in pts), 0.0), max(y for _, y in pts))
        x0, x1, y0, y1 = xt[0], xt[-1], yt[0], yt[-1]

        def px(x: float) -> float:
            return left + (x - x0) / (x1 - x0) * (right - left)

        def py(y: float) -> float:
            return bottom - (y - y0) / (y1 - y0) * (bottom - top)

        for t in xt:
            c.create_line(px(t), top, px(t), bottom, fill=grid, dash=(2, 3))
            c.create_text(px(t), bottom + 4, anchor="n", text=f"{t:g}", fill=fg)
        for t in yt:
            c.create_line(left, py(t), right, py(t), fill=grid, dash=(2, 3))
            c.create_text(left - 6, py(t), anchor="e", text=f"{t:g}", fill=fg)
        c.create_rectangle(left, top, right, bottom, outline=frame)
        c.create_text((left + right) / 2, h - 6, anchor="s", text=self.xlabel, fill=fg)
        c.create_text(14, (top + bottom) / 2, text=self.ylabel, angle=90, fill=fg)
        for i, (name, color, ps) in enumerate(self.series):
            color = self.line_color(color)
            flat = [v for x, y in ps for v in (px(x), py(y))]
            if len(flat) >= 4:
                c.create_line(*flat, fill=color, width=2)
            elif flat:
                c.create_oval(flat[0] - 2, flat[1] - 2, flat[0] + 2, flat[1] + 2, fill=color, outline=color)
            ly = top + 10 + 20 * i
            c.create_line(right + 14, ly, right + 34, ly, fill=color, width=3)
            c.create_text(right + 40, ly, anchor="w", text=name, fill=fg)
