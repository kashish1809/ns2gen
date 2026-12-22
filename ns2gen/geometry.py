"""Canvas geometry helpers. No GUI imports, so they can be unit tested."""
from __future__ import annotations

import math
import random
from typing import List, Optional, Tuple

Seg = Tuple[float, float, float, float]


class Viewport:
    """Maps world coordinates (y up, like ns2/nam) to canvas pixels (y down)."""

    def __init__(self, world_w: float, world_h: float, canvas_w: float, canvas_h: float, pad: float = 30,
                 zoom: float = 1.0, ox: float = 0.0, oy: float = 0.0):
        """zoom multiplies the fit-to-canvas scale; (ox, oy) shifts the picture in pixels."""
        self.ww, self.wh, self.pad, self.ox, self.oy = world_w, world_h, pad, ox, oy
        sx = (canvas_w - 2 * pad) / world_w if world_w > 0 else 1.0
        sy = (canvas_h - 2 * pad) / world_h if world_h > 0 else 1.0
        self.scale = max(min(sx, sy), 0.01) * zoom

    def to_canvas(self, x: float, y: float) -> Tuple[float, float]:
        return self.pad + x * self.scale + self.ox, self.pad + (self.wh - y) * self.scale + self.oy

    def to_world(self, cx: float, cy: float) -> Tuple[float, float]:
        return (cx - self.pad - self.ox) / self.scale, self.wh - (cy - self.pad - self.oy) / self.scale

    def clamp(self, x: float, y: float) -> Tuple[float, float]:
        return min(max(x, 0.0), self.ww), min(max(y, 0.0), self.wh)


def dist_point_segment(px, py, ax, ay, bx, by) -> float:
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def offset_segment(ax, ay, bx, by, d: float) -> Seg:
    """Shift a segment sideways by d pixels (positive = left of travel direction on screen)."""
    dx, dy = bx - ax, by - ay
    L = math.hypot(dx, dy)
    if L == 0 or d == 0:
        return ax, ay, bx, by
    nx, ny = -dy / L * d, dx / L * d
    return ax + nx, ay + ny, bx + nx, by + ny


def trim_segment(ax, ay, bx, by, t: float) -> Seg:
    """Shorten a segment by t pixels at both ends (so arrows clear node circles)."""
    dx, dy = bx - ax, by - ay
    L = math.hypot(dx, dy)
    if L <= 2 * t or L == 0:
        return ax, ay, bx, by
    ux, uy = dx / L, dy / L
    return ax + ux * t, ay + uy * t, bx - ux * t, by - uy * t


def nice_step(scale: float, min_px: float = 40.0) -> float:
    """Smallest 'round' world step that is at least min_px pixels wide."""
    for step in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000):
        if step * scale >= min_px:
            return float(step)
    return 10000.0


PATTERNS = ["Horizontal chain", "Vertical chain", "Grid", "Random"]


def place_nodes(pattern: str, count: int, x0: float, y0: float, dx: float, dy: float,
                cols: int = 1, width: float = 0.0, height: float = 0.0,
                seed: Optional[int] = None) -> List[Tuple[float, float]]:
    """World positions for `count` new nodes. Chains and grids start at (x0, y0) and grow
    right and up by dx/dy; Random spreads them over the width x height topology."""
    if count < 1:
        raise ValueError("Number of nodes must be at least 1.")
    if pattern == "Horizontal chain":
        return [(x0 + i * dx, y0) for i in range(count)]
    if pattern == "Vertical chain":
        return [(x0, y0 + i * dy) for i in range(count)]
    if pattern == "Grid":
        if cols < 1:
            raise ValueError("Columns must be at least 1.")
        return [(x0 + (i % cols) * dx, y0 + (i // cols) * dy) for i in range(count)]
    if pattern == "Random":
        rng = random.Random(seed)
        return [(round(rng.uniform(0, width), 1), round(rng.uniform(0, height), 1)) for _ in range(count)]
    raise ValueError(f"Unknown pattern '{pattern}'.")


def position_at(x0: float, y0: float, moves, t: float) -> Tuple[float, float]:
    """Where a node is at time t, given its start position and its setdest moves as
    (time, x, y, speed) tuples. Like ns2: a move heads in a straight line toward its
    target at constant speed, stops on arrival, and a later move takes over from
    wherever the node is at that time."""
    x, y = x0, y0
    ordered = sorted(moves, key=lambda m: m[0])  # stable, like the generated script
    for i, (mt, tx, ty, speed) in enumerate(ordered):
        if mt > t:
            break
        end = ordered[i + 1][0] if i + 1 < len(ordered) else math.inf
        d = math.hypot(tx - x, ty - y)
        if d == 0 or speed <= 0:
            continue
        frac = min(1.0, speed * (min(t, end) - mt) / d)
        x, y = x + (tx - x) * frac, y + (ty - y) * frac
    return x, y


def zoom_offset(vp: Viewport, cx: float, cy: float, new: Viewport) -> Tuple[float, float]:
    """Offset for `new` (built with ox=oy=0) that keeps the world point under the
    canvas pixel (cx, cy) in `vp` at the same pixel after zooming."""
    px, py = new.to_canvas(*vp.to_world(cx, cy))
    return cx - px, cy - py


def lan_bus(points: List[Tuple[float, float]], bx: float, by: float, pad: float = 24.0):
    """The bus of a LAN drawn at (bx, by): (vertical, segment). Horizontal unless the members
    stand in a column; it reaches pad past the outermost member."""
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    vertical = bool(points) and (max(xs) - min(xs)) * 2 < (max(ys) - min(ys))
    if vertical:
        return True, (bx, min(ys + [by]) - pad, bx, max(ys + [by]) + pad)
    return False, (min(xs + [bx]) - pad, by, max(xs + [bx]) + pad, by)


class BoxGrid:
    """Boxes (x0, y0, x1, y1) on the canvas, bucketed in square cells so that finding the ones
    near a new box does not mean looking at all of them. Used to keep labels apart."""

    def __init__(self, cell: float = 64.0):
        self.cell = cell
        self.cells = {}

    def _keys(self, box):
        c = self.cell
        for gx in range(int(math.floor(box[0] / c)), int(math.floor(box[2] / c)) + 1):
            for gy in range(int(math.floor(box[1] / c)), int(math.floor(box[3] / c)) + 1):
                yield gx, gy

    def add(self, box) -> None:
        if box:
            for k in self._keys(box):
                self.cells.setdefault(k, []).append(box)

    def near(self, box, gap: float = 2) -> list:
        """Stored boxes in the cells box touches. A box in two cells comes twice: fine for
        telling free from taken and for ranking spots by how much is covered."""
        grown = (box[0] - gap, box[1] - gap, box[2] + gap, box[3] + gap)
        out = []
        for k in self._keys(grown):
            out.extend(self.cells.get(k, ()))
        return out

    def covered(self, box, gap: float = 2) -> float:
        """How much of box (grown by gap) the stored boxes cover, in square pixels."""
        x0, y0, x1, y1 = box[0] - gap, box[1] - gap, box[2] + gap, box[3] + gap
        return sum(max(0, min(x1, b[2]) - max(x0, b[0])) * max(0, min(y1, b[3]) - max(y0, b[1]))
                   for b in self.near(box, gap))

    def overlaps(self, box, gap: float = 2) -> bool:
        x0, y0, x1, y1 = box[0] - gap, box[1] - gap, box[2] + gap, box[3] + gap
        return any(x0 < b[2] and b[0] < x1 and y0 < b[3] and b[1] < y1 for b in self.near(box, gap))
