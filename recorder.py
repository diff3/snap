"""Screen recording via ffmpeg (x11grab), plus the floating "recording" indicator."""

import os
import subprocess
import time
from pathlib import Path

from PySide6.QtCore import QProcess, QRectF, Qt, QTimer
from PySide6.QtGui import QCursor, QFont, QGuiApplication, QPainter
from PySide6.QtWidgets import QWidget
from theme import RECORD, SURFACE, TEXT, with_alpha

FPS = 30

# format -> (video codec args, audio codec args)
CODECS = {
    "mp4": (["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
             "-movflags", "+faststart"], ["-c:a", "aac", "-b:a", "160k"]),
    "ogg": (["-c:v", "libtheora", "-q:v", "7", "-pix_fmt", "yuv420p"],
            ["-c:a", "libvorbis", "-q:a", "5"]),
}


def _monitor_source() -> str | None:
    """PulseAudio/PipeWire monitor of the default output, i.e. 'what you hear'."""
    try:
        sink = subprocess.run(["pactl", "get-default-sink"], capture_output=True,
                              text=True, timeout=2).stdout.strip()
        return f"{sink}.monitor" if sink else None
    except (OSError, subprocess.SubprocessError):
        return None


class Recorder:
    """Records a rectangle of the X screen to a file. Call stop() to finish cleanly."""

    def __init__(self, rect: tuple[int, int, int, int], path: Path, fmt: str, audio: bool,
                 on_finished, on_error, pointer: bool = True):
        x, y, w, h = rect
        w, h = w - w % 2, h - h % 2  # yuv420p needs even dimensions
        self.rect = (x, y, w, h)
        self.path = path
        self.on_finished = on_finished
        self.on_error = on_error
        self.started = time.monotonic()

        vcodec, acodec = CODECS[fmt]
        args = ["-hide_banner", "-loglevel", "error", "-y",
                "-f", "x11grab", "-framerate", str(FPS), "-draw_mouse", "1" if pointer else "0",
                "-video_size", f"{w}x{h}", "-i", f"{os.environ.get('DISPLAY', ':0')}+{x},{y}"]
        source = _monitor_source() if audio else None
        if source:
            args += ["-f", "pulse", "-i", source]
        args += vcodec + (acodec if source else ["-an"]) + [str(path)]

        self.proc = QProcess()
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.finished.connect(self._finished)
        self.proc.start("ffmpeg", args)
        if not self.proc.waitForStarted(2000):
            raise RuntimeError("Could not start ffmpeg. Is it installed?")

    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def stop(self):
        """Ask ffmpeg to finish ('q' on stdin) so the file is properly finalized."""
        if self.proc.state() == QProcess.Running:
            self.proc.write(b"q")
            self.proc.closeWriteChannel()
            QTimer.singleShot(5000, self.proc.kill)  # safety net

    def _finished(self, code, _status):
        if self.path.exists() and self.path.stat().st_size > 0:
            self.on_finished(self.path)
        else:
            out = bytes(self.proc.readAll()).decode(errors="replace").strip()
            self.on_error(out.splitlines()[-1] if out else f"ffmpeg exited with code {code}")


class RecordingIndicator(QWidget):
    """Red pill with a pulsing dot and elapsed time, top-center. Click to stop."""

    W, H = 104, 32

    def __init__(self, recorder: Recorder, on_stop):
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
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        g = screen.availableGeometry()
        self.move(g.center().x() - self.W // 2, g.top() + 10)
        self.show()
        self.tick.start()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.on_stop()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(with_alpha(SURFACE, 235))
        p.drawRoundedRect(QRectF(self.rect()), self.H / 2, self.H / 2)

        t = int(self.recorder.elapsed())
        # Dot: pulses every half second; doubles as a stop target.
        p.setBrush(with_alpha(RECORD, 255 if t % 2 == 0 else 140))
        p.drawEllipse(QRectF(12, self.H / 2 - 6, 12, 12))

        font = QFont()
        font.setPointSize(11)
        font.setStyleHint(QFont.Monospace)
        p.setFont(font)
        p.setPen(TEXT)
        p.drawText(QRectF(32, 0, self.W - 44, self.H), Qt.AlignVCenter | Qt.AlignRight,
                   f"{t // 60}:{t % 60:02d}")
