"""Tests for the disabled-folder scan and active-copy matching."""

import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import checker  # noqa: E402


def write_pyproject(path, name="", version="", repository=""):
    os.makedirs(path, exist_ok=True)
    lines = ["[project]"]
    if name:
        lines.append(f'name = "{name}"')
    if version:
        lines.append(f'version = "{version}"')
    if repository:
        lines += ['[project.urls]', f'repository = "{repository}"']
    with open(os.path.join(path, "pyproject.toml"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


class DisabledFolderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.custom = os.path.join(self.tmp.name, "custom_nodes")
        os.makedirs(os.path.join(self.custom, ".disabled"))
        os.makedirs(os.path.join(self.custom, ".disabled", ".trash", "Hidden"))
        os.makedirs(os.path.join(self.custom, ".disabled", "__pycache__"))
        write_pyproject(os.path.join(self.custom, ".disabled", "Foo@nightly"), version="0.9.0")
        write_pyproject(os.path.join(self.custom, ".disabled", "Bar"), version="1.2.3",
                        name="bar-pack", repository="https://github.com/example/bar")
        write_pyproject(os.path.join(self.custom, "Baz.disabled"), version="2.0.0")
        os.makedirs(os.path.join(self.custom, "LiveNode"))

    def test_custom_node_dirs_skips_disabled_folders(self):
        with mock.patch.object(checker, "CUSTOM", self.custom):
            self.assertEqual(checker.custom_node_dirs(), ["LiveNode"])

    def test_compute_changes_labels_disabled_nodes(self):
        prev = {
            "generated_at": "2026-01-01T09:00:00+00:00",
            "git": {"items": [
                {"name": "Foo", "status": "up-to-date"},
                {"name": "Bar", "status": "up-to-date"},
                {"name": "Gone", "status": "up-to-date"},
            ]},
            "manual": {"items": []},
        }
        curr = {
            "generated_at": "2026-01-01T10:00:00+00:00",
            "git": {"items": []},
            "manual": {"items": []},
            "disabled": {"items": [
                {"name": "Foo", "base_name": "Foo", "kind": "disabled-dir"},
                {"name": "Bar.disabled", "base_name": "Bar", "kind": "suffix"},
            ]},
        }
        changes = checker.compute_changes(curr, prev)
        self.assertEqual(changes["disabled_nodes"], ["Bar", "Foo"])
        self.assertEqual(changes["removed_nodes"], ["Gone"])

    def test_scan_marks_folders_with_an_active_copy(self):
        pack = {
            "id": "bar-pack", "name": "Bar Pack", "status": "NodeStatusActive",
            "repository": "https://github.com/example/bar", "downloads": 10,
            "github_stars": 2, "latest_version": {
                "version": "2.0.0", "status": "NodeVersionStatusActive",
                "deprecated": False, "createdAt": "2026-01-01T00:00:00Z",
            },
        }
        registry = {
            "pack_count": 1,
            "by_id": {"bar-pack": [pack]},
            "by_name": {"bar pack": [pack], "bar-pack": [pack]},
            "by_repo": {checker.norm_repo("https://github.com/example/bar"): [pack]},
        }
        git_items = [
            {"name": "Foo", "remote": "https://github.com/example/foo", "registry": None},
        ]
        manual_items = [{
            "name": "BarActive", "source": "manager-registry", "matched": True,
            "pack": {"id": "bar-pack", "name": "Bar Pack", "version": "2.0.0",
                     "repository": "https://github.com/example/bar"},
            "local": {"version": "1.0.0", "repository": ""},
        }]
        with mock.patch.object(checker, "CUSTOM", self.custom):
            out = checker.check_disabled_folders(git_items, manual_items, registry)
        by_name = {it["name"]: it for it in out["items"]}
        self.assertEqual(sorted(by_name), ["Bar", "Baz.disabled", "Foo@nightly"])
        self.assertEqual(out["counts"], {"total": 3, "also_active": 2, "only": 1})

        foo = by_name["Foo@nightly"]
        self.assertEqual(foo["base_name"], "Foo")
        self.assertEqual(foo["kind"], "disabled-dir")
        self.assertEqual(foo["active"], [{"name": "Foo", "source": "git"}])
        self.assertTrue(foo["also_active"])

        bar = by_name["Bar"]
        self.assertEqual(bar["version"], "1.2.3")
        self.assertEqual(bar["pack"]["id"], "bar-pack")
        self.assertEqual(bar["active"], [{"name": "BarActive", "source": "manager-registry"}])
        self.assertTrue(bar["also_active"])

        baz = by_name["Baz.disabled"]
        self.assertEqual(baz["base_name"], "Baz")
        self.assertEqual(baz["kind"], "suffix")
        self.assertEqual(baz["active"], [])
        self.assertFalse(baz["also_active"])


if __name__ == "__main__":
    unittest.main()
