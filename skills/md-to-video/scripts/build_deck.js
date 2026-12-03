#!/usr/bin/env node
/*
 * Build an editable .pptx deck from slides.json with PptxGenJS.
 *
 * Usage:
 *   node build_deck.js SLIDES_JSON BRAND_JSON OUT_PPTX [--aspect 16:9|9:16] [--max-points 4]
 *   node build_deck.js SLIDES_JSON - - --plan-only     # just print the layout of each slide
 *
 * SLIDES_JSON  work/slides.json (title, topic, narration, optional points, optional icon,
 *              optional code {file, lines, lang, text}: a snippet drawn in the "code" layout)
 * BRAND_JSON   the effective theme (colors, fonts, logo path), written by build_slides.py
 * OUT_PPTX     deck to write. A report, OUT_PPTX with ".layout.json", is written next to it:
 *              the layout chosen for each slide and any rule warnings.
 *
 * Layouts are picked from the content (see chooseLayout), never the same twice in a row.
 * The slide's narration is stored as the speaker notes, verbatim. Nothing is invented.
 * Needs: Node 18+ and `npm install` in the skill folder (pptxgenjs).
 */
"use strict";
const fs = require("fs");
const path = require("path");

let PptxGenJS;
try {
  PptxGenJS = require("pptxgenjs");
} catch (e) {
  console.error("ERROR: pptxgenjs is not installed. Run `npm install` in the skill folder.");
  process.exit(2);
}

// ---------- arguments ----------
const argv = process.argv.slice(2);
const flag = (name, dflt) => {
  const i = argv.indexOf(name);
  return i >= 0 ? argv[i + 1] : dflt;
};
const positional = argv.filter((a, i) => !a.startsWith("--") && !(i > 0 && argv[i - 1].startsWith("--")));
if (positional.length < 3) {
  console.error("usage: node build_deck.js SLIDES_JSON BRAND_JSON OUT_PPTX [--aspect 16:9|9:16] [--max-points 4]");
  process.exit(2);
}
const [slidesPath, brandPath, outPath] = positional;
const portrait = flag("--aspect", "16:9") === "9:16";
const maxPoints = parseInt(flag("--max-points", "4"), 10);

const planOnly = argv.includes("--plan-only");   // print the layout plan; draw and write nothing
const data = JSON.parse(fs.readFileSync(slidesPath, "utf8"));
const brand = brandPath === "-" ? {} : JSON.parse(fs.readFileSync(brandPath, "utf8"));
const slides = data.slides;

// ---------- brand ----------
const hex = (c, dflt) => String(c || dflt).replace("#", "").toUpperCase();
const C = {
  bg: hex(brand.background, "#0B1020"),
  title: hex(brand.title_color, "#FFFFFF"),
  text: hex(brand.text_color, "#E4E8FA"),
  accent: hex(brand.accent_color, "#6EE7B7"),
  accent2: hex(brand.accent2_color, "#3B82F6"),
  card: hex(brand.card_fill, "#131A33"),
  border: hex(brand.card_border, "#232C4D"),
  code: hex(brand.code_fill, "#070B16"),     // dark panel behind code snippets
};
// Fonts must exist where the deck is opened; default to Arial. theme.json may set
// "pptx_font_title" / "pptx_font_body" (e.g. "Inter").
const FONT_T = brand.pptx_font_title || "Arial";
const FONT_B = brand.pptx_font_body || "Arial";
const FONT_M = brand.pptx_font_mono || "Consolas";   // code panel; falls back to a monospace font if missing
const logo = brand.logo && fs.existsSync(brand.logo) ? brand.logo : null;
const deckLabel = brand.label || data.title || "";

// ---------- geometry (inches) ----------
const W = portrait ? 7.5 : 13.333;
const H = portrait ? 13.333 : 7.5;
const M = portrait ? 0.6 : 0.8;          // outer margin
const BODY_TOP = portrait ? 3.3 : 2.5;
// Portrait leaves a clear band above the footer for burned-in subtitles (see make_subtitles.py BURN_STYLE).
const BODY_BOTTOM = H - (portrait ? 2.5 : 0.95);
const BODY_H = BODY_BOTTOM - BODY_TOP;
const GAP = 0.3;

// ---------- content helpers ----------
const CODE_MAX_LINES = 12, CODE_MAX_WIDTH = 90, CODE_MAX_POINTS = 2;
function codeLines(slide) {
  return slide.code && typeof slide.code.text === "string"
    ? slide.code.text.split("\n").map((l) => l.replace(/\t/g, "    ")) : [];
}

function pointsOf(slide) {
  let pts = slide.points;
  // A code slide shows the code, so it never derives points from the narration.
  if (slide.code && (!pts || !pts.length)) return [];
  if (!pts || !pts.length) {
    const paras = (slide.paragraphs && slide.paragraphs.length ? slide.paragraphs : [slide.narration || ""])
      .filter(Boolean);
    pts = paras.map((p) => {
      const m = p.match(/^(.+?[.!?])(\s|$)/);
      let s = m ? m[1] : p;
      if (s.length > 130) s = s.slice(0, 130).replace(/\s+\S*$/, "").replace(/[,;:]+$/, "") + "...";
      return s;
    });
  }
  return pts.slice(0, slide.code ? CODE_MAX_POINTS : maxPoints);
}

// A "stat" is a real metric: a percentage (40%), a multiple (3x), a money amount ($2M) or a
// number with a unit suffix (500k). Plain numbers (years, versions, "10 tips") are not stats.
const STAT_RE = /(\$\d[\d,]*(?:\.\d+)?[kKMB]?|\d[\d,]*(?:\.\d+)?(?:%|[xX]\b|[kKMB]\b))/;
function statOf(pts) {
  for (let i = 0; i < pts.length; i++) {
    const m = pts[i].match(STAT_RE);
    if (m && m[1].length <= 8) return { index: i, value: m[1] };
  }
  return null;
}

// Which layouts suit a slide, best first. Never repeats the previous layout.
function candidates(slide, pts, idx) {
  if (idx === 0) return ["title"];
  const n = pts.length;
  const flowy = /step|stage|phase|process|pipeline|workflow|how /i.test(slide.title || "");
  const out = [];
  if (statOf(pts) && n <= 4) out.push("stat");
  if (flowy && n >= 3 && n <= 5) out.push("flow");
  if (n === 1) out.push("focus", "callout");
  else if (n === 2) out.push("split", "rows", "cards");
  else if (n <= 4) out.push("cards", "rows", "flow");
  else out.push("rows", "cards");
  return out;
}

function chooseLayout(slide, pts, idx, prev, prev2) {
  if (idx > 0 && slide.code) return "code";   // content-driven: the snippet is the slide
  const c = candidates(slide, pts, idx);
  return (
    c.find((l) => l !== prev && l !== prev2) ||
    c.find((l) => l !== prev) ||
    (pts.length === 1 ? (prev === "focus" ? "callout" : "focus") : prev === "rows" ? "cards" : "rows")
  );
}

// ---------- drawing helpers ----------
let pptx;

// Shared drawing helpers: one place for the options every text box and filled shape repeats.
function text(s, str, x, y, w, h, o = {}) {
  s.addText(str, Object.assign({ x, y, w, h, fontFace: FONT_B, color: C.text, margin: 0, align: "left", valign: "middle" }, o));
}
function rect(s, x, y, w, h, color, shape = pptx.ShapeType.rect) {
  s.addShape(shape, { x, y, w, h, fill: { color }, line: { color, width: 0 } });
}

function chrome(s, slide, idx, total, dark = true) {
  s.background = { color: C.bg };
  rect(s, 0, 0, W, 0.12, C.accent);
  if (deckLabel) {
    text(s, deckLabel, M, H - 0.65, W * 0.55, 0.4, { fontSize: 11, color: C.accent2 });
  }
  text(s, idx + 1 + " / " + total, W - M - 1.5 - (logo ? 1.1 : 0), H - 0.65, 1.5, 0.4, { fontSize: 11, align: "right" });
  if (logo) s.addImage({ path: logo, x: W - M - 0.9, y: H - 0.72, w: 0.9, h: 0.22 });
}

function header(s, slide) {
  if (slide.topic) {
    text(s, String(slide.topic).toUpperCase(), M, portrait ? 0.55 : 0.5, W - 2 * M, 0.35, { fontSize: 12, bold: true, color: C.accent2, charSpacing: 2 });
  }
  const long = (slide.title || "").length > 42;
  const size = portrait ? (long ? 28 : 34) : long ? 30 : 38;
  s.addText(slide.title || "", { x: M, y: portrait ? 0.95 : 0.9, w: W - 2 * M, h: portrait ? 2.1 : 1.35, fontFace: FONT_T, fontSize: size, bold: true, color: C.title, margin: 0, align: "left", valign: "top", fit: "shrink" });
}

function numberBadge(s, n, x, y, d = 0.62) {
  rect(s, x, y, d, d, C.accent, pptx.ShapeType.ellipse);
  text(s, String(n), x, y, d, d, { fontFace: FONT_T, fontSize: 18, bold: true, color: "FFFFFF", align: "center" });
}

function card(s, x, y, w, h) {
  s.addShape(pptx.ShapeType.roundRect, { x, y, w, h, rectRadius: 0.12, fill: { color: C.card }, line: { color: C.border, width: 1 } });
}

function bodyText(s, text, x, y, w, h, size) {
  s.addText(text, { x, y, w, h, fontFace: FONT_B, fontSize: size, color: C.text, margin: 0, align: "left", valign: "top", fit: "shrink" });
}

// ---------- layouts ----------
const LAYOUTS = {
  title(s, slide, pts) {
    s.background = { color: C.bg };
    const panelW = portrait ? W : W * 0.34;
    const panelH = portrait ? H * 0.3 : H;
    rect(s, 0, 0, panelW, panelH, C.accent);
    if (logo) s.addImage({ path: logo, x: M, y: M, w: 1.6, h: 0.39 });
    const x = portrait ? M : panelW + 0.7;
    const y = portrait ? H * 0.3 + 0.8 : 2.2;
    const w = (portrait ? W : W - panelW) - (portrait ? 2 * M : 1.4);
    s.addText(slide.title || "", { x, y, w, h: portrait ? 3.2 : 2.2, fontFace: FONT_T, fontSize: portrait ? 36 : 48, bold: true, color: C.title, margin: 0, align: "left", valign: "top", fit: "shrink" });
    const sub = slide.topic || pts[0] || "";
    if (sub) s.addText(sub, { x, y: y + (portrait ? 3.4 : 1.5), w, h: 1.2, fontFace: FONT_B, fontSize: 20, color: C.accent2, margin: 0, align: "left", valign: "top", fit: "shrink" });
    if (deckLabel) text(s, deckLabel, x, H - 0.9, w, 0.4, { fontSize: 12 });
  },

  cards(s, slide, pts, idx, total) {
    chrome(s, slide, idx, total); header(s, slide);
    const n = pts.length;
    if (portrait) {
      const h = (BODY_H - GAP * (n - 1)) / n;
      pts.forEach((p, i) => {
        const y = BODY_TOP + i * (h + GAP);
        card(s, M, y, W - 2 * M, h); numberBadge(s, i + 1, M + 0.3, y + 0.3);
        bodyText(s, p, M + 1.15, y + 0.3, W - 2 * M - 1.45, h - 0.5, 20);
      });
    } else {
      const w = (W - 2 * M - GAP * (n - 1)) / n;
      const ch = n <= 3 ? Math.min(BODY_H, 3.7) : BODY_H;   // short cards for few points: no empty space
      pts.forEach((p, i) => {
        const x = M + i * (w + GAP);
        card(s, x, BODY_TOP, w, ch); numberBadge(s, i + 1, x + 0.35, BODY_TOP + 0.35);
        bodyText(s, p, x + 0.35, BODY_TOP + 1.25, w - 0.7, ch - 1.5, n > 3 ? 18 : 24);
      });
    }
  },

  rows(s, slide, pts, idx, total) {
    chrome(s, slide, idx, total); header(s, slide);
    const n = pts.length;
    const h = Math.min(1.25, (BODY_H - GAP * (n - 1)) / n);
    pts.forEach((p, i) => {
      const y = BODY_TOP + i * (h + GAP);
      card(s, M, y, W - 2 * M, h); numberBadge(s, i + 1, M + 0.3, y + (h - 0.62) / 2);
      text(s, p, M + 1.2, y, W - 2 * M - 1.5, h, { fontSize: portrait ? 18 : 20, fit: "shrink" });
    });
  },

  split(s, slide, pts, idx, total) {
    chrome(s, slide, idx, total); header(s, slide);
    const two = pts.slice(0, 2);
    const colW = portrait ? W - 2 * M : (W - 2 * M - GAP) / 2;
    const colH = portrait ? (BODY_H - GAP) / 2 : Math.min(BODY_H, 3.4);
    two.forEach((p, i) => {
      const x = portrait ? M : M + i * (colW + GAP);
      const y = portrait ? BODY_TOP + i * (colH + GAP) : BODY_TOP;
      card(s, x, y, colW, colH);
      rect(s, x, y + 0.4, 0.09, colH - 0.8, i ? C.accent2 : C.accent);
      text(s, p, x + 0.5, y + 0.35, colW - 0.9, colH - 0.7, { fontSize: 28, fit: "shrink" });
    });
  },

  stat(s, slide, pts, idx, total) {
    chrome(s, slide, idx, total); header(s, slide);
    const st = statOf(pts);
    const rest = pts.filter((_, i) => i !== st.index);
    const caption = pts[st.index];
    if (portrait) {
      card(s, M, BODY_TOP, W - 2 * M, 3.4);
      text(s, st.value, M + 0.4, BODY_TOP + 0.2, W - 2 * M - 0.8, 1.7, { fontFace: FONT_T, fontSize: 80, bold: true, color: C.accent2, fit: "shrink" });
      bodyText(s, caption, M + 0.4, BODY_TOP + 1.95, W - 2 * M - 0.8, 1.3, 18);
      const h = rest.length ? Math.min(1.3, (BODY_H - 3.4 - GAP * rest.length) / rest.length) : 0;
      rest.forEach((p, i) => {
        const y = BODY_TOP + 3.4 + GAP + i * (h + GAP);
        card(s, M, y, W - 2 * M, h);
        text(s, p, M + 0.4, y, W - 2 * M - 0.8, h, { fontSize: 18, fit: "shrink" });
      });
    } else {
      const lw = (W - 2 * M) * 0.5;
      card(s, M, BODY_TOP, lw, BODY_H);
      text(s, st.value, M + 0.4, BODY_TOP + 0.3, lw - 0.8, 2.2, { fontFace: FONT_T, fontSize: 96, bold: true, color: C.accent2, fit: "shrink" });
      bodyText(s, caption, M + 0.4, BODY_TOP + 2.7, lw - 0.8, BODY_H - 3.0, 20);
      const rx = M + lw + GAP, rw = W - M - rx;
      const h = rest.length ? Math.min(1.3, (BODY_H - GAP * (rest.length - 1)) / rest.length) : 0;
      rest.forEach((p, i) => {
        const y = BODY_TOP + i * (h + GAP);
        card(s, rx, y, rw, h);
        text(s, p, rx + 0.35, y, rw - 0.7, h, { fontSize: 18, fit: "shrink" });
      });
    }
  },

  flow(s, slide, pts, idx, total) {
    chrome(s, slide, idx, total); header(s, slide);
    const n = pts.length;
    const arrow = 0.5;
    if (portrait) {
      const h = (BODY_H - (GAP + arrow) * (n - 1)) / n;
      pts.forEach((p, i) => {
        const y = BODY_TOP + i * (h + GAP + arrow);
        card(s, M, y, W - 2 * M, h); numberBadge(s, i + 1, M + 0.3, y + (h - 0.62) / 2);
        text(s, p, M + 1.15, y, W - 2 * M - 1.45, h, { fontSize: 20, fit: "shrink" });
        if (i < n - 1) rect(s, W / 2 - 0.2, y + h + GAP / 2, 0.4, arrow, C.accent2, pptx.ShapeType.downArrow);
      });
    } else {
      const w = (W - 2 * M - (GAP + arrow) * (n - 1)) / n;
      // Card height follows the text: badge row + the longest point's estimated lines.
      const fs = n > 3 ? 18 : 20;
      const charsPerLine = Math.max(8, Math.floor(((w - 0.6) * 72) / (fs * 0.52)));
      const lines = Math.max(...pts.map((p) => Math.ceil(p.length / charsPerLine)));
      const ch = Math.min(BODY_H, Math.max(2.9, 1.5 + lines * (fs / 72) * 1.35 + 0.4));
      pts.forEach((p, i) => {
        const x = M + i * (w + GAP + arrow);
        card(s, x, BODY_TOP, w, ch); numberBadge(s, i + 1, x + 0.3, BODY_TOP + 0.3);
        bodyText(s, p, x + 0.3, BODY_TOP + 1.2, w - 0.6, ch - 1.4, fs);
        if (i < n - 1) rect(s, x + w + GAP / 2, BODY_TOP + ch / 2 - 0.2, arrow, 0.4, C.accent2, pptx.ShapeType.rightArrow);
      });
    }
  },

  code(s, slide, pts, idx, total) {
    chrome(s, slide, idx, total); header(s, slide);
    const lines = codeLines(slide);
    const maxc = Math.max(8, ...lines.map((l) => l.length));
    const hasPts = pts.length > 0;
    const pw = hasPts && !portrait ? (W - 2 * M) * 0.62 : W - 2 * M;       // panel width
    const maxH = portrait ? Math.min(BODY_H * (hasPts ? 0.62 : 1), 7) : BODY_H;
    const capH = 0.5, pad = 0.3;
    // Font size: the longest line must fit the width and all lines must fit the height.
    const fsW = ((pw - 2 * pad) * 72) / (maxc * 0.6);
    const fsH = ((maxH - capH - 2 * pad) * 72) / (Math.max(1, lines.length) * 1.4);
    const fs = Math.max(8, Math.min(22, Math.floor(Math.min(fsW, fsH))));
    // The panel is only as tall as its code needs (plus room), never taller than the body.
    const ph = Math.min(maxH, capH + 2 * pad + 0.12 + (Math.max(1, lines.length) * fs * 1.5) / 72);
    s.addShape(pptx.ShapeType.roundRect, { x: M, y: BODY_TOP, w: pw, h: ph, rectRadius: 0.12, fill: { color: C.code }, line: { color: C.border, width: 1 } });
    const cap = slide.code.file + (slide.code.lines ? "   lines " + slide.code.lines : "");
    text(s, cap, M + pad, BODY_TOP + 0.12, pw - 2 * pad, capH - 0.1, { fontFace: FONT_M, fontSize: 12, color: C.accent2 });
    rect(s, M + pad, BODY_TOP + capH, pw - 2 * pad, 0.02, C.border);
    s.addText(lines.join("\n"), { x: M + pad, y: BODY_TOP + capH + 0.12, w: pw - 2 * pad, h: ph - capH - pad - 0.12, fontFace: FONT_M, fontSize: fs, color: C.text, margin: 0, align: "left", valign: "top", lineSpacingMultiple: 1.1, wrap: false });
    if (hasPts) {
      if (portrait) {
        const y0 = BODY_TOP + ph + GAP, h = (BODY_BOTTOM - y0 - GAP * (pts.length - 1)) / pts.length;
        pts.forEach((p, i) => {
          const y = y0 + i * (h + GAP);
          card(s, M, y, W - 2 * M, h); numberBadge(s, i + 1, M + 0.3, y + (h - 0.62) / 2);
          text(s, p, M + 1.15, y, W - 2 * M - 1.45, h, { fontSize: 18, fit: "shrink" });
        });
      } else {
        const x0 = M + pw + GAP, w = W - M - x0;
        const h = Math.min(1.9, (BODY_H - GAP * (pts.length - 1)) / pts.length);
        pts.forEach((p, i) => {
          const y = BODY_TOP + i * (h + GAP);
          card(s, x0, y, w, h); numberBadge(s, i + 1, x0 + 0.25, y + 0.25, 0.5);
          bodyText(s, p, x0 + 0.25, y + 0.9, w - 0.5, h - 1.05, 18);
        });
      }
    }
  },

  focus(s, slide, pts, idx, total) {
    chrome(s, slide, idx, total); header(s, slide);
    rect(s, M, BODY_TOP, 0.12, BODY_H * 0.6, C.accent);
    bodyText(s, pts[0] || "", M + 0.5, BODY_TOP, W - 2 * M - 0.5, BODY_H * 0.6, portrait ? 28 : 34);
  },

  callout(s, slide, pts, idx, total) {
    chrome(s, slide, idx, total); header(s, slide);
    s.addShape(pptx.ShapeType.roundRect, { x: M, y: BODY_TOP, w: W - 2 * M, h: BODY_H * 0.65, rectRadius: 0.15, fill: { color: C.accent }, line: { color: C.accent, width: 0 } });
    text(s, pts[0] || "", M + 0.5, BODY_TOP, W - 2 * M - 1.0, BODY_H * 0.65, { fontSize: portrait ? 26 : 30, bold: true, color: "FFFFFF", fit: "shrink" });
  },
};

// ---------- build ----------
pptx = new PptxGenJS();
pptx.defineLayout({ name: "MD2V", width: W, height: H });
pptx.layout = "MD2V";
pptx.title = data.title || "Deck";
pptx.author = "md-to-video";

const report = { aspect: portrait ? "9:16" : "16:9", slides: [], warnings: [] };
let prev = null, prev2 = null;
slides.forEach((slide, idx) => {
  const pts = pointsOf(slide);
  const layout = chooseLayout(slide, pts, idx, prev, prev2);
  if (!planOnly) {
    const s = pptx.addSlide();
    LAYOUTS[layout](s, slide, pts, idx, slides.length);
    // Speaker notes: the slide's own narration, verbatim.
    if (slide.narration) s.addNotes(slide.narration);
  }
  const entry = { slide_num: slide.slide_num, layout, title: slide.title };
  if (slide.code) entry.code = slide.code.file + ":" + (slide.code.lines || "");
  report.slides.push(entry);

  // Rule checks (reported, never silently "fixed").
  if (layout === prev && layout !== "code") report.warnings.push("slide " + slide.slide_num + ": same layout as the previous slide");
  if (layout === "title" && idx !== 0) report.warnings.push("slide " + slide.slide_num + ": title layout used again");
  if (idx === slides.length - 1 && /^(thank you|thanks|questions\??|q ?& ?a)\b/i.test((slide.title || "").trim())) {
    report.warnings.push("slide " + slide.slide_num + ": closing 'Thank you / Questions' slide (only if the user asked)");
  }
  pts.forEach((p) => {
    if (p.length > 110) report.warnings.push("slide " + slide.slide_num + ": a point is over 110 characters; shorten it");
  });
  if (slide.code) {
    const cl = codeLines(slide);
    if (cl.length > CODE_MAX_LINES) report.warnings.push("slide " + slide.slide_num + ": code snippet has " + cl.length + " lines (max " + CODE_MAX_LINES + ")");
    if (cl.some((l) => l.length > CODE_MAX_WIDTH)) report.warnings.push("slide " + slide.slide_num + ": a code line is over " + CODE_MAX_WIDTH + " characters");
    if (idx === 0) report.warnings.push("slide 1: code ignored on the title slide");
  }
  if (!pts.length && layout !== "title" && layout !== "code") report.warnings.push("slide " + slide.slide_num + ": no points to show");
  prev2 = prev; prev = layout;
});

if (planOnly && argv.includes("--json")) {
  console.log(JSON.stringify(report));   // machine-readable: build_slides.py uses it to find slides whose layout changed
  process.exit(0);
}
if (planOnly) {
  report.slides.forEach((r) => console.log(String(r.slide_num).padStart(2) + "  " + r.layout.padEnd(8) + r.title + (r.code ? "   [code " + r.code + "]" : "")));
  report.warnings.forEach((w) => console.log("WARNING:", w));
  process.exit(0);
}

pptx.writeFile({ fileName: outPath }).then(() => {
  fs.writeFileSync(outPath.replace(/\.pptx$/i, "") + ".layout.json", JSON.stringify(report, null, 2));
  console.log("wrote", outPath, "(" + slides.length + " slides)");
  report.warnings.forEach((w) => console.log("WARNING:", w));
});
