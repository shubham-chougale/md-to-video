#!/usr/bin/env python3
"""Shared safety rules for the repo modes (scan_repo, verify_claims, extract_snippet).

These helpers only ever READ files and never run anything from the repo:
  - secret-looking file names are never opened (their names can be listed)
  - binary files, files over 200 KB and symlinks are skipped
  - paths are resolved so they cannot leave the repo folder
"""
import fnmatch
import os
import re

MAX_BYTES = 200 * 1024

SKIP_DIRS = {
    ".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".tox",
    ".mypy_cache", ".pytest_cache", ".ruff_cache", ".cache", ".gradle", ".next", ".nuxt",
    ".idea", ".vscode", "coverage", ".repo_cache", ".claude",
}

SECRET_NAME_PATTERNS = [
    ".env", ".env.*", "*.env", "*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore",
    "id_rsa*", "id_dsa*", "id_ecdsa*", "id_ed25519*", "*.ppk", "credentials*", "secrets*",
    "*.secret", "*.secrets", ".npmrc", ".pypirc", ".netrc", ".htpasswd", "service-account*.json",
    "*.tfvars", "terraform.tfstate*",
]

BINARY_EXT = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".webp", ".svgz", ".pdf", ".zip", ".gz",
    ".tar", ".tgz", ".bz2", ".7z", ".rar", ".jar", ".war", ".class", ".exe", ".dll", ".so",
    ".dylib", ".bin", ".o", ".a", ".pyc", ".pyo", ".woff", ".woff2", ".ttf", ".otf", ".eot",
    ".mp3", ".mp4", ".wav", ".mov", ".avi", ".mkv", ".pptx", ".docx", ".xlsx", ".db",
    ".sqlite", ".sqlite3", ".lock",
}

LOCKFILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Cargo.lock",
             "Gemfile.lock", "composer.lock", "go.sum", "uv.lock"}

LANG_BY_EXT = {
    ".py": "python", ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".jsx": "jsx", ".ts": "typescript", ".tsx": "tsx", ".java": "java", ".kt": "kotlin",
    ".go": "go", ".rs": "rust", ".rb": "ruby", ".php": "php", ".cs": "csharp", ".c": "c",
    ".h": "c", ".cpp": "cpp", ".hpp": "cpp", ".swift": "swift", ".sh": "bash",
    ".ps1": "powershell", ".sql": "sql", ".html": "html", ".css": "css", ".scss": "scss",
    ".json": "json", ".yml": "yaml", ".yaml": "yaml", ".toml": "toml", ".xml": "xml",
    ".md": "markdown", ".gradle": "groovy", ".ini": "ini", ".cfg": "ini", ".txt": "text",
}


def is_secret_name(name):
    low = name.lower()
    return any(fnmatch.fnmatch(low, p) for p in SECRET_NAME_PATTERNS)


def lang_of(path):
    return LANG_BY_EXT.get(os.path.splitext(path)[1].lower(), "text")


def resolve_inside(repo, rel):
    """Absolute path of `rel` inside `repo`, or ValueError if it escapes the repo
    (absolute path, '..', or a symlink pointing outside)."""
    if os.path.isabs(rel) or re.match(r"^[A-Za-z]:", rel):
        raise ValueError("path must be relative to the repo: %s" % rel)
    root = os.path.realpath(repo)
    full = os.path.realpath(os.path.join(root, rel))
    try:
        inside = os.path.commonpath([root, full]) == root
    except ValueError:                       # different drives on Windows
        inside = False
    if not inside:
        raise ValueError("path is outside the repo: %s" % rel)
    return full


def read_text(path):
    """File text, or None if it is binary or over MAX_BYTES. Never call on a secret file."""
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_BYTES + 1)
    except OSError:
        return None
    if len(data) > MAX_BYTES or b"\0" in data:
        return None
    return data.decode("utf-8", errors="replace")


def iter_files(repo):
    """Yield (rel_posix_path, abs_path, kind) for every file in the repo, where kind is
    'ok', 'secret' (name only: never open it), 'large' or 'binary'. Skips SKIP_DIRS and
    symlinks. Does not open any file."""
    repo = os.path.abspath(repo)
    for dirpath, dirnames, filenames in os.walk(repo, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames
                             if d not in SKIP_DIRS and not os.path.islink(os.path.join(dirpath, d)))
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            if os.path.islink(full):
                continue
            rel = os.path.relpath(full, repo).replace(os.sep, "/")
            if is_secret_name(name):
                kind = "secret"
            elif os.path.splitext(name)[1].lower() in BINARY_EXT:
                kind = "binary"
            else:
                try:
                    kind = "large" if os.path.getsize(full) > MAX_BYTES else "ok"
                except OSError:
                    continue
            yield rel, full, kind


def parse_ref(ref):
    """'src/app.py:10-25' / 'src/app.py:10' -> (path, start, end). ValueError if malformed."""
    m = re.fullmatch(r"\s*(.+?):(\d+)(?:-(\d+))?\s*", ref)
    if not m:
        raise ValueError("expected path:start-end, got %r" % ref)
    start = int(m.group(2))
    end = int(m.group(3) or start)
    if start < 1 or end < start:
        raise ValueError("bad line range in %r" % ref)
    return m.group(1).replace("\\", "/"), start, end
