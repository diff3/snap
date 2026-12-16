# Snap

A fast, minimal screenshot and screen recording tool for Linux Cinnamon (X11).

> **Beta (0.1.0-beta).** In daily use, but expect rough edges. Please report what you
> find; see [Reporting bugs](#reporting-bugs).

| Shortcut | Action |
|---|---|
| Ctrl+Shift+1 | Capture the entire desktop |
| Ctrl+Shift+2 | Capture a window: hover to highlight, click to capture (saved with a soft shadow) |
| Ctrl+Shift+3 | Capture an area: drag to select (Esc or right-click cancels) |
| Ctrl+Shift+4 | Capture the last selected area again |
| Ctrl+Shift+5 | Toolbar; while recording, stops the recording |

In the selection overlay, **Space** toggles between area and window mode.

Every capture is copied to the clipboard, saved as
`~/Pictures/Screenshots/Screenshot_YYYY-MM-DD_HH-MM-SS.png` and shown as a floating
thumbnail in the bottom-right corner. Click the thumbnail to open the image, drag it into
any app (file manager, chat, browser), or close it with ×. Hovering keeps it visible.

## Toolbar (Ctrl+Shift+5)

`[×] | screen · window · area | record screen · record window · record area | Options`

Click a mode (or press 1–6) and it runs right away; the toolbar hides first so it isn't
captured. In area mode with *Remember Last Selection* on, the last selection is
pre-selected: Enter accepts it, dragging replaces it. Esc or × closes the toolbar; drag it
by its background to move it. The toolbar never blocks the rest of the desktop.

**Options:** Show Floating Thumbnail · Remember Last Selection · Show Mouse Pointer ·
recording format (MP4/OGG) · Record System Audio · Debug Mode (keeps the toolbar visible
for Ctrl+Shift+1–4 so it can be captured).

**Recording:** a pill with the elapsed time sits at the bottom of the screen, where the toolbar was; click it or
press Ctrl+Shift+5 to stop. Recordings (`Screen Recording_….mp4`/`.ogg`) are saved next to
the screenshots and put on the clipboard as a file. In the thumbnail, a click plays the
recording inline, clicking or dragging along the progress bar seeks, and a double-click
opens your video player.

## Install

Requirements: Cinnamon on X11, Python 3.11+, `ffmpeg` (recording), `xdg-user-dirs`,
`libnotify` (`notify-send`), `pactl` (recording audio).

```sh
make install     # venv + dependencies, Ctrl+Shift+1–5 shortcuts, start at login, start now
make help        # uninstall, restart, config, logs, test
```

The shortcuts point at this folder; run `make install` again if you move it.

## Configuration

All sizes, timings, encoding settings and colors are in
[`config/default.toml`](config/default.toml). To change any of them:

```sh
make config      # creates ~/.config/snap/config.toml from the defaults
$EDITOR ~/.config/snap/config.toml
make restart
```

Keep only the keys you change; the rest use the defaults. Invalid values are ignored with
a notification and described in the log. Options chosen in the toolbar are stored
separately in `~/.local/state/snap/prefs.json`.

## Files and logs

| What | Where |
|---|---|
| Screenshots and recordings | `~/Pictures/Screenshots/` |
| Your configuration | `~/.config/snap/config.toml` |
| Toolbar options, last area | `~/.local/state/snap/` |
| Log | `~/.local/state/snap/snap.log` (`make logs`) |

## Reporting bugs

Include:

1. What you did and what happened (a screenshot helps).
2. The version: `.venv/bin/python main.py --version`.
3. Your desktop and distribution, e.g. Cinnamon 6.4 on Linux Mint 22.
4. The log: `~/.local/state/snap/snap.log` (or the last lines from `make logs`).

If a shortcut does nothing, run `make install` again and check that it runs from the
command line: `.venv/bin/python main.py toolbar`.

## Support

Snap is free. If it saves you time, you can buy me a coffee:

[![Support Snap on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/diff3)

## Development

Code layout, ownership and contracts: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
Changes per version: [CHANGELOG.md](CHANGELOG.md).
How to contribute: [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md).

## License

MIT, see [LICENSE](LICENSE). Copyright (c) 2026 Magnus Pettersson.
