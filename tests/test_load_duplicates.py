"""Tests for load failures from ComfyUI logs and duplicate installs."""

import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import checker  # noqa: E402


SAMPLE_LOG = """\
[INFO] Load custom nodes.
[WARNING] Cannot import C:\\ComfyUI\\custom_nodes\\BrokenNode module for custom nodes: No module named 'foo'
[WARNING] Cannot import C:\\ComfyUI\\custom_nodes\\MissingDep module for custom nodes: No module named 'bar'
[INFO]    0.1 seconds (IMPORT FAILED): C:\\ComfyUI\\custom_nodes\\BrokenNode
[INFO]    0.0 seconds (IMPORT FAILED): C:\\ComfyUI\\custom_nodes\\MissingDep
[INFO]    0.2 seconds (IMPORT FAILED): /opt/ComfyUI/custom_nodes/UnixNode
[INFO]    0.3 seconds (IMPORT FAILED): C:\\Other\\not_nodes\\Ignored
"""


def git_item(name="GitNode", remote="", pack=None):
    return {
        "name": name, "remote": remote, "local_tag": "", "local_commit": "aaaaaaa",
        "registry": {"pack": pack} if pack else None,
    }


def manual_item(name="ManualNode", source="manual", pack=None, local=None):
    return {
        "name": name, "source": source, "pack": pack,
        "local": local or {"version": "1.0.0", "repository": ""},
    }


class LoadFailureParseTests(unittest.TestCase):
    def test_parse_cannot_import_and_import_failed(self):
        found = checker.parse_load_failure_text(SAMPLE_LOG)
        self.assertEqual(found, {
            "BrokenNode": "No module named 'foo'",
            "MissingDep": "No module named 'bar'",
            "UnixNode": "",
        })

    def test_cannot_import_without_reason_has_empty_reason(self):
        log = "[WARNING] Cannot import C:\\ComfyUI\\custom_nodes\\ErrNode module for custom nodes:\n"
        self.assertEqual(checker.parse_load_failure_text(log), {"ErrNode": ""})

    def test_repeated_lines_keep_one_entry_with_reason(self):
        found = checker.parse_load_failure_text(SAMPLE_LOG + SAMPLE_LOG)
        self.assertEqual(list(found), ["BrokenNode", "MissingDep", "UnixNode"])
        self.assertEqual(found["BrokenNode"], "No module named 'foo'")

    def test_log_folder_name(self):
        self.assertEqual(checker._log_folder_name("C:\\x\\custom_nodes\\NodeA"), "NodeA")
        self.assertEqual(checker._log_folder_name("/opt/ComfyUI/custom_nodes/NodeB"), "NodeB")
        self.assertEqual(checker._log_folder_name("C:\\x\\other\\NodeC"), "")

    def test_find_comfy_log_picks_newest(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = os.path.join(tmp, "comfyui.log_2026-01-01.log")
            new = os.path.join(tmp, "comfyui.log")
            for path, stamp, text in ((old, 1000, "old"), (new, 2000, "new")):
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
                os.utime(path, (stamp, stamp))
            candidates = [os.path.join(tmp, "missing"), tmp]
            with mock.patch.object(checker, "comfy_log_candidates", return_value=candidates):
                path, mtime = checker.find_comfy_log()
        self.assertEqual(path, new)
        self.assertEqual(int(mtime), 2000)

    def test_log_dir_candidate_from_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"COMFYUI_LOG_DIR": tmp}):
                self.assertIn(tmp, checker.comfy_log_candidates())


class LoadFailuresTests(unittest.TestCase):
    def test_load_failures_keeps_only_active_nodes(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "comfyui.log")
            with open(log, "w", encoding="utf-8") as f:
                f.write(SAMPLE_LOG)
            with mock.patch.object(checker, "find_comfy_log",
                                   return_value=(log, os.path.getmtime(log))):
                out = checker.load_failures({
                    "BrokenNode": "git",
                    "MissingDep": "manager-registry",
                    "UnixNode": "manual",
                    "NotInLog": "manual",
                })
        self.assertEqual(out["log_file"], log)
        self.assertTrue(out["log_mtime"])
        by_name = {x["name"]: x for x in out["items"]}
        self.assertEqual(sorted(by_name), ["BrokenNode", "MissingDep", "UnixNode"])
        self.assertEqual(by_name["BrokenNode"],
                         {"name": "BrokenNode", "source": "git", "reason": "No module named 'foo'"})
        self.assertEqual(by_name["MissingDep"]["source"], "manager-registry")
        self.assertEqual(by_name["UnixNode"]["source"], "manual")

    def test_load_failures_without_log(self):
        with mock.patch.object(checker, "find_comfy_log", return_value=("", 0.0)):
            out = checker.load_failures({"Node": "git"})
        self.assertEqual(out, {"log_file": "", "log_dir": "", "log_mtime": "", "items": []})


class DuplicateTests(unittest.TestCase):
    def test_same_repository_different_url_forms(self):
        git = git_item("GitCopy", remote="git@github.com:Owner/Repo.git")
        mgr = manual_item(
            "ManagerCopy", source="manager-registry",
            pack={"id": "pack-b", "name": "Pack B", "repository": "https://github.com/owner/repo/"},
        )
        other = manual_item("Other", local={"version": "1", "repository": "https://github.com/x/y"})
        out = checker.find_duplicates([git], [mgr, other])
        self.assertEqual(len(out["groups"]), 1)
        group = out["groups"][0]
        self.assertEqual([f["name"] for f in group["folders"]], ["GitCopy", "ManagerCopy"])
        self.assertEqual(group["match_on"], [{"type": "repo", "value": "https://github.com/owner/repo"}])
        self.assertEqual(group["folders"][0]["repository"], "https://github.com/owner/repo")

    def test_same_pack_id_and_three_folder_chain(self):
        pack_a = {"id": "pack-a", "name": "Pack A", "repository": "https://github.com/owner/a"}
        pack_b = {"id": "pack-b", "name": "Pack B", "repository": "https://github.com/owner/b"}
        a = manual_item("A", pack=pack_a)
        b = manual_item("B", pack=pack_a, local={"version": "1.0.0", "repository": "https://github.com/owner/B"})
        c = git_item("C", remote="https://github.com/OWNER/B.git", pack=pack_b)
        out = checker.find_duplicates([c], [a, b])
        self.assertEqual(len(out["groups"]), 1)
        group = out["groups"][0]
        self.assertEqual([f["name"] for f in group["folders"]], ["A", "B", "C"])
        self.assertEqual([(m["type"], m["value"]) for m in group["match_on"]], [
            ("pack", "pack-a"),
            ("repo", "https://github.com/owner/a"),
            ("repo", "https://github.com/owner/b"),
        ])

    def test_no_duplicates(self):
        git = git_item("A", remote="https://github.com/owner/a")
        man = manual_item("B", local={"version": "1", "repository": "https://github.com/owner/b"})
        self.assertEqual(checker.find_duplicates([git], [man]), {"groups": []})


class CheckAllIntegrationTests(unittest.TestCase):
    def test_check_all_adds_load_failures_and_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = os.path.join(tmp, "custom_nodes")
            for name in ("FolderA", "FolderB", "LoadFail"):
                os.makedirs(os.path.join(custom, name))
            for name in ("FolderA", "FolderB"):
                with open(os.path.join(custom, name, "pyproject.toml"), "w",
                          encoding="utf-8", newline="\n") as f:
                    f.write(
                        "[project]\nname = \"" + name.lower() + "\"\nversion = \"1.0.0\"\n"
                        "[project.urls]\nRepository = \"https://github.com/owner/shared.git\"\n"
                    )
            with open(os.path.join(custom, "LoadFail", ".tracking"), "w", encoding="utf-8") as f:
                f.write("__init__.py\n")
            log = os.path.join(tmp, "comfyui.log")
            with open(log, "w", encoding="utf-8") as f:
                f.write(
                    "[WARNING] Cannot import " + os.path.join(custom, "LoadFail")
                    + " module for custom nodes: No module named 'demo'\n"
                )
            patches = {
                "CUSTOM": custom, "DATA": tmp,
                "MANAGER_HISTORY": os.path.join(tmp, "none-history"),
                "MANAGER_CACHE": os.path.join(tmp, "none-cache"),
                "LATEST": os.path.join(tmp, "latest.json"),
                "PREV": os.path.join(tmp, "prev.json"),
            }
            with mock.patch.multiple(checker, **patches), \
                    mock.patch.object(checker, "find_comfy_log",
                                      return_value=(log, os.path.getmtime(log))):
                result = checker.check_all()

        failed = result["load_failures"]
        self.assertEqual(len(failed["items"]), 1)
        self.assertEqual(failed["items"][0],
                         {"name": "LoadFail", "source": "manager-registry", "reason": "No module named 'demo'"})
        dups = result["duplicates"]
        self.assertEqual(len(dups["groups"]), 1)
        self.assertEqual([f["name"] for f in dups["groups"][0]["folders"]], ["FolderA", "FolderB"])
        self.assertEqual(dups["groups"][0]["match_on"][0]["type"], "repo")
        self.assertEqual(result["manual"]["items"][0]["edit_overlap"], {"files": [], "total": 0})


if __name__ == "__main__":
    unittest.main()
