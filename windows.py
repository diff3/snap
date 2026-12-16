"""List visible top-level windows (X11, EWMH) for window capture."""

from Xlib import X, display

SKIP_TYPES = {"_NET_WM_WINDOW_TYPE_DOCK", "_NET_WM_WINDOW_TYPE_DESKTOP"}


def list_windows() -> list[tuple[int, int, int, int]]:
    """Return (x, y, w, h) of visible windows in root coordinates, topmost first.

    Rects include the WM decoration (_NET_FRAME_EXTENTS) and exclude the
    invisible shadow margin of client-side-decorated windows (_GTK_FRAME_EXTENTS).
    """
    d = display.Display()
    try:
        root = d.screen().root
        atom = d.intern_atom

        def prop(win, name):
            p = win.get_full_property(atom(name), X.AnyPropertyType)
            return list(p.value) if p else []

        hidden = atom("_NET_WM_STATE_HIDDEN")
        skip_types = {atom(n) for n in SKIP_TYPES}
        current = (prop(root, "_NET_CURRENT_DESKTOP") or [0])[0]

        rects = []
        for wid in reversed(prop(root, "_NET_CLIENT_LIST_STACKING")):
            w = d.create_resource_object("window", wid)
            try:
                if hidden in prop(w, "_NET_WM_STATE"):
                    continue
                if skip_types & set(prop(w, "_NET_WM_WINDOW_TYPE")):
                    continue
                desk = prop(w, "_NET_WM_DESKTOP")
                if desk and desk[0] not in (current, 0xFFFFFFFF):
                    continue
                g = w.get_geometry()
                pos = root.translate_coords(w, 0, 0)
                x, y, ww, hh = pos.x, pos.y, g.width, g.height
                fl, fr, ft, fb = prop(w, "_NET_FRAME_EXTENTS") or [0, 0, 0, 0]
                gl, gr, gt, gb = prop(w, "_GTK_FRAME_EXTENTS") or [0, 0, 0, 0]
                x, y = x - fl + gl, y - ft + gt
                ww, hh = ww + fl + fr - gl - gr, hh + ft + fb - gt - gb
                if ww > 1 and hh > 1:
                    rects.append((x, y, ww, hh))
            except Exception:  # window vanished while we were looking
                continue
        return rects
    finally:
        d.close()


def cursor_image():
    """Current mouse pointer as (PIL RGBA image, x, y) of its top-left corner, or None."""
    from PIL import Image
    d = display.Display()
    try:
        d.xfixes_query_version()  # required before other XFIXES requests
        c = d.xfixes_get_cursor_image(d.screen().root)
        data = b"".join(int(p & 0xFFFFFFFF).to_bytes(4, "little") for p in c.cursor_image)
        img = Image.frombytes("RGBA", (c.width, c.height), data, "raw", "BGRa")
        return img, c.x - c.xhot, c.y - c.yhot
    except Exception:
        return None
    finally:
        d.close()
