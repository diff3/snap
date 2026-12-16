#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Floating thumbnail shown in the bottom-right corner after a capture or recording.

Never takes focus. Disappears after a few seconds unless hovered or playing.
Screenshots: click opens the file. Recordings: click plays inline, double-click
opens, click or drag along the progress bar to seek. Both can be dragged into other
apps and closed with ×.
"""

import logging
import subprocess
from pathlib import Path

from PySide6.QtCore import (QEasingCurve, QMimeData, QPoint, QPointF, QPropertyAnimation,
                            QRectF, Qt, QTimer, QUrl)
from PySide6.QtGui import (QColor, QCursor, QDrag, QGuiApplication, QImage, QPainter,
                           QPainterPath, QPen, QPixmap)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import QApplication, QGraphicsDropShadowEffect, QLabel, QWidget

from config import CONFIG
from theme import ACCENT, ON_ACCENT, RECORD, SURFACE, TEXT, with_alpha

log = logging.getLogger(__name__)

_cfg = CONFIG["preview"]
THUMB_MAX = _cfg["thumb_max"]      # longest thumbnail side for screenshots, px
VIDEO_MAX = _cfg["video_max"]      # recordings get a bigger preview (watched inline)
RADIUS = _cfg["radius"]
MARGIN = _cfg["margin"]            # distance from the screen edge
SHADOW = _cfg["shadow"]            # room around the thumbnail for its shadow
LIFETIME_MS = _cfg["lifetime_ms"]
SLIDE_PX = _cfg["slide_px"]        # slide-in/out distance
PROGRESS_H = _cfg["progress_height"]
PROGRESS_HIT = _cfg["progress_hit"]  # clickable seek area at the bottom of a recording


class Preview(QWidget):
    """Frameless, always-on-top, non-focus-stealing thumbnail of ``path``."""

    def __init__(self, image: QImage, path: Path, video: bool = False):
        """Build the (hidden) preview; call ``popup()`` to show it.

        ``image`` is the full-size capture (for a recording: a representative frame).
        """

        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setCursor(Qt.PointingHandCursor)
        self.path = path
        self.image = image
        self.video = video

        size = VIDEO_MAX if video else THUMB_MAX
        self.thumb = QPixmap.fromImage(image.scaled(size, size, Qt.KeepAspectRatio,
                                                    Qt.SmoothTransformation))
        self.label = QLabel(self)
        self.label.setPixmap(_rounded(_with_play_badge(self.thumb) if video else self.thumb))
        self.label.move(SHADOW, SHADOW)
        self.label.resize(self.thumb.size())
        shadow = QGraphicsDropShadowEffect(self.label)
        shadow.setBlurRadius(SHADOW * 1.5)
        shadow.setOffset(0, 3)
        shadow.setColor(QColor(0, 0, 0, 110))
        self.label.setGraphicsEffect(shadow)
        self.resize(self.thumb.width() + 2 * SHADOW, self.thumb.height() + 2 * SHADOW)

        self.close_btn = CloseButton(self, self.dismiss)
        self.close_btn.move(SHADOW + self.thumb.width() - CloseButton.SIZE - 6, SHADOW + 6)
        self.close_btn.hide()

        self.timer = QTimer(self, singleShot=True, interval=LIFETIME_MS, timeout=self.dismiss)
        self._anims = []          # keep running animations referenced
        self._press: QPoint | None = None
        self._dragging = False
        self._closing = False
        self._hovered = False
        self._seeking = False     # mouse held on the progress bar
        self.player: QMediaPlayer | None = None
        if video:
            self._setup_player()

    # --- show / hide ------------------------------------------------------

    def popup(self):
        """Slide in from the right while fading in, then start the dismiss timer."""

        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        g = screen.availableGeometry()
        end = QPoint(g.right() - self.width() - MARGIN + SHADOW,
                     g.bottom() - self.height() - MARGIN + SHADOW)
        self.move(end + QPoint(SLIDE_PX, 0))
        self.setWindowOpacity(0.0)
        self.show()
        self._animate(b"pos", self.pos(), end, 260, QEasingCurve.OutCubic)
        self._animate(b"windowOpacity", 0.0, 1.0, 200, QEasingCurve.OutCubic)
        self.timer.start()

    def dismiss(self):
        """Slide out, fade and close (idempotent)."""

        if self._closing:
            return

        self._closing = True
        self.timer.stop()
        if self.player is not None:
            self.player.stop()

        self._animate(b"pos", self.pos(), self.pos() + QPoint(SLIDE_PX, 0), 220,
                      QEasingCurve.InCubic)
        self._animate(b"windowOpacity", self.windowOpacity(), 0.0, 220,
                      QEasingCurve.InCubic, self.close)

    # --- mouse ------------------------------------------------------------

    def enterEvent(self, _):
        """Hovering keeps the preview alive and shows the close button."""

        self._hovered = True
        self.timer.stop()
        self.close_btn.show()

    def leaveEvent(self, _):
        """Restart the dismiss timer unless dragging or playing."""

        self._hovered = False
        if self._dragging:
            return

        self.close_btn.hide()
        if not self._playing():
            self.timer.start()

    def mousePressEvent(self, e):
        """Seek if the progress bar was pressed; otherwise remember a possible click or drag."""

        pos = e.position().toPoint()
        if e.button() == Qt.LeftButton and self._on_progress_bar(pos):
            self._seeking = True
            self._seek_to(pos.x())
            return

        self._press = pos if e.button() == Qt.LeftButton else None

    def mouseMoveEvent(self, e):
        """Follow the pointer while seeking; otherwise start a drag once it has moved enough."""

        if self._seeking:
            self._seek_to(e.position().toPoint().x())
            return

        if self._press is None:
            return

        moved = (e.position().toPoint() - self._press).manhattanLength()
        if moved < QApplication.startDragDistance():
            return

        self._press = None
        self._drag()

    def mouseReleaseEvent(self, e):
        """Click: play/pause a recording, or open a screenshot and dismiss."""

        if self._seeking:
            self._seeking = False
            return

        clicked = e.button() == Qt.LeftButton and self._press is not None
        self._press = None
        if self.player is not None:
            if clicked:
                self._toggle_play()

            return

        if clicked:
            self._open()

        self.dismiss()

    def mouseDoubleClickEvent(self, e):
        """Double-click on a recording opens it in the default player."""

        if self.player is not None and e.button() == Qt.LeftButton:
            self._open()
            self.dismiss()

    def _drag(self):
        """Drag the file (and, for screenshots, the image) into another app; then dismiss."""

        self.timer.stop()
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(self.path))])
        if not self.video:
            mime.setImageData(self.image)

        drag = QDrag(self)
        drag.setMimeData(mime)
        icon = self.thumb.scaled(160, 160, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        drag.setPixmap(icon)
        drag.setHotSpot(QPoint(icon.width() // 2, icon.height() // 2))
        self.setWindowOpacity(0.4)  # leave a faint ghost while dragging
        self._dragging = True
        drag.exec(Qt.CopyAction)
        self._dragging = False
        self.dismiss()

    def _open(self):
        """Open the file with the default application."""

        try:
            subprocess.Popen(["xdg-open", str(self.path)], start_new_session=True)
        except OSError as e:
            log.error("Could not open %s: %s", self.path, e)

    # --- inline video playback --------------------------------------------

    def _setup_player(self):
        """Create a player that renders frames into the thumbnail label."""

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self._on_frame)
        self.player.mediaStatusChanged.connect(self._on_status)
        self.player.playbackStateChanged.connect(self._on_state)
        self.player.durationChanged.connect(self._render)
        self.player.positionChanged.connect(lambda _: self._playing() or self._render())
        self.player.setSource(QUrl.fromLocalFile(str(self.path)))
        self._frame = self.thumb

    def _playing(self) -> bool:
        """True while a recording is playing inline."""

        return (self.player is not None
                and self.player.playbackState() == QMediaPlayer.PlayingState)

    def _toggle_play(self):
        """Play or pause the recording."""

        if self._playing():
            self.player.pause()
        else:
            self.player.play()

    def _on_progress_bar(self, pos: QPoint) -> bool:
        """True if ``pos`` (widget coordinates) is on a recording's seek area."""

        if self.player is None or self.player.duration() <= 0:
            return False

        r = self.label.geometry()
        in_x = r.left() <= pos.x() <= r.right()
        return in_x and r.bottom() - PROGRESS_HIT < pos.y() <= r.bottom()

    def _seek_to(self, x: int):
        """Jump to the time under ``x`` (widget coordinates) on the progress bar."""

        r = self.label.geometry()
        fraction = min(max((x - r.left()) / max(1, r.width()), 0.0), 1.0)
        self.player.setPosition(round(fraction * self.player.duration()))
        self._render()

    def _on_frame(self, frame):
        """Show a new video frame, scaled to the thumbnail."""

        img = frame.toImage()
        if img.isNull():
            return

        self._frame = QPixmap.fromImage(img.scaled(self.thumb.size(), Qt.IgnoreAspectRatio,
                                                   Qt.SmoothTransformation))
        self._render()

    def _on_state(self, state):
        """Never disappear while playing; resume the timer when paused."""

        self._render()
        if state == QMediaPlayer.PlayingState:
            self.timer.stop()
        elif not self._hovered and not self._closing:
            self.timer.start()

    def _on_status(self, status):
        """Rewind to the start (and the thumbnail) when the recording ends."""

        if status == QMediaPlayer.EndOfMedia:
            self.player.setPosition(0)
            self._frame = self.thumb
            self._render()

    def _render(self):
        """Current frame + progress bar, with the play badge unless playing."""

        pix = QPixmap(self._frame)
        duration = self.player.duration()
        if duration > 0:
            # Always shown, so it is clear where to click to seek.
            top = pix.height() - PROGRESS_H
            p = QPainter(pix)
            p.fillRect(0, top, pix.width(), PROGRESS_H, QColor(0, 0, 0, 120))
            p.fillRect(0, top, round(pix.width() * self.player.position() / duration),
                       PROGRESS_H, ACCENT)
            p.end()

        if not self._playing():
            pix = _with_play_badge(pix)

        self.label.setPixmap(_rounded(pix))

    def _animate(self, prop: bytes, start, end, ms: int, curve, done=None):
        """Run a property animation on the window, optionally calling ``done`` afterwards."""

        a = QPropertyAnimation(self, prop, self)
        a.setDuration(ms)
        a.setStartValue(start)
        a.setEndValue(end)
        a.setEasingCurve(curve)
        if done:
            a.finished.connect(done)

        self._anims.append(a)
        a.start()


class CloseButton(QWidget):
    """Small round × button; consumes its own clicks so the preview doesn't react to them."""

    SIZE = 22

    def __init__(self, parent: QWidget, on_click):
        """Child button of ``parent`` that calls ``on_click()`` when clicked."""

        super().__init__(parent)
        self.on_click = on_click
        self.hovered = False
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setCursor(Qt.ArrowCursor)

    def enterEvent(self, _):
        """Highlight on hover."""

        self.hovered = True
        self.update()

    def leaveEvent(self, _):
        """Remove the hover highlight."""

        self.hovered = False
        self.update()

    def mousePressEvent(self, e):
        """Swallow the press."""

        e.accept()

    def mouseReleaseEvent(self, e):
        """Click (released inside) triggers ``on_click``."""

        e.accept()
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.on_click()

    def paintEvent(self, _):
        """Round button with an ×."""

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


def _rounded(pix: QPixmap) -> QPixmap:
    """``pix`` with rounded corners and a hairline border (so light images stay visible)."""

    out = QPixmap(pix.size())
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(out.rect()), RADIUS, RADIUS)
    p.setClipPath(path)
    p.drawPixmap(0, 0, pix)
    p.setClipping(False)
    p.setPen(QColor(0, 0, 0, 60))
    p.drawRoundedRect(QRectF(out.rect()).adjusted(0.5, 0.5, -0.5, -0.5), RADIUS, RADIUS)
    p.end()
    return out


def _with_play_badge(pix: QPixmap) -> QPixmap:
    """Copy of ``pix`` with a round play symbol in the middle."""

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
