#!/usr/bin/env python3
"""Check a markdown file for video-readiness and print a report.

Detects things that make narration awkward or wrong: meta/source sections,
production labels, tables, slides that are too long or too short, unattributed
quotes, mixed British/American spelling, and heavy bullet fragments.
This is a mechanical pre-check; facts still need human verification.

Usage:
    python review_markdown.py INPUT.md [--max-words 160] [--min-words 40]

Exit code: 0 if no errors, 1 if any error-level issue was found.
"""
import argparse
import re
import sys

WORDS_PER_MINUTE = 150

META_HEADING = re.compile(
    r"\b(gaps?|source notes?|sources?|notes?|todo|references?|appendix|changelog|draft)\b", re.I)
PRODUCTION_LABEL = re.compile(
    r"(\*\(?\s*(table|title|image|chart)\s+slide\s*\)?\*|\(\s*table slide\s*\)|^\s*\*Sources?:)",
    re.I)
SLIDE_PREFIX = re.compile(r"^#{2,}\s*Slide\s+\d+(\.\d+)?\s*[:.-]", re.I)
# Only a label at the start of a line/bullet ("Scenario: ..."), not "for example: ...".
LABEL = re.compile(r"^\s*(?:[-*+]\s+)?\*{0,2}(Scenario|Explanation|Note|Example)\s*:", re.I)
VAGUE_SOURCE = re.compile(r"\bthe (guide|article|report|paper|docs?|source|study)\b", re.I)

# (British, American) pairs, matched as whole-word prefixes.
SPELLING = [
    ("summaris", "summariz"), ("optimis", "optimiz"), ("sanitis", "sanitiz"),
    ("organis", "organiz"), ("recognis", "recogniz"), ("standardis", "standardiz"),
    ("popularis", "populariz"), ("formalis", "formaliz"), ("behaviour", "behavior"),
    ("colour", "color"), ("judgement", "judgment"), ("centre", "center"),
    ("analys", "analyz"), ("prioritis", "prioritiz"), ("customis", "customiz"),
]


def slide_level(text):
    """Slides are '##' headings, unless the file nests '###' under '##' (then '###')."""
    return 3 if re.search(r"^###\s+", text, re.M) else 2


def split_slides(text):
    level = slide_level(text)
    slides, current = [], None
    for i, line in enumerate(text.splitlines(), 1):
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m and len(m.group(1)) == level:
            current = {"title": m.group(2).strip(), "line": i, "lines": []}
            slides.append(current)
        elif m and len(m.group(1)) < level:
            current = None
        elif current is not None:
            current["lines"].append((i, line))
    return slides


def word_count(lines):
    body = " ".join(l for _, l in lines if not l.strip().startswith("|"))
    body = re.sub(r"[#*`_>|-]", " ", body)
    return len(body.split())


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("input")
    parser.add_argument("--max-words", type=int, default=160,
                        help="warn if a slide's narration exceeds this (default 160)")
    parser.add_argument("--min-words", type=int, default=40,
                        help="warn if a slide's narration is below this (default 40)")
    args = parser.parse_args()

    with open(args.input, encoding="utf-8") as f:
        text = f.read()
    lines = text.splitlines()

    errors, warnings, info = [], [], []

    # --- Structure ---------------------------------------------------------
    slides = split_slides(text)
    if not slides:
        errors.append("No slide headings found ('##', or '###' if nested): nothing to split.")
    h1s = [l for l in lines if re.match(r"^#\s+", l)]
    if not h1s:
        warnings.append("No '# ' title heading found.")

    # --- Text that would be dropped (under a heading above slide level) ------
    level = slide_level(text)
    last_heading, last_line = None, 0
    for i, line in enumerate(lines, 1):
        hm = re.match(r"^(#{1,6})\s+(.*)$", line)
        if hm:
            last_heading, last_line = (len(hm.group(1)), hm.group(2).strip()), i
            continue
        if (last_heading and last_heading[0] < level and line.strip()
                and not re.match(r"^\s*-{3,}\s*$", line)):
            errors.append("Line %d: text under '%s' is not inside any slide and will be dropped; "
                          "make that heading a slide ('%s')." % (
                              i, last_heading[1], "#" * level))
            last_heading = None  # report once per heading

    # --- Meta content ------------------------------------------------------
    for i, line in enumerate(lines, 1):
        hm = re.match(r"^#{1,6}\s+(.*)$", line)
        if hm and META_HEADING.search(hm.group(1)):
            errors.append("Line %d: '%s' looks like meta/source content that would be narrated; "
                          "remove it or move it to a separate file." % (i, hm.group(1).strip()))
    for i, line in enumerate(lines, 1):
        if PRODUCTION_LABEL.search(line):
            errors.append("Line %d: production label would be read aloud: %s" % (i, line.strip()[:60]))
        if SLIDE_PREFIX.match(line):
            warnings.append("Line %d: 'Slide x.y:' numbering in heading: %s" % (i, line.strip()[:60]))
        if LABEL.search(line):
            warnings.append("Line %d: label like 'Scenario:'/'Explanation:' reads oddly aloud." % i)

    # --- Tables, code -------------------------------------------------------
    table_lines = [i for i, l in enumerate(lines, 1) if l.strip().startswith("|")]
    if table_lines:
        warnings.append("Tables found (starting line %d): tables do not narrate; "
                        "rewrite as prose or short grouped sentences." % table_lines[0])
    if any(l.strip().startswith("```") for l in lines):
        warnings.append("Code blocks found: they are skipped in narration.")

    # --- Per-slide length ---------------------------------------------------
    total = 0
    for s in slides:
        wc = word_count(s["lines"])
        total += wc
        if wc == 0:
            errors.append("Line %d: slide '%s' has no text." % (s["line"], s["title"]))
        elif wc > args.max_words:
            warnings.append("Line %d: slide '%s' is %d words (> %d); consider splitting."
                            % (s["line"], s["title"], wc, args.max_words))
        elif wc < args.min_words:
            warnings.append("Line %d: slide '%s' is only %d words (< %d); may feel thin."
                            % (s["line"], s["title"], wc, args.min_words))
        bullets = sum(1 for _, l in s["lines"] if re.match(r"^\s*[-*+]\s+", l))
        if bullets >= 5:
            warnings.append("Line %d: slide '%s' has %d bullets; fragments read choppily, "
                            "prefer flowing sentences." % (s["line"], s["title"], bullets))

    # --- Unattributed quotes ------------------------------------------------
    for i, line in enumerate(lines, 1):
        if VAGUE_SOURCE.search(line) and '"' in line:
            warnings.append("Line %d: quote attributed to an unnamed source ('the guide' etc.)." % i)

    # --- Spelling consistency ----------------------------------------------
    lower = text.lower()
    british = sum(len(re.findall(r"\b" + b, lower)) for b, _ in SPELLING)
    american = sum(len(re.findall(r"\b" + a, lower)) for _, a in SPELLING)
    if british and american:
        warnings.append("Mixed spelling: %d British vs %d American variants; pick one."
                        % (british, american))
    elif british:
        info.append("Spelling looks British (%d hits); set voice accent to match." % british)
    elif american:
        info.append("Spelling looks American (%d hits)." % american)

    # --- Report -------------------------------------------------------------
    mins, secs = divmod(round(total / WORDS_PER_MINUTE * 60), 60)
    print("File: %s" % args.input)
    print("Slides: %d | words: %d | est. narration: %dm %02ds" % (len(slides), total, mins, secs))
    print()
    for label, items in (("ERRORS", errors), ("WARNINGS", warnings), ("INFO", info)):
        if items:
            print("%s (%d)" % (label, len(items)))
            for it in items:
                print("  - " + it)
            print()
    print("Reminder: statistics, quotes and dates still need human verification.")
    print()
    if errors:
        print("Readiness: NOT READY (fix errors first)")
    elif warnings:
        print("Readiness: READY WITH TWEAKS")
    else:
        print("Readiness: READY")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
