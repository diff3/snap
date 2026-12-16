#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Snap entry point and background daemon.

Usage:
  main.py                     run the daemon
  main.py <action>            send an action to the daemon (starting it if needed)
                              full | window | area | repeat | toolbar | quit
  main.py install-shortcuts   register Ctrl+Shift+1..5 in Cinnamon
  main.py uninstall-shortcuts remove them again
  main.py --version           print the version

Cinnamon owns the global shortcuts and runs ``main.py <action>``, which forwards the
action over a local socket. The daemon owns the clipboard (required on X11), the
preferences in memory and the orchestration of every flow.
"""

import logging
import logging.handlers
import os
import signal
import subprocess
import sys
import time

from PySide6.QtCore import QLockFile, QMimeData, QTimer, QUrl
from PySide6.QtGui import QCursor, QGuiApplication, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

import capture
import config
import shortcuts
import state
import windows
from preview import Preview
from recorder import Recorder, RecordingIndicator
from selection import SelectionOverlay
from toolbar import Toolbar

log = logging.getLogger("snap")

VERSION = "0.1.0-beta"      # bump together with CHANGELOG.md and a git tag

SOCKET_NAME = f"snap-{os.getuid()}"
LOCK_FILE = "daemon.lock"
LOG_FILE = "snap.log"
MAX_ACTION_LEN = 32         # longest accepted IPC line, bytes
HIDE_DELAY_MS = config.CONFIG["daemon"]["hide_delay_ms"]  # toolbar off screen first
STARTUP_WAIT_S = 3.0        # how long a client waits for a daemon that is starting
CAPTURE_ACTIONS = {"full", "window", "area", "repeat"}


def main():
    """Command-line entry: shortcut management, forwarding an action, or running the daemon."""

    arg = sys.argv[1] if len(sys.argv) > 1 else None
    if arg == "--version":
        print(f"snap {VERSION}")
        return

    if arg in ("install-shortcuts", "uninstall-shortcuts"):
        try:
            shortcuts.install() if arg == "install-shortcuts" else shortcuts.uninstall()
        except (OSError, subprocess.CalledProcessError) as e:
            sys.exit(f"snap: gsettings failed: {e}")

        return

    if arg is not None and arg not in ACTIONS:
        sys.exit(__doc__)

    setup_logging()
    if arg and send_to_daemon(arg):
        return

    if arg == "quit":
        return  # nothing running

    # Only one daemon: if another process is starting one right now, hand over to it.
    lock = QLockFile(str(state.state_dir() / LOCK_FILE))
    lock.setStaleLockTime(0)  # never stale by age; a dead owner is still detected
    if not lock.tryLock(0):
        deadline = time.monotonic() + STARTUP_WAIT_S
        while time.monotonic() < deadline:
            if arg is None or send_to_daemon(arg):
                return

            time.sleep(0.1)

        notify_error("Snap is starting but not responding. Try again.")
        sys.exit(1)

    sys.exit(run_daemon(arg, lock))


def run_daemon(first_action: str | None, lock: QLockFile) -> int:
    """Run the daemon until it quits and return its exit code.

    ``first_action`` is performed once the daemon is up.
    """

    os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia*=false")  # quiet ffmpeg chatter
    app = QApplication(sys.argv)
    app.setApplicationName("Snap")
    app.setQuitOnLastWindowClosed(False)  # runs in the background
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    daemon = Daemon(app)
    if not daemon.listen():
        notify_error(f"Could not start: {daemon.server.errorString()}")
        return 1

    log.info("Daemon %s started (pid %d)", VERSION, os.getpid())
    for warning in config.WARNINGS:
        log.warning("Config: %s", warning)

    if config.WARNINGS:
        notify_error(f"Some settings in {config.config_path()} were ignored; see the log.")

    if first_action:
        QTimer.singleShot(0, lambda: daemon.dispatch(first_action))

    code = app.exec()
    lock.unlock()
    log.info("Daemon stopped")
    return code


def send_to_daemon(action: str) -> bool:
    """Forward ``action`` to a running daemon. False if none is listening."""

    sock = QLocalSocket()
    sock.connectToServer(SOCKET_NAME)
    if not sock.waitForConnected(300):
        return False

    sock.write(action.encode() + b"\n")
    sock.waitForBytesWritten(300)
    sock.disconnectFromServer()
    return True


def parse_action(raw: bytes) -> str | None:
    """Validate one IPC line: the action name, or None if it is not a known action."""

    if len(raw) > MAX_ACTION_LEN:
        return None

    try:
        action = raw.decode("ascii").strip()
    except UnicodeDecodeError:
        return None

    return action if action in ACTIONS else None


def setup_logging():
    """Log to ``<state dir>/snap.log`` (rotated) and to stderr."""

    handlers: list[logging.Handler] = [logging.StreamHandler()]
    try:
        handlers.append(logging.handlers.RotatingFileHandler(
            state.state_dir() / LOG_FILE, maxBytes=1_000_000, backupCount=2, encoding="utf-8"))
    except OSError as e:
        print(f"snap: logging to stderr only: {e}", file=sys.stderr)

    logging.basicConfig(level=config.CONFIG["daemon"]["log_level"], handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def notify_error(msg: str):
    """Show an error to the user as a desktop notification (never a dialog) and log it."""

    log.error(msg)
    try:
        subprocess.Popen(["notify-send", "-a", "Snap", "-i", "dialog-error", "Snap", msg])
    except OSError as e:
        log.warning("notify-send failed: %s", e)


class Daemon:
    """The background process: receives actions and runs the capture/recording flows.

    States: idle, toolbar open, selecting (overlay shown), recording. Rules:
    - while selecting, new actions are ignored (except quit);
    - the toolbar is non-modal; capture shortcuts close it first unless debug is on;
    - while recording, ``toolbar`` stops the recording.
    """

    def __init__(self, app: QApplication):
        """Create the daemon with preferences loaded from disk. Call ``listen()`` next."""

        self.app = app
        self.prefs = state.load_prefs()
        self.server = QLocalServer()
        self.preview: Preview | None = None
        self.toolbar: Toolbar | None = None
        self.overlay: SelectionOverlay | None = None
        self.recorder: Recorder | None = None
        self.indicator: RecordingIndicator | None = None

    def listen(self) -> bool:
        """Start accepting actions on the local socket. False on failure."""

        QLocalServer.removeServer(SOCKET_NAME)  # stale socket from a crashed daemon
        if not self.server.listen(SOCKET_NAME):
            return False

        self.server.newConnection.connect(self._on_connection)
        return True

    def _on_connection(self):
        """Read action lines from a client connection."""

        conn = self.server.nextPendingConnection()

        def read():
            while conn.canReadLine():
                raw = bytes(conn.readLine())
                action = parse_action(raw)
                if action is None:
                    log.warning("Ignoring invalid action %r", raw[:MAX_ACTION_LEN])
                else:
                    self.dispatch(action)

        def closed():
            read()  # anything that arrived together with the disconnect
            conn.readyRead.disconnect(read)  # no reads after deletion
            conn.deleteLater()

        conn.readyRead.connect(read)
        conn.disconnected.connect(closed)

    # --- dispatch ---------------------------------------------------------

    def dispatch(self, action: str):
        """Run ``action`` (a key of ACTIONS) according to the state rules above."""

        if self.recorder is not None and action == "toolbar":
            self._safely(self.stop_recording)
            return

        if self.overlay is not None and action != "quit":
            return

        handler = ACTIONS[action]
        if self.toolbar is not None and action in CAPTURE_ACTIONS and not self.prefs["debug"]:
            self.toolbar.dismiss()
            QTimer.singleShot(HIDE_DELAY_MS, lambda: self._safely(lambda: handler(self)))
            return

        self._safely(lambda: handler(self))

    def _safely(self, fn):
        """Run one step of an action. The daemon's only broad except: report, never crash."""

        try:
            fn()
        except Exception as e:  # noqa: BLE001 — the action boundary (docs/CONTRIBUTING.md)
            log.exception("Action failed")
            self.overlay = None
            notify_error(str(e) or type(e).__name__)

    # --- actions ----------------------------------------------------------

    def capture_full(self):
        """Ctrl+Shift+1: the whole desktop."""

        self._close_preview()
        self._deliver(self._grab(self.prefs["pointer"]))

    def capture_window(self):
        """Ctrl+Shift+2: pick a window."""

        self.select("window", record=False)

    def capture_area(self):
        """Ctrl+Shift+3: drag an area."""

        self.select("area", record=False)

    def capture_repeat(self):
        """Ctrl+Shift+4: the last selected area again (or pick one if there is none)."""

        last = state.load_last_area()
        if last is None:
            self.capture_area()
            return

        self._close_preview()
        img = capture.crop(self._grab(self.prefs["pointer"]), last)
        if img is None:
            notify_error("The last area is no longer on screen.")
            return

        self._deliver(img)

    def toggle_toolbar(self):
        """Ctrl+Shift+5: open the toolbar, or close it if it is open."""

        if self.toolbar is not None:
            self.toolbar.dismiss()
            return

        self._close_preview()
        self.toolbar = Toolbar(self.prefs)
        self.toolbar.pref_changed.connect(self.set_pref)
        self.toolbar.run.connect(lambda mode: QTimer.singleShot(
            HIDE_DELAY_MS, lambda: self._safely(lambda: self.run_mode(mode))))
        self.toolbar.destroyed.connect(lambda: setattr(self, "toolbar", None))
        self.toolbar.popup()

    def quit(self):
        """Stop the daemon, finishing a running recording first."""

        if self.recorder is None:
            self.app.quit()
            return

        self.recorder.on_finished = lambda _path: self.app.quit()
        self.recorder.on_error = lambda _msg: self.app.quit()
        self.stop_recording()

    # --- toolbar ----------------------------------------------------------

    def run_mode(self, mode: str):
        """Run a toolbar mode, e.g. "capture-area" or "record-full"."""

        kind, target = mode.split("-")
        record = kind == "record"
        if target == "full":
            if record:
                self.record_screen()
            else:
                self.capture_full()

            return

        initial = None
        if target == "area" and self.prefs["remember"]:
            initial = state.load_last_area()

        self.select(target, record=record, initial=initial)

    def set_pref(self, key: str, value):
        """Change and persist one preference (the daemon owns them). Invalid changes are logged."""

        if not state.is_valid_pref(key, value):
            log.warning("Rejected preference %s=%r", key, value)
            return

        self.prefs[key] = value
        state.save_prefs(self.prefs)

    # --- selection --------------------------------------------------------

    def select(self, mode: str, record: bool, initial: capture.Rect | None = None):
        """Freeze the screen, let the user choose an area/window, then capture or record it."""

        self._close_preview()
        img = self._grab(pointer=False)
        found = windows.list_windows()
        self.overlay = SelectionOverlay(QPixmap.fromImage(capture.to_qimage(img)),
                                        [r for _, r in found], mode, initial,
                                        "Record" if record else "Capture")

        def chosen(rect: capture.Rect, chosen_mode: str):
            self.overlay = None
            if chosen_mode == "area":
                state.save_last_area(rect)

            if record:
                self._safely(lambda: self.start_recording(rect))
                return

            if chosen_mode == "window":
                # The window's own pixels, so windows lying on top are not included.
                wid = next(w for w, r in found if r == rect)
                part = windows.window_image(wid, rect) or capture.crop(img, rect)
                if part is not None:
                    self._safely(lambda: self._deliver(capture.add_shadow(part)))

                return

            part = capture.crop(img, rect)
            if part is not None:
                self._safely(lambda: self._deliver(part))

        self.overlay.selected.connect(chosen)
        self.overlay.cancelled.connect(lambda: setattr(self, "overlay", None))
        self.overlay.start()

    # --- recording --------------------------------------------------------

    def record_screen(self):
        """Record the monitor under the cursor."""

        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        g, dpr = screen.geometry(), screen.devicePixelRatio()
        self.start_recording((round(g.x() * dpr), round(g.y() * dpr),
                              round(g.width() * dpr), round(g.height() * dpr)))

    def start_recording(self, rect: capture.Rect):
        """Start recording ``rect`` (clamped to the desktop) and show the indicator.

        Raises:
            recorder.RecorderError: if ffmpeg cannot be started.
        """

        screen = QGuiApplication.primaryScreen().virtualGeometry()
        dpr = QGuiApplication.primaryScreen().devicePixelRatio()
        rect = capture.clamp(rect, round(screen.width() * dpr), round(screen.height() * dpr))
        if rect is None or rect[2] < 16 or rect[3] < 16:
            notify_error("The area is too small to record.")
            return

        self._close_preview()
        fmt = self.prefs["record_format"]
        path = capture.unique_path(capture.output_dir(), capture.RECORDING_PREFIX, fmt)
        self.recorder = Recorder(rect, path, fmt, self.prefs["record_audio"],
                                 self.prefs["pointer"], self._recording_done,
                                 self._recording_failed)
        self.indicator = RecordingIndicator(self.recorder, self.stop_recording)
        self.indicator.start()

    def stop_recording(self):
        """Ask the recorder to finish and hide the indicator."""

        if self.recorder is not None:
            self.recorder.stop()

        if self.indicator is not None:
            self.indicator.close()
            self.indicator = None

    def _recording_done(self, path):
        """Put the file on the clipboard and show it in the preview."""

        rect = self.recorder.rect
        self.recorder = None
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(path))])
        QGuiApplication.clipboard().setMimeData(mime)
        if self.prefs["thumbnail"]:
            # The recorded region as it looks now is a good stand-in for the last frame.
            frame = capture.crop(self._grab(pointer=False), rect)
            if frame is not None:
                self._show_preview(Preview(capture.to_qimage(frame), path, video=True))

    def _recording_failed(self, message: str):
        """Report a failed recording."""

        self.recorder = None
        self.stop_recording()
        notify_error(f"Recording failed: {message}")

    # --- output -----------------------------------------------------------

    def _deliver(self, img):
        """Copy a screenshot to the clipboard, save it and show the thumbnail.

        The clipboard is set first, so the image is available even if saving fails.
        """

        qimg = capture.to_qimage(img)
        QGuiApplication.clipboard().setImage(qimg)
        try:
            path = capture.save_png(img)
        except OSError as e:
            notify_error(f"Could not save the screenshot (it is on the clipboard): {e}")
            return

        log.info("Saved %s", path)
        if self.prefs["thumbnail"]:
            self._show_preview(Preview(qimg, path))

    def _show_preview(self, preview: Preview):
        """Replace any current preview with ``preview``."""

        self._close_preview()
        self.preview = preview
        preview.destroyed.connect(lambda: setattr(self, "preview", None))
        preview.popup()

    def _close_preview(self):
        """Close the current preview immediately so it can't end up in a capture."""

        if self.preview is not None:
            self.preview.close()
            self.preview = None

        self.app.processEvents()

    def _grab(self, pointer: bool):
        """Screenshot of the whole desktop, with the mouse pointer if asked."""

        img = capture.grab_all_screens()
        if pointer:
            capture.draw_pointer(img, windows.cursor_image())

        return img


# IPC action → Daemon method. Kept last, as the routing table of the program.
ACTIONS = {
    "full": Daemon.capture_full,
    "window": Daemon.capture_window,
    "area": Daemon.capture_area,
    "repeat": Daemon.capture_repeat,
    "toolbar": Daemon.toggle_toolbar,
    "quit": Daemon.quit,
}

if __name__ == "__main__":
    main()
