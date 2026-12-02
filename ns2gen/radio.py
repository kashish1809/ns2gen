"""Wireless radio range from scene settings, computed the way ns2 decides reception.

ns2 receives a packet when its power is at least RXThresh_ (carrier sense: CSThresh_).
FreeSpace:     Pr = Pt Gt Gr lambda^2 / ((4 pi)^2 d^2 L)
TwoRayGround:  free space up to the crossover distance 4 pi ht hr / lambda, then
               Pr = Pt Gt Gr ht^2 hr^2 / (d^4 L)
Antennas sit 1.5 m high (ns2's Antenna/OmniAntenna Z_). Shadowing is random: no range.
No GUI imports.
"""
from __future__ import annotations

import math
from typing import Optional, Tuple

from .model import Settings

SPEED_OF_LIGHT = 299792458.0
ANTENNA_Z = 1.5
NS2_DEFAULTS = {"Gt_": 1.0, "Gr_": 1.0, "L_": 1.0, "freq_": 914e6, "Pt_": 0.28183815,
                "RXThresh_": 3.652e-10, "CSThresh_": 1.559e-11}


def ranges(s: Settings) -> Optional[Tuple[float, float]]:
    """(transmission range, carrier-sense range) in metres, or None when not computable."""
    if s.prop not in ("Propagation/TwoRayGround", "Propagation/FreeSpace"):
        return None
    try:
        v = {k: float(s.radio.get(k, d)) for k, d in NS2_DEFAULTS.items()}
    except ValueError:
        return None
    if any(x <= 0 or math.isinf(x) for x in v.values()):
        return None
    lam = SPEED_OF_LIGHT / v["freq_"]
    gain = v["Pt_"] * v["Gt_"] * v["Gr_"] / v["L_"]

    def reach(thresh: float) -> float:
        d_free = lam / (4 * math.pi) * math.sqrt(gain / thresh)
        if s.prop == "Propagation/FreeSpace" or d_free <= 4 * math.pi * ANTENNA_Z ** 2 / lam:
            return d_free
        return (gain * ANTENNA_Z ** 4 / thresh) ** 0.25

    return reach(v["RXThresh_"]), reach(v["CSThresh_"])
