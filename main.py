#!/usr/bin/env python3
"""Snap – entry point.

Usage:
  main.py                     run the background daemon
  main.py <action>            trigger an action (starts the daemon if needed)
                              full | area | window | repeat | menu | quit
  main.py install-shortcuts   register Ctrl+Shift+1..5 in Cinnamon
  main.py uninstall-shortcuts remove them again
"""

import os
import signal
import subprocess
import sys

from PySide6.QtCore import QRect, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

import capture
import clipboard
import shortcuts
import windows
from palette import Command, Palette
from preview import Countdown, Preview
from selection import SelectionOverlay

SOCKET_NAME = f"snap-{os.getuid()}"
TIMER_SECONDS = 5

COMMANDS = [
    Command("full", "Capture Entire Screen", "Ctrl+Shift+1", "video-display", "screenshot all"),
    Command("area", "Capture Selected Area", "Ctrl+Shift+2", "edit-select-all", "region crop"),
    Command("window", "Capture Window", "Ctrl+Shift+3", "window-new", "app"),
    Command("repeat", "Repeat Last Area", "Ctrl+Shift+4", "view-refresh", "again previous"),
    Command("full-timer", f"Capture Entire Screen in {TIMER_SECONDS} Seconds", "",
            "alarm-symbolic", "timer delay"),
    Command("area-timer", f"Capture Selected Area in {TIMER_SECONDS} Seconds", "",
            "alarm-symbolic", "timer delay region"),
    Command("window-timer", f"Capture Window in {TIMER_SECONDS} Seconds", "",
            "alarm-symbolic", "timer delay"),
    Command("open-last", "Open Last Screenshot", "", "image-x-generic", "show view"),
    Command("open-folder", "Show Screenshots Folder", "", "folder-pictures", "pictures files"),
    Command("quit", "Quit Snap", "", "application-exit", "exit stop"),
]
ACTIONS = {c.id for c in COMMANDS} | {"menu"}


def notify_error(msg: str) -> None:
    """Report an error without a modal dialog: desktop notification, else stderr."""
    print(f"snap: {msg}", file=sys.stderr)
    try:
        subprocess.Popen(["notify-send", "-a", "Snap", "-i", "dialog-error",
                          "Screenshot failed", msg])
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
        self.busy = False  # an overlay, menu or countdown is active
        self.active = None  # keeps that window referenced so Python doesn't GC it
        self.last_path = None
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
        if self.busy and action != "quit":
            return
        handlers = {
            "full": lambda: self.capture_full(),
            "area": lambda: self.select("area"),
            "window": lambda: self.select("window"),
            "repeat": self.capture_repeat,
            "full-timer": lambda: self.after_countdown(self.capture_full),
            "area-timer": lambda: self.select("area", delay=True),
            "window-timer": lambda: self.select("window", delay=True),
            "open-last": self.open_last,
            "open-folder": lambda: self._open(capture.pictures_dir()),
            "menu": self.show_menu,
            "quit": self.app.quit,
        }
        handler = handlers.get(action)
        if handler is None:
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

    def _open(self, path):
        subprocess.Popen(["xdg-open", str(path)], start_new_session=True)

    def _guard(self, fn):
        """Run fn, reporting errors as notifications."""
        try:
            fn()
        except Exception as e:
            notify_error(str(e))

    def after_countdown(self, fn):
        self._close_preview()
        self.busy = True

        def done():
            self.busy = False
            self._guard(fn)
        self.active = Countdown(TIMER_SECONDS, done)
        self.active.start()

    # --- actions ----------------------------------------------------------

    def capture_full(self):
        self._close_preview()
        self._deliver(capture.grab_all_screens())

    def capture_repeat(self):
        last = capture.load_last_area()
        if last is None:  # nothing to repeat yet: behave like Ctrl+Shift+2
            self.select("area")
            return
        self._close_preview()
        img = capture.crop(capture.grab_all_screens(), *last)
        if img is None:
            notify_error("The last area is no longer on screen.")
            return
        self._deliver(img)

    def select(self, mode: str, delay: bool = False):
        """Freeze the screen and let the user pick an area or a window.

        With delay, the region is chosen now and captured fresh after a countdown
        (like the macOS timer option).
        """
        self._close_preview()
        img = capture.grab_all_screens()
        try:
            wins = [QRect(*r) for r in windows.list_windows()]
        except Exception:
            wins = []  # window mode unavailable; area still works
        self.busy = True
        overlay = self.active = SelectionOverlay(QPixmap.fromImage(capture.to_qimage(img)), wins, mode)

        def chosen(rect: QRect, chosen_mode: str):
            self.busy = False
            r = rect_tuple(rect)
            if chosen_mode == "area":
                capture.save_last_area(r)

            def shoot(source):
                part = capture.crop(source, *r)
                if part is None:
                    return
                self._deliver(capture.add_shadow(part) if chosen_mode == "window" else part)

            if delay:
                self.after_countdown(lambda: shoot(capture.grab_all_screens()))
            else:
                self._guard(lambda: shoot(img))

        def cancelled():
            self.busy = False

        overlay.selected.connect(chosen)
        overlay.cancelled.connect(cancelled)
        overlay.start()

    def open_last(self):
        if self.last_path and self.last_path.exists():
            self._open(self.last_path)
            return
        shots = sorted(capture.pictures_dir().glob("Screenshot_*.png"),
                       key=lambda p: p.stat().st_mtime)
        if shots:
            self._open(shots[-1])

    def show_menu(self):
        self._close_preview()
        self.busy = True
        menu = self.active = Palette(COMMANDS)

        def triggered(cmd_id):
            # Let the menu disappear from the screen before capturing.
            QTimer.singleShot(150, lambda: self.dispatch(cmd_id))

        menu.triggered.connect(triggered)
        menu.destroyed.connect(lambda: setattr(self, "busy", False))
        menu.popup()

    def _deliver(self, img):
        """Save, copy to clipboard and show the floating preview."""
        qimg = capture.to_qimage(img)
        clipboard.copy_image(qimg)
        try:
            path = capture.save(img)
        except OSError as e:
            notify_error(f"Could not save screenshot (copied to clipboard): {e}")
            return
        self.last_path = path
        self.preview = Preview(qimg, path)
        self.preview.destroyed.connect(lambda: setattr(self, "preview", None))
        self.preview.popup()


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
