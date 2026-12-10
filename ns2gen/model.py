"""Scene model: plain dataclasses + JSON load/save. No GUI imports here."""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional

FORMAT_VERSION = 1

QUEUE_TYPES = ["DropTail", "RED", "FQ", "SFQ", "DRR", "CBQ"]
TCP_VARIANTS = ["TCP", "TCP/Reno", "TCP/Newreno", "TCP/Vegas", "TCP/Sack1"]
UDP_APPS = ["CBR", "Exponential", "Pareto"]
SINK_TYPES = ["TCPSink", "TCPSink/Sack1"]
AGENT_TYPES = TCP_VARIANTS + SINK_TYPES + ["UDP", "Null", "Ping"]
ROUTING = ["AODV", "DSDV", "DSR", "TORA"]
MAC_TYPES = ["Mac/802_11", "Mac/Simple"]
PROP_MODELS = ["Propagation/TwoRayGround", "Propagation/FreeSpace", "Propagation/Shadowing"]
IFQ_TYPES = ["Queue/DropTail/PriQueue", "Queue/DropTail", "CMUPriQueue"]
ANTENNAS = ["Antenna/OmniAntenna"]
PHY_TYPES = ["Phy/WirelessPhy"]
CHANNELS = ["Channel/WirelessChannel"]
LL_TYPES = ["LL"]
LAN_MACS = ["Mac/802_3", "Mac"]             # Mac is what ns2 uses when newLan gets no -macType
LAN_QUEUES = ["Queue/DropTail", "Queue/RED"]
CWND_STEP = 0.1                             # seconds between cwnd samples written to a cwnd file
# Optional radio parameters: (ns2 name, TCL class, comment). Written in this order, only when set.
RADIO_PARAMS = [
    ("Gt_", "Antenna/OmniAntenna", "transmit antenna gain"),
    ("Gr_", "Antenna/OmniAntenna", "receive antenna gain"),
    ("L_", "Phy/WirelessPhy", "system loss factor"),
    ("freq_", "Phy/WirelessPhy", "frequency (Hz)"),
    ("bandwidth_", "Phy/WirelessPhy", "data rate"),
    ("Pt_", "Phy/WirelessPhy", "transmit power (W)"),
    ("CPThresh_", "Phy/WirelessPhy", "collision threshold"),
    ("CSThresh_", "Phy/WirelessPhy", "carrier sense threshold (W)"),
    ("RXThresh_", "Phy/WirelessPhy", "receive power threshold (W)"),
    ("dataRate_", "Mac/802_11", "rate for data frames"),
    ("basicRate_", "Mac/802_11", "rate for control frames"),
]
RADIO_RATES = ("bandwidth_", "dataRate_", "basicRate_")  # take units like 11Mb
# NSG2.1 defaults (Wu Xiuchao's report): Orinoco 802.11b 11 Mbps card, about 22.5 m range.
RADIO_80211B = {
    "Gt_": "1", "Gr_": "1", "L_": "1.0", "freq_": "2.472e9", "bandwidth_": "11Mb",
    "Pt_": "0.031622777", "CPThresh_": "10.0", "CSThresh_": "5.011872e-12",
    "RXThresh_": "5.82587e-09", "dataRate_": "11Mb", "basicRate_": "1Mb",
}
# Settings saved in a wireless preset file
PRESET_KEYS = ["routing", "mac", "prop", "ifq", "ifq_len", "antenna", "phy", "channel", "ll",
               "agent_trace", "router_trace", "mac_trace", "movement_trace", "radio"]


@dataclass
class Node:
    id: int
    x: float = 0.0
    y: float = 0.0
    label: str = ""


@dataclass
class Link:
    a: int
    b: int
    bandwidth: str = "1Mb"
    delay: str = "10ms"
    queue: str = "DropTail"
    duplex: bool = True
    queue_limit: Optional[int] = None
    color: str = ""                        # nam colour of the link, e.g. blue


@dataclass
class Flow:
    """One traffic flow = agent + sink + application + connect."""
    src: int
    dst: int
    proto: str = "TCP"          # "TCP" | "UDP" | "Ping"
    tcp_variant: str = "TCP"    # used when proto == TCP
    app: str = "FTP"            # TCP: "FTP"; UDP: UDP_APPS; Ping: "Ping"
    start: float = 1.0
    stop: float = 4.0
    packet_size: int = 1000     # UDP apps
    rate: str = "500k"          # UDP apps (rate_)
    window: Optional[int] = None  # TCP window_ (optional)
    # TCP agent options; None = ns2 default, not written to the script
    tcp_packet_size: Optional[int] = None  # packetSize_
    max_cwnd: Optional[int] = None         # maxcwnd_
    window_init: Optional[int] = None      # windowInit_
    tcp_tick: Optional[float] = None       # tcpTick_
    max_burst: Optional[int] = None        # maxburst_
    # CBR: interval_ replaces rate_ when set; Ping: seconds between pings (None = one ping)
    interval: Optional[float] = None
    random: bool = False                   # CBR random_
    burst_time: float = 0.5                # Exponential / Pareto
    idle_time: float = 0.5                 # Exponential / Pareto
    shape: float = 1.5                     # Pareto


@dataclass
class Agent:
    """A single agent on a node, connected to another agent (peer) by hand."""
    id: int
    node: int
    type: str = "TCP"                      # AGENT_TYPES
    peer: Optional[int] = None             # id of the agent it sends to
    # None = ns2 default; TCP agents, packet_size also UDP
    packet_size: Optional[int] = None
    window: Optional[int] = None
    max_cwnd: Optional[int] = None
    window_init: Optional[int] = None
    tcp_tick: Optional[float] = None
    max_burst: Optional[int] = None
    color: str = ""                        # nam colour of its packets (default: from a palette)
    cwnd_file: str = ""                    # TCP: write "time cwnd" here every CWND_STEP seconds


@dataclass
class App:
    """A traffic source on an Agent."""
    agent: int
    type: str = "FTP"                      # see agent_apps()
    start: float = 1.0
    stop: float = 4.0
    packet_size: int = 1000
    rate: str = "500k"
    interval: Optional[float] = None       # CBR interval_; Ping: seconds between pings
    random: bool = False
    burst_time: float = 0.5
    idle_time: float = 0.5
    shape: float = 1.5
    times: List[float] = field(default_factory=list)  # Ping: send at these times, in this order


def agent_apps(agent_type: str) -> List[str]:
    """Applications an agent type can carry."""
    if agent_type in TCP_VARIANTS:
        return ["FTP"] + UDP_APPS
    return {"UDP": UDP_APPS, "Ping": ["Ping"]}.get(agent_type, [])


def agent_peers(agent_type: str) -> List[str]:
    """Agent types an agent type can connect to."""
    if agent_type in TCP_VARIANTS:
        return SINK_TYPES
    return {"UDP": ["Null"], "Ping": ["Ping"]}.get(agent_type, [])


@dataclass
class Lan:
    """A shared LAN segment ($ns newLan): every member node reaches every other."""
    nodes: List[int] = field(default_factory=list)
    bandwidth: str = "1Mb"
    delay: str = "40ms"
    mac: str = "Mac/802_3"
    queue: str = "Queue/DropTail"
    x: float = 0.0                 # where the bus is drawn
    y: float = 0.0


@dataclass
class Movement:
    node: int
    time: float
    x: float
    y: float
    speed: float = 5.0


@dataclass
class Settings:
    mode: str = "wired"            # "wired" | "wireless"
    stop_time: float = 5.0
    trace_file: str = "out.tr"
    nam_file: str = "out.nam"
    run_nam: bool = True
    width: float = 800.0           # topology / canvas world size
    height: float = 600.0
    # wireless
    routing: str = "AODV"
    mac: str = "Mac/802_11"
    prop: str = "Propagation/TwoRayGround"
    ifq: str = "Queue/DropTail/PriQueue"
    ifq_len: int = 50
    antenna: str = "Antenna/OmniAntenna"
    phy: str = "Phy/WirelessPhy"
    channel: str = "Channel/WirelessChannel"
    ll: str = "LL"
    agent_trace: bool = True
    router_trace: bool = True
    mac_trace: bool = False
    movement_trace: bool = True
    radio: Dict[str, str] = field(default_factory=dict)  # RADIO_PARAMS name -> value text
    awk: str = ""                  # AWK code run on the trace after ns2 (GUI only)
    run_xgraph: bool = False       # finish opens the cwnd files in xgraph

    def preset(self) -> Dict:
        return {k: v for k, v in asdict(self).items() if k in PRESET_KEYS}

    def apply_preset(self, d: Dict) -> None:
        """Copy known wireless keys from a preset; unknown keys are ignored."""
        for k in PRESET_KEYS:
            if k in d:
                if not isinstance(d[k], type(getattr(self, k))):
                    raise ValueError(f"Preset value for '{k}' has the wrong type.")
                setattr(self, k, _radio(d[k]) if k == "radio" else d[k])


def _with_times(apps: List["App"]) -> List["App"]:
    for p in apps:
        if not isinstance(p.times, list) or any(isinstance(t, bool) or not isinstance(t, (int, float))
                                                 for t in p.times):
            raise ValueError("'times' must be a list of numbers")
    return apps


def _with_members(lans: List["Lan"]) -> List["Lan"]:
    for lan in lans:
        if not isinstance(lan.nodes, list) or any(isinstance(n, bool) or not isinstance(n, int)
                                                   for n in lan.nodes):
            raise ValueError("LAN 'nodes' must be a list of node ids")
    return lans


def _text(v, name: str) -> str:
    if not isinstance(v, str):
        raise ValueError(f"'{name}' must be text")
    return v


def _radio(d: Dict) -> Dict[str, str]:
    if not isinstance(d, dict) or not all(isinstance(v, str) for v in d.values()):
        raise ValueError("'radio' must map parameter names to text values.")
    return dict(d)


@dataclass
class Scene:
    settings: Settings = field(default_factory=Settings)
    nodes: List[Node] = field(default_factory=list)
    links: List[Link] = field(default_factory=list)
    flows: List[Flow] = field(default_factory=list)
    movements: List[Movement] = field(default_factory=list)
    agents: List[Agent] = field(default_factory=list)
    apps: List[App] = field(default_factory=list)
    lans: List[Lan] = field(default_factory=list)
    # The script this scene was pasted from. While set, it is the scene's TCL, word for word;
    # the GUI clears it when the diagram changes in a way the TCL depends on (see tcl_key).
    source_tcl: str = ""

    # ---- helpers -------------------------------------------------------
    def node_by_id(self, nid: int) -> Optional[Node]:
        for n in self.nodes:
            if n.id == nid:
                return n
        return None

    def next_node_id(self) -> int:
        return max((n.id for n in self.nodes), default=-1) + 1

    def add_node(self, x: float, y: float) -> Node:
        n = Node(self.next_node_id(), x, y)
        self.nodes.append(n)
        return n

    def remove_node(self, nid: int) -> None:
        self.nodes = [n for n in self.nodes if n.id != nid]
        self.links = [l for l in self.links if nid not in (l.a, l.b)]
        self.flows = [f for f in self.flows if nid not in (f.src, f.dst)]
        self.movements = [m for m in self.movements if m.node != nid]
        for lan in self.lans:
            lan.nodes = [x for x in lan.nodes if x != nid]
        for a in [a for a in self.agents if a.node == nid]:
            self.remove_agent(a.id)

    def agent_by_id(self, aid: Optional[int]) -> Optional[Agent]:
        return next((a for a in self.agents if a.id == aid), None)

    def add_agent(self, node: int, type: str) -> Agent:
        a = Agent(max((x.id for x in self.agents), default=-1) + 1, node, type)
        self.agents.append(a)
        return a

    def remove_agent(self, aid: int) -> None:
        self.agents = [a for a in self.agents if a.id != aid]
        self.apps = [p for p in self.apps if p.agent != aid]
        for a in self.agents:
            if a.peer == aid:
                a.peer = None

    def find_link(self, a: int, b: int) -> Optional[Link]:
        for l in self.links:
            if (l.a, l.b) == (a, b) or (l.a, l.b) == (b, a):
                return l
        return None

    def tcl_key(self) -> str:
        """Everything the TCL depends on. Wired positions are only a drawing (and AWK code is
        not in the TCL), so moving wired nodes keeps a pasted script."""
        d = self.to_dict()
        del d["source_tcl"], d["settings"]["awk"]
        if self.settings.mode == "wired":
            del d["settings"]["width"], d["settings"]["height"]
            for item in d["nodes"] + d["lans"]:
                del item["x"], item["y"]
        return json.dumps(d, sort_keys=True)

    # ---- persistence ---------------------------------------------------
    def to_dict(self) -> Dict:
        return {
            "format": FORMAT_VERSION,
            "settings": asdict(self.settings),
            "nodes": [asdict(n) for n in self.nodes],
            "links": [asdict(l) for l in self.links],
            "flows": [asdict(f) for f in self.flows],
            "movements": [asdict(m) for m in self.movements],
            "agents": [asdict(a) for a in self.agents],
            "apps": [asdict(p) for p in self.apps],
            "lans": [asdict(x) for x in self.lans],
            "source_tcl": self.source_tcl,
        }

    @staticmethod
    def from_dict(d: Dict) -> "Scene":
        def build(cls, items):
            names = set(cls.__dataclass_fields__)
            return [cls(**{k: v for k, v in i.items() if k in names}) for i in items]

        s_names = set(Settings.__dataclass_fields__)
        settings = Settings(**{k: v for k, v in d.get("settings", {}).items() if k in s_names})
        settings.radio = _radio(settings.radio)
        return Scene(
            settings=settings,
            nodes=build(Node, d.get("nodes", [])),
            links=build(Link, d.get("links", [])),
            flows=build(Flow, d.get("flows", [])),
            movements=build(Movement, d.get("movements", [])),
            agents=build(Agent, d.get("agents", [])),
            apps=_with_times(build(App, d.get("apps", []))),
            lans=_with_members(build(Lan, d.get("lans", []))),
            source_tcl=_text(d.get("source_tcl", ""), "source_tcl"),
        )

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2)

    @staticmethod
    def load(path: str) -> "Scene":
        with open(path, "r", encoding="utf-8") as fh:
            return Scene.from_dict(json.load(fh))
