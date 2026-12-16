# Snap architecture

This document explains how Snap is put together: which data exists, who owns it, how
the modules talk to each other, and the platform quirks that shaped the design. Read
it before changing anything larger than a single function. How to write the code is in
[CONTRIBUTING.md](CONTRIBUTING.md).

## Overview

Snap is a single long-running background process, the daemon. Cinnamon owns the global
shortcuts and runs `main.py <action>` when one is pressed. That short-lived process
sends the action to the daemon over a local socket and exits. The daemon owns the
clipboard, keeps the preferences in memory and runs every flow. A lock file makes sure
only one daemon runs.

```
Cinnamon shortcut ─▶ main.py <action> ─(QLocalSocket)─▶ Daemon.dispatch
                                                          │
   freeze screen (capture) ─▶ pick area/window (selection, windows)
        ─▶ crop ─▶ clipboard (daemon) ─▶ save (capture) ─▶ thumbnail (preview)
   or:  pick area ─▶ record (recorder) ─▶ stop ─▶ clipboard ─▶ thumbnail
```

### Why a daemon

- **The X11 clipboard.** Clipboard content belongs to the process that set it and
  disappears when that process exits. A process that captured and quit would leave an
  empty clipboard.
- **State between key presses.** A recording in progress (Ctrl+Shift+5 stops it), an
  open toolbar, a thumbnail still on screen.
- **Speed.** Starting Python and Qt takes about a second; a running daemon answers at
  once. A capture takes about a quarter of a second from key press to saved file.

## Data and owners

Each piece of data has exactly one owner. Other parts ask the owner for changes rather
than changing the data themselves.

| Data | Representation | Owner | Notes |
|---|---|---|---|
| Screen pixels | PIL `Image` (RGB) of the whole virtual desktop | `capture.py` | Frozen once per action; the selection is cropped from that same image. |
| Rectangles | `(x, y, w, h)` in the screenshot's physical pixels, relative to the root window | created by `selection.py` and `windows.py`, used everywhere | Widgets convert between logical and physical coordinates internally and only expose physical ones. |
| Window geometry | list of `(window id, rect)`, topmost first | `windows.py` | Includes the window manager's frame, excludes client-side shadows. |
| Window image | PIL `Image` of the window's own pixels | `windows.py` | Read through XComposite, so windows lying on top are not included. Without a compositor, the screenshot is cropped instead. |
| Mouse pointer | `(RGBA Image, x, y)` | `windows.py` | Read through XFIXES. |
| Configuration | `config/default.toml` (every value, the single source of defaults) overlaid by the user's `~/.config/snap/config.toml` | `config.py` | Read once at start-up. Invalid user values are ignored and reported. |
| Toolbar options | `prefs.json`: a flat dict with the keys of `DEFAULT_PREFS` | `state.py` reads, writes and validates; the daemon holds them in memory and is the only one that changes them | Invalid and unknown values are dropped on load. Written atomically. |
| Last area | `last_area.json`: `[x, y, w, h]` | `state.py` | |
| Output files | `~/Pictures/Screenshots/Screenshot_….png` and `Screen Recording_….mp4/.ogg` | `capture.py` (folder, names, collisions) | |
| Recording in progress | ffmpeg process, rectangle and path | `recorder.py` (`Recorder`) | Stopped with `q` on stdin so ffmpeg finalises the file. |
| Shortcuts | Cinnamon custom keybindings, through `gsettings` | `shortcuts.py` | |
| Colours and shape | constants | `theme.py` | Values come from the config. |

The state files, the log (`snap.log`, rotated at 1 MB, two old files kept) and the lock
file live in `$XDG_STATE_HOME/snap/`, normally `~/.local/state/snap/`.

## Modules

| Module | Responsible for | Knows nothing about |
|---|---|---|
| `main.py` | The daemon: IPC, dispatch, orchestrating the flows, clipboard, preferences in memory, logging | How widgets are drawn |
| `capture.py` | Grabbing the screen, cropping, the window shadow, output folder and file names | Qt windows |
| `state.py` | State files: toolbar options and the last area | Qt |
| `config.py` | Configuration: defaults plus the user's values, validation | Qt |
| `windows.py` | X11 queries: window list, window image, mouse pointer | Qt |
| `selection.py` | The frozen overlay for picking an area or window; returns a rectangle or a cancel | Files, clipboard |
| `preview.py` | The floating thumbnail: open, drag, close, play video | How the image was taken |
| `recorder.py` | Recording with ffmpeg and the recording indicator | Selection, file names |
| `toolbar.py` | The toolbar and its Options panel; reports the chosen mode and changed options | How a mode is carried out |
| `shortcuts.py` | Registering and removing the Cinnamon shortcuts | The daemon |
| `theme.py` | The visual identity | |

Only `main.py` connects modules. The others don't depend on each other, apart from
reading values from `config.py` and colours from `theme.py`.

## Contracts

**IPC.** One ASCII line per action, e.g. `full\n`. The valid actions are `full`,
`window`, `area`, `repeat`, `toolbar` and `quit`. Anything else, and lines longer than
32 bytes, is logged and ignored. The socket is named `snap-<uid>`.

**Selection.** `SelectionOverlay` emits either `selected(rect, mode)`, with `rect` in
physical pixels and `mode` being `"area"` or `"window"`, or `cancelled()`. Exactly one
of them, exactly once.

**Toolbar.** `Toolbar` emits `run(mode)`, where `mode` is one of `"capture-full"`,
`"capture-window"`, `"capture-area"`, `"record-full"`, `"record-window"` and
`"record-area"`, and `pref_changed(key, value)` when an option changes. The toolbar only
shows a copy of the preferences; the daemon validates the change
(`state.is_valid_pref`) and saves it.

**Recording.** `Recorder(rect, path, fmt, audio, pointer, on_finished, on_error)`
either starts ffmpeg or raises `RecorderError`. After `stop()`, exactly one of
`on_finished(path)` and `on_error(message)` is called.

**Configuration.** `config.CONFIG[section][key]`, with the same type as in
`default.toml`. Modules copy their values into module constants at import time, which
is why the daemon needs a restart after a config change.

**Errors.** Errors the user should see go through `notify_error` (a desktop
notification plus the log). `Daemon._safely` is the only place that catches broad
exceptions, and every action passes through it, including steps that run later from
signals.

## Daemon states

The daemon is in practice in one of four modes: **idle**, **toolbar open**,
**selecting** or **recording**. Today they are represented by the fields `overlay`,
`toolbar` and `recorder`. The rules:

- While selecting, new actions are ignored, except `quit`.
- The toolbar is not modal. Shortcuts keep working while it is open and close it first,
  unless Debug Mode is on, so the toolbar itself can be captured.
- While recording, `toolbar` stops the recording.

If more modes or more forbidden combinations appear, this should become an explicit
state machine.

## Platform notes

These are the X11 and Cinnamon details that shaped the design. Each one cost time to
find, so keep them in mind before changing the related code.

- **X11 features used:** a window that bypasses the window manager
  (`X11BypassWindowManagerHint`), with explicit input grabs, for the selection overlay;
  `x11grab` for recording; XFIXES for the mouse pointer; XComposite for window images;
  EWMH properties for the window list.
- **The clipboard** belongs to the process that set it, hence the daemon.
- **Popups block shortcuts.** Qt popups such as `QMenu` grab the keyboard, and Cinnamon
  can't see its shortcuts while they are open. That is why the Options panel is part of
  the toolbar window instead of a menu.
- **Cinnamon caches custom shortcuts.** It reloads them only when `custom-list`
  changes, and then removes only bindings whose id contains `custom`. Other bindings
  keep running their old command until Cinnamon restarts. That is why Snap's ids are
  `custom-snap-*`, and why `make install` takes them out of the list before adding them
  back.

## Open decisions

These are known limits that have been left open on purpose.

- **Wayland.** Snap needs X11. GNOME and KDE use Wayland by default; Cinnamon, MATE and
  Xfce still use X11, and Cinnamon's Wayland session is experimental. Snap targets
  Cinnamon, so X11 is enough for now. Wayland support would be a separate backend in
  which only `capture.py`, `windows.py`, `recorder.py` and `shortcuts.py` get a Wayland
  version, while the overlay, preview, toolbar, config and saving stay as they are:
  - full screen and area: the Screenshot portal (xdg-desktop-portal), often with a
    permission dialog;
  - recording: the ScreenCast portal and PipeWire instead of `x11grab`;
  - shortcuts: the GlobalShortcuts portal where available, otherwise the desktop's own
    settings;
  - window mode: on Wayland, programs can't see other windows, so the window list and
    window image need desktop-specific code (GNOME, KDE) or must be dropped.
- **HiDPI with different scale factors** on different monitors is untested.
- **Packaging and distribution** (name, icon, installing autostart).
- **More toolbar options** than the current ones.

## Tests

`tests/` covers pure logic and error paths: rectangles and cropping, file names,
loading state and config (including broken files), IPC parsing, ffmpeg arguments and
window geometry. The Qt interface is checked by running the app.
