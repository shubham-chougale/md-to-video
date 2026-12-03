#!/usr/bin/env python3
"""Combine slide images and narration audio into a single MP4 with ffmpeg.

For every slide that has both an image (slide_NN.png) and audio (listed in
audio_manifest.json) it builds a short clip: the image held for the length of
the narration plus a pause, with a fade in/out. Clips are then joined.

Also writes timeline.json (actual start/duration of each slide in the final
video) next to the MP4, which make_subtitles.py uses for accurate timing.

Usage:
    python assemble_video.py SLIDES_DIR AUDIO_DIR OUT.mp4
                             [--pause 0.6] [--fade 0.4] [--fps 30] [--preset veryfast]
    python assemble_video.py --project PROJECT_DIR [--preview]
        Reads PROJECT/work/slides + work/audio, writes the next PROJECT/final/vN/<name>.mp4
        and PROJECT/work/timeline.json, and saves slides.json + theme.json to history/vN/.
        Old versions are never deleted unless you pass --keep N (or run project.py prune);
        once there are more than 3 it only prints a warning with the disk space used.
        With --preview it reads work/preview/* and writes
        work/preview/preview.mp4 (no new version).
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime

# Make sibling modules importable even under `python -I` (isolated mode).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import project  # noqa: E402
from ffmpeg_util import find_tool  # noqa: E402


def run(cmd):
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        tail = "\n".join(result.stderr.strip().splitlines()[-8:])
        raise RuntimeError("ffmpeg failed:\n" + tail)
    return result.stdout


def audio_seconds(ffprobe, path):
    out = run([ffprobe, "-v", "error", "-show_entries", "format=duration",
               "-of", "default=nw=1:nk=1", path])
    return float(out.strip())


def png_size(path):
    from PIL import Image
    with Image.open(path) as im:
        return im.size


def stale_slides(paths):
    """Check that the audio and images in work/ were built from the current slides.json.

    Returns (audio_stale, image_stale, problem): lists of slide numbers, and a message if
    the numbering is broken. Missing or pre-hash manifests are not reported (nothing to
    compare). Assembling still works with stale files; this only lets us warn.
    """
    try:
        with open(paths["slides_json"], encoding="utf-8") as f:
            slides = json.load(f)["slides"]
    except (OSError, ValueError, KeyError):
        return [], [], None
    problem = project.numbering_problem(slides)
    if problem:
        return [], [], problem
    audio_bad, image_bad = [], []
    try:
        import make_audio
        with open(os.path.join(paths["audio_dir"], "audio_manifest.json"), encoding="utf-8") as f:
            manifest = json.load(f)
        plan, _ = make_audio.plan_audio(slides, manifest, paths["audio_dir"], manifest.get("engine"),
                                        manifest.get("voice"), manifest.get("rate", "+0%"), None, False)
        def verifiable(n):          # old offline-voice audio has neither a hash nor sentence text
            e = manifest["slides"].get(str(n)) or {}
            return bool(e.get("hash") or e.get("timings"))
        audio_bad = sorted(n for n, step in plan.items()
                           if step["action"] in ("generate", "reuse") and verifiable(n))
    except (OSError, ValueError, KeyError, ImportError):
        pass
    try:
        import build_slides
        with open(os.path.join(paths["slides_dir"], "slides_manifest.json"), encoding="utf-8") as f:
            sm = json.load(f)
        st = sm["settings"]
        for s in slides:
            n = s["slide_num"]
            h = build_slides.image_hash(s, n, len(slides), st["theme"], tuple(st["size"]),
                                        st["max_points"])
            if sm["slides"].get(str(n)) != h:
                image_bad.append(n)
    except (OSError, ValueError, KeyError, ImportError):
        pass
    return audio_bad, image_bad, None


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("slides_dir", nargs="?")
    parser.add_argument("audio_dir", nargs="?")
    parser.add_argument("out_mp4", nargs="?")
    parser.add_argument("--project", help="project folder from project.py init")
    parser.add_argument("--preview", action="store_true",
                        help="with --project: assemble the slide-1 preview instead of a final version")
    parser.add_argument("--keep", type=int, default=0,
                        help="with --project: after building, DELETE all but the newest N "
                             "final/vN folders. Default 0: delete nothing (a warning is shown "
                             "when more than %d versions exist). history/ is never pruned."
                             % project.DEFAULT_KEEP)
    parser.add_argument("--timeline", help="timeline.json path (default: next to the MP4, "
                        "or PROJECT/work/timeline.json for a final version)")
    parser.add_argument("--pause", type=float, default=0.6,
                        help="seconds of silence after each slide's narration")
    parser.add_argument("--fade", type=float, default=0.4,
                        help="fade in/out seconds per slide (0 to disable)")
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--preset", default="veryfast",
                        help="x264 preset: ultrafast..veryslow (default veryfast; "
                             "slower presets give smaller files but take much longer)")
    args = parser.parse_args()
    timeline_out = args.timeline
    if args.project:
        p = project.paths(args.project)
        if args.preview:
            args.slides_dir = args.slides_dir or p["preview_slides"]
            args.audio_dir = args.audio_dir or p["preview_audio"]
            args.out_mp4 = args.out_mp4 or p["preview_mp4"]
        else:
            args.slides_dir = args.slides_dir or p["slides_dir"]
            args.audio_dir = args.audio_dir or p["audio_dir"]
            if not args.out_mp4:
                vdir = project.version_dir(args.project, project.latest_version(args.project) + 1)
                args.out_mp4 = os.path.join(vdir, p["name"] + ".mp4")
            timeline_out = timeline_out or p["timeline"]
    if not (args.slides_dir and args.audio_dir and args.out_mp4):
        parser.error("give SLIDES_DIR AUDIO_DIR OUT.mp4, or --project")

    if args.project and not args.preview:
        audio_bad, image_bad, problem = stale_slides(project.paths(args.project))
        if problem:
            print("WARNING:", problem)
        if audio_bad:
            print("WARNING: audio for slide(s) %s does not match slides.json (edited since "
                  "make_audio.py ran). Re-run make_audio.py, then assemble again, or this video "
                  "keeps the old narration." % ", ".join(map(str, audio_bad)))
        if image_bad:
            print("WARNING: image for slide(s) %s does not match slides.json (edited since "
                  "build_slides.py ran). Re-run build_slides.py." % ", ".join(map(str, image_bad)))

    ffmpeg, ffprobe = find_tool("ffmpeg"), find_tool("ffprobe")
    if not ffmpeg or not ffprobe:
        print("ERROR: ffmpeg/ffprobe not found. Run check_env.py for the install command.")
        return 1

    manifest_path = os.path.join(args.audio_dir, "audio_manifest.json")
    if not os.path.exists(manifest_path):
        print("ERROR: %s not found. Run make_audio.py first." % manifest_path)
        return 1
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)

    items = []
    for key in sorted(manifest["slides"], key=int):
        n = int(key)
        img = os.path.join(args.slides_dir, "slide_%02d.png" % n)
        aud = os.path.join(args.audio_dir, manifest["slides"][key]["file"])
        if not os.path.exists(img):
            print("skip slide %d: missing image %s" % (n, img))
            continue
        if not os.path.exists(aud):
            print("skip slide %d: missing audio %s" % (n, aud))
            continue
        items.append((n, img, aud))
    if not items:
        print("ERROR: no slides with both image and audio.")
        return 1

    # All clips must share one frame size; use the first image's size.
    w, h = png_size(items[0][1])
    w, h = w - (w % 2), h - (h % 2)

    out_dir = os.path.dirname(os.path.abspath(args.out_mp4))
    os.makedirs(out_dir, exist_ok=True)

    timeline, clips = [], []
    with tempfile.TemporaryDirectory() as tmp:
        cursor = 0.0
        for n, img, aud in items:
            dur_audio = audio_seconds(ffprobe, aud)
            total = dur_audio + args.pause
            clip = os.path.join(tmp, "clip_%02d.mp4" % n)

            vf = "scale=%d:%d,format=yuv420p" % (w, h)
            if args.fade > 0:
                f = min(args.fade, total / 4)
                vf += ",fade=t=in:st=0:d=%.2f,fade=t=out:st=%.2f:d=%.2f" % (f, total - f, f)

            cmd = [ffmpeg, "-y", "-loglevel", "error",
                   "-loop", "1", "-framerate", str(args.fps), "-i", img,
                   "-i", aud,
                   "-vf", vf,
                   "-af", "apad=pad_dur=%.2f,aresample=44100" % args.pause,
                   "-ac", "2", "-ar", "44100",
                   "-c:v", "libx264", "-preset", args.preset, "-tune", "stillimage",
                   "-r", str(args.fps), "-c:a", "aac", "-b:a", "160k",
                   "-t", "%.3f" % total, clip]
            run(cmd)
            clips.append(clip)
            timeline.append({"slide": n, "start": round(cursor, 3),
                             "duration": round(total, 3), "audio": round(dur_audio, 3)})
            cursor += total
            print("slide %2d  clip %.1fs" % (n, total))

        listing = os.path.join(tmp, "list.txt")
        with open(listing, "w", encoding="utf-8") as f:
            for c in clips:
                f.write("file '%s'\n" % c.replace("\\", "/"))
        run([ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
             "-i", listing, "-c", "copy", "-movflags", "+faststart", args.out_mp4])

    tl_path = timeline_out or os.path.splitext(args.out_mp4)[0] + ".timeline.json"
    os.makedirs(os.path.dirname(os.path.abspath(tl_path)), exist_ok=True)
    with open(tl_path, "w", encoding="utf-8") as f:
        json.dump({"total": round(cursor, 3), "slides": timeline}, f, indent=2)

    if args.project and not args.preview:
        meta = {"name": project.paths(args.project)["name"],
                "version": project.latest_version(args.project) + 0,
                "duration_seconds": round(cursor, 1),
                "voice": manifest.get("voice"), "engine": manifest.get("engine"),
                "voices": sorted({e.get("voice") or manifest.get("voice")
                                  for e in manifest["slides"].values()} - {None}),
                "slides": len(timeline),
                "size_mb": round(os.path.getsize(args.out_mp4) / 1e6, 1),
                "created": datetime.now().strftime("%Y-%m-%d %H:%M")}
        # version is taken from the folder the MP4 was written to
        m = re.fullmatch(r"v(\d+)", os.path.basename(out_dir))
        if m:
            meta["version"] = int(m.group(1))
        with open(os.path.join(out_dir, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)
        # Ship the editable deck next to the video when the slides were made from one.
        sp = project.paths(args.project)
        deck = os.path.join(os.path.dirname(sp["slides_dir"]), "deck.pptx")
        try:
            with open(os.path.join(sp["slides_dir"], "slides_manifest.json"), encoding="utf-8") as f:
                used_deck = json.load(f)["settings"].get("renderer") == "pptx"
        except (OSError, ValueError, KeyError):
            used_deck = False
        if used_deck and os.path.isfile(deck):
            shutil.copyfile(deck, os.path.join(out_dir, meta["name"] + ".pptx"))
            print("Deck: %s" % os.path.join(out_dir, meta["name"] + ".pptx"))
        if m:
            copied = project.snapshot_history(args.project, meta["version"])
            print("history/v%d: saved %s" % (meta["version"], ", ".join(copied) or "nothing"))
            if args.keep > 0:                         # only on explicit request
                errs = []
                gone = project.prune_finals(args.project, args.keep, errs)
                for n, msg in errs:
                    print("WARNING: could not delete old version v%d (is it open in a player?). "
                          "Close it and run `project.py prune` later. (%s)" % (n, msg))
                if gone:
                    print("Pruned old final version(s): %s (kept newest %d)"
                          % (", ".join("v%d" % n for n in gone), args.keep))
            else:
                kept = project.versions(args.project)
                if len(kept) > project.DEFAULT_KEEP:
                    print("WARNING: %d final versions are kept, using %.0f MB. Nothing was deleted. "
                          "To free space: python \"%s\" prune \"%s\" --keep %d"
                          % (len(kept), project.final_size_mb(args.project),
                             os.path.join(os.path.dirname(os.path.abspath(__file__)), "project.py"),
                             args.project,
                             project.DEFAULT_KEEP))

    mins, secs = divmod(int(cursor), 60)
    size_mb = os.path.getsize(args.out_mp4) / 1e6
    print("Wrote %s  (%dm %02ds, %dx%d, %.1f MB)" % (args.out_mp4, mins, secs, w, h, size_mb))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        print("ERROR:", e)
        sys.exit(1)
