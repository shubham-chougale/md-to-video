#!/usr/bin/env python3
"""Render a .pptx deck to one PNG per slide (slide_01.png, ...).

LibreOffice (headless) converts the deck to a PDF, then PyMuPDF rasterises each
page to the exact video size. Both are optional dependencies: build_slides.py
falls back to its Pillow renderer when either is missing.

Usage:
    python render_deck.py DECK.pptx OUT_DIR [--size 1920x1080] [--slides 1,2]
"""
import argparse
import glob
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile


def find_soffice():
    """LibreOffice's command-line binary, or None."""
    for name in ("soffice", "libreoffice", "soffice.exe"):
        found = shutil.which(name)
        if found:
            return found
    candidates = []
    if sys.platform.startswith("win"):
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
            if base:
                candidates.append(os.path.join(base, "LibreOffice", "program", "soffice.exe"))
    elif sys.platform == "darwin":
        candidates.append("/Applications/LibreOffice.app/Contents/MacOS/soffice")
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


def _pymupdf():
    """The PyMuPDF module (`pymupdf`, or the older `fitz` name), or None."""
    for name in ("pymupdf", "fitz"):
        if importlib.util.find_spec(name) is not None:
            return importlib.import_module(name)
    return None


def have_pymupdf():
    return importlib.util.find_spec("pymupdf") is not None or importlib.util.find_spec("fitz") is not None


def available():
    """(ok, reason). ok is True when a deck can be rendered here."""
    if not find_soffice():
        return False, "LibreOffice (soffice) not found"
    if not have_pymupdf():
        return False, "PyMuPDF not installed (pip install pymupdf)"
    return True, ""


def pptx_to_pdf(pptx_path, pdf_dir):
    soffice = find_soffice()
    if not soffice:
        raise RuntimeError("LibreOffice (soffice) not found")
    # A private profile dir avoids "already running" lock clashes with the user's own LibreOffice.
    profile = tempfile.mkdtemp(prefix="md2v_lo_")
    try:
        uri = "file:///" + profile.replace("\\", "/").lstrip("/")
        cmd = [soffice, "-env:UserInstallation=" + uri, "--headless", "--convert-to", "pdf",
               "--outdir", pdf_dir, pptx_path]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    pdf = os.path.join(pdf_dir, os.path.splitext(os.path.basename(pptx_path))[0] + ".pdf")
    if proc.returncode != 0 or not os.path.isfile(pdf):
        raise RuntimeError("LibreOffice conversion failed: " + (proc.stderr or proc.stdout).strip()[:300])
    return pdf


def pdf_to_pngs(pdf_path, out_dir, size, wanted=None):
    fitz = _pymupdf()  # PyMuPDF
    os.makedirs(out_dir, exist_ok=True)
    written = []
    doc = fitz.open(pdf_path)
    try:
        for i, page in enumerate(doc, start=1):
            if wanted and i not in wanted:
                continue
            zoom = size[0] / page.rect.width
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            out = os.path.join(out_dir, "slide_%02d.png" % i)
            pix.save(out)
            # Exact video size (rounding can leave us a pixel off).
            if (pix.width, pix.height) != tuple(size):
                from PIL import Image
                Image.open(out).convert("RGB").resize(tuple(size), Image.LANCZOS).save(out, "PNG")
            written.append(out)
    finally:
        doc.close()
    return written


def render_deck(pptx_path, out_dir, size, wanted=None):
    """Render the deck's slides to out_dir/slide_NN.png; returns the written paths."""
    tmp = tempfile.mkdtemp(prefix="md2v_pdf_")
    try:
        pdf = pptx_to_pdf(os.path.abspath(pptx_path), tmp)
        return pdf_to_pngs(pdf, out_dir, size, wanted)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("pptx")
    parser.add_argument("out_dir")
    parser.add_argument("--size", default="1920x1080")
    parser.add_argument("--slides", help="comma-separated slide numbers (default: all)")
    args = parser.parse_args()
    ok, why = available()
    if not ok:
        print("ERROR:", why)
        return 1
    w, h = (int(x) for x in args.size.lower().split("x"))
    wanted = {int(x) for x in args.slides.split(",")} if args.slides else None
    for p in render_deck(args.pptx, args.out_dir, (w, h), wanted):
        print("wrote", p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
