#!/usr/bin/env python3
"""Snap – entry point.

Usage:
  main.py                     run the background daemon
  main.py <action>            trigger an action (starts the daemon if needed)
                              full | area | window | repeat | toolbar | quit
  main.py install-shortcuts   register Ctrl+Shift+1..5 in Cinnamon
  main.py uninstall-shortcuts remove them again
"""

import os
import signal
import subprocess
import sys

from PySide6.QtCore import QMimeData, QRect, QTimer, QUrl
from PySide6.QtGui import QCursor, QGuiApplication, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

import capture
import clipboard
import shortcuts
import windows
from preview import Preview
from recorder import Recorder, RecordingIndicator
from selection import SelectionOverlay
from toolbar import Toolbar

SOCKET_NAME = f"snap-{os.getuid()}"
CAPTURE_ACTIONS = {"full", "area", "window", "repeat"}
ACTIONS = {"full", "area", "window", "repeat", "toolbar", "menu", "quit"}


def notify_error(msg: str) -> None:
    """Report an error without a modal dialog: desktop notification, else stderr."""
    print(f"snap: {msg}", file=sys.stderr)
    try:
        subprocess.Popen(["notify-send", "-a", "Snap", "-i", "dialog-error", "Snap", msg])
    except OSError:
        pass


def send_to_daemon(action: str) -> bool:
    """Forward an action to a running daemon. Returns False if none is running."""
    sock = QLocalSocket()
    sock.connectToServer(SOCKET_NAME)
    if not sock.waitForConnected(300):
        return False
    sock.write(action.encode() + b"\n")
    sock.waitForBytesWritten(300)
    sock.disconnectFromServer()
    return True


def rect_tuple(r: QRect) -> tuple[int, int, int, int]:
    return r.x(), r.y(), r.width(), r.height()


class Daemon:
    def __init__(self, app: QApplication):
        self.app = app
        self.preview: Preview | None = None
        self.busy = False   # a selection overlay is active
        self.toolbar: Toolbar | None = None  # non-modal: other shortcuts keep working
        self.active = None  # keeps that window referenced so Python doesn't GC it
        self.prefs = capture.load_prefs()
        self.recorder: Recorder | None = None
        self.indicator: RecordingIndicator | None = None
        self.server = QLocalServer()
        QLocalServer.removeServer(SOCKET_NAME)  # clean up a stale socket
        if not self.server.listen(SOCKET_NAME):
            raise RuntimeError(f"cannot listen on {SOCKET_NAME}: {self.server.errorString()}")
        self.server.newConnection.connect(self._on_connection)

    def _on_connection(self):
        conn = self.server.nextPendingConnection()

        def read():
            while conn.canReadLine():
                self.dispatch(bytes(conn.readLine()).decode().strip())
        conn.readyRead.connect(read)
        conn.disconnected.connect(conn.deleteLater)

    def dispatch(self, action: str):
        # While recording, the toolbar shortcut (Ctrl+Shift+5) stops the recording.
        if self.recorder is not None and action in ("toolbar", "menu"):
            self.stop_recording()
            return
        if self.busy and action != "quit":
            return
        handlers = {
            # Direct shortcuts: no remembered selection.
            "full": lambda: self.capture_full(),
            "area": lambda: self.select("area"),
            "window": lambda: self.select("window"),
            "repeat": self.capture_repeat,
            "toolbar": self.show_toolbar,
            "menu": self.show_toolbar,  # old name
            "quit": self.quit,
        }
        handler = handlers.get(action)
        if handler is None:
            return
        # Debug mode (Options): shortcuts leave the toolbar visible so it can be captured.
        if self.toolbar is not None and action in CAPTURE_ACTIONS and not self.prefs["debug"]:
            # Get the toolbar off the screen before capturing.
            self.toolbar.dismiss()
            QTimer.singleShot(200, lambda: self._guard(handler))
            return
        try:
            handler()
        except Exception as e:  # keep the daemon alive no matter what
            self.busy = False
            notify_error(str(e))

    # --- helpers ----------------------------------------------------------

    def _close_preview(self):
        if self.preview is not None:
            try:
                self.preview.close()
            except RuntimeError:  # already deleted
                pass
            self.preview = None
        self.app.processEvents()  # make sure it's gone before grabbing

    def _guard(self, fn):
        """Run fn, reporting errors as notifications."""
        try:
            fn()
        except Exception as e:
            notify_error(str(e))

    # --- toolbar (Ctrl+Shift+5) -------------------------------------------

    def show_toolbar(self):
        if self.toolbar is not None:  # Ctrl+Shift+5 again toggles it off
            self.toolbar.dismiss()
            return
        self._close_preview()
        bar = self.toolbar = Toolbar(self.prefs)
        bar.prefs_changed.connect(lambda: capture.save_prefs(self.prefs))
        # Let the toolbar disappear from the screen before capturing.
        bar.run.connect(lambda mode: QTimer.singleShot(200, lambda: self.run_mode(mode)))
        bar.destroyed.connect(lambda: setattr(self, "toolbar", None))
        bar.popup()

    def run_mode(self, mode: str):
        """Execute a toolbar mode, honoring the remembered selection."""
        try:
            kind, target = mode.split("-")
            record = kind == "record"
            if target == "full":
                self.record_screen() if record else self.capture_full()
            else:
                remembered = None
                if target == "area" and self.prefs["remember"]:
                    last = capture.load_last_area()
                    remembered = QRect(*last) if last else None
                self.select(target, record=record, initial=remembered)
        except Exception as e:
            self.busy = False
            notify_error(str(e))

    # --- screenshots ------------------------------------------------------

    def capture_full(self):
        self._close_preview()
        self._deliver(capture.grab_all_screens(self.prefs["pointer"]))

    def capture_repeat(self):
        last = capture.load_last_area()
        if last is None:  # nothing to repeat yet: behave like Ctrl+Shift+3
            self.select("area")
            return
        self._close_preview()
        img = capture.crop(capture.grab_all_screens(self.prefs["pointer"]), *last)
        if img is None:
            notify_error("The last area is no longer on screen.")
            return
        self._deliver(img)

    def select(self, mode: str, record: bool = False, initial: QRect | None = None):
        """Freeze the screen and let the user pick an area or a window."""
        self._close_preview()
        img = capture.grab_all_screens()
        try:
            wins = [QRect(*r) for r in windows.list_windows()]
        except Exception:
            wins = []  # window mode unavailable; area still works
        self.busy = True
        overlay = self.active = SelectionOverlay(
            QPixmap.fromImage(capture.to_qimage(img)), wins, mode, initial,
            "Record" if record else "Capture")

        def chosen(rect: QRect, chosen_mode: str):
            self.busy = False
            r = rect_tuple(rect)
            if chosen_mode == "area":
                capture.save_last_area(r)
            if record:
                # Clamp to the screen: x11grab fails on out-of-bounds regions.
                x, y = max(0, r[0]), max(0, r[1])
                w = min(img.width, r[0] + r[2]) - x
                h = min(img.height, r[1] + r[3]) - y
                self._guard(lambda: self.start_recording((x, y, w, h)))
                return

            def shoot(source):
                part = capture.crop(source, *r)
                if part is None:
                    return
                self._deliver(capture.add_shadow(part) if chosen_mode == "window" else part)

            self._guard(lambda: shoot(img))

        def cancelled():
            self.busy = False

        overlay.selected.connect(chosen)
        overlay.cancelled.connect(cancelled)
        overlay.start()

    def _deliver(self, img):
        """Copy to clipboard, save and show the thumbnail."""
        qimg = capture.to_qimage(img)
        clipboard.copy_image(qimg)
        try:
            path = capture.save(img)
        except OSError as e:
            notify_error(f"Could not save screenshot (copied to clipboard): {e}")
            return
        if self.prefs["thumbnail"]:
            self.preview = Preview(qimg, path)
            self.preview.destroyed.connect(lambda: setattr(self, "preview", None))
            self.preview.popup()

    # --- recording --------------------------------------------------------

    def record_screen(self):
        """Record the monitor under the cursor (in physical pixels)."""
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        g, dpr = screen.geometry(), screen.devicePixelRatio()
        self.start_recording((round(g.x() * dpr), round(g.y() * dpr),
                              round(g.width() * dpr), round(g.height() * dpr)))

    def start_recording(self, rect):
        if rect[2] < 16 or rect[3] < 16:
            return
        self._close_preview()
        fmt = self.prefs["record_format"]
        path = capture.unique_path(capture.output_dir(), "Screen Recording", fmt)
        self.recorder = Recorder(rect, path, fmt, self.prefs["record_audio"],
                                 self._recording_done, self._recording_failed,
                                 pointer=self.prefs["pointer"])
        self.indicator = RecordingIndicator(self.recorder, self.stop_recording)
        self.indicator.start()

    def stop_recording(self):
        if self.recorder is not None:
            self.recorder.stop()
        if self.indicator is not None:
            self.indicator.close()
            self.indicator = None

    def _recording_done(self, path):
        x, y, w, h = self.recorder.rect
        self.recorder = None
        # Clipboard gets the file itself, so it can be pasted into a file manager or chat.
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(path))])
        QGuiApplication.clipboard().setMimeData(mime)
        if not self.prefs["thumbnail"]:
            return
        # Thumbnail: the recorded region as it looks now (≈ the last frame).
        thumb = capture.crop(capture.grab_all_screens(), x, y, w, h)
        if thumb is not None:
            self.preview = Preview(capture.to_qimage(thumb), path, video=True)
            self.preview.destroyed.connect(lambda: setattr(self, "preview", None))
            self.preview.popup()

    def _recording_failed(self, msg):
        self.recorder = None
        self.stop_recording()
        notify_error(f"Recording failed: {msg}")

    def quit(self):
        if self.recorder is not None:  # finish the file before exiting
            self.recorder.on_finished = lambda _p: self.app.quit()
            self.recorder.on_error = lambda _m: self.app.quit()
            self.recorder.stop()
        else:
            self.app.quit()


def main():
    arg = sys.argv[1] if len(sys.argv) > 1 else None

    if arg == "install-shortcuts":
        shortcuts.install()
        return
    if arg == "uninstall-shortcuts":
        shortcuts.uninstall()
        return
    if arg is not None and arg not in ACTIONS:
        sys.exit(__doc__)

    if arg and send_to_daemon(arg):
        return
    if arg == "quit":
        return  # nothing running

    app = QApplication(sys.argv)
    app.setApplicationName("Snap")
    app.setQuitOnLastWindowClosed(False)  # run in the background
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    try:
        daemon = Daemon(app)
    except RuntimeError as e:
        notify_error(str(e))
        sys.exit(1)
    if arg:  # we were started by a shortcut: perform it once the loop runs
        QTimer.singleShot(0, lambda: daemon.dispatch(arg))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
