import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import autoclip


class FinishedProcess:
    pid = 424242
    returncode = 0

    def poll(self):
        return self.returncode

    def wait(self):
        return self.returncode


class TwitchVodStreamingTests(unittest.TestCase):
    def make_engine(self, root):
        engine = object.__new__(autoclip.Engine)
        engine._rec_dir_override = Path(root)
        engine.cfg = {"mode": "file", "target": "https://www.twitch.tv/videos/123456789", "chunk_min": 5}
        engine.procs = []
        engine.stop_flag = False
        engine.abort = False
        engine.check = Mock()
        engine.log = Mock()
        engine.status = Mock()
        engine.process = Mock()
        engine.emit = Mock()
        return engine

    def test_twitch_vod_downloads_processes_and_deletes_each_five_minute_chunk(self):
        with tempfile.TemporaryDirectory() as root:
            engine = self.make_engine(root)
            offsets = []
            durations = []

            def start_streamlink(command, **kwargs):
                offset = command[command.index("--hls-start-offset") + 1]
                duration = command[command.index("--stream-segmented-duration") + 1]
                offsets.append(offset)
                durations.append(duration)
                proc = FinishedProcess()
                output = Path(command[command.index("--output") + 1])
                if offset in ("0s", "300s"):
                    output.write_bytes(b"x" * 4096)
                    proc.duration = 300.0
                else:
                    # Some Streamlink versions create the output path before
                    # discovering that the requested offset is past the VOD end.
                    output.write_bytes(b"")
                    proc.returncode = 1
                    kwargs["stderr"].write(b"No playable streams found on this URL")
                return proc

            def normalize(source, destination):
                Path(destination).write_bytes(b"x" * 4096)
                return 300.0

            with patch.object(autoclip, "streamlink_available", return_value=True), \
                 patch.object(autoclip, "streamlink_cmd", return_value=["streamlink"]), \
                 patch.object(autoclip, "streamlink_env", return_value={}), \
                 patch.object(autoclip, "popen", side_effect=start_streamlink), \
                 patch.object(autoclip, "normalize_twitch_vod_chunk", side_effect=normalize), \
                 patch.object(autoclip, "media_duration_seconds", return_value=300.0):
                engine.process_twitch_vod_in_chunks(engine.cfg["target"])

            self.assertEqual(offsets, ["0s", "300s", "600s"])
            self.assertEqual(durations, ["300s", "300s", "300s"])
            self.assertEqual(engine.process.call_count, 2)
            self.assertEqual(list((Path(root) / "twitch-vods").glob("*.download.ts")), [])
            self.assertEqual(list((Path(root) / "twitch-vods").glob("*.mkv")), [])
            self.assertEqual(engine.procs, [])

    def test_failed_chunk_processing_preserves_that_chunk_for_recovery(self):
        with tempfile.TemporaryDirectory() as root:
            engine = self.make_engine(root)
            process = FinishedProcess()

            def start_streamlink(command, **kwargs):
                output = Path(command[command.index("--output") + 1])
                output.write_bytes(b"x" * 4096)
                return process

            def fail_processing(path):
                self.assertTrue(Path(path).is_file())
                raise RuntimeError("transcription failed")

            engine.process.side_effect = fail_processing
            def normalize(source, destination):
                Path(destination).write_bytes(b"x" * 4096)
                return 300.0

            with patch.object(autoclip, "streamlink_available", return_value=True), \
                 patch.object(autoclip, "streamlink_cmd", return_value=["streamlink"]), \
                 patch.object(autoclip, "streamlink_env", return_value={}), \
                 patch.object(autoclip, "popen", side_effect=start_streamlink), \
                 patch.object(autoclip, "normalize_twitch_vod_chunk", side_effect=normalize), \
                 patch.object(autoclip, "media_duration_seconds", return_value=300.0):
                with self.assertRaisesRegex(RuntimeError, "transcription failed"):
                    engine.process_twitch_vod_in_chunks(engine.cfg["target"])

            retained = list((Path(root) / "twitch-vods").glob("*.mkv"))
            self.assertEqual(len(retained), 1)
            self.assertGreater(retained[0].stat().st_size, 0)
            self.assertEqual(list((Path(root) / "twitch-vods").glob("*.download.ts")), [])


    def test_three_failed_render_attempts_preserve_the_twitch_source_chunk(self):
        with tempfile.TemporaryDirectory() as root:
            engine = object.__new__(autoclip.Engine)
            engine.cfg = {
                "mode": "file",
                "min_score": 80,
                "profanity_filter_enabled": False,
                "profanity_filter_words": "",
                "clip_duration": 30,
                "pre": 10,
                "post": 20,
            }
            engine._streaming_twitch_vod = True
            engine._vod_source_name = "twitch_vod_123456789"
            engine._vod_chunk_index = 0
            engine.out_dir = Path(root)
            engine.status = Mock()
            engine.log = Mock()
            engine.check = Mock()
            engine.transcribe = Mock(return_value=[(1.0, 2.0, "hello")])
            engine.find_peaks = Mock(return_value=([(1.5, 95.0)], 300.0))
            engine.best_score = 95.0
            engine.ai_highlight_reasons = {}
            engine.emit = Mock()
            engine.render = Mock(side_effect=RuntimeError("simulated renderer failure"))

            with self.assertRaisesRegex(RuntimeError, "failed all 3 render attempts"):
                engine._process(Path(root) / "source_chunk.ts")

            self.assertEqual(engine.render.call_count, 3)
            self.assertTrue(engine.log.called)

    def test_run_routes_twitch_urls_to_incremental_download_pipeline(self):
        engine = object.__new__(autoclip.Engine)
        engine.cfg = {"mode": "file", "target": "https://www.twitch.tv/videos/123456789"}
        engine.procs = []
        engine.stop_flag = False
        engine.abort = False
        engine.log = Mock()
        engine.status = Mock()
        engine.emit = Mock()
        engine.process_twitch_vod_in_chunks = Mock()
        engine.process_vod_in_chunks = Mock()
        engine.run()
        engine.process_twitch_vod_in_chunks.assert_called_once_with(engine.cfg["target"])
        engine.process_vod_in_chunks.assert_not_called()


if __name__ == "__main__":
    unittest.main()
