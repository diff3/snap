"""Spotlight-style searchable command menu (Ctrl+Shift+5)."""

from dataclasses import dataclass

from PySide6.QtCore import QEvent, QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QIcon, QPainter, QPen
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QLineEdit, QVBoxLayout,
                               QWidget)

WIDTH = 560
ROW_H = 38
SHADOW = 30
BG = QColor(32, 32, 34, 255)
FG = QColor(230, 230, 232)
MUTED = QColor(150, 150, 155)
ACCENT = QColor(10, 110, 230)


@dataclass
class Command:
    id: str
    title: str
    shortcut: str = ""
    icon: str = ""       # freedesktop icon theme name
    keywords: str = ""   # extra search terms


def match(query: str, cmd: Command) -> int | None:
    """Score a command against the query: lower is better, None means no match.

    Substring matches rank first (earlier is better), then in-order
    subsequence ("fuzzy") matches.
    """
    q = query.lower().strip()
    if not q:
        return 0
    hay = f"{cmd.title} {cmd.keywords}".lower()
    i = hay.find(q)
    if i >= 0:
        return i
    pos = 0
    for ch in q:
        pos = hay.find(ch, pos) + 1
        if pos == 0:
            return None
    return 1000 + pos


class CommandList(QWidget):
    """Custom-painted result rows with keycap-style shortcuts."""

    def __init__(self, parent):
        super().__init__(parent)
        self.items: list[Command] = []
        self.current = 0
        self.setMouseTracking(True)

    def set_items(self, items: list[Command]):
        self.items = items
        self.current = 0
        self.setFixedHeight(max(1, len(items)) * ROW_H + 12)
        self.update()

    def index_at(self, pos: QPoint) -> int:
        i = (pos.y() - 6) // ROW_H
        return i if 0 <= i < len(self.items) and 0 <= pos.x() < self.width() else -1

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        font = QFont()
        font.setPointSize(11)
        small = QFont()
        small.setPointSize(9)

        if not self.items:
            p.setFont(font)
            p.setPen(MUTED)
            p.drawText(self.rect().adjusted(20, 0, 0, 0), Qt.AlignVCenter, "No matching commands")
            return

        for i, cmd in enumerate(self.items):
            row = QRectF(8, 6 + i * ROW_H, self.width() - 16, ROW_H)
            selected = i == self.current
            if selected:
                p.setPen(Qt.NoPen)
                p.setBrush(ACCENT)
                p.drawRoundedRect(row, 7, 7)

            x = row.left() + 12
            if cmd.icon:
                icon = QIcon.fromTheme(cmd.icon)
                if not icon.isNull():
                    icon.paint(p, int(x), int(row.center().y() - 9), 18, 18)
            x += 30

            p.setFont(font)
            p.setPen(QColor(255, 255, 255) if selected else FG)
            p.drawText(QRectF(x, row.top(), row.width(), ROW_H), Qt.AlignVCenter, cmd.title)

            # Keycaps, right aligned: [Ctrl] + [Shift] + [1]
            if cmd.shortcut:
                p.setFont(small)
                fm = p.fontMetrics()
                keys = cmd.shortcut.split("+")
                right = row.right() - 12
                for j, key in reversed(list(enumerate(keys))):
                    w = fm.horizontalAdvance(key) + 12
                    cap = QRectF(right - w, row.center().y() - 10, w, 20)
                    p.setPen(QPen(QColor(255, 255, 255, 70 if selected else 40), 1))
                    p.setBrush(QColor(255, 255, 255, 40 if selected else 14))
                    p.drawRoundedRect(cap, 4, 4)
                    p.setPen(QColor(255, 255, 255) if selected else FG)
                    p.drawText(cap, Qt.AlignCenter, key)
                    right = cap.left()
                    if j:
                        p.setPen(QColor(255, 255, 255, 200) if selected else MUTED)
                        p.drawText(QRectF(right - 16, cap.top(), 16, 20), Qt.AlignCenter, "+")
                        right -= 16


class Palette(QWidget):
    """Centered search box + filtered command list. Emits the chosen command id."""

    triggered = Signal(str)

    def __init__(self, commands: list[Command]):
        # Bypass the WM and grab input ourselves: activation from a background
        # daemon is otherwise blocked by focus-stealing prevention.
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.X11BypassWindowManagerHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.commands = commands

        self.box = QFrame(self)
        self.box.setObjectName("box")
        self.box.setStyleSheet(f"""
            #box {{ background: rgba({BG.red()},{BG.green()},{BG.blue()},{BG.alpha()});
                    border: 1px solid rgba(255,255,255,28); border-radius: 12px; }}
            QLineEdit {{ background: transparent; border: none; color: rgb(240,240,242);
                         font-size: 18px; padding: 14px 18px; }}
            #sep {{ background: rgba(255,255,255,22); }}
        """)
        shadow = QGraphicsDropShadowEffect(self.box)
        shadow.setBlurRadius(SHADOW * 1.5)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 150))
        self.box.setGraphicsEffect(shadow)

        self.edit = QLineEdit(placeholderText="Search Snap…")
        self.edit.textChanged.connect(self._filter)
        self.edit.installEventFilter(self)
        sep = QFrame(objectName="sep")
        sep.setFixedHeight(1)
        self.list = CommandList(self.box)

        lay = QVBoxLayout(self.box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.edit)
        lay.addWidget(sep)
        lay.addWidget(self.list)
        self.box.setFixedWidth(WIDTH)
        self.box.move(SHADOW, SHADOW)

        self._filter("")

    def _filter(self, text: str):
        scored = [(s, i, c) for i, c in enumerate(self.commands)
                  if (s := match(text, c)) is not None]
        self.list.set_items([c for _, _, c in sorted(scored, key=lambda t: t[:2])])
        self.box.adjustSize()
        self.resize(self.box.width() + 2 * SHADOW, self.box.height() + 2 * SHADOW)

    def popup(self):
        """Show in the upper third of the screen under the cursor, like Spotlight."""
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        g = screen.geometry()
        self.move(g.center().x() - self.width() // 2, g.top() + g.height() // 4 - SHADOW)
        self.show()
        self.activateWindow()
        self.edit.setFocus()
        self.edit.grabKeyboard()
        self.grabMouse()  # all clicks come to us; outside the box closes

    def _choose(self, index: int):
        if 0 <= index < len(self.list.items):
            cmd_id = self.list.items[index].id
            self.dismiss()
            self.triggered.emit(cmd_id)

    def dismiss(self):
        self.edit.releaseKeyboard()
        self.releaseMouse()
        self.close()

    # --- input ------------------------------------------------------------

    def eventFilter(self, obj, e):
        if obj is self.edit and e.type() == QEvent.KeyPress:
            k, n = e.key(), len(self.list.items)
            if k == Qt.Key_Escape:
                self.dismiss()
            elif k in (Qt.Key_Down, Qt.Key_Tab) and n:
                self.list.current = (self.list.current + 1) % n
            elif k in (Qt.Key_Up, Qt.Key_Backtab) and n:
                self.list.current = (self.list.current - 1) % n
            elif k in (Qt.Key_Return, Qt.Key_Enter):
                self._choose(self.list.current)
            else:
                return False
            self.list.update()
            return True
        return False

    def mouseMoveEvent(self, e):
        i = self.list.index_at(self.list.mapFromGlobal(e.globalPosition().toPoint()))
        if i >= 0 and i != self.list.current:
            self.list.current = i
            self.list.update()

    def mousePressEvent(self, e):
        gp = e.globalPosition().toPoint()
        if not self.box.rect().contains(self.box.mapFromGlobal(gp)):
            self.dismiss()
            return
        i = self.list.index_at(self.list.mapFromGlobal(gp))
        if i >= 0:
            self._choose(i)
        else:  # click in the search field: place the cursor there
            local = self.edit.mapFromGlobal(gp)
            if self.edit.rect().contains(local):
                self.edit.setCursorPosition(self.edit.cursorPositionAt(local))

    def sizeHint(self):
        return QSize(WIDTH + 2 * SHADOW, 200)
