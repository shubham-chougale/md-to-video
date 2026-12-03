#!/usr/bin/env python3
"""Create an SRT subtitle file for the assembled video.

Uses the sentence timings in audio_manifest.json (from make_audio.py) and the
actual slide start times in the timeline.json written by assemble_video.py.
Long sentences are split into shorter cues, timed in proportion to length.
Needs the edge engine's timings; the offline pyttsx3 engine has none, so there
it falls back to one cue per slide spanning its narration.

Usage:
    python make_subtitles.py AUDIO_DIR TIMELINE.json SLIDES.json OUT.srt
                             [--max-words 12]
    python make_subtitles.py --project PROJECT_DIR
        Reads PROJECT/work/audio, work/timeline.json and work/slides.json; writes
        <name>.srt into the latest PROJECT/final/vN/ (the one assemble_video.py just made).
    Add --embed to also write <name>_subs.mp4 with a toggleable subtitle track
    (fast, no re-encode), or --burn for <name>_subs.mp4 with the text drawn into
    the picture (re-encodes the video, much slower). Both need --project.
"""
import argparse
import json
import os
import re
import subprocess
import sys

# Make sibling modules importable even under `python -I` (isolated mode).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import project  # noqa: E402
from ffmpeg_util import find_tool  # noqa: E402


# Burned-in subtitle look. libass sizes are relative to a 288-unit-high frame, so FontSize=11 is
# about 3.8% of the video height in any aspect (the default, 16, was 5.5%: huge in 9:16), and
# MarginV=30 lifts the text about 10% above the bottom edge, clear of the slide footer and logo.
BURN_STYLE = "FontName=Arial,FontSize=11,Outline=2,Shadow=0,MarginV=30"


def srt_time(seconds):
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def split_cue(text, start, end, max_words):
    words = text.split()
    if len(words) <= max_words:
        return [(start, end, text)]
    # Prefer breaking at commas/semicolons near the middle of long cues.
    chunks, current = [], []
    for w in words:
        current.append(w)
        if len(current) >= max_words or (len(current) >= max_words // 2 and re.search(r"[,;:]$", w)):
            chunks.append(current)
            current = []
    if current:
        if chunks and len(current) < 3:
            chunks[-1].extend(current)
        else:
            chunks.append(current)
    total_chars = sum(len(" ".join(c)) for c in chunks) or 1
    cues, t = [], start
    for c in chunks:
        part = (end - start) * len(" ".join(c)) / total_chars
        cues.append((t, t + part, " ".join(c)))
        t += part
    return cues


def two_lines(text, width=42):
    if len(text) <= width:
        return text
    mid = len(text) // 2
    left = text.rfind(" ", 0, mid + 1)
    right = text.find(" ", mid)
    cut = left if left != -1 and (right == -1 or mid - left <= right - mid) else right
    if cut == -1:
        return text
    return text[:cut] + "\n" + text[cut + 1:]


def mux_subtitles(srt_path, mode):
    """Write <name>_subs.mp4 next to the SRT: embedded track or burned in."""
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        print("ERROR: ffmpeg not found. Run check_env.py for the install command.")
        return 1
    folder, srt = os.path.split(os.path.abspath(srt_path))
    base = os.path.splitext(srt)[0]
    src, out = base + ".mp4", base + "_subs.mp4"
    if not os.path.exists(os.path.join(folder, src)):
        print("ERROR: %s not found next to the SRT." % src)
        return 1
    if mode == "embed":
        cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", src, "-i", srt,
               "-map", "0:v", "-map", "0:a", "-map", "1:0",
               "-c:v", "copy", "-c:a", "copy", "-c:s", "mov_text", out]
    else:
        # Relative names with cwd=folder avoid filter-path escaping (Windows drive colons).
        cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", src,
               "-vf", "subtitles=" + srt + ":force_style='" + BURN_STYLE + "'",
               "-c:v", "libx264", "-preset", "medium",
               "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "copy", out]
    r = subprocess.run(cmd, cwd=folder, capture_output=True, text=True)
    if r.returncode != 0:
        print("ERROR: ffmpeg failed:\n" + "\n".join(r.stderr.strip().splitlines()[-8:]))
        return 1
    print("Wrote %s (%s subtitles)" % (os.path.join(folder, out),
                                       "embedded" if mode == "embed" else "burned-in"))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("audio_dir", nargs="?")
    parser.add_argument("timeline", nargs="?")
    parser.add_argument("slides_json", nargs="?")
    parser.add_argument("out_srt", nargs="?")
    parser.add_argument("--project", help="project folder from project.py init")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--embed", action="store_true",
                       help="also write <name>_subs.mp4 with a toggleable subtitle track")
    group.add_argument("--burn", action="store_true",
                       help="also write <name>_subs.mp4 with subtitles drawn into the picture "
                            "(re-encodes; slow)")
    parser.add_argument("--max-words", type=int, default=12)
    args = parser.parse_args()
    if args.project:
        p = project.paths(args.project)
        args.audio_dir = args.audio_dir or p["audio_dir"]
        args.timeline = args.timeline or p["timeline"]
        args.slides_json = args.slides_json or p["slides_json"]
        if not args.out_srt:
            latest = project.latest_version(args.project)
            if not latest:
                print("ERROR: no final/vN folder yet. Run assemble_video.py --project first.")
                return 1
            args.out_srt = os.path.join(project.version_dir(args.project, latest),
                                        p["name"] + ".srt")
    if (args.embed or args.burn) and not args.project:
        parser.error("--embed/--burn need --project")
    if not (args.audio_dir and args.timeline and args.slides_json and args.out_srt):
        parser.error("give AUDIO_DIR TIMELINE SLIDES_JSON OUT.srt, or --project")

    with open(args.audio_dir.rstrip("/\\") + "/audio_manifest.json", encoding="utf-8") as f:
        manifest = json.load(f)
    with open(args.timeline, encoding="utf-8") as f:
        timeline = json.load(f)["slides"]
    with open(args.slides_json, encoding="utf-8") as f:
        narration = {str(s["slide_num"]): s["narration"] for s in json.load(f)["slides"]}

    cues = []
    for entry in timeline:
        key = str(entry["slide"])
        info = manifest["slides"].get(key)
        if not info:
            continue
        offset = entry["start"]
        timings = info.get("timings") or []
        if timings:
            for t in timings:
                text = re.sub(r"\s+", " ", t["text"]).strip()
                if text:
                    cues.extend(split_cue(text, offset + t["start"], offset + t["end"],
                                          args.max_words))
        elif narration.get(key):
            cues.extend(split_cue(narration[key], offset, offset + entry["audio"],
                                  args.max_words))

    cues.sort(key=lambda c: c[0])
    # Avoid overlaps between consecutive cues.
    for i in range(len(cues) - 1):
        if cues[i][1] > cues[i + 1][0]:
            cues[i] = (cues[i][0], cues[i + 1][0], cues[i][2])

    with open(args.out_srt, "w", encoding="utf-8") as f:
        for i, (s, e, text) in enumerate(cues, 1):
            f.write("%d\n%s --> %s\n%s\n\n" % (i, srt_time(s), srt_time(e), two_lines(text)))

    print("Wrote %d subtitle cues to %s" % (len(cues), args.out_srt))
    if not cues:
        return 1
    if args.embed or args.burn:
        return mux_subtitles(args.out_srt, "embed" if args.embed else "burn")
    return 0


if __name__ == "__main__":
    sys.exit(main())
