"""Tool icons drawn in code: anti-aliased PNG bytes in any colour, so they follow the theme.

No tkinter and no image files: shapes are polygons and round-ended strokes on a 24 x 24
grid, rendered with 4 x 4 supersampling and written as a PNG that Tk's PhotoImage reads.
"""
from __future__ import annotations

import base64
import math
import struct
import zlib
from typing import Callable, Dict, List, Tuple

Point = Tuple[float, float]


def _in_polygon(x: float, y: float, pts: List[Point]) -> bool:
    inside = False
    j = len(pts) - 1
    for i, (xi, yi) in enumerate(pts):
        xj, yj = pts[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _near_segment(x: float, y: float, a: Point, b: Point, r: float) -> bool:
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
    px, py = ax + t * dx - x, ay + t * dy - y
    return px * px + py * py <= r * r


# --- shapes on a 24 x 24 grid ---------------------------------------------------------
POINTER = [(5.5, 2.5), (5.5, 19.5), (9.6, 15.6), (12.4, 21.8), (15.2, 20.6), (12.4, 14.5), (18, 14.5)]

HAND_FINGERS = [((7.1, 6.2), (7.1, 13.0), 1.45), ((10.4, 3.6), (10.4, 12.5), 1.45),
                ((13.7, 4.4), (13.7, 12.5), 1.45), ((16.9, 7.0), (16.9, 13.5), 1.4)]
HAND_THUMB = ((3.9, 12.2), (6.9, 16.2), 1.45)
HAND_PALM = [(5.7, 12.0), (18.3, 12.0), (18.3, 16.0), (15.6, 21.6), (9.0, 21.6), (6.0, 17.6)]


def _pointer(x: float, y: float) -> bool:
    return _in_polygon(x, y, POINTER)


def _hand(x: float, y: float) -> bool:
    return (_in_polygon(x, y, HAND_PALM) or _near_segment(x, y, *HAND_THUMB)
            or any(_near_segment(x, y, a, b, r) for a, b, r in HAND_FINGERS))


def _sun(x: float, y: float) -> bool:
    if (x - 12) ** 2 + (y - 12) ** 2 <= 4.6 ** 2:
        return True
    for k in range(8):
        a = k * math.pi / 4
        c, s = math.cos(a), math.sin(a)
        if _near_segment(x, y, (12 + 7.6 * c, 12 + 7.6 * s), (12 + 10 * c, 12 + 10 * s), 1.15):
            return True
    return False


def _moon(x: float, y: float) -> bool:
    return (x - 12) ** 2 + (y - 12) ** 2 <= 9 ** 2 and (x - 16.5) ** 2 + (y - 8) ** 2 > 7.6 ** 2


SHAPES: Dict[str, Callable[[float, float], bool]] = {"pointer": _pointer, "hand": _hand, "sun": _sun, "moon": _moon}


def coverage(shape: str, size: int, samples: int = 4) -> List[List[float]]:
    """How much of each pixel the shape covers, 0..1."""
    inside = SHAPES[shape]
    k = 24.0 / size
    rows = []
    for py in range(size):
        row = []
        for px in range(size):
            hits = 0
            for sy in range(samples):
                for sx in range(samples):
                    if inside((px + (sx + 0.5) / samples) * k, (py + (sy + 0.5) / samples) * k):
                        hits += 1
            row.append(hits / (samples * samples))
        rows.append(row)
    return rows


def png(shape: str, size: int, color: str) -> bytes:
    """PNG bytes of the shape in color ("#rrggbb") on a transparent background."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    raw = b"".join(b"\x00" + bytes(v for a in row for v in (r, g, b, round(a * 255)))
                   for row in coverage(shape, size))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)  # 8-bit RGBA
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def png_base64(shape: str, size: int, color: str) -> str:
    return base64.b64encode(png(shape, size, color)).decode("ascii")
