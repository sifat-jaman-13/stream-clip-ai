import unittest
from unittest.mock import Mock, patch

import autoclip


class TranscriberLanguageTests(unittest.TestCase):
    def make_engine(self, language="bn"):
        engine = object.__new__(autoclip.Engine)
        engine.cfg = {"transcriber_provider": "faster-whisper", "transcriber_language": language, "model": "base"}
        engine.stop_flag = False
        engine.check = lambda: None
        engine.status = lambda *args, **kwargs: None
        engine.log = Mock()
        return engine

    def test_clean_cfg_accepts_valid_language_codes_and_resets_invalid_values(self):
        self.assertEqual(autoclip.clean_cfg({"transcriber_language": "BN"})["transcriber_language"], "bn")
        self.assertEqual(autoclip.clean_cfg({"transcriber_language": "auto"})["transcriber_language"], "auto")
        self.assertEqual(autoclip.clean_cfg({"transcriber_language": "en-US"})["transcriber_language"], "auto")
        self.assertEqual(autoclip.clean_cfg({"transcriber_language": {"bad": True}})["transcriber_language"], "auto")

    def test_faster_whisper_receives_selected_language_code(self):
        engine = self.make_engine("bn")
        word = Mock(start=0.1, end=0.8, word=" hello")
        segment = Mock(start=0.0, end=1.0, words=[word])
        model = Mock()
        model.transcribe.return_value = (iter([segment]), None)
        engine.get_model = Mock(return_value=model)
        with patch.object(autoclip, "media_duration_seconds", return_value=1.0):
            result = engine.transcribe("sample.wav")
        self.assertEqual(result, [(0.1, 0.8, "hello")])
        self.assertEqual(model.transcribe.call_args.kwargs["language"], "bn")

    def test_missing_word_level_marks_are_recovered_from_segment_bounds(self):
        engine = self.make_engine("en")
        segment = Mock(start=2.0, end=4.0, words=None, text="hello there friend")
        model = Mock()
        model.transcribe.return_value = (iter([segment]), None)
        engine.get_model = Mock(return_value=model)
        with patch.object(autoclip, "media_duration_seconds", return_value=4.0):
            result = engine.transcribe("sample.wav")
        self.assertEqual([word[2] for word in result], ["hello", "there", "friend"])
        self.assertEqual(len(result), 3)
        self.assertTrue(all(2.0 <= start < end <= 4.0 for start, end, _ in result))
        self.assertTrue(any("Recovered 3 word timestamp(s)" in str(call.args[0]) for call in engine.log.call_args_list))
        self.assertTrue(any("Transcript timing verified: 3 word(s)" in str(call.args[0]) for call in engine.log.call_args_list))

    def test_partial_or_invalid_word_marks_fall_back_to_segment_timing_for_all_tokens(self):
        engine = self.make_engine("en")
        partial = Mock(start=0.1, end=0.2, word="hello")
        missing = Mock(start=None, end=None, word="there")
        segment = Mock(start=0.0, end=2.0, words=[partial, missing], text="hello there friend")
        model = Mock()
        model.transcribe.return_value = (iter([segment]), None)
        engine.get_model = Mock(return_value=model)
        with patch.object(autoclip, "media_duration_seconds", return_value=2.0):
            result = engine.transcribe("sample.wav")
        self.assertEqual([word[2] for word in result], ["hello", "there", "friend"])
        self.assertTrue(all(0.0 <= start < end <= 2.0 for start, end, _ in result))

    def test_transcript_text_without_any_valid_segment_timing_fails_loudly(self):
        engine = self.make_engine("en")
        segment = Mock(start=None, end=None, words=None, text="spoken words")
        model = Mock()
        model.transcribe.side_effect = [(iter([segment]), None), (iter([segment]), None)]
        engine.get_model = Mock(return_value=model)
        with patch.object(autoclip, "media_duration_seconds", return_value=2.0):
            with self.assertRaisesRegex(RuntimeError, "without valid start/end timing"):
                engine.transcribe("sample.wav")

    def test_auto_language_is_passed_as_none_for_detection(self):
        engine = self.make_engine("auto")
        model = Mock()
        model.transcribe.return_value = (iter([]), None)
        engine.get_model = Mock(return_value=model)
        with patch.object(autoclip, "media_duration_seconds", return_value=0.0):
            engine.transcribe("sample.wav")
        self.assertIsNone(model.transcribe.call_args.kwargs["language"])

    def test_runtime_cuda_error_switches_to_cpu_int8_and_retries(self):
        engine = self.make_engine("en")
        word = Mock(start=0.0, end=0.5, word=" hello")
        segment = Mock(start=0.0, end=1.0, words=[word])
        gpu_model = Mock()
        gpu_model.transcribe.side_effect = RuntimeError("CUDA error: CUBLAS execution failed")
        cpu_model = Mock()
        cpu_model.transcribe.return_value = (iter([segment]), None)
        engine.get_model = Mock(side_effect=[gpu_model, cpu_model])
        with patch.object(autoclip, "_model", object()), \
             patch.object(autoclip, "_model_key", ("base", "cuda")), \
             patch.object(autoclip, "media_duration_seconds", return_value=1.0):
            result = engine.transcribe("sample.wav")
        self.assertEqual(result, [(0.0, 0.5, "hello")])
        self.assertTrue(engine._force_cpu_transcription)
        self.assertEqual(engine.get_model.call_count, 2)
        self.assertTrue(any("CPU INT8" in str(call.args[0]) for call in engine.log.call_args_list))

    def test_transcription_retries_once_after_transient_failure(self):
        engine = self.make_engine("en")
        word = Mock(start=0.0, end=0.5, word=" hello")
        segment = Mock(start=0.0, end=1.0, words=[word])
        model = Mock()
        model.transcribe.side_effect = [RuntimeError("temporary decoder failure"), (iter([segment]), None)]
        engine.get_model = Mock(return_value=model)
        with patch.object(autoclip, "media_duration_seconds", return_value=1.0):
            result = engine.transcribe("sample.wav")
        self.assertEqual(result, [(0.0, 0.5, "hello")])
        self.assertEqual(model.transcribe.call_count, 2)


if __name__ == "__main__":
    unittest.main()
