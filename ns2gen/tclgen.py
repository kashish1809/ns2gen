"""Scene -> ns2 TCL. Pure functions, no GUI, easy to test."""
from __future__ import annotations

import math
import re
from collections import defaultdict, deque
from typing import Dict, List

from .model import (
    Scene, QUEUE_TYPES, TCP_VARIANTS, UDP_APPS, AGENT_TYPES, agent_apps, agent_peers, ROUTING, MAC_TYPES, PROP_MODELS,
    IFQ_TYPES, ANTENNAS, PHY_TYPES, CHANNELS, LL_TYPES, RADIO_PARAMS, RADIO_RATES, LAN_MACS, LAN_QUEUES,
    CWND_STEP,
)

NAM_COLORS = ["Blue", "Red", "Green", "Orange", "Purple", "Brown", "Magenta", "Cyan"]
ORIENTS = ["right", "right-up", "up", "left-up", "left", "left-down", "down", "right-down"]

_BW_RE = re.compile(r"^\d+(\.\d+)?(b|Kb|Mb|Gb)\Z", re.ASCII)
_DELAY_RE = re.compile(r"^\d+(\.\d+)?(s|ms|us)\Z", re.ASCII)
_RATE_RE = re.compile(r"^\d+(\.\d+)?[kKmMgG]?\Z", re.ASCII)
_FILE_RE = re.compile(r"^[\w./-]+\Z")
_NUM_RE = re.compile(r"^\d+(\.\d+)?([eE][-+]?\d+)?\Z", re.ASCII)
_COLOR_RE = re.compile(r"^[A-Za-z]+\Z", re.ASCII)
RADIO_NAMES = [name for name, _, _ in RADIO_PARAMS]


def g(v: float) -> str:
    """Format a number for TCL."""
    return f"{v:g}"


# --------------------------------------------------------------------------
# validation
# --------------------------------------------------------------------------
def validate(scene: Scene) -> List[str]:
    errs: List[str] = []
    s = scene.settings
    ids = [n.id for n in scene.nodes]

    if s.mode not in ("wired", "wireless"):
        errs.append(f"Unknown mode '{s.mode}'.")
        return errs
    if not scene.nodes:
        errs.append("Add at least one node.")
    if len(set(ids)) != len(ids):
        errs.append("Duplicate node ids.")
    if s.stop_time <= 0:
        errs.append("Stop time must be > 0.")
    for what, name in (("Trace file", s.trace_file), ("NAM file", s.nam_file)):
        if not _FILE_RE.match(name or ""):
            errs.append(f"{what} name must use only letters, digits, . _ - /")
    for n in scene.nodes:
        # labels become Tcl comments: a line break or a final backslash would leak into the script
        if any(c in n.label for c in "\n\r\\"):
            errs.append(f"Node {n.id}: label must not contain line breaks or backslashes.")
    idset = set(ids)

    if s.mode == "wired":
        seen = set()
        for l in scene.links:
            tag = f"Link {l.a}-{l.b}"
            if l.a not in idset or l.b not in idset:
                errs.append(f"{tag}: unknown node.")
                continue
            if l.a == l.b:
                errs.append(f"{tag}: link to itself.")
            key = frozenset((l.a, l.b))
            if key in seen:
                errs.append(f"{tag}: duplicate link.")
            seen.add(key)
            if not _BW_RE.match(l.bandwidth):
                errs.append(f"{tag}: bandwidth '{l.bandwidth}' invalid (e.g. 1Mb, 500Kb).")
            if not _DELAY_RE.match(l.delay):
                errs.append(f"{tag}: delay '{l.delay}' invalid (e.g. 10ms).")
            if l.queue not in QUEUE_TYPES:
                errs.append(f"{tag}: unknown queue '{l.queue}'.")
            if l.queue_limit is not None and l.queue_limit < 1:
                errs.append(f"{tag}: queue limit must be >= 1.")
            if l.color and not _COLOR_RE.match(l.color):
                errs.append(f"{tag}: color '{l.color}' must be a color name like blue.")
        for i, lan in enumerate(scene.lans):
            tag = f"LAN {i + 1}"
            for n in lan.nodes:
                if n not in idset:
                    errs.append(f"{tag}: unknown node {n}.")
            for n in sorted({n for n in lan.nodes if lan.nodes.count(n) > 1}):
                errs.append(f"{tag}: node {n} is listed twice.")
            if len(set(lan.nodes)) < 2:
                errs.append(f"{tag}: needs at least 2 nodes.")
            if not _BW_RE.match(lan.bandwidth):
                errs.append(f"{tag}: bandwidth '{lan.bandwidth}' invalid (e.g. 1Mb, 500Kb).")
            if not _DELAY_RE.match(lan.delay):
                errs.append(f"{tag}: delay '{lan.delay}' invalid (e.g. 10ms).")
            if lan.mac not in LAN_MACS:
                errs.append(f"{tag}: unknown MAC '{lan.mac}'.")
            if lan.queue not in LAN_QUEUES:
                errs.append(f"{tag}: unknown queue '{lan.queue}'.")
    else:
        for n in scene.nodes:
            if not (0 <= n.x <= s.width and 0 <= n.y <= s.height):
                errs.append(f"Node {n.id}: position outside topology {g(s.width)}x{g(s.height)}.")
        for opt, allowed in (
            (s.routing, ROUTING), (s.mac, MAC_TYPES), (s.prop, PROP_MODELS),
            (s.ifq, IFQ_TYPES), (s.antenna, ANTENNAS), (s.phy, PHY_TYPES),
            (s.channel, CHANNELS), (s.ll, LL_TYPES),
        ):
            if opt not in allowed:
                errs.append(f"Unsupported option '{opt}'.")
        if s.ifq_len < 1:
            errs.append("Interface queue length must be >= 1.")
        errs += radio_errors(s.radio)
        if s.width <= 0 or s.height <= 0:
            errs.append("Topology size must be > 0.")
        for m in scene.movements:
            tag = f"Movement of node {m.node} at {g(m.time)}s"
            if m.node not in idset:
                errs.append(f"{tag}: unknown node.")
            if not (0 <= m.time <= s.stop_time):
                errs.append(f"{tag}: time outside simulation.")
            if m.speed <= 0:
                errs.append(f"{tag}: speed must be > 0.")
            if not (0 <= m.x <= s.width and 0 <= m.y <= s.height):
                errs.append(f"{tag}: target outside topology.")

    for f in scene.flows:
        tag = f"Flow {f.src}->{f.dst}"
        if f.src not in idset or f.dst not in idset:
            errs.append(f"{tag}: unknown node.")
            continue
        if f.src == f.dst:
            errs.append(f"{tag}: source and destination are the same.")
        if f.proto not in ("TCP", "UDP", "Ping"):
            errs.append(f"{tag}: protocol must be TCP, UDP or Ping.")
        if f.proto == "TCP":
            if f.tcp_variant not in TCP_VARIANTS:
                errs.append(f"{tag}: unknown TCP variant '{f.tcp_variant}'.")
            if f.app != "FTP":
                errs.append(f"{tag}: TCP flows carry FTP.")
            for val, name in ((f.window, "window"), (f.max_cwnd, "max cwnd"),
                              (f.window_init, "initial window"), (f.max_burst, "max burst")):
                if val is not None and val < 1:
                    errs.append(f"{tag}: {name} must be >= 1.")
            if f.tcp_packet_size is not None and not (1 <= f.tcp_packet_size <= 65535):
                errs.append(f"{tag}: TCP packet size must be 1..65535.")
            if f.tcp_tick is not None and f.tcp_tick <= 0:
                errs.append(f"{tag}: TCP tick must be > 0.")
        elif f.proto == "UDP":
            if f.app not in UDP_APPS:
                errs.append(f"{tag}: UDP flows carry CBR, Exponential or Pareto.")
            if not _RATE_RE.match(f.rate):
                errs.append(f"{tag}: rate '{f.rate}' invalid (e.g. 500k, 1m).")
            if not (1 <= f.packet_size <= 65535):
                errs.append(f"{tag}: packet size must be 1..65535.")
            if f.app == "CBR" and f.interval is not None and f.interval <= 0:
                errs.append(f"{tag}: interval must be > 0.")
            if f.app in ("Exponential", "Pareto") and (f.burst_time <= 0 or f.idle_time <= 0):
                errs.append(f"{tag}: burst and idle times must be > 0.")
            if f.app == "Pareto" and f.shape <= 1:
                errs.append(f"{tag}: Pareto shape must be > 1.")
        elif f.proto == "Ping":
            if f.app != "Ping":
                errs.append(f"{tag}: Ping flows use the Ping app.")
            if f.interval is not None and f.interval <= 0:
                errs.append(f"{tag}: interval must be > 0.")
        if f.start < 0 or f.stop <= f.start:
            errs.append(f"{tag}: need 0 <= start < stop.")
        if f.stop > s.stop_time:
            errs.append(f"{tag}: stops after simulation end ({g(s.stop_time)}s).")

    _validate_agents(scene, idset, errs)

    if s.mode == "wired" and not errs:
        # directed graph: a simplex link only carries traffic a -> b
        adj: Dict[int, set] = defaultdict(set)
        for l in scene.links:
            adj[l.a].add(l.b)
            if l.duplex:
                adj[l.b].add(l.a)
        for lan in scene.lans:
            for n in lan.nodes:
                adj[n].update(m for m in lan.nodes if m != n)
        for f in scene.flows:
            if not _reachable(adj, f.src, f.dst):
                errs.append(f"Flow {f.src}->{f.dst}: no link path between the nodes.")
            elif f.proto == "TCP" and not _reachable(adj, f.dst, f.src):
                errs.append(f"Flow {f.src}->{f.dst}: TCP needs a return path for ACKs "
                            f"(a one-way link blocks it).")
            elif f.proto == "Ping" and not _reachable(adj, f.dst, f.src):
                errs.append(f"Flow {f.src}->{f.dst}: Ping needs a return path for replies "
                            f"(a one-way link blocks it).")
        for a in scene.agents:
            if a.peer is None:
                continue
            b = scene.agent_by_id(a.peer)
            if not _reachable(adj, a.node, b.node):
                errs.append(f"Agent {a.id}: no link path to agent {b.id}.")
            elif a.type != "UDP" and not _reachable(adj, b.node, a.node):
                errs.append(f"Agent {a.id}: needs a return path from agent {b.id} (a one-way link blocks it).")
    return errs


def radio_errors(radio: Dict[str, str]) -> List[str]:
    errs = []
    for name, val in radio.items():
        if name not in RADIO_NAMES:
            errs.append(f"Unknown radio parameter '{name}'.")
        elif name in RADIO_RATES:
            if not _BW_RE.match(val):
                errs.append(f"Radio parameter {name}: '{val}' invalid (e.g. 11Mb).")
        elif not _NUM_RE.match(val) or float(val) <= 0:
            errs.append(f"Radio parameter {name}: '{val}' must be a positive number.")
    return errs


def _validate_agents(scene: Scene, idset, errs: List[str]) -> None:
    stop_time = scene.settings.stop_time
    ids = [a.id for a in scene.agents]
    if len(set(ids)) != len(ids):
        errs.append("Duplicate agent ids.")
    targets = [a.peer for a in scene.agents if a.peer is not None]
    files = [scene.settings.trace_file, scene.settings.nam_file]
    for a in scene.agents:
        tag = f"Agent {a.id}"
        if a.id < 0:
            errs.append(f"{tag}: id must be >= 0.")
        if a.node not in idset:
            errs.append(f"{tag}: unknown node.")
        if a.type not in AGENT_TYPES:
            errs.append(f"{tag}: unknown agent type '{a.type}'.")
        for val, name in ((a.window, "window"), (a.max_cwnd, "max cwnd"),
                          (a.window_init, "initial window"), (a.max_burst, "max burst")):
            if val is not None and val < 1:
                errs.append(f"{tag}: {name} must be >= 1.")
        if a.packet_size is not None and not (1 <= a.packet_size <= 65535):
            errs.append(f"{tag}: packet size must be 1..65535.")
        if a.tcp_tick is not None and a.tcp_tick <= 0:
            errs.append(f"{tag}: TCP tick must be > 0.")
        if a.color and not _COLOR_RE.match(a.color):
            errs.append(f"{tag}: color '{a.color}' must be a color name like red.")
        if a.cwnd_file:
            if a.type not in TCP_VARIANTS:
                errs.append(f"{tag}: only TCP agents have a cwnd to record.")
            if not _FILE_RE.match(a.cwnd_file):
                errs.append(f"{tag}: cwnd file name must use only letters, digits, . _ - /")
            elif a.cwnd_file in files:
                errs.append(f"{tag}: cwnd file '{a.cwnd_file}' is already used.")
            files.append(a.cwnd_file)
        if a.peer is None:
            continue
        b = scene.agent_by_id(a.peer)
        if b is None:
            errs.append(f"{tag}: connected to unknown agent {a.peer}.")
            continue
        if b.type not in agent_peers(a.type):
            errs.append(f"{tag}: {a.type} cannot connect to {b.type}.")
        if a.node == b.node:
            errs.append(f"{tag}: connected to an agent on the same node.")
        if b.peer is not None:
            errs.append(f"{tag}: agent {b.id} already connects to another agent.")
        if targets.count(b.id) > 1:
            errs.append(f"{tag}: agent {b.id} is used by more than one agent.")
    for i, p in enumerate(scene.apps):
        tag = f"Application {i + 1} ({p.type})"
        a = scene.agent_by_id(p.agent)
        if a is None:
            errs.append(f"{tag}: unknown agent.")
            continue
        if p.type not in agent_apps(a.type):
            errs.append(f"{tag}: cannot run on a {a.type} agent.")
        # $ns connect links both ends, so a Ping agent that is connected to can send too
        answering = a.type == "Ping" and any(b.peer == a.id for b in scene.agents)
        if a.peer is None and not answering:
            errs.append(f"{tag}: connect agent {a.id} to another agent first.")
        if p.type in UDP_APPS:
            if not _RATE_RE.match(p.rate):
                errs.append(f"{tag}: rate '{p.rate}' invalid (e.g. 500k, 1m).")
            if not (1 <= p.packet_size <= 65535):
                errs.append(f"{tag}: packet size must be 1..65535.")
        if p.times and p.type != "Ping":
            errs.append(f"{tag}: send times only work for Ping.")
        for t in p.times:
            if not (0 <= t <= stop_time):
                errs.append(f"{tag}: send time {g(t)}s is outside the simulation.")
        if p.type in ("CBR", "Ping") and p.interval is not None and p.interval <= 0:
            errs.append(f"{tag}: interval must be > 0.")
        if p.type in ("Exponential", "Pareto") and (p.burst_time <= 0 or p.idle_time <= 0):
            errs.append(f"{tag}: burst and idle times must be > 0.")
        if p.type == "Pareto" and p.shape <= 1:
            errs.append(f"{tag}: Pareto shape must be > 1.")
        if p.start < 0 or p.stop <= p.start:
            errs.append(f"{tag}: need 0 <= start < stop.")
        if p.stop > stop_time:
            errs.append(f"{tag}: stops after simulation end ({g(stop_time)}s).")


def _reachable(adj, src, dst) -> bool:
    seen, q = {src}, deque([src])
    while q:
        u = q.popleft()
        if u == dst:
            return True
        for v in adj[u]:
            if v not in seen:
                seen.add(v)
                q.append(v)
    return False


# --------------------------------------------------------------------------
# generation
# --------------------------------------------------------------------------
def script(scene: Scene) -> str:
    """The scene's TCL: the pasted script it came from, word for word, else generate()."""
    return scene.source_tcl or generate(scene)


def generate(scene: Scene) -> str:
    errs = validate(scene)
    if errs:
        raise ValueError("\n".join(errs))
    if scene.settings.mode == "wireless":
        return _wireless(scene)
    return _wired(scene)


def _orient(a, b):
    dx, dy = b.x - a.x, b.y - a.y
    if dx == 0 and dy == 0:
        return None
    ang = math.degrees(math.atan2(dy, dx))  # world y is up, like nam
    return ORIENTS[round(ang / 45) % 8]


def _sink_class(variant: str) -> str:
    return "Agent/TCPSink/Sack1" if variant == "TCP/Sack1" else "Agent/TCPSink"


PING_RECV = [
    "Agent/Ping instproc recv {from rtt} {",
    "    $self instvar node_",
    '    puts "node [$node_ id] received ping answer from $from with round-trip-time $rtt ms."',
    "}",
    "",
]
UDP_APP_VARS = {
    "CBR": ("cbr", "Application/Traffic/CBR"),
    "Exponential": ("exp", "Application/Traffic/Exponential"),
    "Pareto": ("par", "Application/Traffic/Pareto"),
}


def _flow_block(scene: Scene, node_ref, lines: List[str], nam_colors: bool) -> None:
    """Shared agent/sink/app generation. node_ref(id) -> TCL node expression."""
    counters = {"tcp": 0, "udp": 0, "ping": 0}
    if any(f.proto == "Ping" for f in scene.flows) or any(a.type == "Ping" for a in scene.agents):
        lines += PING_RECV
    for i, f in enumerate(scene.flows):
        if f.proto == "Ping":
            k = counters["ping"]; counters["ping"] += 1
            ag, sk = f"ping{k}", f"pingd{k}"
            lines.append(f"# Flow {i + 1}: Ping  node {f.src} -> node {f.dst}")
            lines.append(f"set {ag} [new Agent/Ping]")
            lines.append(f"set {sk} [new Agent/Ping]")
        elif f.proto == "TCP":
            k = counters["tcp"]; counters["tcp"] += 1
            ag, sk, ap = f"tcp{k}", f"sink{k}", f"ftp{k}"
            lines.append(f"# Flow {i + 1}: TCP/FTP  node {f.src} -> node {f.dst}")
            lines.append(f"set {ag} [new Agent/{f.tcp_variant}]")
            lines.append(f"set {sk} [new {_sink_class(f.tcp_variant)}]")
            if f.window:
                lines.append(f"${ag} set window_ {f.window}")
            for attr, val in (("packetSize_", f.tcp_packet_size), ("maxcwnd_", f.max_cwnd),
                              ("windowInit_", f.window_init), ("maxburst_", f.max_burst)):
                if val is not None:
                    lines.append(f"${ag} set {attr} {val}")
            if f.tcp_tick is not None:
                lines.append(f"${ag} set tcpTick_ {g(f.tcp_tick)}")
            app_cls = "Application/FTP"
        else:
            k = counters["udp"]; counters["udp"] += 1
            prefix, app_cls = UDP_APP_VARS[f.app]
            ag, sk, ap = f"udp{k}", f"null{k}", f"{prefix}{k}"
            lines.append(f"# Flow {i + 1}: UDP/{f.app}  node {f.src} -> node {f.dst}")
            lines.append(f"set {ag} [new Agent/UDP]")
            lines.append(f"set {sk} [new Agent/Null]")
        if nam_colors:
            lines.append(f"${ag} set class_ {i + 1}")
        lines.append(f"$ns attach-agent {node_ref(f.src)} ${ag}")
        lines.append(f"$ns attach-agent {node_ref(f.dst)} ${sk}")
        lines.append(f"$ns connect ${ag} ${sk}")
        if f.proto == "Ping":
            _ping_lines(ag, f, lines)
            lines.append("")
            continue
        lines.append(f"set {ap} [new {app_cls}]")
        if f.proto == "UDP":
            _traffic_lines(ap, f.app, f, lines)
        lines.append(f"${ap} attach-agent ${ag}")
        lines.append(f'$ns at {g(f.start)} "${ap} start"')
        lines.append(f'$ns at {g(f.stop)} "${ap} stop"')
        lines.append("")
    _agent_block(scene, node_ref, lines, nam_colors)


def _ping_lines(ag: str, p, lines: List[str]) -> None:
    for t in getattr(p, "times", []):  # only applications have send times
        lines.append(f'$ns at {g(t)} "${ag} send"')
    if getattr(p, "times", []):
        return
    if p.interval is None:
        lines.append(f'$ns at {g(p.start)} "${ag} send"')
    else:
        lines += [f"for {{set t {g(p.start)}}} {{$t < {g(p.stop)}}} "
                  f"{{set t [expr {{$t + {g(p.interval)}}}]}} {{",
                  f'    $ns at $t "${ag} send"', "}"]


def _traffic_lines(ap: str, kind: str, p, lines: List[str]) -> None:
    """Settings of a CBR, Exponential or Pareto source; p is a Flow or an App."""
    lines.append(f"${ap} set packetSize_ {p.packet_size}")
    if kind == "CBR":
        if p.interval is not None:
            lines.append(f"${ap} set interval_ {g(p.interval)}")
        else:
            lines.append(f"${ap} set rate_ {p.rate}")
        if p.random:
            lines.append(f"${ap} set random_ 1")
    else:
        lines.append(f"${ap} set burst_time_ {g(p.burst_time)}")
        lines.append(f"${ap} set idle_time_ {g(p.idle_time)}")
        lines.append(f"${ap} set rate_ {p.rate}")
        if kind == "Pareto":
            lines.append(f"${ap} set shape_ {g(p.shape)}")


def _colored(scene: Scene):
    """Agents that get a nam colour class of their own, numbered after the flows."""
    return [a for a in scene.agents if a.type in TCP_VARIANTS + ["UDP", "Ping"]]


def agent_colors(scene: Scene) -> Dict[int, str]:
    """nam colour of each agent that has a class: agent id -> colour name."""
    n = len(scene.flows)
    return {a.id: a.color or NAM_COLORS[(n + k) % len(NAM_COLORS)] for k, a in enumerate(_colored(scene))}


def _color_lines(scene: Scene) -> List[str]:
    names = [NAM_COLORS[i % len(NAM_COLORS)] for i in range(len(scene.flows))]
    names += [a.color or NAM_COLORS[(len(scene.flows) + k) % len(NAM_COLORS)]
              for k, a in enumerate(_colored(scene))]
    return [f"$ns color {i + 1} {c}" for i, c in enumerate(names)] + ([""] if names else [])


def _cwnd_vars(scene: Scene) -> List[str]:
    return [f"cw{a.id}" for a in scene.agents if a.cwnd_file]


def _finish(scene: Scene, files: List[str]) -> List[str]:
    """The finish procedure; files are the trace channel variables to close."""
    s, cws = scene.settings, _cwnd_vars(scene)
    L = ["proc finish {} {", "    global " + " ".join(["ns"] + files + cws), "    $ns flush-trace"]
    L += [f"    close ${v}" for v in files + cws]
    if s.run_nam:
        L.append(f"    exec nam {s.nam_file} &")
    if s.run_xgraph and cws:
        L.append("    exec xgraph " + " ".join(a.cwnd_file for a in scene.agents if a.cwnd_file) + " &")
    return L + ["    exit 0", "}", ""]


def _cwnd_open(scene: Scene) -> List[str]:
    return [f"set cw{a.id} [open {a.cwnd_file} w]" for a in scene.agents if a.cwnd_file]


def _cwnd_lines(scene: Scene, lines: List[str]) -> None:
    """Sample cwnd_ of each recorded agent from its first application start."""
    agents = [a for a in scene.agents if a.cwnd_file]
    if not agents:
        return
    lines += [f"# cwnd every {g(CWND_STEP)} s as \"time cwnd\" lines (xgraph reads them)",
              "proc plotCwnd {agent file} {", "    global ns", "    set now [$ns now]",
              '    puts $file "$now [$agent set cwnd_]"',
              f'    $ns at [expr $now + {g(CWND_STEP)}] "plotCwnd $agent $file"', "}"]
    for a in agents:
        start = min((p.start for p in scene.apps if p.agent == a.id), default=0.0)
        lines.append(f'$ns at {g(start)} "plotCwnd $agent{a.id} $cw{a.id}"')
    lines.append("")


def _agent_block(scene: Scene, node_ref, lines: List[str], nam_colors: bool) -> None:
    classes = {a.id: len(scene.flows) + k + 1 for k, a in enumerate(_colored(scene))}
    for a in scene.agents:
        ag = f"agent{a.id}"
        lines.append(f"# Agent {a.id}: {a.type} on node {a.node}")
        lines.append(f"set {ag} [new Agent/{a.type}]")
        if a.type in TCP_VARIANTS:
            opts = (("packetSize_", a.packet_size), ("window_", a.window), ("maxcwnd_", a.max_cwnd),
                    ("windowInit_", a.window_init), ("maxburst_", a.max_burst))
        else:
            opts = (("packetSize_", a.packet_size),) if a.type in ("UDP", "Ping") else ()
        for attr, val in opts:
            if val is not None:
                lines.append(f"${ag} set {attr} {val}")
        if a.type in TCP_VARIANTS and a.tcp_tick is not None:
            lines.append(f"${ag} set tcpTick_ {g(a.tcp_tick)}")
        if nam_colors and a.id in classes:
            lines.append(f"${ag} set class_ {classes[a.id]}")
        lines.append(f"$ns attach-agent {node_ref(a.node)} ${ag}")
        lines.append("")
    if any(a.peer is not None for a in scene.agents):
        lines += [f"$ns connect $agent{a.id} $agent{a.peer}" for a in scene.agents if a.peer is not None]
        lines.append("")
    for i, p in enumerate(scene.apps):
        ap, ag = f"app{i}", f"agent{p.agent}"
        lines.append(f"# Application {i + 1}: {p.type} on agent {p.agent}")
        if p.type == "Ping":
            _ping_lines(ag, p, lines)
        else:
            cls = "Application/FTP" if p.type == "FTP" else UDP_APP_VARS[p.type][1]
            lines.append(f"set {ap} [new {cls}]")
            if p.type != "FTP":
                _traffic_lines(ap, p.type, p, lines)
            lines.append(f"${ap} attach-agent ${ag}")
            lines.append(f'$ns at {g(p.start)} "${ap} start"')
            lines.append(f'$ns at {g(p.stop)} "${ap} stop"')
        lines.append("")
    _cwnd_lines(scene, lines)


def _cbq_lines(a: str, b: str, limit, flow_ids: int) -> List[str]:
    """ns2 fails on a CBQ link without classes: give it one class that takes every flow."""
    return [f"set cbql [$ns link {a} {b}]",
            "set cbqt [new CBQClass]", "$cbqt setparams none 0 0.98 auto 8 2 0",
            "set cbqc [new CBQClass]", "$cbqc setparams $cbqt true 0.98 auto 1 1 0",
            "set cbqq [new Queue/DropTail]", f"$cbqq set limit_ {limit or 50}", "$cbqc install-queue $cbqq",
            "$cbql insert $cbqt", "$cbql insert $cbqc", f"$cbql bind $cbqc 0 {flow_ids}"]


def _red_lan_lines(lan_var: str, members: str, lan) -> List[str]:
    """RED reads the bandwidth from its link; a LAN queue has none and ns2 dies (SIGFPE)."""
    return ["# RED needs a link to read the bandwidth from: give each LAN queue one",
            f"foreach n [list {members}] {{", "    set dl [new DelayLink]",
            f"    $dl set bandwidth_ {lan.bandwidth}", f"    $dl set delay_ {lan.delay}",
            f"    [[${lan_var} set lanIface_($n)] set ifq_] link $dl", "}"]


def _wired(scene: Scene) -> str:
    s = scene.settings
    nodes = sorted(scene.nodes, key=lambda n: n.id)
    idx = {n.id: i for i, n in enumerate(nodes)}
    ref = lambda nid: f"$n{idx[nid]}"
    L: List[str] = ["# Generated by ns2gen (wired scenario)", "", "set ns [new Simulator]", ""]

    n_colors = len(scene.flows) + len(_colored(scene))
    L += _color_lines(scene)
    L += [f"set tf [open {s.trace_file} w]", "$ns trace-all $tf",
          f"set nf [open {s.nam_file} w]", "$ns namtrace-all $nf"] + _cwnd_open(scene) + [""]
    L += _finish(scene, ["nf", "tf"])

    for n in nodes:
        note = f"  ;# {n.label}" if n.label else ""
        L.append(f"set n{idx[n.id]} [$ns node]{note}")
    L.append("")

    for l in scene.links:
        kind = "duplex-link" if l.duplex else "simplex-link"
        L.append(f"$ns {kind} {ref(l.a)} {ref(l.b)} {l.bandwidth} {l.delay} {l.queue}")
        o = _orient(scene.node_by_id(l.a), scene.node_by_id(l.b))
        if o:
            op = "duplex-link-op" if l.duplex else "simplex-link-op"
            L.append(f"$ns {op} {ref(l.a)} {ref(l.b)} orient {o}")
        if l.color:
            op = "duplex-link-op" if l.duplex else "simplex-link-op"
            L.append(f'$ns {op} {ref(l.a)} {ref(l.b)} color "{l.color}"')
        if l.queue == "CBQ":
            L += _cbq_lines(ref(l.a), ref(l.b), l.queue_limit, n_colors)
            if l.duplex:
                L += _cbq_lines(ref(l.b), ref(l.a), l.queue_limit, n_colors)
        elif l.queue_limit:
            L.append(f"$ns queue-limit {ref(l.a)} {ref(l.b)} {l.queue_limit}")
            if l.duplex:
                L.append(f"$ns queue-limit {ref(l.b)} {ref(l.a)} {l.queue_limit}")
    if scene.links:
        L.append("")
    if scene.lans:
        L.append("LanRouter set debug_ 0  ;# without it ns2 warns about a missing class variable")
    for i, lan in enumerate(scene.lans):
        members = " ".join(ref(n) for n in lan.nodes)
        L.append(f'set lan{i} [$ns newLan "{members}" {lan.bandwidth} {lan.delay} '
                 f'-llType LL -ifqType {lan.queue} -macType {lan.mac} -chanType Channel]')
        if lan.queue == "Queue/RED":
            L += _red_lan_lines(f"lan{i}", members, lan)
    if scene.lans:
        L.append("")

    _flow_block(scene, ref, L, nam_colors=True)
    L += [f'$ns at {g(s.stop_time)} "finish"', "$ns run", ""]
    return "\n".join(L)


def _nam_positions(scene: Scene, nodes, stop: float):
    """Each moving node's position every second, and where it stops, as ns2 moves it:
    straight at constant speed, stopping on arrival, a later setdest taking over.
    sqrt, not hypot, so Python and Rust give the same bits."""
    out = []
    for i, n in enumerate(nodes):
        moves = sorted((m for m in scene.movements if m.node == n.id), key=lambda m: m.time)
        x, y = n.x, n.y
        for j, m in enumerate(moves):
            end = min(moves[j + 1].time if j + 1 < len(moves) else stop, stop)
            dx, dy = m.x - x, m.y - y
            d = math.sqrt(dx * dx + dy * dy)
            if d == 0:
                continue
            u, v, travel = m.speed * dx / d, m.speed * dy / d, d / m.speed
            k = 1
            while k < travel and m.time + k < end:
                out.append((m.time + k, i, x + u * k, y + v * k, u, v, travel - k))
                k += 1
            if m.time + travel < end:
                out.append((m.time + travel, i, m.x, m.y, 0.0, 0.0, 0.0))
            dt = min(travel, end - m.time)
            x, y = x + u * dt, y + v * dt
    return sorted(out, key=lambda a: (a[0], a[1]))


def _on(flag: bool) -> str:
    return "ON" if flag else "OFF"


def _wireless(scene: Scene) -> str:
    s = scene.settings
    nodes = sorted(scene.nodes, key=lambda n: n.id)
    idx = {n.id: i for i, n in enumerate(nodes)}
    ref = lambda nid: f"$node_({idx[nid]})"
    L: List[str] = ["# Generated by ns2gen (wireless scenario)", ""]
    if s.radio:
        for name, cls, note in RADIO_PARAMS:
            if name in s.radio:
                L.append(f"{cls} set {name} {s.radio[name]}  ;# {note}")
        L.append("")
    for key, val in (
        ("chan", s.channel), ("prop", s.prop), ("netif", s.phy), ("mac", s.mac),
        ("ifq", s.ifq), ("ll", s.ll), ("ant", s.antenna), ("ifqlen", s.ifq_len),
        ("nn", len(nodes)), ("rp", s.routing), ("x", g(s.width)), ("y", g(s.height)),
        ("stop", g(s.stop_time)),
    ):
        L.append(f"set val({key}) {val}")
    L += ["", "set ns [new Simulator]",
          f"set tracefd [open {s.trace_file} w]", "$ns trace-all $tracefd",
          f"set namtrace [open {s.nam_file} w]",
          "$ns namtrace-all-wireless $namtrace $val(x) $val(y)"] + _cwnd_open(scene) + ["",
          "set topo [new Topography]", "$topo load_flatgrid $val(x) $val(y)",
          "create-god $val(nn)", "set chan [new $val(chan)]", "",
          "$ns node-config -adhocRouting $val(rp) \\", "    -llType $val(ll) \\",
          "    -macType $val(mac) \\", "    -ifqType $val(ifq) \\",
          "    -ifqLen $val(ifqlen) \\", "    -antType $val(ant) \\",
          "    -propType $val(prop) \\", "    -phyType $val(netif) \\",
          "    -channel $chan \\", "    -topoInstance $topo \\",
          f"    -agentTrace {_on(s.agent_trace)} \\", f"    -routerTrace {_on(s.router_trace)} \\",
          f"    -macTrace {_on(s.mac_trace)} \\", f"    -movementTrace {_on(s.movement_trace)}", ""]
    L += _finish(scene, ["tracefd", "namtrace"])

    for n in nodes:
        i = idx[n.id]
        note = f"  ;# {n.label}" if n.label else ""
        L += [f"set node_({i}) [$ns node]{note}",
              f"$node_({i}) random-motion 0",
              f"$node_({i}) set X_ {g(n.x)}",
              f"$node_({i}) set Y_ {g(n.y)}",
              f"$node_({i}) set Z_ 0.0",
              f"$ns initial_node_pos $node_({i}) 30", ""]

    for m in sorted(scene.movements, key=lambda m: m.time):
        L.append(f'$ns at {g(m.time)} "{ref(m.node)} setdest {g(m.x)} {g(m.y)} {g(m.speed)}"')
    if scene.movements:
        L.append("")
    anchors = _nam_positions(scene, nodes, s.stop_time)
    if anchors:
        L.append("# nam does not replay earlier movements after a jump in time: give it positions")
        for t, i, x, y, u, v, rest in anchors:
            L.append(f'$ns at {g(t)} "puts $namtrace {{n -t {g(t)} -s {i} -x {g(x)} -y {g(y)} '
                     f'-U {g(u)} -V {g(v)} -T {g(rest)}}}"')
        L.append("")

    _flow_block(scene, ref, L, nam_colors=False)
    L += ["for {set i 0} {$i < $val(nn)} {incr i} {",
          '    $ns at $val(stop) "$node_($i) reset"', "}",
          # not nam-end-wireless: its "W -t <stop>" has no size, which nam 1.15 rejects
          '$ns at $val(stop) "puts $namtrace {W -t $val(stop) -x $val(x) -y $val(y)}"',
          '$ns at $val(stop) "finish"', 'puts "Starting simulation..."', "$ns run", ""]
    return "\n".join(L)
