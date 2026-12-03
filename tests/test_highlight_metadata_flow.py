import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import ai_highlights
import autoclip
import post_metadata


class HighlightContextFlowTests(unittest.TestCase):
    def test_parser_preserves_editorial_reason_when_requested_and_keeps_legacy_shape(self):
        payload = {"moments": [{
            "time": 12, "score": 93, "reason": "A sudden reversal followed by a shocked reaction."
        }]}
        self.assertEqual(ai_highlights._parse_moments(payload, 60), [(12, 93.0)])
        self.assertEqual(
            ai_highlights._parse_moments(payload, 60, include_reasons=True),
            [(12, 93.0, "A sudden reversal followed by a shocked reaction.")],
        )

    def test_selected_highlight_returns_reason_after_window_offset(self):
        words = [(185, 186, "wow"), (186, 187, "that"), (187, 188, "was")]
        response = {"moments": [{
            "time": 20, "score": 95,
            "reason": "The sudden reversal creates a clear surprise payoff."
        }]}
        with patch.object(ai_highlights, "_call_backend", return_value=response):
            result = ai_highlights.select_moments(
                "ollama", words, 200, {"ai_window_minutes": 3}, include_reasons=True
            )
        self.assertEqual(result, [
            (185, 95.0, "The sudden reversal creates a clear surprise payoff.")
        ])

    def test_ai_copy_prompt_receives_selected_viral_score_and_reason(self):
        prompt = post_metadata.build_copy_prompt(
            "The player thought the car was safe, then it rolled down the hill.",
            "@creator",
            viral_score=91.5,
            highlight_reason="The unexpected downhill roll creates a strong visual-payoff setup.",
        )
        self.assertIn("91.5/100", prompt)
        self.assertIn("unexpected downhill roll", prompt.lower())
        self.assertIn("original social copy", prompt.lower())
        self.assertIn("not a transcript rewrite", prompt.lower())

    def test_ai_copy_can_use_editorial_context_without_copying_transcript_as_caption(self):
        transcript = (
            "The player thought the car was safe, then it suddenly rolled down the hill. "
            "Everyone started laughing and the streamer could not believe it."
        )
        response = {
            "title": "The Car Rolls Down the Hill and Everyone Laughs",
            "description": (
                "The player thinks the car is safe, but it rolls down the hill. "
                "Everyone starts laughing as the streamer reacts to the unexpected roll."
            ),
            "hashtags": ["#gaming", "#funny"],
            "provider": "gemini",
        }
        with patch.object(post_metadata, "_provider_response", return_value=response) as request:
            result = post_metadata.generate_social_copy(
                transcript,
                "@creator",
                {"provider": "ollama"},
                viral_score=91.5,
                highlight_reason="An unexpected downhill roll turns an ordinary drive into a funny payoff.",
            )
        self.assertEqual(result["title"], response["title"])
        self.assertEqual(
            result["description"],
            response["description"].replace("The player", "creator"),
        )
        prompt = request.call_args.args[0]
        self.assertIn("91.5/100", prompt)
        self.assertIn("funny payoff", prompt.lower())
        self.assertNotIn("copied VERBATIM and CONTIGUOUSLY", prompt)

    def test_provider_failure_returns_safe_non_empty_default_metadata(self):
        result = post_metadata.build_metadata_failure_copy("@creator")
        self.assertTrue(result["needs_review"])
        self.assertEqual(result["provider"], "built-in fallback")
        self.assertTrue(result["title"])
        self.assertTrue(result["description"])

    def test_find_peaks_retains_reason_for_the_selected_scored_moment(self):
        events = []
        engine = autoclip.Engine(
            autoclip.clean_cfg({"compute_device": "cpu", "clips_per_chunk": 0, "min_score": 70}),
            lambda *_args: events.append(_args[-1]),
        )
        engine.rms_per_second = lambda _path: autoclip.np.ones(120)
        reason = "A sudden reversal followed by a shocked reaction creates a strong payoff."
        with patch.object(autoclip, "load_custom", return_value=[]), \
             patch.object(autoclip, "load_ai_settings", return_value={"provider": "gemini"}), \
             patch.object(autoclip, "select_moments", return_value=[(35, 95.0, reason)]):
            picks, duration = engine.find_peaks("clip.mp4", [(35, 36, "wow!")])
        self.assertEqual(duration, 120)
        self.assertIn((35, 95.0), picks)
        self.assertEqual(engine.ai_highlight_reasons[35], reason)
        self.assertTrue(any(f"candidate 00:35 (35s): 95.0/100 | {reason}" in event for event in events))


    def test_renderer_falls_back_to_review_copy_when_ai_provider_is_unconfigured(self):
        engine = autoclip.Engine(
            autoclip.clean_cfg({"compute_device": "cpu", "profanity_filter_enabled": False}),
            lambda *_: None,
        )
        engine.ai_cfg_for_render = {"provider": "gemini", "gemini_model": "gemini-3.1-flash-lite"}
        words = [
            (0.1, 0.3, "The"), (0.3, 0.6, "player"), (0.6, 0.9, "drives"),
            (0.9, 1.2, "the"), (1.2, 1.5, "car"), (1.5, 1.8, "down"),
            (1.8, 2.1, "the"), (2.1, 2.4, "hill"), (2.4, 2.7, "and"),
            (2.7, 3.0, "everyone"), (3.0, 3.3, "starts"), (3.3, 3.6, "laughing"),
        ]
        fallback_copy = {
            "title": "The Car Rolls Downhill",
            "description": "The player drives the car down the hill and everyone starts laughing after the unexpected roll.",
            "hashtags": ["#gaming"],
            "provider": "transcript fallback",
            "needs_review": True,
        }
        events = []
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            engine.out_dir = output

            def fake_run(command, cwd, **_kwargs):
                events.append("ffmpeg")
                (Path(cwd) / command[-1]).write_bytes(b"test video")
                return types.SimpleNamespace(returncode=0, stderr="")

            with patch.object(autoclip, "OUT", output), \
                 patch.object(autoclip, "make_ass"), \
                 patch.object(autoclip, "run", side_effect=fake_run), \
                 patch.object(autoclip, "ffmpeg_cuda_decode_args", return_value=[]), \
                 patch.object(autoclip, "has_nvenc", return_value=False), \
                 patch.object(autoclip, "ffmpeg_exe", return_value="ffmpeg"), \
                 patch.object(autoclip, "generate_social_copy", side_effect=autoclip.AIProviderError("Gemini not configured")), \
                 patch.object(autoclip, "build_transcript_fallback", return_value=fallback_copy):
                engine.render(
                    "source_recording.mp4", 0, 8, words, "review_fallback_clip",
                    viral_score=88.4,
                    highlight_reason="The car rolls downhill and everyone laughs.",
                )
            clip = output / "review_fallback_clip.mp4"
            self.assertTrue(clip.is_file())
            self.assertTrue(clip.with_suffix(".txt").is_file())
            self.assertTrue(autoclip.clip_needs_review(clip))
            self.assertTrue(autoclip.is_fully_rendered_clip(clip))
            self.assertTrue(autoclip.clip_needs_review(clip))
            self.assertFalse(autoclip.is_post_ready_clip(clip))
            self.assertEqual(events, ["ffmpeg"])

    def test_renderer_without_any_transcript_still_renders_with_default_metadata(self):
        engine = autoclip.Engine(
            autoclip.clean_cfg({"compute_device": "cpu", "profanity_filter_enabled": False}),
            lambda *_: None,
        )
        engine.ai_cfg_for_render = {"provider": "gemini"}
        events = []
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            engine.out_dir = output

            def fake_run(command, cwd, **_kwargs):
                events.append("ffmpeg")
                (Path(cwd) / command[-1]).write_bytes(b"test video")
                return types.SimpleNamespace(returncode=0, stderr="")

            with patch.object(autoclip, "OUT", output), \
                 patch.object(autoclip, "make_ass"), \
                 patch.object(autoclip, "run", side_effect=fake_run), \
                 patch.object(autoclip, "ffmpeg_cuda_decode_args", return_value=[]), \
                 patch.object(autoclip, "has_nvenc", return_value=False), \
                 patch.object(autoclip, "ffmpeg_exe", return_value="ffmpeg"), \
                 patch.object(autoclip, "generate_social_copy") as generate:
                engine.render("source_recording.mp4", 0, 8, [], "no_transcript_clip")
            generate.assert_not_called()
            clip = output / "no_transcript_clip.mp4"
            self.assertTrue(clip.is_file())
            self.assertTrue(autoclip.clip_needs_review(clip))
            self.assertFalse(autoclip.is_post_ready_clip(clip))
            metadata = (output / "no_transcript_clip.txt").read_text(encoding="utf-8")
            title, description = metadata.split("\n\n", 1)
            self.assertTrue(title.strip())
            self.assertTrue(description.strip())
            self.assertEqual(events, ["ffmpeg"])

    def test_renderer_generates_ai_title_and_description_before_ffmpeg(self):
        engine = autoclip.Engine(autoclip.clean_cfg({"compute_device": "cpu"}), lambda *_: None)
        engine.ai_cfg_for_render = {
            "provider": "gemini",
            "gemini_api_key": "test-key",
            "gemini_model": "gemini-3.1-flash-lite",
        }
        words = [
            (0.1, 0.3, "The"), (0.3, 0.6, "player"), (0.6, 0.9, "drives"),
            (0.9, 1.2, "the"), (1.2, 1.5, "car"), (1.5, 1.8, "down"),
            (1.8, 2.1, "the"), (2.1, 2.4, "hill"), (2.4, 2.7, "and"),
            (2.7, 3.0, "everyone"), (3.0, 3.3, "starts"), (3.3, 3.6, "laughing"),
        ]
        events = []
        ai_copy = {
            "title": "The Car Rolls Down the Hill and Everyone Laughs",
            "description": (
                "A routine drive turns into an uncontrolled downhill roll, catching the player off guard. "
                "The sudden loss of control turns the car into the punchline and sparks laughter."
            ),
            "hashtags": ["#gaming", "#funny"],
            "provider": "gemini",
        }
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            engine.out_dir = output

            def fake_run(command, cwd, **_kwargs):
                events.append("ffmpeg")
                (Path(cwd) / command[-1]).write_bytes(b"test video")
                return types.SimpleNamespace(returncode=0, stderr="")

            def fake_generate(*args, **kwargs):
                events.append("ai_metadata")
                self.assertEqual(kwargs["viral_score"], 91.5)
                self.assertIn("downhill roll", kwargs["highlight_reason"].lower())
                return ai_copy

            with patch.object(autoclip, "OUT", output), \
                 patch.object(autoclip, "make_ass"), \
                 patch.object(autoclip, "run", side_effect=fake_run), \
                 patch.object(autoclip, "ffmpeg_cuda_decode_args", return_value=[]), \
                 patch.object(autoclip, "has_nvenc", return_value=False), \
                 patch.object(autoclip, "ffmpeg_exe", return_value="ffmpeg"), \
                 patch.object(autoclip, "generate_social_copy", side_effect=fake_generate):
                engine.render(
                    "source_recording.mp4", 0, 8, words, "ordered_clip",
                    viral_score=91.5,
                    highlight_reason="An unexpected downhill roll creates a funny payoff.",
                )

            self.assertEqual(events, ["ai_metadata", "ffmpeg"])
            self.assertTrue((output / "ordered_clip.mp4").is_file())
            sidecar = (output / "ordered_clip.txt").read_text(encoding="utf-8")
            self.assertEqual(sidecar.splitlines()[0], ai_copy["title"])
            self.assertIn(ai_copy["description"], sidecar)
            self.assertFalse(autoclip.clip_needs_review(output / "ordered_clip.mp4"))


    def test_renderer_keeps_gemini_highlight_word_fallback_publish_ready(self):
        engine = autoclip.Engine(autoclip.clean_cfg({"compute_device": "cpu"}), lambda *_: None)
        engine.ai_cfg_for_render = {
            "provider": "gemini",
            "gemini_api_key": "test-key",
            "gemini_model": "gemini-3.1-flash-lite",
        }
        words = [
            (0.1 + index * 0.2, 0.2 + index * 0.2, word)
            for index, word in enumerate(
                "The player thought the car was safe then it rolled down the hill and everyone laughed".split()
            )
        ]
        fallback_copy = {
            "title": "The Car Rolls Down the Hill",
            "description": "#clip #reels #shorts",
            "hashtags": [],
            "provider": "highlight-word fallback",
            "needs_review": False,
        }
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            engine.out_dir = output

            def fake_run(command, cwd, **_kwargs):
                (Path(cwd) / command[-1]).write_bytes(b"test video")
                return types.SimpleNamespace(returncode=0, stderr="")

            with patch.object(autoclip, "OUT", output), \
                 patch.object(autoclip, "make_ass"), \
                 patch.object(autoclip, "run", side_effect=fake_run), \
                 patch.object(autoclip, "ffmpeg_cuda_decode_args", return_value=[]), \
                 patch.object(autoclip, "has_nvenc", return_value=False), \
                 patch.object(autoclip, "ffmpeg_exe", return_value="ffmpeg"), \
                 patch.object(autoclip, "generate_social_copy", return_value=fallback_copy):
                engine.render(
                    "source_recording.mp4", 0, 8, words, "highlight_fallback_clip",
                    viral_score=92.0,
                    highlight_reason="The car rolls down the hill after the player says it is safe.",
                )
            clip = output / "highlight_fallback_clip.mp4"
            self.assertTrue(clip.is_file())
            self.assertFalse(autoclip.clip_needs_review(clip))
            self.assertTrue(autoclip.is_post_ready_clip(clip))
            sidecar = clip.with_suffix(".txt").read_text(encoding="utf-8")
            self.assertEqual(sidecar.splitlines()[0], fallback_copy["title"])
            self.assertIn("#clip #reels #shorts", sidecar)


if __name__ == "__main__":
    unittest.main()
