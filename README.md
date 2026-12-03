# 🎬 md-to-video

> **A Claude Code plugin that turns a markdown file, a researched topic, or a code repository into a narrated MP4 with subtitles, using only free, local tools. No paid services, no accounts.**

[![Claude Code](https://img.shields.io/badge/Claude%20Code-Plugin-blue?style=flat-square)](https://claude.com/claude-code)
[![Python](https://img.shields.io/badge/Python-3.10%2B-blue?style=flat-square)](https://www.python.org/)
[![ffmpeg](https://img.shields.io/badge/Video-ffmpeg-green?style=flat-square)](https://ffmpeg.org/)
[![Tests](https://img.shields.io/badge/Tests-130-brightgreen?style=flat-square)](tests)
[![License](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)](LICENSE)
[![Version](https://img.shields.io/badge/Version-2.0.0-orange?style=flat-square)](https://github.com/shubham-chougale/md-to-video)

```
notes.md  ->  review  ->  clean copy  ->  script approval  ->  voice choice + preview  ->  slides + audio + video + subtitles
```

## What It Does

You ask Claude for a video. You approve the script and the voice. You get an MP4 with subtitles, plus an editable `.pptx` deck when the optional deck renderer is installed. Every step runs on your machine.

- **Slides**: 16:9 or 9:16, a neutral dark style by default (`theme_classic.json` is a plain white look), one slide per `##` heading.
- **Voiceover**: one clip per slide, in a voice you choose after hearing samples built from your own text. A slide can have its own voice.
- **Subtitles**: an `.srt`, optionally embedded as a track or burned into the picture.
- **Approval checkpoints**: nothing renders until you approve the narration, and full audio is made only after you confirm a voice.
- **Incremental rebuilds**: only edited slides are regenerated; every build is a new `final/vN/`.

## Install

From inside Claude Code (2.1.275 or later):

```
/plugin install md-to-video --marketplace shubham-chougale/md-to-video
```

Or from a local clone:

```bash
git clone https://github.com/shubham-chougale/md-to-video.git
claude --plugin-dir md-to-video
```

Then ask Claude to make a video. The skill runs `check_env.py`, reports anything missing, and asks before installing anything. It creates a virtual environment instead of touching your system Python. To do that step yourself:

```bash
python -m venv .venv
.venv\Scripts\python -m pip install -r skills\md-to-video\requirements.txt     # Windows
.venv/bin/python -m pip install -r skills/md-to-video/requirements.txt         # macOS / Linux
```

### Requirements

| Need | Why | Install |
|---|---|---|
| Python 3.10+ | runs the scripts | [python.org](https://www.python.org/) |
| ffmpeg (with ffprobe) | builds the MP4 | Windows: `winget install Gyan.FFmpeg` · macOS: `brew install ffmpeg` · Linux: `sudo apt install ffmpeg` |
| `pillow`, `edge-tts` | slides and natural voices (needs internet) | in `requirements.txt` |
| `pyttsx3` *(optional)* | offline voice (Linux also needs `sudo apt install espeak-ng`) | in `requirements.txt` |
| Node.js 18+, `pptxgenjs`, LibreOffice, `pymupdf` *(optional, all four)* | editable-deck renderer: slides built as a real `.pptx`. Without them the Pillow slides are used. | `npm install` in `skills/md-to-video` · `pip install -r skills/md-to-video/requirements-deck.txt` · LibreOffice: `winget install TheDocumentFoundation.LibreOffice` / `brew install --cask libreoffice` / `sudo apt install libreoffice-impress` |

## Usage

```
> Make a video from notes.md.
```

Step 0 asks what you are starting from, or picks the mode from your request. Every mode only changes where the markdown comes from; the pipeline after that is the same.

| You say | Mode | Claude produces first |
|---|---|---|
| "Make a video from `notes.md`" | Markdown file | review, optional clean copy |
| "Research how heat pumps work and make a 4-minute video" | Topic research | `<slug>_video.md` + `<slug>_sources.md` |
| "Make a KT handover video for this repo" (or a Git URL) | Repo, KT handover | `<slug>_video.md` + `<slug>_claims.md` |
| "Walk me through how login works in this repo" | Repo, explore | a 1-3 minute script with the real code lines on screen |

Generated modes stop at a **draft approval** (script, sources or claims, a "To verify" list, estimated length) before any slide, audio or video exists.

**Markdown format.** One slide per `##` heading, with the narration as flowing prose underneath. If `###` headings are nested under `##`, the `###` headings become the slides. Tables and code blocks are skipped, so describe them in prose. Details: `skills/md-to-video/references/script-style.md`.

**Changing a video later.** Edit `output/<name>/work/slides.json` and rebuild. Only what changed is redone (table in [`docs/workflow.md`](docs/workflow.md)). After adding, removing or reordering slides, run `project.py renumber`. With more than 3 versions you get a warning and the command `project.py prune <project> --keep 3`; nothing is deleted automatically.

**Output layout.** Each video gets `output/<name>/` next to the source file (git-ignored):

```
output/<name>/
  final/vN/    <name>.mp4, <name>.srt, <name>_subs.mp4, <name>.pptx (deck renderer only)
  history/vN/  slides.json + theme snapshot per version (never pruned)
  work/        slides.json, slides/, audio/, timeline.json, previews   (safe to delete)
```

## Privacy and Safety

- The default voice engine, `edge-tts`, sends slide text to Microsoft's online speech service. For sensitive content use the offline engine (`--engine pyttsx3`, more robotic voices). Claude says this once before generating audio.
- Topic research sends search queries to an online search service. Repo contents are never sent to web search.
- Repos are read, never changed, and none of their code is run. Secret files (`.env`, keys) are never opened; code on slides is copied by `extract_snippet.py` (max 12 lines, secret-looking values masked).
- Every fact in a generated script is tied to a source id (`[S1]`) or a `path:line` reference. Unconfirmed items go to "To verify". Statistics, quotes and dates in your own markdown are not verified; check them before publishing.

## Tests

```bash
.venv\Scripts\python -m unittest discover -s tests -v     # Windows
.venv/bin/python -m unittest discover -s tests -v         # macOS / Linux
```

130 tests, standard library only, no network. Tests that need ffmpeg, Pillow, or the deck tools (Node + `pptxgenjs`, LibreOffice + PyMuPDF) are skipped when those are missing. Voice generation needs the network, so automated tests use a fake speech engine; the real `edge-tts` flow is exercised by manual end-to-end runs.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `ffmpeg not found` right after installing | Open a new terminal. The scripts also search the winget install folder. |
| `No module named ...` | You ran a Python without the packages. Use the virtual environment's Python. |
| Slide text overflows | Shorten the on-screen points (about 4, each under ~110 characters). |
| No sound or no subtitles | Try another player (VLC) and use the embedded-subtitle copy; not every player shows a separate `.srt`. |
| Long builds | Assembling is the slow step (default encoder preset `veryfast`, `--preset` to change). Burning subtitles re-encodes the whole video. |
| Animated slides wanted | Not supported: the video is static slides with narration and fades. |

## Project Structure

```
.claude-plugin/       plugin.json, marketplace.json, icon.png
skills/md-to-video/
  SKILL.md            the workflow Claude follows
  scripts/            the pipeline scripts (each prints --help)
  references/         script style, review checklist, revising, deck design, modes/
  assets/             theme.json (default), theme_classic.json
  requirements*.txt, package.json
tests/                unit and pipeline tests, fixtures/
docs/                 workflow.md, flow.md
```

## Contributing

Open an issue or PR. Extension points: `scripts/` (pipeline steps), `assets/` (themes), `references/modes/` (new starting modes). Run the tests first.

## License

MIT, see [LICENSE](LICENSE).

The deck layouts are original work, inspired by the idea of content-driven layouts in the open-source [`deck-builder`](https://github.com/lowrentkicker/deck-builder) skill (CC BY-NC 4.0); none of its text or code is included.
