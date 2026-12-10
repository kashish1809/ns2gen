//! Scene model + JSON conversion. Same file format as the Python version.

use crate::json::{self, Value};

pub const QUEUE_TYPES: &[&str] = &["DropTail", "RED", "FQ", "SFQ", "DRR", "CBQ"];
pub const TCP_VARIANTS: &[&str] = &["TCP", "TCP/Reno", "TCP/Newreno", "TCP/Vegas", "TCP/Sack1"];
pub const UDP_APPS: &[&str] = &["CBR", "Exponential", "Pareto"];
pub const TCP_APPS: &[&str] = &["FTP", "CBR", "Exponential", "Pareto"];
pub const SINK_TYPES: &[&str] = &["TCPSink", "TCPSink/Sack1"];

pub fn is_tcp(agent_type: &str) -> bool {
    TCP_VARIANTS.contains(&agent_type)
}

pub fn known_agent(agent_type: &str) -> bool {
    is_tcp(agent_type) || SINK_TYPES.contains(&agent_type) || ["UDP", "Null", "Ping"].contains(&agent_type)
}

/// Applications an agent type can carry.
pub fn agent_apps(agent_type: &str) -> &'static [&'static str] {
    match agent_type {
        "UDP" => UDP_APPS,
        "Ping" => &["Ping"],
        t if is_tcp(t) => TCP_APPS,
        _ => &[],
    }
}

/// Agent types an agent type can connect to.
pub fn agent_peers(agent_type: &str) -> &'static [&'static str] {
    match agent_type {
        "UDP" => &["Null"],
        "Ping" => &["Ping"],
        t if is_tcp(t) => SINK_TYPES,
        _ => &[],
    }
}
pub const ROUTING: &[&str] = &["AODV", "DSDV", "DSR", "TORA"];
pub const MAC_TYPES: &[&str] = &["Mac/802_11", "Mac/Simple"];
pub const PROP_MODELS: &[&str] = &["Propagation/TwoRayGround", "Propagation/FreeSpace", "Propagation/Shadowing"];
pub const IFQ_TYPES: &[&str] = &["Queue/DropTail/PriQueue", "Queue/DropTail", "CMUPriQueue"];
pub const ANTENNAS: &[&str] = &["Antenna/OmniAntenna"];
pub const PHY_TYPES: &[&str] = &["Phy/WirelessPhy"];
pub const CHANNELS: &[&str] = &["Channel/WirelessChannel"];
pub const LL_TYPES: &[&str] = &["LL"];
/// Mac is what ns2 uses when newLan gets no -macType.
pub const LAN_MACS: &[&str] = &["Mac/802_3", "Mac"];
pub const LAN_QUEUES: &[&str] = &["Queue/DropTail", "Queue/RED"];
/// Seconds between cwnd samples written to a cwnd file.
pub const CWND_STEP: f64 = 0.1;
/// Optional radio parameters: (ns2 name, TCL class, comment). Written in this order, only when set.
pub const RADIO_PARAMS: &[(&str, &str, &str)] = &[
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
];
pub const RADIO_RATES: &[&str] = &["bandwidth_", "dataRate_", "basicRate_"];

const FORMAT_VERSION: f64 = 1.0;

#[derive(Debug, Clone, PartialEq)]
pub struct Node {
    pub id: i64,
    pub x: f64,
    pub y: f64,
    pub label: String,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Link {
    pub a: i64,
    pub b: i64,
    pub bandwidth: String,
    pub delay: String,
    pub queue: String,
    pub duplex: bool,
    pub queue_limit: Option<i64>,
    /// nam colour of the link, e.g. blue
    pub color: String,
}

impl Link {
    pub fn new(a: i64, b: i64) -> Self {
        Link { a, b, bandwidth: "1Mb".into(), delay: "10ms".into(), queue: "DropTail".into(),
               duplex: true, queue_limit: None, color: String::new() }
    }
}

#[derive(Debug, Clone, PartialEq)]
pub struct Flow {
    pub src: i64,
    pub dst: i64,
    pub proto: String,
    pub tcp_variant: String,
    pub app: String,
    pub start: f64,
    pub stop: f64,
    pub packet_size: i64,
    pub rate: String,
    pub window: Option<i64>,
    // TCP agent options; None = ns2 default, not written to the script
    pub tcp_packet_size: Option<i64>,
    pub max_cwnd: Option<i64>,
    pub window_init: Option<i64>,
    pub tcp_tick: Option<f64>,
    pub max_burst: Option<i64>,
    /// CBR: interval_ replaces rate_ when set. Ping: seconds between pings (None = one ping).
    pub interval: Option<f64>,
    pub random: bool,
    pub burst_time: f64,
    pub idle_time: f64,
    pub shape: f64,
}

impl Flow {
    pub fn new(src: i64, dst: i64) -> Self {
        Flow { src, dst, proto: "TCP".into(), tcp_variant: "TCP".into(), app: "FTP".into(),
               start: 1.0, stop: 4.0, packet_size: 1000, rate: "500k".into(), window: None,
               tcp_packet_size: None, max_cwnd: None, window_init: None, tcp_tick: None,
               max_burst: None, interval: None, random: false, burst_time: 0.5, idle_time: 0.5,
               shape: 1.5 }
    }
}

/// A single agent on a node, connected to another agent (peer) by hand.
#[derive(Debug, Clone, PartialEq)]
pub struct Agent {
    pub id: i64,
    pub node: i64,
    pub kind: String,
    pub peer: Option<i64>,
    pub packet_size: Option<i64>,
    pub window: Option<i64>,
    pub max_cwnd: Option<i64>,
    pub window_init: Option<i64>,
    pub tcp_tick: Option<f64>,
    pub max_burst: Option<i64>,
    /// nam colour of its packets (default: from a palette)
    pub color: String,
    /// TCP: write "time cwnd" here every CWND_STEP seconds
    pub cwnd_file: String,
}

/// A traffic source on an Agent.
#[derive(Debug, Clone, PartialEq)]
pub struct App {
    pub agent: i64,
    pub kind: String,
    pub start: f64,
    pub stop: f64,
    pub packet_size: i64,
    pub rate: String,
    pub interval: Option<f64>,
    pub random: bool,
    pub burst_time: f64,
    pub idle_time: f64,
    pub shape: f64,
    /// Ping: send at these times, in this order
    pub times: Vec<f64>,
}

/// A shared LAN segment ($ns newLan): every member node reaches every other.
#[derive(Debug, Clone, PartialEq)]
pub struct Lan {
    pub nodes: Vec<i64>,
    pub bandwidth: String,
    pub delay: String,
    pub mac: String,
    pub queue: String,
    /// where the bus is drawn
    pub x: f64,
    pub y: f64,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Movement {
    pub node: i64,
    pub time: f64,
    pub x: f64,
    pub y: f64,
    pub speed: f64,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Settings {
    pub mode: String,
    pub stop_time: f64,
    pub trace_file: String,
    pub nam_file: String,
    pub run_nam: bool,
    pub width: f64,
    pub height: f64,
    pub routing: String,
    pub mac: String,
    pub prop: String,
    pub ifq: String,
    pub ifq_len: i64,
    pub antenna: String,
    pub phy: String,
    pub channel: String,
    pub ll: String,
    pub agent_trace: bool,
    pub router_trace: bool,
    pub mac_trace: bool,
    pub movement_trace: bool,
    /// RADIO_PARAMS name -> value text, in file order (like a Python dict).
    pub radio: Vec<(String, String)>,
    /// AWK code run on the trace after ns2 (GUI only, kept so files round-trip).
    pub awk: String,
    /// finish opens the cwnd files in xgraph
    pub run_xgraph: bool,
}

impl Settings {
    pub fn radio_value(&self, name: &str) -> Option<&str> {
        self.radio.iter().find(|(k, _)| k == name).map(|(_, v)| v.as_str())
    }
}

impl Default for Settings {
    fn default() -> Self {
        Settings {
            mode: "wired".into(), stop_time: 5.0, trace_file: "out.tr".into(), nam_file: "out.nam".into(),
            run_nam: true, width: 800.0, height: 600.0, routing: "AODV".into(), mac: "Mac/802_11".into(),
            prop: "Propagation/TwoRayGround".into(), ifq: "Queue/DropTail/PriQueue".into(), ifq_len: 50,
            antenna: "Antenna/OmniAntenna".into(), phy: "Phy/WirelessPhy".into(),
            channel: "Channel/WirelessChannel".into(), ll: "LL".into(),
            agent_trace: true, router_trace: true, mac_trace: false, movement_trace: true,
            radio: Vec::new(),
            awk: String::new(),
            run_xgraph: false,
        }
    }
}

#[derive(Debug, Clone, Default, PartialEq)]
pub struct Scene {
    pub settings: Settings,
    pub nodes: Vec<Node>,
    pub links: Vec<Link>,
    pub flows: Vec<Flow>,
    pub movements: Vec<Movement>,
    pub agents: Vec<Agent>,
    pub apps: Vec<App>,
    pub lans: Vec<Lan>,
    /// The script this scene was pasted from; while set it is the scene's TCL, word for word.
    pub source_tcl: String,
}

impl Scene {
    pub fn node_by_id(&self, id: i64) -> Option<&Node> {
        self.nodes.iter().find(|n| n.id == id)
    }

    pub fn next_node_id(&self) -> i64 {
        self.nodes.iter().map(|n| n.id).max().map_or(0, |m| m + 1)
    }

    pub fn add_node(&mut self, x: f64, y: f64) -> i64 {
        let id = self.next_node_id();
        self.nodes.push(Node { id, x, y, label: String::new() });
        id
    }

    /// Remove a node and everything that references it.
    pub fn remove_node(&mut self, id: i64) {
        self.nodes.retain(|n| n.id != id);
        self.links.retain(|l| l.a != id && l.b != id);
        self.flows.retain(|f| f.src != id && f.dst != id);
        self.movements.retain(|m| m.node != id);
        for lan in &mut self.lans {
            lan.nodes.retain(|&n| n != id);
        }
        let gone: Vec<i64> = self.agents.iter().filter(|a| a.node == id).map(|a| a.id).collect();
        for aid in gone {
            self.remove_agent(aid);
        }
    }

    pub fn agent_by_id(&self, id: i64) -> Option<&Agent> {
        self.agents.iter().find(|a| a.id == id)
    }

    pub fn remove_agent(&mut self, id: i64) {
        self.agents.retain(|a| a.id != id);
        self.apps.retain(|p| p.agent != id);
        for a in &mut self.agents {
            if a.peer == Some(id) {
                a.peer = None;
            }
        }
    }

    pub fn find_link(&self, a: i64, b: i64) -> Option<usize> {
        self.links.iter().position(|l| (l.a, l.b) == (a, b) || (l.a, l.b) == (b, a))
    }

    pub fn load(path: &str) -> Result<Scene, String> {
        let text = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;
        Scene::from_json_str(&text)
    }

    pub fn save(&self, path: &str) -> Result<(), String> {
        std::fs::write(path, self.to_json_string()).map_err(|e| format!("{path}: {e}"))
    }

    pub fn from_json_str(text: &str) -> Result<Scene, String> {
        Scene::from_json(&json::parse(text)?)
    }

    pub fn to_json_string(&self) -> String {
        json::to_string_pretty(&self.to_json())
    }

    // ------------------------------------------------------------------
    pub fn from_json(v: &Value) -> Result<Scene, String> {
        if !matches!(v, Value::Obj(_)) {
            return Err("scene file must be a JSON object".into());
        }
        let mut sc = Scene::default();
        if let Some(s) = v.get("settings") {
            sc.settings = settings_from(s)?;
        }
        for n in arr(v, "nodes")? {
            sc.nodes.push(Node {
                id: int(n, "id", None)?.ok_or("node without id")?,
                x: num(n, "x", 0.0)?,
                y: num(n, "y", 0.0)?,
                label: string(n, "label", "")?,
            });
        }
        for l in arr(v, "links")? {
            sc.links.push(Link {
                a: int(l, "a", None)?.ok_or("link without a")?,
                b: int(l, "b", None)?.ok_or("link without b")?,
                bandwidth: string(l, "bandwidth", "1Mb")?,
                delay: string(l, "delay", "10ms")?,
                queue: string(l, "queue", "DropTail")?,
                duplex: boolean(l, "duplex", true)?,
                queue_limit: int(l, "queue_limit", None)?,
                color: string(l, "color", "")?,
            });
        }
        for f in arr(v, "flows")? {
            sc.flows.push(Flow {
                src: int(f, "src", None)?.ok_or("flow without src")?,
                dst: int(f, "dst", None)?.ok_or("flow without dst")?,
                proto: string(f, "proto", "TCP")?,
                tcp_variant: string(f, "tcp_variant", "TCP")?,
                app: string(f, "app", "FTP")?,
                start: num(f, "start", 1.0)?,
                stop: num(f, "stop", 4.0)?,
                packet_size: int(f, "packet_size", Some(1000))?.unwrap_or(1000),
                rate: string(f, "rate", "500k")?,
                window: int(f, "window", None)?,
                tcp_packet_size: int(f, "tcp_packet_size", None)?,
                max_cwnd: int(f, "max_cwnd", None)?,
                window_init: int(f, "window_init", None)?,
                tcp_tick: opt_num(f, "tcp_tick")?,
                max_burst: int(f, "max_burst", None)?,
                interval: opt_num(f, "interval")?,
                random: boolean(f, "random", false)?,
                burst_time: num(f, "burst_time", 0.5)?,
                idle_time: num(f, "idle_time", 0.5)?,
                shape: num(f, "shape", 1.5)?,
            });
        }
        for m in arr(v, "movements")? {
            sc.movements.push(Movement {
                node: int(m, "node", None)?.ok_or("movement without node")?,
                time: num(m, "time", 0.0)?,
                x: num(m, "x", 0.0)?,
                y: num(m, "y", 0.0)?,
                speed: num(m, "speed", 5.0)?,
            });
        }
        for a in arr(v, "agents")? {
            sc.agents.push(Agent {
                id: int(a, "id", None)?.ok_or("agent without id")?,
                node: int(a, "node", None)?.ok_or("agent without node")?,
                kind: string(a, "type", "TCP")?,
                peer: int(a, "peer", None)?,
                packet_size: int(a, "packet_size", None)?,
                window: int(a, "window", None)?,
                max_cwnd: int(a, "max_cwnd", None)?,
                window_init: int(a, "window_init", None)?,
                tcp_tick: opt_num(a, "tcp_tick")?,
                max_burst: int(a, "max_burst", None)?,
                color: string(a, "color", "")?,
                cwnd_file: string(a, "cwnd_file", "")?,
            });
        }
        for p in arr(v, "apps")? {
            sc.apps.push(App {
                agent: int(p, "agent", None)?.ok_or("application without agent")?,
                kind: string(p, "type", "FTP")?,
                start: num(p, "start", 1.0)?,
                stop: num(p, "stop", 4.0)?,
                packet_size: int(p, "packet_size", Some(1000))?.unwrap_or(1000),
                rate: string(p, "rate", "500k")?,
                interval: opt_num(p, "interval")?,
                random: boolean(p, "random", false)?,
                burst_time: num(p, "burst_time", 0.5)?,
                idle_time: num(p, "idle_time", 0.5)?,
                shape: num(p, "shape", 1.5)?,
                times: arr(p, "times")?
                    .iter()
                    .map(|t| match t {
                        Value::Num(x) => Ok(*x),
                        _ => Err("'times' must be a list of numbers".to_string()),
                    })
                    .collect::<Result<Vec<f64>, String>>()?,
            });
        }
        sc.source_tcl = string(v, "source_tcl", "")?;
        for x in arr(v, "lans")? {
            sc.lans.push(Lan {
                nodes: arr(x, "nodes")?
                    .iter()
                    .map(|n| match n {
                        Value::Num(id) if id.fract() == 0.0 => Ok(*id as i64),
                        _ => Err("LAN 'nodes' must be a list of node ids".to_string()),
                    })
                    .collect::<Result<Vec<i64>, String>>()?,
                bandwidth: string(x, "bandwidth", "1Mb")?,
                delay: string(x, "delay", "40ms")?,
                mac: string(x, "mac", "Mac/802_3")?,
                queue: string(x, "queue", "Queue/DropTail")?,
                x: num(x, "x", 0.0)?,
                y: num(x, "y", 0.0)?,
            });
        }
        Ok(sc)
    }

    pub fn to_json(&self) -> Value {
        let s = &self.settings;
        let st = |x: &str| Value::Str(x.to_string());
        let n = |x: f64| Value::Num(x);
        let settings = Value::Obj(vec![
            ("mode".into(), st(&s.mode)),
            ("stop_time".into(), n(s.stop_time)),
            ("trace_file".into(), st(&s.trace_file)),
            ("nam_file".into(), st(&s.nam_file)),
            ("run_nam".into(), Value::Bool(s.run_nam)),
            ("width".into(), n(s.width)),
            ("height".into(), n(s.height)),
            ("routing".into(), st(&s.routing)),
            ("mac".into(), st(&s.mac)),
            ("prop".into(), st(&s.prop)),
            ("ifq".into(), st(&s.ifq)),
            ("ifq_len".into(), n(s.ifq_len as f64)),
            ("antenna".into(), st(&s.antenna)),
            ("phy".into(), st(&s.phy)),
            ("channel".into(), st(&s.channel)),
            ("ll".into(), st(&s.ll)),
            ("agent_trace".into(), Value::Bool(s.agent_trace)),
            ("router_trace".into(), Value::Bool(s.router_trace)),
            ("mac_trace".into(), Value::Bool(s.mac_trace)),
            ("movement_trace".into(), Value::Bool(s.movement_trace)),
            ("radio".into(), Value::Obj(s.radio.iter().map(|(k, v)| (k.clone(), st(v))).collect())),
            ("awk".into(), st(&s.awk)),
            ("run_xgraph".into(), Value::Bool(s.run_xgraph)),
        ]);
        let opt = |x: Option<i64>| x.map_or(Value::Null, |v| Value::Num(v as f64));
        let optf = |x: Option<f64>| x.map_or(Value::Null, Value::Num);
        Value::Obj(vec![
            ("format".into(), Value::Num(FORMAT_VERSION)),
            ("settings".into(), settings),
            ("nodes".into(), Value::Arr(self.nodes.iter().map(|x| Value::Obj(vec![
                ("id".into(), n(x.id as f64)), ("x".into(), n(x.x)), ("y".into(), n(x.y)),
                ("label".into(), st(&x.label)),
            ])).collect())),
            ("links".into(), Value::Arr(self.links.iter().map(|x| Value::Obj(vec![
                ("a".into(), n(x.a as f64)), ("b".into(), n(x.b as f64)),
                ("bandwidth".into(), st(&x.bandwidth)), ("delay".into(), st(&x.delay)),
                ("queue".into(), st(&x.queue)), ("duplex".into(), Value::Bool(x.duplex)),
                ("queue_limit".into(), opt(x.queue_limit)), ("color".into(), st(&x.color)),
            ])).collect())),
            ("flows".into(), Value::Arr(self.flows.iter().map(|x| Value::Obj(vec![
                ("src".into(), n(x.src as f64)), ("dst".into(), n(x.dst as f64)),
                ("proto".into(), st(&x.proto)), ("tcp_variant".into(), st(&x.tcp_variant)),
                ("app".into(), st(&x.app)), ("start".into(), n(x.start)), ("stop".into(), n(x.stop)),
                ("packet_size".into(), n(x.packet_size as f64)), ("rate".into(), st(&x.rate)),
                ("window".into(), opt(x.window)),
                ("tcp_packet_size".into(), opt(x.tcp_packet_size)),
                ("max_cwnd".into(), opt(x.max_cwnd)),
                ("window_init".into(), opt(x.window_init)),
                ("tcp_tick".into(), optf(x.tcp_tick)),
                ("max_burst".into(), opt(x.max_burst)),
                ("interval".into(), optf(x.interval)),
                ("random".into(), Value::Bool(x.random)),
                ("burst_time".into(), n(x.burst_time)),
                ("idle_time".into(), n(x.idle_time)),
                ("shape".into(), n(x.shape)),
            ])).collect())),
            ("movements".into(), Value::Arr(self.movements.iter().map(|x| Value::Obj(vec![
                ("node".into(), n(x.node as f64)), ("time".into(), n(x.time)),
                ("x".into(), n(x.x)), ("y".into(), n(x.y)), ("speed".into(), n(x.speed)),
            ])).collect())),
            ("agents".into(), Value::Arr(self.agents.iter().map(|x| Value::Obj(vec![
                ("id".into(), n(x.id as f64)), ("node".into(), n(x.node as f64)),
                ("type".into(), st(&x.kind)), ("peer".into(), opt(x.peer)),
                ("packet_size".into(), opt(x.packet_size)), ("window".into(), opt(x.window)),
                ("max_cwnd".into(), opt(x.max_cwnd)), ("window_init".into(), opt(x.window_init)),
                ("tcp_tick".into(), optf(x.tcp_tick)), ("max_burst".into(), opt(x.max_burst)),
                ("color".into(), st(&x.color)), ("cwnd_file".into(), st(&x.cwnd_file)),
            ])).collect())),
            ("apps".into(), Value::Arr(self.apps.iter().map(|x| Value::Obj(vec![
                ("agent".into(), n(x.agent as f64)), ("type".into(), st(&x.kind)),
                ("start".into(), n(x.start)), ("stop".into(), n(x.stop)),
                ("packet_size".into(), n(x.packet_size as f64)), ("rate".into(), st(&x.rate)),
                ("interval".into(), optf(x.interval)), ("random".into(), Value::Bool(x.random)),
                ("burst_time".into(), n(x.burst_time)), ("idle_time".into(), n(x.idle_time)),
                ("shape".into(), n(x.shape)),
                ("times".into(), Value::Arr(x.times.iter().map(|t| n(*t)).collect())),
            ])).collect())),
            ("lans".into(), Value::Arr(self.lans.iter().map(|x| Value::Obj(vec![
                ("nodes".into(), Value::Arr(x.nodes.iter().map(|id| n(*id as f64)).collect())),
                ("bandwidth".into(), st(&x.bandwidth)), ("delay".into(), st(&x.delay)),
                ("mac".into(), st(&x.mac)), ("queue".into(), st(&x.queue)),
                ("x".into(), n(x.x)), ("y".into(), n(x.y)),
            ])).collect())),
            ("source_tcl".into(), st(&self.source_tcl)),
        ])
    }
}

// ---------------------------------------------------------------- helpers
fn settings_from(v: &Value) -> Result<Settings, String> {
    let d = Settings::default();
    Ok(Settings {
        mode: string(v, "mode", &d.mode)?,
        stop_time: num(v, "stop_time", d.stop_time)?,
        trace_file: string(v, "trace_file", &d.trace_file)?,
        nam_file: string(v, "nam_file", &d.nam_file)?,
        run_nam: boolean(v, "run_nam", d.run_nam)?,
        width: num(v, "width", d.width)?,
        height: num(v, "height", d.height)?,
        routing: string(v, "routing", &d.routing)?,
        mac: string(v, "mac", &d.mac)?,
        prop: string(v, "prop", &d.prop)?,
        ifq: string(v, "ifq", &d.ifq)?,
        ifq_len: int(v, "ifq_len", Some(d.ifq_len))?.unwrap_or(d.ifq_len),
        antenna: string(v, "antenna", &d.antenna)?,
        phy: string(v, "phy", &d.phy)?,
        channel: string(v, "channel", &d.channel)?,
        ll: string(v, "ll", &d.ll)?,
        agent_trace: boolean(v, "agent_trace", d.agent_trace)?,
        router_trace: boolean(v, "router_trace", d.router_trace)?,
        mac_trace: boolean(v, "mac_trace", d.mac_trace)?,
        movement_trace: boolean(v, "movement_trace", d.movement_trace)?,
        radio: radio_from(v)?,
        awk: string(v, "awk", "")?,
        run_xgraph: boolean(v, "run_xgraph", d.run_xgraph)?,
    })
}

fn radio_from(v: &Value) -> Result<Vec<(String, String)>, String> {
    let bad = || "'radio' must map parameter names to text values.".to_string();
    let items = match v.get("radio") {
        None => return Ok(Vec::new()),
        Some(Value::Obj(items)) => items,
        Some(_) => return Err(bad()),
    };
    let mut out: Vec<(String, String)> = Vec::new();
    for (k, val) in items {
        let Value::Str(text) = val else { return Err(bad()) };
        // a repeated key keeps its first position and its last value, like Python's json
        match out.iter_mut().find(|(name, _)| name == k) {
            Some(slot) => slot.1 = text.clone(),
            None => out.push((k.clone(), text.clone())),
        }
    }
    Ok(out)
}

fn arr<'a>(v: &'a Value, key: &str) -> Result<&'a [Value], String> {
    match v.get(key) {
        None | Some(Value::Null) => Ok(&[]),
        Some(Value::Arr(a)) => Ok(a),
        Some(_) => Err(format!("'{key}' must be a list")),
    }
}

fn num(v: &Value, key: &str, default: f64) -> Result<f64, String> {
    match v.get(key) {
        None => Ok(default),
        Some(Value::Num(n)) => Ok(*n),
        Some(_) => Err(format!("'{key}' must be a number")),
    }
}

/// Optional number field. `null`/missing -> `None`.
fn opt_num(v: &Value, key: &str) -> Result<Option<f64>, String> {
    match v.get(key) {
        None | Some(Value::Null) => Ok(None),
        Some(Value::Num(n)) => Ok(Some(*n)),
        Some(_) => Err(format!("'{key}' must be a number")),
    }
}

/// Integer field. `null`/missing -> `default`.
fn int(v: &Value, key: &str, default: Option<i64>) -> Result<Option<i64>, String> {
    match v.get(key) {
        None | Some(Value::Null) => Ok(default),
        Some(Value::Num(n)) if n.fract() == 0.0 && n.abs() < 9e15 => Ok(Some(*n as i64)),
        Some(_) => Err(format!("'{key}' must be a whole number")),
    }
}

fn string(v: &Value, key: &str, default: &str) -> Result<String, String> {
    match v.get(key) {
        None => Ok(default.to_string()),
        Some(Value::Str(s)) => Ok(s.clone()),
        Some(_) => Err(format!("'{key}' must be a string")),
    }
}

fn boolean(v: &Value, key: &str, default: bool) -> Result<bool, String> {
    match v.get(key) {
        None => Ok(default),
        Some(Value::Bool(b)) => Ok(*b),
        Some(_) => Err(format!("'{key}' must be true or false")),
    }
}
