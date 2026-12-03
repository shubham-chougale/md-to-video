"""Tests for the repo-mode scripts (scan_repo, verify_claims, extract_snippet). No network.

The fake `.env` is created at test time inside a temp copy of the fixture, so no
secret-looking file is committed.

Run from the repo root:  python -m unittest tests.test_repo -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "md-to-video", "scripts")
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "sample_repo")
sys.path.insert(0, SCRIPTS)

import extract_snippet  # noqa: E402
import repo_util  # noqa: E402
import scan_repo  # noqa: E402
import verify_claims  # noqa: E402

SECRET = "SUPERSECRET_DO_NOT_LEAK_12345"


class RepoCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="md2v_repo_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = os.path.join(self.tmp, "repo")
        shutil.copytree(FIXTURE, self.repo)
        with open(os.path.join(self.repo, ".env"), "w", encoding="utf-8") as f:
            f.write("API_KEY=%s\n" % SECRET)


class ScanRepoTests(RepoCase):
    def test_finds_entry_points_deps_tests_todos_and_commands(self):
        facts = scan_repo.scan(self.repo)
        entry = {e["value"] for e in facts["entry_points"]}
        self.assertIn("app/main.py", entry)
        self.assertIn("server.js", entry)
        self.assertTrue(any(e["kind"] == "docker CMD" for e in facts["entry_points"]))
        self.assertTrue(any(e["kind"] == "manifest main" and e["value"] == "server.js"
                            for e in facts["entry_points"]))
        deps = set()
        for m in facts["manifests"]:
            deps |= set(m.get("dependencies") or [])
        self.assertTrue({"flask", "requests", "express"} <= deps, deps)
        self.assertGreaterEqual(facts["tests"]["count"], 1)
        self.assertIn("tests", facts["tests"]["dirs"])
        self.assertIn("pytest", facts["tests"]["framework_guess"])
        refs = {t["ref"]: t["kind"] for t in facts["todos"]}
        self.assertEqual(refs.get("app/main.py:9"), "TODO")
        self.assertEqual(refs.get("server.js:4"), "FIXME")
        cmds = {c["command"]: c["ref"] for c in facts["run_commands"]}
        self.assertEqual(cmds.get("pip install -r requirements.txt"), "README.md:12")
        self.assertIn("npm start", cmds)
        self.assertIsNone(facts["git"])
        self.assertIn(".github/workflows/ci.yml", facts["config"]["files"])

    def test_env_contents_are_never_read_or_output(self):
        opened = []
        orig = repo_util.read_text

        def spy(path):
            opened.append(path)
            return orig(path)
        repo_util.read_text = spy
        try:
            facts = scan_repo.scan(self.repo)
        finally:
            repo_util.read_text = orig
        self.assertFalse(any(os.path.basename(p) == ".env" for p in opened), opened)
        self.assertNotIn(SECRET, json.dumps(facts))
        self.assertIn(".env", facts["config"]["secret_files_names_only"])

    def test_skips_node_modules_and_large_and_binary_files(self):
        os.makedirs(os.path.join(self.repo, "node_modules", "x"))
        with open(os.path.join(self.repo, "node_modules", "x", "index.js"), "w") as f:
            f.write("// TODO: should be skipped\n")
        with open(os.path.join(self.repo, "big.txt"), "w") as f:
            f.write("// TODO: too big\n" + "x" * 210000)
        with open(os.path.join(self.repo, "logo.png"), "wb") as f:
            f.write(b"\x89PNG\0\0")
        facts = scan_repo.scan(self.repo)
        self.assertEqual(len(facts["todos"]), 2)
        self.assertEqual(facts["skipped"]["over_200kb"], 1)
        self.assertEqual(facts["skipped"]["binary"], 1)

    def test_cli_writes_json(self):
        out = os.path.join(self.tmp, "facts.json")
        r = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "scan_repo.py"), self.repo,
                            "--out", out], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(out, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["repo"], "repo")
        self.assertNotIn(SECRET, r.stdout)


class VerifyClaimsTests(RepoCase):
    GOOD = ("- [C1] The run function starts the app. | ref: app/main.py:8-10\n"
            "- [C2] Login checks a user table. | ref: app/auth.py:4-8, README.md:1\n")

    def errors(self, claims, script=None):
        return verify_claims.verify(claims, self.repo, script)[0]

    def test_good_claims_pass(self):
        self.assertEqual(self.errors(self.GOOD), [])

    def test_fake_path_fails(self):
        self.assertTrue(any("not found" in e for e in
                            self.errors("- [C1] x | ref: app/nope.py:1-2\n")))

    def test_bad_range_fails(self):
        self.assertTrue(any("outside" in e for e in self.errors("- [C1] x | ref: app/auth.py:5-99\n")))
        self.assertTrue(self.errors("- [C1] x | ref: app/auth.py:9-3\n"))

    def test_ref_outside_repo_or_to_secret_file_fails(self):
        self.assertTrue(self.errors("- [C1] x | ref: ../outside.txt:1-1\n"))
        self.assertTrue(any("secret" in e for e in self.errors("- [C1] x | ref: .env:1-1\n")))

    def test_claim_without_ref_is_rejected(self):
        self.assertTrue(self.errors("- [C1] a claim with no ref\n"))

    def test_snippet_marker_must_match(self):
        ok = self.GOOD + ("```snippet C1\ndef run():\n    # TODO: read the port from settings\n"
                          "    app.run(port=5000)\n```\n")
        self.assertEqual(self.errors(ok), [])
        bad = self.GOOD + "```snippet C1\ndef run():\n    app.run(port=9999)\n```\n"
        self.assertTrue(any("snippet" in e for e in self.errors(bad)))

    def test_script_file_names_must_appear_in_a_claim(self):
        script = "# T\n\n## S\nThe settings.py file holds secrets. The run function lives in main.py.\n"
        errs = self.errors(self.GOOD, script)
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("settings.py", errs[0])
        # Product names that look like files are not files.
        self.assertEqual(self.errors(self.GOOD, "## S\nIt runs on Node.js and uses main.py.\n"), [])

    def test_cli_exit_codes(self):
        claims = os.path.join(self.tmp, "x_claims.md")
        with open(claims, "w", encoding="utf-8") as f:
            f.write(self.GOOD)

        def run():
            return subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "verify_claims.py"),
                                   claims, "--repo", self.repo], capture_output=True, text=True)
        self.assertEqual(run().returncode, 0)
        with open(claims, "a", encoding="utf-8") as f:
            f.write("- [C3] x | ref: nope.py:1-1\n")
        self.assertEqual(run().returncode, 1)


class ExtractSnippetTests(RepoCase):
    def test_returns_exact_lines(self):
        r = extract_snippet.extract(self.repo, "app/auth.py:4-6")
        self.assertEqual(r["file"], "app/auth.py")
        self.assertEqual(r["lines"], "4-6")
        self.assertEqual(r["lang"], "python")
        self.assertEqual(r["text"].splitlines()[0], "def login(name, password):")
        self.assertEqual(len(r["text"].splitlines()), 3)

    def test_refuses_more_than_12_lines(self):
        with self.assertRaises(ValueError) as cm:
            extract_snippet.extract(self.repo, "app/main.py:1-19")
        self.assertIn("narrow", str(cm.exception))
        self.assertEqual(len(extract_snippet.extract(self.repo, "app/main.py:2-13")["text"].splitlines()), 12)

    def test_masks_secret_values_without_changing_line_count(self):
        r = extract_snippet.extract(self.repo, "app/settings.py:1-3")
        self.assertEqual(len(r["text"].splitlines()), 3)
        self.assertNotIn("abcd1234efgh5678", r["text"])
        self.assertNotIn("s3cretpass", r["text"])
        self.assertIn('API_KEY = "****"', r["text"])
        self.assertIn("postgres://admin:****@localhost/notes", r["text"])
        self.assertIn("DEBUG = True", r["text"])
        self.assertEqual(r["masked"], [1, 2])

    def test_masks_known_token_shapes(self):
        fake = "gh" + "p_" + "A" * 30                      # built at runtime: no token in the repo
        with open(os.path.join(self.repo, "app", "t.py"), "w") as f:
            f.write('x = "%s"\n' % fake)
        r = extract_snippet.extract(self.repo, "app/t.py:1-1")
        self.assertNotIn(fake, r["text"])

    def test_refuses_secret_files_outside_paths_and_private_keys(self):
        for spec in (".env:1-1", "../x.py:1-1", "app/missing.py:1-1", "app/auth.py:1-99"):
            with self.assertRaises(ValueError, msg=spec):
                extract_snippet.extract(self.repo, spec)
        with open(os.path.join(self.repo, "app", "k.py"), "w") as f:
            f.write("-----BEGIN RSA PRIVATE KEY-----\nabc\n")
        with self.assertRaises(ValueError):
            extract_snippet.extract(self.repo, "app/k.py:1-2")

    def test_cli_exit_codes_and_json(self):
        cmd = [sys.executable, "-I", os.path.join(SCRIPTS, "extract_snippet.py"), self.repo]
        ok = subprocess.run(cmd + ["app/auth.py:1-1"], capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(json.loads(ok.stdout)["text"], 'USERS = {"demo": "demo"}')
        bad = subprocess.run(cmd + [".env:1-1"], capture_output=True, text=True)
        self.assertEqual(bad.returncode, 2)
        self.assertNotIn(SECRET, bad.stdout + bad.stderr)


if __name__ == "__main__":
    unittest.main()
