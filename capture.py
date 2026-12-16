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


def grab_all_screens(pointer: bool = False) -> Image.Image:
    """Capture the entire virtual desktop (all monitors); optionally draw the mouse pointer."""
    with _MSS() as sct:
        shot = sct.grab(sct.monitors[0])
        img = Image.frombytes("RGB", shot.size, shot.rgb)
    if pointer:
        import windows  # X11 only; imported lazily
        cur = windows.cursor_image()
        if cur is not None:
            cimg, x, y = cur
            img.paste(cimg, (x, y), cimg)
    return img


def xdg_dir(name: str, fallback: str) -> Path:
    """Resolve an XDG user directory (PICTURES, VIDEOS…), creating it if needed."""
    path = None
    try:
        out = subprocess.run(["xdg-user-dir", name], capture_output=True,
                             text=True, timeout=2).stdout.strip()
        # xdg-user-dir falls back to $HOME when the dir is unset; ignore that.
        if out and Path(out) != Path.home():
            path = Path(out)
    except (OSError, subprocess.SubprocessError):
        pass
    path = path or Path.home() / fallback
    path.mkdir(parents=True, exist_ok=True)
    return path


def output_dir() -> Path:
    """Where screenshots and recordings go: <XDG Pictures>/Screenshots."""
    path = xdg_dir("PICTURES", "Pictures") / "Screenshots"
    path.mkdir(parents=True, exist_ok=True)
    return path


def unique_path(folder: Path, prefix: str, ext: str) -> Path:
    """Timestamped file name in folder, with a numeric suffix on collision."""
    stem = datetime.now().strftime(f"{prefix}_%Y-%m-%d_%H-%M-%S")
    target = folder / f"{stem}.{ext}"
    n = 1
    while target.exists():
        target = folder / f"{stem}_{n}.{ext}"
        n += 1
    return target


def save(img: Image.Image) -> Path:
    """Save as PNG with a timestamped name, avoiding collisions."""
    target = unique_path(output_dir(), "Screenshot", "png")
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

def _state_file(name: str) -> Path:
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    return base / "snap" / name


def _write_state(name: str, value) -> None:
    try:
        f = _state_file(name)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(value))
    except OSError:
        pass  # non-essential


def _read_state(name: str, default=None):
    try:
        return json.loads(_state_file(name).read_text())
    except (OSError, ValueError):
        return default


def save_last_area(rect: tuple[int, int, int, int]) -> None:
    _write_state("last_area.json", rect)


def load_last_area() -> tuple[int, int, int, int] | None:
    r = _read_state("last_area.json")
    return tuple(r) if isinstance(r, list) and len(r) == 4 else None


DEFAULT_PREFS = {
    "thumbnail": True,          # show floating thumbnail
    "remember": True,           # remember last selection (area mode)
    "pointer": False,           # show mouse pointer
    "record_format": "mp4",     # mp4 | ogg
    "record_audio": False,      # record system audio
    "debug": False,             # keep the toolbar visible for Ctrl+Shift+1–4
}


def load_prefs() -> dict:
    prefs = dict(DEFAULT_PREFS)
    stored = _read_state("prefs.json", {})
    if isinstance(stored, dict):
        prefs.update({k: v for k, v in stored.items() if k in DEFAULT_PREFS})
    return prefs


def save_prefs(prefs: dict) -> None:
    _write_state("prefs.json", prefs)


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
