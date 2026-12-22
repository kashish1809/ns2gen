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


def test_lans_round_trip_and_follow_node_removal(tmp_path):
    from ns2gen.model import Agent, Lan, Link, Node, Scene
    sc = Scene(nodes=[Node(0), Node(1), Node(2)], links=[Link(0, 1, color="red")],
               lans=[Lan([0, 1, 2], mac="Mac", x=5, y=6)], agents=[Agent(0, 0, "TCP", cwnd_file="cw", color="Red")])
    p = tmp_path / "s.json"
    sc.save(str(p))
    back = Scene.load(str(p))
    assert back.lans == sc.lans and back.links[0].color == "red"
    assert (back.agents[0].cwnd_file, back.agents[0].color) == ("cw", "Red")
    back.remove_node(1)
    assert back.lans[0].nodes == [0, 2]
    old = Scene.from_dict({"nodes": [{"id": 0}], "links": [], "agents": [{"id": 0, "node": 0}]})
    assert old.lans == [] and old.agents[0].cwnd_file == "" and not old.settings.run_xgraph


def test_bad_lan_nodes_rejected():
    import pytest
    from ns2gen.model import Scene
    for bad in ("3", [1, "2"], [True]):
        with pytest.raises(ValueError):
            Scene.from_dict({"lans": [{"nodes": bad}]})


def test_read_xy(tmp_path):
    from ns2gen.trace import read_xy
    p = tmp_path / "cw"
    p.write_text("0.1 1\n\nTitleText: x\n0.30000000000000004 2.5 extra\n")
    assert read_xy(str(p)) == [(0.1, 1.0), (0.30000000000000004, 2.5)]


def test_lan_carries_traffic_between_members():
    from ns2gen.model import Agent, App, Lan, Link, Node, Scene
    from ns2gen.tclgen import validate
    sc = Scene(nodes=[Node(0), Node(1), Node(2)], links=[Link(0, 1)],
               agents=[Agent(0, 0, "TCP", peer=1), Agent(1, 2, "TCPSink")], apps=[App(0, "FTP", 1, 2)])
    assert validate(sc) == ["Agent 0: no link path to agent 1."]
    sc.lans = [Lan([1, 2])]
    assert validate(sc) == []


def test_help_pages():
    from ns2gen.helptext import pages, parse
    ps = pages([("node", "Add Node")], {"node": "Click on the canvas to add a node."})
    titles = [t for t, _ in ps]
    assert len(titles) == len(set(titles))
    assert "Tools" in titles and "Keyboard and mouse" in titles and "Troubleshooting" in titles
    for title, body in ps:
        assert parse(body)[0][0] == "h1"
    blocks = parse("# T\n- **Run** with `ns x.tcl` now\n\nplain")
    assert blocks[1] == ("bullet", [("bold", "Run"), ("", " with "), ("code", "ns x.tcl"), ("", " now")])
    assert blocks[2] == ("gap", []) and blocks[3] == ("para", [("", "plain")])


def test_icons_are_png_with_soft_edges():
    import struct, zlib
    from ns2gen.icons import SHAPES, coverage, png
    for shape in SHAPES:
        data = png(shape, 20, "#1d4ed8")
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        w, h = struct.unpack(">II", data[16:24])
        assert (w, h) == (20, 20)
        cov = [v for row in coverage(shape, 20) for v in row]
        assert any(v == 1 for v in cov) and any(0 < v < 1 for v in cov) and any(v == 0 for v in cov)
        raw = zlib.decompress(data[data.index(b"IDAT") + 4:data.index(b"IEND") - 8])
        assert len(raw) == 20 * (1 + 20 * 4) and raw[1:4] == bytes([0x1d, 0x4e, 0xd8])


def test_theme_choice_and_desktop_dark(tmp_path):
    from ns2gen import prefs
    assert prefs.theme_choice({}) == "system"
    assert prefs.theme_choice({"dark": True}) == "dark" and prefs.theme_choice({"dark": False}) == "light"
    assert prefs.theme_choice({"theme": "light", "dark": True}) == "light"
    assert prefs.theme_choice({"theme": "purple"}) == "system"
    assert prefs.resolve_dark("dark") is True and prefs.resolve_dark("light") is False
    assert prefs.system_dark({"GTK_THEME": "Adwaita:dark"}) is True
    assert prefs.system_dark({"GTK_THEME": "Adwaita"}) is False
    (tmp_path / "kdeglobals").write_text("[General]\nX=1\n[Colors:Window]\nBackgroundNormal=32,35,38\n")
    assert prefs._kde_dark(str(tmp_path / "kdeglobals")) is True
    (tmp_path / "kdeglobals").write_text("[Colors:Window]\nBackgroundNormal=239,240,241\n")
    assert prefs._kde_dark(str(tmp_path / "kdeglobals")) is False
    assert prefs._kde_dark(str(tmp_path / "missing")) is None


def test_prefs_round_trip(tmp_path):
    import os
    from ns2gen import prefs
    old = os.environ.get("XDG_CONFIG_HOME")
    os.environ["XDG_CONFIG_HOME"] = str(tmp_path)
    try:
        assert prefs.load_prefs() == {}
        prefs.save_prefs({"theme": "dark"})
        assert prefs.load_prefs() == {"theme": "dark"}
        (tmp_path / "ns2gen" / "prefs.json").write_text("not json")
        assert prefs.load_prefs() == {}
    finally:
        if old is None:
            del os.environ["XDG_CONFIG_HOME"]
        else:
            os.environ["XDG_CONFIG_HOME"] = old


def test_box_grid():
    from ns2gen.geometry import BoxGrid
    g = BoxGrid(cell=50)
    g.add((0, 0, 40, 20))
    g.add((200, 200, 260, 230))
    assert g.overlaps((30, 10, 60, 30)) and not g.overlaps((100, 100, 120, 120))
    assert g.overlaps((41, 0, 50, 10)) and not g.overlaps((41, 0, 50, 10), gap=0)
    assert g.covered((0, 0, 40, 20), gap=0) == 800
    assert g.covered((-10, -10, -5, -5), gap=0) == 0
