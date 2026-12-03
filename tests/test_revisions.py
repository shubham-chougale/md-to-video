"""Tests for revision support: change detection, per-slide voice, history, pruning.

No network: speech synthesis is replaced by a fake that writes a few bytes.
Run: .venv\\Scripts\\python -m unittest discover -s tests -v
"""
import copy
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
import wave
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "md-to-video", "scripts")
THEME = os.path.join(ROOT, "skills", "md-to-video", "assets", "theme.json")
sys.path.insert(0, SCRIPTS)

import build_slides  # noqa: E402
import make_audio  # noqa: E402
import project  # noqa: E402
from ffmpeg_util import find_tool  # noqa: E402

try:
    import PIL  # noqa: F401
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False


def make_slides(n=4):
    return [{"slide_num": i, "title": "Title %d" % i, "topic": "Topic",
             "narration": "This is the narration for slide number %d. It has two sentences." % i,
             "points": ["Point %d.1" % i, "Point %d.2" % i]} for i in range(1, n + 1)]


def run_script(name, *args):
    return subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, name)] + list(args),
                          capture_output=True, text=True)


class TempDirCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="md2v_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def write_json(self, path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)


class FakeEngine:
    """Stands in for edge_synthesize: records calls, writes a small file."""
    def __init__(self, fail_on=None):
        self.calls = []
        self.fail_on = fail_on

    async def __call__(self, text, voice, rate, out_path):
        if self.fail_on and self.fail_on in text:
            raise RuntimeError("network down")
        self.calls.append((text, voice))
        with open(out_path, "wb") as f:
            f.write(("audio:" + voice + ":" + text).encode())
        sentence = text.split(".")[0] + "."
        return 2.5, [{"start": 0.0, "end": 2.5, "text": sentence}], []


class AudioChangeDetectionTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.proj = os.path.join(self.tmp, "p")
        project.init(self.proj)
        self.paths = project.paths(self.proj)
        self.slides = make_slides()
        self.fake = FakeEngine()
        patcher = unittest.mock.patch.object(make_audio, "edge_synthesize", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def save(self, slides=None):
        self.write_json(self.paths["slides_json"], {"slides": slides or self.slides})

    def run_audio(self, *extra):
        argv = ["make_audio.py", "--project", self.proj] + list(extra)
        buf = io.StringIO()
        with unittest.mock.patch.object(sys, "argv", argv), redirect_stdout(buf):
            code = make_audio.main()
        self.output = buf.getvalue()
        return code

    def manifest(self):
        with open(os.path.join(self.paths["audio_dir"], "audio_manifest.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_second_run_does_nothing(self):
        self.save()
        self.assertEqual(self.run_audio(), 0)
        self.assertEqual(len(self.fake.calls), 4)
        self.fake.calls.clear()
        self.assertEqual(self.run_audio(), 0)
        self.assertEqual(self.fake.calls, [])
        self.assertIn("0 generated", self.output)

    def test_editing_one_narration_regenerates_only_that_slide(self):
        self.save()
        self.run_audio()
        self.fake.calls.clear()
        edited = copy.deepcopy(self.slides)
        edited[1]["narration"] = "A completely new sentence. And another."
        self.save(edited)
        self.run_audio()
        self.assertEqual([c[0] for c in self.fake.calls], [edited[1]["narration"]])

    def test_whitespace_only_edit_is_not_a_change(self):
        self.save()
        self.run_audio()
        self.fake.calls.clear()
        edited = copy.deepcopy(self.slides)
        edited[0]["narration"] = "  " + edited[0]["narration"].replace(". ", ".\n\n") + " "
        self.save(edited)
        self.run_audio()
        self.assertEqual(self.fake.calls, [])

    def test_changing_points_or_title_does_not_touch_audio(self):
        self.save()
        self.run_audio()
        self.fake.calls.clear()
        edited = copy.deepcopy(self.slides)
        edited[2]["points"] = ["new"]
        edited[2]["title"] = "New title"
        self.save(edited)
        self.run_audio()
        self.assertEqual(self.fake.calls, [])

    def test_per_slide_voice_override_affects_only_that_slide(self):
        self.save()
        self.run_audio("--voice", "en-US-AriaNeural")
        self.fake.calls.clear()
        edited = copy.deepcopy(self.slides)
        edited[2]["voice"] = "en-GB-RyanNeural"
        self.save(edited)
        self.run_audio("--voice", "en-US-AriaNeural")
        self.assertEqual([c[1] for c in self.fake.calls], ["en-GB-RyanNeural"])
        m = self.manifest()
        self.assertEqual(m["slides"]["3"]["voice"], "en-GB-RyanNeural")
        self.assertEqual(m["slides"]["1"]["voice"], "en-US-AriaNeural")
        # Removing the override puts the slide back on the default voice.
        self.save()
        self.fake.calls.clear()
        self.run_audio("--voice", "en-US-AriaNeural")
        self.assertEqual([c[1] for c in self.fake.calls], ["en-US-AriaNeural"])

    def test_changing_default_voice_regenerates_all_but_overrides(self):
        slides = copy.deepcopy(self.slides)
        slides[0]["voice"] = "en-GB-RyanNeural"
        self.save(slides)
        self.run_audio("--voice", "en-US-AriaNeural")
        self.fake.calls.clear()
        self.run_audio("--voice", "en-IN-NeerjaNeural")
        self.assertEqual(sorted(c[1] for c in self.fake.calls), ["en-IN-NeerjaNeural"] * 3)

    def test_rate_change_regenerates(self):
        self.save()
        self.run_audio("--rate", "+0%")
        self.fake.calls.clear()
        self.run_audio("--rate", "-10%")
        self.assertEqual(len(self.fake.calls), 4)

    def test_force_regenerates_everything(self):
        self.save()
        self.run_audio()
        self.fake.calls.clear()
        self.run_audio("--force")
        self.assertEqual(len(self.fake.calls), 4)

    def test_reordering_reuses_audio_and_swapping_is_safe(self):
        self.save()
        self.run_audio()
        self.fake.calls.clear()
        swapped = copy.deepcopy(self.slides)
        swapped[0], swapped[2] = swapped[2], swapped[0]           # old 3 first, old 1 third
        for i, s in enumerate(swapped, 1):
            s["slide_num"] = i
        self.save(swapped)
        self.run_audio()
        self.assertEqual(self.fake.calls, [])                       # nothing re-synthesised
        self.assertIn("reused existing audio", self.output)
        with open(os.path.join(self.paths["audio_dir"], "slide_01.mp3"), "rb") as f:
            self.assertIn(b"slide number 3", f.read())              # right content in right slot
        with open(os.path.join(self.paths["audio_dir"], "slide_03.mp3"), "rb") as f:
            self.assertIn(b"slide number 1", f.read())

    def test_adding_a_slide_generates_only_the_new_one(self):
        self.save()
        self.run_audio()
        self.fake.calls.clear()
        more = make_slides(5)
        self.save(more)
        self.run_audio()
        self.assertEqual(len(self.fake.calls), 1)
        self.assertIn("slide number 5", self.fake.calls[0][0])

    def test_removed_slide_leaves_manifest_and_warns_about_orphan_file(self):
        self.save()
        self.run_audio()
        fewer = make_slides(3)
        self.save(fewer)
        self.run_audio()
        self.assertEqual(sorted(self.manifest()["slides"], key=int), ["1", "2", "3"])
        self.assertIn("slide_04.mp3", self.output)

    def test_failure_keeps_finished_slides_and_rerun_resumes(self):
        self.save()
        self.fake.fail_on = "slide number 3"
        self.assertEqual(self.run_audio(), 1)
        self.assertEqual(sorted(self.manifest()["slides"], key=int), ["1", "2"])
        self.fake.fail_on = None
        self.fake.calls.clear()
        self.assertEqual(self.run_audio(), 0)
        self.assertEqual(len(self.fake.calls), 2)                   # slides 3 and 4 only

    def test_slides_flag_leaves_others_and_warns_when_stale(self):
        self.save()
        self.run_audio()
        self.fake.calls.clear()
        edited = copy.deepcopy(self.slides)
        edited[3]["narration"] = "Changed text. Really."
        self.save(edited)
        self.run_audio("--slides", "1")
        self.assertEqual(self.fake.calls, [])
        self.assertIn("slide 4 audio is out of date", self.output)

    def test_legacy_manifest_without_hashes_is_adopted(self):
        """Audio made before hashes existed must not be regenerated if still valid."""
        self.save()
        adir = self.paths["audio_dir"]
        os.makedirs(adir)
        legacy = {"engine": "edge", "voice": "en-US-AriaNeural", "slides": {}}
        for s in self.slides:
            name = "slide_%02d.mp3" % s["slide_num"]
            with open(os.path.join(adir, name), "wb") as f:
                f.write(b"old")
            sentence = s["narration"].split(".")[0] + "."
            legacy["slides"][str(s["slide_num"])] = {
                "file": name, "duration": 3.0, "words": [],
                "timings": [{"start": 0, "end": 3, "text": sentence},
                            {"start": 3, "end": 5, "text": "It has two sentences."}]}
        self.write_json(os.path.join(adir, "audio_manifest.json"), legacy)
        self.run_audio("--voice", "en-US-AriaNeural")
        self.assertEqual(self.fake.calls, [])
        self.assertTrue(all("hash" in e for e in self.manifest()["slides"].values()))


@unittest.skipUnless(HAVE_PIL, "needs Pillow")
class ImageChangeDetectionTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.proj = os.path.join(self.tmp, "p")
        project.init(self.proj)
        self.paths = project.paths(self.proj)
        self.slides = make_slides(4)

    def build(self, slides=None, *extra):
        self.write_json(self.paths["slides_json"], {"slides": slides or self.slides})
        # Pinned to Pillow: these tests are about per-slide change detection, and must not depend on
        # whether the optional deck tools are installed. The deck renderer (where a neighbour's
        # layout can shift) is covered in test_deck.py.
        r = run_script("build_slides.py", "--project", self.proj, "--theme", THEME,
                       "--renderer", "pillow", *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_second_build_draws_nothing(self):
        self.assertIn("4 drawn", self.build())
        self.assertIn("0 drawn, 4 unchanged", self.build())

    def test_editing_points_redraws_only_that_slide(self):
        self.build()
        edited = copy.deepcopy(self.slides)
        edited[1]["points"] = ["Different point"]
        out = self.build(edited)
        self.assertIn("1 drawn, 3 unchanged", out)
        self.assertIn("slide_02.png", out)

    def test_narration_change_does_not_redraw(self):
        self.build()
        edited = copy.deepcopy(self.slides)
        edited[0]["narration"] = "Completely different words."
        self.assertIn("0 drawn", self.build(edited))

    def test_adding_a_slide_redraws_all_because_the_counter_changes(self):
        self.build()
        self.assertIn("5 drawn", self.build(make_slides(5)))

    def test_theme_change_redraws_all(self):
        self.build()
        with open(THEME, encoding="utf-8") as f:
            theme = json.load(f)
        theme["accent_color"] = "#FF0000"
        alt = os.path.join(self.tmp, "theme2.json")
        self.write_json(alt, theme)
        r = run_script("build_slides.py", "--project", self.proj, "--theme", alt)
        self.assertIn("4 drawn", r.stdout)

    def test_missing_image_is_redrawn_and_force_redraws_all(self):
        self.build()
        os.remove(os.path.join(self.paths["slides_dir"], "slide_03.png"))
        self.assertIn("1 drawn, 3 unchanged", self.build())
        self.assertIn("4 drawn", self.build(None, "--force"))

    def test_render_version_is_part_of_the_image_hash(self):
        self.build()
        with unittest.mock.patch.object(build_slides, "RENDER_VERSION", build_slides.RENDER_VERSION + 1):
            h_new = build_slides.image_hash(self.slides[0], 1, 4, {}, (1920, 1080), 4)
        h_old = build_slides.image_hash(self.slides[0], 1, 4, {}, (1920, 1080), 4)
        self.assertNotEqual(h_new, h_old)

    def test_unknown_slide_number_is_an_error(self):
        self.write_json(self.paths["slides_json"], {"slides": self.slides})
        r = run_script("build_slides.py", "--project", self.proj, "--slides", "99")
        self.assertEqual(r.returncode, 1)
        self.assertIn("no slide matches", r.stdout)

    def test_effective_theme_is_saved_for_history(self):
        self.build()
        with open(self.paths["theme"], encoding="utf-8") as f:
            self.assertIn("accent_color", json.load(f))


class NumberingTests(TempDirCase):
    def test_problem_detection(self):
        self.assertIsNone(project.numbering_problem(make_slides(3)))
        self.assertIsNone(project.numbering_problem([]))
        moved = make_slides(3)
        moved.insert(0, moved.pop(2))                        # nums 3,1,2
        self.assertIn("position 1 holds slide_num 3", project.numbering_problem(moved))
        dup = make_slides(3) + [dict(make_slides(1)[0])]      # nums 1,2,3,1
        self.assertIn("position 4", project.numbering_problem(dup))
        gap = make_slides(3)
        del gap[0]                                            # nums 2,3
        self.assertIsNotNone(project.numbering_problem(gap))

    def test_renumber_follows_file_order_and_reports_changes(self):
        path = os.path.join(self.tmp, "slides.json")
        moved = make_slides(4)
        moved.insert(0, moved.pop(2))                        # old 3 now first
        self.write_json(path, {"slide_count": 4, "slides": moved})
        changed = project.renumber_slides(path)
        self.assertEqual(changed, {3: 1, 1: 2, 2: 3})
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual([x["slide_num"] for x in data["slides"]], [1, 2, 3, 4])
        self.assertIn("slide number 3", data["slides"][0]["narration"])
        self.assertEqual(project.renumber_slides(path), {})  # second run changes nothing

    def test_renumber_updates_slide_count_after_removal(self):
        path = os.path.join(self.tmp, "slides.json")
        fewer = make_slides(4)
        del fewer[1]
        self.write_json(path, {"slide_count": 4, "slides": fewer})
        project.renumber_slides(path)
        with open(path, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["slide_count"], 3)

    def test_build_scripts_refuse_bad_numbering(self):
        proj = os.path.join(self.tmp, "p")
        p = project.init(proj)
        moved = make_slides(3)
        moved.insert(0, moved.pop(2))
        self.write_json(p["slides_json"], {"slides": moved})
        for script in ("build_slides.py", "make_audio.py"):
            r = run_script(script, "--project", proj)
            self.assertEqual(r.returncode, 1, script)
            self.assertIn("renumber", r.stdout, script)
        self.assertFalse(os.path.exists(p["slides_dir"]) and os.listdir(p["slides_dir"]))

    def test_renumber_cli(self):
        proj = os.path.join(self.tmp, "p")
        p = project.init(proj)
        moved = make_slides(3)
        moved.insert(0, moved.pop(2))
        self.write_json(p["slides_json"], {"slides": moved})
        r = run_script("project.py", "renumber", proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Renumbered 3", r.stdout)
        self.assertIn("already 1..N", run_script("project.py", "renumber", proj).stdout)


class ReorderWorkflowTests(TempDirCase):
    """Move slide blocks in slides.json, renumber, rebuild: no audio is regenerated."""

    def test_reorder_then_renumber_reuses_all_audio(self):
        proj = os.path.join(self.tmp, "p")
        paths = project.init(proj)
        slides = make_slides(4)
        self.write_json(paths["slides_json"], {"slides": slides})
        fake = FakeEngine()
        argv = ["make_audio.py", "--project", proj, "--voice", "en-US-AriaNeural"]
        with unittest.mock.patch.object(make_audio, "edge_synthesize", fake):
            with unittest.mock.patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()):
                self.assertEqual(make_audio.main(), 0)
            self.assertEqual(len(fake.calls), 4)
            fake.calls.clear()
            slides.insert(0, slides.pop(3))                   # move last slide to the front
            self.write_json(paths["slides_json"], {"slides": slides})
            buf = io.StringIO()
            with unittest.mock.patch.object(sys, "argv", argv), redirect_stdout(buf):
                self.assertEqual(make_audio.main(), 1)        # refused until renumbered
            self.assertIn("renumber", buf.getvalue())
            self.assertEqual(fake.calls, [])
            project.renumber_slides(paths["slides_json"])
            with unittest.mock.patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()):
                self.assertEqual(make_audio.main(), 0)
            self.assertEqual(fake.calls, [])                  # all reused
        with open(os.path.join(paths["audio_dir"], "slide_01.mp3"), "rb") as f:
            self.assertIn(b"slide number 4", f.read())
        with open(os.path.join(paths["audio_dir"], "audio_manifest.json"), encoding="utf-8") as f:
            m = json.load(f)
        self.assertEqual(sorted(m["slides"], key=int), ["1", "2", "3", "4"])


class RateArgumentTests(unittest.TestCase):
    def test_space_form_of_negative_rate_is_joined(self):
        self.assertEqual(project.join_rate_arg(["--rate", "-5%", "--slides", "1"]),
                         ["--rate=-5%", "--slides", "1"])
        self.assertEqual(project.join_rate_arg(["--rate", "+10%"]), ["--rate=+10%"])

    def test_other_arguments_are_untouched(self):
        for argv in (["--rate=-5%"], ["--rate", "fast"], ["--voice", "-5%"], ["--rate"], []):
            self.assertEqual(project.join_rate_arg(argv), argv)

    def test_real_cli_accepts_negative_rate_with_a_space(self):
        # Previously: "error: argument --rate: expected one argument".
        for script in ("make_audio.py", "voice_samples.py"):
            r = run_script(script, "missing.json", "out", "--rate", "-5%")
            self.assertNotIn("expected one argument", r.stderr, script)


class HistoryAndPruneTests(TempDirCase):
    def make_version(self, root, n):
        d = project.version_dir(root, n)
        os.makedirs(d)
        with open(os.path.join(d, "x.mp4"), "wb") as f:
            f.write(b"x")

    def test_snapshot_copies_slides_and_theme(self):
        root = os.path.join(self.tmp, "p")
        p = project.init(root)
        self.write_json(p["slides_json"], {"slides": [{"slide_num": 1}]})
        self.write_json(p["theme"], {"background": "#000000"})
        self.assertEqual(sorted(project.snapshot_history(root, 2)), ["slides.json", "theme.json"])
        with open(os.path.join(root, "history", "v2", "theme.json")) as f:
            self.assertEqual(json.load(f)["background"], "#000000")

    def test_snapshot_without_theme_copies_what_exists(self):
        root = os.path.join(self.tmp, "p")
        p = project.init(root)
        self.write_json(p["slides_json"], {"slides": []})
        self.assertEqual(project.snapshot_history(root, 1), ["slides.json"])

    def test_prune_keeps_newest_and_never_touches_history(self):
        root = os.path.join(self.tmp, "p")
        project.init(root)
        for n in range(1, 7):
            self.make_version(root, n)
            os.makedirs(os.path.join(root, "history", "v%d" % n))
        self.assertEqual(project.prune_finals(root, 3), [1, 2, 3])
        self.assertEqual(project.versions(root), [4, 5, 6])
        self.assertEqual(len(os.listdir(os.path.join(root, "history"))), 6)

    def test_final_size_counts_all_versions(self):
        root = os.path.join(self.tmp, "p")
        project.init(root)
        for n in (1, 2):
            self.make_version(root, n)
            with open(os.path.join(project.version_dir(root, n), "big.bin"), "wb") as f:
                f.write(b"0" * 500000)
        self.assertAlmostEqual(project.final_size_mb(root), 1.0, delta=0.01)

    def test_prune_with_zero_keeps_everything_and_few_versions_untouched(self):
        root = os.path.join(self.tmp, "p")
        project.init(root)
        for n in (1, 2):
            self.make_version(root, n)
        self.assertEqual(project.prune_finals(root, 3), [])
        self.assertEqual(project.prune_finals(root, 0), [])
        self.assertEqual(project.versions(root), [1, 2])

    def test_locked_folder_is_skipped_with_an_error_not_a_crash(self):
        root = os.path.join(self.tmp, "p")
        project.init(root)
        for n in range(1, 5):
            self.make_version(root, n)
        real_rmtree = shutil.rmtree

        def locked(path, *a, **kw):
            if path.endswith("v1"):
                raise PermissionError("[WinError 32] in use by another process")
            return real_rmtree(path, *a, **kw)

        errors = []
        with unittest.mock.patch("shutil.rmtree", locked):
            removed = project.prune_finals(root, 2, errors)
        self.assertEqual(removed, [2])                        # v2 still deleted
        self.assertEqual([n for n, _ in errors], [1])
        self.assertEqual(project.versions(root), [1, 3, 4])   # v1 left in place

    def test_prune_cli(self):
        root = os.path.join(self.tmp, "p")
        project.init(root)
        for n in range(1, 5):
            self.make_version(root, n)
        r = run_script("project.py", "prune", root, "--keep", "2")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(project.versions(root), [3, 4])

    def test_index_shows_extra_voices(self):
        out = os.path.join(self.tmp, "output")
        a = os.path.join(out, "alpha")
        project.init(a)
        self.make_version(a, 1)
        self.write_json(os.path.join(project.version_dir(a, 1), "meta.json"),
                        {"voice": "en-US-AriaNeural", "voices": ["en-GB-RyanNeural", "en-US-AriaNeural"],
                         "duration_seconds": 60})
        path, _ = project.write_index(out)
        with open(path, encoding="utf-8") as f:
            self.assertIn("en-US-AriaNeural (+1)", f.read())


@unittest.skipUnless(HAVE_PIL and find_tool("ffmpeg") and find_tool("ffprobe"),
                     "needs Pillow and ffmpeg")
class AssembleHistoryPruneTests(TempDirCase):
    def test_each_assemble_snapshots_and_nothing_is_deleted_by_default(self):
        proj = os.path.join(self.tmp, "p")
        p = project.init(proj)
        self.write_json(p["slides_json"], {"slides": make_slides(2)})
        self.assertEqual(run_script("build_slides.py", "--project", proj, "--theme", THEME).returncode, 0)
        adir = p["audio_dir"]
        os.makedirs(adir)
        manifest = {"engine": "test", "voice": "v1", "slides": {}}
        for n in (1, 2):
            with wave.open(os.path.join(adir, "slide_%02d.wav" % n), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(8000)
                w.writeframes(struct.pack("<h", 0) * 8000)
            manifest["slides"][str(n)] = {"file": "slide_%02d.wav" % n, "duration": 1.0,
                                          "voice": "v1" if n == 1 else "v2"}
        self.write_json(os.path.join(adir, "audio_manifest.json"), manifest)

        outputs = []
        for i in range(1, 5):
            # Edit the script between versions so each snapshot differs.
            self.write_json(p["slides_json"], {"slides": make_slides(2), "revision": i})
            r = run_script("assemble_video.py", "--project", proj, "--preset", "ultrafast")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("history/v%d" % i, r.stdout)
            outputs.append(r.stdout)
        self.assertEqual(project.versions(proj), [1, 2, 3, 4])        # nothing deleted
        for out in outputs[:3]:                                       # up to 3 versions: no prune warning
            self.assertNotIn("final versions", out)
        self.assertIn("4 final versions", outputs[3])                 # the 4th warns, with a command
        self.assertIn("Nothing was deleted", outputs[3])
        self.assertIn('project.py" prune', outputs[3])        # full path to the script, then the command
        self.assertNotIn("Pruned", outputs[3])
        for i in range(1, 5):                                         # history has all four
            with open(os.path.join(proj, "history", "v%d" % i, "slides.json")) as f:
                self.assertEqual(json.load(f)["revision"], i)
            self.assertTrue(os.path.exists(os.path.join(proj, "history", "v%d" % i, "theme.json")))
        with open(os.path.join(project.version_dir(proj, 4), "meta.json")) as f:
            self.assertEqual(json.load(f)["voices"], ["v1", "v2"])

        # Deleting happens only on request.
        r = run_script("assemble_video.py", "--project", proj, "--preset", "ultrafast", "--keep", "3")
        self.assertEqual(project.versions(proj), [3, 4, 5])
        self.assertIn("Pruned old final version(s): v1, v2", r.stdout)
        r = run_script("project.py", "prune", proj, "--keep", "1")
        self.assertEqual(project.versions(proj), [5])


class WavEngine(FakeEngine):
    """Fake speech engine that writes a real 1-second WAV, so ffmpeg can assemble it."""
    async def __call__(self, text, voice, rate, out_path):
        self.calls.append((text, voice))
        with wave.open(out_path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(8000)
            w.writeframes(struct.pack("<h", 0) * 8000)
        return 1.0, [{"start": 0.0, "end": 1.0, "text": text.split(".")[0] + "."}], []


@unittest.skipUnless(HAVE_PIL and find_tool("ffmpeg") and find_tool("ffprobe"),
                     "needs Pillow and ffmpeg")
class StaleAssembleWarningTests(TempDirCase):
    def setUp(self):
        super().setUp()
        self.proj = os.path.join(self.tmp, "p")
        self.paths = project.init(self.proj)
        self.slides = make_slides(2)
        self.write_json(self.paths["slides_json"], {"slides": self.slides})
        self.fake = WavEngine()

    def build(self):
        argv = ["make_audio.py", "--project", self.proj, "--voice", "en-US-AriaNeural"]
        with unittest.mock.patch.object(make_audio, "edge_synthesize", self.fake), \
                unittest.mock.patch.object(sys, "argv", argv), redirect_stdout(io.StringIO()):
            self.assertEqual(make_audio.main(), 0)
        r = run_script("build_slides.py", "--project", self.proj, "--theme", THEME)
        self.assertEqual(r.returncode, 0, r.stderr)

    def assemble(self):
        r = run_script("assemble_video.py", "--project", self.proj, "--preset", "ultrafast")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def test_fresh_build_has_no_stale_warning(self):
        self.build()
        self.assertNotIn("does not match", self.assemble())

    def test_edited_narration_warns_but_still_builds(self):
        self.build()
        edited = copy.deepcopy(self.slides)
        edited[1]["narration"] = "Brand new words that were never spoken."
        self.write_json(self.paths["slides_json"], {"slides": edited})
        out = self.assemble()
        self.assertIn("audio for slide(s) 2 does not match", out)
        self.assertNotIn("audio for slide(s) 1", out)
        self.assertEqual(project.versions(self.proj), [1])        # it still built
        self.build()                                              # fixing it silences the warning
        self.assertNotIn("does not match", self.assemble())

    def test_edited_points_warn_about_the_image_only(self):
        self.build()
        edited = copy.deepcopy(self.slides)
        edited[0]["points"] = ["changed but not rebuilt"]
        self.write_json(self.paths["slides_json"], {"slides": edited})
        out = self.assemble()
        self.assertIn("image for slide(s) 1 does not match", out)
        self.assertNotIn("audio for slide", out)

    def test_unverifiable_old_audio_is_not_reported(self):
        # Audio from before hashes existed with no sentence text (old offline voice).
        self.build()
        path = os.path.join(self.paths["audio_dir"], "audio_manifest.json")
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
        for e in m["slides"].values():
            e.pop("hash", None)
            e["timings"] = []
        self.write_json(path, m)
        self.assertNotIn("audio for slide", self.assemble())

    def test_manifest_records_the_speaking_rate(self):
        self.build()
        with open(os.path.join(self.paths["audio_dir"], "audio_manifest.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["rate"], "+0%")

    def test_broken_numbering_is_reported(self):
        self.build()
        moved = copy.deepcopy(self.slides)
        moved.reverse()
        self.write_json(self.paths["slides_json"], {"slides": moved})
        self.assertIn("renumber", self.assemble())


if __name__ == "__main__":
    unittest.main()
