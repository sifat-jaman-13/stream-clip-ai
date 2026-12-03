#!/usr/bin/env python3
"""Sync release version labels in README and the GitHub Pages landing page.

The release changelog remains authored with each release; this script only
updates version labels so it never invents feature descriptions.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = os.environ["RELEASE_VERSION"].removeprefix("v")
if not re.fullmatch(r"\d+\.\d+\.\d+", VERSION):
    raise SystemExit(f"Invalid release version: {VERSION!r}")

readme_path = ROOT / "README.md"
site_path = ROOT / "docs" / "index.html"
readme = readme_path.read_text(encoding="utf-8")
match = re.search(r"\*\*Current release: (\d+\.\d+\.\d+)\*\*", readme)
if not match:
    raise SystemExit("Could not find the current release version in README.md")
previous = match.group(1)
if previous == VERSION:
    print(f"Documentation already shows {VERSION}")
    raise SystemExit(0)

site = site_path.read_text(encoding="utf-8")
readme = readme.replace(previous, VERSION)
site = site.replace(previous, VERSION)
readme_path.write_text(readme, encoding="utf-8")
site_path.write_text(site, encoding="utf-8")
print(f"Updated README.md and docs/index.html: {previous} -> {VERSION}")
