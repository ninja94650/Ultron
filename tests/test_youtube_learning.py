"""Tests for caption-first YouTube learning without network access or video downloads."""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path

from tools.youtube_learning import learn_youtube_video, normalize_youtube_url, parse_vtt


class YouTubeLearningTests(unittest.TestCase):
    def test_normalizes_supported_video_urls_and_rejects_playlists(self) -> None:
        expected = "https://www.youtube.com/watch?v=abcDEF_1234"
        self.assertEqual(normalize_youtube_url("https://youtu.be/abcDEF_1234?t=10"), expected)
        self.assertEqual(normalize_youtube_url("https://www.youtube.com/shorts/abcDEF_1234"), expected)
        with self.assertRaises(ValueError):
            normalize_youtube_url("https://youtube.com/playlist?list=PL123456")
        with self.assertRaises(ValueError):
            normalize_youtube_url("http://127.0.0.1/video/abcDEF_1234")

    def test_parses_vtt_and_removes_timestamps_markup_and_duplicate_lines(self) -> None:
        source = """WEBVTT

00:00:01.000 --> 00:00:02.000
<c>Welcome to ULTRON.</c>

00:00:02.000 --> 00:00:03.000
Welcome to ULTRON.

00:00:03.000 --> 00:00:04.000
Build &amp; test safely.
"""
        self.assertEqual(parse_vtt(source), "Welcome to ULTRON.\nBuild & test safely.")

    def test_extracts_manual_captions_without_downloading_video(self) -> None:
        class FakeDownloader:
            def __init__(self, options):
                self.options = options

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def extract_info(self, url, download=False):
                self.assert_download = download
                self.assert_url = url
                return {
                    "id": "abcDEF_1234",
                    "title": "Building a safe AI agent",
                    "channel": "Example Channel",
                    "duration": 123,
                    "subtitles": {"en": [{"ext": "vtt", "url": "https://captions.example/video.vtt"}]},
                    "automatic_captions": {},
                }

            def urlopen(self, _url):
                return io.BytesIO(
                    b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\nInspect before acting.\n"
                )

        with tempfile.TemporaryDirectory() as tmp:
            result = learn_youtube_video(
                "https://www.youtube.com/watch?v=abcDEF_1234",
                learned_dir=Path(tmp),
                downloader_factory=FakeDownloader,
            )
            self.assertEqual(result["title"], "Building a safe AI agent")
            self.assertIn("Inspect before acting.", result["transcript"])
            self.assertFalse(result["downloaded_video"])
            self.assertTrue(Path(result["saved_path"]).is_file())


if __name__ == "__main__":
    unittest.main()
