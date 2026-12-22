"""Help pages shown by Help > ns2gen Help. Plain data, no GUI imports.

Markup, one block per line:
  # Heading        ## Subheading        - bullet        blank line = paragraph break
  Inline: **bold** and `code`.
"""
from __future__ import annotations

import re
from typing import Iterable, List, Tuple

PROJECT_URL = "https://github.com/kashish1809/ns2gen"
ISSUES_URL = PROJECT_URL + "/issues"

SHORTCUTS = [
    ("Ctrl+N", "New scene"),
    ("Ctrl+O", "Open a scene (.json)"),
    ("Ctrl+S", "Save"),
    ("Ctrl+E", "Export TCL"),
    ("Ctrl+Shift+V", "Paste TCL code"),
    ("Ctrl+R", "Run with ns2"),
    ("Ctrl+,", "Simulation settings"),
    ("Ctrl+Z / Ctrl+Y", "Undo / redo"),
    ("Delete, Backspace", "Delete the selection (canvas has focus)"),
    ("Esc", "Cancel a half-made link, flow, LAN or connection"),
    ("Ctrl+= / Ctrl+-", "Zoom in / out"),
    ("Ctrl+0", "Fit the topology to the window"),
    ("Mouse wheel", "Zoom at the pointer"),
    ("Middle drag", "Move the view (or use Hand / Pan)"),
    ("F11", "Full screen"),
    ("Ctrl+B", "Show or hide the side panel"),
    ("Ctrl+Shift+D", "Switch between light and dark"),
    ("F1", "This help"),
    ("Ctrl+Q", "Quit"),
]

GETTING_STARTED = """# Getting started
ns2gen draws a network and writes the ns2 TCL script for it. Draw on the canvas, edit in the Properties panel, and watch the script in the **TCL preview** tab.

## A first wired network
- Pick **Add Node** and click the canvas three times.
- Pick **Add Link** and click two nodes. Do it again for the next pair. The bar above the canvas sets the link type, queue, capacity, delay and queue size for new links.
- Pick **TCP Flow (FTP)**, click the first node, then the last one.
- Press **Run with ns2** (Ctrl+R) to simulate, or **Export TCL** (Ctrl+E) and run `ns scenario.tcl` yourself.

## Editing
- **Select / Move** (the arrow icon) picks an item; its settings appear under Properties. Drag nodes to move them.
- Double-click or right-click a link for **Setup**, where you can also change the nodes it joins.
- Every change can be undone with Ctrl+Z. Undo keeps your zoom and what you selected.
- Scenes are saved as `.json` files (Ctrl+S) and open again with Ctrl+O.

## Light and dark
The moon or sun button at the top right switches between light and dark (Ctrl+Shift+D). **View > Theme** can also follow the desktop: **Same as the desktop** is the default and reads the KDE or GNOME setting when ns2gen gets the focus.

## The two modes
**Simulation > Simulation settings** switches between **wired** (links and LANs) and **wireless** (nodes in an area, radio, movements). A new scene can also start in either mode from the File menu.
"""

WIRED = """# Wired networks
## Links
- **duplex-link** carries traffic both ways; **simplex-link** one way only. TCP needs a path back for its ACKs, so a simplex-only path is reported as an error.
- Queues: `DropTail`, `RED`, `FQ`, `SFQ`, `DRR`, `CBQ`. **Queue size** sets `queue-limit` (empty means the ns2 default).
- Bandwidth looks like `1Mb`, `500Kb` or `1Gb`; delay like `10ms`.
- **Color (nam)** colours the link in nam, with a name such as `blue`.
- Node positions are turned into nam `orient` hints, so nam draws the network the way you did.

## LANs
- Pick **Add LAN**, click the member nodes, then click empty space. Drag the bus to move it.
- The bar above the canvas sets capacity, delay and MAC (`Mac/802_3` or plain `Mac`). The queue is set in Properties.
- A `Queue/RED` LAN queue gets a small `DelayLink` so ns2 knows the bandwidth; without it ns2 2.35 crashes.
- `Mac/802_3` frames hold 1518 bytes: TCP packets up to 1464 bytes, UDP up to 1504. Bigger packets print "frame is too big" but are still delivered.

## Add Nodes...
Adds several nodes at once: a horizontal or vertical chain, a grid, or random positions.
"""

WIRELESS = """# Wireless networks
- Nodes sit in a rectangle (**Topology width** and **height** in Simulation settings). Each node has X and Y in Properties.
- The light circle around each node is its radio range, worked out from the radio values; green lines join nodes in range. Both can be turned off in the View menu.
- **Simulation > Wireless radio and traces** sets transmit power, thresholds and which traces to write. **Use NSG2 802.11b radio values** copies NSG2's numbers (range about 22.5 m, so place nodes closer).
- **Save wireless preset** and **Load wireless preset** keep the wireless settings in a `.json` file for other scenes.

## Movement
- Select a node and add movements in Properties: time, target X and Y, speed. They become `setdest` lines.
- The slider and **Play** under the canvas preview where the nodes are at each time.
"""

TRAFFIC = """# Agents and applications
## Quick flows
**TCP Flow (FTP)**, **UDP Flow** and **Ping**: click the source node, then the destination. ns2gen adds both agents and the application.

## Building traffic by hand
- **Add Agent**: pick the type in the bar above the canvas (`TCP`, `TCP/Reno`, `TCP/Newreno`, `TCP/Vegas`, `TCP/Sack1`, `TCPSink`, `TCPSink/Sack1`, `UDP`, `Null`, `Ping`), then click a node.
- **Connect Agents**: click the sender, then the receiver (TCP to a sink, UDP to Null, Ping to Ping).
- **Add Application**: click an agent. FTP runs on TCP; CBR, Exponential and Pareto on UDP; Ping on Ping.
- Start and stop times, packet size, rate and window are set in Properties.

## Extras
- **Color (nam)** on an agent sets its flow colour in nam.
- **cwnd file** on a TCP agent writes "time cwnd" every 0.1 s. After **Run with ns2** ns2gen plots it.
- A Ping application can send at a list of **Send times** instead of an interval.
"""

PASTE = """# Paste TCL code
**File > Paste TCL code** (Ctrl+Shift+V) or **Import TCL file** turns an ns2 script into a diagram: NSG2 scripts, ns2gen scripts and hand-written ones.

- It reads nodes, links, queue limits, orient hints, LANs, colours, agents, applications, send times, cwnd plotting, movements and wireless settings.
- Lines it cannot use are listed after the paste. Notes say where ns2 itself would ignore what the script says (for example LAN options split over two lines).

## The script is kept word for word
- After a paste the side tab reads **TCL (pasted script)**. Copy, Export and Run use your script exactly as pasted.
- Moving wired nodes or editing AWK code keeps it. Changing anything that ends up in the TCL (a link, an agent, a setting) switches to ns2gen's own TCL; the status bar says so and Ctrl+Z brings the script back.
- **Edit > Use ns2gen's TCL instead of the pasted script** switches on purpose.
"""

RUNNING = """# Running ns2
**Run with ns2** (Ctrl+R) writes the script to a new temporary folder, runs `ns` there and shows the output. When it finishes:
- nam opens if **Open NAM when done** is set in Simulation settings.
- cwnd files are plotted in a graph window.
- AWK code in the AWK tab runs on the trace.

## Setting up ns2
The `ns` program must be on your PATH. ns2gen packages include `ns2gen-setup-ns2`, which sets up ns2 and nam in a small container with podman (about 120 MB). From the source folder use `packaging/install.sh --with-ns2`. Without ns2 you can still **Export TCL**.

## Traces and plots
- **Simulation > Analyze trace file** prints packet counts and per-flow loss, throughput and delay for any ns2 trace.
- **Simulation > Plot cwnd or xgraph files** plots any files of "x y" lines, like xgraph.
"""

AWK = """# AWK tab
- Write AWK code in the tab; it is saved with the scene and runs on the trace after each **Run with ns2**.
- **Run on trace** runs it again on the last trace. **Example** inserts a small drop counter.
- With gawk installed it runs in `--sandbox` mode, so the code cannot write files or run commands.
- AWK code that comes from an opened file is shown but not run until you edit it or press **Run on trace**.
"""

TROUBLE = """# Troubleshooting
- **"ns2 not found"**: run `ns2gen-setup-ns2` (or `packaging/install.sh --with-ns2`) and make sure `~/.local/bin` is on your PATH.
- **nam does not open**: nam needs a display (X11 or XWayland). On a machine with none, turn off **Open NAM when done**.
- **TCP flow reported with no path back**: a simplex link carries one way only; add a link back or use duplex.
- **File name errors**: output files may use only letters, digits and `. _ - /`, and folders must exist before ns2 runs.
- **"frame is too big" with Mac/802_3**: a warning only. Keep TCP packets at 1464 bytes or less, UDP at 1504.
- **Many drops on a LAN**: every LAN member that is not the receiver logs a `d` line for each frame it discards. AWK drop counters count these too; they are not congestion drops.
- **Wireless traces are huge**: turn off traces you do not need in **Wireless radio and traces**.
- **Something else**: use Help > Report a problem and attach the scene `.json`.
"""


def shortcuts_page() -> str:
    lines = ["# Keyboard and mouse"]
    lines += [f"- **{k}**: {v}" for k, v in SHORTCUTS]
    return "\n".join(lines) + "\n"


def tools_page(tools: Iterable[Tuple[str, str]], hints: dict) -> str:
    lines = ["# Tools", "The tools on the left. The arrow and hand icons at the top are Select / Move and Hand / Pan; "
             "rest the pointer on them for a hint. The bar above the canvas shows the options for the current tool.", ""]
    lines += [f"- **{label}**: {hints.get(key, '')}" for key, label in tools]
    return "\n".join(lines) + "\n"


def pages(tools: Iterable[Tuple[str, str]] = (), hints: dict = None) -> List[Tuple[str, str]]:
    """(title, markup) for each help page, in menu order."""
    out = [GETTING_STARTED]
    if tools:
        out.append(tools_page(tools, hints or {}))
    out += [WIRED, WIRELESS, TRAFFIC, PASTE, RUNNING, AWK, shortcuts_page(), TROUBLE]
    return [(text.split("\n", 1)[0][2:], text) for text in out]


INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`)")


def parse(markup: str) -> List[Tuple[str, List[Tuple[str, str]]]]:
    """Blocks as (kind, [(style, text), ...]); kind is h1, h2, bullet, para or gap."""
    blocks = []
    for line in markup.splitlines():
        if not line.strip():
            blocks.append(("gap", []))
            continue
        kind, text = "para", line
        for prefix, k in (("## ", "h2"), ("# ", "h1"), ("- ", "bullet")):
            if line.startswith(prefix):
                kind, text = k, line[len(prefix):]
                break
        spans = []
        for part in INLINE.split(text):
            if not part:
                continue
            if part.startswith("**") and part.endswith("**"):
                spans.append(("bold", part[2:-2]))
            elif part.startswith("`") and part.endswith("`"):
                spans.append(("code", part[1:-1]))
            else:
                spans.append(("", part))
        blocks.append((kind, spans))
    return blocks
