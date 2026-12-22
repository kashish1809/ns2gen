"""User preferences (~/.config/ns2gen/prefs.json) and the desktop's light or dark setting.

No tkinter: the GUI asks here which theme to use.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from typing import Optional

THEMES = ("system", "light", "dark")


def prefs_path() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "ns2gen", "prefs.json")


def load_prefs() -> dict:
    try:
        with open(prefs_path(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_prefs(prefs: dict) -> None:
    try:
        os.makedirs(os.path.dirname(prefs_path()), exist_ok=True)
        with open(prefs_path(), "w", encoding="utf-8") as fh:
            json.dump(prefs, fh, indent=1)
    except OSError:
        pass  # preferences are a convenience: never stop the app over them


def theme_choice(prefs: dict) -> str:
    """'system', 'light' or 'dark'. Older files kept a "dark" true/false."""
    t = prefs.get("theme")
    if t in THEMES:
        return t
    if isinstance(prefs.get("dark"), bool):
        return "dark" if prefs["dark"] else "light"
    return "system"


def _kde_dark(path: str) -> Optional[bool]:
    """Dark when the KDE window background is dark; None when the file says nothing."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            section = ""
            for line in fh:
                line = line.strip()
                if line.startswith("["):
                    section = line
                elif section == "[Colors:Window]" and line.startswith("BackgroundNormal="):
                    r, g, b = (int(v) for v in line.split("=", 1)[1].split(",")[:3])
                    return 0.299 * r + 0.587 * g + 0.114 * b < 128
    except (OSError, ValueError):
        return None
    return None


def _gnome_dark() -> Optional[bool]:
    exe = shutil.which("gsettings")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "get", "org.gnome.desktop.interface", "color-scheme"],
                             capture_output=True, text=True, timeout=1).stdout.strip().strip("'")
    except (OSError, subprocess.SubprocessError):
        return None
    if out == "prefer-dark":
        return True
    if out in ("prefer-light", "default"):
        return False
    return None


def system_dark(env=None, home: Optional[str] = None) -> bool:
    """Whether the desktop asks for dark windows: GTK_THEME, then KDE, then GNOME. Light if unknown."""
    env = os.environ if env is None else env
    gtk = env.get("GTK_THEME", "")
    if gtk:
        return gtk.lower().endswith(":dark") or "dark" in gtk.lower()
    desktop = env.get("XDG_CURRENT_DESKTOP", "").upper()
    config = env.get("XDG_CONFIG_HOME") or os.path.join(home or os.path.expanduser("~"), ".config")
    if "KDE" in desktop:
        kde = _kde_dark(os.path.join(config, "kdeglobals"))
        if kde is not None:
            return kde
    gnome = _gnome_dark()
    if gnome is not None:
        return gnome
    kde = _kde_dark(os.path.join(config, "kdeglobals"))
    return bool(kde)


def resolve_dark(choice: str, env=None, home: Optional[str] = None) -> bool:
    if choice == "dark":
        return True
    if choice == "light":
        return False
    return system_dark(env, home)
