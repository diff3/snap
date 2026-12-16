#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Tunable values (sizes, timings, encoding, colors): defaults plus the user's overrides.

Owns the configuration. ``config/default.toml`` (shipped with Snap) holds every
tunable value with its default, and therefore its type; it is the single source of
truth. The user file ``$XDG_CONFIG_HOME/snap/config.toml`` (normally
``~/.config/snap/config.toml``) may override any subset of it.

Contract: the configuration is read once, when this module is first imported, so
changes take effect after restarting the daemon. Invalid user values never stop
Snap: they are replaced by defaults and described in WARNINGS, which the daemon
reports. A missing or broken ``default.toml`` is a broken installation and raises.
"""

import os
import re
import tomllib
from pathlib import Path

DEFAULTS_FILE = Path(__file__).resolve().parent / "config" / "default.toml"


def _load_defaults() -> dict[str, dict]:
    """Parse default.toml.

    Raises:
        OSError, tomllib.TOMLDecodeError: if the shipped defaults are missing or broken.
    """

    with DEFAULTS_FILE.open("rb") as f:
        return tomllib.load(f)


DEFAULTS: dict[str, dict] = _load_defaults()

# Extra rules beyond "same type as the default".
_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$")
_CHOICES = {
    ("daemon", "log_level"): ("DEBUG", "INFO", "WARNING", "ERROR"),
    ("recording", "mp4_preset"): ("ultrafast", "superfast", "veryfast", "faster", "fast",
                                  "medium", "slow", "slower", "veryslow"),
}
_RANGES = {
    ("capture", "window_shadow_opacity"): (0, 255),
    ("recording", "mp4_crf"): (0, 51),
    ("recording", "ogg_quality"): (0, 10),
    ("recording", "fps"): (1, 120),
}


def config_path() -> Path:
    """Location of the user config file (it need not exist)."""

    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "snap" / "config.toml"


def load(path: Path) -> tuple[dict[str, dict], list[str]]:
    """Defaults merged with the valid values from ``path``, plus warnings for the rest.

    A missing file is not an error. An unreadable or unparsable file yields the
    defaults and one warning.
    """

    merged = {section: dict(values) for section, values in DEFAULTS.items()}
    if not path.exists():
        return merged, []

    try:
        with path.open("rb") as f:
            user = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as e:
        return merged, [f"{path}: {e} (using defaults)"]

    warnings = []
    for section, values in user.items():
        if section not in DEFAULTS or not isinstance(values, dict):
            warnings.append(f"{path}: unknown section [{section}]")
            continue

        for key, value in values.items():
            problem = validate(section, key, value)
            if problem:
                warnings.append(f"{path}: [{section}] {key}: {problem}")
            else:
                merged[section][key] = value

    return merged, warnings


def validate(section: str, key: str, value) -> str | None:
    """Why ``value`` is not allowed for ``[section] key``, or None if it is."""

    if key not in DEFAULTS.get(section, {}):
        return "unknown key"

    default = DEFAULTS[section][key]
    if type(value) is not type(default):
        return f"expected {type(default).__name__}, got {type(value).__name__}"

    if section == "theme" and not _COLOR.match(value):
        return f"{value!r} is not #RRGGBB or #RRGGBBAA"

    if (section, key) in _CHOICES and value not in _CHOICES[(section, key)]:
        return f"{value!r} is not one of {', '.join(_CHOICES[(section, key)])}"

    if isinstance(value, int):
        low, high = _RANGES.get((section, key), (0, None))
        if value < low or (high is not None and value > high):
            return f"{value} is out of range" + (f" {low}–{high}" if high else f" (min {low})")

    if key == "folder_name" and (not value or "/" in value or value in (".", "..")):
        return f"{value!r} is not a plain folder name"

    return None


CONFIG, WARNINGS = load(config_path())
