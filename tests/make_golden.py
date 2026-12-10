"""Build golden files from the Python reference implementation.

Writes tests/golden/<name>.json plus either <name>.tcl (valid scene) or
<name>.err (expected validation errors, one per line), and g_cases.txt for the
number formatter. The Rust port is tested against these.

Run:  python3 tests/make_golden.py
"""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from ns2gen.model import Agent, App, Lan, Scene, Node, Link, Flow, Movement, Settings, RADIO_80211B  # noqa: E402
from ns2gen.tclgen import generate, validate, g  # noqa: E402

OUT = os.path.join(HERE, "golden")


def wired_basic():
    sc = Scene()
    sc.nodes = [Node(0, 100, 300), Node(1, 300, 300), Node(2, 500, 300)]
    sc.links = [Link(0, 1, "2Mb", "10ms"), Link(1, 2, "1Mb", "20ms", "RED", queue_limit=15)]
    sc.flows = [
        Flow(0, 2, "TCP", "TCP/Reno", "FTP", 0.5, 4.0, window=30),
        Flow(2, 0, "UDP", app="CBR", start=1.0, stop=3.0, packet_size=512, rate="300k"),
    ]
    return sc


def wired_all():
    sc = Scene()
    sc.settings = Settings(stop_time=12.5, trace_file="run/a_1.tr", nam_file="run/a_1.nam", run_nam=False)
    sc.nodes = [Node(0, 500, 300, "hub")]
    ring = [(600, 300), (600, 400), (500, 400), (400, 400), (400, 300), (400, 200), (500, 200), (600, 200)]
    for i, (x, y) in enumerate(ring, start=1):
        sc.nodes.append(Node(i, x, y, f"edge {i}" if i in (1, 2) else ""))
    queues = ["DropTail", "RED", "FQ", "SFQ", "DRR", "DropTail", "RED", "FQ"]
    for i in range(1, 9):
        sc.links.append(Link(0, i, f"{i}.5Mb", f"{i}.25ms", queues[i - 1], duplex=(i % 2 == 1),
                             queue_limit=(10 * i if i % 3 == 0 else None)))
    # even-numbered spokes are simplex (hub -> node only), so TCP stays on odd
    # (duplex) nodes; UDP may end on an even node.
    sc.flows = [
        Flow(1, 5, "TCP", "TCP/Reno", "FTP", 0.25, 3.333333, window=20),
        Flow(3, 7, "TCP", "TCP/Newreno", "FTP", 0.5, 4),
        Flow(5, 3, "TCP", "TCP/Vegas", "FTP", 1, 5),
        Flow(7, 1, "TCP", "TCP/Sack1", "FTP", 1, 6),
        Flow(5, 1, "UDP", app="CBR", start=1, stop=12, packet_size=210, rate="1.5m"),
        Flow(1, 2, "UDP", app="CBR", start=2, stop=10, rate="64k"),
        Flow(1, 5, "TCP", "TCP", "FTP", 7, 8),
        Flow(1, 5, "UDP", app="CBR", start=7, stop=8, rate="10"),
        Flow(3, 7, "TCP", "TCP", "FTP", 9, 10),
        Flow(3, 7, "TCP", "TCP", "FTP", 9, 10),
        Flow(0, 4, "UDP", app="CBR", start=9, stop=10, rate="200k"),
    ]
    return sc


def wired_sparse_ids():
    sc = Scene()
    sc.nodes = [Node(9, 50, 50), Node(5, 150, 50, "mid"), Node(2, 250, 150)]
    sc.links = [Link(9, 5), Link(5, 2, "100Kb", "1s")]
    sc.flows = [Flow(9, 2, "TCP", "TCP", "FTP", 1, 4), Flow(2, 9, "UDP", app="CBR", start=0, stop=5)]
    return sc


def wireless_basic():
    sc = Scene()
    sc.settings = Settings(mode="wireless", stop_time=10, width=500, height=500)
    sc.nodes = [Node(0, 50, 50), Node(1, 250, 250), Node(2, 450, 100)]
    sc.flows = [Flow(0, 2, "UDP", app="CBR", start=1, stop=9)]
    sc.movements = [Movement(1, 3, 400, 400, 8)]
    return sc


def wireless_all():
    sc = Scene()
    sc.settings = Settings(mode="wireless", routing="DSDV", mac="Mac/Simple", prop="Propagation/FreeSpace",
                           ifq="Queue/DropTail", ifq_len=100, stop_time=33.33, width=1000.5, height=750,
                           trace_file="w.tr", nam_file="w.nam", run_nam=False)
    sc.nodes = [Node(0, 12.345678, 99.5, "a"), Node(1, 500, 375), Node(3, 1000.5, 750), Node(7, 0, 0)]
    sc.movements = [Movement(1, 20, 100, 100, 2.5), Movement(0, 5.5, 900, 700, 10),
                    Movement(3, 5.5, 10, 10, 0.5), Movement(1, 0, 1, 1, 1)]
    sc.flows = [Flow(0, 3, "TCP", "TCP/Sack1", "FTP", 1, 30, window=8),
                Flow(1, 7, "UDP", app="CBR", start=2, stop=33, packet_size=64, rate="2m")]
    return sc


def wired_apps():
    sc = Scene()
    sc.settings = Settings(stop_time=10, run_nam=False)
    sc.nodes = [Node(0, 100, 300), Node(1, 300, 300), Node(2, 500, 300)]
    sc.links = [Link(0, 1, "2Mb", "10ms"), Link(1, 2, "1Mb", "20ms")]
    sc.flows = [
        Flow(0, 2, "TCP", "TCP/Reno", "FTP", 0.5, 9, tcp_packet_size=1460, max_cwnd=64,
             window_init=2, tcp_tick=0.01, max_burst=4),
        Flow(0, 2, "UDP", app="CBR", start=1, stop=8, packet_size=500, interval=0.005, random=True),
        Flow(2, 0, "UDP", app="Exponential", start=1, stop=8, packet_size=210, rate="128k"),
        Flow(1, 0, "UDP", app="Pareto", start=2, stop=9, rate="64k", burst_time=0.25, idle_time=1,
             shape=1.2),
        Flow(0, 1, "Ping", app="Ping", start=1, stop=2),
        Flow(2, 1, "Ping", app="Ping", start=3, stop=6.5, interval=0.5),
    ]
    return sc


def wireless_apps():
    sc = wireless_basic()
    sc.settings.run_nam = False
    # 0 and 2 are out of range (~364 m), so pings must hop through 1 (default range 250 m)
    sc.nodes = [Node(0, 50, 50), Node(1, 200, 150), Node(2, 400, 150)]
    sc.movements = [Movement(1, 3, 220, 170, 8)]
    sc.flows = [Flow(0, 2, "Ping", app="Ping", start=1, stop=9, interval=2),
                Flow(2, 1, "UDP", app="Pareto", start=2, stop=8, packet_size=512, rate="100k")]
    return sc


def wireless_radio():
    sc = wireless_apps()
    sc.settings.radio = dict(RADIO_80211B)
    sc.settings.router_trace = False
    sc.settings.mac_trace = True
    # 22.5 m range with these values, so the nodes sit close together
    sc.nodes = [Node(0, 10, 10), Node(1, 25, 20), Node(2, 40, 20)]
    sc.movements = [Movement(1, 3, 26, 21, 1)]
    return sc


def err_radio():
    sc = wireless_basic()
    sc.settings.radio = {"Pt_": "0", "RXThresh_": "-1e-9", "freq_": "2.4GHz", "dataRate_": "11",
                         "basicRate_": "1Mb", "Foo_": "1", "Gt_": "1e", "L_": "1.0; exec rm"}
    return sc


def err_apps():
    sc = Scene()
    sc.settings.stop_time = 10
    sc.nodes = [Node(0, 1, 1), Node(1, 2, 2)]
    sc.links = [Link(0, 1)]
    sc.flows = [Flow(0, 1, "TCP", tcp_packet_size=0, max_cwnd=0, window_init=0, tcp_tick=0, max_burst=-1),
                Flow(0, 1, "UDP", app="Telnet"),
                Flow(0, 1, "UDP", app="CBR", interval=0),
                Flow(0, 1, "UDP", app="Exponential", burst_time=0, idle_time=1),
                Flow(0, 1, "UDP", app="Pareto", idle_time=-1, shape=1),
                Flow(0, 1, "Ping", app="FTP", interval=-0.5)]
    return sc


def wired_agents():
    sc = Scene()
    sc.settings = Settings(stop_time=10, run_nam=False)
    sc.nodes = [Node(0, 100, 300), Node(1, 300, 300), Node(2, 500, 300)]
    sc.links = [Link(0, 1, "2Mb", "10ms"), Link(1, 2, "1Mb", "20ms", "CBQ", queue_limit=20)]
    sc.flows = [Flow(0, 1, "UDP", app="CBR", start=1, stop=2)]
    sc.agents = [
        Agent(0, 0, "TCP/Sack1", peer=1, packet_size=1460, window=30, max_cwnd=20, window_init=2,
              tcp_tick=0.02, max_burst=4),
        Agent(1, 2, "TCPSink/Sack1"), Agent(2, 0, "UDP", peer=3, packet_size=2000), Agent(3, 2, "Null"),
        Agent(4, 2, "Ping", peer=5), Agent(5, 0, "Ping"), Agent(6, 1, "TCP/Vegas", peer=8),
        Agent(8, 0, "TCPSink"), Agent(9, 1, "Null"),
    ]
    sc.apps = [App(0, "FTP", 1, 9), App(2, "CBR", 1, 8, packet_size=500, interval=0.01, random=True),
               App(2, "Pareto", 2, 8, rate="64k", shape=1.4), App(4, "Ping", 1, 9, interval=1.5),
               App(4, "Ping", 2.25, 3), App(6, "Exponential", 1, 9, packet_size=210, rate="100k"),
               App(5, "Ping", times=[2.5, 1.25, 3, 0.1])]
    return sc


def wireless_agents():
    sc = wireless_apps()
    sc.flows = []
    sc.agents = [Agent(0, 0, "Ping", peer=1), Agent(1, 2, "Ping"), Agent(2, 1, "TCP", peer=3), Agent(3, 2, "TCPSink")]
    sc.agents[0].packet_size, sc.agents[1].packet_size = 500, 300
    sc.apps = [App(0, "Ping", 1, 9, interval=2), App(2, "FTP", 2, 8), App(1, "Ping", 1.5, 2)]
    sc.agents[2].cwnd_file = "cwnd.txt"
    return sc


def wired_lan():
    """Program 03 shape: two TCP senders into a LAN, cwnd recorded for xgraph."""
    sc = Scene()
    sc.settings = Settings(stop_time=10, trace_file="pg3.tr", nam_file="pg3.nam", run_xgraph=True)
    sc.nodes = [Node(i, x, y) for i, (x, y) in enumerate([(100, 400), (250, 250), (100, 100), (400, 250),
                                                          (550, 150), (550, 350)])]
    sc.links = [Link(0, 1, "100.0Mb", "10ms", queue_limit=50, color="blue"),
                Link(2, 1, "100.0Mb", "10ms", queue_limit=20, color="green"),
                Link(1, 3, "100.0Mb", "10ms", queue_limit=50), Link(3, 4, duplex=False, color="Red")]
    sc.lans = [Lan([3, 4, 5], "1Mb", "40ms", "Mac", x=500, y=250), Lan([0, 2], "2Mb", "1ms", queue="Queue/RED")]
    sc.flows = [Flow(0, 5, "UDP", app="CBR", start=1, stop=2)]
    sc.agents = [Agent(0, 0, "TCP/Reno", peer=1, packet_size=1500, window=8000, color="Yellow", cwnd_file="WinFileReno"),
                 Agent(1, 4, "TCPSink"),
                 Agent(3, 2, "TCP/Reno", peer=4, packet_size=1500, window=8000, cwnd_file="WinFileNewReno"),
                 Agent(4, 5, "TCPSink"), Agent(5, 2, "TCP", peer=6, cwnd_file="idle.cw"), Agent(6, 0, "TCPSink")]
    sc.apps = [App(0, "FTP", 0.1, 10), App(3, "FTP", 0.1, 10), App(0, "FTP", 0.05, 1)]
    return sc


def err_agents():
    sc = Scene()
    sc.nodes = [Node(0, 1, 1), Node(1, 2, 2)]
    sc.links = [Link(0, 1)]
    sc.agents = [Agent(0, 0, "TCP", peer=1), Agent(1, 1, "Null", peer=0), Agent(2, 9, "Foo", window=0, max_cwnd=0,
                 window_init=0, max_burst=0, packet_size=0, tcp_tick=0), Agent(3, 1, "UDP", peer=77),
                 Agent(4, 0, "Ping", peer=5), Agent(5, 0, "Ping"), Agent(6, 1, "Ping", peer=5), Agent(6, 0, "UDP"),
                 Agent(-1, 0, "Null")]
    sc.apps = [App(50), App(1, "FTP"), App(3, "FTP", start=-1, stop=-2), App(6, "CBR", 1, 99, rate="x", packet_size=0, interval=0),
               App(3, "Pareto", burst_time=0, shape=1), App(4, "Ping", interval=-1), App(3, "Exponential", idle_time=0),
               App(3, "CBR", times=[1]), App(4, "Ping", times=[0.5, 6, -1])]
    sc.agents[0].color, sc.agents[0].cwnd_file = "light blue", "out.tr"
    sc.agents[3].cwnd_file = "a b"
    sc.agents[4].cwnd_file = sc.agents[5].cwnd_file = "ping.cw"
    return sc


def err_lan():
    sc = Scene()
    sc.nodes = [Node(0, 1, 1), Node(1, 2, 2), Node(2, 3, 3), Node(3, 4, 4)]
    sc.links = [Link(0, 1, color="#ff0000")]
    sc.lans = [Lan([1, 7, 1]), Lan([2], "fast", "1 ms", "Mac/802_11", "Queue/FQ"), Lan([1, 2])]
    sc.agents = [Agent(0, 0, "TCP", peer=1), Agent(1, 3, "TCPSink")]
    return sc


def err_agent_paths():
    sc = Scene()
    sc.nodes = [Node(0, 0, 0), Node(1, 100, 0)]
    sc.links = [Link(0, 1, duplex=False)]
    sc.agents = [Agent(0, 0, "TCP", peer=1), Agent(1, 1, "TCPSink"), Agent(2, 1, "UDP", peer=3), Agent(3, 0, "Null"),
                 Agent(4, 0, "UDP", peer=5), Agent(5, 1, "Null"), Agent(6, 0, "Ping", peer=7), Agent(7, 1, "Ping")]
    return sc


def err_line_breaks():
    sc = Scene()
    sc.nodes = [Node(0, 1, 1, "a\nputs hi"), Node(1, 2, 2, "b\\"), Node(2, 3, 3, "c\r")]
    sc.links = [Link(0, 1, "1Mb\n", "10ms\n")]
    sc.flows = [Flow(0, 1, "UDP", app="CBR", rate="5k\n")]
    sc.settings.trace_file = "a.tr\n"
    return sc


def err_wired_many():
    sc = wired_basic()
    sc.nodes.append(Node(2, 1, 1))
    sc.links = [Link(0, 1, "fast", "10"), Link(1, 0), Link(0, 0), Link(0, 9), Link(1, 2, "1.Mb", "5 ms", "Foo", queue_limit=0),
                Link(1, 2, "1Gb", "3us")]
    sc.settings.stop_time = -1
    sc.settings.trace_file = "a b.tr"
    sc.settings.nam_file = ""
    return sc


def err_flows_many():
    sc = Scene()
    sc.settings.stop_time = 5
    sc.nodes = [Node(0, 1, 1), Node(1, 2, 2)]
    sc.links = [Link(0, 1)]
    sc.flows = [Flow(0, 0), Flow(0, 7), Flow(0, 1, "ICMP"),
                Flow(0, 1, "TCP", "TCP/Foo", "CBR", window=0),
                Flow(0, 1, "UDP", app="FTP", rate="1.5.5", packet_size=0),
                Flow(0, 1, "TCP", start=-1, stop=-2),
                Flow(0, 1, "UDP", app="CBR", start=1, stop=99, packet_size=70000, rate="5x")]
    return sc


def err_wireless_many():
    sc = Scene()
    sc.settings = Settings(mode="wireless", routing="FOO", mac="x", prop="y", ifq="z", ifq_len=0,
                           antenna="a", phy="p", channel="c", ll="l", stop_time=10, width=100, height=100)
    sc.nodes = [Node(0, -1, 5), Node(1, 50, 500)]
    sc.movements = [Movement(9, 1, 1, 1), Movement(0, 11, 5, 5), Movement(0, -1, 5, 5, 0),
                    Movement(1, 2, 200, 5, -3)]
    return sc


def err_wireless_size():
    sc = Scene()
    sc.settings = Settings(mode="wireless", width=0, height=-5)
    sc.nodes = [Node(0, 0, 0), Node(0, 0, 0)]
    return sc


def err_unreachable():
    sc = wired_basic()
    sc.nodes.append(Node(3, 700, 300))
    sc.flows.append(Flow(0, 3, "TCP", "TCP", "FTP", 1, 2))
    sc.flows.append(Flow(3, 1, "UDP", app="CBR", start=1, stop=2))
    return sc


def err_simplex():
    sc = Scene()
    sc.nodes = [Node(0, 0, 0), Node(1, 100, 0), Node(2, 200, 0)]
    sc.links = [Link(0, 1, duplex=False), Link(1, 2)]
    sc.flows = [
        Flow(0, 2, "UDP", app="CBR", start=1, stop=2),                 # ok: forward path exists
        Flow(2, 0, "UDP", app="CBR", start=1, stop=2),                 # no path: link is one-way
        Flow(0, 2, "TCP", "TCP", "FTP", 1, 2),                         # no ACK path back
        Flow(2, 0, "TCP", "TCP", "FTP", 1, 2),                         # no forward path
        Flow(0, 2, "Ping", app="Ping", start=1, stop=2),               # no reply path back
    ]
    return sc


def err_no_nodes():
    return Scene()


def err_mode():
    sc = wired_basic()
    sc.settings.mode = "bogus"
    return sc


SCENES = {
    "wired_basic": wired_basic, "wired_all": wired_all, "wired_sparse_ids": wired_sparse_ids,
    "wireless_basic": wireless_basic, "wireless_all": wireless_all,
    "wired_apps": wired_apps, "wireless_apps": wireless_apps, "err_apps": err_apps,
    "wireless_radio": wireless_radio, "err_radio": err_radio, "err_line_breaks": err_line_breaks,
    "wired_agents": wired_agents, "wireless_agents": wireless_agents, "err_agents": err_agents,
    "err_agent_paths": err_agent_paths, "wired_lan": wired_lan, "err_lan": err_lan,
    "err_wired_many": err_wired_many, "err_flows_many": err_flows_many,
    "err_wireless_many": err_wireless_many, "err_wireless_size": err_wireless_size,
    "err_unreachable": err_unreachable, "err_simplex": err_simplex,
    "err_no_nodes": err_no_nodes, "err_mode": err_mode,
}

G_VALUES = [0.0, 1, 1.5, 100, 123456, 1234567, 999999.5, 0.0001, 0.00001, 1.5e-5, 123456.789, 99999.95,
            0.1 + 0.2, 1 / 3, 200 / 3, 1e6, 1e10, 1e-10, 3.333333, 12.5, 33.33, -2.5, -0.0001234, 1e5,
            100000.5, 0.5, 5.0e-5, 12345.6789, 1e21, 7, 0.30000000000000004, 1000.5, 99999.99, 999999.4]


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    for name, build in SCENES.items():
        sc = build()
        sc.save(os.path.join(OUT, name + ".json"))
        errs = validate(sc)
        if errs:
            with open(os.path.join(OUT, name + ".err"), "w", encoding="utf-8") as fh:
                fh.write("\n".join(errs) + "\n")
        else:
            with open(os.path.join(OUT, name + ".tcl"), "w", encoding="utf-8") as fh:
                fh.write(generate(sc))
    with open(os.path.join(OUT, "g_cases.txt"), "w", encoding="utf-8") as fh:
        for v in G_VALUES:
            fh.write(f"{v!r}\t{g(v)}\n")
    print(f"wrote {len(SCENES)} scenes + {len(G_VALUES)} number cases to {OUT}")


if __name__ == "__main__":
    main()
