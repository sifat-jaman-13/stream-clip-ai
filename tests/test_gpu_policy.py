import unittest
from unittest.mock import patch
from types import SimpleNamespace

import autoclip


class GpuFirstPolicyTests(unittest.TestCase):
    def test_cuda_is_selected_when_a_supported_nvidia_cuda_device_is_available(self):
        with patch.object(autoclip, "nvidia_gpu_present", return_value=True), \
             patch.object(autoclip, "cuda_device_count", return_value=1):
            self.assertEqual(autoclip.preferred_speech_device(), "cuda")

    def test_nvidia_gpu_without_working_cuda_falls_back_to_cpu(self):
        with patch.object(autoclip, "nvidia_gpu_present", return_value=True), \
             patch.object(autoclip, "cuda_device_count", return_value=0):
            self.assertEqual(autoclip.preferred_speech_device(), "cpu")

    def test_cpu_is_selected_only_when_no_nvidia_gpu_is_present(self):
        with patch.object(autoclip, "nvidia_gpu_present", return_value=False), \
             patch.object(autoclip, "cuda_device_count", return_value=0):
            self.assertEqual(autoclip.preferred_speech_device(), "cpu")

    def test_nvenc_failure_on_a_detected_nvidia_gpu_selects_software_encoding(self):
        old_nvenc = autoclip._nvenc
        autoclip._nvenc = None
        try:
            with patch.object(autoclip, "nvidia_gpu_present", return_value=True), \
                 patch.object(autoclip, "run", return_value=SimpleNamespace(returncode=1)):
                self.assertFalse(autoclip.has_nvenc())
                self.assertIn("libx264", autoclip.render_encoder_args({"capture_bitrate_kbps": 8000}))
        finally:
            autoclip._nvenc = old_nvenc


if __name__ == "__main__":
    unittest.main()
