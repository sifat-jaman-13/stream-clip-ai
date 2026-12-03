#!/usr/bin/env python3
"""Sync current release labels in README and the landing page.

Release-specific feature descriptions are maintained with CHANGELOG.md and
reviewed in the release PR; this script only updates version labels and links.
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

readme = readme.replace(
    f"**Current release: {previous}**",
    f"**Current release: {VERSION}**",
    1,
)
site = site_path.read_text(encoding="utf-8")
site = site.replace(f"VERSION {previous}", f"VERSION {VERSION}")
site = site.replace(
    f"STREAMSNIP AI / {previous}",
    f"STREAMSNIP AI / {VERSION}",
)
site = site.replace(
    f"StreamSnip AI {previous} - Windows stream clipping studio",
    f"StreamSnip AI {VERSION} - Windows stream clipping studio",
)
site = site.replace(
    f"<title>StreamSnip AI {previous} |",
    f"<title>StreamSnip AI {VERSION} |",
)
site = site.replace(
    f"Get StreamSnip AI {previous} for Windows",
    f"Get StreamSnip AI {VERSION} for Windows",
)
readme_path.write_text(readme, encoding="utf-8")
site_path.write_text(site, encoding="utf-8")
print(f"Updated current release labels: {previous} -> {VERSION}")
