#!/usr/bin/env python3
"""Check a researched script against its sources file.

Sources file format (see references/modes/research.md):
    ## Sources
    - [S1] Title | publisher | URL | published date | accessed date | primary/secondary
    ## Claims
    - [C1] claim text | src: S1,S3
    ## To verify
    - anything unconfirmed or conflicting

ERRORS (exit 1):
  - a [Sn] used in Claims is not defined in Sources
  - a source has no URL or no accessed date
  - a number (digits or a spelled percentage) or a quoted phrase in the script
    that appears in no claim text
WARNINGS: a claim with a single source; a source older than 3 years on a
time-sensitive claim; the same publisher supplies every source.

Usage:
    python check_sources.py SCRIPT_video.md SOURCES.md
"""
import argparse
import re
import sys

OLD_YEARS = 3
UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
         "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
         "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
         "nineteen": 19}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
        "eighty": 80, "ninety": 90}
NUMBER_WORD = "|".join(list(UNITS) + list(TENS) + ["hundred"])
SPELLED_PERCENT = re.compile(
    r"\b((?:(?:%s)(?:[\s-]+|\b))+)\s*percent\b" % NUMBER_WORD, re.I)
DIGITS = re.compile(r"\d[\d,]*(?:\.\d+)?")
QUOTE = re.compile(r"\"([^\"]{3,})\"|“([^”]{3,})”")
TIME_SENSITIVE = re.compile(r"\bas of\b|\bcurrent(ly)?\b|\blatest\b|\bnow\b|\bthis year\b|%|\bpercent\b", re.I)
YEAR = re.compile(r"\b(19|20)\d\d\b")


def words_to_number(words):
    """'forty five' / 'forty-five' / 'one hundred' -> 45 / 100, or None."""
    total, seen = 0, False
    for w in re.split(r"[\s-]+", words.strip().lower()):
        if not w:
            continue
        seen = True
        if w in UNITS:
            total += UNITS[w]
        elif w in TENS:
            total += TENS[w]
        elif w == "hundred":
            total = max(total, 1) * 100
        else:
            return None
    return total if seen else None


def norm_number(s):
    s = s.replace(",", "").rstrip(".")
    try:
        f = float(s)
    except ValueError:
        return s
    return str(int(f)) if f == int(f) else str(f)


def numbers_in(text):
    """Set of normalised numbers: digit tokens plus spelled percentages ('forty percent' -> 40)."""
    found = {norm_number(m.group(0)) for m in DIGITS.finditer(text)}
    for m in SPELLED_PERCENT.finditer(text):
        n = words_to_number(m.group(1))
        if n is not None:
            found.add(str(n))
    return found


def parse_sections(text):
    sections, current = {}, None
    for line in text.splitlines():
        m = re.match(r"^##\s+(.*?)\s*$", line)
        if m:
            current = m.group(1).strip().lower()
            sections[current] = []
        elif current is not None and line.strip():
            sections[current].append(line.strip())
    return sections


def parse_sources(lines, errors):
    sources = {}
    for line in lines:
        m = re.match(r"^[-*]\s*\[(S\d+)\]\s*(.*)$", line)
        if not m:
            continue
        sid = m.group(1)
        fields = [f.strip() for f in m.group(2).split("|")]
        fields += [""] * (6 - len(fields))
        title, publisher, url, published, accessed, kind = fields[:6]
        if not re.match(r"^https?://\S+$", url):
            errors.append("%s has no URL." % sid)
        if not accessed:
            errors.append("%s has no accessed date." % sid)
        sources[sid] = {"title": title, "publisher": publisher, "url": url,
                        "published": published, "accessed": accessed, "kind": kind}
    return sources


def parse_claims(lines):
    claims = {}
    for line in lines:
        m = re.match(r"^[-*]\s*\[(C\d+)\]\s*(.*?)\s*\|\s*src:\s*([\w,\s]*)$", line)
        if m:
            ids = [s.strip() for s in m.group(3).split(",") if s.strip()]
            claims[m.group(1)] = {"text": m.group(2), "src": ids}
        else:
            m2 = re.match(r"^[-*]\s*\[(C\d+)\]\s*(.*)$", line)
            if m2:
                claims[m2.group(1)] = {"text": m2.group(2), "src": []}
    return claims


def script_text(markdown):
    """The narrated text: slide headings and body, minus code fences and tables."""
    out, in_code = [], False
    for line in markdown.splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code or line.strip().startswith("|"):
            continue
        out.append(line)
    return "\n".join(out)


def check(script_md, sources_md):
    errors, warnings = [], []
    sections = parse_sections(sources_md)
    sources = parse_sources(sections.get("sources", []), errors)
    claims = parse_claims(sections.get("claims", []))
    to_verify = [l for l in sections.get("to verify", []) if re.match(r"^[-*]\s+\S", l)]

    if not sources:
        errors.append("No sources found under '## Sources'.")
    if not claims:
        errors.append("No claims found under '## Claims'.")

    year_now = max([int(y.group(0)) for s in sources.values()
                    for y in [YEAR.search(s["accessed"])] if y] or [0])
    single = 0
    for cid, c in claims.items():
        for sid in c["src"]:
            if sid not in sources:
                errors.append("%s uses %s, which is not defined under Sources." % (cid, sid))
        if not c["src"]:
            errors.append("%s lists no sources." % cid)
        known = [s for s in c["src"] if s in sources]
        if len(set(c["src"])) == 1:
            single += 1
            warnings.append("%s has a single source (%s)." % (cid, c["src"][0]))
        if TIME_SENSITIVE.search(c["text"]) and year_now:
            for sid in known:
                y = YEAR.search(sources[sid]["published"])
                if y and year_now - int(y.group(0)) > OLD_YEARS:
                    warnings.append("%s is time-sensitive but %s was published %s." % (
                        cid, sid, y.group(0)))
    publishers = {s["publisher"].lower() for s in sources.values() if s["publisher"]}
    if len(sources) >= 2 and len(publishers) == 1:
        warnings.append("One publisher supplies every source (%s)." % next(iter(publishers)))

    claim_text = "\n".join(c["text"] for c in claims.values())
    claim_numbers = numbers_in(claim_text)
    claim_lower = re.sub(r"\s+", " ", claim_text.lower())
    body = script_text(script_md)
    for num in sorted(numbers_in(body)):
        if num not in claim_numbers:
            errors.append("The script uses the number %s, which appears in no claim." % num)
    for m in QUOTE.finditer(body):
        phrase = re.sub(r"\s+", " ", (m.group(1) or m.group(2)).strip().lower())
        phrase = phrase.rstrip(".,;:!?")
        if phrase not in claim_lower:
            errors.append("The script quotes \"%s\", which appears in no claim." % phrase[:60])

    summary = {"sources": len(sources), "claims": len(claims), "single_source": single,
               "to_verify": len(to_verify)}
    return errors, warnings, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("script")
    parser.add_argument("sources")
    args = parser.parse_args()
    with open(args.script, encoding="utf-8") as f:
        script_md = f.read()
    with open(args.sources, encoding="utf-8") as f:
        sources_md = f.read()
    errors, warnings, s = check(script_md, sources_md)
    for label, items in (("ERRORS", errors), ("WARNINGS", warnings)):
        if items:
            print("%s (%d)" % (label, len(items)))
            for it in items:
                print("  - " + it)
    print("Sources: %d | claims: %d | single-source: %d | to verify: %d"
          % (s["sources"], s["claims"], s["single_source"], s["to_verify"]))
    print("Result: %s" % ("FAIL" if errors else "OK"))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
