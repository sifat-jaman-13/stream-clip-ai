#!/usr/bin/env python3
"""Update only the current release labels in README and the product website."""
from __future__ import annotations

import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = os.environ["RELEASE_VERSION"].removeprefix("v")
if not re.fullmatch(r"\d+\.\d+\.\d+", VERSION):
    raise SystemExit(f"Invalid release version: {VERSION!r}")


def replace_required(source: str, pattern: str, replacement: str, label: str) -> str:
    updated, count = re.subn(pattern, replacement, source, count=1)
    if count != 1:
        raise SystemExit(f"Could not find exactly one current-version label for {label}")
    return updated


readme_path = ROOT / "README.md"
site_path = ROOT / "docs" / "index.html"
readme = readme_path.read_text(encoding="utf-8")
site = site_path.read_text(encoding="utf-8")

readme = replace_required(
    readme,
    r"(\*\*Current release: )\d+\.\d+\.\d+(\*\*)",
    rf"\g<1>{VERSION}\g<2>",
    "README",
)
site_patterns = (
    (r'(<title>StreamSnip AI )\d+\.\d+\.\d+', rf"\g<1>{VERSION}", "page title"),
    (r'(<meta property="og:title" content="StreamSnip AI )\d+\.\d+\.\d+', rf"\g<1>{VERSION}", "social title"),
    (r'(VERSION )\d+\.\d+\.\d+', rf"\g<1>{VERSION}", "hero version"),
    (r'(Install StreamSnip AI <em>)\d+\.\d+\.\d+(</em>)', rf"\g<1>{VERSION}\g<2>", "install heading"),
)
for pattern, replacement, label in site_patterns:
    site = replace_required(site, pattern, replacement, label)

readme_path.write_text(readme, encoding="utf-8")
site_path.write_text(site, encoding="utf-8")
print(f"README and website current-version labels are now {VERSION}")
