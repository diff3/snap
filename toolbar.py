#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Capture toolbar (Ctrl+Shift+5).

    [×] | capture: screen, window, area | record: screen, window, area | Options

Contract: clicking a mode (or pressing 1–6) closes the toolbar and emits
``run(mode)``. Changing an option emits ``pref_changed(key, value)``; the toolbar
only shows preferences, the daemon owns and persists them.

The toolbar is a normal, non-modal window without input grabs, so the desktop and
the global shortcuts keep working while it is open. The Options panel lives inside
the same window for the same reason (Qt popup menus grab the keyboard).
"""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel,
                               QPushButton, QToolButton, QVBoxLayout, QWidget)

from config import CONFIG
from theme import (ACCENT, HAIRLINE, MUTED, ON_ACCENT, RECORD, SURFACE, SURFACE_RAISED, TEXT,
                   css, with_alpha)

_cfg = CONFIG["toolbar"]
ICON = _cfg["icon_size"]
BOTTOM_OFFSET = _cfg["bottom_offset"]  # distance above the bottom of the screen
PANEL_WIDTH = _cfg["panel_width"]
SHADOW = 24
PANEL_GAP = 8

# (mode, tooltip), left to right. The first three match Ctrl+Shift+1/2/3.
MODES = [
    ("capture-full", "Capture Entire Screen (Ctrl+Shift+1)"),
    ("capture-window", "Capture Selected Window (Ctrl+Shift+2)"),
    ("capture-area", "Capture Selected Portion (Ctrl+Shift+3)"),
    ("record-full", "Record Entire Screen"),
    ("record-window", "Record Selected Window"),
    ("record-area", "Record Selected Portion"),
]

# Options panel rows: (section, label, preference key, value).
# value None = on/off toggle; otherwise the row selects that value (radio).
OPTION_ROWS = [
    ("Options", "Show Floating Thumbnail", "thumbnail", None),
    ("Options", "Remember Last Selection", "remember", None),
    ("Options", "Show Mouse Pointer", "pointer", None),
    ("Recording", "MP4", "record_format", "mp4"),
    ("Recording", "OGG", "record_format", "ogg"),
    ("Recording", "Record System Audio", "record_audio", None),
    ("Developer", "Debug Mode", "debug", None),
]

STYLE = f"""
#bar {{ background: {css(SURFACE)}; border: 1px solid {css(HAIRLINE)}; border-radius: 26px; }}
QToolButton {{ border: none; border-radius: 19px; padding: 5px; background: transparent; }}
QToolButton:hover {{ background: rgba(255,255,255,16); }}
QToolButton:pressed {{ background: {css(with_alpha(ACCENT, 50))}; }}
#sep {{ background: {css(HAIRLINE)}; }}
QPushButton {{ color: {css(TEXT)}; border: none; border-radius: 17px; padding: 0 14px;
               font-size: 13px; background: transparent; }}
QPushButton:hover {{ background: rgba(255,255,255,16); }}
#panel {{ background: {css(SURFACE_RAISED)}; border: 1px solid {css(HAIRLINE)};
          border-radius: 14px; }}
#header {{ color: {css(MUTED)}; font-weight: 700; font-size: 11px; padding: 6px 12px 2px 12px; }}
#row {{ text-align: left; padding: 0 12px; border-radius: 8px; font-size: 13px; }}
#row:hover {{ background: {css(ACCENT)}; color: {css(ON_ACCENT)}; }}
"""


class Toolbar(QWidget):
    """The capture toolbar window, with its Options panel."""

    run = Signal(str)                   # mode from MODES
    pref_changed = Signal(str, object)  # (key, new value)

    def __init__(self, prefs: dict):
        """Build the (hidden) toolbar showing a copy of ``prefs``; call ``popup()`` to show."""

        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.prefs = dict(prefs)  # display copy; the daemon owns the real preferences
        self._drag_offset = None

        self.bar = self._build_bar()
        self.bar.move(SHADOW, SHADOW)
        self.panel = self._build_panel()
        self.panel.hide()
        self.resize(self.bar.width() + 2 * SHADOW, self.bar.height() + 2 * SHADOW)

    # --- show / hide / run ------------------------------------------------

    def popup(self):
        """Show at the bottom center of the screen under the cursor and try to take focus."""

        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        g = screen.availableGeometry()
        self.move(g.center().x() - self.width() // 2,
                  g.bottom() - self.height() - BOTTOM_OFFSET + SHADOW)
        self.show()
        self.raise_()
        self.activateWindow()  # for Esc and 1–6; the WM may refuse, clicks still work

    def dismiss(self):
        """Close the toolbar."""

        self.close()

    def _run(self, mode: str):
        """Close, then ask the daemon to run ``mode``."""

        self.dismiss()
        self.run.emit(mode)

    def keyPressEvent(self, e):
        """Esc closes the panel, then the toolbar; 1–6 run the modes left to right."""

        if e.key() == Qt.Key_Escape:
            if self.panel.isVisible():
                self._toggle_options()
            else:
                self.dismiss()
        elif Qt.Key_1 <= e.key() <= Qt.Key_6:
            self._run(MODES[e.key() - Qt.Key_1][0])

    # Drag the toolbar by its background.
    def mousePressEvent(self, e):
        """Start moving the toolbar."""

        if e.button() == Qt.LeftButton:
            self._drag_offset = e.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, e):
        """Move the toolbar with the pointer."""

        if self._drag_offset is not None:
            self.move(e.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, e):
        """Stop moving the toolbar."""

        self._drag_offset = None

    # --- options ----------------------------------------------------------

    def _toggle_options(self):
        """Show/hide the panel by growing the window upwards; the bar stays put."""

        extra = self.panel.height() + PANEL_GAP
        if self.panel.isVisible():
            self.panel.hide()
            self.bar.move(SHADOW, SHADOW)
            self.setGeometry(self.x(), self.y() + extra, self.width(), self.height() - extra)
        else:
            self.setGeometry(self.x(), self.y() - extra, self.width(), self.height() + extra)
            self.bar.move(SHADOW, SHADOW + extra)
            right = self.bar.x() + self.options.geometry().right() + 8
            self.panel.move(max(SHADOW, right - self.panel.width()), SHADOW)
            self.panel.show()

    def _option_clicked(self, key: str, value):
        """Toggle (value None) or select ``value``, update the display and notify the daemon."""

        new = (not self.prefs[key]) if value is None else value
        self.prefs[key] = new
        self._refresh_rows()
        self.pref_changed.emit(key, new)

    def _refresh_rows(self):
        """Show a check mark on every active option."""

        for button, key, value in self._rows:
            active = bool(self.prefs[key]) if value is None else self.prefs[key] == value
            button.setIcon(self._check if active else self._blank)

    # --- construction -----------------------------------------------------

    def _build_bar(self) -> QFrame:
        """× | three capture modes | three record modes | Options."""

        bar = QFrame(self, objectName="bar")
        bar.setStyleSheet(STYLE)
        shadow = QGraphicsDropShadowEffect(bar)
        shadow.setBlurRadius(SHADOW * 1.5)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 150))
        bar.setGraphicsEffect(shadow)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(10, 7, 10, 7)
        lay.setSpacing(4)

        close = QToolButton(icon=_close_icon(), toolTip="Close (Esc)")
        close.setIconSize(QSize(ICON, ICON))
        close.clicked.connect(self.dismiss)
        lay.addWidget(close)

        for i, (mode, tip) in enumerate(MODES):
            if i in (0, 3):
                lay.addWidget(_separator())

            b = QToolButton(icon=_mode_icon(mode), toolTip=tip)
            b.setIconSize(QSize(ICON, ICON))
            b.clicked.connect(lambda _=False, m=mode: self._run(m))
            lay.addWidget(b)

        lay.addWidget(_separator())
        self.options = QPushButton("Options ⌄")
        self.options.setFixedHeight(34)
        self.options.clicked.connect(self._toggle_options)
        lay.addWidget(self.options)
        bar.adjustSize()
        return bar

    def _build_panel(self) -> QFrame:
        """The Options panel, built from OPTION_ROWS."""

        panel = QFrame(self, objectName="panel")
        panel.setStyleSheet(STYLE)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(0)
        self._check, self._blank = _check_icon(), _check_icon(blank=True)
        self._rows = []  # (button, key, value)

        section = None
        for row_section, label, key, value in OPTION_ROWS:
            if row_section != section:
                section = row_section
                lay.addWidget(QLabel(section, objectName="header"))

            b = QPushButton("  " + label, objectName="row")
            b.setFixedHeight(30)
            b.setIconSize(QSize(14, 14))
            b.clicked.connect(lambda _=False, k=key, v=value: self._option_clicked(k, v))
            self._rows.append((b, key, value))
            lay.addWidget(b)

        self._refresh_rows()
        panel.setFixedWidth(PANEL_WIDTH)
        panel.adjustSize()
        return panel


# --- icons (drawn in code) -----------------------------------------------------

def _separator() -> QFrame:
    """Thin vertical divider between button groups."""

    s = QFrame(objectName="sep")
    s.setFixedSize(1, 22)
    return s


def _mode_icon(mode: str) -> QIcon:
    """Icon for a mode: light when idle, accent on hover."""

    icon = QIcon()
    for color, state in ((TEXT, QIcon.Normal), (ACCENT, QIcon.Active)):
        pix, p = _canvas()
        _draw_glyph(p, mode, color)
        p.end()
        icon.addPixmap(pix, state)

    return icon


def _draw_glyph(p: QPainter, mode: str, color: QColor):
    """Display on a stand / window with title dots / crop marks; record modes add a dot."""

    kind, target = mode.split("-")
    pen = QPen(color, 1.7)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    r = QRectF(5, 7, 20, 15)
    if target == "full":
        p.drawRoundedRect(r, 3, 3)
        p.drawLine(QPointF(15, 22), QPointF(15, 25))
        p.drawLine(QPointF(11, 25.5), QPointF(19, 25.5))
    elif target == "window":
        p.drawRoundedRect(r, 3, 3)
        p.drawLine(QPointF(5, 11.5), QPointF(25, 11.5))
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        for x in (8, 10.6, 13.2):
            p.drawEllipse(QPointF(x, 9.3), 0.9, 0.9)
    else:
        k = 5
        for x, y, dx, dy in ((r.left(), r.top(), 1, 1), (r.right(), r.top(), -1, 1),
                             (r.left(), r.bottom(), 1, -1), (r.right(), r.bottom(), -1, -1)):
            p.drawLine(QPointF(x, y), QPointF(x + dx * k, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + dy * k))

    if kind == "record":
        p.setPen(QPen(SURFACE, 2))
        p.setBrush(RECORD)
        p.drawEllipse(QPointF(24.5, 21.5), 4.2, 4.2)


def _close_icon() -> QIcon:
    """A plain ×."""

    pix, p = _canvas()
    pen = QPen(MUTED, 1.8)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    c, d = QPointF(ICON / 2, ICON / 2), 5
    p.drawLine(c + QPointF(-d, -d), c + QPointF(d, d))
    p.drawLine(c + QPointF(-d, d), c + QPointF(d, -d))
    p.end()
    return QIcon(pix)


def _check_icon(blank: bool = False) -> QIcon:
    """Accent check mark, or an empty icon of the same size (keeps labels aligned)."""

    pix = QPixmap(28, 28)
    pix.setDevicePixelRatio(2)
    pix.fill(Qt.transparent)
    if not blank:
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(ACCENT, 1.8)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.drawPolyline([QPointF(2.5, 7.5), QPointF(5.5, 10.5), QPointF(11.5, 3.5)])
        p.end()

    return QIcon(pix)


def _canvas() -> tuple[QPixmap, QPainter]:
    """Transparent 2× pixmap of ICON size with an antialiased painter."""

    pix = QPixmap(ICON * 2, ICON * 2)
    pix.setDevicePixelRatio(2)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    return pix, p
