"""Tests for check_sources.py (research mode). No network needed.

Run from the repo root:  python -m unittest tests.test_research -v
"""
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "md-to-video", "scripts")
FIX = os.path.join(ROOT, "tests", "fixtures", "research")
sys.path.insert(0, SCRIPTS)

import check_sources  # noqa: E402


def read(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


class CheckSourcesTests(unittest.TestCase):
    def setUp(self):
        self.video = read("good_video.md")
        self.sources = read("good_sources.md")

    def errors(self, video=None, sources=None):
        return check_sources.check(video or self.video, sources or self.sources)[0]

    def test_good_fixture_passes(self):
        errors, warnings, summary = check_sources.check(self.video, self.sources)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])
        self.assertEqual((summary["sources"], summary["claims"], summary["to_verify"]), (3, 5, 1))

    def test_undefined_source_id_fails(self):
        bad = self.sources.replace("src: S1,S2\n- [C2]", "src: S1,S9\n- [C2]")
        self.assertTrue(any("S9" in e for e in self.errors(sources=bad)))

    def test_missing_url_fails(self):
        bad = self.sources.replace("https://example.com/coastal-life", "")
        self.assertTrue(any("no URL" in e for e in self.errors(sources=bad)))

    def test_missing_accessed_date_fails(self):
        bad = self.sources.replace("2023-06-15 | 2026-11-25", "2023-06-15 |")
        self.assertTrue(any("accessed date" in e for e in self.errors(sources=bad)))

    def test_unsupported_number_fails(self):
        bad = self.video.replace("10 degrees", "25 degrees")
        self.assertTrue(any("number 25" in e for e in self.errors(video=bad)))

    def test_unsupported_spelled_percentage_fails(self):
        bad = self.video + "\nAbout forty percent of the animals hide at noon.\n"
        self.assertTrue(any("number 40" in e for e in self.errors(video=bad)))

    def test_spelled_percentage_matching_a_claim_passes(self):
        src = self.sources.replace("[C5] Visitors", "[C5] About 40% of animals hide at noon. Visitors")
        vid = self.video + "\nAbout forty percent of the animals hide at noon.\n"
        self.assertEqual(self.errors(video=vid, sources=src), [])

    def test_unsupported_quote_fails(self):
        bad = self.video + '\nOne expert called it "the quietest place on Earth".\n'
        self.assertTrue(any("quietest" in e for e in self.errors(video=bad)))

    def test_single_source_is_only_a_warning(self):
        one = self.sources.replace("src: S1,S2\n- [C2]", "src: S1\n- [C2]")
        errors, warnings, summary = check_sources.check(self.video, one)
        self.assertEqual(errors, [])
        self.assertEqual(summary["single_source"], 1)
        self.assertTrue(any("single source" in w for w in warnings))

    def test_old_source_on_time_sensitive_claim_warns(self):
        src = self.sources.replace("2024-03-01", "2019-03-01").replace(
            "a pool can warm", "a pool can currently warm")
        _, warnings, _ = check_sources.check(self.video, src)
        self.assertTrue(any("2019" in w for w in warnings))

    def test_same_publisher_warns(self):
        src = self.sources.replace("Example Press", "Example Marine Institute").replace(
            "Example University", "Example Marine Institute")
        _, warnings, _ = check_sources.check(self.video, src)
        self.assertTrue(any("One publisher" in w for w in warnings))

    def test_words_to_number(self):
        self.assertEqual(check_sources.words_to_number("forty-five"), 45)
        self.assertEqual(check_sources.words_to_number("one hundred"), 100)
        self.assertIsNone(check_sources.words_to_number("banana"))


class CliTests(unittest.TestCase):
    def run_cli(self, video, sources):
        return subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "check_sources.py"),
                               os.path.join(FIX, video), os.path.join(FIX, sources)],
                              capture_output=True, text=True)

    def test_exit_codes(self):
        self.assertEqual(self.run_cli("good_video.md", "good_sources.md").returncode, 0)
        r = self.run_cli("bad_video.md", "bad_sources.md")
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAIL", r.stdout)

    def test_good_script_also_passes_the_existing_review(self):
        r = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "review_markdown.py"),
                            os.path.join(FIX, "good_video.md")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)


if __name__ == "__main__":
    unittest.main()
