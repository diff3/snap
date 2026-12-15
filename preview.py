"""Floating macOS-style thumbnail preview shown after a capture."""

import subprocess
from pathlib import Path

from PySide6.QtCore import (QEasingCurve, QMimeData, QPoint, QPointF, QPropertyAnimation, QRectF, Qt,
                            QTimer, QUrl)
from PySide6.QtGui import (QColor, QCursor, QDrag, QGuiApplication, QImage, QPainter,
                           QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import QApplication, QGraphicsDropShadowEffect, QLabel, QWidget

THUMB_MAX = 220      # longest thumbnail side, px
RADIUS = 10
MARGIN = 24          # distance from screen edge
SHADOW = 18          # room around the thumbnail for the shadow
LIFETIME_MS = 4000


def _rounded(pix: QPixmap, radius: int) -> QPixmap:
    out = QPixmap(pix.size())
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(out.rect()), radius, radius)
    p.setClipPath(path)
    p.drawPixmap(0, 0, pix)
    # Hairline border so light screenshots don't blend into light backgrounds.
    p.setClipping(False)
    p.setPen(QColor(0, 0, 0, 60))
    p.drawRoundedRect(QRectF(out.rect()).adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
    p.end()
    return out


class CloseButton(QWidget):
    """Small round × button; consumes its own clicks so the preview doesn't open the file."""

    SIZE = 22

    def __init__(self, parent, on_click):
        super().__init__(parent)
        self.on_click = on_click
        self.hovered = False
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setCursor(Qt.ArrowCursor)

    def enterEvent(self, _):
        self.hovered = True
        self.update()

    def leaveEvent(self, _):
        self.hovered = False
        self.update()

    def mousePressEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        e.accept()
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.on_click()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 90), 1))
        p.setBrush(QColor(30, 30, 30, 235 if self.hovered else 190))
        p.drawEllipse(QRectF(0.5, 0.5, self.SIZE - 1, self.SIZE - 1))
        pen = QPen(QColor(255, 255, 255), 1.6)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        c, d = self.SIZE / 2, 4
        p.drawLine(QPointF(c - d, c - d), QPointF(c + d, c + d))
        p.drawLine(QPointF(c - d, c + d), QPointF(c + d, c - d))


class Preview(QWidget):
    """Frameless, always-on-top, non-focus-stealing thumbnail. Click opens the file."""

    def __init__(self, image: QImage, path: Path):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus)
        self.path = path
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setCursor(Qt.PointingHandCursor)

        self.image = image
        thumb = QPixmap.fromImage(image.scaled(THUMB_MAX, THUMB_MAX, Qt.KeepAspectRatio,
                                               Qt.SmoothTransformation))
        self.thumb = thumb
        label = QLabel(self)
        label.setPixmap(_rounded(thumb, RADIUS))
        label.move(SHADOW, SHADOW)
        label.resize(thumb.size())
        shadow = QGraphicsDropShadowEffect(label)
        shadow.setBlurRadius(SHADOW * 1.5)
        shadow.setOffset(0, 3)
        shadow.setColor(QColor(0, 0, 0, 110))
        label.setGraphicsEffect(shadow)
        self.resize(thumb.width() + 2 * SHADOW, thumb.height() + 2 * SHADOW)

        # Close button in the thumbnail's top-right corner, shown on hover.
        self.close_btn = CloseButton(self, self.dismiss)
        self.close_btn.move(SHADOW + thumb.width() - CloseButton.SIZE - 6, SHADOW + 6)
        self.close_btn.hide()

        self.timer = QTimer(self, singleShot=True, interval=LIFETIME_MS, timeout=self.dismiss)
        self._anims = []
        self._dragging = False
        self._closing = False

    def _target_pos(self) -> QPoint:
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        g = screen.availableGeometry()
        return QPoint(g.right() - self.width() - MARGIN + SHADOW,
                      g.bottom() - self.height() - MARGIN + SHADOW)

    def _animate(self, prop: bytes, start, end, ms: int, curve, done=None):
        a = QPropertyAnimation(self, prop, self)
        a.setDuration(ms)
        a.setStartValue(start)
        a.setEndValue(end)
        a.setEasingCurve(curve)
        if done:
            a.finished.connect(done)
        self._anims.append(a)
        a.start()

    def popup(self):
        """Slide in from the right while fading in, then start the dismiss timer."""
        end = self._target_pos()
        self.move(end + QPoint(40, 0))
        self.setWindowOpacity(0.0)
        self.show()
        self._animate(b"pos", self.pos(), end, 260, QEasingCurve.OutCubic)
        self._animate(b"windowOpacity", 0.0, 1.0, 200, QEasingCurve.OutCubic)
        self.timer.start()

    def dismiss(self):
        if self._closing:
            return
        self._closing = True
        self.timer.stop()
        self._animate(b"pos", self.pos(), self.pos() + QPoint(40, 0), 220, QEasingCurve.InCubic)
        self._animate(b"windowOpacity", self.windowOpacity(), 0.0, 220,
                      QEasingCurve.InCubic, self.close)

    # Hovering keeps the preview alive, like macOS.
    def enterEvent(self, _):
        self.timer.stop()
        self.close_btn.show()

    def leaveEvent(self, _):
        if not self._dragging:
            self.close_btn.hide()
            self.timer.start()

    # Click opens the file; dragging drops it anywhere (file manager, chat, browser…).
    def mousePressEvent(self, e):
        self._press = e.position().toPoint() if e.button() == Qt.LeftButton else None

    def mouseMoveEvent(self, e):
        press = getattr(self, "_press", None)
        if press is None:
            return
        if (e.position().toPoint() - press).manhattanLength() < QApplication.startDragDistance():
            return
        self._press = None
        self.timer.stop()

        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(self.path))])
        mime.setImageData(self.image)
        drag = QDrag(self)
        drag.setMimeData(mime)
        thumb = self.thumb.scaled(160, 160, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        drag.setPixmap(thumb)
        drag.setHotSpot(QPoint(thumb.width() // 2, thumb.height() // 2))
        self.setWindowOpacity(0.4)  # leave a faint ghost while dragging
        self._dragging = True
        drag.exec(Qt.CopyAction)
        self._dragging = False
        self.dismiss()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and getattr(self, "_press", None) is not None:
            subprocess.Popen(["xdg-open", str(self.path)], start_new_session=True)
        self._press = None
        self.dismiss()


class Countdown(QWidget):
    """Small round countdown badge in the bottom-right corner for timed captures."""

    SIZE = 64

    def __init__(self, seconds: int, on_done):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.left = seconds
        self.on_done = on_done
        self.resize(self.SIZE, self.SIZE)
        self.tick = QTimer(self, interval=1000, timeout=self._tick)

    def start(self):
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        g = screen.availableGeometry()
        self.move(g.right() - self.SIZE - MARGIN, g.bottom() - self.SIZE - MARGIN)
        self.show()
        self.tick.start()

    def _tick(self):
        self.left -= 1
        if self.left > 0:
            self.update()
            return
        self.tick.stop()
        self.close()
        # Give the compositor a moment to remove the badge before capturing.
        QTimer.singleShot(150, self.on_done)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(20, 20, 20, 200))
        p.drawEllipse(self.rect().adjusted(2, 2, -2, -2))
        font = p.font()
        font.setPointSize(20)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(255, 255, 255))
        p.drawText(self.rect(), Qt.AlignCenter, str(self.left))
