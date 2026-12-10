//! Validation and TCL generation. Mirrors ns2gen/tclgen.py exactly
//! (same error texts, same order, same output bytes).

use std::collections::{HashMap, HashSet, VecDeque};

use crate::model::*;

const NAM_COLORS: &[&str] = &["Blue", "Red", "Green", "Orange", "Purple", "Brown", "Magenta", "Cyan"];
const ORIENTS: &[&str] = &["right", "right-up", "up", "left-up", "left", "left-down", "down", "right-down"];

// ---------------------------------------------------------------- numbers
/// Format like Python's `f"{v:g}"`.
pub fn g(v: f64) -> String {
    if v.is_nan() {
        return "nan".into();
    }
    if v.is_infinite() {
        return if v > 0.0 { "inf".into() } else { "-inf".into() };
    }
    if v == 0.0 {
        return if v.is_sign_negative() { "-0".into() } else { "0".into() };
    }
    let sci = format!("{:.5e}", v);
    let (mant, exp) = sci.split_once('e').expect("exp format");
    let exp: i32 = exp.parse().expect("exp int");
    if exp < -4 || exp >= 6 {
        let sign = if exp < 0 { '-' } else { '+' };
        format!("{}e{}{:02}", strip_zeros(mant), sign, exp.abs())
    } else {
        let decimals = (5 - exp).max(0) as usize;
        strip_zeros(&format!("{:.*}", decimals, v))
    }
}

fn strip_zeros(s: &str) -> String {
    if s.contains('.') {
        s.trim_end_matches('0').trim_end_matches('.').to_string()
    } else {
        s.to_string()
    }
}

// ------------------------------------------------- tiny "regex" matchers
fn digits(s: &str) -> Option<&str> {
    let n = s.bytes().take_while(|b| b.is_ascii_digit()).count();
    if n == 0 { None } else { Some(&s[n..]) }
}

/// Consume `\d+(\.\d+)?` and return the rest.
fn num_prefix(s: &str) -> Option<&str> {
    let rest = digits(s)?;
    if let Some(r) = rest.strip_prefix('.') {
        if let Some(r2) = digits(r) {
            return Some(r2);
        }
    }
    Some(rest)
}

fn num_with_suffix(s: &str, allowed: &[&str]) -> bool {
    num_prefix(s).map_or(false, |rest| allowed.contains(&rest))
}

fn bandwidth_ok(s: &str) -> bool {
    num_with_suffix(s, &["b", "Kb", "Mb", "Gb"])
}

fn delay_ok(s: &str) -> bool {
    num_with_suffix(s, &["s", "ms", "us"])
}

fn rate_ok(s: &str) -> bool {
    num_with_suffix(s, &["", "k", "K", "m", "M", "g", "G"])
}

/// `\d+(\.\d+)?([eE][-+]?\d+)?` and greater than zero.
fn positive_num_ok(s: &str) -> bool {
    let Some(rest) = num_prefix(s) else { return false };
    let exp_ok = match rest.strip_prefix(['e', 'E']) {
        None => rest.is_empty(),
        Some(e) => digits(e.strip_prefix(['+', '-']).unwrap_or(e)) == Some(""),
    };
    exp_ok && s.parse::<f64>().is_ok_and(|v| v > 0.0)
}

fn filename_ok(s: &str) -> bool {
    !s.is_empty() && s.chars().all(|c| c.is_alphanumeric() || matches!(c, '_' | '.' | '/' | '-'))
}

/// `[A-Za-z]+`: a Tk colour name nam understands.
fn color_ok(s: &str) -> bool {
    !s.is_empty() && s.bytes().all(|c| c.is_ascii_alphabetic())
}

fn one_of(v: &str, allowed: &[&str]) -> bool {
    allowed.contains(&v)
}

// ------------------------------------------------------------- validation
pub fn validate(scene: &Scene) -> Vec<String> {
    let mut errs: Vec<String> = Vec::new();
    let s = &scene.settings;
    let ids: Vec<i64> = scene.nodes.iter().map(|n| n.id).collect();
    let idset: HashSet<i64> = ids.iter().copied().collect();

    if s.mode != "wired" && s.mode != "wireless" {
        errs.push(format!("Unknown mode '{}'.", s.mode));
        return errs;
    }
    if scene.nodes.is_empty() {
        errs.push("Add at least one node.".into());
    }
    if idset.len() != ids.len() {
        errs.push("Duplicate node ids.".into());
    }
    if s.stop_time <= 0.0 {
        errs.push("Stop time must be > 0.".into());
    }
    for (what, name) in [("Trace file", &s.trace_file), ("NAM file", &s.nam_file)] {
        if !filename_ok(name) {
            errs.push(format!("{what} name must use only letters, digits, . _ - /"));
        }
    }
    for n in &scene.nodes {
        // labels become Tcl comments: a line break or a final backslash would leak into the script
        if n.label.contains(['\n', '\r', '\\']) {
            errs.push(format!("Node {}: label must not contain line breaks or backslashes.", n.id));
        }
    }

    if s.mode == "wired" {
        let mut seen: HashSet<(i64, i64)> = HashSet::new();
        for l in &scene.links {
            let tag = format!("Link {}-{}", l.a, l.b);
            if !idset.contains(&l.a) || !idset.contains(&l.b) {
                errs.push(format!("{tag}: unknown node."));
                continue;
            }
            if l.a == l.b {
                errs.push(format!("{tag}: link to itself."));
            }
            let key = (l.a.min(l.b), l.a.max(l.b));
            if !seen.insert(key) {
                errs.push(format!("{tag}: duplicate link."));
            }
            if !bandwidth_ok(&l.bandwidth) {
                errs.push(format!("{tag}: bandwidth '{}' invalid (e.g. 1Mb, 500Kb).", l.bandwidth));
            }
            if !delay_ok(&l.delay) {
                errs.push(format!("{tag}: delay '{}' invalid (e.g. 10ms).", l.delay));
            }
            if !one_of(&l.queue, QUEUE_TYPES) {
                errs.push(format!("{tag}: unknown queue '{}'.", l.queue));
            }
            if let Some(q) = l.queue_limit {
                if q < 1 {
                    errs.push(format!("{tag}: queue limit must be >= 1."));
                }
            }
            if !l.color.is_empty() && !color_ok(&l.color) {
                errs.push(format!("{tag}: color '{}' must be a color name like blue.", l.color));
            }
        }
        for (i, lan) in scene.lans.iter().enumerate() {
            let tag = format!("LAN {}", i + 1);
            for n in &lan.nodes {
                if !idset.contains(n) {
                    errs.push(format!("{tag}: unknown node {n}."));
                }
            }
            let mut twice: Vec<i64> = lan.nodes.iter().copied()
                .filter(|n| lan.nodes.iter().filter(|m| *m == n).count() > 1).collect();
            twice.sort();
            twice.dedup();
            for n in twice {
                errs.push(format!("{tag}: node {n} is listed twice."));
            }
            if lan.nodes.iter().collect::<HashSet<_>>().len() < 2 {
                errs.push(format!("{tag}: needs at least 2 nodes."));
            }
            if !bandwidth_ok(&lan.bandwidth) {
                errs.push(format!("{tag}: bandwidth '{}' invalid (e.g. 1Mb, 500Kb).", lan.bandwidth));
            }
            if !delay_ok(&lan.delay) {
                errs.push(format!("{tag}: delay '{}' invalid (e.g. 10ms).", lan.delay));
            }
            if !one_of(&lan.mac, LAN_MACS) {
                errs.push(format!("{tag}: unknown MAC '{}'.", lan.mac));
            }
            if !one_of(&lan.queue, LAN_QUEUES) {
                errs.push(format!("{tag}: unknown queue '{}'.", lan.queue));
            }
        }
    } else {
        for n in &scene.nodes {
            if !(0.0 <= n.x && n.x <= s.width && 0.0 <= n.y && n.y <= s.height) {
                errs.push(format!("Node {}: position outside topology {}x{}.", n.id, g(s.width), g(s.height)));
            }
        }
        let opts: [(&String, &[&str]); 8] = [
            (&s.routing, ROUTING), (&s.mac, MAC_TYPES), (&s.prop, PROP_MODELS), (&s.ifq, IFQ_TYPES),
            (&s.antenna, ANTENNAS), (&s.phy, PHY_TYPES), (&s.channel, CHANNELS), (&s.ll, LL_TYPES),
        ];
        for (opt, allowed) in opts {
            if !one_of(opt, allowed) {
                errs.push(format!("Unsupported option '{opt}'."));
            }
        }
        if s.ifq_len < 1 {
            errs.push("Interface queue length must be >= 1.".into());
        }
        for (name, val) in &s.radio {
            if !RADIO_PARAMS.iter().any(|(n, _, _)| n == name) {
                errs.push(format!("Unknown radio parameter '{name}'."));
            } else if one_of(name, RADIO_RATES) {
                if !bandwidth_ok(val) {
                    errs.push(format!("Radio parameter {name}: '{val}' invalid (e.g. 11Mb)."));
                }
            } else if !positive_num_ok(val) {
                errs.push(format!("Radio parameter {name}: '{val}' must be a positive number."));
            }
        }
        if s.width <= 0.0 || s.height <= 0.0 {
            errs.push("Topology size must be > 0.".into());
        }
        for m in &scene.movements {
            let tag = format!("Movement of node {} at {}s", m.node, g(m.time));
            if !idset.contains(&m.node) {
                errs.push(format!("{tag}: unknown node."));
            }
            if !(0.0 <= m.time && m.time <= s.stop_time) {
                errs.push(format!("{tag}: time outside simulation."));
            }
            if m.speed <= 0.0 {
                errs.push(format!("{tag}: speed must be > 0."));
            }
            if !(0.0 <= m.x && m.x <= s.width && 0.0 <= m.y && m.y <= s.height) {
                errs.push(format!("{tag}: target outside topology."));
            }
        }
    }

    for f in &scene.flows {
        let tag = format!("Flow {}->{}", f.src, f.dst);
        if !idset.contains(&f.src) || !idset.contains(&f.dst) {
            errs.push(format!("{tag}: unknown node."));
            continue;
        }
        if f.src == f.dst {
            errs.push(format!("{tag}: source and destination are the same."));
        }
        if !one_of(&f.proto, &["TCP", "UDP", "Ping"]) {
            errs.push(format!("{tag}: protocol must be TCP, UDP or Ping."));
        }
        if f.proto == "TCP" {
            if !one_of(&f.tcp_variant, TCP_VARIANTS) {
                errs.push(format!("{tag}: unknown TCP variant '{}'.", f.tcp_variant));
            }
            if f.app != "FTP" {
                errs.push(format!("{tag}: TCP flows carry FTP."));
            }
            for (val, name) in [(f.window, "window"), (f.max_cwnd, "max cwnd"),
                                (f.window_init, "initial window"), (f.max_burst, "max burst")] {
                if val.is_some_and(|v| v < 1) {
                    errs.push(format!("{tag}: {name} must be >= 1."));
                }
            }
            if f.tcp_packet_size.is_some_and(|p| !(1..=65535).contains(&p)) {
                errs.push(format!("{tag}: TCP packet size must be 1..65535."));
            }
            if f.tcp_tick.is_some_and(|t| t <= 0.0) {
                errs.push(format!("{tag}: TCP tick must be > 0."));
            }
        } else if f.proto == "UDP" {
            if !one_of(&f.app, UDP_APPS) {
                errs.push(format!("{tag}: UDP flows carry CBR, Exponential or Pareto."));
            }
            if !rate_ok(&f.rate) {
                errs.push(format!("{tag}: rate '{}' invalid (e.g. 500k, 1m).", f.rate));
            }
            if !(1..=65535).contains(&f.packet_size) {
                errs.push(format!("{tag}: packet size must be 1..65535."));
            }
            if f.app == "CBR" && f.interval.is_some_and(|v| v <= 0.0) {
                errs.push(format!("{tag}: interval must be > 0."));
            }
            if (f.app == "Exponential" || f.app == "Pareto") && (f.burst_time <= 0.0 || f.idle_time <= 0.0) {
                errs.push(format!("{tag}: burst and idle times must be > 0."));
            }
            if f.app == "Pareto" && f.shape <= 1.0 {
                errs.push(format!("{tag}: Pareto shape must be > 1."));
            }
        } else if f.proto == "Ping" {
            if f.app != "Ping" {
                errs.push(format!("{tag}: Ping flows use the Ping app."));
            }
            if f.interval.is_some_and(|v| v <= 0.0) {
                errs.push(format!("{tag}: interval must be > 0."));
            }
        }
        if f.start < 0.0 || f.stop <= f.start {
            errs.push(format!("{tag}: need 0 <= start < stop."));
        }
        if f.stop > s.stop_time {
            errs.push(format!("{tag}: stops after simulation end ({}s).", g(s.stop_time)));
        }
    }

    validate_agents(scene, &idset, &mut errs);

    if s.mode == "wired" && errs.is_empty() {
        // directed graph: a simplex link only carries traffic a -> b
        let mut adj: HashMap<i64, Vec<i64>> = HashMap::new();
        for l in &scene.links {
            adj.entry(l.a).or_default().push(l.b);
            if l.duplex {
                adj.entry(l.b).or_default().push(l.a);
            }
        }
        for lan in &scene.lans {
            for &n in &lan.nodes {
                adj.entry(n).or_default().extend(lan.nodes.iter().filter(|&&m| m != n));
            }
        }
        for f in &scene.flows {
            if !reachable(&adj, f.src, f.dst) {
                errs.push(format!("Flow {}->{}: no link path between the nodes.", f.src, f.dst));
            } else if f.proto == "TCP" && !reachable(&adj, f.dst, f.src) {
                errs.push(format!(
                    "Flow {}->{}: TCP needs a return path for ACKs (a one-way link blocks it).",
                    f.src, f.dst
                ));
            } else if f.proto == "Ping" && !reachable(&adj, f.dst, f.src) {
                errs.push(format!(
                    "Flow {}->{}: Ping needs a return path for replies (a one-way link blocks it).",
                    f.src, f.dst
                ));
            }
        }
        for a in &scene.agents {
            let Some(b) = a.peer.and_then(|p| scene.agent_by_id(p)) else { continue };
            if !reachable(&adj, a.node, b.node) {
                errs.push(format!("Agent {}: no link path to agent {}.", a.id, b.id));
            } else if a.kind != "UDP" && !reachable(&adj, b.node, a.node) {
                errs.push(format!(
                    "Agent {}: needs a return path from agent {} (a one-way link blocks it).",
                    a.id, b.id
                ));
            }
        }
    }
    errs
}

fn validate_agents(scene: &Scene, idset: &HashSet<i64>, errs: &mut Vec<String>) {
    let stop_time = scene.settings.stop_time;
    let ids: HashSet<i64> = scene.agents.iter().map(|a| a.id).collect();
    if ids.len() != scene.agents.len() {
        errs.push("Duplicate agent ids.".into());
    }
    let mut files: Vec<&str> = vec![&scene.settings.trace_file, &scene.settings.nam_file];
    for a in &scene.agents {
        let tag = format!("Agent {}", a.id);
        if a.id < 0 {
            errs.push(format!("{tag}: id must be >= 0."));
        }
        if !idset.contains(&a.node) {
            errs.push(format!("{tag}: unknown node."));
        }
        if !known_agent(&a.kind) {
            errs.push(format!("{tag}: unknown agent type '{}'.", a.kind));
        }
        for (val, name) in [(a.window, "window"), (a.max_cwnd, "max cwnd"),
                            (a.window_init, "initial window"), (a.max_burst, "max burst")] {
            if val.is_some_and(|v| v < 1) {
                errs.push(format!("{tag}: {name} must be >= 1."));
            }
        }
        if a.packet_size.is_some_and(|p| !(1..=65535).contains(&p)) {
            errs.push(format!("{tag}: packet size must be 1..65535."));
        }
        if a.tcp_tick.is_some_and(|t| t <= 0.0) {
            errs.push(format!("{tag}: TCP tick must be > 0."));
        }
        if !a.color.is_empty() && !color_ok(&a.color) {
            errs.push(format!("{tag}: color '{}' must be a color name like red.", a.color));
        }
        if !a.cwnd_file.is_empty() {
            if !is_tcp(&a.kind) {
                errs.push(format!("{tag}: only TCP agents have a cwnd to record."));
            }
            if !filename_ok(&a.cwnd_file) {
                errs.push(format!("{tag}: cwnd file name must use only letters, digits, . _ - /"));
            } else if files.contains(&a.cwnd_file.as_str()) {
                errs.push(format!("{tag}: cwnd file '{}' is already used.", a.cwnd_file));
            }
            files.push(&a.cwnd_file);
        }
        let Some(peer) = a.peer else { continue };
        let Some(b) = scene.agent_by_id(peer) else {
            errs.push(format!("{tag}: connected to unknown agent {peer}."));
            continue;
        };
        if !one_of(&b.kind, agent_peers(&a.kind)) {
            errs.push(format!("{tag}: {} cannot connect to {}.", a.kind, b.kind));
        }
        if a.node == b.node {
            errs.push(format!("{tag}: connected to an agent on the same node."));
        }
        if b.peer.is_some() {
            errs.push(format!("{tag}: agent {} already connects to another agent.", b.id));
        }
        if scene.agents.iter().filter(|x| x.peer == Some(b.id)).count() > 1 {
            errs.push(format!("{tag}: agent {} is used by more than one agent.", b.id));
        }
    }
    for (i, p) in scene.apps.iter().enumerate() {
        let tag = format!("Application {} ({})", i + 1, p.kind);
        let Some(a) = scene.agent_by_id(p.agent) else {
            errs.push(format!("{tag}: unknown agent."));
            continue;
        };
        if !one_of(&p.kind, agent_apps(&a.kind)) {
            errs.push(format!("{tag}: cannot run on a {} agent.", a.kind));
        }
        // $ns connect links both ends, so a Ping agent that is connected to can send too
        let answering = a.kind == "Ping" && scene.agents.iter().any(|b| b.peer == Some(a.id));
        if a.peer.is_none() && !answering {
            errs.push(format!("{tag}: connect agent {} to another agent first.", a.id));
        }
        if one_of(&p.kind, UDP_APPS) {
            if !rate_ok(&p.rate) {
                errs.push(format!("{tag}: rate '{}' invalid (e.g. 500k, 1m).", p.rate));
            }
            if !(1..=65535).contains(&p.packet_size) {
                errs.push(format!("{tag}: packet size must be 1..65535."));
            }
        }
        if !p.times.is_empty() && p.kind != "Ping" {
            errs.push(format!("{tag}: send times only work for Ping."));
        }
        for t in &p.times {
            if !(0.0 <= *t && *t <= stop_time) {
                errs.push(format!("{tag}: send time {}s is outside the simulation.", g(*t)));
            }
        }
        if (p.kind == "CBR" || p.kind == "Ping") && p.interval.is_some_and(|v| v <= 0.0) {
            errs.push(format!("{tag}: interval must be > 0."));
        }
        if (p.kind == "Exponential" || p.kind == "Pareto") && (p.burst_time <= 0.0 || p.idle_time <= 0.0) {
            errs.push(format!("{tag}: burst and idle times must be > 0."));
        }
        if p.kind == "Pareto" && p.shape <= 1.0 {
            errs.push(format!("{tag}: Pareto shape must be > 1."));
        }
        if p.start < 0.0 || p.stop <= p.start {
            errs.push(format!("{tag}: need 0 <= start < stop."));
        }
        if p.stop > stop_time {
            errs.push(format!("{tag}: stops after simulation end ({}s).", g(stop_time)));
        }
    }
}

fn reachable(adj: &HashMap<i64, Vec<i64>>, src: i64, dst: i64) -> bool {
    let mut seen: HashSet<i64> = HashSet::from([src]);
    let mut q = VecDeque::from([src]);
    while let Some(u) = q.pop_front() {
        if u == dst {
            return true;
        }
        if let Some(next) = adj.get(&u) {
            for &v in next {
                if seen.insert(v) {
                    q.push_back(v);
                }
            }
        }
    }
    false
}

// ------------------------------------------------------------- generation
/// Err holds the validation errors joined by newlines.
pub fn generate(scene: &Scene) -> Result<String, String> {
    let errs = validate(scene);
    if !errs.is_empty() {
        return Err(errs.join("\n"));
    }
    Ok(if scene.settings.mode == "wireless" { wireless(scene) } else { wired(scene) })
}

fn orient(a: &Node, b: &Node) -> Option<&'static str> {
    let (dx, dy) = (b.x - a.x, b.y - a.y);
    if dx == 0.0 && dy == 0.0 {
        return None;
    }
    let ang = dy.atan2(dx).to_degrees(); // world y is up, like nam
    let idx = ((ang / 45.0).round_ties_even() as i64).rem_euclid(8) as usize;
    Some(ORIENTS[idx])
}

fn sink_class(variant: &str) -> &'static str {
    if variant == "TCP/Sack1" { "Agent/TCPSink/Sack1" } else { "Agent/TCPSink" }
}

const PING_RECV: &[&str] = &[
    "Agent/Ping instproc recv {from rtt} {",
    "    $self instvar node_",
    "    puts \"node [$node_ id] received ping answer from $from with round-trip-time $rtt ms.\"",
    "}",
    "",
];

fn udp_app_vars(app: &str) -> (&'static str, &'static str) {
    match app {
        "Exponential" => ("exp", "Application/Traffic/Exponential"),
        "Pareto" => ("par", "Application/Traffic/Pareto"),
        _ => ("cbr", "Application/Traffic/CBR"),
    }
}

fn flow_block(scene: &Scene, node_ref: &dyn Fn(i64) -> String, l: &mut Vec<String>, nam_colors: bool) {
    let (mut ntcp, mut nudp, mut nping) = (0usize, 0usize, 0usize);
    if scene.flows.iter().any(|f| f.proto == "Ping") || scene.agents.iter().any(|a| a.kind == "Ping") {
        push_all(l, PING_RECV);
    }
    for (i, f) in scene.flows.iter().enumerate() {
        let (ag, sk, ap, app_cls);
        if f.proto == "Ping" {
            let k = nping;
            nping += 1;
            ag = format!("ping{k}");
            sk = format!("pingd{k}");
            ap = String::new();
            app_cls = "";
            l.push(format!("# Flow {}: Ping  node {} -> node {}", i + 1, f.src, f.dst));
            l.push(format!("set {ag} [new Agent/Ping]"));
            l.push(format!("set {sk} [new Agent/Ping]"));
        } else if f.proto == "TCP" {
            let k = ntcp;
            ntcp += 1;
            ag = format!("tcp{k}");
            sk = format!("sink{k}");
            ap = format!("ftp{k}");
            l.push(format!("# Flow {}: TCP/FTP  node {} -> node {}", i + 1, f.src, f.dst));
            l.push(format!("set {ag} [new Agent/{}]", f.tcp_variant));
            l.push(format!("set {sk} [new {}]", sink_class(&f.tcp_variant)));
            if let Some(w) = f.window {
                if w != 0 {
                    l.push(format!("${ag} set window_ {w}"));
                }
            }
            for (attr, val) in [("packetSize_", f.tcp_packet_size), ("maxcwnd_", f.max_cwnd),
                                ("windowInit_", f.window_init), ("maxburst_", f.max_burst)] {
                if let Some(v) = val {
                    l.push(format!("${ag} set {attr} {v}"));
                }
            }
            if let Some(t) = f.tcp_tick {
                l.push(format!("${ag} set tcpTick_ {}", g(t)));
            }
            app_cls = "Application/FTP";
        } else {
            let k = nudp;
            nudp += 1;
            let (prefix, cls) = udp_app_vars(&f.app);
            ag = format!("udp{k}");
            sk = format!("null{k}");
            ap = format!("{prefix}{k}");
            app_cls = cls;
            l.push(format!("# Flow {}: UDP/{}  node {} -> node {}", i + 1, f.app, f.src, f.dst));
            l.push(format!("set {ag} [new Agent/UDP]"));
            l.push(format!("set {sk} [new Agent/Null]"));
        }
        if nam_colors {
            l.push(format!("${ag} set class_ {}", i + 1));
        }
        l.push(format!("$ns attach-agent {} ${ag}", node_ref(f.src)));
        l.push(format!("$ns attach-agent {} ${sk}", node_ref(f.dst)));
        l.push(format!("$ns connect ${ag} ${sk}"));
        if f.proto == "Ping" {
            ping_lines(&ag, f.start, f.stop, f.interval, &[], l);
            l.push(String::new());
            continue;
        }
        l.push(format!("set {ap} [new {app_cls}]"));
        if f.proto == "UDP" {
            // a Flow carries the same traffic settings as an App
            let p = App {
                agent: 0, kind: f.app.clone(), start: f.start, stop: f.stop, packet_size: f.packet_size,
                rate: f.rate.clone(), interval: f.interval, random: f.random, burst_time: f.burst_time,
                idle_time: f.idle_time, shape: f.shape, times: Vec::new(),
            };
            traffic_lines(&ap, &p, l);
        }
        l.push(format!("${ap} attach-agent ${ag}"));
        l.push(format!("$ns at {} \"${ap} start\"", g(f.start)));
        l.push(format!("$ns at {} \"${ap} stop\"", g(f.stop)));
        l.push(String::new());
    }
    agent_block(scene, node_ref, l, nam_colors);
}

fn ping_lines(ag: &str, start: f64, stop: f64, interval: Option<f64>, times: &[f64], l: &mut Vec<String>) {
    for t in times {
        l.push(format!("$ns at {} \"${ag} send\"", g(*t)));
    }
    if !times.is_empty() {
        return;
    }
    match interval {
        None => l.push(format!("$ns at {} \"${ag} send\"", g(start))),
        Some(iv) => {
            l.push(format!(
                "for {{set t {}}} {{$t < {}}} {{set t [expr {{$t + {}}}]}} {{",
                g(start), g(stop), g(iv)
            ));
            l.push(format!("    $ns at $t \"${ag} send\""));
            l.push("}".into());
        }
    }
}

/// Settings of a CBR, Exponential or Pareto source.
fn traffic_lines(ap: &str, p: &App, l: &mut Vec<String>) {
    l.push(format!("${ap} set packetSize_ {}", p.packet_size));
    if p.kind == "CBR" {
        match p.interval {
            Some(iv) => l.push(format!("${ap} set interval_ {}", g(iv))),
            None => l.push(format!("${ap} set rate_ {}", p.rate)),
        }
        if p.random {
            l.push(format!("${ap} set random_ 1"));
        }
    } else {
        l.push(format!("${ap} set burst_time_ {}", g(p.burst_time)));
        l.push(format!("${ap} set idle_time_ {}", g(p.idle_time)));
        l.push(format!("${ap} set rate_ {}", p.rate));
        if p.kind == "Pareto" {
            l.push(format!("${ap} set shape_ {}", g(p.shape)));
        }
    }
}

/// Agents that get a nam colour class of their own, numbered after the flows.
fn colored(scene: &Scene) -> Vec<&Agent> {
    scene.agents.iter().filter(|a| is_tcp(&a.kind) || a.kind == "UDP" || a.kind == "Ping").collect()
}

fn color_lines(scene: &Scene, l: &mut Vec<String>) {
    let nf = scene.flows.len();
    let mut names: Vec<String> = (0..nf).map(|i| NAM_COLORS[i % NAM_COLORS.len()].to_string()).collect();
    for (k, a) in colored(scene).iter().enumerate() {
        names.push(if a.color.is_empty() { NAM_COLORS[(nf + k) % NAM_COLORS.len()].to_string() } else { a.color.clone() });
    }
    for (i, c) in names.iter().enumerate() {
        l.push(format!("$ns color {} {c}", i + 1));
    }
    if !names.is_empty() {
        l.push(String::new());
    }
}

fn cwnd_agents(scene: &Scene) -> Vec<&Agent> {
    scene.agents.iter().filter(|a| !a.cwnd_file.is_empty()).collect()
}

/// The finish procedure; files are the trace channel variables to close.
fn finish_lines(scene: &Scene, files: &[&str], l: &mut Vec<String>) {
    let s = &scene.settings;
    let mut vars: Vec<String> = files.iter().map(|f| f.to_string()).collect();
    vars.extend(cwnd_agents(scene).iter().map(|a| format!("cw{}", a.id)));
    l.push("proc finish {} {".into());
    l.push(format!("    global ns {}", vars.join(" ")));
    l.push("    $ns flush-trace".into());
    for v in &vars {
        l.push(format!("    close ${v}"));
    }
    if s.run_nam {
        l.push(format!("    exec nam {} &", s.nam_file));
    }
    let cws = cwnd_agents(scene);
    if s.run_xgraph && !cws.is_empty() {
        let names: Vec<&str> = cws.iter().map(|a| a.cwnd_file.as_str()).collect();
        l.push(format!("    exec xgraph {} &", names.join(" ")));
    }
    push_all(l, &["    exit 0", "}", ""]);
}

fn cwnd_open(scene: &Scene, l: &mut Vec<String>) {
    for a in cwnd_agents(scene) {
        l.push(format!("set cw{} [open {} w]", a.id, a.cwnd_file));
    }
}

/// Sample cwnd_ of each recorded agent from its first application start.
fn cwnd_lines(scene: &Scene, l: &mut Vec<String>) {
    let agents = cwnd_agents(scene);
    if agents.is_empty() {
        return;
    }
    l.push(format!("# cwnd every {} s as \"time cwnd\" lines (xgraph reads them)", g(CWND_STEP)));
    push_all(l, &["proc plotCwnd {agent file} {", "    global ns", "    set now [$ns now]",
                  "    puts $file \"$now [$agent set cwnd_]\""]);
    l.push(format!("    $ns at [expr $now + {}] \"plotCwnd $agent $file\"", g(CWND_STEP)));
    l.push("}".into());
    for a in agents {
        let start = scene.apps.iter().filter(|p| p.agent == a.id).map(|p| p.start).fold(None, |m: Option<f64>, s| {
            Some(m.map_or(s, |m| m.min(s)))
        });
        l.push(format!("$ns at {} \"plotCwnd $agent{} $cw{}\"", g(start.unwrap_or(0.0)), a.id, a.id));
    }
    l.push(String::new());
}

fn agent_block(scene: &Scene, node_ref: &dyn Fn(i64) -> String, l: &mut Vec<String>, nam_colors: bool) {
    let classes: HashMap<i64, usize> =
        colored(scene).iter().enumerate().map(|(k, a)| (a.id, scene.flows.len() + k + 1)).collect();
    for a in &scene.agents {
        let ag = format!("agent{}", a.id);
        l.push(format!("# Agent {}: {} on node {}", a.id, a.kind, a.node));
        l.push(format!("set {ag} [new Agent/{}]", a.kind));
        let tcp = is_tcp(&a.kind);
        let mut opts = Vec::new();
        if tcp || a.kind == "UDP" || a.kind == "Ping" {
            opts.push(("packetSize_", a.packet_size));
        }
        if tcp {
            opts.extend([("window_", a.window), ("maxcwnd_", a.max_cwnd), ("windowInit_", a.window_init),
                         ("maxburst_", a.max_burst)]);
        }
        for (attr, val) in opts {
            if let Some(v) = val {
                l.push(format!("${ag} set {attr} {v}"));
            }
        }
        if let (true, Some(t)) = (tcp, a.tcp_tick) {
            l.push(format!("${ag} set tcpTick_ {}", g(t)));
        }
        if let (true, Some(c)) = (nam_colors, classes.get(&a.id)) {
            l.push(format!("${ag} set class_ {c}"));
        }
        l.push(format!("$ns attach-agent {} ${ag}", node_ref(a.node)));
        l.push(String::new());
    }
    let mut connected = false;
    for a in &scene.agents {
        if let Some(peer) = a.peer {
            l.push(format!("$ns connect $agent{} $agent{peer}", a.id));
            connected = true;
        }
    }
    if connected {
        l.push(String::new());
    }
    for (i, p) in scene.apps.iter().enumerate() {
        let (ap, ag) = (format!("app{i}"), format!("agent{}", p.agent));
        l.push(format!("# Application {}: {} on agent {}", i + 1, p.kind, p.agent));
        if p.kind == "Ping" {
            ping_lines(&ag, p.start, p.stop, p.interval, &p.times, l);
        } else if p.kind == "FTP" {
            l.push(format!("set {ap} [new Application/FTP]"));
        } else {
            l.push(format!("set {ap} [new {}]", udp_app_vars(&p.kind).1));
            traffic_lines(&ap, p, l);
        }
        if p.kind != "Ping" {
            l.push(format!("${ap} attach-agent ${ag}"));
            l.push(format!("$ns at {} \"${ap} start\"", g(p.start)));
            l.push(format!("$ns at {} \"${ap} stop\"", g(p.stop)));
        }
        l.push(String::new());
    }
    cwnd_lines(scene, l);
}

/// ns2 fails on a CBQ link without classes: give it one class that takes every flow.
fn cbq_lines(a: &str, b: &str, limit: Option<i64>, flow_ids: usize, l: &mut Vec<String>) {
    l.push(format!("set cbql [$ns link {a} {b}]"));
    push_all(l, &["set cbqt [new CBQClass]", "$cbqt setparams none 0 0.98 auto 8 2 0",
                  "set cbqc [new CBQClass]", "$cbqc setparams $cbqt true 0.98 auto 1 1 0",
                  "set cbqq [new Queue/DropTail]"]);
    l.push(format!("$cbqq set limit_ {}", limit.unwrap_or(50)));
    push_all(l, &["$cbqc install-queue $cbqq", "$cbql insert $cbqt", "$cbql insert $cbqc"]);
    l.push(format!("$cbql bind $cbqc 0 {flow_ids}"));
}

fn sorted_nodes(scene: &Scene) -> (Vec<&Node>, HashMap<i64, usize>) {
    let mut nodes: Vec<&Node> = scene.nodes.iter().collect();
    nodes.sort_by_key(|n| n.id);
    let idx = nodes.iter().enumerate().map(|(i, n)| (n.id, i)).collect();
    (nodes, idx)
}

fn push_all(l: &mut Vec<String>, lines: &[&str]) {
    l.extend(lines.iter().map(|s| s.to_string()));
}

fn wired(scene: &Scene) -> String {
    let s = &scene.settings;
    let (nodes, idx) = sorted_nodes(scene);
    let r = |nid: i64| format!("$n{}", idx[&nid]);
    let mut l: Vec<String> = Vec::new();
    push_all(&mut l, &["# Generated by ns2gen (wired scenario)", "", "set ns [new Simulator]", ""]);

    let n_colors = scene.flows.len() + colored(scene).len();
    color_lines(scene, &mut l);
    l.push(format!("set tf [open {} w]", s.trace_file));
    l.push("$ns trace-all $tf".into());
    l.push(format!("set nf [open {} w]", s.nam_file));
    l.push("$ns namtrace-all $nf".into());
    cwnd_open(scene, &mut l);
    l.push(String::new());
    finish_lines(scene, &["nf", "tf"], &mut l);

    for n in &nodes {
        let note = if n.label.is_empty() { String::new() } else { format!("  ;# {}", n.label) };
        l.push(format!("set n{} [$ns node]{}", idx[&n.id], note));
    }
    l.push(String::new());

    for lk in &scene.links {
        let kind = if lk.duplex { "duplex-link" } else { "simplex-link" };
        l.push(format!("$ns {kind} {} {} {} {} {}", r(lk.a), r(lk.b), lk.bandwidth, lk.delay, lk.queue));
        if let (Some(a), Some(b)) = (scene.node_by_id(lk.a), scene.node_by_id(lk.b)) {
            if let Some(o) = orient(a, b) {
                let op = if lk.duplex { "duplex-link-op" } else { "simplex-link-op" };
                l.push(format!("$ns {op} {} {} orient {o}", r(lk.a), r(lk.b)));
            }
        }
        if !lk.color.is_empty() {
            let op = if lk.duplex { "duplex-link-op" } else { "simplex-link-op" };
            l.push(format!("$ns {op} {} {} color \"{}\"", r(lk.a), r(lk.b), lk.color));
        }
        if lk.queue == "CBQ" {
            cbq_lines(&r(lk.a), &r(lk.b), lk.queue_limit, n_colors, &mut l);
            if lk.duplex {
                cbq_lines(&r(lk.b), &r(lk.a), lk.queue_limit, n_colors, &mut l);
            }
        } else if let Some(q) = lk.queue_limit {
            if q != 0 {
                l.push(format!("$ns queue-limit {} {} {q}", r(lk.a), r(lk.b)));
                if lk.duplex {
                    l.push(format!("$ns queue-limit {} {} {q}", r(lk.b), r(lk.a)));
                }
            }
        }
    }
    if !scene.links.is_empty() {
        l.push(String::new());
    }
    if !scene.lans.is_empty() {
        l.push("LanRouter set debug_ 0  ;# without it ns2 warns about a missing class variable".into());
    }
    for (i, lan) in scene.lans.iter().enumerate() {
        let members: Vec<String> = lan.nodes.iter().map(|&n| r(n)).collect();
        l.push(format!(
            "set lan{i} [$ns newLan \"{}\" {} {} -llType LL -ifqType {} -macType {} -chanType Channel]",
            members.join(" "), lan.bandwidth, lan.delay, lan.queue, lan.mac
        ));
        if lan.queue == "Queue/RED" {
            // RED reads the bandwidth from its link; a LAN queue has none and ns2 dies (SIGFPE)
            l.push("# RED needs a link to read the bandwidth from: give each LAN queue one".into());
            l.push(format!("foreach n [list {}] {{", members.join(" ")));
            l.push("    set dl [new DelayLink]".into());
            l.push(format!("    $dl set bandwidth_ {}", lan.bandwidth));
            l.push(format!("    $dl set delay_ {}", lan.delay));
            l.push(format!("    [[$lan{i} set lanIface_($n)] set ifq_] link $dl"));
            l.push("}".into());
        }
    }
    if !scene.lans.is_empty() {
        l.push(String::new());
    }

    flow_block(scene, &r, &mut l, true);
    l.push(format!("$ns at {} \"finish\"", g(s.stop_time)));
    push_all(&mut l, &["$ns run", ""]);
    l.join("\n")
}

type Anchor = (f64, usize, f64, f64, f64, f64, f64);

/// Each moving node's position every second, and where it stops, as ns2 moves it.
/// Mirrors _nam_positions in tclgen.py (sqrt, not hypot, for identical bits).
fn nam_positions(scene: &Scene, nodes: &[&Node], stop: f64) -> Vec<Anchor> {
    let mut out: Vec<Anchor> = Vec::new();
    for (i, n) in nodes.iter().enumerate() {
        let mut moves: Vec<&Movement> = scene.movements.iter().filter(|m| m.node == n.id).collect();
        moves.sort_by(|a, b| a.time.partial_cmp(&b.time).unwrap_or(std::cmp::Ordering::Equal));
        let (mut x, mut y) = (n.x, n.y);
        for (j, m) in moves.iter().enumerate() {
            let end = moves.get(j + 1).map_or(stop, |next| next.time).min(stop);
            let (dx, dy) = (m.x - x, m.y - y);
            let d = (dx * dx + dy * dy).sqrt();
            if d == 0.0 {
                continue;
            }
            let (u, v, travel) = (m.speed * dx / d, m.speed * dy / d, d / m.speed);
            let mut k = 1.0;
            while k < travel && m.time + k < end {
                out.push((m.time + k, i, x + u * k, y + v * k, u, v, travel - k));
                k += 1.0;
            }
            if m.time + travel < end {
                out.push((m.time + travel, i, m.x, m.y, 0.0, 0.0, 0.0));
            }
            let dt = travel.min(end - m.time);
            x += u * dt;
            y += v * dt;
        }
    }
    out.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal).then(a.1.cmp(&b.1)));
    out
}

fn wireless(scene: &Scene) -> String {
    let s = &scene.settings;
    let (nodes, idx) = sorted_nodes(scene);
    let r = |nid: i64| format!("$node_({})", idx[&nid]);
    let mut l: Vec<String> = Vec::new();
    push_all(&mut l, &["# Generated by ns2gen (wireless scenario)", ""]);
    if !s.radio.is_empty() {
        for (name, cls, note) in RADIO_PARAMS {
            if let Some(v) = s.radio_value(name) {
                l.push(format!("{cls} set {name} {v}  ;# {note}"));
            }
        }
        l.push(String::new());
    }
    let vals: Vec<(&str, String)> = vec![
        ("chan", s.channel.clone()), ("prop", s.prop.clone()), ("netif", s.phy.clone()),
        ("mac", s.mac.clone()), ("ifq", s.ifq.clone()), ("ll", s.ll.clone()),
        ("ant", s.antenna.clone()), ("ifqlen", s.ifq_len.to_string()), ("nn", nodes.len().to_string()),
        ("rp", s.routing.clone()), ("x", g(s.width)), ("y", g(s.height)), ("stop", g(s.stop_time)),
    ];
    for (k, v) in vals {
        l.push(format!("set val({k}) {v}"));
    }
    push_all(&mut l, &["", "set ns [new Simulator]"]);
    l.push(format!("set tracefd [open {} w]", s.trace_file));
    l.push("$ns trace-all $tracefd".into());
    l.push(format!("set namtrace [open {} w]", s.nam_file));
    l.push("$ns namtrace-all-wireless $namtrace $val(x) $val(y)".into());
    cwnd_open(scene, &mut l);
    push_all(&mut l, &[
        "",
        "set topo [new Topography]", "$topo load_flatgrid $val(x) $val(y)",
        "create-god $val(nn)", "set chan [new $val(chan)]", "",
        "$ns node-config -adhocRouting $val(rp) \\", "    -llType $val(ll) \\",
        "    -macType $val(mac) \\", "    -ifqType $val(ifq) \\",
        "    -ifqLen $val(ifqlen) \\", "    -antType $val(ant) \\",
        "    -propType $val(prop) \\", "    -phyType $val(netif) \\",
        "    -channel $chan \\", "    -topoInstance $topo \\",
    ]);
    let on = |b: bool| if b { "ON" } else { "OFF" };
    l.push(format!("    -agentTrace {} \\", on(s.agent_trace)));
    l.push(format!("    -routerTrace {} \\", on(s.router_trace)));
    l.push(format!("    -macTrace {} \\", on(s.mac_trace)));
    l.push(format!("    -movementTrace {}", on(s.movement_trace)));
    l.push(String::new());
    finish_lines(scene, &["tracefd", "namtrace"], &mut l);

    for n in &nodes {
        let i = idx[&n.id];
        let note = if n.label.is_empty() { String::new() } else { format!("  ;# {}", n.label) };
        l.push(format!("set node_({i}) [$ns node]{note}"));
        l.push(format!("$node_({i}) random-motion 0"));
        l.push(format!("$node_({i}) set X_ {}", g(n.x)));
        l.push(format!("$node_({i}) set Y_ {}", g(n.y)));
        l.push(format!("$node_({i}) set Z_ 0.0"));
        l.push(format!("$ns initial_node_pos $node_({i}) 30"));
        l.push(String::new());
    }

    let mut moves: Vec<&Movement> = scene.movements.iter().collect();
    moves.sort_by(|a, b| a.time.partial_cmp(&b.time).unwrap_or(std::cmp::Ordering::Equal)); // stable
    for m in &moves {
        l.push(format!("$ns at {} \"{} setdest {} {} {}\"", g(m.time), r(m.node), g(m.x), g(m.y), g(m.speed)));
    }
    if !moves.is_empty() {
        l.push(String::new());
    }
    let anchors = nam_positions(scene, &nodes, s.stop_time);
    if !anchors.is_empty() {
        l.push("# nam does not replay earlier movements after a jump in time: give it positions".into());
        for (t, i, x, y, u, v, rest) in anchors {
            l.push(format!(
                "$ns at {} \"puts $namtrace {{n -t {} -s {i} -x {} -y {} -U {} -V {} -T {}}}\"",
                g(t), g(t), g(x), g(y), g(u), g(v), g(rest)
            ));
        }
        l.push(String::new());
    }

    flow_block(scene, &r, &mut l, false);
    push_all(&mut l, &[
        "for {set i 0} {$i < $val(nn)} {incr i} {",
        "    $ns at $val(stop) \"$node_($i) reset\"", "}",
        // not nam-end-wireless: its "W -t <stop>" has no size, which nam 1.15 rejects
        "$ns at $val(stop) \"puts $namtrace {W -t $val(stop) -x $val(x) -y $val(y)}\"",
        "$ns at $val(stop) \"finish\"", "puts \"Starting simulation...\"", "$ns run", "",
    ]);
    l.join("\n")
}
