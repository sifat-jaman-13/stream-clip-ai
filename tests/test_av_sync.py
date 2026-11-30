import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import autoclip


class SourceAudioVideoOffsetTests(unittest.TestCase):
    def test_probe_returns_audio_start_minus_video_start(self):
        result = SimpleNamespace(
            returncode=0,
            stdout=json.dumps({"streams": [
                {"codec_type": "video", "start_time": "1.400000"},
                {"codec_type": "audio", "start_time": "1.706667"},
            ]}),
            stderr="",
        )
        with patch.object(autoclip, "ffprobe_exe", return_value="ffprobe"), \
             patch.object(autoclip.subprocess, "run", return_value=result) as run:
            offset = autoclip.media_audio_video_start_offset("capture-segment.ts")
        self.assertAlmostEqual(offset, 0.306667, places=6)
        self.assertIn("stream=codec_type,start_time", run.call_args.args[0])

    def test_probe_returns_zero_when_source_has_no_audio(self):
        result = SimpleNamespace(
            returncode=0, stdout=json.dumps({"streams": [
                {"codec_type": "video", "start_time": "0.000000"},
            ]}), stderr="",
        )
        with patch.object(autoclip, "ffprobe_exe", return_value="ffprobe"), \
             patch.object(autoclip.subprocess, "run", return_value=result):
            self.assertEqual(autoclip.media_audio_video_start_offset("silent.mp4"), 0.0)

    def test_audio_delay_uses_calibrated_early_track_offset(self):
        self.assertEqual(autoclip.audio_delay_filter_for_source_offset(-0.040), "adelay=21.000ms:all=1")
        self.assertEqual(autoclip.audio_delay_filter_for_source_offset(-0.061333), "adelay=42.333ms:all=1")
        self.assertEqual(autoclip.audio_delay_filter_for_source_offset(0.040), "")
        self.assertEqual(autoclip.audio_delay_filter_for_source_offset(0.0001), "")

    def test_audio_delay_is_applied_to_samples_not_only_pts(self):
        filter_graph = autoclip.audio_delay_filter_for_source_offset(-0.040)
        self.assertTrue(filter_graph.startswith("adelay="))
        self.assertNotIn("asetpts", filter_graph)

    def test_invalid_offset_is_rejected_instead_of_silently_rendering_unsynced(self):
        with self.assertRaises(ValueError):
            autoclip.audio_delay_filter_for_source_offset(float("nan"))


class FFmpegAVSyncIntegrationTests(unittest.TestCase):
    def test_live_segment_seek_and_render_keep_audio_event_synchronized(self):
        ffmpeg = autoclip.ffmpeg_exe()
        if not Path(ffmpeg).is_file() and not shutil.which(ffmpeg):
            self.skipTest("FFmpeg is not installed")
        try:
            ffprobe = autoclip.ffprobe_exe()
        except RuntimeError:
            self.skipTest("FFprobe is not installed")

        with tempfile.TemporaryDirectory(prefix="streamsnip-avsync-") as temp:
            root = Path(temp)
            source = root / "offset-source.ts"
            baseline = root / "baseline.mp4"
            corrected = root / "corrected.mp4"
            audio_source = r"aevalsrc=if(between(t\,2\,2.15)\,0.8*sin(2*PI*1000*t)\,0):s=48000:d=6"
            source_command = [
                ffmpeg, "-y", "-v", "error",
                "-f", "lavfi", "-i", "color=c=black:s=320x240:r=30:d=6",
                "-itsoffset", "-0.04", "-f", "lavfi", "-i", audio_source,
                "-filter_complex",
                "[0:v]drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:enable='between(t,2,2.15)'[v]",
                "-map", "[v]", "-map", "1:a",
                "-c:v", "libx264", "-preset", "ultrafast", "-g", "30",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                "-f", "mpegts", str(source),
            ]
            created = subprocess.run(source_command, capture_output=True, timeout=45)
            if created.returncode:
                self.skipTest("FFmpeg build cannot create the synthetic A/V test source")

            source_offset = autoclip.media_audio_video_start_offset(source)
            self.assertLess(source_offset, -0.02, "Test source must contain an early audio timestamp")
            delay_filter = autoclip.audio_delay_filter_for_source_offset(source_offset)
            self.assertTrue(delay_filter.startswith("adelay="))

            def render(path: Path, audio_filter: str):
                command = [
                    ffmpeg, "-y", "-v", "error", "-fflags", "+genpts",
                    "-ss", "1.0", "-accurate_seek", "-t", "3.0", "-i", str(source),
                    "-filter_complex", "[0:v]scale=320:240[v]",
                    "-map", "[v]", "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", "-map", "0:a?", "-af", audio_filter,
                    "-ac", "2", "-ar", "48000", "-c:a", "aac", "-b:a", "160k",
                    "-avoid_negative_ts", "make_zero", str(path),
                ]
                result = subprocess.run(command, capture_output=True, timeout=45)
                self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace")[-500:])

            loudnorm = "loudnorm=I=-14:TP=-1.5:LRA=11"
            render(baseline, loudnorm)
            render(corrected, loudnorm + "," + delay_filter)

            def event_offset(path: Path) -> float:
                probe = subprocess.run(
                    [ffprobe, "-v", "error", "-show_entries",
                     "stream=codec_type,start_time", "-of", "json", str(path)],
                    capture_output=True, text=True, timeout=15,
                )
                streams = json.loads(probe.stdout)["streams"]
                starts = {item["codec_type"]: float(item.get("start_time", 0)) for item in streams}
                video = subprocess.run(
                    [ffmpeg, "-v", "error", "-i", str(path), "-map", "0:v:0",
                     "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                    capture_output=True, timeout=20,
                )
                frames = np.frombuffer(video.stdout, dtype=np.uint8).reshape(-1, 240, 320)
                frame_index = int(np.argmax(frames.mean(axis=(1, 2))))
                video_event = starts["video"] + frame_index / 30.0
                audio = subprocess.run(
                    [ffmpeg, "-v", "error", "-i", str(path), "-map", "0:a:0",
                     "-ac", "1", "-ar", "48000", "-f", "f32le", "-"],
                    capture_output=True, timeout=20,
                )
                samples = np.frombuffer(audio.stdout, dtype=np.float32)
                window = 480
                rms = np.sqrt(np.mean(samples[:len(samples) // window * window].reshape(-1, window) ** 2, axis=1))
                audio_event = starts["audio"] + int(np.argmax(rms)) * window / 48000.0
                return audio_event - video_event

            baseline_offset = event_offset(baseline)
            corrected_offset = event_offset(corrected)
            self.assertLess(baseline_offset, -1 / 30, "Regression fixture must reproduce early audio")
            self.assertLess(abs(corrected_offset), 1 / 30, f"Audio/video events differ by {corrected_offset:.3f}s")


if __name__ == "__main__":
    unittest.main()

