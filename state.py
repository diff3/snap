#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Persistent user state: preferences and the last selected area.

Owns ``$XDG_STATE_HOME/snap/`` (normally ``~/.local/state/snap/``). Files are small
JSON documents. Anything invalid on disk is logged and replaced by defaults, so a
corrupt file can never stop Snap from starting. Writes are atomic.
"""

import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

PREFS_FILE = "prefs.json"
LAST_AREA_FILE = "last_area.json"

# Every preference, its default and therefore its type. Unknown keys are dropped.
DEFAULT_PREFS: dict = {
    "thumbnail": True,       # show the floating thumbnail after a capture
    "remember": True,        # pre-select the last area in toolbar area mode
    "pointer": False,        # include the mouse pointer in captures and recordings
    "record_format": "mp4",  # one of RECORD_FORMATS
    "record_audio": False,   # record system audio (default sink monitor)
    "debug": False,          # shortcuts leave the toolbar visible so it can be captured
}
RECORD_FORMATS = ("mp4", "ogg")


def state_dir() -> Path:
    """Return the state directory, creating it if needed.

    Raises:
        OSError: if the directory cannot be created.
    """

    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    path = base / "snap"
    path.mkdir(parents=True, exist_ok=True)
    return path


# --- preferences -------------------------------------------------------------

def load_prefs() -> dict:
    """Return a complete, valid preference dict (defaults for anything missing or invalid)."""

    prefs = dict(DEFAULT_PREFS)
    stored = _read_json(PREFS_FILE)
    if stored is None:
        return prefs

    if not isinstance(stored, dict):
        log.warning("Ignoring %s: expected an object, got %s", PREFS_FILE, type(stored).__name__)
        return prefs

    for key, value in stored.items():
        if is_valid_pref(key, value):
            prefs[key] = value
        elif key in DEFAULT_PREFS:
            log.warning("Ignoring invalid preference %s=%r", key, value)

    return prefs


def is_valid_pref(key: str, value) -> bool:
    """True if ``key`` is a known preference and ``value`` is allowed for it."""

    if key not in DEFAULT_PREFS or type(value) is not type(DEFAULT_PREFS[key]):
        return False

    if key == "record_format":
        return value in RECORD_FORMATS

    return True


def save_prefs(prefs: dict) -> None:
    """Persist preferences. Failure is logged, not raised: preferences are non-essential."""

    _write_json(PREFS_FILE, {k: prefs[k] for k in DEFAULT_PREFS if k in prefs})


# --- last selected area ------------------------------------------------------

def load_last_area() -> tuple[int, int, int, int] | None:
    """Return the last selected area as (x, y, w, h), or None if absent or invalid."""

    value = _read_json(LAST_AREA_FILE)
    if value is None:
        return None

    if (isinstance(value, list) and len(value) == 4
            and all(type(v) is int for v in value) and value[2] > 0 and value[3] > 0):
        return tuple(value)

    log.warning("Ignoring invalid %s: %r", LAST_AREA_FILE, value)
    return None


def save_last_area(rect: tuple[int, int, int, int]) -> None:
    """Persist the last selected area. Failure is logged, not raised."""

    _write_json(LAST_AREA_FILE, list(rect))


# --- file helpers ------------------------------------------------------------

def _read_json(name: str):
    """Parsed JSON of a state file, or None if it is missing or unreadable (logged)."""

    try:
        path = state_dir() / name
        if not path.exists():
            return None

        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        log.warning("Could not read %s: %s", name, e)
        return None


def _write_json(name: str, value) -> None:
    """Atomically replace a state file with ``value`` as JSON. Failure is logged."""

    try:
        path = state_dir() / name
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(value, indent=2), encoding="utf-8")
        tmp.replace(path)
    except OSError as e:
        log.warning("Could not write %s: %s", name, e)
