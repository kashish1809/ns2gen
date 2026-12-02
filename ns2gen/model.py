"""Scene model: plain dataclasses + JSON load/save. No GUI imports here."""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional

FORMAT_VERSION = 1

QUEUE_TYPES = ["DropTail", "RED", "FQ", "SFQ", "DRR"]
TCP_VARIANTS = ["TCP", "TCP/Reno", "TCP/Newreno", "TCP/Vegas", "TCP/Sack1"]
UDP_APPS = ["CBR", "Exponential", "Pareto"]
ROUTING = ["AODV", "DSDV", "DSR", "TORA"]
MAC_TYPES = ["Mac/802_11", "Mac/Simple"]
PROP_MODELS = ["Propagation/TwoRayGround", "Propagation/FreeSpace", "Propagation/Shadowing"]
IFQ_TYPES = ["Queue/DropTail/PriQueue", "Queue/DropTail", "CMUPriQueue"]
ANTENNAS = ["Antenna/OmniAntenna"]
PHY_TYPES = ["Phy/WirelessPhy"]
CHANNELS = ["Channel/WirelessChannel"]
LL_TYPES = ["LL"]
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

    def preset(self) -> Dict:
        return {k: v for k, v in asdict(self).items() if k in PRESET_KEYS}

    def apply_preset(self, d: Dict) -> None:
        """Copy known wireless keys from a preset; unknown keys are ignored."""
        for k in PRESET_KEYS:
            if k in d:
                if not isinstance(d[k], type(getattr(self, k))):
                    raise ValueError(f"Preset value for '{k}' has the wrong type.")
                setattr(self, k, _radio(d[k]) if k == "radio" else d[k])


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

    def find_link(self, a: int, b: int) -> Optional[Link]:
        for l in self.links:
            if (l.a, l.b) == (a, b) or (l.a, l.b) == (b, a):
                return l
        return None

    # ---- persistence ---------------------------------------------------
    def to_dict(self) -> Dict:
        return {
            "format": FORMAT_VERSION,
            "settings": asdict(self.settings),
            "nodes": [asdict(n) for n in self.nodes],
            "links": [asdict(l) for l in self.links],
            "flows": [asdict(f) for f in self.flows],
            "movements": [asdict(m) for m in self.movements],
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
        )

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2)

    @staticmethod
    def load(path: str) -> "Scene":
        with open(path, "r", encoding="utf-8") as fh:
            return Scene.from_dict(json.load(fh))
