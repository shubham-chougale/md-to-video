#!/usr/bin/env python3
"""Scan a repo and write deterministic facts to repo_facts.json.

Read-only and offline. It never runs the repo's code, never opens secret files
(.env, keys, credentials: their NAMES are listed), skips binary files, files over
200 KB, symlinks and folders like .git, node_modules, .venv, dist and build.
It makes no guesses about what folders are "for"; the model does that.

Facts: tree (depth 3, file counts), readme (first 200 lines + headings), languages
(by extension), manifests (parsed dependencies), entry_points, config (names),
tests, run_commands (quoted from README / manifests / Makefile, each with a file
reference), git (summary, no emails), todos (TODO/FIXME in comments, max 30).

Usage:
    python scan_repo.py REPO [--out repo_facts.json]
"""
import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter

# Make sibling modules importable even under `python -I` (isolated mode).
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import repo_util  # noqa: E402

try:
    import tomllib
except ImportError:                     # Python 3.10
    tomllib = None

README_LINES = 200
MAX_TODOS = 30
MAX_COMMANDS = 40
TREE_DEPTH = 3

MANIFEST_NAMES = {"package.json", "pyproject.toml", "go.mod", "pom.xml", "build.gradle",
                  "build.gradle.kts", "Cargo.toml", "composer.json", "Gemfile"}
ENTRY_FILE = re.compile(r"^(main|app|index|server)\.\w+$|^(manage|__main__)\.py$", re.I)
COMMAND_START = re.compile(
    r"^\s*(?:[$>]\s*)?((?:pip3?|python3?|py|pytest|npm|npx|yarn|pnpm|node|bun|deno|docker(?:-compose)?|"
    r"make|cargo|go|mvn|\./mvnw|gradle|\./gradlew|dotnet|composer|php|bundle|rake|ruby|uv|poetry|"
    r"flask|uvicorn|gunicorn|django-admin)\b[^\n]*)$")
CODE_EXT = {".py", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".java", ".kt", ".go", ".rs",
            ".rb", ".php", ".cs", ".c", ".cpp", ".swift", ".sh", ".ps1"}
TEST_DIRS = {"tests", "test", "__tests__", "spec", "specs"}
TEST_FILE = re.compile(r"(^test_.*\.py$|_test\.(py|go)$|\.(test|spec)\.[jt]sx?$|Test\.java$|Tests?\.cs$)")
TODO = re.compile(r"(?:#|//|/\*|\*|--|<!--)\s*(TODO|FIXME)\b[:\s]*(.*)")


def line_of(text, needle):
    """1-based line number of the first line containing `needle` (1 if absent)."""
    for i, line in enumerate(text.splitlines(), 1):
        if needle in line:
            return i
    return 1


def build_tree(paths):
    root = {"name": ".", "files": 0, "children": {}}
    for p in paths:
        parts = p.split("/")
        node = root
        node["files"] += 1
        for depth, part in enumerate(parts[:-1], 1):
            node = node["children"].setdefault(part, {"name": part, "files": 0, "children": {}})
            node["files"] += 1

    def render(node, depth):
        out = {"name": node["name"], "files": node["files"]}
        if depth < TREE_DEPTH and node["children"]:
            out["dirs"] = [render(c, depth + 1) for _, c in sorted(node["children"].items())]
        return out
    return render(root, 0)


def parse_toml_light(text):
    """Tiny fallback for Python 3.10 (no tomllib): name, dependency strings, scripts."""
    data = {"name": None, "dependencies": [], "scripts": {}}
    m = re.search(r'(?m)^name\s*=\s*"([^"]+)"', text)
    data["name"] = m.group(1) if m else None
    m = re.search(r"(?ms)^dependencies\s*=\s*\[(.*?)\]", text)
    if m:
        data["dependencies"] += re.findall(r'"([^"]+)"', m.group(1))
    for sec in ("project.scripts", "tool.poetry.scripts"):
        m = re.search(r"(?ms)^\[%s\]\s*\n(.*?)(?=^\[|\Z)" % re.escape(sec), text)
        if m:
            data["scripts"].update(re.findall(r'(?m)^([\w.-]+)\s*=\s*"([^"]+)"', m.group(1)))
    m = re.search(r"(?ms)^\[(?:tool\.poetry\.|)dependencies\]\s*\n(.*?)(?=^\[|\Z)", text)
    if m:
        data["dependencies"] += [k for k in re.findall(r"(?m)^([\w.-]+)\s*=", m.group(1)) if k != "python"]
    return data


def parse_manifest(rel, text):
    """-> manifest dict, or None if unreadable."""
    base = os.path.basename(rel)
    info = {"file": rel, "type": base}
    try:
        if base == "package.json":
            d = json.loads(text)
            info.update(name=d.get("name"), version=d.get("version"), main=d.get("main"),
                        bin=d.get("bin"), scripts=d.get("scripts", {}),
                        dependencies=d.get("dependencies", {}),
                        dev_dependencies=d.get("devDependencies", {}))
        elif base == "composer.json":
            d = json.loads(text)
            info.update(name=d.get("name"), dependencies=d.get("require", {}),
                        dev_dependencies=d.get("require-dev", {}), scripts=d.get("scripts", {}))
        elif base in ("pyproject.toml", "Cargo.toml"):
            if tomllib:
                d = tomllib.loads(text)
                proj = d.get("project") or d.get("package") or d.get("tool", {}).get("poetry", {}) or {}
                deps = list(proj.get("dependencies", [])) if isinstance(proj.get("dependencies"), list) \
                    else list(proj.get("dependencies", {}) or {})
                deps += [k for k in (d.get("dependencies") or {})]
                deps += list(d.get("tool", {}).get("poetry", {}).get("dependencies", {}) or {})
                scripts = dict(d.get("project", {}).get("scripts", {}) or {})
                scripts.update(d.get("tool", {}).get("poetry", {}).get("scripts", {}) or {})
                info.update(name=proj.get("name"), version=proj.get("version"),
                            dependencies=sorted({x for x in deps if x != "python"}), scripts=scripts)
            else:
                d = parse_toml_light(text)
                info.update(name=d["name"], dependencies=d["dependencies"], scripts=d["scripts"])
        elif base == "go.mod":
            info.update(module=(re.search(r"(?m)^module\s+(\S+)", text) or [None, None])[1],
                        go=(re.search(r"(?m)^go\s+(\S+)", text) or [None, None])[1],
                        dependencies=re.findall(r"(?m)^\s*(?:require\s+)?([\w./-]+\.[\w./-]+)\s+v[\w.+-]+", text))
        elif base == "pom.xml":
            info.update(dependencies=sorted(set(re.findall(
                r"<dependency>.*?<artifactId>([^<]+)</artifactId>", text, re.S))))
        elif base.startswith("build.gradle"):
            info.update(dependencies=sorted(set(m[1] for m in re.findall(
                r"(implementation|api|compileOnly|runtimeOnly|testImplementation)\s*\(?\s*[\"']([^\"']+)[\"']",
                text))))
        elif base == "Gemfile":
            info.update(dependencies=re.findall(r"(?m)^\s*gem\s+[\"']([^\"']+)[\"']", text))
        elif base.endswith(".csproj"):
            info.update(dependencies=re.findall(r"<PackageReference\s+Include=\"([^\"]+)\"", text))
        elif re.match(r"requirements.*\.txt$", base):
            deps = []
            for line in text.splitlines():
                line = line.split("#", 1)[0].strip()
                if line and not line.startswith(("-", "http")):
                    deps.append(re.split(r"[<>=!~;\[ ]", line, maxsplit=1)[0])
            info.update(dependencies=deps)
        else:
            return None
    except (ValueError, KeyError, TypeError):
        info["error"] = "could not parse"
    return info


def git_facts(repo):
    if not os.path.isdir(os.path.join(repo, ".git")):
        return None
    base = ["git", "-C", repo, "-c", "core.fsmonitor=false", "-c", "core.hooksPath=" + os.devnull]

    def run(*a):
        try:
            r = subprocess.run(base + list(a), capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            return None
        return r.stdout.strip() if r.returncode == 0 else None

    last = run("log", "-1", "--format=%cI")
    if last is None:
        return None
    count = run("rev-list", "--count", "HEAD")
    authors = run("shortlog", "-s", "-n", "HEAD")        # names only: no emails
    subjects = run("log", "-20", "--format=%s")
    return {"latest_commit_date": last,
            "commit_count": int(count) if count and count.isdigit() else None,
            "contributor_count": len(authors.splitlines()) if authors else 0,
            "recent_subjects": subjects.splitlines() if subjects else []}


def scan(repo):
    repo = os.path.abspath(repo)
    if not os.path.isdir(repo):
        raise ValueError("not a folder: %s" % repo)
    files, secret, skipped = [], [], Counter()
    for rel, full, kind in repo_util.iter_files(repo):
        if kind == "ok":
            files.append((rel, full))
        elif kind == "secret":
            secret.append(rel)
        else:
            skipped[kind] += 1

    exts = Counter(os.path.splitext(r)[1].lower() or "(none)" for r, _ in files)
    texts = {}                                   # rel -> text, for the files we parse

    def text_of(rel, full):
        if rel not in texts:
            texts[rel] = repo_util.read_text(full) or ""
        return texts[rel]

    # README
    readme = None
    for rel, full in files:
        if "/" not in rel and rel.lower().startswith("readme"):
            lines = text_of(rel, full).splitlines()[:README_LINES]
            readme = {"file": rel, "text": "\n".join(lines),
                      "headings": [{"line": i, "text": l.strip()}
                                   for i, l in enumerate(lines, 1) if re.match(r"^#{1,6}\s+\S", l)]}
            break

    # manifests
    manifests = []
    for rel, full in files:
        base = os.path.basename(rel)
        if base in MANIFEST_NAMES or base.endswith(".csproj") or re.match(r"requirements.*\.txt$", base):
            m = parse_manifest(rel, text_of(rel, full))
            if m:
                manifests.append(m)

    # entry points and run commands
    entry, commands = [], []

    def add_command(cmd, ref):
        if len(commands) < MAX_COMMANDS and not any(c["command"] == cmd for c in commands):
            commands.append({"command": cmd, "ref": ref})

    for m in manifests:
        text = texts.get(m["file"], "")
        for k in ("main",):
            if m.get(k):
                entry.append({"kind": "manifest main", "value": m[k],
                              "ref": "%s:%d" % (m["file"], line_of(text, str(m[k])))})
        b = m.get("bin")
        for v in ([b] if isinstance(b, str) else (b or {}).values() if isinstance(b, dict) else []):
            entry.append({"kind": "manifest bin", "value": v,
                          "ref": "%s:%d" % (m["file"], line_of(text, str(v)))})
        if m["type"] in ("package.json", "composer.json"):
            for name, body in (m.get("scripts") or {}).items():
                ref = "%s:%d" % (m["file"], line_of(text, '"%s"' % name))
                entry.append({"kind": "script", "value": "%s: %s" % (name, body), "ref": ref})
                if m["type"] == "package.json":
                    add_command("npm start" if name == "start" else "npm test" if name == "test"
                                else "npm run " + name, ref)
        elif m["type"] == "pyproject.toml":
            for name, target in (m.get("scripts") or {}).items():
                entry.append({"kind": "script", "value": "%s = %s" % (name, target),
                              "ref": "%s:%d" % (m["file"], line_of(text, name))})

    config, tests = [], {"files": [], "dirs": set()}
    for rel, full in files:
        base = os.path.basename(rel)
        low = base.lower()
        if re.match(r"^dockerfile", low):
            t = text_of(rel, full)
            for i, line in enumerate(t.splitlines(), 1):
                if re.match(r"^\s*(CMD|ENTRYPOINT)\b", line, re.I):
                    entry.append({"kind": "docker " + line.split()[0].upper(),
                                  "value": line.strip(), "ref": "%s:%d" % (rel, i)})
        elif low == "procfile":
            for i, line in enumerate(text_of(rel, full).splitlines(), 1):
                if line.strip() and not line.startswith("#"):
                    entry.append({"kind": "procfile", "value": line.strip(), "ref": "%s:%d" % (rel, i)})
        elif low == "makefile":
            for i, line in enumerate(text_of(rel, full).splitlines(), 1):
                m = re.match(r"^([A-Za-z0-9_.-]+)\s*:(?!=)", line)
                if m and not m.group(1).startswith("."):
                    entry.append({"kind": "make target", "value": m.group(1), "ref": "%s:%d" % (rel, i)})
                    add_command("make " + m.group(1), "%s:%d" % (rel, i))
        if ENTRY_FILE.match(base):
            entry.append({"kind": "entry file", "value": rel, "ref": "%s:1" % rel})
        if (low.startswith("docker-compose") or rel.startswith(".github/workflows/")
                or low.endswith((".yml", ".yaml", ".toml", ".ini", ".cfg"))
                or low.startswith("dockerfile")):
            config.append(rel)
        parts = rel.split("/")
        in_test_dir = any(p in TEST_DIRS for p in parts[:-1])
        is_code = os.path.splitext(base)[1].lower() in CODE_EXT
        if TEST_FILE.search(base) or (in_test_dir and is_code):
            tests["files"].append(rel)
            for i, p in enumerate(parts[:-1]):
                if p in TEST_DIRS:
                    tests["dirs"].add("/".join(parts[:i + 1]))

    # README commands (inside code fences and inline code)
    if readme:
        in_code = False
        for i, line in enumerate(readme["text"].splitlines(), 1):
            if line.strip().startswith("```"):
                in_code = not in_code
                continue
            cands = [line] if in_code else re.findall(r"`([^`]+)`", line)
            for c in cands:
                m = COMMAND_START.match(c)
                if m:
                    add_command(m.group(1).strip(), "%s:%d" % (readme["file"], i))

    # test framework guess, from manifests only
    dep_names = " ".join(
        " ".join(list(m.get("dependencies") or [])) + " " + " ".join(list((m.get("dev_dependencies") or {})))
        for m in manifests).lower()
    frameworks = [n for n in ("pytest", "jest", "mocha", "vitest", "junit", "phpunit", "rspec")
                  if n in dep_names]
    if any(f.endswith("_test.go") for f in tests["files"]):
        frameworks.append("go test")
    if any(f.endswith(".py") for f in tests["files"]) and "pytest" not in frameworks:
        frameworks.append("pytest or unittest (not stated in manifests)")

    # TODO / FIXME
    todos = []
    for rel, full in files:
        base = os.path.basename(rel)
        if base in repo_util.LOCKFILES or len(todos) >= MAX_TODOS:
            continue
        for i, line in enumerate(text_of(rel, full).splitlines(), 1):
            m = TODO.search(line)
            if m:
                todos.append({"ref": "%s:%d" % (rel, i), "kind": m.group(1),
                              "text": (m.group(2) or "").strip()[:160]})
                if len(todos) >= MAX_TODOS:
                    break

    return {
        "repo": os.path.basename(repo),
        "tree": build_tree([r for r, _ in files]),
        "readme": readme,
        "languages": dict(exts.most_common()),
        "manifests": manifests,
        "entry_points": entry,
        "config": {"files": sorted(config), "secret_files_names_only": sorted(secret)},
        "tests": {"count": len(tests["files"]), "dirs": sorted(tests["dirs"]),
                  "files": tests["files"][:50], "framework_guess": frameworks},
        "run_commands": commands,
        "git": git_facts(repo),
        "todos": todos,
        "skipped": {"binary": skipped["binary"], "over_200kb": skipped["large"],
                    "secret_files_not_read": len(secret)},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("repo")
    parser.add_argument("--out", default="repo_facts.json")
    args = parser.parse_args()
    try:
        facts = scan(args.repo)
    except ValueError as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 2
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(facts, f, indent=2, ensure_ascii=False)
    print("Files scanned: %d | manifests: %d | entry points: %d | tests: %d | run commands: %d | TODOs: %d"
          % (facts["tree"]["files"], len(facts["manifests"]), len(facts["entry_points"]),
             facts["tests"]["count"], len(facts["run_commands"]), len(facts["todos"])))
    if facts["config"]["secret_files_names_only"]:
        print("Secret-looking files (names only, never read): %s"
              % ", ".join(facts["config"]["secret_files_names_only"]))
    print("Wrote", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
