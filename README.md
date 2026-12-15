# Snap

A minimal, macOS-inspired screenshot tool for Linux Cinnamon (X11). POC.

| Shortcut | Action |
|---|---|
| Ctrl+Shift+1 | Full screen (all monitors) |
| Ctrl+Shift+2 | Select area (Esc / right-click cancels) |
| Ctrl+Shift+3 | Window: hover to highlight, click to capture (saved with a soft shadow) |
| Ctrl+Shift+4 | Repeat last selected area |
| Ctrl+Shift+5 | Searchable command menu (timers, open last, show folder, quit …) |

In the selection overlay, **Space** toggles between area and window mode.

Each capture is saved as `~/Pictures/Screenshot_YYYY-MM-DD_HH-MM-SS.png` (XDG Pictures dir),
copied to the clipboard, and shown as a floating thumbnail in the bottom-right corner.
Click the thumbnail to open the image, drag it into any app (file manager, chat, browser),
or close it with the × in the top-right corner. Hovering keeps it visible.

## Install

```sh
python3 -m venv .venv
.venv/bin/pip install PySide6 mss Pillow python-xlib
.venv/bin/python main.py install-shortcuts   # registers Cinnamon keybindings
```

## Run

```sh
.venv/bin/python main.py        # background daemon
```

You don't strictly have to start it: the first shortcut press starts the daemon.
To start it at login, add `/path/to/snap/.venv/bin/python /path/to/snap/main.py`
under *Startup Applications*.

Other commands: `main.py quit`, `main.py uninstall-shortcuts`, `main.py full|area|window|repeat|menu`.

After changing code, restart the daemon: `main.py quit && main.py &`.

## How it works

- **Shortcuts:** Cinnamon custom keybindings (`gsettings`, schema
  `org.cinnamon.desktop.keybindings`). Muffin owns the key grab, so they work
  whichever window has focus. The bound command forwards the action to the daemon
  over a `QLocalSocket`.
- **Clipboard:** `QClipboard` in the long-lived daemon. On X11 the owning process
  must stay alive to serve the clipboard, which is why Snap runs as a daemon.
- **Area selection:** the screen is frozen with mss, shown in a WM-bypassing
  full-screen window over all monitors, and the selection is cropped from that image.
- **Preview:** frameless, translucent `Qt.Tool` window with
  `WindowDoesNotAcceptFocus` / `WA_ShowWithoutActivating`, so it never steals focus.
- **Window capture:** window rects from EWMH (`_NET_CLIENT_LIST_STACKING`, frame/CSD
  extents) via python-xlib, cropped from the frozen screenshot. Overlapping windows
  on top will therefore be included.
- **Menu:** WM-bypassing window with explicit keyboard/mouse grab, since Muffin's
  focus-stealing prevention would otherwise keep a daemon window from getting focus.
- Errors are shown as desktop notifications (`notify-send`), never dialogs.

## Files

`main.py` (entry/daemon) · `capture.py` · `windows.py` · `palette.py` · `selection.py` · `preview.py` · `clipboard.py` · `shortcuts.py`
