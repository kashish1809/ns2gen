import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ns2gen.model import Agent, App, Scene, Node, Link, Flow, Movement, Settings
from ns2gen.tclgen import generate, validate


def wired_scene():
    sc = Scene()
    sc.nodes = [Node(0, 100, 300), Node(1, 300, 300), Node(2, 500, 300)]
    sc.links = [Link(0, 1, "2Mb", "10ms"), Link(1, 2, "1Mb", "20ms", "RED", queue_limit=15)]
    sc.flows = [
        Flow(0, 2, "TCP", "TCP/Reno", "FTP", 0.5, 4.0, window=30),
        Flow(2, 0, "UDP", app="CBR", start=1.0, stop=3.0, packet_size=512, rate="300k"),
    ]
    return sc


def wireless_scene():
    sc = Scene()
    sc.settings = Settings(mode="wireless", stop_time=10, width=500, height=500)
    sc.nodes = [Node(0, 50, 50), Node(1, 250, 250), Node(2, 450, 100)]
    sc.flows = [Flow(0, 2, "UDP", app="CBR", start=1, stop=9)]
    sc.movements = [Movement(1, 3, 400, 400, 8)]
    return sc


def test_wired_output():
    t = generate(wired_scene())
    assert t.count("[new Simulator]") == 1
    assert "$ns duplex-link $n0 $n1 2Mb 10ms DropTail" in t
    assert "$ns duplex-link $n1 $n2 1Mb 20ms RED" in t
    assert "$ns queue-limit $n1 $n2 15" in t and "$ns queue-limit $n2 $n1 15" in t
    assert "set tcp0 [new Agent/TCP/Reno]" in t
    assert "$tcp0 set window_ 30" in t
    assert "set sink0 [new Agent/TCPSink]" in t
    assert "set udp0 [new Agent/UDP]" in t
    assert "$cbr0 set packetSize_ 512" in t and "$cbr0 set rate_ 300k" in t
    assert "$ns connect $udp0 $null0" in t
    assert '$ns at 4 "$ftp0 stop"' in t
    assert '$ns at 5 "finish"' in t
    assert t.rstrip().endswith("$ns run")
    assert "orient right" in t  # nodes laid out left to right


def test_braces_balanced():
    for sc in (wired_scene(), wireless_scene()):
        t = generate(sc)
        assert t.count("{") == t.count("}")
        assert t.count("[") == t.count("]")


def test_orient_directions():
    sc = Scene()
    sc.nodes = [Node(0, 0, 0), Node(1, 0, 100), Node(2, 100, 100)]
    sc.links = [Link(0, 1), Link(0, 2)]
    t = generate(sc)
    assert "$n0 $n1 orient up" in t
    assert "$n0 $n2 orient right-up" in t


def test_node_ids_compacted():
    sc = wired_scene()
    sc.remove_node(1)  # ids 0 and 2 remain, links/flows touching 1 gone
    sc.links.append(Link(0, 2))
    sc.flows = [Flow(0, 2, "TCP", "TCP", "FTP", 1, 2)]
    t = generate(sc)
    assert "set n0 [$ns node]" in t and "set n1 [$ns node]" in t
    assert "n2" not in t.split("proc finish")[1].split("$ns run")[0].replace("$ns at", "")


def test_wireless_output():
    t = generate(wireless_scene())
    assert "set val(nn) 3" in t
    assert "create-god $val(nn)" in t
    assert "$node_(1) set X_ 250" in t
    assert '$ns at 3 "$node_(1) setdest 400 400 8"' in t
    assert "$ns attach-agent $node_(0) $udp0" in t
    assert "duplex-link" not in t


def test_run_nam_toggle():
    sc = wired_scene()
    assert "exec nam out.nam &" in generate(sc)
    sc.settings.run_nam = False
    assert "exec nam" not in generate(sc)


@pytest.mark.parametrize("mutate,needle", [
    (lambda s: s.links.__setitem__(0, Link(0, 1, "fast", "10ms")), "bandwidth"),
    (lambda s: s.links.__setitem__(0, Link(0, 1, "1Mb", "10")), "delay"),
    (lambda s: s.links.__setitem__(0, Link(0, 0)), "itself"),
    (lambda s: s.links.append(Link(1, 0)), "duplicate"),
    (lambda s: s.flows.append(Flow(0, 0)), "same"),
    (lambda s: s.flows.append(Flow(0, 2, "TCP", app="CBR")), "carry FTP"),
    (lambda s: s.flows.append(Flow(0, 2, "UDP", app="FTP")), "carry CBR"),
    (lambda s: s.flows.append(Flow(0, 2, "TCP", start=3, stop=2)), "start < stop"),
    (lambda s: s.flows.append(Flow(0, 2, "TCP", start=1, stop=99)), "after simulation end"),
    (lambda s: s.flows.append(Flow(0, 9)), "unknown node"),
    (lambda s: setattr(s.settings, "trace_file", "a b.tr"), "Trace file"),
    (lambda s: setattr(s.settings, "stop_time", 0), "Stop time"),
    (lambda s: setattr(s.nodes[0], "label", "a\nputs hi"), "line breaks"),
    (lambda s: setattr(s.links[0], "bandwidth", "1Mb\n"), "bandwidth"),
    (lambda s: s.flows.append(Flow(0, 2, "ICMP")), "TCP, UDP or Ping"),
    (lambda s: s.flows.append(Flow(0, 2, "UDP", app="Telnet")), "carry CBR, Exponential or Pareto"),
    (lambda s: s.flows.append(Flow(0, 2, "TCP", max_cwnd=0)), "max cwnd"),
    (lambda s: s.flows.append(Flow(0, 2, "TCP", window_init=0)), "initial window"),
    (lambda s: s.flows.append(Flow(0, 2, "TCP", max_burst=0)), "max burst"),
    (lambda s: s.flows.append(Flow(0, 2, "TCP", tcp_packet_size=70000)), "TCP packet size"),
    (lambda s: s.flows.append(Flow(0, 2, "TCP", tcp_tick=0)), "TCP tick"),
    (lambda s: s.flows.append(Flow(0, 2, "UDP", app="CBR", interval=0)), "interval"),
    (lambda s: s.flows.append(Flow(0, 2, "UDP", app="Exponential", idle_time=0)), "burst and idle"),
    (lambda s: s.flows.append(Flow(0, 2, "UDP", app="Pareto", shape=0.9)), "shape"),
    (lambda s: s.flows.append(Flow(0, 2, "Ping", app="CBR")), "Ping app"),
    (lambda s: s.flows.append(Flow(0, 2, "Ping", app="Ping", interval=-1)), "interval"),
])
def test_validation_errors(mutate, needle):
    sc = wired_scene()
    mutate(sc)
    errs = validate(sc)
    assert any(needle.lower() in e.lower() for e in errs), errs
    with pytest.raises(ValueError):
        generate(sc)


def test_disconnected_flow_detected():
    sc = wired_scene()
    sc.links = [Link(0, 1)]
    assert any("no link path" in e for e in validate(sc))


def test_simplex_direction_respected():
    sc = Scene()
    sc.nodes = [Node(0, 0, 0), Node(1, 100, 0)]
    sc.links = [Link(0, 1, duplex=False)]
    # UDP forward over a one-way link is fine
    sc.flows = [Flow(0, 1, "UDP", app="CBR", start=1, stop=2)]
    assert validate(sc) == []
    # UDP against the direction: no path
    sc.flows = [Flow(1, 0, "UDP", app="CBR", start=1, stop=2)]
    assert any("no link path" in e for e in validate(sc))
    # TCP needs ACKs back, so one-way link is not enough
    sc.flows = [Flow(0, 1, "TCP", "TCP", "FTP", 1, 2)]
    assert any("return path" in e for e in validate(sc))
    sc.links[0].duplex = True
    assert validate(sc) == []


def test_new_apps_output():
    sc = wired_scene()
    sc.flows = [
        Flow(0, 2, "TCP", max_cwnd=20, tcp_tick=0.01),
        Flow(0, 2, "UDP", app="CBR", interval=0.01, random=True),
        Flow(2, 0, "UDP", app="Pareto", rate="64k"),
        Flow(0, 2, "Ping", app="Ping", start=1, stop=2, interval=0.5),
    ]
    t = generate(sc)
    assert "$tcp0 set maxcwnd_ 20" in t and "$tcp0 set tcpTick_ 0.01" in t
    assert "windowInit_" not in t  # unset options keep ns2 defaults
    assert "$cbr0 set interval_ 0.01" in t and "$cbr0 set rate_" not in t
    assert "$cbr0 set random_ 1" in t
    assert "set par1 [new Application/Traffic/Pareto]" in t and "$par1 set shape_ 1.5" in t
    assert t.count("Agent/Ping instproc recv") == 1
    assert '$ns at $t "$ping0 send"' in t
    assert t.count("{") == t.count("}")


def test_ping_needs_return_path():
    sc = Scene()
    sc.nodes = [Node(0, 0, 0), Node(1, 100, 0)]
    sc.links = [Link(0, 1, duplex=False)]
    sc.flows = [Flow(0, 1, "Ping", app="Ping", start=1, stop=2)]
    assert any("Ping needs a return path" in e for e in validate(sc))


def test_old_flow_json_loads_with_defaults():
    old = {"flows": [{"src": 0, "dst": 1, "proto": "UDP", "app": "CBR"}],
           "nodes": [{"id": 0}, {"id": 1}], "links": [{"a": 0, "b": 1}]}
    f = Scene.from_dict(old).flows[0]
    assert f.interval is None and f.random is False and f.max_cwnd is None


def test_radio_and_trace_output():
    sc = wireless_scene()
    t = generate(sc)
    assert "Phy/WirelessPhy set" not in t  # nothing set, nothing written
    assert "-channel $chan" in t and "-channelType" not in t
    assert "-agentTrace ON" in t and "-macTrace OFF" in t
    sc.settings.radio = {"RXThresh_": "5.82587e-09", "Pt_": "0.031622777", "dataRate_": "11Mb"}
    sc.settings.mac_trace = True
    t = generate(sc)
    assert "Phy/WirelessPhy set Pt_ 0.031622777" in t
    assert "Mac/802_11 set dataRate_ 11Mb" in t
    assert t.index("set Pt_") < t.index("set RXThresh_")  # fixed order, not dict order
    assert "-macTrace ON" in t


@pytest.mark.parametrize("name,val,needle", [
    ("Foo_", "1", "Unknown radio parameter"),
    ("Pt_", "0", "positive number"),
    ("Pt_", "-1", "positive number"),
    ("Pt_", "1; exec rm", "positive number"),
    ("freq_", "2.4GHz", "positive number"),
    ("dataRate_", "11", "e.g. 11Mb"),
])
def test_radio_validation(name, val, needle):
    sc = wireless_scene()
    sc.settings.radio = {name: val}
    assert any(needle in e for e in validate(sc)), validate(sc)


def test_radio_ignored_in_wired_mode():
    sc = wired_scene()
    sc.settings.radio = {"Foo_": "x"}
    assert validate(sc) == []


def test_preset_roundtrip():
    a = wireless_scene().settings
    a.routing, a.mac_trace, a.radio = "DSDV", True, {"Pt_": "0.2"}
    b = Settings()
    b.apply_preset(json.loads(json.dumps(a.preset())))
    assert (b.routing, b.mac_trace, b.radio) == ("DSDV", True, {"Pt_": "0.2"})
    assert b.stop_time == Settings().stop_time  # presets leave non-wireless settings alone
    with pytest.raises(ValueError):
        b.apply_preset({"radio": {"Pt_": 1}})
    with pytest.raises(ValueError):
        b.apply_preset({"ifq_len": "50"})


def test_agents_and_apps():
    sc = wired_scene()
    sc.flows = []
    ping, pong = sc.add_agent(0, "Ping"), sc.add_agent(2, "Ping")
    tcp, sink = sc.add_agent(0, "TCP/Reno"), sc.add_agent(2, "TCPSink")
    ping.peer, tcp.peer, tcp.window = pong.id, sink.id, 25
    sc.apps = [App(ping.id, "Ping", 1, 4, interval=0.5), App(tcp.id, "FTP")]
    t = generate(sc)
    assert "$ns attach-agent $n0 $agent0" in t and "$ns connect $agent0 $agent1" in t
    assert "$agent2 set window_ 25" in t and "$app1 attach-agent $agent2" in t
    assert t.count("Agent/Ping instproc recv") == 1 and '$ns at $t "$agent0 send"' in t
    sc.apps.append(App(sink.id, "FTP"))
    assert any("cannot run on a TCPSink" in e for e in validate(sc))
    sc.apps.pop()
    sc.remove_agent(sink.id)
    assert tcp.peer is None and any("connect agent 2" in e for e in validate(sc))
    sc.remove_node(0)
    assert [a.id for a in sc.agents] == [pong.id] and sc.apps == []


def test_ping_both_ends_and_size():
    sc = wired_scene()
    sc.flows = []
    p0, p5 = sc.add_agent(0, "Ping"), sc.add_agent(2, "Ping")
    p0.peer, p0.packet_size, p5.packet_size = p5.id, 50000, 30000
    sc.apps = [App(p0.id, "Ping", 0.1, 1), App(p5.id, "Ping", 0.1, 1)]
    assert validate(sc) == []                       # p5 answers p0, so it may send too
    t = generate(sc)
    assert "$agent0 set packetSize_ 50000" in t and "$agent1 set packetSize_ 30000" in t
    assert t.count("$ns connect") == 1
    p0.peer = None
    assert any("connect agent 1" in e for e in validate(sc))


def test_ping_send_times():
    sc = wired_scene()
    sc.flows = []
    a, b = sc.add_agent(0, "Ping"), sc.add_agent(2, "Ping")
    a.peer = b.id
    sc.apps = [App(a.id, "Ping", times=[0.3, 0.1, 1.0])]
    pings = [l for l in generate(sc).splitlines() if l.endswith('"$agent0 send"')]
    assert pings == ['$ns at 0.3 "$agent0 send"', '$ns at 0.1 "$agent0 send"', '$ns at 1 "$agent0 send"']
    sc.apps[0].times = [9]
    assert any("send time 9s is outside" in e for e in validate(sc))
    with pytest.raises(ValueError):
        Scene.from_dict({"apps": [{"agent": 0, "times": ["x"]}]})


def test_cbq_link_gets_classes():
    sc = wired_scene()
    sc.links[0].queue = "CBQ"
    t = generate(sc)
    assert t.count("$cbql bind $cbqc 0 2") == 2  # one per direction, both flows
    sc.links[0].duplex = False
    sc.flows = sc.flows[:0]
    assert generate(sc).count("$cbql bind") == 1


def test_nam_positions_follow_movement():
    sc = wireless_scene()  # node 1 leaves (250, 250) at t=3 for (400, 400) at 8 m/s
    lines = [l for l in generate(sc).splitlines() if "puts $namtrace {n" in l]
    assert lines[0] == ('$ns at 4 "puts $namtrace {n -t 4 -s 1 -x 255.657 -y 255.657 '
                        '-U 5.65685 -V 5.65685 -T 25.5165}"')
    assert lines[-1].startswith('$ns at 9 ')        # stops at the simulation end (10 s)
    sc.movements[0].speed = 100                      # arrives after 2.12 s
    lines = [l for l in generate(sc).splitlines() if "puts $namtrace {n" in l]
    assert len(lines) == 3 and "-x 400 -y 400 -U 0 -V 0 -T 0" in lines[-1]
    sc.movements = []
    assert "puts $namtrace {n" not in generate(sc)


def test_wireless_validation():
    sc = wireless_scene()
    sc.nodes[0].x = 9999
    sc.movements[0].speed = 0
    errs = " ".join(validate(sc))
    assert "outside topology" in errs and "speed" in errs


def test_json_roundtrip(tmp_path):
    for sc in (wired_scene(), wireless_scene()):
        p = tmp_path / "s.json"
        sc.save(str(p))
        back = Scene.load(str(p))
        assert generate(back) == generate(sc)
        json.loads(p.read_text())


def test_cascade_delete():
    sc = wired_scene()
    sc.remove_node(2)
    assert all(2 not in (l.a, l.b) for l in sc.links)
    assert sc.flows == []
