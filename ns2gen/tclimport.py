"""Turn an ns2 TCL script back into a scene: paste code, get a diagram. No GUI imports.

Reads the commands NSG2 and ns2gen write (nodes, links, queue limits, orient hints, LANs,
link and flow colours, agents, applications, $ns at ... start/stop/send, setdest, cwnd
plotting procedures, val(...) settings). Anything else is listed in Import.skipped so the
user sees what was left out; Import.notes says where the scene differs from the script's
words (for example options ns2 itself ignores). Wired layouts come from the orient hints,
like nam draws them; without hints nodes go on a circle.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .model import AGENT_TYPES, LAN_MACS, LAN_QUEUES, TCP_VARIANTS, App, Agent, Lan, Link, Movement, \
    Node, Scene
from .tclgen import NAM_COLORS, g

STEP = 150.0  # world distance between linked nodes laid out from orient hints
ORIENT = {"right": (1, 0), "left": (-1, 0), "up": (0, 1), "down": (0, -1),
          "right-up": (1, 1), "up-right": (1, 1), "left-up": (-1, 1), "up-left": (-1, 1),
          "right-down": (1, -1), "down-right": (1, -1), "left-down": (-1, -1), "down-left": (-1, -1)}
APP_CLASSES = {"Application/FTP": "FTP", "Application/Traffic/CBR": "CBR",
               "Application/Traffic/Exponential": "Exponential", "Application/Traffic/Pareto": "Pareto"}
VAL_SETTINGS = {"chan": "channel", "prop": "prop", "netif": "phy", "mac": "mac", "ifq": "ifq",
                "ll": "ll", "ant": "antenna", "rp": "routing"}
_LOOP = re.compile(r"for \{set (\w+) (\S+)\} \{\$\1 < (\S+)\} \{set \1 \[expr \{\$\1 \+ (\S+)\}\]\} \{")


@dataclass
class Import:
    scene: Scene
    skipped: List[str] = field(default_factory=list)  # lines that were not understood
    notes: List[str] = field(default_factory=list)    # where the scene differs from the script's words


def _logical_lines(text: str) -> List[str]:
    """Join backslash continuations, drop comments, keep multi-line {...} and [...] blocks whole."""
    text = re.sub(r"\\\r?\n", " ", text)
    out, buf, depth = [], "", 0
    for raw in text.splitlines():
        line = raw.strip()
        if not buf and (not line or line.startswith("#")):
            continue
        buf = f"{buf}\n{line}" if buf else line
        depth += line.count("{") + line.count("[") - line.count("}") - line.count("]")
        if depth <= 0:
            out.append(buf)
            buf, depth = "", 0
    if buf:
        out.append(buf)
    return out


def _commands(line: str) -> List[str]:
    """Split a logical line at top-level semicolons; a ;# comment stays with its command."""
    out, start, depth, quote, i = [], 0, 0, False, 0
    while i < len(line):
        c = line[i]
        if c == "\\":
            i += 2
            continue
        if c == '"' and depth == 0:
            quote = not quote
        elif c in "{[" and not quote:
            depth += 1
        elif c in "}]" and not quote:
            depth -= 1
        elif c == ";" and not quote and depth == 0:
            if line.startswith(";#", i):
                break
            out.append(line[start:i])
            start = i + 1
        i += 1
    out.append(line[start:])
    return [c.strip() for c in out if c.strip()]


def _words(line: str) -> List[str]:
    """Tcl-like split: quotes, braces and brackets keep a word together; ;# ends the line."""
    words, cur, depth, quote, i = [], "", 0, False, 0
    while i < len(line):
        c = line[i]
        if not quote and depth == 0 and line.startswith(";#", i):
            break
        if c == "\\" and i + 1 < len(line):
            cur += line[i:i + 2]
            i += 2
            continue
        if c == '"' and depth == 0:
            quote = not quote
        elif c in "{[" and not quote:
            depth += 1
        elif c in "}]" and not quote:
            depth -= 1
        if c.isspace() and not quote and depth == 0:
            if cur:
                words.append(cur)
            cur = ""
        else:
            cur += c
        i += 1
    if cur:
        words.append(cur)
    return words


def _num(text: str) -> Optional[float]:
    try:
        return float(text)
    except ValueError:
        return None


def _rate(text: str) -> str:
    """NSG2 writes rates as 1.0Mb; ns2gen keeps 1.0m."""
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([KMG]?)b", text)
    return m.group(1) + m.group(2).lower() if m else text


class _Reader:
    def __init__(self) -> None:
        self.sc = Scene()
        self.skipped: List[str] = []
        self.val: Dict[str, str] = {}
        self.nodes: Dict[str, Node] = {}      # Tcl variable -> node
        self.agents: Dict[str, Agent] = {}
        self.apps: Dict[str, App] = {}
        self.files: Dict[str, str] = {}       # Tcl variable -> file name
        self.orient: List[Tuple[str, str, str]] = []
        self.wireless = False
        self.ping_times: Dict[str, List[float]] = {}
        self.ping_loops: List[Tuple[str, float, float, float]] = []
        self.finish_at: Optional[float] = None
        self.cbq_link: Optional[Link] = None   # link of the CBQ class setup being read
        self.notes: List[str] = []
        self.saw_nam = self.saw_xgraph = False
        self.plot_procs: set = set()           # procedures that write cwnd_ to a file
        self.colors: Dict[int, str] = {}       # $ns color N name
        self.fids: Dict[str, int] = {}         # agent variable -> fid_/class_
        self.lan_vars: Dict[str, Lan] = {}

    # -- helpers
    def sub(self, word: str) -> str:
        word = word.strip('"')
        return re.sub(r"\$val\((\w+)\)", lambda m: self.val.get(m.group(1), m.group(0)), word)

    def var(self, word: str) -> str:
        return word.lstrip("$").strip('"')

    def node(self, word: str) -> Optional[Node]:
        return self.nodes.get(self.var(word))

    # -- commands
    def line(self, line: str) -> None:
        if line.startswith(("proc ", "for ")):
            return self.command(line)
        for cmd in _commands(line):
            self.command(cmd)

    def command(self, line: str) -> None:
        loop = _LOOP.match(line)
        if loop and "send" in line:
            sends = re.findall(r'\$ns at \$\w+ "\$(\w+) send"', line)
            vals = [_num(self.sub(x)) for x in loop.group(2, 3, 4)]
            if len(sends) == 1 and None not in vals:
                self.ping_loops.append((sends[0], *vals))
                return
        w = _words(line)
        if not w:
            return
        if w[0] == "proc":  # ns2gen writes its own finish and cwnd procedures
            self.saw_nam = self.saw_nam or "exec nam" in line
            self.saw_xgraph = self.saw_xgraph or "exec xgraph" in line
            if len(w) >= 4 and "cwnd_" in w[3] and "$ns at" in w[3]:
                self.plot_procs.add(w[1])
            self.skipped += [f"(in proc {w[1]}) {x.strip()}" for x in line.splitlines() if "exec awk" in x]
            return
        if w[:2] == ["LanRouter", "set"]:
            return  # ns2gen writes it with every LAN
        if w[0] in ("puts", "create-god", "global") or (len(w) > 1 and w[1] == "instproc"):
            return  # output only, or written by ns2gen itself
        if w[0] == "foreach" and "lanIface_" in line:
            return  # ns2gen gives each RED LAN queue a link this way
        if w[0] == "for":
            if "reset" not in line:
                self.skipped.append(line)
            return
        if w[0] == "set" and len(w) >= 3:
            return self.set_cmd(w, line)
        if w[0] == "$ns" and len(w) >= 2:
            return self.ns_cmd(w, line)
        if w[0].startswith("$") and len(w) >= 2:
            return self.obj_cmd(w, line)
        if w[0] in ("Phy/WirelessPhy", "Antenna/OmniAntenna", "Mac/802_11") and len(w) == 4 and w[1] == "set":
            self.sc.settings.radio[w[2]] = w[3]
            return
        self.skipped.append(line)

    def set_cmd(self, w: List[str], line: str) -> None:
        name, value = w[1], w[2]
        m = re.fullmatch(r"val\((\w+)\)", name)
        if m:
            self.val[m.group(1)] = value
            return
        if value == "[$ns node]":
            n = Node(len(self.nodes), 0.0, 0.0)
            note = line.split(";#", 1)
            if len(note) == 2:
                n.label = note[1].strip()
            self.nodes[name] = n
            self.sc.nodes.append(n)
            return
        m = re.fullmatch(r"\[new Agent/(\S+)\]", value)
        if m:
            kind = {"TCP/Tahoe": "TCP", "Null": "Null"}.get(m.group(1), m.group(1))
            if kind not in AGENT_TYPES:
                self.skipped.append(line)
                return
            a = Agent(len(self.agents), -1, kind)
            self.agents[name] = a
            return
        m = re.fullmatch(r"\[new (Application/\S+)\]", value)
        if m and m.group(1) in APP_CLASSES:
            self.apps[name] = App(-1, APP_CLASSES[m.group(1)])
            return
        m = re.fullmatch(r"\[open (\S+) w\]", value)
        if m:
            self.files[name] = m.group(1)
            return
        if value.startswith("[$ns newLan "):
            return self.lan_cmd(name, value, line)
        m = re.fullmatch(r"\[\$ns link (\S+) (\S+)\]", value)
        if m and name.startswith("cbq"):
            a, b = self.node(m.group(1)), self.node(m.group(2))
            self.cbq_link = a and b and self.sc.find_link(a.id, b.id)
            return
        if value in ("[new Simulator]", "[new Topography]") or value.startswith("[new $val(chan)") \
                or value.startswith("[new Channel") or name.startswith("cbq"):
            return  # cbq*: the class setup ns2gen writes for a CBQ link
        self.skipped.append(line)

    def lan_cmd(self, name: str, value: str, line: str) -> None:
        """set lan [$ns newLan "$n3 $n4" 1Mb 40ms -macType Mac/802_3 ...]: ns2 reads only -option
        value pairs after the delay (LanNode init-vars); anything else it ignores."""
        script = value[1:-1].split("\n")
        w = _words(script[0])
        members = [self.node(v) for v in _words(w[2].strip('"'))] if len(w) >= 5 else [None]
        if None in members:
            self.skipped.append(line)
            return
        lan = Lan([n.id for n in members], w[3], w[4], mac="Mac")
        args, ignored = w[5:], []
        while args:
            key, val = args[0], args[1] if len(args) > 1 else ""
            args = args[2:]
            if not (val and key.startswith("-")):
                ignored += [key, val] if val else [key]
            elif key == "-macType" and val in LAN_MACS:
                lan.mac = val
            elif key == "-ifqType" and val in LAN_QUEUES:
                lan.queue = val
            elif (key, val) not in (("-llType", "LL"), ("-chanType", "Channel")):
                self.notes.append(f"LAN {len(self.sc.lans) + 1}: {key} {val} is not supported; "
                                  f"the scene uses {lan.mac if key == '-macType' else 'the default'}.")
        if ignored:
            self.notes.append(f"LAN {len(self.sc.lans) + 1}: ns2 ignores \"{' '.join(ignored)}\" "
                              f"(only -macType X style options count), so it runs with MAC {lan.mac} "
                              f"and {lan.queue}. The scene does the same.")
        for extra in script[1:]:
            if extra.strip():
                self.notes.append(f"LAN {len(self.sc.lans) + 1}: \"{extra.strip().rstrip(']')}\" is on its own "
                                  f"line, so Tcl runs it as a separate command and newLan never sees it.")
        self.sc.lans.append(lan)
        self.lan_vars[name] = lan

    def ns_cmd(self, w: List[str], line: str) -> None:
        cmd, s = w[1], self.sc.settings
        if cmd in ("duplex-link", "simplex-link") and len(w) >= 7:
            a, b = self.node(w[2]), self.node(w[3])
            if a is None or b is None:
                self.skipped.append(line)
                return
            self.sc.links.append(Link(a.id, b.id, w[4], w[5], w[6], cmd == "duplex-link"))
        elif cmd in ("duplex-link-op", "simplex-link-op") and len(w) >= 6 and w[4] == "orient":
            self.orient.append((self.var(w[2]), self.var(w[3]), w[5]))
        elif cmd in ("duplex-link-op", "simplex-link-op") and len(w) >= 6 and w[4] == "color":
            a, b = self.node(w[2]), self.node(w[3])
            link = a and b and self.sc.find_link(a.id, b.id)
            if not link:
                self.skipped.append(line)
                return
            link.color = w[5].strip('"')
        elif cmd == "color" and len(w) >= 4 and _num(w[2]) is not None:
            self.colors[int(float(w[2]))] = w[3].strip('"')
        elif cmd == "queue-limit" and len(w) >= 5:
            a, b = self.node(w[2]), self.node(w[3])
            link = a and b and self.sc.find_link(a.id, b.id)
            if link and link.queue_limit is None and _num(w[4]) is not None:
                link.queue_limit = int(float(w[4]))
        elif cmd == "attach-agent" and len(w) >= 4:
            n, a = self.node(w[2]), self.agents.get(self.var(w[3]))
            if n is None or a is None:
                self.skipped.append(line)
                return
            a.node = n.id
        elif cmd == "connect" and len(w) >= 4:
            a, b = self.agents.get(self.var(w[2])), self.agents.get(self.var(w[3]))
            if a is None or b is None:
                self.skipped.append(line)
                return
            if b.peer != a.id:  # the second "connect b a" of a pair adds nothing
                a.peer = b.id
        elif cmd == "at" and len(w) >= 4:
            self.at_cmd(w, line)
        elif cmd in ("trace-all", "namtrace-all", "namtrace-all-wireless") and len(w) >= 3:
            name = self.files.get(self.var(w[2]))
            if name and cmd == "trace-all":
                s.trace_file = name
            elif name:
                s.nam_file = name
            self.wireless = self.wireless or cmd == "namtrace-all-wireless"
        elif cmd == "node-config":
            self.wireless = True
            opts = dict(zip(w[2::2], w[3::2]))
            for key, attr in (("-agentTrace", "agent_trace"), ("-routerTrace", "router_trace"),
                              ("-macTrace", "mac_trace"), ("-movementTrace", "movement_trace")):
                if key in opts:
                    setattr(s, attr, self.sub(opts[key]) == "ON")
        elif cmd in ("flush-trace", "run", "initial_node_pos", "halt"):
            pass
        else:
            self.skipped.append(line)

    def at_cmd(self, w: List[str], line: str) -> None:
        t = _num(self.sub(w[2]))
        body = _words(w[3].strip('"'))
        if t is None or not body:
            self.skipped.append(line)
            return
        target = self.var(body[0])
        if len(body) == 2 and target in self.apps and body[1] in ("start", "stop"):
            setattr(self.apps[target], body[1], t)
        elif len(body) == 3 and body[0] in self.plot_procs and self.var(body[1]) in self.agents \
                and self.var(body[2]) in self.files:
            self.agents[self.var(body[1])].cwnd_file = self.files[self.var(body[2])]
        elif len(body) == 2 and target in self.agents and body[1] == "send":
            self.ping_times.setdefault(target, []).append(t)
        elif len(body) == 5 and body[1] == "setdest" and target in self.nodes:
            x, y, v = (_num(self.sub(b)) for b in body[2:5])
            if None not in (x, y, v):
                self.sc.movements.append(Movement(self.nodes[target].id, t, x, y, v))
        elif body == ["finish"]:
            self.finish_at = t  # wired scripts end here; wireless ones use val(stop)
        elif body[0] in ("$ns", "puts") or body[-1] == "reset" or "namtrace" in w[3]:
            pass
        else:
            self.skipped.append(line)

    def obj_cmd(self, w: List[str], line: str) -> None:
        name = self.var(w[0])
        if name in self.nodes and len(w) == 4 and w[1] == "set" and w[2] in ("X_", "Y_", "Z_"):
            v = _num(self.sub(w[3]))
            if v is not None and w[2] != "Z_":
                setattr(self.nodes[name], w[2][0].lower(), v)
            return
        if name in self.nodes and w[1] == "random-motion":
            return
        if name in self.agents and len(w) == 4 and w[1] == "set":
            a, key, v = self.agents[name], w[2], _num(w[3])
            attr = {"packetSize_": "packet_size", "window_": "window", "maxcwnd_": "max_cwnd",
                    "windowInit_": "window_init", "maxburst_": "max_burst"}.get(key)
            if attr and v is not None:
                setattr(a, attr, int(v))
            elif key == "tcpTick_" and v is not None:
                a.tcp_tick = v
            elif key in ("class_", "fid_") and v is not None:
                self.fids[name] = int(v)  # nam colour class: ns2gen numbers them itself
            else:
                self.skipped.append(line)
            return
        if name in self.apps and len(w) == 4 and w[1] == "set":
            p, key, val = self.apps[name], w[2], w[3]
            if key == "packetSize_" and _num(val) is not None:
                p.packet_size = int(float(val))
            elif key == "rate_":
                p.rate = _rate(val)
            elif key in ("interval_", "burst_time_", "idle_time_", "shape_") and _num(val) is not None:
                setattr(p, key[:-1] if key != "interval_" else "interval", float(val))
            elif key == "random_":
                p.random = val not in ("0", "false")
            else:
                self.skipped.append(line)
            return
        if name in self.apps and len(w) == 3 and w[1] == "attach-agent":
            a = self.agents.get(self.var(w[2]))
            if a is not None:
                self.apps[name].agent = a.id
                return
        if name.startswith("cbq") and w[1:3] == ["set", "limit_"] and len(w) == 4 and self.cbq_link:
            if self.cbq_link.queue_limit is None and _num(w[3]) is not None:
                self.cbq_link.queue_limit = int(float(w[3]))  # CBQ queue size, written per class
            return
        if name == "topo" or name.startswith("cbq") or w[1] == "load_flatgrid":
            return
        self.skipped.append(line)

    # -- finish
    def build(self) -> Scene:
        sc, s = self.sc, self.sc.settings
        s.mode = "wireless" if self.wireless else "wired"
        if "stop" in self.val and _num(self.val["stop"]) is not None:
            s.stop_time = float(self.val["stop"])
        elif self.finish_at is not None:
            s.stop_time = self.finish_at
        for key, attr in VAL_SETTINGS.items():
            if key in self.val:
                setattr(s, attr, self.val[key])
        if _num(self.val.get("ifqlen", "")) is not None:
            s.ifq_len = int(float(self.val["ifqlen"]))
        for key, attr in (("x", "width"), ("y", "height")):
            if _num(self.val.get(key, "")) is not None:
                setattr(s, attr, float(self.val[key]))
        sc.agents = [a for a in self.agents.values() if a.node >= 0]
        known = {a.id for a in sc.agents}
        for a in sc.agents:
            if a.peer not in known:
                a.peer = None
        sc.apps = [p for p in self.apps.values() if p.agent in known]
        self.agent_colors()
        for i, p in enumerate(sc.apps):
            if p.stop > s.stop_time:
                self.notes.append(f"Application {i + 1} ({p.type}): stops at {g(p.stop)}s, after the "
                                  f"simulation ends; set to {g(s.stop_time)}s.")
                p.stop = s.stop_time
        by_var = {v: a for v, a in self.agents.items()}
        for var, times in self.ping_times.items():
            if var in by_var and by_var[var].id in known:
                sc.apps.append(App(by_var[var].id, "Ping", times=times))
        for var, start, stop, step in self.ping_loops:
            if var in by_var and by_var[var].id in known:
                sc.apps.append(App(by_var[var].id, "Ping", start, stop, interval=step))
        s.run_nam, s.run_xgraph = self.saw_nam, self.saw_xgraph
        if not self.wireless:
            self.layout()
        return sc

    def agent_colors(self) -> None:
        """Keep a script's $ns color for an agent's fid where it differs from ns2gen's palette."""
        sc = self.sc
        colored = [a for a in sc.agents if a.type in TCP_VARIANTS + ["UDP", "Ping"]]
        by_agent = {id(a): v for v, a in self.agents.items()}
        for k, a in enumerate(colored):
            name = self.colors.get(self.fids.get(by_agent[id(a)], -1), "")
            default = NAM_COLORS[(len(sc.flows) + k) % len(NAM_COLORS)]
            if name and name != default and re.fullmatch(r"[A-Za-z]+", name):
                a.color = name

    def layout(self) -> None:
        """Place wired nodes from orient hints (as nam does), the rest on a circle."""
        sc, pos = self.sc, {}
        nbrs: Dict[str, List[Tuple[str, float, float]]] = {}
        for a, b, d in self.orient:
            if d in ORIENT and a in self.nodes and b in self.nodes:
                dx, dy = ORIENT[d]
                k = STEP / math.hypot(dx, dy) if dx and dy else STEP
                dx, dy = dx * k if dx and dy else dx * STEP, dy * k if dx and dy else dy * STEP
                nbrs.setdefault(a, []).append((b, dx, dy))
                nbrs.setdefault(b, []).append((a, -dx, -dy))
        order = list(self.nodes)
        for start in order:
            if start in pos or start not in nbrs:
                continue
            pos[start] = (0.0, 0.0) if not pos else (max(p[0] for p in pos.values()) + 2 * STEP, 0.0)
            queue = [start]
            while queue:
                u = queue.pop(0)
                for v, dx, dy in nbrs.get(u, []):
                    if v not in pos:
                        pos[v] = (pos[u][0] + dx, pos[u][1] + dy)
                        queue.append(v)
        var_of = {n.id: v for v, n in self.nodes.items()}
        for lan in sc.lans:  # members without a link hang below the bus, left to right
            members = [var_of[n] for n in lan.nodes if n in var_of]
            anchor = next((v for v in members if v in pos), None)
            if anchor is None:
                continue
            free = [v for v in members if v not in pos]
            ax, ay = pos[anchor]
            for j, v in enumerate(free):
                pos[v] = (ax + j * STEP, ay - 1.2 * STEP)
        rest = [v for v in order if v not in pos]
        if rest:
            cx = max((p[0] for p in pos.values()), default=-2 * STEP) + 2 * STEP
            r = max(STEP, STEP * len(rest) / (2 * math.pi))
            for i, v in enumerate(rest):
                ang = math.pi / 2 - 2 * math.pi * i / len(rest)
                pos[v] = (cx + r + r * math.cos(ang), r * math.sin(ang)) if len(rest) > 1 else (cx, 0.0)
        if not pos:
            return
        minx, miny = min(p[0] for p in pos.values()), min(p[1] for p in pos.values())
        margin = 100.0
        for v, (x, y) in pos.items():
            self.nodes[v].x, self.nodes[v].y = round(x - minx + margin, 1), round(y - miny + margin, 1)
        for lan in sc.lans:  # the bus runs through the middle of its members
            ns = [n for n in sc.nodes if n.id in lan.nodes]
            if ns:
                lan.x = round(sum(n.x for n in ns) / len(ns), 1)
                lan.y = round(sum(n.y for n in ns) / len(ns), 1)
        s = sc.settings
        s.width = max(800.0, max(n.x for n in sc.nodes) + margin)
        s.height = max(600.0, max(n.y for n in sc.nodes) + margin)


def import_tcl(text: str) -> Import:
    r = _Reader()
    for line in _logical_lines(text):
        r.line(line)
    sc = r.build()
    sc.source_tcl = text  # exported and run as pasted until the diagram changes
    return Import(sc, r.skipped, r.notes)
