#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""X11 queries: visible top-level windows (EWMH), a window's own pixels (Composite)
and the mouse pointer image (XFIXES).

Rectangles are (x, y, w, h) in root-window pixels, i.e. the same coordinates as a
full-desktop screenshot.
"""

import logging

from PIL import Image
from Xlib import X, display, error
from Xlib.ext import composite

log = logging.getLogger(__name__)

SKIP_TYPES = ("_NET_WM_WINDOW_TYPE_DOCK", "_NET_WM_WINDOW_TYPE_DESKTOP")
ALL_DESKTOPS = 0xFFFFFFFF


def list_windows() -> list[tuple[int, tuple[int, int, int, int]]]:
    """Visible windows on the current desktop as (window id, outer rect), topmost first.

    Panels and the desktop are skipped, as are minimized windows. A window that
    disappears while being inspected is skipped too.

    Raises:
        Xlib.error.DisplayError: if the X display cannot be opened.
    """

    d = display.Display()
    try:
        root = d.screen().root
        hidden = d.intern_atom("_NET_WM_STATE_HIDDEN")
        skip_types = {d.intern_atom(n) for n in SKIP_TYPES}
        current = (_prop(d, root, "_NET_CURRENT_DESKTOP") or [0])[0]

        found = []
        for wid in reversed(_prop(d, root, "_NET_CLIENT_LIST_STACKING")):
            w = d.create_resource_object("window", wid)
            try:
                if hidden in _prop(d, w, "_NET_WM_STATE"):
                    continue

                if skip_types & set(_prop(d, w, "_NET_WM_WINDOW_TYPE")):
                    continue

                desktop = _prop(d, w, "_NET_WM_DESKTOP")
                if desktop and desktop[0] not in (current, ALL_DESKTOPS):
                    continue

                geom = w.get_geometry()
                pos = root.translate_coords(w, 0, 0)
                rect = outer_rect((pos.x, pos.y, geom.width, geom.height),
                                  _prop(d, w, "_NET_FRAME_EXTENTS"),
                                  _prop(d, w, "_GTK_FRAME_EXTENTS"))
            except error.XError as e:  # the window vanished while we looked at it
                log.debug("Skipping window %#x: %s", wid, e)
                continue

            if rect[2] > 1 and rect[3] > 1:
                found.append((wid, rect))

        return found
    finally:
        d.close()


def outer_rect(client: tuple[int, int, int, int], frame: list[int],
               gtk: list[int]) -> tuple[int, int, int, int]:
    """Visible window rectangle from the client area and its EWMH extents.

    ``frame`` (_NET_FRAME_EXTENTS) is the WM decoration to add; ``gtk``
    (_GTK_FRAME_EXTENTS) is the invisible CSD shadow margin to remove. Each is
    [left, right, top, bottom] or empty when the property is absent.
    """

    x, y, w, h = client
    fl, fr, ft, fb = frame or (0, 0, 0, 0)
    gl, gr, gt, gb = gtk or (0, 0, 0, 0)
    return x - fl + gl, y - ft + gt, w + fl + fr - gl - gr, h + ft + fb - gt - gb


def window_image(wid: int, rect: tuple[int, int, int, int]) -> Image.Image | None:
    """The window's own pixels inside ``rect`` (root coordinates), even where other
    windows cover it, read from the compositor's off-screen copy.

    Returns None when that is not possible (no compositing manager, the window is
    gone); the caller then crops the screenshot instead.
    """

    try:
        d = display.Display()
    except error.DisplayError as e:
        log.warning("No X display for the window image: %s", e)
        return None

    try:
        if not d.has_extension("Composite"):
            return None

        composite.query_version(d)
        root = d.screen().root
        # The WM's frame (the child of root) holds the decorations as well.
        top = d.create_resource_object("window", wid)
        while (parent := top.query_tree().parent).id != root.id:
            top = parent

        geom = top.get_geometry()
        pos = root.translate_coords(top, 0, 0)
        x, y = max(0, rect[0] - pos.x), max(0, rect[1] - pos.y)
        w, h = min(rect[2], geom.width - x), min(rect[3], geom.height - y)
        if w <= 0 or h <= 0:
            return None

        pixmap = top.composite_name_window_pixmap()
        try:
            raw = pixmap.get_image(x, y, w, h, X.ZPixmap, 0xFFFFFFFF)
        finally:
            pixmap.free()

        if geom.depth == 32:  # premultiplied ARGB
            return Image.frombytes("RGBA", (w, h), raw.data, "raw", "BGRa")

        return Image.frombytes("RGB", (w, h), raw.data, "raw", "BGRX")
    except error.XError as e:
        log.warning("Could not read window %#x: %s", wid, e)
        return None
    finally:
        d.close()


def cursor_image() -> tuple[Image.Image, int, int] | None:
    """The mouse pointer as (RGBA image, x, y of its top-left corner), or None if unavailable."""

    try:
        d = display.Display()
    except error.DisplayError as e:
        log.warning("No X display for the pointer: %s", e)
        return None

    try:
        if not d.has_extension("XFIXES"):
            return None

        d.xfixes_query_version()  # required before any other XFIXES request
        c = d.xfixes_get_cursor_image(d.screen().root)
        # 32-bit premultiplied ARGB, one int per pixel.
        data = b"".join(int(p & 0xFFFFFFFF).to_bytes(4, "little") for p in c.cursor_image)
        img = Image.frombytes("RGBA", (c.width, c.height), data, "raw", "BGRa")
        return img, c.x - c.xhot, c.y - c.yhot
    except error.XError as e:
        log.warning("Could not read the pointer image: %s", e)
        return None
    finally:
        d.close()


def _prop(d: display.Display, win, name: str) -> list[int]:
    """Values of an X property as a list, or [] if the property is not set."""

    p = win.get_full_property(d.intern_atom(name), X.AnyPropertyType)
    return list(p.value) if p else []
