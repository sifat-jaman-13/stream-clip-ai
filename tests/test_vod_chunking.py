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


class TwitchVodSourceTests(unittest.TestCase):
    def test_recognizes_canonical_twitch_vod_urls_and_query_parameters(self):
        self.assertEqual(autoclip.twitch_vod_id("https://www.twitch.tv/videos/123456789?t=1h2m"), "123456789")
        self.assertEqual(autoclip.twitch_vod_id("https://twitch.tv/videos/987654321?filter=archives&sort=time"), "987654321")

    def test_rejects_live_channels_clips_and_lookalike_hosts_as_vod_urls(self):
        for value in (
            "https://www.twitch.tv/some_channel",
            "https://clips.twitch.tv/SomeClip",
            "https://twitch.tv.evil.example/videos/123",
            "https://www.twitch.tv/videos/not-a-number",
            "https://user:pass@www.twitch.tv/videos/123",
            "https://www.twitch.tv/videos/123#fragment",
        ):
            with self.subTest(value=value):
                self.assertIsNone(autoclip.twitch_vod_id(value))

    def test_downloaded_vod_is_processed_by_the_existing_chunk_pipeline(self):
        engine = object.__new__(autoclip.Engine)
        engine.cfg = {"mode": "file", "target": "https://www.twitch.tv/videos/123456789", "chunk_min": 5}
        engine.procs = []
        engine.stop_flag = False
        engine.abort = False
        engine.log = Mock()
        engine.status = Mock()
        engine.process_vod_in_chunks = Mock()
        engine.emit = Mock()
        downloaded = Path("downloaded-vod.ts")
        with patch.object(engine, "download_twitch_vod", return_value=downloaded) as download:
            engine.run()
        download.assert_called_once_with(engine.cfg["target"])
        engine.process_vod_in_chunks.assert_called_once_with(downloaded)


    def test_download_uses_streamlink_and_keeps_the_vod_in_shared_source_storage(self):
        import tempfile
        engine = object.__new__(autoclip.Engine)
        with tempfile.TemporaryDirectory() as root:
            engine._rec_dir_override = Path(root)
            engine.procs = []
            engine.check = Mock()
            engine.log = Mock()
            engine.status = Mock()
            fake_process = FakeSegmenterProcess()

            def fake_popen(command, **_kwargs):
                output_path = Path(command[command.index("--output") + 1])
                output_path.write_bytes(b"x" * 2048)
                return fake_process

            with patch.object(autoclip, "streamlink_available", return_value=True), \
                 patch.object(autoclip, "streamlink_cmd", return_value=["streamlink"]), \
                 patch.object(autoclip, "streamlink_env", return_value={}), \
                 patch.object(autoclip, "popen", side_effect=fake_popen) as start_process:
                downloaded = engine.download_twitch_vod("https://www.twitch.tv/videos/123456789")

            self.assertTrue(downloaded.is_file())
            self.assertEqual(downloaded.parent, Path(root) / "twitch-vods")
            command = start_process.call_args.args[0]
            self.assertEqual(command[-2:], ["https://www.twitch.tv/videos/123456789", autoclip.STREAM_QUALITY])
            self.assertEqual(engine.procs, [])

    def test_core_accepts_a_twitch_vod_url_without_a_local_file(self):
        core = object.__new__(autoclip.Core)
        core.lock = __import__("threading").RLock()
        core.running = False
        core.settings = {}
        core.default_settings = {}
        core.engine = None
        core.worker = None
        core.creators = {}
        core.creator_workers = {}
        core.push = Mock()
        core.emit = Mock()

        class FakeThread:
            def __init__(self, **_kwargs): pass
            def start(self): pass

        with patch.object(autoclip, "ffmpeg_exe", return_value="ffmpeg.exe"), \
             patch.object(autoclip, "streamlink_available", return_value=True), \
             patch.object(autoclip, "apply_storage_paths"), \
             patch.object(autoclip, "save_settings"), \
             patch.object(autoclip, "Engine") as engine_factory, \
             patch.object(autoclip.threading, "Thread", FakeThread):
            core.start({"mode": "file", "target": "https://www.twitch.tv/videos/123456789"})

        self.assertEqual(engine_factory.call_args.args[0]["target"], "https://www.twitch.tv/videos/123456789")
        self.assertEqual(engine_factory.call_args.args[0]["mode"], "file")
        self.assertTrue(core.running)


if __name__ == "__main__":
    unittest.main()
