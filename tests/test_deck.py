"""Tests for the editable-deck renderer (build_deck.js, render_deck.py, build_slides.py).

The JS tests need Node and `npm install` in the skill folder; the render test also
needs LibreOffice and PyMuPDF. Each is skipped when its tools are missing.

Run from the repo root:  python -m unittest tests.test_deck -v
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, "skills", "md-to-video")
SCRIPTS = os.path.join(SKILL, "scripts")
THEME = os.path.join(SKILL, "assets", "theme.json")
sys.path.insert(0, SCRIPTS)

import render_deck  # noqa: E402

HAVE_JS = bool(shutil.which("node")) and os.path.isdir(os.path.join(SKILL, "node_modules", "pptxgenjs"))
try:
    import PIL  # noqa: F401
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False
HAVE_RENDER = HAVE_JS and render_deck.available()[0]


def make_slides(n=9):
    """A deck exercising every layout path: stat, flow, 1/2/3/4/5 points."""
    shapes = [
        ["Claude helps you build faster.", "It reads your whole codebase."],              # 2
        ["Cut review time by 40% with checks.", "Keep humans in the loop.", "Ship daily."],  # stat
        ["Plan the work.", "Write the code.", "Run the tests.", "Review the diff."],      # 4
        ["One idea carries the whole slide."],                                           # 1
        ["First point.", "Second point.", "Third point."],                                # 3
        ["A.", "B.", "C.", "D.", "E."],                                                   # 5
        ["Another single idea."],
        ["Left side.", "Right side."],
    ]
    slides = [{"slide_num": 1, "title": "The Deck", "topic": "Intro", "narration": "Welcome to the deck.",
               "points": ["Why it matters"]}]
    for i in range(2, n + 1):
        pts = shapes[(i - 2) % len(shapes)]
        title = "How the process works" if i == 4 else "Slide %d title" % i
        slides.append({"slide_num": i, "title": title, "topic": "Topic %d" % i,
                       "narration": "Narration for slide %d, spoken verbatim." % i, "points": pts})
    return {"title": "The Deck", "slides": slides}


def write_inputs(tmp, data=None):
    sj, bj = os.path.join(tmp, "slides.json"), os.path.join(tmp, "brand.json")
    with open(sj, "w", encoding="utf-8") as f:
        json.dump(data or make_slides(), f)
    with open(THEME, encoding="utf-8") as f:
        brand = json.load(f)
    with open(bj, "w", encoding="utf-8") as f:
        json.dump(brand, f)
    return sj, bj


def run_js(sj, bj, out, *extra):
    return subprocess.run(["node", os.path.join(SCRIPTS, "build_deck.js"), sj, bj, out, *extra],
                          capture_output=True, text=True, cwd=SKILL)


@unittest.skipUnless(HAVE_JS, "node or pptxgenjs missing")
class BuildDeckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="md2v_deck_")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def build(self, data=None, *extra):
        sj, bj = write_inputs(self.tmp, data)
        out = os.path.join(self.tmp, "deck.pptx")
        proc = run_js(sj, bj, out, *extra)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with open(os.path.join(self.tmp, "deck.layout.json"), encoding="utf-8") as f:
            return out, json.load(f), proc.stdout

    def test_layout_rules(self):
        _, report, _ = self.build()
        layouts = [s["layout"] for s in report["slides"]]
        self.assertEqual(layouts[0], "title")
        self.assertEqual(layouts.count("title"), 1, "title layout only on slide 1")
        for a, b in zip(layouts, layouts[1:]):
            self.assertNotEqual(a, b, "no two consecutive slides share a layout: %s" % layouts)
        self.assertEqual(report["warnings"], [])
        self.assertIn("stat", layouts)
        self.assertIn("flow", layouts)   # slide 4's title says "process"

    def test_every_point_count_gets_a_layout(self):
        data = make_slides(9)
        _, report, _ = self.build(data)
        self.assertEqual(len(report["slides"]), 9)

    def test_notes_are_the_narration_verbatim(self):
        out, _, _ = self.build()
        with zipfile.ZipFile(out) as z:
            notes = " ".join(z.read(n).decode("utf-8") for n in z.namelist()
                             if n.startswith("ppt/notesSlides/notesSlide") and n.endswith(".xml"))
        for i in range(2, 10):
            self.assertIn("Narration for slide %d, spoken verbatim." % i, notes)

    def test_portrait_slide_size(self):
        out, report, _ = self.build(None, "--aspect", "9:16")
        self.assertEqual(report["aspect"], "9:16")
        with zipfile.ZipFile(out) as z:
            pres = z.read("ppt/presentation.xml").decode("utf-8")
        cx, cy = (int(x) for x in re.search(r'<p:sldSz cx="(\d+)" cy="(\d+)"', pres).groups())
        self.assertLess(cx, cy)
        self.assertAlmostEqual(cy / cx, 16 / 9, places=2)

    def test_warns_on_thank_you_closer_and_long_points(self):
        data = make_slides(4)
        data["slides"][-1]["title"] = "Thank you"
        data["slides"][1]["points"] = ["x" * 120, "short"]
        _, report, stdout = self.build(data)
        text = " ".join(report["warnings"])
        self.assertIn("Thank you", text)
        self.assertIn("110 characters", text)
        self.assertIn("WARNING:", stdout)

    def test_stat_layout_only_for_real_metrics(self):
        def layout_for(point):
            data = {"title": "T", "slides": [
                {"slide_num": 1, "title": "T", "narration": "x", "points": ["Intro"]},
                {"slide_num": 2, "title": "S", "narration": "x", "points": [point, "Other point."]}]}
            _, report, _ = self.build(data)
            return report["slides"][1]["layout"]
        for metric in ("Cut time by 40% overall.", "It is 3x faster.", "It costs $2M a year.", "Over 500k users."):
            self.assertEqual(layout_for(metric), "stat", metric)
        for plain in ("In 2024 Claude shipped agents.", "Version 4.5 is out.", "Use 3 steps.", "Top 10 tips."):
            self.assertNotEqual(layout_for(plain), "stat", plain)

    def test_points_fall_back_to_narration(self):
        data = {"title": "T", "slides": [
            {"slide_num": 1, "title": "T", "topic": "", "narration": "Hello there. More."},
            {"slide_num": 2, "title": "No points", "topic": "x",
             "narration": "First para. Extra.\n\nSecond para here. Extra.",
             "paragraphs": ["First para. Extra.", "Second para here. Extra."]}]}
        _, report, _ = self.build(data)
        self.assertEqual(report["warnings"], [])


SNIPPET = "def new_version_dir(root):\n    d = version_dir(root, latest_version(root) + 1)\n    os.makedirs(d, exist_ok=True)\n    return d"


def code_deck(extra_slides=None):
    code = {"file": "scripts/project.py", "lines": "119-123", "lang": "python", "text": SNIPPET}
    slides = [
        {"slide_num": 1, "title": "How versions work", "topic": "Intro", "narration": "n", "points": ["Why"]},
        {"slide_num": 2, "title": "Picking the next folder", "topic": "Code", "narration": "n",
         "points": ["Counts up from the latest", "Creates the folder"], "code": code},
        {"slide_num": 3, "title": "Same again, no points", "topic": "Code", "narration": "n", "code": code},
        {"slide_num": 4, "title": "Wrap up", "topic": "End", "narration": "n", "points": ["One", "Two", "Three"]},
    ] + (extra_slides or [])
    return {"title": "Versions", "slides": slides}


@unittest.skipUnless(HAVE_JS, "node or pptxgenjs missing")
class CodeLayoutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="md2v_code_")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def build(self, data, *extra):
        sj, bj = write_inputs(self.tmp, data)
        out = os.path.join(self.tmp, "deck.pptx")
        proc = run_js(sj, bj, out, *extra)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        with open(os.path.join(self.tmp, "deck.layout.json"), encoding="utf-8") as f:
            return out, json.load(f), proc.stdout

    def test_slide_with_code_plans_as_code_layout(self):
        _, report, _ = self.build(code_deck())
        layouts = [s["layout"] for s in report["slides"]]
        self.assertEqual(layouts[:3], ["title", "code", "code"])   # consecutive code slides keep the panel
        self.assertNotEqual(layouts[3], "code")                      # slides without code never use it
        self.assertEqual(report["slides"][1]["code"], "scripts/project.py:119-123")
        self.assertEqual(report["warnings"], [])
        text = " ".join(_deck_text(self.tmp))
        self.assertIn("def new_version_dir(root):", text)
        self.assertIn("scripts/project.py", text)

    def test_plan_only_shows_the_code(self):
        sj, _ = write_inputs(self.tmp, code_deck())
        proc = run_js(sj, "-", "-", "--plan-only")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("[code scripts/project.py:119-123]", proc.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "deck.pptx")))

    def test_portrait_code_layout_builds(self):
        _, report, _ = self.build(code_deck(), "--aspect", "9:16")
        self.assertEqual(report["slides"][1]["layout"], "code")

    def test_overlong_or_wide_snippet_warns(self):
        long_code = {"file": "a.py", "lines": "1-13", "lang": "python", "text": "\n".join("x = %d" % i for i in range(13))}
        wide_code = {"file": "b.py", "lines": "1-1", "lang": "python", "text": "y = '" + "z" * 95 + "'"}
        data = code_deck([
            {"slide_num": 5, "title": "Long", "topic": "t", "narration": "n", "points": ["p"], "code": long_code},
            {"slide_num": 6, "title": "Wide", "topic": "t", "narration": "n", "points": ["p"], "code": wide_code}])
        _, report, _ = self.build(data)
        joined = " ".join(report["warnings"])
        self.assertIn("slide 5: code snippet has 13 lines", joined)
        self.assertIn("slide 6: a code line is over 90 characters", joined)


def _deck_text(tmp):
    with zipfile.ZipFile(os.path.join(tmp, "deck.pptx")) as z:
        return [z.read(n).decode("utf-8") for n in z.namelist()
                if n.startswith("ppt/slides/slide") and n.endswith(".xml")]


class ApplyPointsCodeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="md2v_apc_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.slides = os.path.join(self.tmp, "slides.json")
        self.points = os.path.join(self.tmp, "points.json")
        with open(self.slides, "w", encoding="utf-8") as f:
            json.dump({"slides": [{"slide_num": 1, "title": "T", "narration": "Spoken words."},
                                  {"slide_num": 2, "title": "U", "narration": "More words."}]}, f)

    def apply(self, points):
        with open(self.points, "w", encoding="utf-8") as f:
            json.dump(points, f)
        r = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "apply_points.py"),
                            self.slides, self.points], capture_output=True, text=True)
        with open(self.slides, encoding="utf-8") as f:
            return r, json.load(f)["slides"]

    def test_valid_code_is_merged_and_narration_untouched(self):
        code = {"file": "src/a.py", "lines": "1-2", "text": "a = 1\nb = 2"}
        r, slides = self.apply({"1": {"points": ["P"], "code": code}})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(slides[0]["code"], {"file": "src/a.py", "lines": "1-2", "lang": "python",
                                             "text": "a = 1\nb = 2"})
        self.assertEqual(slides[0]["narration"], "Spoken words.")
        self.assertNotIn("code", slides[1])

    def test_null_removes_code(self):
        code = {"file": "src/a.py", "lines": "1", "text": "a = 1"}
        self.apply({"1": {"code": code}})
        r, slides = self.apply({"1": {"code": None}})
        self.assertEqual(r.returncode, 0)
        self.assertNotIn("code", slides[0])

    def test_bad_code_is_an_error_and_nothing_is_written(self):
        cases = {
            "13 lines": {"file": "a.py", "lines": "1-13", "text": "\n".join("x" * 3 for _ in range(13))},
            "wide line": {"file": "a.py", "lines": "1", "text": "y" * 91},
            "no text": {"file": "a.py", "lines": "1"},
            "no file": {"lines": "1", "text": "x"},
            "bad lines": {"file": "a.py", "lines": "ten", "text": "x"},
        }
        for name, code in cases.items():
            r, slides = self.apply({"1": {"points": ["P"], "code": code}})
            self.assertEqual(r.returncode, 1, name)
            self.assertIn("ERROR", r.stdout, name)
            self.assertNotIn("points", slides[0], name)       # nothing merged
            self.assertNotIn("code", slides[0], name)


@unittest.skipUnless(HAVE_PIL, "Pillow missing")
class PillowCodeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="md2v_pc_")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def render(self, *flags):
        sj, _ = write_inputs(self.tmp, code_deck())
        out = os.path.join(self.tmp, "slides")
        proc = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "build_slides.py"), sj, out,
                               "--theme", THEME, "--renderer", "pillow", *flags], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        return out, proc.stdout

    def test_pillow_draws_the_panel_for_code_slides(self):
        from PIL import Image, ImageChops
        import build_slides
        if build_slides.find_mono_font(20) is None:
            self.skipTest("no monospace font on this machine")
        out, _ = self.render()
        plain = Image.open(os.path.join(out, "slide_04.png"))
        code = Image.open(os.path.join(out, "slide_02.png"))
        self.assertEqual(code.size, (1920, 1080))
        # The panel is a near-black block: count very dark pixels inside the left column.
        hist = code.crop((100, 300, 1100, 1000)).convert("L").histogram()
        self.assertGreater(sum(hist[:12]), 20000)
        self.assertIsNotNone(ImageChops.difference(plain, code).getbbox())

    def test_no_monospace_font_falls_back_to_a_normal_slide_with_a_warning(self):
        import build_slides
        orig = build_slides.find_mono_font
        build_slides.find_mono_font = lambda size: None
        build_slides._mono_warned = False
        try:
            self.assertIsNone(build_slides.code_panel(code_deck()["slides"][1], 900, 400, 1.0))
        finally:
            build_slides.find_mono_font = orig
            build_slides._mono_warned = False


class RendererChoiceTests(unittest.TestCase):
    def test_pillow_is_always_available(self):
        import build_slides
        self.assertEqual(build_slides.choose_renderer("pillow"), ("pillow", ""))

    def test_forced_pptx_reports_why_when_unavailable(self):
        import build_slides
        orig = build_slides.deck_available
        build_slides.deck_available = lambda: (False, "LibreOffice (soffice) not found")
        try:
            self.assertEqual(build_slides.choose_renderer("pptx"), (None, "LibreOffice (soffice) not found"))
            r, why = build_slides.choose_renderer("auto")
            self.assertEqual(r, "pillow")
            self.assertIn("LibreOffice", why)
        finally:
            build_slides.deck_available = orig

    def test_auto_picks_pptx_when_available(self):
        import build_slides
        orig = build_slides.deck_available
        build_slides.deck_available = lambda: (True, "")
        try:
            self.assertEqual(build_slides.choose_renderer("auto"), ("pptx", ""))
        finally:
            build_slides.deck_available = orig


class BurnStyleTests(unittest.TestCase):
    def test_burned_subtitles_use_an_explicit_small_style_clear_of_the_footer(self):
        import make_subtitles
        style = dict(kv.split("=") for kv in make_subtitles.BURN_STYLE.split(","))
        # libass default is FontSize 16 on a 288-unit frame: huge in 9:16 and over the slide footer.
        self.assertLess(int(style["FontSize"]), 16)
        self.assertGreaterEqual(int(style["MarginV"]), 25)


@unittest.skipUnless(HAVE_PIL, "Pillow missing")
class FallbackTests(unittest.TestCase):
    def test_pillow_renderer_still_works_and_records_renderer(self):
        tmp = tempfile.mkdtemp(prefix="md2v_fb_")
        self.addCleanup(shutil.rmtree, tmp, True)
        sj, _ = write_inputs(tmp, make_slides(3))
        out = os.path.join(tmp, "slides")
        proc = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "build_slides.py"), sj, out,
                               "--theme", THEME, "--renderer", "pillow"], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        with open(os.path.join(out, "slides_manifest.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["settings"]["renderer"], "pillow")
        self.assertTrue(os.path.isfile(os.path.join(out, "slide_01.png")))


@unittest.skipUnless(HAVE_RENDER, "LibreOffice / PyMuPDF / pptxgenjs missing")
class RenderTests(unittest.TestCase):
    def test_build_slides_renders_deck_pngs_at_video_size(self):
        from PIL import Image
        tmp = tempfile.mkdtemp(prefix="md2v_render_")
        self.addCleanup(shutil.rmtree, tmp, True)
        work = os.path.join(tmp, "work")
        os.makedirs(work)
        sj = os.path.join(work, "slides.json")
        with open(sj, "w", encoding="utf-8") as f:
            json.dump(make_slides(4), f)
        out = os.path.join(work, "slides")
        cmd = [sys.executable, "-I", os.path.join(SCRIPTS, "build_slides.py"), sj, out, "--theme", THEME,
               "--renderer", "pptx"]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertTrue(os.path.isfile(os.path.join(work, "deck.pptx")))
        for n in (1, 2, 3, 4):
            with Image.open(os.path.join(out, "slide_%02d.png" % n)) as im:
                self.assertEqual(im.size, (1920, 1080))
        with open(os.path.join(out, "slides_manifest.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["settings"]["renderer"], "pptx")
        # Relative paths work too (node runs from the skill folder, so paths must be made absolute).
        rel = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "build_slides.py"), "slides.json",
                              "rel_out", "--theme", THEME, "--renderer", "pptx"],
                             capture_output=True, text=True, cwd=work)
        self.assertEqual(rel.returncode, 0, rel.stderr + rel.stdout)
        self.assertTrue(os.path.isfile(os.path.join(work, "rel_out", "slide_04.png")))
        # Second run: nothing changed, nothing redrawn.
        again = subprocess.run(cmd, capture_output=True, text=True)
        self.assertIn("0 drawn, 4 unchanged", again.stdout)


@unittest.skipUnless(HAVE_RENDER, "LibreOffice / PyMuPDF / pptxgenjs missing")
class NeighbourLayoutTests(unittest.TestCase):
    def test_editing_one_slide_redraws_a_neighbour_whose_layout_shifts(self):
        tmp = tempfile.mkdtemp(prefix="md2v_nb_")
        self.addCleanup(shutil.rmtree, tmp, True)
        work = os.path.join(tmp, "work")
        os.makedirs(work)
        sj, out = os.path.join(work, "slides.json"), os.path.join(work, "slides")

        def deck(first_points):
            slides = [{"slide_num": 1, "title": "T", "topic": "", "narration": "n", "points": ["Intro"]}]
            for i, pts in enumerate([first_points, ["A one.", "B two.", "C three."], ["D four.", "E five.", "F six."]], 2):
                slides.append({"slide_num": i, "title": "Slide %d" % i, "topic": "", "narration": "n", "points": pts})
            with open(sj, "w", encoding="utf-8") as f:
                json.dump({"title": "T", "slides": slides}, f)

        def build():
            r = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "build_slides.py"), sj, out,
                                "--theme", THEME, "--renderer", "pptx"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
            with open(os.path.join(out, "slides_manifest.json"), encoding="utf-8") as f:
                return r.stdout, json.load(f)["layouts"]

        deck(["P one.", "Q two.", "R three."])
        _, before = build()
        deck(["Cut cost by 40% now.", "Q two.", "R three."])      # slide 2 becomes a stat
        stdout, after = build()
        self.assertEqual(after["2"], "stat")
        changed = [n for n in ("3", "4") if before[n] != after[n]]
        self.assertTrue(changed, "test setup: a neighbour's layout should shift: %s -> %s" % (before, after))
        # Slide 2 plus every neighbour whose layout shifted is redrawn, though its own content is unchanged.
        self.assertIn("%d drawn" % (1 + len(changed)), stdout)


if __name__ == "__main__":
    unittest.main()
