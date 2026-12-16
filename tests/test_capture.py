#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Rectangle clamping, cropping, window shadows and output file naming."""

from datetime import datetime

from PIL import Image

import capture


def test_clamp_inside_is_unchanged():
    """A rectangle fully on screen is returned as is."""

    assert capture.clamp((10, 20, 30, 40), 100, 100) == (10, 20, 30, 40)


def test_clamp_cuts_at_the_edges():
    """Parts outside the screen are removed on every side."""

    assert capture.clamp((-10, -5, 50, 30), 100, 100) == (0, 0, 40, 25)
    assert capture.clamp((90, 95, 50, 50), 100, 100) == (90, 95, 10, 5)


def test_clamp_fully_outside_is_none():
    """Nothing left means None."""

    assert capture.clamp((200, 200, 10, 10), 100, 100) is None
    assert capture.clamp((10, 10, 0, 5), 100, 100) is None


def test_crop_returns_the_clamped_region():
    """crop() cuts the clamped rectangle out of the image."""

    img = Image.new("RGB", (100, 50))
    assert capture.crop(img, (80, 40, 50, 50)).size == (20, 10)
    assert capture.crop(img, (500, 500, 5, 5)) is None


def test_add_shadow_pads_and_adds_alpha():
    """The shadowed image is RGBA and padded by twice the blur on each side."""

    out = capture.add_shadow(Image.new("RGB", (30, 20), "white"), blur=5)
    assert out.mode == "RGBA"
    assert out.size == (30 + 20, 20 + 20)


def test_unique_path_avoids_collisions(tmp_path):
    """Existing files get _1, _2 … suffixes; the timestamp format is stable."""

    now = datetime(2026, 12, 15, 21, 45, 32)
    first = capture.unique_path(tmp_path, "Screenshot", "png", now)
    assert first.name == "Screenshot_2026-12-15_21-45-32.png"
    first.touch()
    second = capture.unique_path(tmp_path, "Screenshot", "png", now)
    assert second.name == "Screenshot_2026-12-15_21-45-32_1.png"
    second.touch()
    assert capture.unique_path(tmp_path, "Screenshot", "png", now).name.endswith("_2.png")


def test_draw_pointer_composites_in_place():
    """The pointer image is pasted at its position; None leaves the image untouched."""

    img = Image.new("RGB", (10, 10), "black")
    capture.draw_pointer(img, None)
    assert img.getpixel((5, 5)) == (0, 0, 0)
    capture.draw_pointer(img, (Image.new("RGBA", (2, 2), (255, 0, 0, 255)), 5, 5))
    assert img.getpixel((5, 5)) == (255, 0, 0)
