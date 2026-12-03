# Mode: repo -> explore (walk me through specific code)

Goal: a short video explaining one function, class, module, flow ("how does login work?") or free question. Output: `<slug>_video.md` and `<slug>_claims.md`, then **draft approval** (SKILL.md, Step 0).

Script rules are in `../script-style.md` (including "Generated scripts"). Shared safety rules, the claims format and the scripts are in `repo-common.md`; read it first.

Default length **1-3 min** (max 5).

## Process
1. Get the repo (`repo-common.md`).
2. **Locate** the target with Glob, Grep and Read. If several things match, **[Ask]** which one, listing `file:line` options.
3. **Trace** one or two hops (callers and callees) so the story is complete, no more.
4. **Record** claims in `<slug>_claims.md` with `file:line` ranges.
5. **Write** `<slug>_video.md`: intro (what it is and where it lives), how it is reached (the entry point), 2-5 step slides in execution order, gotchas confirmed in the code, recap.
6. Run `verify_claims.py` and `review_markdown.py`, fix findings, then go to **draft approval**.

## Narration versus on-screen code
Narration describes the code in words (script-style rule 3: no code blocks). The actual lines appear **on screen** through the slide's `code` field: max one snippet per slide, max 12 lines, max 90 characters per line.

Get each snippet from `extract_snippet.py`, never by typing it. At script approval (step 5), put it in `points.json` for that slide:
```json
{"4": {"points": ["Picks the next free number", "Ignores empty folders"],
       "code": {"file": "src/x.py", "lines": "10-22", "lang": "python", "text": "<exact lines from extract_snippet.py>"}}}
```
`apply_points.py` validates it (file, lines and text present; at most 12 lines of at most 90 characters). Slides with `code` get the `code` layout in the deck.
