# Mode: topic research -> video

Goal: turn a topic into a sourced `<slug>_video.md` (the script) and `<slug>_sources.md` (the evidence), then hand over to the normal pipeline at step 4 after **draft approval** (see SKILL.md, Step 0).

Script rules are in `../script-style.md` (including "Generated scripts"). Do not copy them here. Scripts are in `<skill>/scripts/`.

## Input
A topic or question. Optional: audience (default "general, non-expert"), length (default **3-5 min**, about 450-750 words), depth, regions or dates that matter. If the topic is vague, **[Ask]** to narrow it.

## Process
1. **Confirm the brief** in one short message: topic, audience, length. Say once that search queries go to an online search service.
2. **Plan** 3-6 sub-questions the video must answer.
3. **Search and read.** For each sub-question run several searches, **open and read** the pages (not only snippets), and prefer primary sources (official docs, standards, papers, the organisation's own site) over blogs. Use at least **two independent sources for every key claim**. A single-source claim is marked `single-source` and used only if clearly low-risk.
4. **Compare.** Where sources disagree, either state the disagreement in plain words with attribution, or leave the point out and list it under "To verify". Never pick a side silently.
5. **Record** in `<slug>_sources.md`:
   - `## Sources`: `- [S1] Title | publisher | URL | published date | accessed date | primary/secondary`
   - `## Claims`: `- [C1] claim text | src: S1,S3`
   - `## To verify`: unconfirmed or conflicting items.
6. **Write** `<slug>_video.md` using only claims in the table. No invented facts, quotes, numbers or dates. Numbers and quotes are attributed in the sentence ("according to the World Bank") or left out. Time-sensitive facts say "as of <month year>". Structure: title, intro, one topic per `##`, bridges, outro with one takeaway.
7. **Sources are not read aloud** unless the user asks. The list is shown at approval and kept in `work/`.
8. Run both checks, fix findings, then go to **draft approval**:
   ```
   python <skill>/scripts/check_sources.py <slug>_video.md <slug>_sources.md
   python <skill>/scripts/review_markdown.py <slug>_video.md
   ```

## What `check_sources.py` checks
Exit 1 on any ERROR.
- ERROR: a `[Sn]` used in Claims is not defined; a source has no URL or no accessed date.
- ERROR: a number or a quoted phrase in the script that appears in no claim text.
- WARNING: a claim with a single source; a source older than 3 years on a time-sensitive claim; the same publisher supplies every source.

## Never overwrite
If `<slug>_video.md` or `<slug>_sources.md` exists, write `_2`, `_3`, and so on.
