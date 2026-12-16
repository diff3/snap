# Contributing to Snap

Thanks for taking a look. Snap is a small project, and the aim is to keep it that way:
a fast, minimal screenshot and screen recording tool for Linux Cinnamon (X11) with a few
features that work really well, no dialogs and no settings window.

This document explains how the code is written and why, so that your change fits in.
For how the pieces fit together, read [ARCHITECTURE.md](ARCHITECTURE.md).

## Getting started

You need Cinnamon on X11, Python 3.11+ and the programs listed in the
[README](../README.md#install).

```sh
make install     # venv, dependencies, shortcuts, autostart, start the daemon
make restart     # after every code or config change: the daemon keeps the old code
make logs        # follow the log while you try things
make test        # pyflakes, PEP 8 and the tests; run before every commit
make pep8-test   # PEP 8 only
```

Snap is not expected to work on Wayland yet; see
[ARCHITECTURE.md](ARCHITECTURE.md#open-decisions).

## The guiding idea

> **Data first. Functionality next. Abstraction when needed.**

In practice: simple, readable, top-down, data first, no unnecessary abstraction, and
stable above all.

When you design a change, start from the data rather than from classes or patterns:
what data is involved, how it is represented, who owns it, and which operations it
needs. Only then decide whether the code is a function, a module or a class.

When two goals conflict, they rank like this:

1. A clear and correct representation of the data.
2. One clear owner for each piece of data and functionality.
3. A readable, top-down flow.
4. Robust, documented contracts and error paths.
5. The simplest solution that covers the actual need.
6. Abstraction, OOP, patterns or optimisation only when they clearly pay off.

## Making a change

- Read the surrounding code and the architecture document first, so you reuse what is
  there instead of duplicating it.
- Keep changes small and focused. If you change a contract, update every caller in the
  same change.
- Validate input where it enters the program: the state files (`prefs.json`,
  `last_area.json`), the user's config, IPC messages, X11 data and output from external
  programs.
- Delete what is no longer used. Less code is easier to understand than flexible code.
- Don't generalise for needs that don't exist yet.
- Tunable values (sizes, timings, encoding, colours) belong in `config/default.toml`, the
  single source of defaults, not in constants in the code.
- Source files live flat in the project root while the project is small. Create a
  sub-folder only when a group of files with a shared responsibility actually appears.

## Code style

**Language.** Everything in the code is in English: names, comments and docstrings.

**PEP 8, 99 characters per line,** checked by `make pep8-test`.

**File header.** Every Python file starts like this, followed by a short module
docstring that says what the file is responsible for:

```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

```

**Docstrings everywhere.** Every class, function and method has one. It describes the
contract (inputs, outputs, side effects, exceptions, invariants), not a retelling of the
code. Trivial Qt event handlers (`paintEvent`, `mousePressEvent` …) can make do with one
line.

**Top-down.** The main flow comes first and details after it. Code that orchestrates a
flow should make the order visible: freeze the screen → select → crop → copy → save →
show the thumbnail.

**Explicit over implicit.** No magic registration, hidden mutation or indirect
dependencies. Avoid wrappers and pass-through functions that add no validation,
adaptation, error handling or real boundary.

**Dispatch maps go last in the file**, such as `ACTIONS` in `main.py`, so the routing
table is easy to find.

**Give the code air.** Leave a blank line after a function's docstring (when more
follows), and after every block (`if`, `for`, `while`, `try`, `with`, `match`) when more
statements follow. A comment that explains a block sits directly above it:

```python
def _xdg_pictures_dir() -> Path:
    """The user's XDG Pictures directory, or ``~/Pictures`` if it is not set."""

    try:
        out = subprocess.run(["xdg-user-dir", "PICTURES"], capture_output=True,
                             text=True, timeout=2).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        out = ""

    # xdg-user-dir answers $HOME when the directory is not configured.
    if out and Path(out) != Path.home():
        return Path(out)

    return Path.home() / "Pictures"
```

## Classes, state and contracts

- Prefer plain functions and modules when they express the responsibility clearly.
- Use a class when it keeps real state and behaviour together. In Snap that is mainly
  the Qt windows and the daemon.
- Use inheritance and patterns only when they remove actual duplication or complexity.
- A formal state machine is worth it only when the states would otherwise be hard to
  follow. The daemon's modes (idle, toolbar, selecting, recording) are a candidate if
  more modes or forbidden combinations appear.
- Design around data contracts, not class hierarchies. A well-named function with type
  hints and a docstring is often a perfectly good internal API.
- Every piece of data has one owner (see the table in the architecture document). Other
  parts ask the owner for changes instead of changing its data directly.

## Errors

The ambition comes from NASA's *Power of Ten* rules, adapted to Python: robustness,
simplicity, readability and limited complexity, rather than mechanical rule-following.

- The daemon must never die because one action failed. The only broad `except` is at
  the action boundary in the daemon (`Daemon._safely`), and it reports the error.
- Elsewhere, catch only specific exceptions that you have a real plan for.
- The user sees errors as a desktop notification (`notify-send`), never as a dialog.
- Error messages give enough context without hiding the root cause.
- No silent failures or hidden fallbacks. Where a fallback is deliberate (e.g.
  `~/Pictures` when XDG is not configured), say so in the docstring.

## Tests

Write the tests that give real confidence, and no more:

- Pure logic and data contracts: rectangles and cropping, file names and collisions,
  reading and validating preferences and config, IPC parsing, ffmpeg arguments.
- Important error paths: a broken or missing `prefs.json`, a region outside the screen,
  ffmpeg failing.
- Don't test Qt rendering or looks automatically. Run the app and look; attach a
  screenshot to your change if it alters the UI.

## Commits and versions

- Small, coherent commits that work on their own, with messages that say why.
- Don't rewrite published history or force-push.
- Make changes easy to review: say what changed, why, and how you checked it.
- The version is `VERSION` in `main.py`. User-visible changes get a line in
  [CHANGELOG.md](../CHANGELOG.md) under the next version, and each release gets a git tag
  `vX.Y.Z`.
