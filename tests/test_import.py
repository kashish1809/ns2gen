"""TCL import: paste a script, get a scene."""
import glob
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ns2gen.model import Scene
from ns2gen.tclgen import generate, validate
from ns2gen.tclimport import import_tcl

HERE = os.path.dirname(__file__)

# NSG2-style script with hand-added Ping agents, like coursework programs
PING_PROGRAM = r'''
set val(stop)   10.0                         ;# time of simulation end
set ns [new Simulator]
set tracefile [open pgm2.tr w]
$ns trace-all $tracefile
set namfile [open pgm2.nam w]
$ns namtrace-all $namfile
set n0 [$ns node]
set n1 [$ns node]
set n2 [$ns node]
$ns duplex-link $n0 $n1 100.0Mb 10ms DropTail
$ns queue-limit $n0 $n1 5
$ns duplex-link $n1 $n2 5.0Mb 10ms DropTail
$ns duplex-link-op $n0 $n1 orient right
$ns duplex-link-op $n1 $n2 orient right-down
$ns color 1 red
Agent/Ping instproc recv {from rtt} {
$self instvar node_
puts "node [$node_ id] recived ping answer from \
#$from with round-trip-time $rtt ms"
}
set p0 [new Agent/Ping]
$ns attach-agent $n0 $p0
$p0 set packetSize_ 50000
$p0 set fid_ 1
set p2 [new Agent/Ping]
$ns attach-agent $n2 $p2
$ns connect $p0 $p2
$ns at 0.1 "$p0 send"
$ns at 0.9 "$p0 send"
$ns at 0.2 "$p2 send"
proc finish {} {
    global ns tracefile namfile
    exec nam pgm2.nam &
    puts [exec awk -f pgm2.awk pgm2.tr]
    exit 0
}
$ns at $val(stop) "finish"
$ns run
'''


def test_ping_program():
    r = import_tcl(PING_PROGRAM)
    sc = r.scene
    assert validate(sc) == []
    assert (len(sc.nodes), len(sc.links), sc.settings.stop_time) == (3, 2, 10.0)
    assert (sc.settings.trace_file, sc.settings.nam_file, sc.settings.run_nam) == ("pgm2.tr", "pgm2.nam", True)
    assert sc.links[0].bandwidth == "100.0Mb" and sc.links[0].queue_limit == 5
    a0, a2 = sc.agents
    assert (a0.type, a0.node, a0.peer, a0.packet_size) == ("Ping", 0, a2.id, 50000)
    assert [(p.agent, p.times) for p in sc.apps] == [(a0.id, [0.1, 0.9]), (a2.id, [0.2])]
    assert r.skipped == ["(in proc finish) puts [exec awk -f pgm2.awk pgm2.tr]"]
    n0, n1, n2 = sc.nodes  # laid out from the orient hints: right, then right-down
    assert n1.x > n0.x and n1.y == n0.y and n2.x > n1.x and n2.y < n1.y


def test_round_trip_of_every_golden_script():
    for path in sorted(glob.glob(os.path.join(HERE, "golden", "*.tcl"))):
        orig = Scene.load(path[:-4] + ".json")
        first = import_tcl(open(path).read())
        sc = first.scene
        assert first.skipped == [], (path, first.skipped)
        assert validate(sc) == [], (path, validate(sc))
        assert (len(sc.nodes), len(sc.links), len(sc.movements), sc.settings.stop_time) == \
               (len(orig.nodes), len(orig.links), len(orig.movements), orig.settings.stop_time), path
        again = generate(sc)
        assert generate(import_tcl(again).scene) == again, path  # a second trip changes nothing


def test_cbq_queue_size_and_wireless_settings():
    cbq = import_tcl(open(os.path.join(HERE, "golden", "wired_agents.tcl")).read()).scene
    assert [(l.queue, l.queue_limit) for l in cbq.links if l.queue == "CBQ"] == [("CBQ", 20)]
    radio = import_tcl(open(os.path.join(HERE, "golden", "wireless_radio.tcl")).read()).scene
    s = radio.settings
    assert s.mode == "wireless" and s.radio["Pt_"] == "0.031622777" and s.mac_trace and not s.router_trace
    assert [(n.x, n.y) for n in radio.nodes] == [(10, 10), (25, 20), (40, 20)]


def test_nsg2_cbr_rate_and_unknown_lines():
    r = import_tcl("""set ns [new Simulator]
set n0 [$ns node]
set n1 [$ns node]
$ns duplex-link $n0 $n1 1.0Mb 10ms DropTail
set udp0 [new Agent/UDP]
$ns attach-agent $n0 $udp0
set null1 [new Agent/Null]
$ns attach-agent $n1 $null1
$ns connect $udp0 $null1
set cbr0 [new Application/Traffic/CBR]
$cbr0 attach-agent $udp0
$cbr0 set packetSize_ 1000
$cbr0 set rate_ 1.0Mb
$cbr0 set random_ false
$ns at 1.0 "$cbr0 start"
$ns at 2.0 "$cbr0 stop"
$ns rtproto DV
$ns at 3.0 "finish"
""")
    p = r.scene.apps[0]
    assert (p.type, p.rate, p.random, p.start, p.stop) == ("CBR", "1.0m", False, 1.0, 2.0)
    assert r.scene.settings.stop_time == 3.0 and validate(r.scene) == []
    assert r.skipped == ["$ns rtproto DV"]  # not understood: listed, not lost silently


# Program 03 shape: a LAN whose options sit on the next line, cwnd plotting, flow colours
LAN_PROGRAM = r'''
set val(stop)   10.0;
set ns [new Simulator]
set tracefile [open pg3.tr w]
$ns trace-all $tracefile
set namfile [open pg3.nam w]
$ns namtrace-all $namfile
LanRouter set debug_ 0
 set winfile0 [open WinFileReno w]
 $ns color 1 Red
set n0 [$ns node]
set n1 [$ns node]
set n2 [$ns node]
set n3 [$ns node]
$ns duplex-link $n0 $n1 100.0Mb 10ms DropTail
$ns duplex-link-op $n0 $n1 color "blue"
$ns duplex-link-op $n0 $n1 orient right
set lan [$ns newLan "$n1 $n2 $n3" 1Mb 40ms LLQueue/DropTail
           Mac/802_3 channel]
proc PlotWindow {tcpSource file} {
global ns
set time 0.1
set now [$ns now]
set cwnd [$tcpSource set cwnd_]
puts $file "$now $cwnd"
$ns at [expr $now+$time] "PlotWindow $tcpSource $file"
}
set tcp0 [new Agent/TCP/Reno]
$ns attach-agent $n0 $tcp0
$tcp0 set fid_ 1
set sink1 [new Agent/TCPSink]
$ns attach-agent $n3 $sink1
$ns connect $tcp0 $sink1
set ftp0 [new Application/FTP]
$ftp0 attach-agent $tcp0
$ns at 0.1 "$ftp0 start"
$ns at 0.1 "PlotWindow $tcp0 $winfile0"
$ns at 100.0 "$ftp0 stop"
proc finish {} {
    global ns tracefile namfile
    close $tracefile
    exec nam pg3.nam &
    exec xgraph WinFileReno &
    exit 0
}
$ns at $val(stop) "$ns nam-end-wireless $val(stop)"
$ns at $val(stop) "finish"
$ns at $val(stop) "puts \"done\" ; $ns halt"
$ns run
'''


def test_lan_program():
    r = import_tcl(LAN_PROGRAM)
    sc = r.scene
    assert r.skipped == []
    assert sc.settings.stop_time == 10 and sc.settings.run_nam and sc.settings.run_xgraph
    (lan,) = sc.lans
    # the options after the delay are not -option pairs, so ns2 runs the LAN with plain Mac
    assert (lan.nodes, lan.bandwidth, lan.delay, lan.mac) == ([1, 2, 3], "1Mb", "40ms", "Mac")
    assert any("ns2 ignores" in n for n in r.notes) and any("own line" in n for n in r.notes)
    assert sc.links[0].color == "blue"
    tcp = sc.agents[0]
    assert (tcp.color, tcp.cwnd_file) == ("Red", "WinFileReno")
    assert sc.apps[0].stop == 10 and any("after the simulation ends" in n for n in r.notes)
    assert validate(sc) == []
    tcl = generate(sc)
    assert '$ns newLan "$n1 $n2 $n3" 1Mb 40ms -llType LL -ifqType Queue/DropTail -macType Mac' in tcl
    assert '$ns at 0.1 "plotCwnd $agent0 $cw0"' in tcl and "exec xgraph WinFileReno &" in tcl
    again = import_tcl(tcl)
    assert again.skipped == [] and again.notes == [] and generate(again.scene) == tcl
    # members without links hang below the bus; the bus sits between them
    ys = {n.id: n.y for n in sc.nodes}
    assert ys[2] < ys[1] and min(ys[1], ys[2]) <= lan.y <= max(ys[1], ys[2])


def test_semicolons_split_commands():
    r = import_tcl('set val(stop) 3; set ns [new Simulator]\nset n0 [$ns node] ;# a\nset n1 [$ns node]\n'
                   '$ns duplex-link $n0 $n1 1Mb 10ms DropTail; $ns duplex-link-op $n0 $n1 orient up\n')
    assert r.skipped == [] and r.scene.settings.stop_time == 3
    assert r.scene.nodes[0].label == "a" and len(r.scene.links) == 1


def test_pasted_script_is_kept_word_for_word(tmp_path):
    from ns2gen.cli import main
    from ns2gen.tclgen import script
    sc = import_tcl(LAN_PROGRAM).scene
    assert sc.source_tcl == LAN_PROGRAM and script(sc) == LAN_PROGRAM
    p = tmp_path / "s.json"
    sc.save(str(p))
    out = tmp_path / "out.tcl"
    assert main([str(p), "--export", str(out)]) == 0
    assert out.read_text() == LAN_PROGRAM
    # wired positions and AWK code are not in the TCL: the script stays
    key = sc.tcl_key()
    sc.nodes[0].x += 50
    sc.lans[0].y -= 20
    sc.settings.awk = "END { print 1 }"
    assert sc.tcl_key() == key
    # anything the TCL depends on changes the key, and then ns2gen writes its own TCL
    sc.links[0].bandwidth = "5Mb"
    assert sc.tcl_key() != key
    sc.source_tcl = ""
    assert script(sc) == generate(sc)
    assert Scene.from_dict({}).source_tcl == ""
