#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Snap's visual identity: the colors, read from the [theme] section of the config."""

from PySide6.QtGui import QColor

from config import CONFIG


def color(hex_value: str) -> QColor:
    """QColor from a validated "#RRGGBB" or "#RRGGBBAA" string."""

    c = QColor(hex_value[:7])
    if len(hex_value) == 9:
        c.setAlpha(int(hex_value[7:], 16))

    return c


def css(c: QColor) -> str:
    """QColor as a CSS rgba() value for Qt stylesheets."""

    return f"rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})"


def with_alpha(c: QColor, alpha: int) -> QColor:
    """Copy of ``c`` with the given alpha (0–255)."""

    c = QColor(c)
    c.setAlpha(alpha)
    return c


_t = CONFIG["theme"]
ACCENT = color(_t["accent"])                  # capture, selection, focus
ON_ACCENT = color(_t["on_accent"])            # text/icons on accent backgrounds
RECORD = color(_t["record"])                  # everything recording-related
SURFACE = color(_t["surface"])                # toolbar, pills
SURFACE_RAISED = color(_t["surface_raised"])  # Options panel
TEXT = color(_t["text"])
MUTED = color(_t["muted"])
HAIRLINE = color(_t["hairline"])              # borders and separators
DIM = color(_t["dim"])                        # outside the selected area
TINT = color(_t["tint"])                      # window highlight
