#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Register Snap's global shortcuts as Cinnamon custom keybindings (via gsettings).

Cinnamon (Muffin) owns the key grabs, so the shortcuts work whatever window has
focus. Each binding runs ``main.py <action>``, which forwards the action to the
daemon.

Ids contain "custom": Cinnamon only drops bindings with such names when the list
changes; others keep their old command until Cinnamon restarts.
"""

import ast
import shlex
import subprocess
import sys
from pathlib import Path

SCHEMA = "org.cinnamon.desktop.keybindings"
CUSTOM_SCHEMA = SCHEMA + ".custom-keybinding"
BASE_PATH = "/org/cinnamon/desktop/keybindings/custom-keybindings/"

# binding id -> (accelerator, action, label)
BINDINGS = {
    "custom-snap-full": ("<Primary><Shift>1", "full", "Snap: full screen"),
    "custom-snap-window": ("<Primary><Shift>2", "window", "Snap: window"),
    "custom-snap-area": ("<Primary><Shift>3", "area", "Snap: select area"),
    "custom-snap-repeat": ("<Primary><Shift>4", "repeat", "Snap: repeat last area"),
    "custom-snap-toolbar": ("<Primary><Shift>5", "toolbar", "Snap: toolbar"),
}
# Ids used by earlier versions; removed on install and uninstall.
OLD_IDS = ("snap-full", "snap-window", "snap-area", "snap-repeat", "snap-menu")


def install():
    """Create or update all bindings, pointing at this interpreter and main.py.

    Raises:
        subprocess.CalledProcessError, OSError: if gsettings fails or is missing.
    """

    main = Path(__file__).resolve().with_name("main.py")
    others = _remove_ours()
    # Cinnamon reloads custom bindings only when custom-list changes, so ours were
    # taken out above; adding them back below makes it read the new commands.
    for kid, (accel, action, label) in BINDINGS.items():
        path = f"{CUSTOM_SCHEMA}:{BASE_PATH}{kid}/"
        _gsettings("set", path, "name", label)
        _gsettings("set", path, "command", shlex.join([sys.executable, str(main), action]))
        _gsettings("set", path, "binding", repr([accel]))

    _set_list(others + list(BINDINGS))
    print("Installed Cinnamon shortcuts:")
    for accel, _, label in BINDINGS.values():
        print(f"  {accel:20} {label}")


def uninstall():
    """Remove all Snap bindings (other custom bindings are left alone).

    Raises:
        subprocess.CalledProcessError, OSError: if gsettings fails or is missing.
    """

    _remove_ours()
    print("Removed Snap shortcuts.")


def _remove_ours() -> list[str]:
    """Drop Snap's ids (current and old) from the list and reset them; return the rest."""

    others = [i for i in _get_list() if i not in BINDINGS and i not in OLD_IDS]
    _set_list(others)
    for kid in (*BINDINGS, *OLD_IDS):
        _gsettings("reset-recursively", f"{CUSTOM_SCHEMA}:{BASE_PATH}{kid}/")

    return others


def _get_list() -> list[str]:
    """Current custom keybinding ids."""

    raw = _gsettings("get", SCHEMA, "custom-list")
    return list(ast.literal_eval(raw.removeprefix("@as "))) if raw else []


def _set_list(items: list[str]):
    """Replace the custom keybinding id list."""

    _gsettings("set", SCHEMA, "custom-list", repr(items))


def _gsettings(*args: str) -> str:
    """Run gsettings and return its output."""

    return subprocess.run(["gsettings", *args], check=True, capture_output=True,
                          text=True).stdout.strip()
