# Video-readiness review

Review a markdown file for use as the basis of a narrated video. First run `scripts/review_markdown.py` for mechanical findings, then judge the criteria below.

## Criteria
1. **Content completeness:** is everything the video needs present (context, key points, examples, a conclusion)? Is anything referenced but never explained?
2. **Structural suitability:** is the content divided into sections that work as scenes, with one idea each and sensible length (about 60-160 words of narration)?
3. **Clarity and conciseness:** is the language clear, spoken-style and free of jargon that is never defined? Are sentences short enough to follow by ear?
4. **Flow and cohesion:** does each section lead to the next? Are there bridges between major topics, an intro and a closing?
5. **Tool compatibility:** does the file avoid things that break narration: tables, code blocks, source footers, production labels, "gaps" sections, mixed spelling? Are headings in the expected layout (`#` title, `##` slides)?
6. **Accuracy:** are claims, statistics, dates and quotes plausible, internally consistent and attributed? **Do not assert external facts you cannot verify**; list them as "needs checking" and say what to check against.

## What the script can and cannot check
- Can: structure, labels, tables, length, bullet density, spelling mix, vague attributions.
- Cannot: truth of facts, quality of explanation, whether the story flows. Those are your judgment, and say so.

## Output format
Use exactly this structure:

**1. Overall Assessment**
One or two sentences: "Ready", "Ready with minor tweaks", "Needs moderate revision" or "Needs significant revision", and why.

**2. Detailed Feedback**
- **Strengths:** what works.
- **Areas for Improvement:** specific sections or lines, with the reason.

**3. Specific Recommendations**
A numbered list of actionable changes, most important first. Reference line numbers or slide titles.

**4. Readiness Status**
Whether it is ready now, or the remaining steps before video generation. List the facts the user must verify.

## Asking questions
If a decision is the user's to make (cut or keep a section, which of two conflicting figures is right, target length), ask. Do not guess.
