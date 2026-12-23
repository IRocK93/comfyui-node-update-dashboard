"""Tests for local-edit overlap warnings (git and ComfyUI Manager folders)."""

import io
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import checker  # noqa: E402


def make_zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


class GitOverlapTests(unittest.TestCase):
    def test_git_overlap_matches_edited_and_changed_paths(self):
        local = "a" * 40
        remote = "b" * 40

        def fake(cmd, timeout=None, network=False):
            text = " ".join(cmd)
            if "--name-status HEAD" in text:
                return 0, "M\tnodes.py\nR100\told.py\tnew.py\n", ""
            if "ls-files --others" in text:
                return 0, "extra.py\n__pycache__/x.pyc\n", ""
            if f"--name-status {local} {remote}" in text:
                return 0, "M\tnodes.py\nD\told.py\nA\tnew.py\nM\tother.py\n", ""
            return 1, "", "unexpected"

        with mock.patch.object(checker, "run_cmd", side_effect=fake):
            out = checker.git_edit_overlap("C:/nodes/Node", local, remote)
        self.assertEqual(out, {"files": ["new.py", "nodes.py", "old.py"], "total": 3})

    def test_git_overlap_skips_remote_diff_when_no_local_edits(self):
        calls = []

        def fake(cmd, timeout=None, network=False):
            calls.append(" ".join(cmd))
            return 0, "", ""

        with mock.patch.object(checker, "run_cmd", side_effect=fake):
            out = checker.git_edit_overlap("C:/nodes/Node", "a" * 40, "b" * 40)
        self.assertEqual(out, {"files": [], "total": 0})
        self.assertFalse(any("--name-status " + "a" * 40 in c for c in calls))


class RegistryOverlapTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.custom = os.path.join(self.tmp.name, "custom_nodes")
        self.node = os.path.join(self.custom, "pack-node")
        os.makedirs(os.path.join(self.node, "__pycache__"))
        for rel, data, stamp in (
            ("nodes.py", "local\n", 3000),
            ("README.md", "same\n", 500),
            ("extra.py", "new\n", 3000),
            ("__pycache__/x.pyc", "junk", 3000),
            (".tracking", "nodes.py\n", 1000),
        ):
            full = os.path.join(self.node, rel)
            with open(full, "w", encoding="utf-8", newline="\n") as f:
                f.write(data)
            os.utime(full, (stamp, stamp))
        os.utime(self.node, (1000, 1000))

    def test_registry_overlap_uses_installed_and_next_pack(self):
        old_zip = make_zip({
            "pack-node-1.0.0/nodes.py": "old\n",
            "pack-node-1.0.0/README.md": "same\n",
            "pack-node-1.0.0/gone.py": "old\n",
        })
        new_zip = make_zip({
            "pack-node-1.0.0/nodes.py": "next\n",
            "pack-node-1.0.0/README.md": "same\n",
            "pack-node-1.0.0/gone.py": "old\n",
            "pack-node-1.0.0/added.py": "x\n",
        })

        def fake(pack_id, version):
            return (old_zip, "") if version == "1.0.0" else (new_zip, "")

        with mock.patch.object(checker, "CUSTOM", self.custom), \
                mock.patch.object(checker, "fetch_registry_package", side_effect=fake):
            out = checker.registry_edit_overlap("pack-node", "demo", "1.0.0", "1.1.0")
        self.assertEqual(out, ["nodes.py"])

    def test_registry_overlap_skips_folders_without_new_files(self):
        for rel in ("nodes.py", "README.md", "extra.py", ".tracking"):
            os.utime(os.path.join(self.node, rel), (500, 500))
        os.utime(self.node, (500, 500))
        calls = []

        def fake(*args):
            calls.append(args)
            return None, "should not fetch"

        with mock.patch.object(checker, "CUSTOM", self.custom), \
                mock.patch.object(checker, "fetch_registry_package", side_effect=fake):
            out = checker.registry_edit_overlap("pack-node", "demo", "1.0.0", "1.1.0")
        self.assertEqual(out, [])
        self.assertEqual(calls, [])

    def test_folder_mtime_change_after_install_is_detected(self):
        for rel in ("nodes.py", "README.md", "extra.py", ".tracking"):
            os.utime(os.path.join(self.node, rel), (500, 500))
        os.utime(self.node, (3000, 3000))
        self.assertTrue(checker._changed_after_install(self.node))


if __name__ == "__main__":
    unittest.main()
