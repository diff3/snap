"""Screen capture, file saving and image conversion helpers."""

import json
import os
import subprocess
from datetime import datetime
from pathlib import Path

import mss
from PIL import Image, ImageFilter
from PySide6.QtGui import QImage

_MSS = getattr(mss, "MSS", None) or mss.mss  # mss >= 10 renamed the class


def grab_all_screens() -> Image.Image:
    """Capture the entire virtual desktop (all monitors) as a PIL image."""
    with _MSS() as sct:
        shot = sct.grab(sct.monitors[0])
        return Image.frombytes("RGB", shot.size, shot.rgb)


def pictures_dir() -> Path:
    """Resolve the XDG Pictures directory, creating it if needed."""
    path = None
    try:
        out = subprocess.run(["xdg-user-dir", "PICTURES"], capture_output=True,
                             text=True, timeout=2).stdout.strip()
        # xdg-user-dir falls back to $HOME when PICTURES is unset; ignore that.
        if out and Path(out) != Path.home():
            path = Path(out)
    except (OSError, subprocess.SubprocessError):
        pass
    path = path or Path.home() / "Pictures"
    path.mkdir(parents=True, exist_ok=True)
    return path


def save(img: Image.Image) -> Path:
    """Save as PNG with a timestamped name, avoiding collisions."""
    folder = pictures_dir()
    stem = datetime.now().strftime("Screenshot_%Y-%m-%d_%H-%M-%S")
    target = folder / f"{stem}.png"
    n = 1
    while target.exists():
        target = folder / f"{stem}_{n}.png"
        n += 1
    img.save(target, "PNG")
    return target


def crop(img: Image.Image, x: int, y: int, w: int, h: int) -> Image.Image | None:
    """Crop, clamped to the image. Returns None if nothing is left."""
    l, t = max(0, x), max(0, y)
    r, b = min(img.width, x + w), min(img.height, y + h)
    if r - l < 1 or b - t < 1:
        return None
    return img.crop((l, t, r, b))


def add_shadow(img: Image.Image, blur: int = 24, offset: int = 10,
               opacity: int = 120) -> Image.Image:
    """Place the image on a transparent canvas with a soft drop shadow (macOS window style)."""
    pad = blur * 2
    canvas = Image.new("RGBA", (img.width + 2 * pad, img.height + 2 * pad), (0, 0, 0, 0))
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    shadow.paste((0, 0, 0, opacity), (pad, pad + offset, pad + img.width, pad + offset + img.height))
    canvas = Image.alpha_composite(canvas, shadow.filter(ImageFilter.GaussianBlur(blur)))
    canvas.paste(img.convert("RGBA"), (pad, pad))
    return canvas


# --- last selected area (for "repeat last area") ---------------------------

def _state_file() -> Path:
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    return base / "snap" / "last_area.json"


def save_last_area(rect: tuple[int, int, int, int]) -> None:
    try:
        f = _state_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(rect))
    except OSError:
        pass  # non-essential


def load_last_area() -> tuple[int, int, int, int] | None:
    try:
        return tuple(json.loads(_state_file().read_text()))
    except (OSError, ValueError, TypeError):
        return None


def to_qimage(img: Image.Image) -> QImage:
    """Convert a PIL image (RGB or RGBA) to a QImage that owns its own buffer."""
    if img.mode == "RGBA":
        data = img.tobytes("raw", "RGBA")
        qimg = QImage(data, img.width, img.height, img.width * 4, QImage.Format_RGBA8888)
    else:
        img = img.convert("RGB")
        data = img.tobytes("raw", "RGB")
        qimg = QImage(data, img.width, img.height, img.width * 3, QImage.Format_RGB888)
    return qimg.copy()  # detach from the Python bytes buffer
