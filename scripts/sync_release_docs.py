#!/usr/bin/env python3
"""Sync only current-release labels in README and the GitHub Pages landing page.

Historical release notes and feature cards are deliberately left unchanged.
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
readme = readme.replace(
    f"**Current release: {previous}**",
    f"**Current release: {VERSION}**",
    1,
).replace(
    f"### What's new in {previous}",
    f"### What's new in {VERSION}",
    1,
)

# Update only page-wide current-version labels. Keep dated feature-card labels
# intact so a future release does not rewrite the history of this release.
site_patterns = [
    (f"StreamSnip AI {previous} discovers", f"StreamSnip AI {VERSION} discovers"),
    (f"StreamSnip AI {previous} - Windows stream clipping studio", f"StreamSnip AI {VERSION} - Windows stream clipping studio"),
    (f"<title>StreamSnip AI {previous} |", f"<title>StreamSnip AI {VERSION} |"),
    (f"VERSION {previous}", f"VERSION {VERSION}"),
    (f"STREAMSNIP AI / {previous}", f"STREAMSNIP AI / {VERSION}"),
    (f"StreamSnip AI {previous} release highlights", f"StreamSnip AI {VERSION} release highlights"),
    (f"Get StreamSnip AI {previous} for Windows", f"Get StreamSnip AI {VERSION} for Windows"),
]
for old, new in site_patterns:
    site = site.replace(old, new)

readme_path.write_text(readme, encoding="utf-8")
site_path.write_text(site, encoding="utf-8")
print(f"Updated current-release labels: {previous} -> {VERSION}")
