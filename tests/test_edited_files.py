"""Tests for the edited-files list (git facts plus validated AI wording)."""

import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import checker  # noqa: E402
import server  # noqa: E402


def make_facts(files=None, total=None, diff="diff --git a/nodes.py b/nodes.py\n+print(1)\n"):
    files = files if files is not None else [
        {"path": "nodes.py", "status": "M", "label": "modified"},
        {"path": "extra.py", "status": "?", "label": "new file"},
    ]
    return {
        "name": "Node",
        "files": files,
        "total": len(files) if total is None else total,
        "diff": diff,
        "diff_truncated": False,
    }


class EditedFilesFactsTests(unittest.TestCase):
    def run_edited(self, responses, is_git=True):
        calls = []

        def fake(cmd, timeout=None, network=False):
            calls.append(cmd)
            args = cmd[1:]
            while args and args[0] in ("-C", "-c"):
                args = args[2:]
            key = " ".join(args)
            return responses.get(key, (1, "", "not mocked"))

        custom = os.path.join(tempfile.gettempdir(), "edited-files-test")
        node_dir = os.path.join(custom, "node")
        git_dir = os.path.join(node_dir, ".git")
        existing = {node_dir, git_dir} if is_git else {node_dir}
        patcher = mock.patch.object(os.path, "isdir", side_effect=lambda p: p in existing)
        with mock.patch.object(checker, "CUSTOM", custom), \
                mock.patch.object(checker, "run_cmd", side_effect=fake), patcher:
            return checker.edited_files("node"), calls

    def test_lists_modified_renamed_and_untracked_files(self):
        facts, _ = self.run_edited({
            "rev-parse --abbrev-ref HEAD": (0, "main", ""),
            "rev-parse HEAD": (0, "a" * 40, ""),
            "diff --name-status HEAD": (0, "M\tnodes.py\nR100\told.py\tnew.py\nD\tgone.py", ""),
            "ls-files --others --exclude-standard": (0, "notes.txt\n__pycache__/x.pyc\n.pytest_cache/v/x\nvenv/lib/a.py\nnodes.py", ""),
            "diff HEAD": (0, "-a\n+b\n", ""),
        })
        paths = [(f["path"], f["status"], f["label"]) for f in facts["files"]]
        self.assertEqual(paths, [
            ("gone.py", "D", "deleted"),
            ("new.py", "R", "renamed"),
            ("nodes.py", "M", "modified"),
            ("nodes.py", "?", "new file"),
            ("notes.txt", "?", "new file"),
        ])
        renamed = [f for f in facts["files"] if f["status"] == "R"][0]
        self.assertEqual(renamed["old_path"], "old.py")
        self.assertEqual(facts["total"], 5)
        self.assertIn("+b", facts["diff"])

    def test_not_a_git_folder(self):
        facts, _ = self.run_edited({}, is_git=False)
        self.assertIn("no .git folder", facts["error"])

    def test_bad_node_name_is_rejected(self):
        for name in ("../other", "a/b", "", ".."):
            facts = checker.edited_files(name)
            self.assertIn("Bad node name", facts["error"])

    def test_missing_folder_is_reported(self):
        with mock.patch.object(checker, "CUSTOM", tempfile.gettempdir()):
            facts = checker.edited_files("no-such-node-folder")
        self.assertIn("Folder not found", facts["error"])

    def test_folder_without_commit(self):
        facts, _ = self.run_edited({
            "rev-parse --abbrev-ref HEAD": (128, "", "fatal: no HEAD"),
            "rev-parse HEAD": (128, "", "fatal: no HEAD"),
        })
        self.assertIn("last git commit", facts["error"])


class EditedFilesNoteTests(unittest.TestCase):
    def test_note_uses_only_git_files(self):
        facts = make_facts()
        parsed = {"files": [
            {"path": "NODES.PY", "summary": "Added a bypass option."},
            {"path": "made_up.py", "summary": "Invented file."},
            {"path": "extra.py", "summary": "Snowflake tool that adds a new node."},
        ]}
        summaries = server.apply_edited_files_ai(parsed, facts)
        self.assertEqual(summaries, {"nodes.py": "Added a bypass option."})
        note = server.build_edited_files_note(facts, summaries)
        self.assertEqual(
            note,
            "Edited files (based on git, not committed):\n"
            "- nodes.py (modified): Added a bypass option.\n"
            "- extra.py (new file)",
        )
        self.assertNotIn("made_up.py", note)
        self.assertNotIn("Snowflake", note)

    def test_summary_that_names_another_file_is_dropped(self):
        facts = make_facts()
        parsed = {"files": [{"path": "nodes.py", "summary": "Copied code from other.py."}]}
        self.assertEqual(server.apply_edited_files_ai(parsed, facts), {})

    def test_summary_equal_to_status_is_not_repeated(self):
        facts = make_facts(files=[{"path": "extra.py", "status": "?", "label": "new file"}])
        note = server.build_edited_files_note(facts, {"extra.py": "New file"})
        self.assertEqual(
            note,
            "Edited files (based on git, not committed):\n- extra.py (new file)",
        )

    def test_rename_shows_old_path(self):
        facts = make_facts(files=[
            {"path": "new.py", "status": "R", "label": "renamed", "old_path": "old.py"},
        ])
        note = server.build_edited_files_note(facts)
        self.assertIn("- new.py (renamed from old.py)", note)

    def test_no_edited_files(self):
        facts = make_facts(files=[], total=0)
        note = server.build_edited_files_note(facts)
        self.assertIn("No manually edited files found.", note)

    def test_note_respects_limit_and_counts_the_rest(self):
        files = [{"path": f"file_{i}.py", "status": "M", "label": "modified"} for i in range(5)]
        facts = make_facts(files=files)
        with mock.patch.object(checker, "LOCAL_NOTE_MAX", 95):
            note = server.build_edited_files_note(facts)
        self.assertLessEqual(len(note), 95)
        self.assertIn("more file", note)
        self.assertNotIn("file_4.py", note)

    def test_new_files_are_grouped_by_folder(self):
        facts = make_facts(files=[
            {"path": "nodes.py", "status": "M", "label": "modified"},
            {"path": "patch.py", "status": "?", "label": "new file"},
            {"path": "scripts/a.py", "status": "?", "label": "new file"},
            {"path": "scripts/b.py", "status": "?", "label": "new file"},
            {"path": "docs/x.md", "status": "?", "label": "new file"},
        ])
        self.assertEqual(
            server.build_edited_files_note(facts),
            "Edited files (based on git, not committed):\n"
            "- nodes.py (modified)\n"
            "- patch.py (new file)\n"
            "- docs/x.md (new file)\n"
            "- scripts/ (2 new files)",
        )

    def test_many_new_file_lines_are_cut_and_counted(self):
        files = []
        for i in range(12):
            files.append({"path": f"dir{i}/a.py", "status": "?", "label": "new file"})
            files.append({"path": f"dir{i}/b.py", "status": "?", "label": "new file"})
        facts = make_facts(files=files)
        with mock.patch.object(server, "NEW_FILE_LINES", 3):
            note = server.build_edited_files_note(facts)
        self.assertIn("- dir0/ (2 new files)", note)
        self.assertNotIn("dir3/", note)
        self.assertTrue(note.endswith("... and 18 more files."))

    def test_parse_json_content(self):
        self.assertEqual(server.parse_json_content('```json\n{"files": []}\n```'), {"files": []})
        self.assertEqual(server.parse_json_content('{"files": []}'), {"files": []})
        self.assertIsNone(server.parse_json_content("not json"))
        self.assertIsNone(server.parse_json_content("[1, 2]"))


def make_zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


class RegistryPackageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.custom = os.path.join(self.tmp.name, "custom_nodes")
        self.node = os.path.join(self.custom, "pack-node")
        os.makedirs(os.path.join(self.node, "__pycache__"))
        for rel, data in {
            "nodes.py": "print(2)\n",
            "README.md": "same\n",
            "extra.py": "new\n",
            ".tracking": "nodes.py\n",
            "__pycache__/nodes.pyc": "junk",
        }.items():
            with open(os.path.join(self.node, rel), "w", encoding="utf-8", newline="\n") as f:
                f.write(data)

    def tearDown(self):
        self.tmp.cleanup()

    def compare(self, zip_bytes, error=""):
        with mock.patch.object(checker, "CUSTOM", self.custom), \
                mock.patch.object(checker, "fetch_registry_package", return_value=(zip_bytes, error)):
            return checker.registry_edited_files("pack-node", "demo-pack", "1.0.0")

    def test_compares_hashes_with_exact_package(self):
        zip_bytes = make_zip({
            "pack-node-1.0.0/nodes.py": "print(1)\n",
            "pack-node-1.0.0/README.md": "same\n",
            "pack-node-1.0.0/gone.py": "old\n",
            "pack-node-1.0.0/__pycache__/x.pyc": "junk",
        })
        facts = self.compare(zip_bytes)
        self.assertEqual(
            [(f["path"], f["label"]) for f in facts["files"]],
            [("nodes.py", "modified"), ("gone.py", "deleted"), ("extra.py", "new file")],
        )
        paths = [f["path"] for f in facts["files"]]
        for noise in (".pytest_cache/v/x", "__pycache__/x.pyc", "venv/lib/a.py"):
            self.assertNotIn(noise, paths)
        self.assertEqual(facts["total"], 3)
        self.assertIn("--- package/nodes.py", facts["diff"])
        self.assertIn("+print(2)", facts["diff"])
        self.assertIn("1.0.0", facts["header"])
        note = server.build_edited_files_note(facts)
        self.assertTrue(note.startswith("Edited files (based on Comfy Registry pack demo-pack version 1.0.0):"))
        self.assertIn("- nodes.py (modified)", note)

    def test_no_differences_uses_registry_empty_text(self):
        zip_bytes = make_zip({
            "pack-node-1.0.0/nodes.py": "print(2)\n",
            "pack-node-1.0.0/README.md": "same\n",
            "pack-node-1.0.0/extra.py": "new\n",
        })
        facts = self.compare(zip_bytes)
        self.assertEqual(facts["files"], [])
        self.assertEqual(facts["total"], 0)
        note = server.build_edited_files_note(facts)
        self.assertIn("All files match the Comfy Registry pack demo-pack version 1.0.0.", note)

    def test_comfyignore_hides_dev_files_from_new_files(self):
        ignore = "# dev tooling\nscripts/\ndocs/\nassets/demo/\n.clauderules\n.gitlab-ci.yml\n"
        with open(os.path.join(self.node, ".comfyignore"), "w", encoding="utf-8", newline="\n") as f:
            f.write(ignore)
        for rel in ("scripts/check.py", "scripts/sub/gen.py", "docs/math.md",
                    "assets/demo/index.html", ".clauderules", ".gitlab-ci.yml"):
            full = os.path.join(self.node, rel)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8", newline="\n") as f:
                f.write("x\n")
        zip_bytes = make_zip({
            "pack-node-1.0.0/nodes.py": "print(2)\n",
            "pack-node-1.0.0/README.md": "same\n",
            "pack-node-1.0.0/.comfyignore": ignore,
        })
        facts = self.compare(zip_bytes)
        self.assertEqual([f["path"] for f in facts["files"]], ["extra.py"])
        self.assertEqual(facts["total"], 1)
        self.assertEqual(facts["ignored_new_files"], 6)
        note = server.build_edited_files_note(facts)
        self.assertTrue(note.endswith("Skipped 6 new files that the pack's .comfyignore lists."))

    def test_skipped_new_files_are_counted_when_nothing_changed(self):
        ignore = "scripts/\n"
        with open(os.path.join(self.node, ".comfyignore"), "w", encoding="utf-8", newline="\n") as f:
            f.write(ignore)
        full = os.path.join(self.node, "scripts", "check.py")
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="\n") as f:
            f.write("x\n")
        os.remove(os.path.join(self.node, "extra.py"))
        zip_bytes = make_zip({
            "pack-node-1.0.0/nodes.py": "print(2)\n",
            "pack-node-1.0.0/README.md": "same\n",
            "pack-node-1.0.0/.comfyignore": ignore,
        })
        facts = self.compare(zip_bytes)
        self.assertEqual(facts["total"], 0)
        note = server.build_edited_files_note(facts)
        self.assertIn("All files match the Comfy Registry pack demo-pack version 1.0.0.", note)
        self.assertIn("Skipped 1 new file that the pack's .comfyignore lists.", note)

    def test_comfyignore_with_negation_is_not_used(self):
        ignore = "*\n!nodes.py\n"
        with open(os.path.join(self.node, ".comfyignore"), "w", encoding="utf-8", newline="\n") as f:
            f.write(ignore)
        zip_bytes = make_zip({
            "pack-node-1.0.0/nodes.py": "print(2)\n",
            "pack-node-1.0.0/README.md": "same\n",
            "pack-node-1.0.0/.comfyignore": ignore,
        })
        facts = self.compare(zip_bytes)
        self.assertIn("extra.py", [f["path"] for f in facts["files"]])

    def test_download_error_is_returned(self):
        facts = self.compare(None, "Version 1.0.0 of pack demo-pack is not in the Comfy Registry.")
        self.assertIn("not in the Comfy Registry", facts["error"])

    def test_fetch_registry_package_uses_download_url(self):
        calls = []

        def fake_get(url, max_bytes, timeout=30):
            calls.append(url)
            if url.startswith("https://api.comfy.org/"):
                return b'{"downloadUrl": "https://cdn.comfy.org/p/1.0.0/node.zip"}'
            return b"ZIP"

        with mock.patch.object(checker, "_registry_get", side_effect=fake_get):
            blob, err = checker.fetch_registry_package("demo-pack", "1.0.0")
        self.assertEqual(err, "")
        self.assertEqual(blob, b"ZIP")
        self.assertEqual(calls[0], "https://api.comfy.org/nodes/demo-pack/versions/1.0.0")

    def test_fetch_registry_package_reports_missing_version(self):
        err = urllib.error.HTTPError("https://api.comfy.org/x", 404, "Not Found", {}, None)
        with mock.patch.object(checker, "_registry_get", side_effect=err):
            blob, msg = checker.fetch_registry_package("demo-pack", "9.9.9")
        self.assertIsNone(blob)
        self.assertIn("not in the Comfy Registry", msg)

    def test_zip_skips_unsafe_and_cache_entries(self):
        zip_bytes = make_zip({
            "pack-node-1.0.0/nodes.py": "print(1)\n",
            "pack-node-1.0.0/../evil.py": "bad\n",
            "pack-node-1.0.0//abs.py": "bad\n",
            "pack-node-1.0.0/.pytest_cache/v/x": "junk\n",
            "pack-node-1.0.0/C:/win.py": "bad\n",
            "pack-node-1.0.0/README.md": "same\n",
            "pack-node-1.0.0/extra.py": "new\n",
        })
        facts = self.compare(zip_bytes)
        paths = [f["path"] for f in facts["files"]]
        self.assertIn("nodes.py", paths)
        self.assertEqual(len([p for p in paths if "evil" in p or "abs" in p or "win" in p]), 0)
        self.assertNotIn(".pytest_cache/v/x", paths)

    def test_archive_limits_are_enforced(self):
        zip_bytes = make_zip({"a.py": "1\n", "b.py": "2\n"})
        with mock.patch.object(checker, "REGISTRY_MAX_ZIP_FILES", 1):
            facts = self.compare(zip_bytes)
        self.assertIn("too many files", facts["error"])
        with mock.patch.object(checker, "REGISTRY_MAX_UNZIPPED_BYTES", 2):
            facts = self.compare(zip_bytes)
        self.assertIn("over 200 MB", facts["error"])
        facts = self.compare(b"not a zip")
        self.assertIn("not a zip archive", facts["error"])

    def test_download_url_must_be_http(self):
        def fake_get(url, max_bytes, timeout=30):
            return b'{"downloadUrl": "file:///etc/passwd"}'

        with mock.patch.object(checker, "_registry_get", side_effect=fake_get):
            blob, err = checker.fetch_registry_package("demo-pack", "1.0.0")
        self.assertIsNone(blob)
        self.assertIn("no valid download", err)

    def test_archive_too_large_download(self):
        def fake_get(url, max_bytes, timeout=30):
            if url.startswith("https://api.comfy.org/"):
                return b'{"downloadUrl": "https://cdn.comfy.org/p/1.0.0/node.zip"}'
            raise checker.ArchiveTooLarge("too big")

        with mock.patch.object(checker, "_registry_get", side_effect=fake_get):
            blob, err = checker.fetch_registry_package("demo-pack", "1.0.0")
        self.assertIsNone(blob)
        self.assertIn("over 40 MB", err)

    def test_unmatched_manual_folder_has_no_facts(self):
        latest = os.path.join(self.tmp.name, "latest.json")
        with open(latest, "w", encoding="utf-8") as f:
            json.dump({"git": {"items": []}, "manual": {"items": [
                {"name": "manual-node", "matched": False, "pack": None, "local": {}},
            ]}}, f)
        with mock.patch.object(checker, "LATEST", latest):
            facts = server.edited_files_facts("manual-node")
        self.assertIn("no git folder", facts["error"])


if __name__ == "__main__":
    unittest.main()
