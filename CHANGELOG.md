# Changelog

A few lines per version about what changed for the user. The version lives in
`main.py` (`VERSION`); every release also gets a git tag `vX.Y.Z`.

## Unreleased

- MIT license.
- Donations through Ko-fi, linked from the README.
- The recording indicator sits at the bottom of the screen, where the toolbar was.
- Recordings in the preview: a twice as tall progress bar (6 px); click or drag along it to seek.
- Larger preview: 300 px for screenshots (was 220), 440 px for recordings (was 360).

## 0.1.0-beta — 2026-12-17

First beta: in everyday use and handed to a few testers. Cinnamon (X11) only.

- Shortcuts Ctrl+Shift+1–5: full screen, window, area, repeat last area, toolbar.
- Area selection on a frozen screen; Space switches between area and window.
- Window capture uses the window's own pixels, so windows lying on top are not
  included, and adds a drop shadow.
- Screen recording to MP4 or OGG, optionally with system audio.
- Floating preview: click to open, drag into other apps, × to close, inline playback
  of recordings.
- Toolbar with three capture modes, three record modes and options (thumbnail,
  remember selection, mouse pointer, format, audio, debug mode).
- Saves to `~/Pictures/Screenshots` and copies to the clipboard.
- All tunable values in `config/default.toml`, overridden by
  `~/.config/snap/config.toml`.
- `make install` / `uninstall` / `restart` / `logs` / `test` / `pep8-test`.
- Fixed: Ctrl+Shift+5 did nothing after a reinstall, because Cinnamon kept running an old
  command.
