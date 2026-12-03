#!/usr/bin/env python3
"""Render one slide image (PNG) per slide from slides.json.

Each slide shows the topic (small label), the title, and up to a few key points.
Key points come from the slide's optional "points" list in slides.json; if
absent they are derived from the first sentence of each narration paragraph.
Two renderers: the default `auto` builds an editable .pptx with PptxGenJS
(scripts/build_deck.js) and rasterises it with LibreOffice + PyMuPDF
(render_deck.py); if those are not installed it falls back to Pillow, which
needs no Office or browser. `--renderer pillow|pptx` forces one.

Only slides whose picture would change are redrawn: slides_manifest.json in the
output folder stores a hash of each slide's title, topic, points, position
(the "3 / 22" footer), theme and size. `--force` redraws everything. Adding or
removing a slide changes the footer of every slide after it, so those are redrawn.
With --project the effective theme is also saved as work/theme.json.

Usage:
    python build_slides.py SLIDES.json OUT_DIR [--theme theme.json]
                           [--aspect 16:9|9:16] [--slides 1,2,5] [--max-points 4] [--force]
"""
import argparse
import hashlib
import json
import os
import re
import sys

# Make sibling modules importable even under `python -I` (isolated mode).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import project  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

ASSETS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")

# Built-in default = assets/theme.json (neutral dark "brand" style). The previous plain
# look is still available as assets/theme_classic.json (--theme).
DEFAULT_THEME = {
    "style": "brand", "width": 1920, "height": 1080,
    "background": "#0B1020", "title_color": "#FFFFFF", "text_color": "#E4E8FA",
    "accent_color": "#6EE7B7", "accent2_color": "#3B82F6",
    "card_fill": "#131A33", "card_border": "#232C4D", "track_color": "#1B2340",
    "label": "", "icons": True,
    "font_title": "arialbd.ttf", "font_body": "arial.ttf",
}

ICON_NAMES = ["key", "code", "search", "terminal", "gear", "network", "check"]

FONT_FALLBACKS = [
    "arial.ttf", "Arial.ttf", "segoeui.ttf", "DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]
BOLD_FALLBACKS = [
    "arialbd.ttf", "Arial Bold.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]


def load_font(preferred, fallbacks, size):
    for name in [preferred] + fallbacks:
        try:
            return ImageFont.truetype(name, size)
        except (OSError, TypeError):
            continue
    return ImageFont.load_default(size)


def hex_to_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def wrap(draw, text, font, max_width):
    words, lines, line = text.split(), [], ""
    for w in words:
        trial = (line + " " + w).strip()
        if draw.textlength(trial, font=font) <= max_width:
            line = trial
        else:
            if line:
                lines.append(line)
            line = w
    if line:
        lines.append(line)
    return lines


def first_sentence(paragraph, limit=130):
    m = re.match(r"(.+?[.!?])(\s|$)", paragraph)
    s = m.group(1) if m else paragraph
    if len(s) > limit:
        s = s[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "..."
    return s


MONO_FALLBACKS = [
    "consola.ttf", "Consolas.ttf", "DejaVuSansMono.ttf", "cour.ttf", "Courier New.ttf",
    "LiberationMono-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    "/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/Supplemental/Courier New.ttf",
]
_mono_warned = False


def find_mono_font(size):
    """A monospace font at `size`, or None (never the proportional default)."""
    for name in MONO_FALLBACKS:
        try:
            return ImageFont.truetype(name, size)
        except (OSError, TypeError):
            continue
    return None


def code_panel(slide, width, max_h, scale):
    """Measure the code panel for a slide: dict(lines, font, small, line_h, pad, cap_h, h),
    or None if the slide has no code or no monospace font exists (then it is drawn as a
    normal slide and a WARNING is printed once)."""
    global _mono_warned
    code = slide.get("code")
    if not code or not code.get("text"):
        return None
    lines = [l.expandtabs(4) for l in code["text"].splitlines()]
    pad, cap_h = int(26 * scale), int(52 * scale)
    size = max(12, int(34 * scale))
    while size >= 12:
        font = find_mono_font(size)
        if font is None:
            if not _mono_warned:
                print("WARNING: no monospace font found; code slides are drawn as normal slides.")
                _mono_warned = True
            return None
        line_h = int(size * 1.35)
        fits_w = max(len(l) for l in lines) * font.getlength("M") <= width - 2 * pad
        fits_h = cap_h + len(lines) * line_h + 2 * pad <= max_h
        if (fits_w and fits_h) or size == 12:
            break
        size -= 1
    return {"lines": lines, "font": font, "line_h": line_h, "pad": pad, "cap_h": cap_h,
            "small": find_mono_font(max(12, int(26 * scale))),
            "h": cap_h + len(lines) * line_h + 2 * pad}


def draw_code_panel(d, slide, m, x, y, width, theme, scale):
    fill = hex_to_rgb(theme.get("code_fill", "#070B16"))
    border = hex_to_rgb(theme.get("card_border", "#232C4D"))
    cap = hex_to_rgb(theme.get("accent2_color", "#3B82F6"))
    d.rounded_rectangle([x, y, x + width, y + m["h"]], radius=int(18 * scale), fill=fill, outline=border, width=2)
    code = slide["code"]
    caption = code["file"] + (("   lines " + code["lines"]) if code.get("lines") else "")
    d.text((x + m["pad"], y + int(12 * scale)), caption, font=m["small"], fill=cap)
    d.line([x + m["pad"], y + m["cap_h"], x + width - m["pad"], y + m["cap_h"]], fill=border, width=2)
    ty = y + m["cap_h"] + m["pad"] // 2
    for line in m["lines"]:
        d.text((x + m["pad"], ty), line, font=m["font"], fill=(235, 235, 245))
        ty += m["line_h"]


def key_points(slide, max_points):
    pts = slide.get("points")
    if slide.get("code"):                    # a code slide shows code, not narration-derived points
        return (pts or [])[:2]
    if pts:
        return pts[:max_points]
    paras = slide.get("paragraphs") or [slide.get("narration", "")]
    paras = [p for p in paras if p]
    if len(paras) > max_points:
        paras = paras[:max_points]
    return [first_sentence(p) for p in paras]


def gradient(size, c1, c2):
    """Diagonal gradient image from colour c1 (top-left) to c2 (bottom-right)."""
    gw, gh = max(2, size[0] // 8), max(2, size[1] // 8)
    small = Image.new("RGB", (gw, gh))
    px = small.load()
    for yy in range(gh):
        for xx in range(gw):
            t = (xx / (gw - 1) + yy / (gh - 1)) / 2
            px[xx, yy] = tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))
    return small.resize(size, Image.BICUBIC)


def draw_icon(d, kind, cx, cy, s, color):
    """Simple line icons (white on the gradient panel). s = icon size in px."""
    lw = max(4, int(s * 0.06))
    r = s // 2
    if kind == 0:      # key
        d.ellipse([cx - r, cy - int(r * 0.45), cx - int(r * 0.1), cy + int(r * 0.45)], outline=color, width=lw)
        d.line([cx - int(r * 0.1), cy, cx + r, cy], fill=color, width=lw)
        d.line([cx + int(r * 0.6), cy, cx + int(r * 0.6), cy + int(r * 0.4)], fill=color, width=lw)
        d.line([cx + r, cy, cx + r, cy + int(r * 0.4)], fill=color, width=lw)
    elif kind == 1:    # code </>
        d.line([cx - int(r * 0.35), cy - int(r * 0.6), cx - r, cy, cx - int(r * 0.35), cy + int(r * 0.6)], fill=color, width=lw, joint="curve")
        d.line([cx + int(r * 0.35), cy - int(r * 0.6), cx + r, cy, cx + int(r * 0.35), cy + int(r * 0.6)], fill=color, width=lw, joint="curve")
        d.line([cx + int(r * 0.2), cy - int(r * 0.7), cx - int(r * 0.2), cy + int(r * 0.7)], fill=color, width=lw)
    elif kind == 2:    # magnifier
        d.ellipse([cx - r, cy - r, cx + int(r * 0.35), cy + int(r * 0.35)], outline=color, width=lw)
        d.line([cx + int(r * 0.25), cy + int(r * 0.25), cx + r, cy + r], fill=color, width=lw * 2)
    elif kind == 3:    # terminal
        d.rounded_rectangle([cx - r, cy - int(r * 0.75), cx + r, cy + int(r * 0.75)], radius=int(r * 0.15), outline=color, width=lw)
        d.line([cx - int(r * 0.55), cy - int(r * 0.3), cx - int(r * 0.15), cy, cx - int(r * 0.55), cy + int(r * 0.3)], fill=color, width=lw, joint="curve")
        d.line([cx, cy + int(r * 0.35), cx + int(r * 0.5), cy + int(r * 0.35)], fill=color, width=lw)
    elif kind == 4:    # gear / automation
        import math
        d.ellipse([cx - int(r * 0.6), cy - int(r * 0.6), cx + int(r * 0.6), cy + int(r * 0.6)], outline=color, width=lw)
        d.ellipse([cx - int(r * 0.2), cy - int(r * 0.2), cx + int(r * 0.2), cy + int(r * 0.2)], outline=color, width=lw)
        for k in range(8):
            a = math.pi * k / 4
            d.line([cx + math.cos(a) * r * 0.72, cy + math.sin(a) * r * 0.72,
                    cx + math.cos(a) * r, cy + math.sin(a) * r], fill=color, width=lw * 2)
    elif kind == 5:    # agents network
        pts = [(cx, cy - int(r * 0.7)), (cx - int(r * 0.8), cy + int(r * 0.6)), (cx + int(r * 0.8), cy + int(r * 0.6))]
        for i in range(3):
            d.line([pts[i], pts[(i + 1) % 3]], fill=color, width=lw)
        for (px_, py_) in pts:
            nr = int(r * 0.22)
            d.ellipse([px_ - nr, py_ - nr, px_ + nr, py_ + nr], fill=color)
    else:              # check in circle
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=lw)
        d.line([cx - int(r * 0.5), cy, cx - int(r * 0.1), cy + int(r * 0.4), cx + int(r * 0.55), cy - int(r * 0.35)], fill=color, width=lw * 2, joint="curve")


def render_brand(slide, index, total, theme, size, max_points, out_path):
    """Richer layout: gradient side panel (top banner in portrait) and one card per point."""
    w, h = size
    portrait = h > w
    scale = w / 1920 if not portrait else h / 1920
    bg = hex_to_rgb(theme["background"])
    accent = hex_to_rgb(theme["accent_color"])
    accent2 = hex_to_rgb(theme.get("accent2_color", "#3B82F6"))
    title_c = hex_to_rgb(theme["title_color"])
    text_c = hex_to_rgb(theme["text_color"])
    border = hex_to_rgb(theme.get("card_border", "#EBE9EF"))
    card_fill = hex_to_rgb(theme.get("card_fill", "#FFFFFF"))
    track = hex_to_rgb(theme.get("track_color", "#EBE9EF"))

    img = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(img)

    if portrait:
        panel_h = int(h * 0.20)
        img.paste(gradient((w, panel_h), accent, accent2), (0, 0))
        px0, left_x, left_w, top = 0, int(w * 0.07), int(w * 0.86), panel_h + int(60 * scale)
    else:
        panel_x = int(w * 0.68)
        img.paste(gradient((w - panel_x, h), accent, accent2), (panel_x, 0))
        left_x, left_w, top = int(w * 0.06), panel_x - int(w * 0.06) - int(w * 0.05), None
    d = ImageDraw.Draw(img)

    f_num = load_font(theme["font_title"], BOLD_FALLBACKS, int((120 if portrait else 300) * scale))
    f_small = load_font(theme["font_body"], FONT_FALLBACKS, int(34 * scale))
    f_title = load_font(theme["font_title"], BOLD_FALLBACKS, int(88 * scale))
    f_body = load_font(theme["font_body"], FONT_FALLBACKS, int(50 * scale))
    f_idx = load_font(theme["font_title"], BOLD_FALLBACKS, int(38 * scale))
    label = theme.get("label", "")

    # Logo (white variant sits on the dark page, top-left).
    logo_h = 0
    logo_path = theme.get("logo")
    if logo_path and os.path.isfile(logo_path):
        logo = Image.open(logo_path).convert("RGBA")
        logo_h = int(64 * scale)
        logo = logo.resize((int(logo.width * logo_h / logo.height), logo_h), Image.LANCZOS)
        img.paste(logo, (left_x if not portrait else w - logo.width - int(w * 0.05), int(h * 0.05) if not portrait else int(panel_h * 0.12)), logo)
        d = ImageDraw.Draw(img)

    # Icon on the gradient panel, one per slide.
    if not portrait and theme.get("icons", True):
        icon = slide.get("icon")
        kind = ICON_NAMES.index(icon) if icon in ICON_NAMES else (index - 1) % len(ICON_NAMES)
        draw_icon(d, kind, panel_x + int((w - panel_x) * 0.30), int(h * 0.72),
                  int(210 * scale), (255, 255, 255))

    # Panel content: big slide number, "of N", deck label.
    num = "%02d" % index
    if portrait:
        d.text((left_x, int(panel_h * 0.12)), num, font=f_num, fill=(255, 255, 255))
        d.text((left_x + int(w * 0.28), int(panel_h * 0.40)), "of %02d" % total, font=f_small, fill=(255, 255, 255))
    else:
        d.text((panel_x + int(60 * scale), int(h * 0.22)), num, font=f_num, fill=(255, 255, 255))
        d.text((panel_x + int(70 * scale), int(h * 0.22) + int(330 * scale)), "of %02d" % total,
               font=f_small, fill=(255, 255, 255))
        if label:
            ly = h - int(150 * scale)
            for line in wrap(d, label, f_small, w - panel_x - int(120 * scale))[:3]:
                d.text((panel_x + int(70 * scale), ly), line, font=f_small, fill=(255, 255, 255))
                ly += int(f_small.size * 1.3)

    # Measure the left column first so it can be centred vertically.
    topic = slide.get("topic")
    title_lines = wrap(d, slide["title"], f_title, left_w)
    title_h = len(title_lines) * int(f_title.size * 1.2)
    pad = int(32 * scale)
    gap = int(28 * scale)
    text_x_off = int(112 * scale)
    cards = []
    for point in key_points(slide, max_points):
        lines = wrap(d, point, f_body, left_w - text_x_off - pad)
        cards.append((lines, len(lines) * int(f_body.size * 1.3) + 2 * pad))
    topic_h = int(60 * scale) if topic else 0
    code_m = code_panel(slide, left_w, int(h * (0.34 if portrait else 0.42)), scale)
    code_h = code_m["h"] + gap if code_m else 0
    block_h = (topic_h + title_h + int(60 * scale) + code_h + sum(c[1] for c in cards)
               + gap * max(0, len(cards) - 1))
    y = top if top is not None else max(int(h * (0.16 if logo_h else 0.07)), (h - int(30 * scale) - block_h) // 2)

    if topic:
        d.text((left_x, y), topic.upper(), font=f_small, fill=accent)
        y += topic_h
    for line in title_lines:
        d.text((left_x, y), line, font=f_title, fill=title_c)
        y += int(f_title.size * 1.2)
    y += int(14 * scale)
    d.rounded_rectangle([left_x, y, left_x + int(160 * scale), y + int(8 * scale)],
                        radius=int(4 * scale), fill=accent)
    y += int(46 * scale)

    if code_m:
        draw_code_panel(d, slide, code_m, left_x, y, left_w, theme, scale)
        y += code_h

    for i, (lines, ch) in enumerate(cards, 1):
        if y + ch > h - int(40 * scale):
            break
        d.rounded_rectangle([left_x, y, left_x + left_w, y + ch], radius=int(22 * scale),
                            fill=card_fill, outline=border, width=2)
        r = int(34 * scale)
        cx, cy = left_x + int(26 * scale) + r, y + ch // 2
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=accent)
        tw = d.textlength(str(i), font=f_idx)
        d.text((cx - tw / 2, cy - f_idx.size * 0.58), str(i), font=f_idx, fill=(255, 255, 255))
        ty = y + pad
        for line in lines:
            d.text((left_x + text_x_off, ty), line, font=f_body, fill=text_c)
            ty += int(f_body.size * 1.3)
        y += ch + gap

    # Progress bar along the bottom.
    bar_y = h - int(14 * scale)
    d.rectangle([0, bar_y, w, h], fill=track)
    d.rectangle([0, bar_y, int(w * index / total), h], fill=accent)
    img.save(out_path, "PNG")


def render(slide, index, total, theme, size, max_points, out_path):
    if theme.get("style") == "brand":
        return render_brand(slide, index, total, theme, size, max_points, out_path)
    w, h = size
    portrait = h > w
    scale = w / 1920 if not portrait else h / 1920  # keep type size sensible
    bg = hex_to_rgb(theme["background"])
    accent = hex_to_rgb(theme["accent_color"])
    title_c = hex_to_rgb(theme["title_color"])
    text_c = hex_to_rgb(theme["text_color"])

    img = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(img)

    margin = int(w * 0.07)
    content_w = w - 2 * margin

    f_topic = load_font(theme["font_body"], FONT_FALLBACKS, int(34 * scale))
    f_title = load_font(theme["font_title"], BOLD_FALLBACKS, int(78 * scale))
    f_body = load_font(theme["font_body"], FONT_FALLBACKS, int(44 * scale))
    f_foot = load_font(theme["font_body"], FONT_FALLBACKS, int(28 * scale))

    # Accent bar at the left edge.
    d.rectangle([0, 0, int(14 * scale), h], fill=accent)

    y = int(h * 0.10)
    topic = slide.get("topic")
    if topic:
        d.text((margin, y), topic.upper(), font=f_topic, fill=accent)
        y += int(70 * scale)

    for line in wrap(d, slide["title"], f_title, content_w):
        d.text((margin, y), line, font=f_title, fill=title_c)
        y += int(f_title.size * 1.2)
    y += int(30 * scale)
    d.rectangle([margin, y, margin + int(160 * scale), y + int(8 * scale)], fill=accent)
    y += int(60 * scale)

    code_m = code_panel(slide, content_w, int(h * 0.45), scale)
    if code_m:
        draw_code_panel(d, slide, code_m, margin, y, content_w, theme, scale)
        y += code_m["h"] + int(30 * scale)

    bullet_r = int(8 * scale)
    for point in key_points(slide, max_points):
        lines = wrap(d, point, f_body, content_w - int(50 * scale))
        cy = y + int(f_body.size * 0.55)
        d.ellipse([margin, cy - bullet_r, margin + 2 * bullet_r, cy + bullet_r], fill=accent)
        for line in lines:
            d.text((margin + int(50 * scale), y), line, font=f_body, fill=text_c)
            y += int(f_body.size * 1.35)
        y += int(28 * scale)
        if y > h * 0.88:
            break

    # Footer: slide counter and progress bar.
    d.text((margin, h - int(70 * scale)), "%d / %d" % (index, total), font=f_foot, fill=text_c)
    bar_y = h - int(18 * scale)
    d.rectangle([0, bar_y, w, h], fill=(229, 231, 235))
    d.rectangle([0, bar_y, int(w * index / total), h], fill=accent)

    img.save(out_path, "PNG")


RENDER_VERSION = 2   # bump when render() changes how slides look, so old images are redrawn


def image_hash(slide, index, total, theme, size, max_points):
    """Identity of a slide image: everything render() reads."""
    parts = [slide.get("title"), slide.get("topic"),
             key_points(slide, max_points), index, total, theme, list(size),
             max_points, RENDER_VERSION]
    if slide.get("code"):                  # appended only when present: other slides keep their hash
        parts.append(slide["code"])
    payload = json.dumps(parts, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def deck_available():
    """(ok, reason): can the PptxGenJS + LibreOffice renderer run here?"""
    import shutil
    import render_deck
    if not shutil.which("node"):
        return False, "Node.js not found"
    if not os.path.isdir(os.path.join(SKILL_DIR, "node_modules", "pptxgenjs")):
        return False, "pptxgenjs not installed (run `npm install` in the skill folder)"
    return render_deck.available()


def choose_renderer(requested):
    """('pptx'|'pillow'|None, reason). None means an explicit request cannot be met."""
    if requested == "pillow":
        return "pillow", ""
    ok, why = deck_available()
    if ok:
        return "pptx", ""
    return (None, why) if requested == "pptx" else ("pillow", why)


def plan_layouts(slides_path, size, max_points):
    """{slide_num: layout} the deck builder will use. A slide's layout depends on its
    neighbours (never the same twice in a row), so editing one slide can change others."""
    import subprocess
    cmd = ["node", os.path.join(SKILL_DIR, "scripts", "build_deck.js"), os.path.abspath(slides_path),
           "-", "-", "--plan-only", "--json", "--aspect", "9:16" if size[1] > size[0] else "16:9",
           "--max-points", str(max_points)]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=SKILL_DIR)
    if proc.returncode != 0:
        raise RuntimeError("build_deck.js --plan-only failed: " + (proc.stderr or proc.stdout).strip()[:400])
    return {str(s["slide_num"]): s["layout"] for s in json.loads(proc.stdout)["slides"]}


def build_with_deck(args, slides_path, theme, size, todo_nums):
    """Build deck.pptx next to the slides folder and rasterise the wanted pages."""
    import subprocess
    import render_deck
    work = os.path.dirname(os.path.abspath(args.out_dir))
    deck = os.path.join(work, "deck.pptx")
    brand = os.path.join(work, "deck_brand.json")
    with open(brand, "w", encoding="utf-8") as f:
        json.dump(theme, f, indent=2)
    # node runs from the skill folder (to find node_modules), so every path must be absolute.
    cmd = ["node", os.path.join(SKILL_DIR, "scripts", "build_deck.js"), os.path.abspath(slides_path),
           brand, deck,
           "--aspect", "9:16" if size[1] > size[0] else "16:9", "--max-points", str(args.max_points)]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=SKILL_DIR)
    sys.stdout.write(proc.stdout)
    if proc.returncode != 0:
        raise RuntimeError("build_deck.js failed: " + (proc.stderr or proc.stdout).strip()[:400])
    # The deck is always built whole (a slide's layout depends on its neighbours);
    # only the pages that changed are rasterised.
    for p in render_deck.render_deck(deck, args.out_dir, size, wanted=todo_nums):
        print("wrote", p)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--renderer", choices=["auto", "pillow", "pptx"], default="auto",
                        help="auto (default): the PptxGenJS deck when Node, pptxgenjs, LibreOffice "
                             "and PyMuPDF are present, otherwise Pillow")
    parser.add_argument("slides_json", nargs="?",
                        help="default with --project: PROJECT/work/slides.json")
    parser.add_argument("out_dir", nargs="?",
                        help="default with --project: PROJECT/work/slides "
                             "(or work/preview/slides with --preview)")
    parser.add_argument("--project", help="project folder from project.py init")
    parser.add_argument("--preview", action="store_true",
                        help="with --project: write to work/preview/slides")
    parser.add_argument("--theme", help="theme.json path (default: built-in)")
    parser.add_argument("--aspect", choices=["16:9", "9:16"], default="16:9")
    parser.add_argument("--slides", help="comma-separated slide numbers to render (default: all)")
    parser.add_argument("--max-points", type=int, default=4)
    parser.add_argument("--force", action="store_true", help="redraw unchanged slides too")
    args = parser.parse_args()
    if args.project:
        p = project.paths(args.project)
        args.slides_json = args.slides_json or p["slides_json"]
        args.out_dir = args.out_dir or (p["preview_slides"] if args.preview else p["slides_dir"])
    if not args.slides_json or not args.out_dir:
        parser.error("give SLIDES_JSON and OUT_DIR, or --project")

    theme = dict(DEFAULT_THEME)
    theme_dir = ASSETS_DIR
    if args.theme:
        with open(args.theme, encoding="utf-8") as f:
            theme.update(json.load(f))
        theme_dir = os.path.dirname(os.path.abspath(args.theme))

    size = (1080, 1920) if args.aspect == "9:16" else (1920, 1080)

    with open(args.slides_json, encoding="utf-8") as f:
        data = json.load(f)
    slides = data["slides"]

    # Footer label on the gradient panel defaults to the deck title.
    if not theme.get("label"):
        theme["label"] = data.get("title", "")
    # A relative logo path is looked up next to the theme file, then in the plugin's assets.
    logo = theme.get("logo")
    if logo and not os.path.isabs(logo):
        for base in (theme_dir, ASSETS_DIR):
            if os.path.isfile(os.path.join(base, logo)):
                theme["logo"] = os.path.join(base, logo)
                break
        else:
            theme["logo"] = ""
    problem = project.numbering_problem(slides)
    if problem:
        print("ERROR:", problem)
        return 1
    wanted = None
    if args.slides:
        wanted = {int(x) for x in args.slides.split(",") if x.strip()}

    os.makedirs(args.out_dir, exist_ok=True)
    manifest_path = os.path.join(args.out_dir, "slides_manifest.json")
    old_manifest = None   # the previous run's manifest, read once; None if there was none
    try:
        with open(manifest_path, encoding="utf-8") as f:
            old_manifest = json.load(f)
    except (OSError, ValueError):
        pass
    old = (old_manifest or {}).get("slides", {})
    if args.project and not args.preview:
        with open(project.paths(args.project)["theme"], "w", encoding="utf-8") as f:
            json.dump(theme, f, indent=2)

    total = len(slides)
    if wanted and not wanted & {s["slide_num"] for s in slides}:
        print("ERROR: no slide matches --slides %s (this file has slides 1-%d)." % (args.slides, total))
        return 1
    renderer, why = choose_renderer(args.renderer)
    if renderer is None:
        print("ERROR: --renderer pptx is not available:", why)
        return 1
    if args.renderer == "auto" and renderer == "pillow" and why:
        print("Note: using the Pillow renderer (deck renderer unavailable: %s)." % why)
    # Images made by the other renderer are stale even though their hash matches.
    old_renderer = (old_manifest or {}).get("settings", {}).get("renderer", "pillow") if old_manifest else None
    switched = old_renderer is not None and old_renderer != renderer

    # Deck layouts depend on neighbouring slides, so editing one slide can change another's
    # layout even though that slide's own content (and hash) is unchanged. Track layouts too.
    old_layouts = (old_manifest or {}).get("layouts", {})
    layouts = {}
    if renderer == "pptx":
        try:
            layouts = plan_layouts(args.slides_json, size, args.max_points)
        except RuntimeError as e:
            print("ERROR:", e)
            return 1

    hashes, drawn, skipped = {}, 0, 0
    todo = []   # slides to (re)draw
    kept_layouts = {}
    for s in slides:
        n = s["slide_num"]
        out = os.path.join(args.out_dir, "slide_%02d.png" % n)
        h = image_hash(s, n, total, theme, size, args.max_points)
        if wanted and n not in wanted:
            if str(n) in old:
                hashes[str(n)] = old[str(n)]
            if str(n) in old_layouts:
                kept_layouts[str(n)] = old_layouts[str(n)]
            continue
        layout_same = renderer != "pptx" or old_layouts.get(str(n)) == layouts.get(str(n))
        if not args.force and not switched and layout_same and old.get(str(n)) == h and os.path.isfile(out):
            hashes[str(n)] = h
            if str(n) in layouts:
                kept_layouts[str(n)] = layouts[str(n)]
            skipped += 1
            continue
        todo.append((s, n, out))
        hashes[str(n)] = h
        if str(n) in layouts:
            kept_layouts[str(n)] = layouts[str(n)]

    if todo and renderer == "pptx":
        try:
            build_with_deck(args, slides_path=args.slides_json, theme=theme, size=size,
                            todo_nums={n for _, n, _ in todo})
            drawn = len(todo)
        except RuntimeError as e:
            print("ERROR:", e)
            return 1
    else:
        for s, n, out in todo:
            render(s, n, total, theme, size, args.max_points, out)
            drawn += 1
            print("wrote", out)
    with open(manifest_path, "w", encoding="utf-8") as f:   # settings let assemble_video check freshness
        json.dump({"settings": {"theme": theme, "size": list(size), "max_points": args.max_points,
                                "renderer": renderer},
                   "slides": hashes, "layouts": kept_layouts}, f, indent=2)
    print("Slide images: %d drawn, %d unchanged, %dx%d (%s renderer)"
          % (drawn, skipped, size[0], size[1], renderer))
    return 0


if __name__ == "__main__":
    sys.exit(main())
