"""Strict GPU runtime selection for local YuNet facecam detection."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np


class FacecamGPUUnavailable(RuntimeError):
    """A physical GPU exists, but DirectML inference is not ready."""


@lru_cache(maxsize=1)
def has_physical_gpu() -> bool:
    """Detect a physical display adapter without relying on CUDA-enabled OpenCV."""
    if os.name == "nt":
        powershell = shutil.which("powershell.exe") or shutil.which("powershell")
        if powershell:
            query = (
                "$a=Get-CimInstance Win32_VideoController -ErrorAction Stop | "
                "Where-Object { $_.PNPDeviceID -match '^PCI\\\\VEN_' -and "
                "$_.Name -notmatch 'Microsoft Basic Display|Remote Display|Indirect Display' }; "
                "if($a){'GPU'}"
            )
            try:
                result = subprocess.run(
                    [powershell, "-NoProfile", "-NonInteractive", "-Command", query],
                    capture_output=True, text=True, timeout=8, check=False,
                )
                if result.returncode == 0:
                    return "GPU" in (result.stdout or "")
            except (OSError, subprocess.TimeoutExpired):
                pass
        return bool(shutil.which("nvidia-smi"))
    if Path("/sys/class/drm").exists():
        for vendor_file in Path("/sys/class/drm").glob("card*/device/vendor"):
            try:
                vendor = vendor_file.read_text(encoding="ascii").strip().lower()
                if vendor not in {"0x0000", "0x1414"}:
                    return True
            except OSError:
                continue
    return bool(shutil.which("nvidia-smi"))


def gpu_runtime_python(source_dir: str | Path) -> Path | None:
    """Return the app-private DirectML helper interpreter, if installed."""
    configured = os.environ.get("STREAMSNIP_FACECAM_GPU_PYTHON", "").strip()
    candidates = []
    if configured:
        candidates.append(Path(configured))
    source = Path(source_dir).resolve()
    app_root = source.parent
    candidates.extend((
        app_root / "facecam-runtime" / "Scripts" / "python.exe",
        app_root / "facecam-runtime" / "python.exe",
    ))
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None


def _worker_command(python: Path, source_dir: Path, model_path: Path, *args: str) -> list[str]:
    worker = source_dir / "facecam_gpu_worker.py"
    if not worker.is_file():
        raise FacecamGPUUnavailable("The DirectML facecam worker is missing. Repair StreamSnip AI.")
    return [str(python), str(worker), "--model", str(model_path), *args]


def probe_directml_runtime(python: str | Path, source_dir: str | Path, model_path: str | Path) -> dict:
    """Run a real DirectML session and inference; never accept CPU provider initialization."""
    source = Path(source_dir).resolve()
    model = Path(model_path).resolve()
    command = _worker_command(Path(python).resolve(), source, model, "--probe")
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=45, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise FacecamGPUUnavailable(f"Could not start the DirectML facecam runtime: {exc}") from exc
    output = (result.stdout or "").strip().splitlines()
    payload = None
    if output:
        try:
            payload = json.loads(output[-1])
        except json.JSONDecodeError:
            payload = None
    if result.returncode != 0 or not isinstance(payload, dict) or payload.get("ok") is not True or payload.get("provider") != "DirectML":
        detail = payload.get("error") if isinstance(payload, dict) else ""
        detail = detail or (result.stderr or "").strip() or "DirectML session/inference probe failed."
        raise FacecamGPUUnavailable(str(detail)[:500])
    return payload


def run_directml_batch(images: list[np.ndarray], model_path: str | Path, source_dir: str | Path) -> list[list[list[float]]]:
    """Run every prepared BGR 320x320 frame on DirectML in one worker process."""
    if not images:
        return []
    source = Path(source_dir).resolve()
    model = Path(model_path).resolve()
    python = gpu_runtime_python(source)
    if python is None:
        raise FacecamGPUUnavailable(
            "A physical GPU is detected, but the DirectML facecam runtime is not installed. "
            "Run StreamSnip AI Setup/Repair; CPU fallback is disabled."
        )
    try:
        tensor = np.stack(images).astype(np.uint8, copy=False)
    except (ValueError, TypeError) as exc:
        raise ValueError("Facecam GPU batch must contain same-sized uint8 frames.") from exc
    if tensor.ndim != 4 or tensor.shape[1:] != (320, 320, 3):
        raise ValueError("Facecam GPU batch must be N x 320 x 320 x 3 BGR.")
    with tempfile.TemporaryDirectory(prefix="streamsnip-facecam-dml-") as folder:
        input_path = Path(folder) / "frames.npy"
        output_path = Path(folder) / "detections.json"
        np.save(input_path, tensor, allow_pickle=False)
        command = _worker_command(
            python, source, model, "--input", str(input_path), "--output", str(output_path)
        )
        try:
            result = subprocess.run(
                command, capture_output=True, text=True, timeout=120, check=False,
                cwd=str(source),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise FacecamGPUUnavailable(f"DirectML facecam inference could not run: {exc}") from exc
        payload = None
        if output_path.is_file():
            try:
                payload = json.loads(output_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                payload = None
        if result.returncode != 0 or not isinstance(payload, dict) or payload.get("ok") is not True:
            detail = payload.get("error") if isinstance(payload, dict) else ""
            detail = detail or (result.stderr or "").strip() or "DirectML facecam inference failed."
            raise FacecamGPUUnavailable(str(detail)[:500])
        detections = payload.get("detections")
        if not isinstance(detections, list) or len(detections) != len(images):
            raise FacecamGPUUnavailable("DirectML returned an incomplete facecam inference batch.")
        return detections
