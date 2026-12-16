#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Frozen-screen overlay for choosing an area or a window.

Area mode: drag a rectangle. Window mode: the window under the cursor is
highlighted; click to choose it. Space toggles the modes; Escape or right-click
cancels. With a pre-selected area (``initial``), dragging adjusts it and Enter
confirms.

Contract: emits exactly one of ``selected(rect, mode)`` or ``cancelled()``, once.
``rect`` is (x, y, w, h) in screenshot pixels; ``mode`` is "area" or "window".
"""

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QCursor, QFont, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from config import CONFIG
from theme import ACCENT, DIM, ON_ACCENT, SURFACE, TEXT, TINT, with_alpha

MIN_SIZE = CONFIG["selection"]["min_size"]  # smaller drags count as a click

Rect = tuple[int, int, int, int]


class SelectionOverlay(QWidget):
    """Full-desktop window showing the frozen screenshot, with selection UI on top."""

    selected = Signal(object, str)  # (Rect, mode)
    cancelled = Signal()

    def __init__(self, frozen: QPixmap, windows: list[Rect], mode: str,
                 initial: Rect | None = None, verb: str = "Capture"):
        """Prepare the overlay; call ``start()`` to show it and grab input.

        ``frozen`` is the full-desktop screenshot, ``windows`` the window rectangles
        (topmost first) in its pixels. ``mode`` is "area" or "window" (falls back to
        "area" if there are no windows). ``initial`` pre-selects an area. ``verb``
        ("Capture"/"Record") is used in the hint text.
        """

        # Bypass the WM so the overlay also covers panels.
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.X11BypassWindowManagerHint)
        self.frozen = frozen
        self.windows = [QRect(*r) for r in windows]
        self.mode = mode if self.windows else "area"
        self.verb = verb
        self.origin: QPoint | None = None   # drag start, widget coordinates
        self.current: QPoint | None = None  # drag end, widget coordinates
        self.hover: QRect | None = None     # highlighted window, screenshot pixels
        self.dragging = False
        self.confirm_with_enter = initial is not None and self.mode == "area"
        self._done = False
        self.setMouseTracking(True)
        self.setGeometry(QGuiApplication.primaryScreen().virtualGeometry())
        self._apply_mode()
        if self.confirm_with_enter:
            r = self._to_widget_rect(QRect(*initial))
            self.origin, self.current = r.topLeft(), r.bottomRight() + QPoint(1, 1)

    def start(self):
        """Show the overlay and grab keyboard and mouse (no WM means no automatic focus)."""

        self.show()
        self.raise_()
        self.activateWindow()
        self.grabKeyboard()
        self.grabMouse()
        self._update_hover(self.mapFromGlobal(QCursor.pos()))

    # --- input ------------------------------------------------------------

    def mousePressEvent(self, e):
        """Right click cancels; left click picks a window or starts a drag."""

        if e.button() == Qt.RightButton:
            self._finish(None)
        elif e.button() == Qt.LeftButton:
            if self.mode == "window":
                if self.hover is not None:
                    self._finish(self.hover)
            else:
                self._before_drag = (self.origin, self.current)
                self.origin = self.current = e.position().toPoint()
                self.dragging = True
                self.update()

    def mouseMoveEvent(self, e):
        """Track the drag, or the hovered window."""

        pos = e.position().toPoint()
        if self.mode == "window":
            self._update_hover(pos)
        elif self.dragging:
            self.current = pos
            self.update()

    def mouseReleaseEvent(self, e):
        """End a drag: choose it, keep it for Enter, or treat a click as cancel/undo."""

        if not self.dragging or e.button() != Qt.LeftButton:
            return

        self.current = e.position().toPoint()
        self.dragging = False
        sel = self._sel_rect()
        too_small = sel.width() < MIN_SIZE or sel.height() < MIN_SIZE
        if self.confirm_with_enter:
            if too_small:  # a stray click keeps the previous selection
                self.origin, self.current = self._before_drag

            self.update()
        elif too_small:
            self._finish(None)
        else:
            self._finish(self._to_image_rect(sel))

    def keyPressEvent(self, e):
        """Escape cancels, Enter confirms an area, Space toggles area/window mode."""

        if e.key() == Qt.Key_Escape:
            self._finish(None)
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.mode == "area":
            sel = self._sel_rect()
            if sel.width() >= MIN_SIZE and sel.height() >= MIN_SIZE:
                self._finish(self._to_image_rect(sel))
        elif e.key() == Qt.Key_Space and self.windows and not self.dragging:
            self.mode = "area" if self.mode == "window" else "window"
            self.confirm_with_enter = False
            self._apply_mode()
            self._update_hover(self.mapFromGlobal(QCursor.pos()))

    def _finish(self, rect: QRect | None):
        """Release input, close, and emit the result exactly once."""

        if self._done:
            return

        self._done = True
        self.releaseKeyboard()
        self.releaseMouse()
        self.hide()
        if rect is None:
            self.cancelled.emit()
        else:
            self.selected.emit((rect.x(), rect.y(), rect.width(), rect.height()), self.mode)

        self.deleteLater()

    # --- painting ---------------------------------------------------------

    def paintEvent(self, _):
        """Frozen screenshot, then the window highlight or the dimmed area selection."""

        p = QPainter(self)
        p.drawPixmap(self.rect(), self.frozen)
        if self.mode == "window":
            self._paint_window_highlight(p)
        else:
            self._paint_area_selection(p)

    def _paint_window_highlight(self, p: QPainter):
        """Tint and outline the hovered window."""

        if self.hover is None:
            return

        r = self._to_widget_rect(self.hover)
        p.fillRect(r, TINT)
        p.setPen(QPen(ACCENT, 2))
        p.drawRect(r.adjusted(1, 1, -1, -1))

    def _paint_area_selection(self, p: QPainter):
        """Dim outside the selection; draw frame, crop marks, size label and hint."""

        sel = self._sel_rect()
        dim = QPainterPath()
        dim.addRect(QRectF(self.rect()))
        if not sel.isEmpty():
            hole = QPainterPath()
            hole.addRect(QRectF(sel))
            dim = dim.subtracted(hole)

        p.fillPath(dim, DIM)
        if sel.isEmpty():
            return

        p.setPen(QPen(ACCENT, 1.5))
        p.setBrush(Qt.NoBrush)
        p.drawRect(sel.adjusted(0, 0, -1, -1))
        p.setPen(QPen(ACCENT, 3.5, Qt.SolidLine, Qt.FlatCap))
        k = min(14, sel.width() // 3, sel.height() // 3)
        for x, y, dx, dy in ((sel.left(), sel.top(), 1, 1), (sel.right(), sel.top(), -1, 1),
                             (sel.left(), sel.bottom(), 1, -1),
                             (sel.right(), sel.bottom(), -1, -1)):
            p.drawLine(x, y, x + dx * k, y)
            p.drawLine(x, y, x, y + dy * k)

        font = QFont()
        font.setPointSize(10)
        p.setFont(font)
        p.setRenderHint(QPainter.Antialiasing)
        fm = p.fontMetrics()
        h = fm.height() + 8

        img = self._to_image_rect(sel)
        size_text = f"{img.width()} × {img.height()}"
        w = fm.horizontalAdvance(size_text) + 16
        pos = self.current + QPoint(14, 14)
        pill = QRectF(min(pos.x(), self.width() - w - 4),
                      min(pos.y(), self.height() - h - 4), w, h)
        self._paint_pill(p, pill, size_text, ACCENT, ON_ACCENT)

        if self.confirm_with_enter and not self.dragging:
            hint = f"Press Enter to {self.verb.lower()}  ·  Esc to cancel"
            w = fm.horizontalAdvance(hint) + 24
            x = max(4, min(sel.center().x() - w / 2, self.width() - w - 4))
            below = sel.bottom() + 12
            y = below if below + h < self.height() else sel.bottom() - h - 12
            self._paint_pill(p, QRectF(x, y, w, h), hint, with_alpha(SURFACE, 230), TEXT)

    @staticmethod
    def _paint_pill(p: QPainter, box: QRectF, text: str, bg, fg):
        """A rounded label."""

        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(box, box.height() / 2, box.height() / 2)
        p.setPen(fg)
        p.drawText(box, Qt.AlignCenter, text)

    # --- geometry ---------------------------------------------------------

    def _apply_mode(self):
        """Reset the selection and set the cursor for the current mode."""

        self.origin = self.current = None
        self.setCursor(Qt.PointingHandCursor if self.mode == "window" else Qt.CrossCursor)
        self.update()

    def _update_hover(self, pos: QPoint):
        """Highlight the topmost window under ``pos`` (widget coordinates)."""

        sx, sy = self._scale()
        img_pos = QPoint(round(pos.x() * sx), round(pos.y() * sy))
        hover = next((r for r in self.windows if r.contains(img_pos)), None)
        if hover != self.hover:
            self.hover = hover
            self.update()

    def _scale(self) -> tuple[float, float]:
        """Screenshot pixels per widget (logical) pixel, horizontally and vertically."""

        return (self.frozen.width() / max(1, self.width()),
                self.frozen.height() / max(1, self.height()))

    def _sel_rect(self) -> QRect:
        """Current selection in widget coordinates (empty if none)."""

        if self.origin is None or self.current is None:
            return QRect()

        a, b = self.origin, self.current
        return QRect(min(a.x(), b.x()), min(a.y(), b.y()),
                     abs(a.x() - b.x()), abs(a.y() - b.y()))

    def _to_image_rect(self, r: QRect) -> QRect:
        """Widget (logical) rectangle → screenshot (physical) pixels."""

        sx, sy = self._scale()
        return QRect(round(r.x() * sx), round(r.y() * sy),
                     round(r.width() * sx), round(r.height() * sy))

    def _to_widget_rect(self, r: QRect) -> QRect:
        """Screenshot (physical) rectangle → widget (logical) coordinates."""

        sx, sy = self._scale()
        return QRect(round(r.x() / sx), round(r.y() / sy),
                     round(r.width() / sx), round(r.height() / sy))
