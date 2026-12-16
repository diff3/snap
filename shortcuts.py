"""Register global shortcuts as Cinnamon custom keybindings via gsettings.

Cinnamon (Muffin) owns the key grabs, so the shortcuts work regardless of which
window has focus. Each binding runs `main.py <action>`, which forwards the
action to the running daemon over a local socket.
"""

import ast
import subprocess
import sys
from pathlib import Path

SCHEMA = "org.cinnamon.desktop.keybindings"
CUSTOM_SCHEMA = SCHEMA + ".custom-keybinding"
BASE_PATH = "/org/cinnamon/desktop/keybindings/custom-keybindings/"

# id -> (accelerator, action, label)
BINDINGS = {
    "snap-full": ("<Primary><Shift>1", "full", "Snap: full screen"),
    "snap-window": ("<Primary><Shift>2", "window", "Snap: window"),
    "snap-area": ("<Primary><Shift>3", "area", "Snap: select area"),
    "snap-repeat": ("<Primary><Shift>4", "repeat", "Snap: repeat last area"),
    "snap-menu": ("<Primary><Shift>5", "toolbar", "Snap: toolbar"),
}


def _gs(*args) -> str:
    return subprocess.run(["gsettings", *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def _get_list() -> list[str]:
    raw = _gs("get", SCHEMA, "custom-list")
    return list(ast.literal_eval(raw.removeprefix("@as "))) if raw else []


def _set_list(items: list[str]) -> None:
    _gs("set", SCHEMA, "custom-list", repr(items))


def install() -> None:
    main = Path(__file__).resolve().with_name("main.py")
    items = _get_list()
    for kid, (accel, action, label) in BINDINGS.items():
        path = f"{CUSTOM_SCHEMA}:{BASE_PATH}{kid}/"
        _gs("set", path, "name", label)
        _gs("set", path, "command", f"{sys.executable} {main} {action}")
        _gs("set", path, "binding", repr([accel]))
        if kid not in items:
            items.append(kid)
    _set_list(items)
    print("Installed Cinnamon shortcuts:")
    for accel, _, label in BINDINGS.values():
        print(f"  {accel:20} {label}")


def uninstall() -> None:
    _set_list([i for i in _get_list() if i not in BINDINGS])
    for kid in BINDINGS:
        subprocess.run(["gsettings", "reset-recursively",
                        f"{CUSTOM_SCHEMA}:{BASE_PATH}{kid}/"], capture_output=True)
    print("Removed Snap shortcuts.")
