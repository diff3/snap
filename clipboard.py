"""Clipboard handling.

On X11 the clipboard content lives in the process that owns the selection,
so this must be called from the long-running daemon process to persist.
"""

from PySide6.QtGui import QGuiApplication, QImage


def copy_image(qimg: QImage) -> None:
    """Put an image on the system clipboard (served as image/png etc.)."""
    QGuiApplication.clipboard().setImage(qimg)
