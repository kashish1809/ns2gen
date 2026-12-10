import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ns2gen.geometry import Viewport, dist_point_segment, offset_segment, trim_segment, nice_step
from ns2gen.history import History

ROOT = os.path.join(os.path.dirname(__file__), "..")


def test_viewport_roundtrip_and_y_up():
    vp = Viewport(500, 400, 700, 600)
    cx, cy = vp.to_canvas(120, 300)
    x, y = vp.to_world(cx, cy)
    assert abs(x - 120) < 1e-9 and abs(y - 300) < 1e-9
    # higher world y -> smaller canvas y (up on screen)
    assert vp.to_canvas(0, 400)[1] < vp.to_canvas(0, 0)[1]
    assert vp.clamp(-5, 999) == (0.0, 400)


def test_segment_helpers():
    assert dist_point_segment(5, 3, 0, 0, 10, 0) == 3
    assert dist_point_segment(-4, 3, 0, 0, 10, 0) == 5  # beyond endpoint
    assert dist_point_segment(1, 1, 2, 2, 2, 2) > 1.4
    ax, ay, bx, by = offset_segment(0, 0, 10, 0, 5)
    assert abs(ay) == 5 and abs(by) == 5 and ax == 0 and bx == 10
    assert trim_segment(0, 0, 100, 0, 15) == (15, 0, 85, 0)
    assert trim_segment(0, 0, 10, 0, 15) == (0, 0, 10, 0)


def test_nice_step():
    assert nice_step(1.0) == 50.0
    assert nice_step(0.1) == 500.0


def test_history():
    h = History()
    assert h.undo("x") is None
    h.push("a"); h.push("b")
    assert h.undo("c") == "b"
    assert h.undo("b") == "a"
    assert h.redo("a") == "b"
    h.push("z")
    assert h.redo("q") is None  # redo cleared by new push


def test_cli_export(tmp_path):
    out = tmp_path / "o.tcl"
    ex = os.path.join(ROOT, "examples", "wired-dumbbell.json")
    r = subprocess.run([sys.executable, "-m", "ns2gen", ex, "--export", str(out)],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "$ns run" in out.read_text()


def test_cli_export_invalid(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"nodes": [{"id": 0}], "flows": [{"src": 0, "dst": 5}]}))
    r = subprocess.run([sys.executable, "-m", "ns2gen", str(bad), "--export", str(tmp_path / "o.tcl")],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 1 and "unknown node" in r.stderr


def test_cli_analyze(tmp_path):
    tr = tmp_path / "out.tr"
    tr.write_text("+ 1 0 1 cbr 500 ------- 2 0.1 1.1 0 7\nr 1.02 0 1 cbr 500 ------- 2 0.1 1.1 0 7\n")
    r = subprocess.run([sys.executable, "-m", "ns2gen", "--analyze", str(tr)],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "flow 2" in r.stdout and "20.00" in r.stdout  # 20 ms delay
    r = subprocess.run([sys.executable, "-m", "ns2gen", "--analyze", str(tmp_path / "missing.tr")],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 1 and "missing.tr" in r.stderr


def test_place_nodes_patterns():
    from ns2gen.geometry import place_nodes
    assert place_nodes("Horizontal chain", 3, 10, 20, 50, 99) == [(10, 20), (60, 20), (110, 20)]
    assert place_nodes("Vertical chain", 2, 10, 20, 99, 30) == [(10, 20), (10, 50)]
    assert place_nodes("Grid", 5, 0, 0, 10, 20, cols=2) == [(0, 0), (10, 0), (0, 20), (10, 20), (0, 40)]
    pts = place_nodes("Random", 50, 0, 0, 0, 0, width=300, height=200, seed=1)
    assert len(pts) == 50 and all(0 <= x <= 300 and 0 <= y <= 200 for x, y in pts)
    assert pts == place_nodes("Random", 50, 0, 0, 0, 0, width=300, height=200, seed=1)
    for bad in (("Grid", 3, 0), ("Horizontal chain", 0, 1), ("Spiral", 3, 1)):
        try:
            place_nodes(bad[0], bad[1], 0, 0, 1, 1, cols=bad[2])
            raise AssertionError(bad)
        except ValueError:
            pass


def test_radio_ranges():
    from ns2gen.model import Settings, RADIO_80211B
    from ns2gen.radio import ranges
    s = Settings(mode="wireless")
    tx, cs = ranges(s)
    assert abs(tx - 250) < 0.1 and abs(cs - 550) < 0.1   # ns2's documented defaults
    s.radio = dict(RADIO_80211B)
    assert abs(ranges(s)[0] - 22.5) < 0.1                 # NSG2's stated 22.5 m
    s.radio = {"Pt_": "abc"}
    assert ranges(s) is None
    s.radio, s.prop = {}, "Propagation/Shadowing"
    assert ranges(s) is None


def test_position_at_follows_setdest():
    from ns2gen.geometry import position_at
    moves = [(2, 100, 0, 10)]                       # leave at t=2, 10 m/s, 100 m away
    assert position_at(0, 0, moves, 1) == (0, 0)     # not moving yet
    assert position_at(0, 0, moves, 7) == (50, 0)    # halfway after 5 s
    assert position_at(0, 0, moves, 99) == (100, 0)  # stops on arrival
    # second move at t=4 takes over from (20, 0) and heads up
    two = [(4, 20, 30, 5), (2, 100, 0, 10)]
    assert position_at(0, 0, two, 4) == (20, 0)
    x, y = position_at(0, 0, two, 6)                 # 10 m of the 30 m leg
    assert abs(x - 20) < 1e-9 and abs(y - 10) < 1e-9
    assert position_at(5, 5, [], 3) == (5, 5)


def test_viewport_zoom_and_pan():
    from ns2gen.geometry import zoom_offset
    base = Viewport(500, 400, 700, 600)
    vp = Viewport(500, 400, 700, 600, zoom=2.0, ox=-40, oy=15)
    assert abs(vp.scale - 2 * base.scale) < 1e-12
    x, y = vp.to_world(*vp.to_canvas(123, 321))
    assert abs(x - 123) < 1e-9 and abs(y - 321) < 1e-9
    # zooming in around a pixel keeps the same world point under it
    raw = Viewport(500, 400, 700, 600, zoom=4.0)
    ox, oy = zoom_offset(vp, 250, 180, raw)
    after = Viewport(500, 400, 700, 600, zoom=4.0, ox=ox, oy=oy)
    for a, b in zip(after.to_world(250, 180), vp.to_world(250, 180)):
        assert abs(a - b) < 1e-9


def test_run_awk_counts_drops(tmp_path):
    from ns2gen.awkrun import EXAMPLE, awk_command, run_awk
    if awk_command() is None:
        return  # no awk on this machine
    tr = tmp_path / "x.tr"
    tr.write_text("+ 1 0 1 cbr 500 ------- 2 0.1 1.1 0 7\nd 1 0 1 cbr 500 ------- 2 0.1 1.1 0 7\n"
                  "d 2 0 1 ping 64 ------- 2 0.1 1.1 0 8\n")
    assert run_awk(EXAMPLE, str(tr)).strip() == "Number of packets dropped : 2"
    assert "exit code" in run_awk("{", str(tr))   # syntax errors come back as text


def test_scene_keeps_awk_code(tmp_path):
    from ns2gen.model import Scene
    sc = Scene()
    sc.settings.awk = 'END { print "hi" }'
    p = tmp_path / "s.json"
    sc.save(str(p))
    assert Scene.load(str(p)).settings.awk == 'END { print "hi" }'
    assert Scene.from_dict({}).settings.awk == ""
