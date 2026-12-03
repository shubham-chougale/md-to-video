"""The default slide design is a neutral dark 'brand' style, and it is deterministic."""
import hashlib
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "md-to-video", "scripts")
ASSETS = os.path.join(ROOT, "skills", "md-to-video", "assets")
sys.path.insert(0, SCRIPTS)

try:
    import build_slides
    from PIL import Image  # noqa: F401
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False


@unittest.skipUnless(HAVE_PIL, "Pillow not installed")
class BrandThemeTests(unittest.TestCase):
    def test_theme_file_matches_builtin_default(self):
        with open(os.path.join(ASSETS, "theme.json"), encoding="utf-8") as f:
            theme = json.load(f)
        theme.pop("name", None)
        self.assertEqual(theme, build_slides.DEFAULT_THEME)
        self.assertEqual(theme["style"], "brand")

    def test_classic_theme_still_available(self):
        with open(os.path.join(ASSETS, "theme_classic.json"), encoding="utf-8") as f:
            self.assertNotIn("style", json.load(f))

    def _render(self, out, slide, theme):
        build_slides.render(slide, 1, 7, theme, (1920, 1080), 4, out)
        with open(out, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    def test_same_input_gives_identical_image(self):
        theme = dict(build_slides.DEFAULT_THEME, label="Deck")
        slide = {"title": "Hello", "points": ["one", "two"], "slide_num": 1}
        with tempfile.TemporaryDirectory() as tmp:
            a = self._render(os.path.join(tmp, "a.png"), slide, theme)
            b = self._render(os.path.join(tmp, "b.png"), slide, theme)
        self.assertEqual(a, b)

    def test_icon_override_changes_image(self):
        theme = dict(build_slides.DEFAULT_THEME, label="Deck")
        base = {"title": "Hello", "points": ["one"], "slide_num": 1}
        with tempfile.TemporaryDirectory() as tmp:
            a = self._render(os.path.join(tmp, "a.png"), base, theme)
            b = self._render(os.path.join(tmp, "b.png"), dict(base, icon="gear"), theme)
        self.assertNotEqual(a, b)


if __name__ == "__main__":
    unittest.main()
