# Mode: repo -> KT handover video

Goal: a handover video that tells a new team member what the project is, what it does, how it is built, how to run it and what has been built. Output: `<slug>_video.md` and `<slug>_claims.md`, then **draft approval** (SKILL.md, Step 0).

Script rules are in `../script-style.md` (including "Generated scripts"). Do not copy them here. Shared safety rules and the claims format are in `repo-common.md`; read it first.

Audience default: **a new team member taking over the project**. Length default **4-6 min** (max 8), about 600-900 words.

## Process
1. Get the repo (`repo-common.md`: local path or Git URL).
2. `python <skill>/scripts/scan_repo.py REPO --out repo_facts.json`, then read `repo_facts.json`, the README, and the files the facts point to.
3. Pick what matters. Choose features by evidence: named in the README, has code, and has tests or config. Max 5 features, one slide each. Skip minor details (small utilities, config trivia).
4. Record every claim in `<slug>_claims.md`, one claim and one reference per line.
5. Write `<slug>_video.md` using only recorded claims.
6. Run `verify_claims.py` and `review_markdown.py`, fix findings, then go to **draft approval**.

## Fixed structure
Each heading is one slide (features may use several):

```
# <Project> Handover
## Introduction                 what the project is, who uses it, why it exists
## What it does                 the problem it solves, in plain words
## Key features                 max 5 features, one slide each
## How it is built              main parts and how they connect (names real folders and modules)
## Tech stack                   languages, frameworks, data stores, tooling, from the manifests
## How to run it                install, configure, start, test; only commands quoted from the repo
## What has been built          current state: what works, what is partial; from code, tests, commits
## Where to look next           files to read first, and confirmed TODOs found in the code
## Conclusion                   short recap and one takeaway
```

## Rules
- If the README and the code disagree, trust the code and list the mismatch under "To verify".
- Do not guess intent. "Unclear from the files" goes to "To verify", not into the narration.
- No command in "How to run it" is invented: each is quoted from a file and has a `ref:`.
- Narration describes code in words; no code blocks (script-style rule 3).
