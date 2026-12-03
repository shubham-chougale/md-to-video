#!/usr/bin/env python3
"""Generate short voice samples so the user can choose a narrator.

Each sample reads the opening of the user's own narration (first 2-3
sentences of a slide, about 40 words), so the voices are compared on the
real content. Uses edge-tts (free, needs internet).

Usage:
    python voice_samples.py SLIDES.json OUT_DIR
                            [--accent en-US,en-IN,en-GB,en-AU]
                            [--gender female|male]
                            [--voices en-US-AriaNeural,en-GB-SoniaNeural]
                            [--slide 1] [--text "custom sample text"]
                            [--rate +0%] [--all]

By default a curated set of well-regarded English voices is used; --all uses
every English voice found for the chosen accents.
"""
import argparse
import asyncio
import json
import os
import re
import sys

# Make sibling modules importable even under `python -I` (isolated mode).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import project  # noqa: E402
from make_audio import edge_synthesize  # noqa: E402

CURATED = [
    "en-US-AriaNeural", "en-US-JennyNeural", "en-US-AvaNeural", "en-US-EmmaNeural",
    "en-US-GuyNeural", "en-US-AndrewNeural", "en-US-BrianNeural", "en-US-ChristopherNeural",
    "en-GB-SoniaNeural", "en-GB-RyanNeural",
    "en-IN-NeerjaNeural", "en-IN-PrabhatNeural",
    "en-AU-NatashaNeural",
]


def sample_text(narration, max_words=45):
    sentences = re.split(r"(?<=[.!?])\s+", narration.strip())
    out, count = [], 0
    for s in sentences:
        n = len(s.split())
        if out and count + n > max_words:
            break
        out.append(s)
        count += n
        if count >= max_words * 0.7:
            break
    return " ".join(out)


async def available_voices():
    import edge_tts
    return await edge_tts.list_voices()


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("slides_json", nargs="?",
                        help="default with --project: PROJECT/work/slides.json")
    parser.add_argument("out_dir", nargs="?",
                        help="default with --project: PROJECT/work/voice_samples")
    parser.add_argument("--project", help="project folder from project.py init")
    parser.add_argument("--accent", default="en-US,en-GB,en-IN,en-AU",
                        help="comma-separated locales")
    parser.add_argument("--gender", choices=["female", "male"])
    parser.add_argument("--voices", help="comma-separated explicit voice names")
    parser.add_argument("--slide", type=int, default=1)
    parser.add_argument("--text")
    parser.add_argument("--rate", default="+0%")
    parser.add_argument("--all", action="store_true", help="every English voice for the accents")
    args = parser.parse_args(project.join_rate_arg(sys.argv[1:]))
    if args.project:
        p = project.paths(args.project)
        args.slides_json = args.slides_json or p["slides_json"]
        args.out_dir = args.out_dir or p["samples_dir"]
    if not args.slides_json or not args.out_dir:
        parser.error("give SLIDES_JSON and OUT_DIR, or --project")

    if args.text:
        text = args.text
    else:
        with open(args.slides_json, encoding="utf-8") as f:
            slides = json.load(f)["slides"]
        match = [s for s in slides if s["slide_num"] == args.slide]
        if not match:
            print("ERROR: slide %d not found." % args.slide)
            return 1
        text = sample_text(match[0]["narration"])
    if not text:
        print("ERROR: no sample text.")
        return 1

    try:
        voices = asyncio.run(available_voices())
    except Exception as e:
        print("ERROR: could not reach the voice service (%s). edge-tts needs internet." % e)
        return 1
    info = {v["ShortName"]: v for v in voices}

    locales = {x.strip().lower() for x in args.accent.split(",") if x.strip()}
    if args.voices:
        names = [v.strip() for v in args.voices.split(",") if v.strip()]
    elif args.all:
        names = sorted(n for n, v in info.items() if v["Locale"].lower() in locales)
    else:
        names = [n for n in CURATED if n in info and info[n]["Locale"].lower() in locales]
    if args.gender:
        names = [n for n in names if n in info and info[n]["Gender"].lower() == args.gender]
    unknown = [n for n in names if n not in info]
    if unknown:
        print("WARNING: unknown voice(s) skipped:", ", ".join(unknown))
        names = [n for n in names if n in info]
    if not names:
        print("ERROR: no voices match those filters.")
        return 1

    os.makedirs(args.out_dir, exist_ok=True)
    print("Sample text (%d words):\n  %s\n" % (len(text.split()), text))
    results = []
    for i, name in enumerate(names, 1):
        path = os.path.join(args.out_dir, "%s.mp3" % name)
        try:
            duration = asyncio.run(edge_synthesize(text, name, args.rate, path))[0]
        except Exception as e:
            print("%2d. %-30s FAILED (%s)" % (i, name, e))
            continue
        v = info[name]
        results.append({"voice": name, "locale": v["Locale"], "gender": v["Gender"],
                        "file": path, "seconds": duration})
        print("%2d. %-30s %-7s %-6s %5.1fs" % (i, name, v["Gender"], v["Locale"], duration))

    with open(os.path.join(args.out_dir, "samples.json"), "w", encoding="utf-8") as f:
        json.dump({"text": text, "samples": results}, f, indent=2)
    print("\nWrote %d sample(s) to %s" % (len(results), args.out_dir))
    return 0 if results else 1


if __name__ == "__main__":
    sys.exit(main())
