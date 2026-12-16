"""Capture toolbar (Ctrl+Shift+5).

[×] | capture: screen, window, area | record: screen, window, area | Options
"""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (QColor, QCursor, QGuiApplication, QIcon,
                           QPainter, QPen, QPixmap)
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel,
                               QPushButton, QToolButton, QVBoxLayout, QWidget)

from theme import (ACCENT, HAIRLINE, MUTED, ON_ACCENT, RECORD, SURFACE, SURFACE_RAISED, TEXT,
                   css, with_alpha)

SHADOW = 24
ICON = 30
MODES = [  # (id, tooltip) – order matches Ctrl+Shift+1/2/3
    ("capture-full", "Capture Entire Screen (Ctrl+Shift+1)"),
    ("capture-window", "Capture Selected Window (Ctrl+Shift+2)"),
    ("capture-area", "Capture Selected Portion (Ctrl+Shift+3)"),
    ("record-full", "Record Entire Screen"),
    ("record-window", "Record Selected Window"),
    ("record-area", "Record Selected Portion"),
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
QPushButton::menu-indicator {{ image: none; }}
#panel {{ background: {css(SURFACE_RAISED)}; border: 1px solid {css(HAIRLINE)};
          border-radius: 14px; }}
#header {{ color: {css(MUTED)}; font-weight: 700; font-size: 11px; padding: 6px 12px 2px 12px; }}
#row {{ text-align: left; padding: 0 12px; border-radius: 8px; font-size: 13px; }}
#row:hover {{ background: {css(ACCENT)}; color: {css(ON_ACCENT)}; }}
"""


def _canvas() -> tuple[QPixmap, QPainter]:
    pix = QPixmap(ICON * 2, ICON * 2)  # 2x for crispness
    pix.setDevicePixelRatio(2)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    return pix, p


def _draw_glyph(p: QPainter, kind: str, color: QColor):
    """Line icons drawn in code: display / window / crop marks, with a record dot."""
    target, shape = kind.split("-")
    pen = QPen(color, 1.7)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    r = QRectF(5, 7, 20, 15)
    if shape == "full":  # display on a stand
        p.drawRoundedRect(r, 3, 3)
        p.drawLine(QPointF(15, 22), QPointF(15, 25))
        p.drawLine(QPointF(11, 25.5), QPointF(19, 25.5))
    elif shape == "window":  # window with title bar dots
        p.drawRoundedRect(r, 3, 3)
        p.drawLine(QPointF(5, 11.5), QPointF(25, 11.5))
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        for x in (8, 10.6, 13.2):
            p.drawEllipse(QPointF(x, 9.3), 0.9, 0.9)
    else:  # crop marks
        k = 5
        for (x, y, dx, dy) in ((r.left(), r.top(), 1, 1), (r.right(), r.top(), -1, 1),
                               (r.left(), r.bottom(), 1, -1), (r.right(), r.bottom(), -1, -1)):
            p.drawLine(QPointF(x, y), QPointF(x + dx * k, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + dy * k))
    if target == "record":
        p.setPen(QPen(SURFACE, 2))
        p.setBrush(RECORD)
        p.drawEllipse(QPointF(24.5, 21.5), 4.2, 4.2)


def _icon(kind: str) -> QIcon:
    """Light when idle, accent on hover."""
    icon = QIcon()
    for color, mode in ((TEXT, QIcon.Normal), (ACCENT, QIcon.Active)):
        pix, p = _canvas()
        _draw_glyph(p, kind, color)
        p.end()
        icon.addPixmap(pix, mode)
    return icon


def _close_icon() -> QIcon:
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


class Toolbar(QWidget):
    """Clicking a mode runs it right away; the toolbar hides so it isn't captured."""

    run = Signal(str)
    prefs_changed = Signal()

    def __init__(self, prefs: dict):
        # A normal (WM-managed) always-on-top window: no input grabs, so the rest of
        # the desktop stays usable while the toolbar is open.
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.prefs = prefs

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

        self.buttons = []
        for i, (mode, tip) in enumerate(MODES):
            if i in (0, 3):
                lay.addWidget(self._sep())
            b = QToolButton(icon=_icon(mode), toolTip=tip)
            b.setIconSize(QSize(ICON, ICON))
            b.clicked.connect(lambda _=False, m=mode: self._run(m))
            self.buttons.append(b)
            lay.addWidget(b)

        lay.addWidget(self._sep())
        self.options = QPushButton("Options ⌄")
        self.options.setFixedHeight(34)
        self.options.clicked.connect(self._toggle_options)
        lay.addWidget(self.options)

        bar.adjustSize()
        bar.move(SHADOW, SHADOW)
        self.bar = bar
        self.panel = self._build_panel()
        self.panel.hide()
        self.resize(bar.width() + 2 * SHADOW, bar.height() + 2 * SHADOW)

    @staticmethod
    def _sep() -> QFrame:
        s = QFrame(objectName="sep")
        s.setFixedSize(1, 22)
        return s

    # --- show / hide ------------------------------------------------------

    def popup(self):
        """Bottom center of the screen under the cursor."""
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        g = screen.availableGeometry()
        self.move(g.center().x() - self.width() // 2, g.bottom() - self.height() - 60 + SHADOW)
        self.show()
        self.raise_()
        self.activateWindow()  # for Esc and 1–6; the WM may refuse, clicks still work

    def dismiss(self):
        self.close()

    def _run(self, mode: str):
        self.dismiss()
        self.run.emit(mode)

    # Drag the toolbar by its background.
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, e):
        if getattr(self, "_drag", None) is not None:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):
        self._drag = None

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            if self.panel.isVisible():
                self._toggle_options()
            else:
                self.dismiss()
        elif Qt.Key_1 <= e.key() <= Qt.Key_6:  # 1–6 run the modes left to right
            self._run(MODES[e.key() - Qt.Key_1][0])

    # --- options panel --------------------------------------------------
    # Part of the toolbar window instead of a QMenu: Qt popups grab the keyboard,
    # which would block the global shortcuts while the menu is open.

    def _build_panel(self) -> QFrame:
        panel = QFrame(self, objectName="panel")
        panel.setStyleSheet(STYLE)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(0)
        self._rows = []  # (button, label, is_checked)
        self._check, self._blank = _check_icon(), _check_icon(blank=True)

        def header(text):
            lay.addWidget(QLabel(text, objectName="header"))

        def row(label, is_checked, on_click):
            b = QPushButton(objectName="row")
            b.setFixedHeight(30)
            b.setIconSize(QSize(14, 14))
            b.clicked.connect(lambda: (on_click(), self._refresh_rows()))
            self._rows.append((b, label, is_checked))
            lay.addWidget(b)

        def toggle(label, key):
            row(label, lambda: bool(self.prefs.get(key)),
                lambda: self._set(key, not self.prefs.get(key)))

        header("Options")
        toggle("Show Floating Thumbnail", "thumbnail")
        toggle("Remember Last Selection", "remember")
        toggle("Show Mouse Pointer", "pointer")
        header("Recording")
        for label, value in (("MP4", "mp4"), ("OGG", "ogg")):
            row(label, lambda v=value: self.prefs["record_format"] == v,
                lambda v=value: self._set("record_format", v))
        toggle("Record System Audio", "record_audio")
        header("Developer")
        toggle("Debug Mode", "debug")

        self._refresh_rows()
        panel.setFixedWidth(250)
        panel.adjustSize()
        return panel

    def _refresh_rows(self):
        for b, label, is_checked in self._rows:
            b.setIcon(self._check if is_checked() else self._blank)
            b.setText("  " + label)

    def _toggle_options(self):
        """Grow the window upwards to show the panel (keeps the bar where it is)."""
        gap = 8
        extra = self.panel.height() + gap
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

    def _set(self, key, value):
        self.prefs[key] = value
        self.prefs_changed.emit()
