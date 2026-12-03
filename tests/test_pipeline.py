"""Tests for the md-to-video scripts. No network needed.

Run from the repo root with the venv's Python:
    .venv\\Scripts\\python -m unittest discover -s tests -v

The pipeline test builds a real video from a tiny file, using a generated tone
instead of edge-tts audio. It is skipped if ffmpeg or Pillow is missing.
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "md-to-video", "scripts")
THEME = os.path.join(ROOT, "skills", "md-to-video", "assets", "theme.json")
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "AI_Engineering_sample.md")
sys.path.insert(0, SCRIPTS)

import make_subtitles  # noqa: E402
import project  # noqa: E402
import split_slides  # noqa: E402

sys.path.insert(0, SCRIPTS)
from ffmpeg_util import find_tool  # noqa: E402

try:
    import PIL  # noqa: F401
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False

TINY_MD = """# Tiny Test

## Why tests matter
Tests catch mistakes early. They make changes safer for everyone on the team.

## Keep it small
Small steps are easier to check. Ship often and fix quickly.
"""


def run_script(name, *args):
    """Run a script in isolated mode, as the skill does. Returns CompletedProcess."""
    return subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, name)] + list(args),
                          capture_output=True, text=True)


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="md2v_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path


class ProjectLayoutTests(TempDirCase):
    def test_default_name_strips_video_suffix(self):
        self.assertEqual(project.default_name("a/notes_video.md"), "notes")
        self.assertEqual(project.default_name("notes.md"), "notes")
        self.assertEqual(project.default_name("My_Video_Notes.md"), "My_Video_Notes")

    def test_default_root_is_output_next_to_markdown(self):
        md = os.path.join(self.tmp, "notes_video.md")
        self.assertEqual(project.project_root(md), os.path.join(self.tmp, "output", "notes"))
        self.assertEqual(project.project_root(md, out=self.tmp, name="x"),
                         os.path.join(self.tmp, "x"))

    def test_init_creates_folders(self):
        p = project.init(os.path.join(self.tmp, "proj"))
        for key in ("work", "final", "history"):
            self.assertTrue(os.path.isdir(p[key]), key)

    def make_final(self, root, name="x"):
        """Create the next final/vN holding an MP4, like a real assemble does."""
        d = project.new_version_dir(root)
        with open(os.path.join(d, name + ".mp4"), "wb") as f:
            f.write(b"x")
        return d

    def test_versions_count_up_and_ignore_other_folders(self):
        root = os.path.join(self.tmp, "proj")
        project.init(root)
        self.assertEqual(project.latest_version(root), 0)
        os.makedirs(os.path.join(root, "final", "notes_here"))
        for expected in (1, 2, 3):
            self.assertTrue(self.make_final(root).endswith("v%d" % expected))
        self.assertEqual(project.versions(root), [1, 2, 3])
        # v10 must sort after v9, not before.
        for n in range(4, 11):
            self.make_final(root)
        self.assertEqual(project.latest_version(root), 10)

    def test_empty_version_folder_is_not_a_version(self):
        # A failed build can leave an empty final/vN; it must not use up a number.
        root = os.path.join(self.tmp, "proj")
        project.init(root)
        self.make_final(root)                               # v1, real
        os.makedirs(os.path.join(root, "final", "v2"))       # leftover from a failure
        self.assertEqual(project.versions(root), [1])
        self.assertEqual(project.latest_version(root), 1)
        self.assertTrue(project.new_version_dir(root).endswith("v2"))   # v2 is reused

    def test_index_lists_projects_with_meta(self):
        out = os.path.join(self.tmp, "output")
        a = os.path.join(out, "alpha")
        project.init(a)
        vdir = self.make_final(a)
        with open(os.path.join(vdir, "meta.json"), "w") as f:
            json.dump({"duration_seconds": 125, "voice": "en-US-AriaNeural",
                       "created": "2026-01-02 03:04"}, f)
        project.init(os.path.join(out, "empty"))          # no final version: skipped
        path, n = project.write_index(out)
        self.assertEqual(n, 1)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("alpha", text)
        self.assertIn("2m 05s", text)
        self.assertIn("en-US-AriaNeural", text)
        self.assertNotIn("empty", text)


class SplitSlidesTests(TempDirCase):
    def test_tiny_file_gives_two_slides(self):
        data = split_slides.split(TINY_MD)
        self.assertEqual(data["slide_count"], 2)
        self.assertEqual([s["slide_num"] for s in data["slides"]], [1, 2])
        self.assertTrue(all(s["narration"].strip() for s in data["slides"]))

    def test_table_is_skipped_with_warning(self):
        md = TINY_MD + "\n## With table\nIntro sentence here.\n\n| a | b |\n|---|---|\n| 1 | 2 |\n"
        data = split_slides.split(md)
        self.assertTrue(any("table" in w.lower() for w in data["warnings"]))
        for s in data["slides"]:
            self.assertNotIn("|", s["narration"])

    def test_markdown_markup_is_removed(self):
        data = split_slides.split("# T\n\n## S\nThis is **bold** and `code` and [a link](http://x.y).\n")
        text = data["slides"][0]["narration"]
        for junk in ("**", "`", "](", "http"):
            self.assertNotIn(junk, text)

    def test_fixture_splits_into_many_slides(self):
        with open(FIXTURE, encoding="utf-8") as f:
            data = split_slides.split(f.read())
        self.assertGreaterEqual(data["slide_count"], 10)
        self.assertGreater(data["est_total_seconds"], 0)

    def test_cli_project_mode_writes_work_slides_json(self):
        md = self.write("tiny_video.md", TINY_MD)
        proj = os.path.join(self.tmp, "p")
        r = run_script("split_slides.py", md, "--project", proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.exists(os.path.join(proj, "work", "slides.json")))

    def test_cli_requires_output_or_project(self):
        md = self.write("tiny.md", TINY_MD)
        self.assertNotEqual(run_script("split_slides.py", md).returncode, 0)


class ReviewMarkdownTests(TempDirCase):
    def test_clean_file_passes(self):
        long = " ".join(["Sentences about testing are written in plain spoken prose."] * 8)
        md = self.write("ok.md", "# T\n\n## One\n%s\n\n## Two\n%s\n" % (long, long))
        r = run_script("review_markdown.py", md)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_text_outside_any_slide_is_an_error(self):
        md = self.write("bad.md", "# T\n\n## One\nSome words here.\n\n# Conclusion\nDropped text.\n")
        r = run_script("review_markdown.py", md)
        self.assertEqual(r.returncode, 1, r.stdout)


class ApplyPointsTests(TempDirCase):
    def test_points_and_title_are_merged_narration_untouched(self):
        proj = os.path.join(self.tmp, "p")
        project.init(proj)
        slides = split_slides.split(TINY_MD)
        with open(os.path.join(proj, "work", "slides.json"), "w", encoding="utf-8") as f:
            json.dump(slides, f)
        with open(os.path.join(proj, "work", "points.json"), "w", encoding="utf-8") as f:
            json.dump({"1": {"points": ["A", "B"], "title": "Short"}, "99": {"points": ["x"]}}, f)
        r = run_script("apply_points.py", "--project", proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no such slide", r.stdout)
        with open(os.path.join(proj, "work", "slides.json"), encoding="utf-8") as f:
            out = json.load(f)["slides"]
        self.assertEqual(out[0]["points"], ["A", "B"])
        self.assertEqual(out[0]["title"], "Short")
        self.assertEqual(out[0]["narration"], slides["slides"][0]["narration"])
        self.assertNotIn("points", out[1])

    def test_usage_on_bad_arguments(self):
        self.assertEqual(run_script("apply_points.py").returncode, 2)


class SubtitleHelperTests(unittest.TestCase):
    def test_srt_time(self):
        self.assertEqual(make_subtitles.srt_time(0), "00:00:00,000")
        self.assertEqual(make_subtitles.srt_time(3661.5), "01:01:01,500")
        self.assertEqual(make_subtitles.srt_time(59.9996), "00:01:00,000")

    def test_short_text_is_one_cue(self):
        self.assertEqual(make_subtitles.split_cue("Hello there world", 1.0, 2.0, 12),
                         [(1.0, 2.0, "Hello there world")])

    def test_long_text_is_split_in_order_covering_the_span(self):
        text = " ".join("word%d" % i for i in range(30))
        cues = make_subtitles.split_cue(text, 10.0, 20.0, 12)
        self.assertGreater(len(cues), 1)
        self.assertAlmostEqual(cues[0][0], 10.0)
        self.assertAlmostEqual(cues[-1][1], 20.0)
        for a, b in zip(cues, cues[1:]):
            self.assertAlmostEqual(a[1], b[0])
        self.assertEqual(" ".join(c[2] for c in cues), text)

    def test_two_lines_breaks_long_text_only(self):
        self.assertNotIn("\n", make_subtitles.two_lines("short line"))
        long = "this is a fairly long subtitle line that needs breaking in two"
        lines = make_subtitles.two_lines(long).split("\n")
        self.assertEqual(len(lines), 2)
        self.assertEqual(" ".join(lines), long)


@unittest.skipUnless(HAVE_PIL and find_tool("ffmpeg") and find_tool("ffprobe"),
                     "needs Pillow and ffmpeg")
class PipelineTests(TempDirCase):
    """split -> slides -> (fake audio) -> assemble -> subtitles, via --project."""

    def make_tone(self, path, seconds):
        rate = 22050
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(b"".join(struct.pack("<h", 0) for _ in range(int(rate * seconds))))

    def build_project(self):
        md = self.write("tiny_video.md", TINY_MD)
        r = run_script("project.py", "init", md)
        self.assertEqual(r.returncode, 0, r.stderr)
        proj = r.stdout.strip().splitlines()[-1]
        self.assertEqual(proj, os.path.join(self.tmp, "output", "tiny"))
        self.assertEqual(run_script("split_slides.py", md, "--project", proj).returncode, 0)
        r = run_script("build_slides.py", "--project", proj, "--theme", THEME)
        self.assertEqual(r.returncode, 0, r.stderr)
        adir = os.path.join(proj, "work", "audio")
        os.makedirs(adir)
        manifest = {"engine": "test", "voice": "test-voice", "slides": {}}
        for n in (1, 2):
            self.make_tone(os.path.join(adir, "slide_%02d.wav" % n), 1.0)
            manifest["slides"][str(n)] = {"file": "slide_%02d.wav" % n, "duration": 1.0}
        with open(os.path.join(adir, "audio_manifest.json"), "w") as f:
            json.dump(manifest, f)
        return proj

    def test_full_pipeline_and_versioning(self):
        proj = self.build_project()
        self.assertTrue(os.path.exists(os.path.join(proj, "work", "slides", "slide_01.png")))

        for expected in (1, 2):
            r = run_script("assemble_video.py", "--project", proj, "--preset", "ultrafast")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            vdir = os.path.join(proj, "final", "v%d" % expected)
            self.assertTrue(os.path.getsize(os.path.join(vdir, "tiny.mp4")) > 1000)
            with open(os.path.join(vdir, "meta.json")) as f:
                meta = json.load(f)
            self.assertEqual((meta["version"], meta["voice"], meta["slides"]),
                             (expected, "test-voice", 2))
            r = run_script("make_subtitles.py", "--project", proj)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            with open(os.path.join(vdir, "tiny.srt"), encoding="utf-8") as f:
                srt = f.read()
            self.assertIn("-->", srt)

        # Timeline lives in work/, not next to the video.
        self.assertTrue(os.path.exists(os.path.join(proj, "work", "timeline.json")))
        self.assertFalse(os.path.exists(os.path.join(proj, "final", "v2", "tiny.timeline.json")))
        # Duration: 2 slides x (1.0s audio + 0.6s pause).
        self.assertAlmostEqual(meta["duration_seconds"], 3.2, delta=0.2)

    def test_subtitles_need_a_final_version(self):
        proj = self.build_project()
        r = run_script("make_subtitles.py", "--project", proj)
        self.assertEqual(r.returncode, 1)
        self.assertIn("no final", r.stdout)

    def test_preview_does_not_create_a_version(self):
        proj = self.build_project()
        r = run_script("build_slides.py", "--project", proj, "--preview", "--slides", "1",
                       "--theme", THEME)
        self.assertEqual(r.returncode, 0, r.stderr)
        shutil.copytree(os.path.join(proj, "work", "audio"),
                        os.path.join(proj, "work", "preview", "audio"))
        r = run_script("assemble_video.py", "--project", proj, "--preview", "--preset", "ultrafast")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.exists(os.path.join(proj, "work", "preview", "preview.mp4")))
        self.assertEqual(project.versions(proj), [])


@unittest.skipUnless(HAVE_PIL, "needs Pillow")
class BuildSlidesTests(TempDirCase):
    def test_images_are_1080p_and_9x16_is_portrait(self):
        from PIL import Image
        proj = os.path.join(self.tmp, "p")
        project.init(proj)
        with open(os.path.join(proj, "work", "slides.json"), "w", encoding="utf-8") as f:
            json.dump(split_slides.split(TINY_MD), f)
        self.assertEqual(run_script("build_slides.py", "--project", proj, "--theme", THEME).returncode, 0)
        with Image.open(os.path.join(proj, "work", "slides", "slide_01.png")) as im:
            self.assertEqual(im.size, (1920, 1080))
        out = os.path.join(self.tmp, "portrait")
        r = run_script("build_slides.py", os.path.join(proj, "work", "slides.json"), out,
                       "--aspect", "9:16", "--slides", "2")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([f for f in os.listdir(out) if f.endswith(".png")], ["slide_02.png"])
        with Image.open(os.path.join(out, "slide_02.png")) as im:
            self.assertEqual(im.size, (1080, 1920))


if __name__ == "__main__":
    unittest.main()
