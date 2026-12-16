#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Config loading and validation, and that the shipped defaults are valid."""

import config


def test_missing_file_gives_defaults(tmp_path):
    """No file: defaults and no warnings."""

    merged, warnings = config.load(tmp_path / "nope.toml")
    assert merged == config.DEFAULTS
    assert warnings == []


def test_valid_values_override_defaults(tmp_path):
    """Valid keys are applied; the rest keep their defaults."""

    path = tmp_path / "c.toml"
    path.write_text('[preview]\nthumb_max = 300\n[theme]\naccent = "#112233"\n')
    merged, warnings = config.load(path)
    assert warnings == []
    assert merged["preview"]["thumb_max"] == 300
    assert merged["preview"]["radius"] == config.DEFAULTS["preview"]["radius"]
    assert merged["theme"]["accent"] == "#112233"


def test_invalid_values_are_ignored_with_warnings(tmp_path):
    """Each bad value is reported and replaced by its default."""

    path = tmp_path / "c.toml"
    path.write_text('[preview]\nthumb_max = "big"\nnope = 1\n[recording]\nmp4_crf = 99\n'
                    '[theme]\naccent = "green"\n[unknown]\nx = 1\n'
                    '[capture]\nfolder_name = "../x"\n')
    merged, warnings = config.load(path)
    assert merged == config.DEFAULTS
    assert len(warnings) == 6


def test_unparsable_file_gives_defaults(tmp_path):
    """Broken TOML: defaults and one warning."""

    path = tmp_path / "c.toml"
    path.write_text("[preview\n")
    merged, warnings = config.load(path)
    assert merged == config.DEFAULTS
    assert len(warnings) == 1


def test_shipped_defaults_are_valid():
    """Every value in config/default.toml passes its own validation rules."""

    for section, values in config.DEFAULTS.items():
        for key, value in values.items():
            assert config.validate(section, key, value) is None, (section, key)
