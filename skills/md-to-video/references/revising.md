# Revising a finished video
`<proj>/work/slides.json` is the single source of truth; images, audio and video are generated from it. To change something, edit it there, then re-run the same four build commands from step 7 of `SKILL.md` (batch all fixes first: assembly is the slow step). Unchanged slides are skipped automatically. If you assemble with audio or images older than `slides.json`, `assemble_video.py` warns which slides are stale; re-run the build commands and assemble again, because `history/vN/` records the edited script, not what the video says.

| Change | Redone | Not redone |
|---|---|---|
| Narration text of a slide | that slide's audio, subtitles, video | other slides' audio |
| On-screen `points`, title or topic | that slide's image, video. With the deck renderer, also any neighbouring slide whose layout shifts because of it (layouts never repeat back to back); the build says how many images were drawn | all audio |
| Theme (`--theme`) or aspect | every image, video | all audio |
| Slide renderer (deck vs Pillow, i.e. installing the deck tools after a first build) | every image, video (and a new `final/vN/<name>.pptx`) | all audio |
| Voice or `--rate` for everything | all audio, video | images |
| Voice for one slide: add `"voice": "en-GB-SoniaNeural"` to that slide in `slides.json` | that slide's audio, video | everything else |
| Add, remove or reorder slides (move the blocks in `slides.json`, then run `python <skill>/scripts/project.py renumber <proj>`) | new slides' audio (moved slides reuse their audio), every image after the change (the "3 / 22" counter changes), video | existing audio |

After adding, removing or reordering slides, always run `project.py renumber <proj>` first: files and video order follow `slide_num`, and `build_slides.py` / `make_audio.py` refuse to run while the numbers are not 1..N in file order. Audio generation needs internet (edge-tts) and a changed voice service may not sound identical to older audio, so keep the earlier `final/vN/` until the new one is checked. Do not use `--slides` after adding, removing or reordering slides: it leaves the other slides' audio as is, and the script warns about any that are out of date. If `work/` was deleted, copy `history/vN/slides.json` (and `theme.json`, pass it as `--theme`) back into a new `work/` and rebuild.
