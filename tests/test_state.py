#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Loading and saving preferences and the last area, including corrupt files."""

import pytest

import state


@pytest.fixture(autouse=True)
def state_home(tmp_path, monkeypatch):
    """Every test gets its own empty state directory."""

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    return tmp_path / "snap"


def test_missing_prefs_give_defaults():
    """No file: the defaults."""

    assert state.load_prefs() == state.DEFAULT_PREFS


def test_prefs_round_trip():
    """Saved preferences load back unchanged."""

    prefs = dict(state.DEFAULT_PREFS, pointer=True, record_format="ogg")
    state.save_prefs(prefs)
    assert state.load_prefs() == prefs


def test_invalid_and_unknown_prefs_are_dropped(state_home):
    """Wrong types, unknown values and unknown keys fall back to defaults."""

    state_home.mkdir(parents=True)
    (state_home / state.PREFS_FILE).write_text(
        '{"pointer": "yes", "record_format": "avi", "timer": 5, "thumbnail": false}')
    prefs = state.load_prefs()
    assert prefs["pointer"] is False
    assert prefs["record_format"] == "mp4"
    assert prefs["thumbnail"] is False
    assert "timer" not in prefs


@pytest.mark.parametrize("content", ["not json", "[1, 2]", ""])
def test_corrupt_prefs_give_defaults(state_home, content):
    """A corrupt file never raises."""

    state_home.mkdir(parents=True)
    (state_home / state.PREFS_FILE).write_text(content)
    assert state.load_prefs() == state.DEFAULT_PREFS


def test_last_area_round_trip():
    """The last area is stored as four ints."""

    state.save_last_area((1, 2, 300, 400))
    assert state.load_last_area() == (1, 2, 300, 400)


@pytest.mark.parametrize("content", ['[1, 2, 3]', '[1, 2, 0, 5]', '["a", 2, 3, 4]', '{}', 'x'])
def test_invalid_last_area_is_none(state_home, content):
    """Malformed or empty areas are rejected."""

    state_home.mkdir(parents=True)
    (state_home / state.LAST_AREA_FILE).write_text(content)
    assert state.load_last_area() is None


def test_is_valid_pref():
    """Type and allowed values are both checked."""

    assert state.is_valid_pref("debug", True)
    assert not state.is_valid_pref("debug", 1)
    assert not state.is_valid_pref("record_format", "webm")
    assert not state.is_valid_pref("nope", True)
