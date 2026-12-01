from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import autoclip
import facecam_detect
import facecam_gpu
import facecam_gpu_worker


class FacecamDetectionTests(unittest.TestCase):
    def test_yunet_model_is_packaged_and_loadable(self):
        self.assertTrue(facecam_detect.MODEL.is_file())
        self.assertTrue(hasattr(facecam_detect.cv2, "FaceDetectorYN"))
        detector = facecam_detect.Faces()
        self.assertIsNotNone(detector.det)

    def test_media_tools_reuse_the_app_selected_ffmpeg_distribution(self):
        executable = ".exe" if os.name == "nt" else ""
        with tempfile.TemporaryDirectory() as folder:
            ffmpeg = Path(folder) / f"ffmpeg{executable}"
            ffprobe = Path(folder) / f"ffprobe{executable}"
            ffmpeg.touch()
            ffprobe.touch()
            app = SimpleNamespace(ffmpeg_exe=lambda: str(ffmpeg))
            with patch.dict(sys.modules, {"autoclip": app}):
                self.assertTrue(Path(facecam_detect._media_tool("ffmpeg")).samefile(ffmpeg))
                self.assertTrue(Path(facecam_detect._media_tool("ffprobe")).samefile(ffprobe))

    def test_static_avatar_is_not_considered_live_camera(self):
        self.assertFalse(facecam_detect.is_live(0.10))
        self.assertTrue(facecam_detect.is_live(0.50))

    def test_iou_for_overlapping_and_separate_regions(self):
        self.assertGreater(facecam_detect._iou((0, 0, 20, 20), (10, 10, 20, 20)), 0)
        self.assertEqual(facecam_detect._iou((0, 0, 10, 10), (20, 20, 10, 10)), 0)

    def test_file_detection_delegates_to_multiframe_detector(self):
        with tempfile.NamedTemporaryFile(suffix=".mp4") as video:
            expected = {"found": False, "confidence": 0.0}
            with patch("facecam_detect.detect", return_value=expected) as detect:
                self.assertEqual(autoclip.detect_facecam("file", video.name), expected)
                detect.assert_called_once_with(Path(video.name))

    def test_file_detection_rejects_missing_source(self):
        with self.assertRaisesRegex(ValueError, "existing video file"):
            autoclip.detect_facecam("file", "missing-facecam-test.mp4")

    def test_live_detection_samples_stream_then_runs_detector(self):
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            if "--stream-url" in command:
                return subprocess.CompletedProcess(command, 0, stdout="https://example.invalid/live\n", stderr="")
            Path(command[-1]).write_bytes(b"sample-video" * 10000)
            return subprocess.CompletedProcess(command, 0, stdout=b"", stderr=b"")

        expected = {"found": True, "method": "border+face", "confidence": 0.9,
                    "cam": {"x": 0.2, "y": 0.1, "w": 0.3, "h": 0.4}}
        with (patch.object(autoclip, "streamlink_available", return_value=True),
              patch.object(autoclip, "streamlink_cmd", return_value=["streamlink"]),
              patch.object(autoclip, "streamlink_env", return_value={}),
              patch.object(autoclip, "ffmpeg_exe", return_value="ffmpeg"),
              patch.object(autoclip, "ffmpeg_cuda_decode_args", return_value=[]),
              patch.object(autoclip, "has_nvenc", return_value=False),
              patch.object(autoclip, "run", side_effect=fake_run),
              patch("facecam_detect.detect", return_value=expected) as detect):
            result = autoclip.detect_facecam("live", "https://www.twitch.tv/testchannel")
        self.assertEqual(result, expected)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][calls[1].index("-t") + 1], "22")
        detect.assert_called_once()

    def test_cpu_yunet_is_used_only_when_no_physical_gpu_is_detected(self):
        frames = [
            facecam_detect.np.zeros((facecam_detect.BH, facecam_detect.BW, 3), dtype=facecam_detect.np.uint8),
            facecam_detect.np.zeros((facecam_detect.BH, facecam_detect.BW, 3), dtype=facecam_detect.np.uint8),
        ]
        with (
            patch.object(facecam_gpu, "has_physical_gpu", return_value=False),
            patch.object(facecam_detect, "candidates", return_value=([], 0.0)),
            patch.object(facecam_detect, "borderless_face", return_value=None),
        ):
            result = facecam_detect.detect_from_frames(frames)
        self.assertFalse(result["found"])
        self.assertEqual(result["inference_device"], "CPU (no physical GPU detected)")

    def test_gpu_path_uses_directml_batch_and_never_constructs_cpu_detector(self):
        frames = [
            facecam_detect.np.zeros((facecam_detect.BH, facecam_detect.BW, 3), dtype=facecam_detect.np.uint8),
            facecam_detect.np.zeros((facecam_detect.BH, facecam_detect.BW, 3), dtype=facecam_detect.np.uint8),
        ]
        candidate = {
            "x0": 50, "y0": 40, "w": 80, "h": 50, "calm": 0.6,
            "border": 0.9, "contrast": 20.0, "corner": "edge",
        }
        detections = [
            [(20.0, 15.0, 45.0, 42.0, 0.9)],
            [(21.0, 16.0, 44.0, 41.0, 0.9)],
            [(500.0, 40.0, 60.0, 60.0, 0.9)],
            [(502.0, 42.0, 58.0, 58.0, 0.9)],
        ]
        batch = (
            detections,
            {(0, 0): 0, (0, 1): 1},
            {(0, 0): (160, 100), (0, 1): (160, 100)},
            [2, 3],
        )
        with (
            patch.object(facecam_gpu, "has_physical_gpu", return_value=True),
            patch.object(facecam_detect, "_gray_small", return_value=facecam_detect.np.zeros((2, 180, 320))),
            patch.object(facecam_detect, "candidates", return_value=([candidate], 10.0)),
            patch.object(facecam_detect, "_build_gpu_facecam_batch", return_value=batch) as gpu_batch,
            patch.object(facecam_detect, "Faces", side_effect=AssertionError("GPU path must not use CPU YuNet")),
        ):
            result = facecam_detect.detect_from_frames(frames)
        gpu_batch.assert_called_once()
        self.assertTrue(result["found"])
        self.assertEqual(result["inference_device"], "DirectML GPU (CPU fallback disabled)")
        self.assertEqual(result["method"], "border+face")

    def test_gpu_runtime_failure_propagates_without_cpu_fallback(self):
        frames = [
            facecam_detect.np.zeros((facecam_detect.BH, facecam_detect.BW, 3), dtype=facecam_detect.np.uint8),
        ]
        with (
            patch.object(facecam_gpu, "has_physical_gpu", return_value=True),
            patch.object(facecam_detect, "_gray_small", return_value=facecam_detect.np.zeros((1, 180, 320))),
            patch.object(facecam_detect, "candidates", return_value=([], 0.0)),
            patch.object(facecam_detect, "_build_gpu_facecam_batch",
                         side_effect=facecam_gpu.FacecamGPUUnavailable("DirectML probe failed")),
            patch.object(facecam_detect, "Faces", side_effect=AssertionError("CPU fallback is forbidden")),
        ):
            with self.assertRaisesRegex(facecam_gpu.FacecamGPUUnavailable, "DirectML probe failed"):
                facecam_detect.detect_from_frames(frames)

    def test_letterbox_detection_coordinates_map_back_to_original(self):
        image = facecam_detect.np.zeros((360, 640, 3), dtype=facecam_detect.np.uint8)
        _, transform = facecam_detect._letterbox_yunet(image)
        # The letterbox maps the full 640x360 source to 320x180 with 70 px top padding.
        mapped = facecam_detect._map_yunet_detections([(50, 90, 40, 40, 0.9)], transform)
        self.assertEqual(len(mapped), 1)
        self.assertAlmostEqual(mapped[0][0], 100.0, places=3)
        self.assertAlmostEqual(mapped[0][1], 40.0, places=3)
        self.assertAlmostEqual(mapped[0][2], 80.0, places=3)
        self.assertAlmostEqual(mapped[0][3], 80.0, places=3)

    def test_yunet_decoder_builds_a_face_box_from_stride_outputs(self):
        outputs = {}
        for stride, count in ((8, 1600), (16, 400), (32, 100)):
            outputs[f"cls_{stride}"] = facecam_detect.np.zeros((1, count, 1), dtype=facecam_detect.np.float32)
            outputs[f"obj_{stride}"] = facecam_detect.np.zeros((1, count, 1), dtype=facecam_detect.np.float32)
            outputs[f"bbox_{stride}"] = facecam_detect.np.zeros((1, count, 4), dtype=facecam_detect.np.float32)
            outputs[f"kps_{stride}"] = facecam_detect.np.zeros((1, count, 10), dtype=facecam_detect.np.float32)
        index = 10 * 40 + 10
        outputs["cls_8"][0, index, 0] = 0.9
        outputs["obj_8"][0, index, 0] = 0.9
        outputs["bbox_8"][0, index] = [0.5, 0.5, 1.0, 1.0]
        detections = facecam_gpu_worker.decode_yunet(outputs)
        self.assertEqual(len(detections), 1)
        self.assertAlmostEqual(detections[0][4], 0.9, places=5)
        self.assertAlmostEqual(detections[0][0], 84.0 - 4.0 * 2.7182818, places=3)

    def test_directml_session_disables_cpu_execution_provider_fallback(self):
        class FakeOptions:
            def __init__(self):
                self.entries = {}
            def add_session_config_entry(self, key, value):
                self.entries[key] = value

        options = FakeOptions()
        calls = {}

        class FakeSession:
            def get_providers(self):
                return ["DmlExecutionProvider", "CPUExecutionProvider"]

        fake_ort = SimpleNamespace(
            SessionOptions=lambda: options,
            ExecutionMode=SimpleNamespace(ORT_SEQUENTIAL=1),
            get_available_providers=lambda: ["DmlExecutionProvider", "CPUExecutionProvider"],
            InferenceSession=lambda model, **kwargs: calls.update(kwargs) or FakeSession(),
        )
        with patch.dict(sys.modules, {"onnxruntime": fake_ort}):
            session = facecam_gpu_worker.create_dml_session("fake-model.onnx")
        self.assertEqual(options.execution_mode, 1)
        self.assertFalse(options.enable_mem_pattern)
        self.assertEqual(options.entries["session.disable_cpu_ep_fallback"], "1")
        self.assertEqual(calls["providers"], [("DmlExecutionProvider", {"device_id": 0})])
        self.assertIn("DmlExecutionProvider", session.get_providers())

    @unittest.skipUnless(os.environ.get("STREAMSNIP_RUN_GPU_TESTS") == "1", "requires a real DirectML GPU runtime")
    def test_real_directml_gpu_runtime_probe(self):
        source = Path(facecam_detect.__file__).resolve().parent
        python = facecam_gpu.gpu_runtime_python(source)
        if python is None or not facecam_gpu.has_physical_gpu():
            self.skipTest("No configured DirectML helper runtime or physical GPU")
        result = facecam_gpu.probe_directml_runtime(python, source, facecam_detect.MODEL)
        self.assertEqual(result["provider"], "DirectML")


if __name__ == "__main__":
    unittest.main()
