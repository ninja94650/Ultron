import os
import sys
import unittest
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from triggers.clap_listener import ClapDetector, UtteranceSegmenter, extract_wake_command, is_whisper_hallucination

SR, N = 16000, 480
T = np.arange(N) / SR


def norm(x, a): return (x / np.max(np.abs(x)) * a).astype(np.float32)


class Audio:
    def __init__(self, seed=3): self.rng = np.random.default_rng(seed)
    def clap(self, a=0.7):
        env = np.exp(-T / 0.004); env[:16] *= np.linspace(0, 1, 16)
        return norm(self.rng.standard_normal(N) * env, a)
    def speech(self, a=0.5):
        x = np.convolve(self.rng.standard_normal(N), np.ones(8) / 8, mode="same") * (0.6 + 0.4 * np.sin(2 * np.pi * 4 * T))
        return norm(x, a)
    def quiet(self, level=0.003): return (self.rng.standard_normal(N) * level).astype(np.float32)


def run(det, gen, blocks):
    now, hits = 0.0, 0
    for i in range(blocks):
        now += 0.03; hits += det.process(gen(i), now)
    return hits


class ClapTests(unittest.TestCase):
    def setUp(self): self.a = Audio()
    def test_double_clap_detected_at_various_gaps_and_levels(self):
        for gap, amp in ((10, 0.7), (20, 0.5), (24, 0.95)):
            self.assertEqual(run(ClapDetector(), lambda i: self.a.clap(amp) if i in (10, 10 + gap) else self.a.quiet(), 80), 1, (gap, amp))
    def test_noisy_room(self):
        self.assertEqual(run(ClapDetector(), lambda i: self.a.clap(0.7) if i in (30, 40) else self.a.quiet(0.02), 80), 1)
    def test_single_clap_far_apart_and_too_fast_claps_do_not_trigger(self):
        self.assertEqual(run(ClapDetector(), lambda i: self.a.clap() if i == 10 else self.a.quiet(), 60), 0)
        self.assertEqual(run(ClapDetector(), lambda i: self.a.clap() if i in (10, 50) else self.a.quiet(), 100), 0)
        self.assertEqual(run(ClapDetector(), lambda i: self.a.clap() if i in (10, 12) else self.a.quiet(), 60), 0)
    def test_loud_speech_never_triggers(self):
        for amp in (0.3, 0.5, 0.8):
            self.assertEqual(run(ClapDetector(), lambda i: self.a.speech(amp) if (i // 10) % 2 == 0 else self.a.quiet(), 400), 0, amp)
    def test_speaking_scale_blocks_weak_claps_but_allows_loud(self):
        det = ClapDetector(); now = 0.0; hits = 0
        for i in range(60):
            now += 0.03; hits += det.process(self.a.clap(0.4) if i in (10, 20) else self.a.quiet(), now, threshold_scale=2.0)
        self.assertEqual(hits, 0)  # 0.4 < 0.28*2 -> ignored while ULTRON is talking
        det = ClapDetector(); now = 0.0; hits = 0
        for i in range(60):
            now += 0.03; hits += det.process(self.a.clap(0.95) if i in (10, 20) else self.a.quiet(), now, threshold_scale=2.0)
        self.assertEqual(hits, 1)  # a loud double clap still barges in


class SegmenterTests(unittest.TestCase):
    def setUp(self): self.a = Audio()
    def feed_until(self, seg, gen, blocks):
        for i in range(blocks):
            ev = seg.feed(gen(i))
            if ev: return ev
        return None
    def test_segment_has_speech_and_trims_trailing_silence(self):
        seg = UtteranceSegmenter(SR, 0.02, 1.0, 15, 5.0)
        for _ in range(16): seg.feed(self.a.quiet())
        for _ in range(66): self.assertIsNone(seg.feed(self.a.speech(0.3)))
        kind, audio = self.feed_until(seg, lambda i: self.a.quiet(), 100)
        self.assertEqual(kind, "segment"); dur = audio.size / SR
        self.assertTrue(2.0 < dur < 3.0, dur)  # ~2 s speech + preroll + 0.25 s tail, not the full 1 s of silence
    def test_timeout_noise_and_max_length(self):
        seg = UtteranceSegmenter(SR, 0.02, 1.0, 15, 2.0)
        self.assertEqual(self.feed_until(seg, lambda i: self.a.quiet(), 200)[0], "timeout")
        seg = UtteranceSegmenter(SR, 0.02, 1.0, 15, 2.0)
        for _ in range(3): seg.feed(self.a.speech(0.3))
        self.assertEqual(self.feed_until(seg, lambda i: self.a.quiet(), 100)[0], "noise")
        seg = UtteranceSegmenter(SR, 0.02, 1.0, 1.0, 2.0)  # 1 s cap while someone keeps talking
        self.assertEqual(self.feed_until(seg, lambda i: self.a.speech(0.3), 100)[0], "segment")
    def test_no_timeout_in_wake_scan_mode(self):
        seg = UtteranceSegmenter(SR, 0.02, 0.7, 6.0, None)
        self.assertIsNone(self.feed_until(seg, lambda i: self.a.quiet(), 2000))


class TextHelpers(unittest.TestCase):
    def test_wake_word(self):
        w = ("ultron", "jarvis")
        self.assertEqual(extract_wake_command("Hey Ultron, what's on my screen?", w), "what's on my screen?")
        self.assertEqual(extract_wake_command("Ultron", w), "")
        self.assertEqual(extract_wake_command("jarvis open Chrome", w), "open Chrome")
        self.assertIsNone(extract_wake_command("I love the ultron movies", w))
        self.assertIsNone(extract_wake_command("hello there", w))
    def test_hallucination_filter(self):
        self.assertTrue(is_whisper_hallucination("Thank you.", 1.0)); self.assertTrue(is_whisper_hallucination("   ", 5))
        self.assertFalse(is_whisper_hallucination("Open Chrome", 1.0)); self.assertFalse(is_whisper_hallucination("thank you", 6.0))


class VisionTests(unittest.TestCase):
    def setUp(self):
        for key in ("OPENROUTER_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "CLOUD_API_KEY", "VISION_PROVIDER"):
            os.environ.pop(key, None)
        import tools.screen_vision as sv
        self.sv = sv
        sv._last_capture.update(png=None, ts=0.0)
        self.captures = 0
        def fake_capture(**kw):
            self.captures += 1
            return b"PNG-%d" % self.captures
        sv.capture_monitor_png_bytes = fake_capture

    def test_screen_analysis_uses_cloud_only_gateway(self):
        from unittest.mock import patch
        seen = {}
        def fake_complete(instance, messages, **kwargs):
            seen["route_mode"] = kwargs["route_mode"]
            seen["needs_vision"] = kwargs["needs_vision"]
            return {"provider": "openrouter", "model": "vision-free", "content": "A KeyError is shown. Fix the key."}
        with patch.object(self.sv.LLMGateway, "complete", fake_complete):
            result = self.sv.analyze_screen("why?", mode="debug")
        self.assertEqual(seen, {"route_mode": "cloud_only", "needs_vision": True})
        self.assertEqual(result["provider"], "openrouter:vision-free")
        self.assertIn("KeyError", result["analysis"])

    def test_reuse_last_capture(self):
        from unittest.mock import patch
        calls = []
        def fake_complete(instance, messages, **kwargs):
            calls.append(messages)
            return {"provider": "cloud", "model": "vision-free", "content": "ok"}
        with patch.object(self.sv.LLMGateway, "complete", fake_complete):
            first = self.sv.analyze_screen("a")["analysis"]
            again = self.sv.analyze_screen("b", reuse_last=True)["analysis"]
            self.sv.analyze_screen("c")
        self.assertEqual(first, again)
        self.assertEqual(self.captures, 2)
        self.assertEqual(len(calls), 3)

    def test_cloud_failure_reports_error_without_local_fallback(self):
        from unittest.mock import patch
        def fail(instance, messages, **kwargs):
            raise self.sv.GatewayError("No eligible free cloud model is available.")
        with patch.object(self.sv.LLMGateway, "complete", fail):
            result = self.sv.analyze_screen("q")
        self.assertEqual(result["provider"], "error")
        self.assertIn("No eligible free cloud model", result["analysis"])

    def test_explicit_cloud_denial_blocks_screen_analysis(self):
        from unittest.mock import patch
        with patch.object(self.sv.LLMGateway, "complete", side_effect=AssertionError("must not call cloud")):
            result = self.sv.analyze_png_bytes("q", b"image", allow_cloud=False)
        self.assertEqual(result["provider"], "blocked")

    def test_capture_failure_is_reported(self):
        def boom(**kw):
            raise RuntimeError("no display")
        self.sv.capture_monitor_png_bytes = boom
        result = self.sv.analyze_screen("q")
        self.assertEqual(result["provider"], "error")
        self.assertIn("no display", result["analysis"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
