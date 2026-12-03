#!/usr/bin/env python3
"""Extract exact lines from a repo file as JSON, for showing code on a slide.

Code on slides is always produced by this script, never typed by the model.

Output: {"file": ..., "lines": "10-22", "lang": ..., "text": "<exact lines>"}.
  - Refuses a range longer than --max-lines (default 12): narrow it.
  - Refuses secret-looking files (.env, keys, credentials...), binary and huge files.
  - Refuses a range containing a private key block.
  - Masks values that look like secrets (api keys, tokens, passwords, connection-string
    passwords) with ****; the line count never changes. "masked" lists the line numbers.
  - "warnings" lists lines wider than 90 characters (the slide limit).

Usage:
    python extract_snippet.py REPO path:start-end [--max-lines 12]
Exit codes: 0 ok, 2 refused (message on stderr).
"""
import argparse
import json
import os
import re
import sys

# Make sibling modules importable even under `python -I` (isolated mode).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import repo_util  # noqa: E402

MAX_LINES = 12
MAX_WIDTH = 90

PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY")
# name = value, name: value, "name": "value" where the name suggests a secret.
ASSIGNMENT = re.compile(
    r"(?i)((?:[\w.-]*)(?:api[_-]?key|secret|token|passw(?:or)?d|pwd|private[_-]?key|"
    r"access[_-]?key|auth[_-]?key|client[_-]?secret)[\w.-]*[\"']?\s*[:=]\s*)"
    r"([\"']?)([^\s\"',;)]{4,})(\2)")
# Well-known token shapes, wherever they appear.
TOKEN_SHAPES = re.compile(
    r"\b(AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}|"
    r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,})")
CONN_PASSWORD = re.compile(r"(\b[a-zA-Z][\w+.-]*://[^\s:/@]+:)([^\s@/]+)(@)")


def mask_line(line):
    """Return (masked_line, changed)."""
    out = ASSIGNMENT.sub(lambda m: m.group(1) + m.group(2) + "****" + m.group(4), line)
    out = TOKEN_SHAPES.sub("****", out)
    out = CONN_PASSWORD.sub(r"\1****\3", out)
    return out, out != line


def extract(repo, spec, max_lines=MAX_LINES):
    """Return the result dict, or raise ValueError with a message for the user."""
    rel, start, end = repo_util.parse_ref(spec)
    name = os.path.basename(rel)
    if repo_util.is_secret_name(name):
        raise ValueError("refusing to read %s: it looks like a secret or credentials file" % rel)
    full = repo_util.resolve_inside(repo, rel)
    if not os.path.isfile(full):
        raise ValueError("no such file in the repo: %s" % rel)
    if os.path.splitext(name)[1].lower() in repo_util.BINARY_EXT:
        raise ValueError("refusing to read %s: binary file" % rel)
    count = end - start + 1
    if count > max_lines:
        raise ValueError("range %d-%d is %d lines (max %d): narrow it to the lines that matter"
                         % (start, end, count, max_lines))
    text = repo_util.read_text(full)
    if text is None:
        raise ValueError("refusing to read %s: binary or over %d KB" % (rel, repo_util.MAX_BYTES // 1024))
    lines = text.splitlines()
    if end > len(lines):
        raise ValueError("%s has only %d lines (asked for %d-%d)" % (rel, len(lines), start, end))
    chosen = lines[start - 1:end]
    if any(PRIVATE_KEY.search(l) for l in chosen):
        raise ValueError("refusing: lines %d-%d of %s contain a private key" % (start, end, rel))
    masked, warnings, out = [], [], []
    for i, line in enumerate(chosen, start):
        new, changed = mask_line(line)
        if changed:
            masked.append(i)
        if len(new) > MAX_WIDTH:
            warnings.append("line %d is %d characters (slide limit %d)" % (i, len(new), MAX_WIDTH))
        out.append(new)
    result = {"file": rel, "lines": "%d-%d" % (start, end), "lang": repo_util.lang_of(rel),
              "text": "\n".join(out)}
    if masked:
        result["masked"] = masked
    if warnings:
        result["warnings"] = warnings
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("repo")
    parser.add_argument("spec", help="path:start-end, relative to the repo")
    parser.add_argument("--max-lines", type=int, default=MAX_LINES)
    args = parser.parse_args()
    try:
        result = extract(args.repo, args.spec, args.max_lines)
    except ValueError as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
