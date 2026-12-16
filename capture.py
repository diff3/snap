#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Screen pixels and output files.

Owns grabbing the screen, cropping and decorating images, converting them for Qt,
and the output folder with its file naming. All rectangles are ``Rect`` =
(x, y, w, h) in screenshot pixels relative to the X root window.
"""

import subprocess
from datetime import datetime
from pathlib import Path

import mss
from PIL import Image, ImageFilter
from PySide6.QtGui import QImage

from config import CONFIG

Rect = tuple[int, int, int, int]

SCREENSHOT_PREFIX = "Screenshot"
RECORDING_PREFIX = "Screen Recording"

_cfg = CONFIG["capture"]
FOLDER_NAME = _cfg["folder_name"]

_MSS = getattr(mss, "MSS", None) or mss.mss  # mss >= 10 renamed the class


# --- screen and images -------------------------------------------------------

def grab_all_screens() -> Image.Image:
    """Capture the entire virtual desktop (all monitors) as an RGB image.

    Raises:
        mss.exception.ScreenShotError: if the X server cannot be read.
    """

    with _MSS() as sct:
        shot = sct.grab(sct.monitors[0])
        return Image.frombytes("RGB", shot.size, shot.rgb)


def draw_pointer(img: Image.Image, pointer: tuple[Image.Image, int, int] | None) -> None:
    """Composite the mouse pointer (RGBA image, x, y) onto ``img`` in place. None is a no-op."""

    if pointer is not None:
        cursor, x, y = pointer
        img.paste(cursor, (x, y), cursor)


def clamp(rect: Rect, width: int, height: int) -> Rect | None:
    """Intersect ``rect`` with a width×height screen. None if nothing is left."""

    x, y, w, h = rect
    left, top = max(0, x), max(0, y)
    right, bottom = min(width, x + w), min(height, y + h)
    if right - left < 1 or bottom - top < 1:
        return None

    return left, top, right - left, bottom - top


def crop(img: Image.Image, rect: Rect) -> Image.Image | None:
    """Crop ``rect`` out of ``img``, clamped to its bounds. None if nothing is left."""

    r = clamp(rect, img.width, img.height)
    if r is None:
        return None

    x, y, w, h = r
    return img.crop((x, y, x + w, y + h))


def add_shadow(img: Image.Image, blur: int = _cfg["window_shadow_blur"],
               offset: int = _cfg["window_shadow_offset"],
               opacity: int = _cfg["window_shadow_opacity"]) -> Image.Image:
    """Return ``img`` on a larger transparent RGBA canvas with a soft drop shadow."""

    pad = blur * 2
    canvas = Image.new("RGBA", (img.width + 2 * pad, img.height + 2 * pad), (0, 0, 0, 0))
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    shadow.paste((0, 0, 0, opacity),
                 (pad, pad + offset, pad + img.width, pad + offset + img.height))
    canvas = Image.alpha_composite(canvas, shadow.filter(ImageFilter.GaussianBlur(blur)))
    canvas.paste(img.convert("RGBA"), (pad, pad))
    return canvas


def to_qimage(img: Image.Image) -> QImage:
    """Convert an RGB or RGBA PIL image to a QImage that owns its own buffer."""

    if img.mode == "RGBA":
        data = img.tobytes("raw", "RGBA")
        qimg = QImage(data, img.width, img.height, img.width * 4, QImage.Format_RGBA8888)
    else:
        img = img.convert("RGB")
        data = img.tobytes("raw", "RGB")
        qimg = QImage(data, img.width, img.height, img.width * 3, QImage.Format_RGB888)

    return qimg.copy()  # detach from the Python bytes buffer


# --- output files ------------------------------------------------------------

def save_png(img: Image.Image) -> Path:
    """Save ``img`` as a new timestamped PNG in the output folder and return its path.

    Raises:
        OSError: if the folder or file cannot be written.
    """

    target = unique_path(output_dir(), SCREENSHOT_PREFIX, "png")
    img.save(target, "PNG")
    return target


def output_dir() -> Path:
    """Folder for screenshots and recordings: ``<XDG Pictures>/<FOLDER_NAME>``, created if needed.

    Falls back to ``~/Pictures`` when the XDG Pictures directory is not configured.

    Raises:
        OSError: if the folder cannot be created.
    """

    path = _xdg_pictures_dir() / FOLDER_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def unique_path(folder: Path, prefix: str, ext: str, now: datetime | None = None) -> Path:
    """``<prefix>_YYYY-MM-DD_HH-MM-SS.<ext>`` in ``folder``; ``_1``, ``_2``… on collision."""

    stem = (now or datetime.now()).strftime(f"{prefix}_%Y-%m-%d_%H-%M-%S")
    target = folder / f"{stem}.{ext}"
    n = 1
    while target.exists():
        target = folder / f"{stem}_{n}.{ext}"
        n += 1

    return target


def _xdg_pictures_dir() -> Path:
    """The user's XDG Pictures directory, or ``~/Pictures`` if it is not set."""

    try:
        out = subprocess.run(["xdg-user-dir", "PICTURES"], capture_output=True,
                             text=True, timeout=2).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        out = ""

    # xdg-user-dir answers $HOME when the directory is not configured.
    if out and Path(out) != Path.home():
        return Path(out)

    return Path.home() / "Pictures"
