#!/usr/bin/env python3
"""Verify a repo claims file against the repo.

Claims file format (see references/modes/repo-common.md):
    - [C3] claim text | ref: src/app.py:10-25
    - [C4] another claim | ref: README.md:12, package.json:5-9
    ## To verify
    - anything unconfirmed

For every `ref: path:start-end` the file must exist inside the repo (and not be a
secret file), and the line range must be valid. A fenced block that starts with
```snippet C3 is a snippet marker: its body must equal the lines of C3's first ref.

If a script is given (or `<slug>_video.md` sits next to `<slug>_claims.md`), it also
fails when a slide mentions a file name that appears in no claim.

Usage:
    python verify_claims.py SLUG_claims.md --repo REPO [--script SLUG_video.md]
Exit code: 1 on any error.
"""
import argparse
import os
import re
import sys

# Make sibling modules importable even under `python -I` (isolated mode).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import repo_util  # noqa: E402

CLAIM = re.compile(r"^[-*]\s*\[(C\d+)\]\s*(.*?)\s*\|\s*ref:\s*(.+?)\s*$")
FILE_EXT = ("py|js|mjs|cjs|ts|tsx|jsx|json|toml|ya?ml|md|java|kt|go|rs|rb|php|cs|sh|ps1|html|"
            "css|sql|txt|cfg|ini|gradle|xml|csproj|dockerfile")
FILE_NAME = re.compile(r"(?<![\w/.-])([\w.-]+(?:/[\w.-]+)*\.(?:%s))\b" % FILE_EXT, re.I)
# Product names that look like file names ("Node.js") and are not files.
NOT_FILES = {"node.js", "next.js", "vue.js", "nuxt.js", "react.js", "express.js", "three.js",
             "d3.js", "nest.js", "ember.js", "angular.js", "backbone.js", "socket.io", "chart.js",
             "p5.js", "deno.js", "bun.js"}


def parse_claims(text):
    """-> (claims: {id: {text, refs, line}}, bad_lines: [(lineno, line)], snippets: {id: text})."""
    claims, bad, snippets = {}, [], {}
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        sm = re.match(r"^```snippet\s+(C\d+)\s*$", line.strip())
        if sm:
            body = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                body.append(lines[i])
                i += 1
            snippets[sm.group(1)] = "\n".join(body)
        elif re.match(r"^[-*]\s*\[C\d+\]", line):
            m = CLAIM.match(line)
            if m:
                refs = [r.strip() for r in re.split(r"[;,]\s*(?=[^\s;,]+:\d)", m.group(3)) if r.strip()]
                claims[m.group(1)] = {"text": m.group(2), "refs": refs, "line": i + 1}
            else:
                bad.append((i + 1, line.strip()))
        i += 1
    return claims, bad, snippets


def check_ref(repo, ref):
    """Return (error or None, path, start, end)."""
    try:
        rel, start, end = repo_util.parse_ref(ref)
    except ValueError as e:
        return str(e), None, 0, 0
    if repo_util.is_secret_name(os.path.basename(rel)):
        return "%s is a secret-looking file and must not be used as evidence" % rel, rel, start, end
    try:
        full = repo_util.resolve_inside(repo, rel)
    except ValueError as e:
        return str(e), rel, start, end
    if not os.path.isfile(full):
        return "file not found in the repo: %s" % rel, rel, start, end
    text = repo_util.read_text(full)
    if text is None:
        return "%s is binary or over %d KB" % (rel, repo_util.MAX_BYTES // 1024), rel, start, end
    n = len(text.splitlines())
    if end > n:
        return "line range %d-%d is outside %s (%d lines)" % (start, end, rel, n), rel, start, end
    return None, rel, start, end


def file_names_in(markdown):
    names, in_code = [], False
    for line in markdown.splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        for m in FILE_NAME.finditer(line):
            if m.group(1).lower() not in NOT_FILES:
                names.append(m.group(1))
    return names


def verify(claims_text, repo, script_text=None):
    errors = []
    claims, bad, snippets = parse_claims(claims_text)
    for lineno, line in bad:
        errors.append("line %d: not a valid claim (need '- [Cn] text | ref: path:start-end'): %s"
                      % (lineno, line[:60]))
    if not claims:
        errors.append("No claims found.")
    for cid, c in claims.items():
        if not c["refs"]:
            errors.append("%s has no ref." % cid)
        for ref in c["refs"]:
            err = check_ref(repo, ref)[0]
            if err:
                errors.append("%s: %s" % (cid, err))
    for cid, body in snippets.items():
        c = claims.get(cid)
        if not c or not c["refs"]:
            errors.append("snippet %s has no matching claim with a ref." % cid)
            continue
        err, rel, start, end = check_ref(repo, c["refs"][0])
        if err:
            continue                                  # already reported above
        text = repo_util.read_text(repo_util.resolve_inside(repo, rel)) or ""
        actual = "\n".join(l.rstrip() for l in text.splitlines()[start - 1:end])
        given = "\n".join(l.rstrip() for l in body.splitlines())
        if actual != given:
            errors.append("%s: the snippet does not equal %s lines %d-%d." % (cid, rel, start, end))
    if script_text is not None:
        evidence = " ".join(c["text"] + " " + " ".join(c["refs"]) for c in claims.values()).lower()
        seen = set()
        for name in file_names_in(script_text):
            base = os.path.basename(name).lower()
            if base in seen:
                continue
            seen.add(base)
            if base not in evidence:
                errors.append("The script mentions the file %s, which appears in no claim." % name)
    return errors, len(claims)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("claims")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--script", help="the _video.md to cross-check (default: sibling of the claims file)")
    args = parser.parse_args()
    with open(args.claims, encoding="utf-8") as f:
        claims_text = f.read()
    script = args.script
    if not script and args.claims.endswith("_claims.md"):
        guess = args.claims[:-len("_claims.md")] + "_video.md"
        script = guess if os.path.isfile(guess) else None
    script_text = None
    if script:
        with open(script, encoding="utf-8") as f:
            script_text = f.read()
    errors, n = verify(claims_text, args.repo, script_text)
    if errors:
        print("ERRORS (%d)" % len(errors))
        for e in errors:
            print("  - " + e)
    print("Claims: %d | script checked: %s" % (n, "yes" if script_text is not None else "no"))
    print("Result: %s" % ("FAIL" if errors else "OK"))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
