#!/usr/bin/env python3
"""Check that the tools md-to-video needs are available.

Reports what is present and what is missing, and prints install hints.
It never installs anything itself.

Usage:
    python check_env.py            # human-readable report
    python check_env.py --json     # machine-readable report

Exit code: 0 if everything required is present, 1 otherwise.
"""
import argparse
import importlib.util
import json
import os
import shutil
import sys

# Make sibling modules importable even under `python -I` (isolated mode).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import render_deck  # noqa: E402
from ffmpeg_util import find_tool  # noqa: E402

MIN_PYTHON = (3, 10)
SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def has_module(name):
    return importlib.util.find_spec(name) is not None


def ffmpeg_install_hint():
    if sys.platform.startswith("win"):
        return "winget install Gyan.FFmpeg   (then reopen the terminal)"
    if sys.platform == "darwin":
        return "brew install ffmpeg"
    return "Debian/Ubuntu: sudo apt install ffmpeg   |   Fedora: sudo dnf install ffmpeg"


def run_checks():
    checks = []

    ok = sys.version_info >= MIN_PYTHON
    checks.append({
        "name": "python",
        "required": True,
        "ok": ok,
        "detail": sys.version.split()[0],
        "hint": "Install Python %d.%d or newer." % MIN_PYTHON,
    })

    ffmpeg = find_tool("ffmpeg")
    ffprobe = find_tool("ffprobe")
    checks.append({
        "name": "ffmpeg",
        "required": True,
        "ok": ffmpeg is not None,
        "detail": ffmpeg or "not found on PATH",
        "hint": ffmpeg_install_hint(),
    })
    checks.append({
        "name": "ffprobe",
        "required": True,
        "ok": ffprobe is not None,
        "detail": ffprobe or "not found (comes with ffmpeg)",
        "hint": "Installed together with ffmpeg.",
    })

    checks.append({
        "name": "pillow",
        "required": True,
        "ok": has_module("PIL"),
        "detail": "installed" if has_module("PIL") else "missing",
        "hint": "pip install pillow",
    })

    edge = has_module("edge_tts")
    pyttsx = has_module("pyttsx3")
    checks.append({
        "name": "edge-tts",
        "required": False,
        "ok": edge,
        "detail": "installed" if edge else "missing",
        "hint": "pip install edge-tts   (natural voices, needs internet)",
    })
    checks.append({
        "name": "pyttsx3",
        "required": False,
        "ok": pyttsx,
        "detail": "installed" if pyttsx else "missing",
        "hint": "pip install pyttsx3   (offline fallback voice)",
    })
    # At least one speech engine is required.
    checks.append({
        "name": "speech engine (edge-tts or pyttsx3)",
        "required": True,
        "ok": edge or pyttsx,
        "detail": "ok" if (edge or pyttsx) else "neither installed",
        "hint": "pip install edge-tts",
    })
    # Optional: the editable-deck renderer (PptxGenJS + LibreOffice + PyMuPDF).
    # Without all four, build_slides.py falls back to the Pillow renderer.
    node = shutil.which("node")
    checks.append({
        "name": "node (deck renderer)",
        "required": False, "ok": node is not None,
        "detail": node or "not found",
        "hint": "Install Node.js 18+ (Windows: winget install OpenJS.NodeJS.LTS)",
    })
    pptxgenjs = os.path.isdir(os.path.join(SKILL_DIR, "node_modules", "pptxgenjs"))
    checks.append({
        "name": "pptxgenjs (deck renderer)",
        "required": False, "ok": pptxgenjs,
        "detail": "installed" if pptxgenjs else "missing",
        "hint": "cd \"%s\" && npm install" % SKILL_DIR,
    })
    soffice = render_deck.find_soffice()
    checks.append({
        "name": "LibreOffice (deck renderer)",
        "required": False, "ok": soffice is not None,
        "detail": soffice or "not found",
        "hint": ("Windows: winget install TheDocumentFoundation.LibreOffice  |  "
                 "macOS: brew install --cask libreoffice  |  Linux: sudo apt install libreoffice-impress"),
    })
    fitz = render_deck.have_pymupdf()
    checks.append({
        "name": "pymupdf (deck renderer)",
        "required": False, "ok": fitz,
        "detail": "installed" if fitz else "missing",
        "hint": "pip install pymupdf",
    })
    # Optional: git, needed only to clone a repo from a Git URL (repo modes).
    git = shutil.which("git")
    checks.append({
        "name": "git (repo from URL only)",
        "required": False, "ok": git is not None,
        "detail": git or "not found",
        "hint": "Needed only to clone a repo from a URL. Windows: winget install Git.Git  |  macOS: brew install git  |  Linux: sudo apt install git",
    })
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args()

    checks = run_checks()
    ready = all(c["ok"] for c in checks if c["required"])

    if args.json:
        print(json.dumps({"ready": ready, "checks": checks}, indent=2))
    else:
        for c in checks:
            mark = "OK     " if c["ok"] else ("MISSING" if c["required"] else "optional")
            print("[%s] %-38s %s" % (mark, c["name"], c["detail"]))
            if not c["ok"]:
                print("          -> %s" % c["hint"])
        print()
        print("Ready to build video." if ready else "Not ready: install the missing items above.")

    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
