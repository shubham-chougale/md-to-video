# md-to-video: how it works end to end

The plugin is one skill, `md-to-video`, plus Python scripts. It starts from a markdown file, a researched topic or a code repository (step 0); the last two generate the markdown, then everything is the same pipeline. Claude follows `SKILL.md`, and the scripts do the mechanical work. Everything runs locally and for free: Pillow draws the slides, edge-tts or pyttsx3 makes the voice, and ffmpeg builds the video.

## Trigger

You say something like "turn my notes into a video" or "markdown to video". Claude loads `skills/md-to-video/SKILL.md` and follows it step by step. It pauses for your decision at each point marked **[Ask]**, using the `AskUserQuestion` tool.

## Pipeline

```
STEP 0  Route [Ask]: what are you starting from?
  │ markdown file ──────────────────────────────────────────────┐ (steps 1-3 below)
  │ topic ──► research ─► sources.md + <slug>_video.md ─────────┤
  │ repo (KT) ─► scan_repo ─► claims.md + <slug>_video.md ──────┼─► check_sources / verify_claims
  │ repo (explore) ─► locate, trace ─► claims.md + md + code ───┘   + review_markdown
  │                                                                  │
  │                                 DRAFT APPROVAL (generated modes) ─┴─► continue at step 4
  ▼
INPUT.md
  │
  ├─ 1. Intake ─────── check_env.py (Python packages, ffmpeg). It never installs; Claude asks before creating .venv.
  ├─ 2. Review ─────── review_markdown.py + Claude's judgment on 6 criteria (review-checklist.md)
  ├─ 3. Clean ──────── [Ask] write INPUT_video.md (script-style.md rules). Your original is never touched.
  ├─ 4. Choices ────── [Ask] scope (all or trimmed) · aspect (16:9 or 9:16) · subtitles (srt, embedded or burned)
  │
  ├─ 5. SCRIPT CHECKPOINT
  │     project.py init           → output/<name>/ folder
  │     split_slides.py           → work/slides.json (title, topic and narration for each slide)
  │     Claude writes points.json → apply_points.py merges the 2-4 on-screen bullets per slide
  │     build_deck.js --plan-only → deck plan: the layout each slide will get (draws nothing)
  │     [Ask] Approve this script? Nothing is rendered before you say yes.
  │
  ├─ 6. VOICE CHECKPOINT
  │     [Ask] accent / gender / pace / engine
  │     voice_samples.py          → short samples read from your own slide 1
  │     [Ask] pick a voice
  │     slide-1 preview: build_slides --preview → make_audio --preview → assemble_video --preview
  │     [Ask] Happy with the preview? If not, change the voice or the text and repeat.
  │
  ├─ 7. FULL BUILD (only after you confirm)
  │     build_slides.py   → work/slides/*.png (theme.json, neutral dark style). Renderer, chosen automatically:
  │                           deck: build_deck.js (PptxGenJS) → work/deck.pptx → render_deck.py (LibreOffice + PyMuPDF) → PNGs
  │                           else: Pillow (fallback; same pipeline afterwards)
  │     make_audio.py     → work/audio/*.mp3 + audio_manifest.json (sentence and word timings)
  │     assemble_video.py → one clip per slide (image + audio + fades), joined into final/vN/name.mp4, plus timeline.json
  │     make_subtitles.py → name.srt (from the two timing files), optionally name_subs.mp4
  │
  └─ 8. Deliver
        report path, duration and size (and what was and wasn't verified)
        project.py index → output/README.md
        [Ask] anything to fix? · prune old versions? · delete work/?
```

## Project folder

```
output/<name>/
  final/vN/   mp4, srt, pptx (deck renderer only), meta.json   (each assemble writes a new version and deletes nothing)
  history/    slides.json and theme snapshots for each version
  work/       slides.json (single source of truth), points.json, deck.pptx, slides/, audio/, timeline.json, previews
```

## Design choices

- **Two approval gates before any render.** One covers the narration and on-screen text. The other covers the voice and a slide-1 preview video. Only you can waive a gate, and only the one you name.
- **Incremental builds.** `build_slides.py` and `make_audio.py` store a hash per slide, so a re-run redoes only the slides that changed. A failed run resumes by re-running it.
- **Subtitles are synced to the real video.** They combine sentence timings from the audio with the actual clip start times in `timeline.json`.
- **Revisions** (`references/revising.md`). Edit `slides.json`, re-run the same four build commands, and get a new `final/vN/`. If you add, remove or reorder slides, run `project.py renumber` first.
- **Privacy.** edge-tts sends slide text to Microsoft's speech service, and Claude says so once before generating audio. `pyttsx3` is the offline alternative.
- **Editable deck (optional).** With Node, `pptxgenjs`, LibreOffice and `pymupdf` installed, slides are built as a real `.pptx` with content-driven layouts and the narration as speaker notes, then rasterised for the video; the deck is delivered next to the MP4. Without them the Pillow slides are used. Layouts and rules: `skills/md-to-video/references/deck-design.md`.
- **Not supported.** Animation and motion graphics: the video is static slides with narration and fades.

## Repository structure

```
.claude-plugin/     plugin.json, marketplace.json, icon.png (packages it as an installable plugin)
docs/               flow.md (this file), workflow.md
skills/md-to-video/
  SKILL.md          the workflow Claude follows
  requirements.txt  edge-tts, pillow, pyttsx3
  assets/           theme.json (default), theme_classic.json
  references/       review-checklist.md, script-style.md, revising.md, deck-design.md
    modes/          research.md, repo-kt.md, repo-explore.md, repo-common.md
  scripts/          check_env, review_markdown, project, split_slides, apply_points,
                    voice_samples, build_slides, build_deck.js, render_deck, make_audio,
                    assemble_video, make_subtitles, ffmpeg_util,
                    check_sources, scan_repo, verify_claims, extract_snippet, repo_util
  package.json, requirements-deck.txt   optional deck-renderer dependencies
tests/              test_pipeline.py, test_revisions.py, test_brand_theme.py, test_deck.py,
                    test_research.py, test_repo.py, fixtures/ (incl. research/, sample_repo/)
README.md, LICENSE, .gitignore
```
