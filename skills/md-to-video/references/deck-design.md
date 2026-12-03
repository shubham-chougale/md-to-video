# Deck design (slide renderer)

The slides in the video come from an editable `.pptx` deck built by `scripts/build_deck.js` (PptxGenJS) and rasterised by `scripts/render_deck.py` (LibreOffice + PyMuPDF). `build_slides.py` runs both when `--renderer auto` (the default) finds Node, `pptxgenjs`, LibreOffice and PyMuPDF; otherwise it draws the Pillow slides described in `SKILL.md`. Do not hand-edit the deck: change `points.json` / `slides.json` and rebuild, so the video and the deck never disagree.

This design is our own. It was inspired by the idea of content-driven layouts in the open-source `deck-builder` skill (CC BY-NC 4.0); none of its text or code is used here.

## Layouts
Chosen from the slide's content, in this order of preference. The first one that differs from the previous slide (and ideally the one before) wins.

| Layout | When it fits |
|---|---|
| `title` | Slide 1 only: accent panel, logo, big title, topic as subtitle |
| `stat` | A point contains a real metric (`40%`, `3x`, `$2M`, `500k`; not a year, a version or "10 tips") and there are 4 points or fewer: the number is shown big, the other points sit beside it |
| `flow` | The title says step / stage / phase / process / pipeline / workflow / "how" and there are 3-5 points: numbered boxes joined by arrows |
| `focus` | One point: large text with an accent bar |
| `callout` | One point, when the previous slide was `focus`: a filled accent block |
| `split` | Two points: two side-by-side cards (stacked in 9:16) |
| `cards` | Three or four points: one numbered card each (stacked in 9:16) |
| `rows` | Any number of points, best for five: numbered full-width rows |
| `code` | The slide has a `code` snippet (repo Explore mode): a dark monospace panel with the file path and line range as a caption, 0-2 short points beside it (below it in 9:16). Chosen only when `code` is present, and kept even when the previous slide is also `code` |

Portrait (9:16) stacks everything vertically; the same layouts apply.

## Rules
**Checked by `build_deck.js`** and reported as `WARNING:` lines and in `deck.layout.json`:
1. The `title` layout is used once, on slide 1.
2. No two consecutive slides share a layout.
3. A closing "Thank you / Questions?" slide is flagged unless the user asked for it.
4. A point over 110 characters is flagged: shorten the point (or split the slide in `slides.json` and run `project.py renumber`). Long text relies on PptxGenJS shrink-on-overflow only as a last resort.
5. A slide with no points (other than the title and `code` slides) is flagged.
6. A `code` snippet over 12 lines, or a code line over 90 characters, is flagged (`apply_points.py` rejects these earlier).

**Guaranteed by construction** (every layout is written this way, nothing to check):
7. Body text is left-aligned, never centred.
8. Every slide has at least one visual element: accent bar, number badge, card or shape.
9. At most four points per slide (`--max-points`), two on a `code` slide.
10. The slide's narration goes into the speaker notes **verbatim**. Nothing is invented.

Fix warnings by editing `points.json`, then re-run `apply_points.py` and the build; only the changed slides' images are redone.

## Brand
`assets/theme.json` is the brand profile (colours, optional logo, label). The deck uses `background`, `title_color`, `text_color`, `accent_color`, `accent2_color`, `card_fill`, `card_border`, `code_fill` (the code panel, default `#070B16`), `logo` and `label`. Fonts default to Arial so the deck opens correctly anywhere; to use another family set `"pptx_font_title"` / `"pptx_font_body"` (and `"pptx_font_mono"` for code, default Consolas) in the theme (for example `"Inter"`), and tell the user the font must be installed on the machine that renders the video and on any machine that opens the `.pptx`.

Slides use solid fills (PptxGenJS has no reliable gradients) and shapes instead of icon images, so the deck stays small and fully editable.

## Not included
- AI-generated images: they need a paid service, which this skill never uses.
- Charts: the source is narrated prose; if the user wants charts, say so and add them in PowerPoint on the delivered `.pptx` (then they will no longer match the video).
