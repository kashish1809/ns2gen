"""Run the user's AWK code on an ns2 trace file. No GUI imports."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from typing import Optional

# Counts every dropped packet, like the coursework scripts (pgm2.awk) do for one type.
EXAMPLE = """BEGIN {
    dropped = 0
}
{
    if ($1 == "d")
        dropped++
}
END {
    printf("Number of packets dropped : %d\\n", dropped)
}
"""


def awk_command() -> Optional[list]:
    """gawk in --sandbox mode when present (no system(), no file writes), else plain awk."""
    if shutil.which("gawk"):
        return ["gawk", "--sandbox"]
    if shutil.which("awk"):
        return ["awk"]
    return None


def run_awk(code: str, trace: str, timeout: float = 60) -> str:
    """Output of `awk -f <code> <trace>`, with errors in plain words."""
    cmd = awk_command()
    if cmd is None:
        return "awk is not installed. Install gawk (or mawk) to run AWK code.\n"
    fd, prog = tempfile.mkstemp(suffix=".awk")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(code)
        p = subprocess.run(cmd + ["-f", prog, trace], capture_output=True, text=True, timeout=timeout)
        out = p.stdout + (f"\nawk exit code {p.returncode}:\n{p.stderr}" if p.returncode or p.stderr else "")
        return out or "(no output)\n"
    except subprocess.TimeoutExpired:
        return f"awk stopped after {timeout:g} s.\n"
    except OSError as e:
        return f"Cannot run awk: {e}\n"
    finally:
        os.unlink(prog)
