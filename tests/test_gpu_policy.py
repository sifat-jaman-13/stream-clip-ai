import unittest
from unittest.mock import patch
from types import SimpleNamespace

import autoclip


class GpuFirstPolicyTests(unittest.TestCase):
    def test_cuda_is_selected_when_a_supported_nvidia_cuda_device_is_available(self):
        with patch.object(autoclip, "gpu_available", return_value=True) as gpu_probe, \
             patch.object(autoclip, "nvidia_gpu_present", return_value=True), \
             patch.object(autoclip, "cuda_device_count", return_value=1):
            self.assertEqual(autoclip.preferred_speech_device(), "cuda")
            gpu_probe.assert_called_once_with()

    def test_nvidia_gpu_without_working_cuda_falls_back_to_cpu(self):
        with patch.object(autoclip, "gpu_available", return_value=True), \
             patch.object(autoclip, "nvidia_gpu_present", return_value=True), \
             patch.object(autoclip, "cuda_device_count", return_value=0):
            self.assertEqual(autoclip.preferred_speech_device(), "cpu")

    def test_gpu_is_checked_before_cuda_runtime_and_cpu_is_used_when_absent(self):
        with patch.object(autoclip, "gpu_available", return_value=False) as gpu_probe, \
             patch.object(autoclip, "nvidia_gpu_present") as nvidia_probe, \
             patch.object(autoclip, "cuda_device_count") as cuda_probe:
            self.assertEqual(autoclip.preferred_speech_device(), "cpu")
            gpu_probe.assert_called_once_with()
            nvidia_probe.assert_not_called()
            cuda_probe.assert_not_called()

    def test_cuda_is_probed_only_after_nvidia_adapter_is_detected(self):
        with patch.object(autoclip, "gpu_available", return_value=True), \
             patch.object(autoclip, "nvidia_gpu_present", return_value=True) as gpu_probe, \
             patch.object(autoclip, "cuda_device_count", return_value=1) as cuda_probe:
            self.assertEqual(autoclip.preferred_speech_device(), "cuda")
            gpu_probe.assert_called_once_with()
            cuda_probe.assert_called_once_with()

    def test_non_nvidia_gpu_is_detected_but_speech_uses_cpu_backend(self):
        with patch.object(autoclip, "gpu_available", return_value=True), \
             patch.object(autoclip, "nvidia_gpu_present", return_value=False), \
             patch.object(autoclip, "cuda_device_count") as cuda_probe:
            self.assertEqual(autoclip.preferred_speech_device(), "cpu")
            cuda_probe.assert_not_called()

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
