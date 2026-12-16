# Snap

A fast, minimal screenshot and screen recording tool for Linux Cinnamon (X11). POC.

| Shortcut | Action |
|---|---|
| Ctrl+Shift+1 | Full screen (all monitors) |
| Ctrl+Shift+2 | Window: hover to highlight, click to capture (saved with a soft shadow) |
| Ctrl+Shift+3 | Select area (Esc / right-click cancels) |
| Ctrl+Shift+4 | Repeat last selected area |
| Ctrl+Shift+5 | Toolbar; stops a running recording |

In the selection overlay, **Space** toggles between area and window mode.

### Toolbar (Ctrl+Shift+5)

`[×] | screen · window · area | record screen · record window · record area | Options`

Click a mode (or press 1–6) and it runs right away; the toolbar hides so it isn't part
of the capture. In area mode with *Remember Last Selection* on, the last selection is
pre-selected: Enter accepts it, dragging replaces it. Esc or × closes the toolbar; drag
it by its background to move it. The toolbar doesn't block the rest of the desktop.

**Options:** Show Floating Thumbnail · Remember Last Selection · Show Mouse Pointer ·
recording format (MP4/OGG) · Record System Audio · Debug Mode. Choices are remembered
(`~/.local/state/snap/prefs.json`).

While recording, a red pill with the elapsed time sits at the top of the screen; click it
or press Ctrl+Shift+5 to stop. Recordings (`Screen Recording_….mp4`/`.ogg`) go to the
same folder as screenshots; in the thumbnail a click plays them inline, a double-click
opens your video player. Requires `ffmpeg`.

Each capture is saved as `~/Pictures/Screenshots/Screenshot_YYYY-MM-DD_HH-MM-SS.png`
(`Screenshots` under the XDG Pictures dir),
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

Other commands: `main.py quit`, `main.py uninstall-shortcuts`, `main.py full|area|window|repeat|toolbar`.

After changing code, restart the daemon: `main.py quit && main.py &`.

Debug mode (Options → Developer → Debug Mode) keeps the toolbar and its Options panel
visible when pressing Ctrl+Shift+1–4, so they can be captured. Off by default: normally
the toolbar closes before the capture.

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
- **Recording:** `ffmpeg -f x11grab` (+ `-f pulse` on the default sink's monitor
  for audio), stopped with `q` on stdin so the file is finalized properly.
- **Toolbar:** WM-bypassing window with an explicit keyboard grab, since Muffin's
  focus-stealing prevention would otherwise keep a daemon window from getting focus.
- Errors are shown as desktop notifications (`notify-send`), never dialogs.

## Files

`main.py` (entry/daemon) · `theme.py` (colors) · `capture.py` · `windows.py` · `toolbar.py` · `recorder.py` · `selection.py` · `preview.py` · `clipboard.py` · `shortcuts.py`
