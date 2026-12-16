#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Snap's visual identity: one place for colors and shape constants."""

from PySide6.QtGui import QColor

ACCENT = QColor(52, 211, 153)        # mint green: capture, selection, focus
ACCENT_HOVER = QColor(80, 226, 172)
ON_ACCENT = QColor(10, 30, 22)       # text/icons on accent backgrounds
RECORD = QColor(255, 107, 91)        # coral: everything recording-related
RECORD_HOVER = QColor(255, 133, 118)

SURFACE = QColor(23, 24, 27)         # toolbar, pills, menus
SURFACE_RAISED = QColor(33, 35, 39)
TEXT = QColor(232, 234, 237)
MUTED = QColor(140, 145, 152)
HAIRLINE = QColor(255, 255, 255, 26)

DIM = QColor(8, 10, 12, 110)         # selection overlay outside the selection
TINT = QColor(52, 211, 153, 60)      # window highlight


def css(c: QColor) -> str:
    """QColor → CSS rgba() for Qt stylesheets."""
    return f"rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})"


def with_alpha(c: QColor, a: int) -> QColor:
    c = QColor(c)
    c.setAlpha(a)
    return c
