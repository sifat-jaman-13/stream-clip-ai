# StreamSnip AI Versioning Policy

StreamSnip AI uses **Semantic Versioning (SemVer)** in the form `MAJOR.MINOR.PATCH`.

The current desktop application version is **4.3.41**. A version is chosen from the scope and compatibility impact of the change—not by automatically adding one to the previous number.

## When to change each number

| Version part | Increment when | Example from 4.3.41 |
| --- | --- | --- |
| **MAJOR** | A release introduces a breaking change to supported workflows, configuration/data formats, integrations, or compatibility that requires users to migrate or materially changes how the app must be operated. | `5.0.0` |
| **MINOR** | A release adds substantial, user-visible functionality while preserving existing supported workflows and compatibility. | `4.4.0` |
| **PATCH** | A release fixes defects, improves reliability/performance, tightens validation/security, or makes small compatible refinements without adding a substantial new capability. | `4.3.42` |

A major or minor release resets all lower-order numbers to zero. Do not use a major bump for an ordinary feature, or a minor bump for a collection of routine fixes.

## Changes that do not require an app version bump

- Documentation-only edits, README changes, website copy/layout updates, and screenshots.
- CI, test, or repository-maintenance changes that do not alter the shipped application.
- Website deployment corrections that do not change the desktop installer.

These changes should still be recorded where useful, but must not make the website claim that a new desktop build exists.

## Release consistency

For every desktop release, use one version across the canonical package metadata and all shipped/release surfaces:

1. `pyproject.toml` package version.
2. Runtime/About/health version exposed by the desktop application.
3. Installer product and file metadata.
4. Git tag and GitHub Release title.
5. Changelog entry and README current-release label.
6. Website hero, download section, and latest-release panel.

The version in the installer must identify the actual executable being distributed. Do not update only the website label or only one metadata file.

## Release decision checklist

Before assigning a version:

1. Compare the changes with the previous shipped release.
2. Decide whether the change is breaking, a substantial compatible feature, or a compatible fix/refinement.
3. Check whether the desktop application or installer actually changed. If not, do not bump the desktop version.
4. Update all applicable version surfaces together.
5. Build and test the installer, verify its embedded/runtime version, and verify the GitHub release assets and checksum.
6. Deploy the website from the same merged source state and verify its displayed version and download target.

Use the smallest version increment that accurately communicates the impact. Never bump a version merely to make it look newer.
