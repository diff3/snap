#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Test setup: import the modules from the project root, isolated from the user's files.

XDG_CONFIG_HOME and XDG_STATE_HOME point at an empty temporary directory before any
Snap module is imported, so the user's config.toml and state never affect a test.
"""

import os
import sys
import tempfile
from pathlib import Path

_isolated = tempfile.mkdtemp(prefix="snap-tests-")
os.environ["XDG_CONFIG_HOME"] = str(Path(_isolated) / "config")
os.environ["XDG_STATE_HOME"] = str(Path(_isolated) / "state")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
