# ns2gen

Desktop scenario generator for the **ns2** network simulator. Draw a topology, set
link and traffic properties, get a ready-to-run TCL script. Inspired by NSG2.

Pure Python, standard library only (Tkinter for the GUI).

## Install

Linux only. Download the package for your system from the
[latest release](https://github.com/kashish1809/ns2gen/releases/latest), then in that folder:

| System | Command |
|---|---|
| Ubuntu 20.04+, Debian 11+ | `sudo apt install ./ns2gen_*_all.deb` |
| Fedora | `sudo dnf install ./ns2gen-*.noarch.rpm` |
| Arch | `sudo pacman -U ns2gen-*-any.pkg.tar.zst` |

To run simulations, install `podman` too and set up ns2 and nam once (about 120 MB):

```bash
ns2gen-setup-ns2
```

Open ns2gen from the app menu, or type `ns2gen`.

### Install from source

Linux only. Needs Python 3.8+ with Tkinter, so Ubuntu 20.04, Debian 11 or newer, and current
Fedora and Arch. `podman` is only for running ns2 and nam:

| Distro | Command |
|---|---|
| Debian/Ubuntu | `sudo apt install python3-tk python3-venv podman` |
| Fedora | `sudo dnf install python3-tkinter podman` |
| Arch | `sudo pacman -S python tk podman` |
| openSUSE | `sudo zypper install python3-tk podman` (not tested) |

Then, from this folder:

```bash
./packaging/install.sh --with-ns2 # ns2gen plus ns2 and nam
./packaging/install.sh            # ns2gen only
./packaging/install.sh --uninstall
```

`--with-ns2` runs ns2 and nam in a small Ubuntu container (about 120 MB), so they work the same on every
distro. It adds `ns` and `nam` commands to `~/.local/bin` (make sure that is in your PATH).
If your release has no podman
(such as Ubuntu 20.04), the installer uses Docker instead. nam needs a screen with X11 or XWayland.

No install needed to just try it: `python3 -m ns2gen`.

## Use

```bash
ns2gen                              # open GUI
ns2gen examples/wired-dumbbell.json # open a scene
ns2gen scene.json --export out.tcl  # no GUI, scene -> TCL
ns2gen --analyze out.tr             # per-flow loss, throughput, delay of an ns2 trace
```

1. **Add Node**: click canvas. **Add Link**: click two nodes. **Add LAN**: click the member
   nodes, then empty space (drag the bus to move it).
2. **TCP Flow (FTP)** / **UDP Flow** / **Ping**: click source, then destination.
   Or build traffic by hand: **Add Agent** (TCP, sinks, UDP, Null, Ping), **Connect Agents**,
   **Add Application**. Link options sit above the canvas; double-click or right-click a link
   and choose **Setup** to change it, including the nodes it joins.
3. Select anything to edit it in the Properties panel. TCL preview updates live.
4. **Simulation > Settings**: wired or wireless, stop time, file names, wireless options
   (routing, MAC, propagation...). Wireless nodes get X/Y and optional movements.
5. **File > Export TCL**, then `ns out.tcl`. Or **Run with ns2** if `ns` is in PATH.
   A TCP agent can record its cwnd to a file (Properties > cwnd file): after a run
   ns2gen plots it, like xgraph. **Simulation > Plot cwnd or xgraph files** plots any
   "x y" files.
6. **File > Paste TCL code**: paste an ns2 script (NSG2, ns2gen or hand-written) and get
   the diagram. Lines it cannot use are listed, and so are options ns2 itself ignores.
   The pasted script is kept word for word: Copy, Export and Run use it until you change the
   diagram (moving wired nodes does not count). Ctrl+Z brings it back; Edit > Use ns2gen's
   TCL switches to generated TCL.

Scenes are saved as `.json` (Ctrl+S). Undo/redo: Ctrl+Z / Ctrl+Y.
**Help > ns2gen Help** (F1) has a page for each part, searchable. The moon / sun button at the
top right (Ctrl+Shift+D) switches between light and dark; **View > Theme** can follow the desktop
(KDE or GNOME), which is the default. The choice is remembered.

## What it generates

- Wired: nodes, duplex/simplex links, queue type and limit, NAM layout hints and link
  colours, LANs (`newLan`), TCP (Tahoe/Reno/Newreno/Vegas/Sack1) + FTP,
  UDP + CBR/Exponential/Pareto, Ping, NAM flow colours, cwnd files for xgraph.
- Wireless: `node-config` with AODV/DSDV/DSR/TORA, 802.11 MAC, node positions,
  `setdest` movements, radio values, trace switches, same flows.
- Live validation: bad bandwidth/delay, duplicate links, flows with no path,
  flows ending after simulation end, nodes outside the topology, etc.

## Layout

```
ns2gen/model.py     scene dataclasses + JSON
ns2gen/tclgen.py    validation + TCL generation (pure, tested)
ns2gen/geometry.py  canvas math
ns2gen/history.py   undo/redo
ns2gen/trace.py     ns2 trace analysis (pure, tested)
ns2gen/radio.py     wireless range from radio settings (pure, tested)
ns2gen/awkrun.py    runs AWK code from the AWK tab on a trace
ns2gen/tclimport.py ns2 TCL script to diagram (File > Paste TCL code)
ns2gen/gui.py       Tkinter app
ns2gen/graphwin.py  cwnd plot window (an xgraph stand-in)
ns2gen/theme.py     light and dark theme for the windows
ns2gen/prefs.py     saved preferences and the desktop's light or dark setting
ns2gen/helpwin.py   Help and About windows (pages in helptext.py)
ns2gen/icons.py     tool icons drawn in code, in the theme's colours
ns2gen/cli.py       entry point
tests/              pytest
```

Run tests: `python3 -m pytest tests`

## Rust core (work in progress)

`rust/` is a dependency-free Rust port of the model, validation and TCL generator, plus a CLI.
Output is byte-identical to the Python version, checked against golden files.

```bash
python3 tests/make_golden.py          # regenerate golden files from Python
cd rust && cargo test                 # Rust must match them
cargo run --release -- ../examples/wired-dumbbell.json --export out.tcl
```

GUI is still Python/Tkinter. Next step is an egui front end on top of this core.

## Not done yet

Telnet, multicast, error models, wired-cum-wireless.

Generated scripts were run with ns2 2.35 (Ubuntu 22.04 package) for basic wired and
wireless scenes. The CI workflow runs all golden scenes through real `ns`.

## Contributing

Run `python3 tests/make_golden.py`, `python3 -m pytest tests` and
`cargo test --manifest-path rust/Cargo.toml` before opening a pull request.
Python is the reference implementation. If you change generator output, regenerate the
golden files and keep the Rust port in sync.

## License

MIT. See `LICENSE`.
