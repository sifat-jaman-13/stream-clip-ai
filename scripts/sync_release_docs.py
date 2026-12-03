#!/usr/bin/env python3
"""Sync current release labels without rewriting historical feature notes."""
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

# Keep the latest documented feature section dated to the release it describes.
# Only update the site-wide current-version labels and the download CTA.
site = re.sub(
    r'(<meta name="description" content="StreamSnip AI )'
    + re.escape(previous),
    r'\g<1>' + VERSION,
    site,
    count=1,
)
site = site.replace(
    f"StreamSnip AI {previous} - Windows stream clipping studio",
    f"StreamSnip AI {VERSION} - Windows stream clipping studio",
    1,
)
site = site.replace(
    f"<title>StreamSnip AI {previous} |",
    f"<title>StreamSnip AI {VERSION} |",
    1,
)
site = site.replace(f"VERSION {previous}", f"VERSION {VERSION}", 1)
site = site.replace(
    f"STREAMSNIP AI / {previous}",
    f"STREAMSNIP AI / {VERSION}",
    1,
)
site = site.replace(
    f"Get StreamSnip AI {previous} for Windows",
    f"Get StreamSnip AI {VERSION} for Windows",
    1,
)

readme_path.write_text(readme, encoding="utf-8")
site_path.write_text(site, encoding="utf-8")
print(f"Updated current release labels: {previous} -> {VERSION}")
