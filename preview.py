"""Floating macOS-style thumbnail preview shown after a capture."""

import subprocess
from pathlib import Path

from PySide6.QtCore import (QEasingCurve, QMimeData, QPoint, QPointF, QPropertyAnimation, QRectF, Qt,
                            QTimer, QUrl)
from PySide6.QtGui import (QColor, QCursor, QDrag, QGuiApplication, QImage, QPainter,
                           QPainterPath, QPen, QPixmap)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import QApplication, QGraphicsDropShadowEffect, QLabel, QWidget
from theme import ACCENT, ON_ACCENT, RECORD, SURFACE, TEXT, with_alpha

THUMB_MAX = 220      # longest thumbnail side, px
VIDEO_MAX = 360      # recordings get a bigger preview so they can be watched inline
RADIUS = 14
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


def _with_play_badge(pix: QPixmap) -> QPixmap:
    """Overlay a round play symbol so recordings are recognizable."""
    out = QPixmap(pix)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    c = QPointF(out.width() / 2, out.height() / 2)
    r = min(22, out.height() / 4)
    p.setPen(Qt.NoPen)
    p.setBrush(RECORD)
    p.drawEllipse(c, r, r)
    p.setBrush(QColor(255, 255, 255))
    t = r * 0.45
    p.drawPolygon([QPointF(c.x() - t * 0.7, c.y() - t), QPointF(c.x() - t * 0.7, c.y() + t),
                   QPointF(c.x() + t, c.y())])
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
        p.setPen(Qt.NoPen)
        p.setBrush(ACCENT if self.hovered else with_alpha(SURFACE, 210))
        p.drawEllipse(QRectF(0.5, 0.5, self.SIZE - 1, self.SIZE - 1))
        pen = QPen(ON_ACCENT if self.hovered else TEXT, 1.6)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        c, d = self.SIZE / 2, 4
        p.drawLine(QPointF(c - d, c - d), QPointF(c + d, c + d))
        p.drawLine(QPointF(c - d, c + d), QPointF(c + d, c - d))


class Preview(QWidget):
    """Frameless, always-on-top, non-focus-stealing thumbnail. Click opens the file."""

    def __init__(self, image: QImage, path: Path, video: bool = False):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus)
        self.path = path
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setCursor(Qt.PointingHandCursor)

        self.image = image
        self.video = video
        size = VIDEO_MAX if video else THUMB_MAX
        thumb = QPixmap.fromImage(image.scaled(size, size, Qt.KeepAspectRatio,
                                               Qt.SmoothTransformation))
        self.thumb = thumb
        self.label = label = QLabel(self)
        label.setPixmap(_rounded(_with_play_badge(thumb) if video else thumb, RADIUS))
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
        self._hovered = False
        self.player = None
        if video:
            self._setup_player()

    # --- inline video playback --------------------------------------------

    def _setup_player(self):
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self._on_frame)
        self.player.mediaStatusChanged.connect(self._on_status)
        self.player.playbackStateChanged.connect(self._on_state)
        self.player.setSource(QUrl.fromLocalFile(str(self.path)))
        self._frame = self.thumb

    def _on_frame(self, frame):
        img = frame.toImage()
        if img.isNull():
            return
        self._frame = QPixmap.fromImage(img.scaled(self.thumb.size(), Qt.IgnoreAspectRatio,
                                                   Qt.SmoothTransformation))
        self._render()

    def _render(self):
        """Current frame + progress bar (+ play badge when not playing), rounded."""
        pix = QPixmap(self._frame)
        playing = self.player.playbackState() == QMediaPlayer.PlayingState
        dur = self.player.duration()
        if dur > 0 and (playing or self.player.position() > 0):
            p = QPainter(pix)
            p.fillRect(0, pix.height() - 3, pix.width(), 3, QColor(0, 0, 0, 120))
            p.fillRect(0, pix.height() - 3, round(pix.width() * self.player.position() / dur), 3,
                       ACCENT)
            p.end()
        if not playing:
            pix = _with_play_badge(pix)
        self.label.setPixmap(_rounded(pix, RADIUS))

    def _on_state(self, state):
        self._render()
        if state == QMediaPlayer.PlayingState:
            self.timer.stop()  # never disappear mid-playback
        elif not self._hovered and not self._closing:
            self.timer.start()

    def _on_status(self, status):
        if status == QMediaPlayer.EndOfMedia:
            self.player.setPosition(0)
            self._frame = self.thumb
            self._render()

    def toggle_play(self):
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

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
        if self.player is not None:
            self.player.stop()
        self._animate(b"pos", self.pos(), self.pos() + QPoint(40, 0), 220, QEasingCurve.InCubic)
        self._animate(b"windowOpacity", self.windowOpacity(), 0.0, 220,
                      QEasingCurve.InCubic, self.close)

    # Hovering keeps the preview alive, like macOS.
    def enterEvent(self, _):
        self._hovered = True
        self.timer.stop()
        self.close_btn.show()

    def leaveEvent(self, _):
        self._hovered = False
        if not self._dragging:
            self.close_btn.hide()
            if self.player is None or self.player.playbackState() != QMediaPlayer.PlayingState:
                self.timer.start()

    # Click opens the file (videos: play/pause, double-click opens);
    # dragging drops it anywhere (file manager, chat, browser…).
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
        if not self.video:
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
        clicked = e.button() == Qt.LeftButton and getattr(self, "_press", None) is not None
        self._press = None
        if self.player is not None:
            if clicked:
                self.toggle_play()
            return
        if clicked:
            self._open()
        self.dismiss()

    def mouseDoubleClickEvent(self, e):
        if self.player is not None and e.button() == Qt.LeftButton:
            self._open()
            self.dismiss()

    def _open(self):
        subprocess.Popen(["xdg-open", str(self.path)], start_new_session=True)
