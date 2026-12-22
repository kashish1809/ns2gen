# Development status

Last updated: 2026-12-08. Version 0.1.1 (pre-release).

## Components

| Part | Status | Notes |
|---|---|---|
| Scene model + JSON (Python) | Done | `ns2gen/model.py` |
| Validation + TCL generator (Python) | Done | Reference implementation |
| CLI export (`--export`) | Done | `python3 -m ns2gen scene.json --export out.tcl` |
| Tkinter GUI | Written, lightly tested | See "Known gaps" |
| Rust core (model, JSON, validation, TCL, CLI) | Done | `rust/`, matches Python byte for byte |
| Rust GUI | Not started | Plan: egui |
| Packaging (install script, ns2/nam container, .desktop, icon) | Tested, see below | `packaging/` |
| CI | Passing on GitHub | `.github/workflows/ci.yml` |

## What has been verified

- Python: tests pass with pytest (generator, validation, geometry, undo, CLI).
- Rust: 10 tests pass, including 23 golden scenes and 34 number-format cases compared
  against Python output.
- New flow panels (TCP options, UDP app switch, Ping) were driven from code on a real
  display: right fields appear, app switch rebuilds the panel, undo restores it.
- Real ns2 2.35 (Ubuntu 22.04 package, run in a container) accepted and ran:
  `wired_basic`, `wired_sparse_ids`, `wireless_basic`, `wireless_all`.
- 2026-12-02, same ns2 2.35 container: `wired_all`, `wired_apps` and `wireless_apps` ran
  with exit 0 and no Tcl errors. From the traces:
  - TCP `packetSize_ 1460` gives 1500-byte packets on the wire.
  - CBR `interval_ 0.005` with no `rate_` gives 1402 packets in 7 s; `random_ 1` spreads
    the gaps from 2.5 ms to 7.5 ms.
  - Ping: wired, 8 of 8 answered (one single, seven at 0.5 s steps); wireless, 4 of 4
    answered over two AODV hops. The `recv` proc prints each round-trip time.
- 2026-12-02, wireless radio settings (same container): all six wired and wireless golden
  scenes ran with exit 0, and ns2 no longer prints "Please use -channel".
  - `wireless_radio` uses the NSG2 802.11b values (about 22.5 m range). Node 1 relays
    every ping between nodes 0 and 2 (31.6 m apart). With ns2's default radio, the same
    layout pings directly. So the radio values take effect.
  - Router trace OFF and MAC trace ON: the trace has MAC lines and no RTR lines.
- Radio dialog, NSG2 values, and preset save/load were driven from code on a real display.
  A preset with wrong types is rejected and leaves the scene unchanged.
- The final `W` line: all four wireless golden scenes ran in ns2 2.35 with exit 0 and their
  nam files end with it.
- Radio range: ns2 defaults give 250.0 m and 550.0 m, ns2's documented values. NSG2 values
  give 22.5 m, consistent with the `wireless_radio` ns2 run (18 m and 15 m hops work,
  31.6 m does not).
- Trace analysis checked against real ns2 2.35 traces: delays match ns2's own Ping RTT
  output (wired 12.26 + 10.26 ms vs 22.5 ms printed; wireless average within 0.02 ms),
  and CBR sent count matches the interval (1402). A 108k-line trace takes about 0.5 s.
- Real ns2 found one bug: simplex links were treated as two-way by the validator.
  Fixed. Directed reachability is now checked, and TCP also needs a return path for ACKs.

- CI on GitHub (python, rust and ns2 jobs) passed on every push so far, last on
  2026-12-02 for commit 30e11ac. The ns2 job runs the wired and wireless golden scenes
  through ns2 2.35 on Ubuntu 22.04 and fails on Tcl errors.

- 2026-12-02, nam 1.15 (Ubuntu 22.04 container, virtual display): `wired_apps`, `wired_all`,
  `wireless_apps`, `wireless_radio` and `wireless_all` opened. Wired layout, packets and
  flow colours show. `wireless_apps` was played to the end and node 1 moves as scripted.
  - Wireless scripts end the nam file with `W -t <stop> -x <width> -y <height>`. nam plays to
    10 s with it and to 7.5 s without it, and prints no error. ns2's own `nam-end-wireless`
    leaves out the size, which nam rejects with `Missing required flag -x`.
  - nam does not replay earlier movements after a jump in time. Wireless scripts now write each
    moving node's position to the nam file every second and on arrival, so after a jump nodes
    sit where ns2 put them (checked at 20 s and 30 s in `wireless_all`, 2026-12-08).
  - Ubuntu's nam crashes at startup with Tk 8.6.12: it replaces `source` with a version
    that rejects `-encoding`. The test used a copy of the Tk library without that option
    (`TK_LIBRARY`). A file made without ns2gen crashed the same way.

- 2026-12-02, `packaging/install.sh` in clean containers: Ubuntu 22.04, Debian stable, Fedora
  latest, Arch latest. Install, upgrade, export, uninstall and the error messages work. podman
  was replaced by a stub there. The real image build and the `ns` and `nam` launchers were
  tested on CachyOS (Arch based) with podman, with nam on the real screen.

- 2026-12-02, older releases: the same installer test passes on Ubuntu 20.04 (Python 3.8) and
  Debian 11 (Python 3.9; its security packages are gone from deb.debian.org, so only `main`
  was used). With real Docker 26.1.3 inside an Ubuntu 20.04 container, `--with-ns2` built the
  image, `wired_apps` and `wireless_apps` ran, and nam opened on a virtual screen. That run
  found that nam needs a writable HOME under Docker; the launcher now sets it.

- 2026-12-02, measured in ns2 2.35: `maxcwnd_ 20` caps the window at 20 (261 without);
  `windowInit_ 8` sends 8 packets in the first round trip (2 by default); adding `maxburst_ 2`
  cuts that to 2; `tcpTick_` changes the RTT units. Over 4000 s, Exponential averaged 50.7 and
  Pareto 52.5 kbit/s, where 50 is expected.
- The GUI opened every golden scene, its panels and dialogs without errors on Python 3.8 and
  3.9 (virtual screen). The app menu command opens the window there.

- 2026-12-02, `wired_agents` (with a CBQ link) and `wireless_agents` ran in ns2 2.35 with exit 0.
  Pings sent by Ping agents were answered. When two applications share one UDP agent, ns2
  labels packets with the type of the application started last, so per-type counts mix.
- The agent, application and link tools were driven from code on a real display, and the
  result ran in ns2 and opened in nam.

- 2026-12-03, packages from `packaging/build.sh`: the `.deb` on Ubuntu 20.04 and 22.04, Debian 11
  and stable, the `.rpm` on Fedora latest, and the Arch package on Arch latest. In clean
  containers each installs, opens its window (virtual screen), exports a script and removes
  cleanly. `ns2gen-setup-ns2` ran there with a stub podman.

- 2026-12-08, `ns2gen-setup-ns2` with real podman (temporary HOME) built the image and installed
  `ns` and `nam`; a wireless scene ran through them.

- 2026-12-08, release 0.1.1 files downloaded from GitHub: the `.deb` installs, opens, exports
  and removes on Ubuntu 20.04, Debian 11 and Debian stable (Debian 11 only with its `main`
  archive: its security mirror lists files it no longer serves). The release code ran on the
  author's CachyOS laptop: Run with ns2, trace analysis, nam on the real screen.
- That run found `examples/wireless-adhoc.json` broken since the first commit: node 0 was
  282.8 m from node 1 (range 250 m), so every packet was lost. Moved; now 449 of 500 arrive.

- 2026-12-10, a coursework program (wired, two Ping agents sending at listed times) rebuilt in
  ns2gen: same ping RTTs, same drop count and a line-for-line identical trace as the original
  hand-written script. This needed Ping `packetSize_`, pings from the answering agent, and a
  send-times list on Ping applications.
- AWK tab: AWK code saved in the scene runs on the trace after Run with ns2, or on request.
  With gawk it runs in `--sandbox` mode. Code that comes in an opened file is shown but not run
  until the user edits it or presses Run. The coursework drop counter gave 4, as the original.

- TCL import (File > Paste TCL code / Import TCL file): every golden script imports with nothing
  skipped, keeps its nodes, links, movements and stop time, and a second round trip changes
  nothing. Imported-then-regenerated scripts gave the same ns2 traces as the originals for the
  coursework program and `wireless_apps`; `wired_apps` and `wired_agents` matched apart from flow
  and packet numbers. Wired layouts come from the orient hints. Lines it does not handle (custom
  procs, awk calls, routing options) are listed for the user.
- Canvas: wired scenes fit the nodes to the window, link labels run along the links (hidden
  when too short), agents sit in free directions. Full screen (F11) and hide panel (Ctrl+B).
- 2026-12-10, coursework Program 03 (two TCP Reno senders into a 3-node LAN, cwnd sampled
  every 0.1 s for xgraph): pasted into ns2gen and run, it gives a byte-identical trace
  (27382 lines, 2476 `d` lines) and identical cwnd files; the nam file differs only by the
  `W -t 10.0` line that `nam-end-wireless` adds. Needed: LANs, link colours, agent colours,
  cwnd files, `run_xgraph`. The script's LAN options sit on a second line inside `[...]`,
  so ns2 ignores them and uses plain `Mac`; the importer says so and does the same.
  Only 81 of the 2476 drops are queue drops; the rest are LAN members discarding frames
  addressed to another member.
- `wired_lan` golden scene (two LANs, one `Mac/802_3` with RED, coloured links, three cwnd
  files) runs in ns2 2.35 with no errors. A plain RED LAN queue crashes ns2 (SIGFPE, no link
  bandwidth); with the `DelayLink` ns2gen adds it runs and drops early (50 drops against 91
  for DropTail in the same test).
- `Mac/802_3` prints "frame is too big" above 1518-byte frames (TCP over 1464, UDP over 1504
  bytes) and still delivers them: a warning, not a failure.
- Pasted scripts are kept (`Scene.source_tcl`): Python and Rust `--export` of the Program 03
  scene give the PDF script byte for byte, and Run with ns2 on it gives the same trace and
  cwnd files. Changing anything the TCL depends on (`Scene.tcl_key`) switches to generated
  TCL; moving wired nodes does not; undo brings the script back. Run comments out
  `exec xgraph` in the copy it runs, since the container has no xgraph.
- New look: grouped tool sidebar, flat ttk styles, light and dark theme (View > Dark mode, kept
  in `~/.config/ns2gen/prefs.json`), themed canvas, graph window and dialogs. Help window (F1)
  with 10 searchable pages and an About window (version, Python, Tk, where `ns` is). Checked
  from code on a real display in both themes, wired and wireless scenes, with no callback
  errors. Layout at other screen sizes and with other system fonts was not checked.
- Select and Pan are icon buttons (arrow, hand) with tooltips; the icons are drawn in code
  (`icons.py`, anti-aliased PNG) so they follow the theme.
- Open menus closed only on a click or Esc: on Wayland (XWayland) a dropdown stayed on screen
  after switching to another app. While a menu is open ns2gen now checks every 0.3 s that it
  still has the focus and closes the menu if not. Reproduced and checked from code under KDE
  Wayland (menu open, another window takes the focus, menu gone, grab released, menus still
  open and close normally afterwards). Not checked on X11 or GNOME.
- 2026-12-22, UI fixes from a stress test (random clicks, drags, undo/redo, deletes, typing in
  Properties, theme and mode switches: 2500 actions over 5 scenes, no errors) and from looking
  at the screen:
  - Undo and redo re-fitted the view and dropped the selection; they now keep both.
  - Dragging ran the whole TCL generation for every mouse move; now only the drawing follows
    the mouse and the TCL and Properties update when the mouse rests or is released. Redraws
    from mouse, resize, zoom and play events are merged (`request_redraw`).
  - The Properties panel cut off long panels (a TCP agent, a wireless node with movements); it
    scrolls now. Switching to the AWK tab no longer moves the divider.
  - Agent boxes overlapped each other, flow labels sat on link labels, "Sink/S1" did not fit
    its box. Link labels now sit on the link, flow labels and agents pick free spots.
  - Theme: Light, Dark or Same as the desktop (KDE colour file, GNOME `color-scheme`,
    `GTK_THEME`), with a moon / sun button and Ctrl+Shift+D. Checked on KDE Plasma (Wayland)
    only.
  - Redraw: 5-8 ms for the golden scenes, 18 ms for a 60-node, 40-agent test scene.
- GUI checked from code on a real display: Add LAN tool, LAN properties, bus drag, undo, Run
  with ns2 and the cwnd graph window (same curves as the PDF's xgraph output).

## What has NOT been verified

- The GUI has only been driven from code and seen in screenshots, not used by hand.
- `install.sh --with-ns2` end to end (real podman) on Ubuntu, Debian and Fedora desktops; openSUSE.
- In `nam`, wireless packets were not checked closely; wired packets and colours were seen.

## Feature coverage (generated TCL)

Done:
- Wired: nodes, duplex and simplex links, queue type and limit, NAM layout hints
  (`orient`), NAM flow colours.
- Agents and applications: TCP (Tahoe, Reno, Newreno, Vegas, Sack1) with FTP; UDP with CBR,
  Exponential or Pareto; Ping (one ping, or one every N seconds).
- Separate agents and applications, as in NSG2: agents (TCP variants, sinks, UDP, Null, Ping) on
  nodes, connected by hand, with any number of applications each. Flows still work.
- CBQ links get one class that takes every flow; ns2 fails on a CBQ link without classes.
- TCP options: `packetSize_`, `maxcwnd_`, `windowInit_`, `tcpTick_`, `maxburst_` (written
  only when set). CBR options: `interval_` (replaces `rate_`), `random_`.
- Wireless: `node-config` (AODV, DSDV, DSR, TORA; 802.11 or simple MAC; three propagation
  models), flat grid topography, node positions, `setdest` movements,
  nam end time at the stop time.
- Wireless radio: optional `Gt_`, `Gr_`, `L_`, `freq_`, `bandwidth_`, `Pt_`, `CPThresh_`,
  `CSThresh_`, `RXThresh_`, `dataRate_`, `basicRate_` (written only when set; one click
  fills NSG2's 802.11b values). Agent, router, MAC and movement trace switches.
  Wireless presets save and load as JSON. The channel is passed with `-channel`.
- Live validation with precise messages.

GUI helpers (Python only):
- Add nodes as a horizontal or vertical chain, a grid, or at random (Edit menu and toolbar).
  In wireless mode the default spacing is 80% of the radio range, so a chain stays connected.
- Wireless canvas shows each node's transmission range and lines between nodes in range
  (View menu toggles). The range is computed from the propagation model and radio values
  the way ns2 decides reception (`ns2gen/radio.py`): 250 m / 550 m carrier sense with ns2
  defaults, 22.5 m with NSG2's 802.11b values. Not shown for Shadowing (random).
- Zoom (mouse wheel around the cursor, Ctrl+= / Ctrl+- / Ctrl+0 to fit) and panning (Hand
  tool or middle-button drag). View menu switches for grid, link bandwidth/delay, flow
  labels, movement paths and node coordinates. View state is not saved in the scene.
- Wireless movement preview: a time slider and Play button under the canvas move nodes
  along their `setdest` paths (straight line, constant speed, stop on arrival, a later
  move takes over), and the range overlay follows them. Nodes cannot be dragged while
  the slider is above 0. The motion math is unit-tested and matches one
  position ns2 wrote to a nam file (483.996, 363.005).

Trace analysis (`ns2gen/trace.py`, Python only, not in the Rust port):
- Packet counts by event, layer, type and node (like NSG2's packet counter).
- Per flow: sent, received, dropped, loss %, throughput, average one-way delay.
  Wired flows are keyed by type and source/destination address; wireless flows use
  agent-level (AGT) lines, so agent trace must be on.
- `ns2gen --analyze out.tr`, Simulation > Analyze trace file, and appended to the
  output of Run with ns2.

Not done:
- Applications: Telnet.
- LANs in wireless scenes, multicast, wired-cum-wireless (base stations), mixed topologies.
- The TCL importer and the cwnd plot window are Python only (the Rust port generates LANs
  and cwnd files).
- Error models, link failures (`rtmodel`), custom routing protocol choice for wired
  (`rtproto`), per-link queue parameters (RED thresholds).
- Energy model, node colour/shape.
- Reading the newer `-t` wireless trace format (`use-newtrace`).

## Known gaps and risks

- Wireless scenes can produce very large trace files (a 33 s, 4-node DSDV run gave about
  480k lines). Turning off router or MAC trace helps.
- Radio values are passed to ns2 as typed (after a number/unit check), not reformatted.
- The `propagation` and `antenna` choices are single-entry lists for some options, which
  makes those dropdowns look pointless until more values are added.
- Node ids are re-indexed from 0 in the TCL output, sorted by id. Labels appear as comments.
- GUI Settings dialog rescales node positions when topology size changes.
- Wireless mode has no link tool by design. Switching mode keeps old links in the file but
  ignores them.

## Roadmap

1. **Verify what exists**
   - Open the GUI on a real display, fix visible bugs, add screenshots to the README.
   - Try `packaging/install.sh --with-ns2` on real Ubuntu, Debian and Fedora desktops.
2. **More ns2 features** (each needs a golden scene, a Rust port, and an ns2 run)
   - Telnet application
   - Link failures, error models
   - RED parameters, rtproto choice
3. **Rust GUI** (egui), reusing the Rust core. Keep the Python GUI until parity.
4. **Packaging**: AppImage, AUR, build packages in CI.
5. **Nice to have**: NAM preview,
   example gallery, translated UI.

## Decisions

- **Python first, Rust port second.** Python is faster to change. Golden files keep the
  Rust version honest.
- **No dependencies.** Easy install on any distro, offline builds, small attack surface.
- **ns2, not ns-3.** The target audience uses ns2 coursework scripts.
- **Scene file is JSON.** Same format in Python and Rust. Unknown keys are ignored and
  missing keys use defaults, so old files keep loading.

## How to update this file

Change the date and the status table when you finish something. Move items between
"verified" and "NOT verified" only after you actually ran the check.
