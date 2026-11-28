# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

# This is a Windows-only desktop deliverable. Keep WebView2/WinForms backends
# and their Windows runtime DLLs; do not bundle Android/macOS/Linux backends.
unsupported_platforms = (
    "webview.platforms.android",
    "webview.platforms.cocoa",
    "webview.platforms.gtk",
    "webview.platforms.qt",
)
hiddenimports = collect_submodules(
    "webview",
    filter=lambda name: not name.startswith(unsupported_platforms),
)
# The Android APK is not used by this Windows installer.
datas = [
    item for item in collect_data_files("webview")
    if not item[0].replace("\\", "/").endswith("pywebview-android.jar")
]
hiddenimports += [
    "webview.platforms.edgechromium",
    "webview.platforms.winforms",
    "clr_loader",
    "pythonnet",
    "uvicorn",
    "fastapi",
]

a = Analysis(
    ["desktop_shell.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter", "PyQt5", "PyQt6", "PySide2", "PySide6", "wx", "pytest", "_pytest",
        "webview.platforms.android", "webview.platforms.cocoa",
        "webview.platforms.gtk", "webview.platforms.qt",
    ],
    noarchive=False,
    optimize=1,
)
# pywebview's built-in hook appends the Android APK after the spec data list;
# remove that hook-provided payload because this installer targets Windows.
a.datas = [
    entry for entry in a.datas
    if "pywebview-android.jar" not in str(entry[0])
]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="StreamSnipAI",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=["assets/app-icon.ico"],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="StreamSnipAI",
)
