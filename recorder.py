#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Screen recording with ffmpeg (x11grab) and the floating "recording" indicator.

Owns the ffmpeg process of a recording. The caller owns where the file goes.
"""

import logging
import os
import subprocess
import time
from pathlib import Path

from PySide6.QtCore import QProcess, QRectF, Qt, QTimer
from PySide6.QtGui import QCursor, QFont, QGuiApplication, QPainter
from PySide6.QtWidgets import QWidget

from config import CONFIG
from theme import RECORD, SURFACE, TEXT, with_alpha

log = logging.getLogger(__name__)

_cfg = CONFIG["recording"]
FPS = _cfg["fps"]
STOP_TIMEOUT_MS = _cfg["stop_timeout_ms"]  # after 'q', kill ffmpeg if still running
BOTTOM_OFFSET = CONFIG["toolbar"]["bottom_offset"]  # indicator sits where the toolbar was

# format -> (video codec args, audio codec args)
CODECS = {
    "mp4": (["-c:v", "libx264", "-preset", _cfg["mp4_preset"], "-crf", str(_cfg["mp4_crf"]),
             "-pix_fmt", "yuv420p", "-movflags", "+faststart"],
            ["-c:a", "aac", "-b:a", "160k"]),
    "ogg": (["-c:v", "libtheora", "-q:v", str(_cfg["ogg_quality"]), "-pix_fmt", "yuv420p"],
            ["-c:a", "libvorbis", "-q:a", "5"]),
}


class RecorderError(RuntimeError):
    """A recording could not be started."""


class Recorder:
    """One recording of a screen rectangle to a file.

    Contract: after construction ffmpeg is running. Call ``stop()`` to finish; then
    exactly one of ``on_finished(path)`` or ``on_error(message)`` is called.
    """

    def __init__(self, rect: tuple[int, int, int, int], path: Path, fmt: str, audio: bool,
                 pointer: bool, on_finished, on_error):
        """Start recording ``rect`` (screen pixels) to ``path`` in ``fmt`` ("mp4"/"ogg").

        Width and height are rounded down to even numbers (required by yuv420p).

        Raises:
            RecorderError: if ffmpeg cannot be started.
        """

        x, y, w, h = rect
        self.rect = (x, y, w - w % 2, h - h % 2)
        self.path = path
        self.on_finished = on_finished
        self.on_error = on_error
        self.started = time.monotonic()

        source = default_monitor_source() if audio else None
        if audio and source is None:
            log.warning("No audio monitor source found; recording without sound")

        args = ffmpeg_args(self.rect, path, fmt, source, pointer,
                           os.environ.get("DISPLAY", ":0"))

        self.proc = QProcess()
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.finished.connect(self._on_process_finished)
        self.proc.start("ffmpeg", args)
        if not self.proc.waitForStarted(2000):
            raise RecorderError(f"Could not start ffmpeg ({self.proc.errorString()}). "
                                "Is it installed?")

        log.info("Recording %s to %s", self.rect, path)

    def elapsed(self) -> float:
        """Seconds since the recording started."""

        return time.monotonic() - self.started

    def stop(self):
        """Ask ffmpeg to finish ('q' on stdin) so the file is finalized; kill it if it hangs."""

        if self.proc.state() == QProcess.Running:
            self.proc.write(b"q")
            self.proc.closeWriteChannel()
            QTimer.singleShot(STOP_TIMEOUT_MS, self.proc.kill)

    def _on_process_finished(self, code: int, _status):
        """Report the outcome through exactly one of the callbacks."""

        if self.path.exists() and self.path.stat().st_size > 0:
            log.info("Recording finished: %s", self.path)
            self.on_finished(self.path)
            return

        out = bytes(self.proc.readAll()).decode(errors="replace").strip()
        message = out.splitlines()[-1] if out else f"ffmpeg exited with code {code}"
        log.error("Recording failed: %s", out or message)
        self.on_error(message)


def ffmpeg_args(rect: tuple[int, int, int, int], path: Path, fmt: str,
                audio_source: str | None, pointer: bool, x_display: str) -> list[str]:
    """ffmpeg command-line arguments for recording ``rect`` to ``path``.

    ``fmt`` must be a key of CODECS. ``audio_source`` is a PulseAudio source name, or
    None for no audio.

    Raises:
        KeyError: for an unknown format.
    """

    x, y, w, h = rect
    vcodec, acodec = CODECS[fmt]
    args = ["-hide_banner", "-loglevel", "error", "-y",
            "-f", "x11grab", "-framerate", str(FPS), "-draw_mouse", "1" if pointer else "0",
            "-video_size", f"{w}x{h}", "-i", f"{x_display}+{x},{y}"]
    if audio_source:
        args += ["-f", "pulse", "-i", audio_source]

    return args + vcodec + (acodec if audio_source else ["-an"]) + [str(path)]


def default_monitor_source() -> str | None:
    """PulseAudio/PipeWire monitor of the default output ("what you hear"), or None."""

    try:
        sink = subprocess.run(["pactl", "get-default-sink"], capture_output=True,
                              text=True, timeout=2).stdout.strip()
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("pactl failed: %s", e)
        return None

    return f"{sink}.monitor" if sink else None


class RecordingIndicator(QWidget):
    """Pill with a pulsing dot and the elapsed time, bottom-center where the toolbar was.

    Clicking it calls ``on_stop``.
    """

    W, H = 104, 32

    def __init__(self, recorder: Recorder, on_stop):
        """Create the (hidden) indicator for ``recorder``; call ``start()`` to show it."""

        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Stop Recording (Ctrl+Shift+5)")
        self.recorder = recorder
        self.on_stop = on_stop
        self.resize(self.W, self.H)
        self.tick = QTimer(self, interval=500, timeout=self.update)

    def start(self):
        """Show at the bottom center of the screen under the cursor and start ticking."""

        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        g = screen.availableGeometry()
        self.move(g.center().x() - self.W // 2, g.bottom() - BOTTOM_OFFSET - self.H)
        self.show()
        self.tick.start()

    def mouseReleaseEvent(self, e):
        """Left click stops the recording."""

        if e.button() == Qt.LeftButton:
            self.on_stop()

    def paintEvent(self, _):
        """Draw the pill, the pulsing dot and m:ss."""

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(with_alpha(SURFACE, 235))
        p.drawRoundedRect(QRectF(self.rect()), self.H / 2, self.H / 2)

        t = int(self.recorder.elapsed())
        p.setBrush(with_alpha(RECORD, 255 if t % 2 == 0 else 140))
        p.drawEllipse(QRectF(12, self.H / 2 - 6, 12, 12))

        font = QFont()
        font.setPointSize(11)
        font.setStyleHint(QFont.Monospace)
        p.setFont(font)
        p.setPen(TEXT)
        p.drawText(QRectF(32, 0, self.W - 44, self.H), Qt.AlignVCenter | Qt.AlignRight,
                   f"{t // 60}:{t % 60:02d}")
