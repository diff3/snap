"""Frozen-screen overlay for area and window selection.

Area mode: click and drag a rectangle. Window mode: hover highlights the window
under the cursor, click captures it. Space toggles between the modes (like macOS),
Escape or right-click cancels.
"""

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QCursor, QFont, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget
from theme import ACCENT, DIM, ON_ACCENT, SURFACE, TEXT, TINT, with_alpha

MIN_SIZE = 4  # smaller drags are treated as a click and cancel


class SelectionOverlay(QWidget):
    """Emits the chosen rect in screenshot pixels and the mode ("area" or "window")."""

    selected = Signal(QRect, str)
    cancelled = Signal()

    def __init__(self, frozen: QPixmap, windows: list[QRect] | None = None, mode: str = "area",
                 initial: QRect | None = None, verb: str = "Capture"):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.X11BypassWindowManagerHint)  # also covers panels
        self.frozen = frozen
        self.windows = windows or []  # screenshot pixels, topmost first
        self.mode = mode if self.windows or mode == "area" else "area"
        self.origin: QPoint | None = None
        self.current: QPoint | None = None
        self.hover: QRect | None = None
        self._dragging = False
        self.setMouseTracking(True)
        # Virtual desktop geometry in logical (Qt) coordinates.
        self.setGeometry(QGuiApplication.primaryScreen().virtualGeometry())
        self.verb = verb
        self._apply_mode()
        self._prev: tuple | None = None
        if initial is not None and self.mode == "area" and not initial.isEmpty():
            # Pre-select the remembered area; Enter accepts it, dragging replaces it.
            r = self._to_widget_rect(initial)
            self.origin, self.current = r.topLeft(), r.bottomRight() + QPoint(1, 1)

    def start(self):
        self.show()
        self.raise_()
        self.activateWindow()
        # Bypassing the WM means no automatic focus: grab input explicitly.
        self.grabKeyboard()
        self.grabMouse()
        self._update_hover(self.mapFromGlobal(QCursor.pos()))

    def _apply_mode(self):
        self.origin = self.current = None
        self.setCursor(Qt.PointingHandCursor if self.mode == "window" else Qt.CrossCursor)
        self.update()

    # --- geometry helpers -------------------------------------------------

    def _scale(self) -> tuple[float, float]:
        return (self.frozen.width() / max(1, self.width()),
                self.frozen.height() / max(1, self.height()))

    def _sel_rect(self) -> QRect:
        if self.origin is None or self.current is None:
            return QRect()
        a, b = self.origin, self.current
        return QRect(min(a.x(), b.x()), min(a.y(), b.y()),
                     abs(a.x() - b.x()), abs(a.y() - b.y()))

    def _to_image_rect(self, r: QRect) -> QRect:
        """Map widget (logical) coordinates to screenshot (physical) pixels."""
        sx, sy = self._scale()
        return QRect(round(r.x() * sx), round(r.y() * sy),
                     round(r.width() * sx), round(r.height() * sy))

    def _to_widget_rect(self, r: QRect) -> QRect:
        sx, sy = self._scale()
        return QRect(round(r.x() / sx), round(r.y() / sy),
                     round(r.width() / sx), round(r.height() / sy))

    def _update_hover(self, pos: QPoint):
        sx, sy = self._scale()
        img_pos = QPoint(round(pos.x() * sx), round(pos.y() * sy))
        hover = next((r for r in self.windows if r.contains(img_pos)), None)
        if hover != self.hover:
            self.hover = hover
            self.update()

    # --- painting ---------------------------------------------------------

    def paintEvent(self, _):
        p = QPainter(self)
        p.drawPixmap(self.rect(), self.frozen)

        if self.mode == "window":
            if self.hover is not None:
                r = self._to_widget_rect(self.hover)
                p.fillRect(r, TINT)
                p.setPen(QPen(ACCENT, 2))
                p.drawRect(r.adjusted(1, 1, -1, -1))
            return

        sel = self._sel_rect()
        # Dim everything except the selection.
        dim = QPainterPath()
        dim.addRect(QRectF(self.rect()))
        if not sel.isEmpty():
            hole = QPainterPath()
            hole.addRect(QRectF(sel))
            dim = dim.subtracted(hole)
        p.fillPath(dim, DIM)

        if sel.isEmpty():
            return

        # Selection frame.
        p.setPen(QPen(ACCENT, 1.5))
        p.setBrush(Qt.NoBrush)
        p.drawRect(sel.adjusted(0, 0, -1, -1))
        # Accent corner handles (crop marks) to match the toolbar icon.
        p.setPen(QPen(ACCENT, 3.5, Qt.SolidLine, Qt.FlatCap))
        k = min(14, sel.width() // 3, sel.height() // 3)
        for x, y, dx, dy in ((sel.left(), sel.top(), 1, 1), (sel.right(), sel.top(), -1, 1),
                             (sel.left(), sel.bottom(), 1, -1), (sel.right(), sel.bottom(), -1, -1)):
            p.drawLine(x, y, x + dx * k, y)
            p.drawLine(x, y, x, y + dy * k)

        # Dimension label (physical pixels) as a rounded pill near the cursor.
        img = self._to_image_rect(sel)
        text = f"{img.width()} × {img.height()}"
        font = QFont()
        font.setPointSize(10)
        p.setFont(font)
        fm = p.fontMetrics()
        w, h = fm.horizontalAdvance(text) + 16, fm.height() + 8
        pos = self.current + QPoint(14, 14)
        pos.setX(min(pos.x(), self.width() - w - 4))
        pos.setY(min(pos.y(), self.height() - h - 4))
        pill = QRectF(pos.x(), pos.y(), w, h)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(ACCENT)
        p.drawRoundedRect(pill, h / 2, h / 2)
        p.setPen(ON_ACCENT)
        p.drawText(pill, Qt.AlignCenter, text)

        if not self._dragging:
            hint = f"Press Enter to {self.verb.lower()}  ·  Esc to cancel"
            w = fm.horizontalAdvance(hint) + 24
            x = sel.center().x() - w / 2
            y = sel.bottom() + 12 if sel.bottom() + 12 + h < self.height() else sel.bottom() - h - 12
            box = QRectF(max(4, min(x, self.width() - w - 4)), y, w, h)
            p.setPen(Qt.NoPen)
            p.setBrush(with_alpha(SURFACE, 230))
            p.drawRoundedRect(box, h / 2, h / 2)
            p.setPen(TEXT)
            p.drawText(box, Qt.AlignCenter, hint)

    # --- input ------------------------------------------------------------

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            self._finish(None)
        elif e.button() == Qt.LeftButton:
            if self.mode == "window":
                if self.hover is not None:
                    self._finish(self.hover)
            else:
                self._prev = (self.origin, self.current)
                self.origin = self.current = e.position().toPoint()
                self._dragging = True
                self.update()

    def mouseMoveEvent(self, e):
        pos = e.position().toPoint()
        if self.mode == "window":
            self._update_hover(pos)
        elif self.origin is not None:
            self.current = pos
            self.update()

    def mouseReleaseEvent(self, e):
        if self.mode != "area" or e.button() != Qt.LeftButton or self.origin is None:
            return
        self.current = e.position().toPoint()
        self._dragging = False
        sel = self._sel_rect()
        if sel.width() < MIN_SIZE or sel.height() < MIN_SIZE:
            if self._prev and self._prev[0] is not None:
                # A stray click keeps the pre-selected area instead of cancelling.
                self.origin, self.current = self._prev
                self.update()
            else:
                self._finish(None)
        elif self._prev and self._prev[0] is not None:
            self.update()  # pre-selection mode: adjust, then confirm with Enter
        else:
            self._finish(self._to_image_rect(sel))

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self._finish(None)
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.mode == "area":
            sel = self._sel_rect()
            if sel.width() >= MIN_SIZE and sel.height() >= MIN_SIZE:
                self._finish(self._to_image_rect(sel))
        elif e.key() == Qt.Key_Space and self.windows and self.origin is None:
            self.mode = "area" if self.mode == "window" else "window"
            self._apply_mode()
            self._update_hover(self.mapFromGlobal(QCursor.pos()))

    def _finish(self, rect: QRect | None):
        self.releaseKeyboard()
        self.releaseMouse()
        self.hide()
        if rect is None:
            self.cancelled.emit()
        else:
            self.selected.emit(rect, self.mode)
        self.deleteLater()
