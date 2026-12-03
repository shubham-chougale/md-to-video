#!/usr/bin/env python3
"""Merge on-screen points (and optional display titles) into slides.json.

POINTS.json maps slide number -> {"points": [...], "title": "optional", "code": {...}}:
    {"2": {"points": ["...", "..."]}, "12": {"title": "Short Title", "points": ["..."]}}

Narration text is never touched. A title override changes only what is drawn
on the slide.

A slide may also carry a code snippet to show on screen (repo Explore mode), taken
verbatim from extract_snippet.py:
    {"4": {"points": ["..."], "code": {"file": "src/auth.py", "lines": "10-22",
                                       "lang": "python", "text": "<exact lines>"}}}
`file`, `lines` and `text` are required; the text may be at most 12 lines of at most
90 characters. A bad snippet is an error and nothing is written. "code": null
removes a slide's snippet.

Usage:
    python apply_points.py SLIDES.json POINTS.json
    python apply_points.py --project PROJECT_DIR [POINTS.json]
        (slides: PROJECT_DIR/work/slides.json; points default: PROJECT_DIR/work/points.json)
"""
import json
import os
import re
import sys

# Make sibling modules importable even under `python -I` (isolated mode).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import project  # noqa: E402
import repo_util  # noqa: E402

MAX_CODE_LINES = 12
MAX_CODE_WIDTH = 90


def validate_code(code):
    """Problems with a slide's `code` value (empty list if it is fine)."""
    if not isinstance(code, dict):
        return ["code must be an object with file, lines and text"]
    problems = []
    for key in ("file", "lines", "text"):
        if not isinstance(code.get(key), str) or not code[key].strip():
            problems.append("code.%s is missing" % key)
    if problems:
        return problems
    if not re.fullmatch(r"\d+(-\d+)?", code["lines"].strip()):
        problems.append("code.lines must look like 10-22, got %r" % code["lines"])
    rows = code["text"].splitlines()
    if len(rows) > MAX_CODE_LINES:
        problems.append("code.text has %d lines (max %d): narrow the range" % (len(rows), MAX_CODE_LINES))
    wide = [i for i, r in enumerate(rows, 1) if len(r.expandtabs(4)) > MAX_CODE_WIDTH]
    if wide:
        problems.append("code.text line(s) %s are over %d characters"
                        % (", ".join(map(str, wide[:5])), MAX_CODE_WIDTH))
    return problems


def main():
    argv = sys.argv[1:]
    if argv and argv[0] == "--project" and len(argv) in (2, 3):
        p = project.paths(argv[1])
        slides_path = p["slides_json"]
        points_path = argv[2] if len(argv) == 3 else p["points_json"]
    elif len(argv) == 2 and not argv[0].startswith("--"):
        slides_path, points_path = argv
    else:
        print(__doc__)
        return 2
    with open(slides_path, encoding="utf-8") as f:
        data = json.load(f)
    with open(points_path, encoding="utf-8") as f:
        extra = json.load(f)

    by_num = {str(s["slide_num"]): s for s in data["slides"]}
    unknown = [k for k in extra if k not in by_num]
    if unknown:
        print("WARNING: no such slide(s):", ", ".join(unknown))

    problems = []
    for key, item in extra.items():
        if by_num.get(key) and item.get("code") is not None:
            problems += ["slide %s: %s" % (key, p) for p in validate_code(item["code"])]
    if problems:
        for p in problems:
            print("ERROR:", p)
        print("Nothing was written.")
        return 1

    for key, item in extra.items():
        s = by_num.get(key)
        if not s:
            continue
        if item.get("points"):
            s["points"] = item["points"]
        if item.get("title"):
            s["title"] = item["title"]
        if "code" in item:
            if item["code"] is None:
                s.pop("code", None)
            else:
                code = dict(item["code"])
                code["lang"] = code.get("lang") or repo_util.lang_of(code["file"])
                s["code"] = {k: code[k] for k in ("file", "lines", "lang", "text")}

    for s in data["slides"]:
        if s.get("code") and len(s.get("points") or []) > 2:
            print("WARNING: slide %s has a code snippet, so only its first 2 points are shown." % s["slide_num"])

    missing = [str(s["slide_num"]) for s in data["slides"] if not s.get("points")]
    with open(slides_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    print("Applied to %d slide(s)." % (len(extra) - len(unknown)))
    if missing:
        print("Slides still without points (auto-derived bullets will be used):", ", ".join(missing))
    return 0


if __name__ == "__main__":
    sys.exit(main())
