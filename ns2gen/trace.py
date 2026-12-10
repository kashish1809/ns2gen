"""ns2 trace file analysis: packet counter and per-flow summary. Pure functions, no GUI.

Reads the two formats ns2gen scripts produce:
  wired     "r 1.01 0 1 cbr 500 ------- 2 0.1 2.1 0 71"
            event time from to type size flags fid src dst seq uid
  wireless  "r 1.01 _2_ AGT --- 0 cbr 532 [..] ------- [0:0 2:0 30 2] ..."
            event time _node_ layer reason uid type size [mac] flags [src dst ttl next]
The newer "-t" wireless format (use-newtrace) is not read.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

SENT, RECEIVED = "sent", "received"


@dataclass
class Record:
    event: str      # + - r d (wired), s r f D (wireless)
    time: float
    node: int       # where the event happened
    layer: str      # LINK for wired, else AGT RTR MAC IFQ ...
    ptype: str
    size: int
    uid: int
    flow: Optional[Tuple[str, str, str]]  # (label, src addr, dst addr), None if unknown
    role: Optional[str]  # SENT / RECEIVED at the flow end points, else None
    dropped: bool


@dataclass
class FlowStats:
    label: str
    src: str
    dst: str
    ptype: str
    sent: int = 0
    received: int = 0
    dropped: int = 0
    bytes_received: int = 0
    first_send: Optional[float] = None
    last_recv: Optional[float] = None
    delay_sum: float = 0.0
    delay_n: int = 0

    @property
    def loss_pct(self) -> float:
        return 100.0 * max(self.sent - self.received, 0) / self.sent if self.sent else 0.0

    @property
    def throughput_kbps(self) -> float:
        if self.first_send is None or self.last_recv is None or self.last_recv <= self.first_send:
            return 0.0
        return self.bytes_received * 8 / (self.last_recv - self.first_send) / 1000

    @property
    def avg_delay_ms(self) -> Optional[float]:
        return 1000 * self.delay_sum / self.delay_n if self.delay_n else None


@dataclass
class Analysis:
    lines: int = 0
    skipped: int = 0
    agent_lines: int = 0  # wireless AGT lines, needed for per-flow numbers
    wireless: bool = False
    counts: Dict[Tuple[str, str, str, int], List[int]] = field(default_factory=dict)  # -> [count, bytes]
    flows: Dict[Tuple[str, str, str], FlowStats] = field(default_factory=dict)


def _addr_node(addr: str) -> int:
    return int(addr.split(".")[0])


def parse_line(line: str) -> Optional[Record]:
    t = line.split()
    if len(t) < 8:
        return None
    try:
        if t[2].startswith("_"):
            return _wireless(t)
        if len(t) >= 12:
            return _wired(t)
    except (ValueError, IndexError):
        return None
    return None


def _wired(t: List[str]) -> Record:
    ev, time, frm, to = t[0], float(t[1]), int(t[2]), int(t[3])
    src, dst = t[8], t[9]
    node = to if ev == "r" else frm
    role = None
    if ev == "+" and frm == _addr_node(src):
        role = SENT
    elif ev == "r" and to == _addr_node(dst):
        role = RECEIVED
    return Record(ev, time, node, "LINK", t[4], int(t[5]), int(t[11]),
                  (f"flow {t[7]}", src, dst), role, ev == "d")


def _wireless(t: List[str]) -> Record:
    ev, time, node, layer = t[0], float(t[1]), int(t[2].strip("_")), t[3]
    flow = role = None
    if "-------" in t:
        i = t.index("-------")
        src, dst = t[i + 1].lstrip("["), t[i + 2]
        if ":" in src and ":" in dst:
            flow = ("", src, dst)
            if layer == "AGT" and ev == "s":
                role = SENT
            elif layer == "AGT" and ev == "r":
                role = RECEIVED
    return Record(ev, time, node, layer, t[6], int(t[7]), int(t[5]), flow, role, ev == "D")


def analyze(lines: Iterable[str]) -> Analysis:
    a = Analysis()
    send_time: Dict[Tuple, float] = {}
    for line in lines:
        if not line.strip():
            continue
        a.lines += 1
        if line.split(maxsplit=1)[0] in ("M", "N", "V"):  # movement, energy, version: no packet
            continue
        r = parse_line(line)
        if r is None:
            a.skipped += 1
            continue
        a.wireless = a.wireless or r.layer != "LINK"
        if r.layer == "AGT":
            a.agent_lines += 1
        c = a.counts.setdefault((r.event, r.layer, r.ptype, r.node), [0, 0])
        c[0] += 1
        c[1] += r.size
        if r.flow is None:
            continue
        label, src, dst = r.flow
        key = (r.ptype, src, dst)
        f = a.flows.get(key)
        if f is None:
            f = a.flows[key] = FlowStats(label, src, dst, r.ptype)
        uid = (key, r.uid)
        if r.role == SENT:
            f.sent += 1
            if f.first_send is None:
                f.first_send = r.time
            send_time.setdefault(uid, r.time)
        elif r.role == RECEIVED:
            f.received += 1
            f.bytes_received += r.size
            f.last_recv = r.time
            sent_at = send_time.pop(uid, None)
            if sent_at is not None:
                f.delay_sum += r.time - sent_at
                f.delay_n += 1
        elif r.dropped:
            f.dropped += 1
    return a


def report(a: Analysis) -> str:
    out = [f"Trace lines: {a.lines}, not understood: {a.skipped}"]
    if a.lines and a.skipped == a.lines:
        out.append("No ns2 trace lines found. (The new '-t' trace format is not supported.)")
        return "\n".join(out) + "\n"
    flows = sorted((f for f in a.flows.values() if f.sent), key=lambda f: (f.src, f.dst, f.ptype))
    out += ["", "Flows (sent and received at the end points)"]
    if not flows:
        out.append("  none" + ("; turn on agent trace to get per-flow numbers." if a.wireless and not a.agent_lines else "."))
    else:
        out.append(f"  {'flow':<10}{'type':<8}{'from':<8}{'to':<8}{'sent':>7}{'recv':>7}{'drop':>6}"
                   f"{'loss %':>8}{'kbit/s':>10}{'delay ms':>10}")
        for f in flows:
            d = f.avg_delay_ms
            out.append(f"  {f.label or '-':<10}{f.ptype:<8}{f.src:<8}{f.dst:<8}{f.sent:>7}{f.received:>7}"
                       f"{f.dropped:>6}{f.loss_pct:>8.1f}{f.throughput_kbps:>10.1f}"
                       f"{(f'{d:.2f}' if d is not None else '-'):>10}")
    out += ["", "Packet counts (event, layer, type, node)"]
    out.append(f"  {'event':<7}{'layer':<7}{'type':<9}{'node':>5}{'count':>9}{'bytes':>12}")
    for (ev, layer, ptype, node), (n, size) in sorted(a.counts.items(), key=lambda kv: (kv[0][2], kv[0][1], kv[0][3], kv[0][0])):
        out.append(f"  {ev:<7}{layer:<7}{ptype:<9}{node:>5}{n:>9}{size:>12}")
    return "\n".join(out) + "\n"


def analyze_file(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return report(analyze(fh))


def read_xy(path: str) -> List[Tuple[float, float]]:
    """Points of an xgraph-style file: "x y" per line; other lines are skipped."""
    pts: List[Tuple[float, float]] = []
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            parts = line.split()
            if len(parts) >= 2:
                try:
                    pts.append((float(parts[0]), float(parts[1])))
                except ValueError:
                    continue
    return pts
