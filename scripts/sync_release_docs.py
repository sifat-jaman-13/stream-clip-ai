#!/usr/bin/env python3
"""Sync current release labels in README and the landing page.

Feature descriptions remain authored and reviewed with each release. This
script updates only the version labels that identify the currently installed
release; historical release notes are left intact.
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
site = site_path.read_text(encoding="utf-8")

readme_match = re.search(r"\*\*Current release: (\d+\.\d+\.\d+)\*\*", readme)
if not readme_match:
    raise SystemExit("Could not find the current release version in README.md")
readme = re.sub(
    r"(\*\*Current release: )\d+\.\d+\.\d+(\*\*)",
    rf"\g<1>{VERSION}\g<2>",
    readme,
    count=1,
)

# Update only explicit current-version labels. Do not rewrite the historical
# release summary or changelog references elsewhere on the page.
patterns = (
    (r'(<title>StreamSnip AI )\d+\.\d+\.\d+', rf"\g<1>{VERSION}"),
    (r'(<meta property="og:title" content="StreamSnip AI )\d+\.\d+\.\d+', rf"\g<1>{VERSION}"),
    (r'(VERSION )\d+\.\d+\.\d+', rf"\g<1>{VERSION}"),
    (r'(Install StreamSnip AI <em>)\d+\.\d+\.\d+(</em>)', rf"\g<1>{VERSION}\g<2>"),
)
for pattern, replacement in patterns:
    site = re.sub(pattern, replacement, site, count=1)

readme_path.write_text(readme, encoding="utf-8")
site_path.write_text(site, encoding="utf-8")
print(f"README and website current-version labels are now {VERSION}")
