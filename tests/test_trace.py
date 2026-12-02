"""Trace analysis. Lines are copied from real ns2 2.35 traces, trimmed to a few packets."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ns2gen.trace import analyze, report

# cbr 0.1 -> 2.1 over nodes 0-1-2: packet 71 arrives, 72 is dropped at node 0, 73 arrives
WIRED = """\
+ 1 0 1 cbr 500 ------- 2 0.1 2.1 0 71
- 1 0 1 cbr 500 ------- 2 0.1 2.1 0 71
r 1.01 0 1 cbr 500 ------- 2 0.1 2.1 0 71
+ 1.01 1 2 cbr 500 ------- 2 0.1 2.1 0 71
r 1.03 1 2 cbr 500 ------- 2 0.1 2.1 0 71
+ 1.5 0 1 cbr 500 ------- 2 0.1 2.1 1 72
d 1.5 0 1 cbr 500 ------- 2 0.1 2.1 1 72
+ 2 0 1 cbr 500 ------- 2 0.1 2.1 2 73
r 2.01 0 1 cbr 500 ------- 2 0.1 2.1 2 73
+ 2.01 1 2 cbr 500 ------- 2 0.1 2.1 2 73
r 2.05 1 2 cbr 500 ------- 2 0.1 2.1 2 73
"""

# ping 0 -> 2 relayed by node 1: uid 0 arrives, uid 5 is dropped in node 0's queue
WIRELESS = """\
s 1.000000000 _0_ AGT  --- 0 ping 64 [0 0 0 0] ------- [0:0 2:0 32 0]
r 1.000000000 _0_ RTR  --- 0 ping 64 [0 0 0 0] ------- [0:0 2:0 32 0]
f 1.010000000 _1_ RTR  --- 0 ping 84 [13a 1 0 800] ------- [0:0 2:0 31 2]
r 1.016908990 _2_ AGT  --- 0 ping 84 [13a 2 1 800] ------- [0:0 2:0 29 2]
s 2.000000000 _0_ AGT  --- 5 ping 64 [0 0 0 0] ------- [0:0 2:0 32 0]
D 2.024000000 _0_ RTR  IFQ 5 ping 64 [0 0 0 0] ------- [0:0 2:0 30 0] [0] 0 0
M 3.00000 1 (200.00, 150.00, 0.00), (220.00, 170.00), 8.00
s 1.000000000 _0_ RTR  --- 0 AODV 48 [0 0 0 0] ------- [0:255 -1:255 30 0] [0x2 1 1 [2 0] [0 4]] (REQUEST)
"""


def test_wired_flow_numbers():
    a = analyze(WIRED.splitlines())
    assert (a.lines, a.skipped) == (11, 0)
    [f] = a.flows.values()
    assert (f.src, f.dst, f.ptype, f.label) == ("0.1", "2.1", "cbr", "flow 2")
    assert (f.sent, f.received, f.dropped) == (3, 2, 1)  # hop 1->2 enqueue is not a new send
    assert abs(f.loss_pct - 100 / 3) < 1e-9
    assert abs(f.avg_delay_ms - 40) < 1e-9               # (0.03 + 0.05) / 2
    assert abs(f.throughput_kbps - 1000 * 8 / 1.05 / 1000) < 1e-9


def test_wired_counts():
    a = analyze(WIRED.splitlines())
    assert a.counts[("+", "LINK", "cbr", 0)] == [3, 1500]
    assert a.counts[("r", "LINK", "cbr", 2)] == [2, 1000]  # 'r' is counted at the receiving node
    assert a.counts[("d", "LINK", "cbr", 0)] == [1, 500]


def test_wireless_flow_numbers():
    a = analyze(WIRELESS.splitlines())
    assert (a.lines, a.skipped, a.wireless) == (8, 0, True)  # movement line is not "not understood"
    f = a.flows[("ping", "0:0", "2:0")]
    assert (f.sent, f.received, f.dropped) == (2, 1, 1)
    assert abs(f.avg_delay_ms - 16.90899) < 1e-6
    assert a.counts[("f", "RTR", "ping", 1)] == [1, 84]
    text = report(a)
    assert "AODV" not in text.split("Packet counts")[0]  # no AGT sends: not listed as a flow


def test_wireless_without_agent_trace():
    lines = [l for l in WIRELESS.splitlines() if " AGT " not in l]
    assert "turn on agent trace" in report(analyze(lines))


def test_unknown_formats():
    a = analyze(["s -t 1.0 -Hs 0 -Hd 2 -Ni 0 -Nx 50 -Ny 50", "garbage", ""])
    assert (a.lines, a.skipped) == (2, 2)
    assert "not supported" in report(a)
    mixed = analyze(WIRED.splitlines() + ["r x y z cbr 500 ------- 2 0.1 2.1 0 71"])
    assert mixed.skipped == 1 and mixed.lines == 12
