from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SYNC_SCRIPT = ROOT / "scripts" / "sync_release_docs.py"


def _workspace(tmp_path: Path, site_html: str | None = None) -> tuple[Path, Path, Path]:
    root = tmp_path
    (root / "scripts").mkdir()
    (root / "docs").mkdir()
    script = root / "scripts" / "sync_release_docs.py"
    shutil.copyfile(SYNC_SCRIPT, script)
    readme = root / "README.md"
    readme.write_text(
        "**Current release: 4.3.39** | Windows 10/11 x64\n"
        "### What's new in 4.3.39\n"
        "- Historical release note stays attached to 4.3.39.\n",
        encoding="utf-8",
    )
    site = root / "docs" / "index.html"
    site.write_text(
        site_html
        if site_html is not None
        else (
            "<title>StreamSnip AI 4.3.39 | Windows AI Stream Clipping Studio</title>\n"
            '<meta property="og:title" content="StreamSnip AI 4.3.39 - Windows stream clipping studio">\n'
            "<span>VERSION 4.3.39</span>\n"
            "<h2>Install StreamSnip AI <em>4.3.39</em>.</h2>\n"
            "<p>RECENT INSTALLER UPDATES · 4.3.37–4.3.39</p>\n"
        ),
        encoding="utf-8",
    )
    return root, readme, site


def _run_sync(root: Path, release_version: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["RELEASE_VERSION"] = release_version
    return subprocess.run(
        [sys.executable, str(root / "scripts" / "sync_release_docs.py")],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_release_sync_updates_each_current_label_but_keeps_history(tmp_path: Path) -> None:
    root, readme_path, site_path = _workspace(tmp_path)

    result = _run_sync(root, "v4.3.40")

    assert result.returncode == 0, result.stderr
    readme = readme_path.read_text(encoding="utf-8")
    site = site_path.read_text(encoding="utf-8")
    assert "**Current release: 4.3.40**" in readme
    assert "### What's new in 4.3.39" in readme
    assert "<title>StreamSnip AI 4.3.40" in site
    assert 'og:title" content="StreamSnip AI 4.3.40' in site
    assert "VERSION 4.3.40" in site
    assert "Install StreamSnip AI <em>4.3.40</em>" in site
    assert "RECENT INSTALLER UPDATES · 4.3.37–4.3.39" in site


def test_release_sync_fails_closed_when_a_site_label_is_missing(tmp_path: Path) -> None:
    broken_site = (
        "<title>StreamSnip AI 4.3.39 | Windows AI Stream Clipping Studio</title>\n"
        "<span>VERSION 4.3.39</span>\n"
        "<h2>Install StreamSnip AI <em>4.3.39</em>.</h2>\n"
    )
    root, readme_path, site_path = _workspace(tmp_path, broken_site)
    original_readme = readme_path.read_text(encoding="utf-8")
    original_site = site_path.read_text(encoding="utf-8")

    result = _run_sync(root, "4.3.40")

    assert result.returncode != 0
    assert "social title" in result.stderr
    assert readme_path.read_text(encoding="utf-8") == original_readme
    assert site_path.read_text(encoding="utf-8") == original_site


def test_release_sync_rejects_prerelease_or_malformed_versions(tmp_path: Path) -> None:
    root, readme_path, site_path = _workspace(tmp_path)
    original_readme = readme_path.read_text(encoding="utf-8")
    original_site = site_path.read_text(encoding="utf-8")

    result = _run_sync(root, "v4.3.40-rc.1")

    assert result.returncode != 0
    assert readme_path.read_text(encoding="utf-8") == original_readme
    assert site_path.read_text(encoding="utf-8") == original_site
