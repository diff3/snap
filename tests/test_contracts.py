#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Small pure contracts: IPC parsing, ffmpeg arguments, window frame geometry."""

from pathlib import Path

import main
import recorder
import windows


def test_parse_action_accepts_known_actions():
    """Known actions with or without the newline are accepted."""

    assert main.parse_action(b"full\n") == "full"
    assert main.parse_action(b"toolbar") == "toolbar"


def test_parse_action_rejects_everything_else():
    """Unknown, non-ASCII and oversized input is rejected."""

    assert main.parse_action(b"rm -rf\n") is None
    assert main.parse_action("fülł".encode()) is None
    assert main.parse_action(b"full" * 100) is None


def test_ffmpeg_args_video_only():
    """Without audio: x11grab of the rectangle, no audio stream."""

    args = recorder.ffmpeg_args((10, 20, 640, 480), Path("/tmp/x.mp4"), "mp4", None, True, ":0")
    assert args[args.index("-video_size") + 1] == "640x480"
    assert args[args.index("-i") + 1] == ":0+10,20"
    assert "-an" in args and "pulse" not in args
    assert args[-1] == "/tmp/x.mp4"


def test_ffmpeg_args_with_audio_and_ogg():
    """With audio: a pulse input and the format's audio codec; pointer off."""

    args = recorder.ffmpeg_args((0, 0, 100, 100), Path("o.ogg"), "ogg", "sink.monitor",
                                False, ":1")
    assert args[args.index("-draw_mouse") + 1] == "0"
    assert ["-f", "pulse", "-i", "sink.monitor"] == args[args.index("pulse") - 1:
                                                         args.index("pulse") + 3]
    assert "libtheora" in args and "libvorbis" in args and "-an" not in args


def test_outer_rect_adds_frame_and_removes_csd_shadow():
    """WM frame extents grow the rectangle; GTK CSD shadow extents shrink it."""

    assert windows.outer_rect((100, 100, 400, 300), [], []) == (100, 100, 400, 300)
    assert windows.outer_rect((100, 130, 400, 300), [1, 1, 30, 1], []) == (99, 100, 402, 331)
    assert windows.outer_rect((50, 50, 440, 340), [], [20, 20, 20, 20]) == (70, 70, 400, 300)
