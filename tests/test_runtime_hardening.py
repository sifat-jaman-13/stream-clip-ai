from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import autoclip


class WindowsBrowseDialogTests(unittest.TestCase):
    def test_windows_file_picker_uses_powershell_sta_without_tkinter(self):
        completed = subprocess.CompletedProcess(
            ["powershell.exe"], 0, stdout="C:\\Videos\\recording.mp4\r\n", stderr=""
        )
        with patch.object(autoclip.subprocess, "run", return_value=completed) as run_process:
            selected = autoclip._browse_windows_dialog(False, "powershell.exe")

        self.assertEqual(selected, "C:\\Videos\\recording.mp4")
        args, kwargs = run_process.call_args
        self.assertEqual(args[0][0], "powershell.exe")
        self.assertIn("-STA", args[0])
        self.assertIn("System.Windows.Forms.OpenFileDialog", args[0][-1])
        self.assertEqual(kwargs["creationflags"], getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.assertTrue(kwargs["capture_output"])
        self.assertEqual(kwargs["encoding"], "utf-8")

    def test_windows_dispatch_uses_native_picker_without_importing_tkinter(self):
        with patch.object(autoclip.os, "name", "nt"):
            with patch.object(autoclip, "_windows_powershell_executable", return_value="powershell.exe"):
                with patch.object(autoclip, "_browse_windows_dialog", return_value=r"C:\Media\vod.mp4") as picker:
                    selected = autoclip._browse_dialog(False)
        self.assertEqual(selected, r"C:\Media\vod.mp4")
        picker.assert_called_once_with(False, "powershell.exe")

    def test_windows_folder_picker_uses_folder_browser_dialog(self):
        completed = subprocess.CompletedProcess(["powershell.exe"], 0, stdout="D:\\StreamSnip\r\n", stderr="")
        with patch.object(autoclip.subprocess, "run", return_value=completed) as run_process:
            selected = autoclip._browse_windows_dialog(True, "powershell.exe")
        self.assertEqual(selected, "D:\\StreamSnip")
        self.assertIn("FolderBrowserDialog", run_process.call_args.args[0][-1])

    def test_windows_dialog_failure_is_not_silently_returned_as_cancel(self):
        completed = subprocess.CompletedProcess(
            ["powershell.exe"], 1, stdout="", stderr="Windows Forms unavailable"
        )
        with patch.object(autoclip.subprocess, "run", return_value=completed):
            with self.assertRaisesRegex(RuntimeError, "Windows Forms unavailable"):
                autoclip._browse_windows_dialog(False, "powershell.exe")

    def test_missing_dialog_runtime_reports_actionable_error(self):
        import builtins

        real_import = builtins.__import__

        def without_tkinter(name, *args, **kwargs):
            if name == "tkinter" or name.startswith("tkinter."):
                raise ImportError("Tk support is not installed")
            return real_import(name, *args, **kwargs)

        with patch.object(autoclip.os, "name", "posix"), patch("builtins.__import__", side_effect=without_tkinter):
            with self.assertRaisesRegex(RuntimeError, "file picker is unavailable"):
                autoclip._browse_dialog(False)


class SessionBootstrapHardeningTests(unittest.TestCase):
    def test_static_dashboard_never_injects_the_process_session_token(self):
        source = (Path(autoclip.__file__).read_text(encoding="utf-8"))
        self.assertNotIn('html.replace(\'window.__STREAMSNIP_TOKEN__', source)
        self.assertIn('same-origin app session required', source)
        self.assertIn('parsed_origin.netloc.lower() != request_host', source)


class ClipIndexInvalidationTests(unittest.TestCase):
    def test_clip_index_detects_external_file_replacement_when_folder_mtime_is_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "clips"
            output.mkdir()
            clip = output / "external_replacement.mp4"
            clip.write_bytes(b"a" * 100_000)
            folder_stamp = output.stat()

            with patch.object(autoclip, "OUT", output), patch.object(autoclip, "CORE", None):
                autoclip.invalidate_clip_cache()
                first = autoclip._clip_index()
                self.assertEqual(first[0]["size_mb"], 0.1)

                replacement = root / "replacement.mp4"
                replacement.write_bytes(b"b" * 300_000)
                os.replace(replacement, clip)
                os.utime(output, ns=(folder_stamp.st_atime_ns, folder_stamp.st_mtime_ns))

                second = autoclip._clip_index()

            self.assertEqual(second[0]["size_mb"], 0.3)


class RuntimeCleanupTests(unittest.TestCase):
    def test_instance_lock_can_be_reacquired_after_explicit_release(self):
        with tempfile.TemporaryDirectory() as directory:
            lock_path = Path(directory) / "instance.lock"
            with patch.object(autoclip, "INSTANCE_LOCK_FILE", lock_path):
                autoclip._release_instance_lock()
                autoclip.acquire_instance_lock()
                first_handle = autoclip._INSTANCE_LOCK_HANDLE
                self.assertFalse(first_handle.closed)
                autoclip._release_instance_lock()
                self.assertTrue(first_handle.closed)
                autoclip.acquire_instance_lock()
                autoclip._release_instance_lock()

    def test_runtime_cleanup_closes_executor_and_instance_lock_idempotently(self):
        class FakeExecutor:
            def __init__(self):
                self.calls = []

            def shutdown(self, **kwargs):
                self.calls.append(kwargs)

        class FakeHandle:
            def __init__(self):
                self.closed = False

            def close(self):
                self.closed = True

        executor = FakeExecutor()
        handle = FakeHandle()
        with patch.object(autoclip, "_CLIP_THUMBNAIL_EXECUTOR", executor), \
             patch.object(autoclip, "_INSTANCE_LOCK_HANDLE", handle), \
             patch.object(autoclip, "_RUNTIME_CLEANUP_DONE", False):
            autoclip.shutdown_runtime_resources(wait=True)
            autoclip.shutdown_runtime_resources(wait=True)

        self.assertEqual(executor.calls, [{"wait": True, "cancel_futures": True}])
        self.assertTrue(handle.closed)
        self.assertIsNone(autoclip._INSTANCE_LOCK_HANDLE)


if __name__ == "__main__":
    unittest.main()
