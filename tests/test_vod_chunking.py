import unittest
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import autoclip


class FakeSegmenterProcess:
    pid = 999999
    returncode = 0
    def poll(self): return 0
    def wait(self): return 0


class VodChunkingTests(unittest.TestCase):
    def test_segmenter_is_suspended_while_ai_processing_runs(self):
        engine = object.__new__(autoclip.Engine)
        engine.cfg = {"chunk_min": 5}
        engine.procs = []
        engine.check = lambda: None
        engine.log = Mock()
        engine.status = Mock()
        engine.process = Mock()
        fake_process = FakeSegmenterProcess()
        poll_calls = {"count": 0}
        def fake_poll():
            poll_calls["count"] += 1
            return None if poll_calls["count"] <= 2 else 0
        fake_process.poll = fake_poll
        segmenter_handle = Mock()
        fake_psutil = SimpleNamespace(Process=Mock(return_value=segmenter_handle))

        def fake_popen(command, **_kwargs):
            output_dir = Path(command[-1]).parent
            (output_dir / "chunk_00000.mkv").write_bytes(b"chunk1")
            (output_dir / "chunk_00001.mkv").write_bytes(b"chunk2")
            return fake_process

        with patch.object(autoclip, "media_duration_seconds", side_effect=[600.0, 300.0, 300.0]), \
             patch.object(autoclip, "popen", side_effect=fake_popen), \
             patch.object(autoclip, "capture_disk_space_ok", return_value=(True, False)), \
             patch.dict(sys.modules, {"psutil": fake_psutil}):
            engine.process_vod_in_chunks("original_vod.mp4")

        segmenter_handle.suspend.assert_called_once()
        segmenter_handle.resume.assert_called_once()
        self.assertEqual(engine.process.call_count, 2)

    def test_vod_is_processed_in_incremental_chunks_with_absolute_source_offsets(self):
        engine = object.__new__(autoclip.Engine)
        engine.cfg = {"chunk_min": 5}
        engine.procs = []
        engine.check = lambda: None
        engine.log = Mock()
        engine.status = Mock()
        observed = []
        engine.process = Mock(side_effect=lambda chunk: observed.append((Path(chunk).name, engine._vod_source_offset, engine._vod_source_name)))
        fake_process = FakeSegmenterProcess()

        def fake_popen(command, **_kwargs):
            pattern = command[-1]
            output_dir = Path(pattern).parent
            (output_dir / "chunk_00000.mkv").write_bytes(b"chunk1")
            (output_dir / "chunk_00001.mkv").write_bytes(b"chunk2")
            return fake_process

        with patch.object(autoclip, "media_duration_seconds", side_effect=[600.0, 300.0, 300.0]), \
             patch.object(autoclip, "popen", side_effect=fake_popen), \
             patch.object(autoclip, "capture_disk_space_ok", return_value=(True, False)):
            engine.process_vod_in_chunks("original_vod.mp4")

        self.assertEqual(len(observed), 2)
        self.assertEqual(observed[0][1:], (0.0, "original_vod.mp4"))
        self.assertEqual(observed[1][1:], (300.0, "original_vod.mp4"))
        self.assertEqual(engine._vod_source_offset, 0.0)
        self.assertEqual(engine.procs, [])


if __name__ == "__main__":
    unittest.main()
