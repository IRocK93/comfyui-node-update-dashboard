"""Tests for Comfy Registry pack and version status checks."""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import checker  # noqa: E402


class PackStatusTests(unittest.TestCase):
    def test_pack_summary_includes_latest_version_status(self):
        out = checker.pack_summary({
            "id": "demo", "name": "Demo", "status": "NodeStatusActive",
            "latest_version": {
                "version": "2.0.0", "status": "NodeVersionStatusFlagged",
                "deprecated": True, "createdAt": "2026-01-01T00:00:00Z",
            },
        })
        self.assertEqual(out["latest_status"], "NodeVersionStatusFlagged")
        self.assertTrue(out["latest_deprecated"])

    def test_fetch_version_status_strips_v_prefix(self):
        urls = []

        def fake_get(url, max_bytes, timeout=None):
            urls.append(url)
            return b'{"status":"NodeVersionStatusFlagged","deprecated":true}'

        with mock.patch.object(checker, "_registry_get", side_effect=fake_get):
            out = checker.fetch_registry_version_status("Demo-Pack", "v1.2.3")
        self.assertEqual(out, {"status": "NodeVersionStatusFlagged", "deprecated": True})
        self.assertTrue(urls[0].endswith("/nodes/Demo-Pack/versions/1.2.3"))

    def test_fetch_version_status_returns_none_on_error(self):
        with mock.patch.object(checker, "_registry_get", side_effect=OSError("no network")):
            self.assertIsNone(checker.fetch_registry_version_status("demo", "1.0.0"))
        with mock.patch.object(checker, "_registry_get", return_value=b"{}"):
            self.assertIsNone(checker.fetch_registry_version_status("demo", "1.0.0"))

    def test_apply_sets_status_from_cache_and_fetches_only_other_versions(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        latest = os.path.join(tmp.name, "latest.json")

        def pack(pid, version, latest_status, deprecated=False):
            return {
                "id": pid, "name": pid, "version": version,
                "status": "NodeStatusActive", "repository": "",
                "latest_status": latest_status, "latest_deprecated": deprecated,
            }

        git_items = [
            {
                "name": "GitNode", "local_tag": "2.0.0",
                "registry": {"pack": pack("pack-a", "2.0.0", "NodeVersionStatusFlagged")},
            },
            {"name": "NoPack", "local_tag": "", "registry": None},
        ]
        manual_items = [
            {
                "name": "ManualNode", "matched": True, "source": "manager-registry",
                "local": {"version": "1.0.0"},
                "pack": pack("pack-b", "1.1.0", "NodeVersionStatusActive"),
            },
            {"name": "Unmatched", "matched": False, "local": {"version": ""}, "pack": None},
        ]
        calls = []
        phases = []

        def fake_fetch(pid, version):
            calls.append((pid, version))
            return {"status": "NodeVersionStatusPending", "deprecated": True}

        with mock.patch.object(checker, "LATEST", latest), \
                mock.patch.object(checker, "fetch_registry_version_status", side_effect=fake_fetch):
            checker.apply_registry_status(
                git_items, manual_items,
                progress=lambda phase, done, total: phases.append((phase, done, total)),
            )
            self.assertEqual(calls, [("pack-b", "1.0.0")])
            git_rs = git_items[0]["registry_status"]
            self.assertEqual(git_rs["installed_status"], "NodeVersionStatusFlagged")
            self.assertEqual(git_rs["latest_status"], "NodeVersionStatusFlagged")
            self.assertIsNone(git_items[1]["registry_status"])
            man_rs = manual_items[0]["registry_status"]
            self.assertEqual(man_rs["installed_version"], "1.0.0")
            self.assertEqual(man_rs["installed_status"], "NodeVersionStatusPending")
            self.assertTrue(man_rs["installed_deprecated"])
            self.assertIsNone(manual_items[1]["registry_status"])
            self.assertIn(("status", 0, 1), phases)
            self.assertIn(("status", 1, 1), phases)

            with open(latest.replace("latest.json", "registry_status_cache.json"), encoding="utf-8") as f:
                cache = json.load(f)
            self.assertIn("pack-b@1.0.0", cache)

            # A second run uses the saved cache and makes no network call.
            manual_items[0]["registry_status"] = None
            with mock.patch.object(checker, "fetch_registry_version_status",
                                   side_effect=AssertionError("must not fetch")):
                checker.apply_registry_status(git_items, manual_items)
            self.assertEqual(manual_items[0]["registry_status"]["installed_status"],
                             "NodeVersionStatusPending")

    def test_failed_lookup_leaves_installed_status_empty(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        latest = os.path.join(tmp.name, "latest.json")
        manual_items = [{
            "name": "ManualNode", "matched": True, "source": "manager-registry",
            "local": {"version": "1.0.0"},
            "pack": {
                "id": "pack-c", "name": "Pack C", "version": "1.1.0",
                "status": "NodeStatusActive", "repository": "",
                "latest_status": "NodeVersionStatusActive", "latest_deprecated": False,
            },
        }]
        with mock.patch.object(checker, "LATEST", latest), \
                mock.patch.object(checker, "fetch_registry_version_status", return_value=None):
            checker.apply_registry_status([], manual_items)
        rs = manual_items[0]["registry_status"]
        self.assertEqual(rs["installed_status"], "")
        self.assertFalse(rs["installed_deprecated"])
        cache_path = latest.replace("latest.json", "registry_status_cache.json")
        with open(cache_path, encoding="utf-8") as f:
            cache = json.load(f)
        self.assertTrue(cache["pack-c@1.0.0"]["failed"])
        # The failed answer is kept for 1 hour, so a second run does not call again.
        with mock.patch.object(checker, "LATEST", latest), \
                mock.patch.object(checker, "fetch_registry_version_status",
                                 side_effect=AssertionError("must not fetch")):
            checker.apply_registry_status([], manual_items)
        self.assertEqual(manual_items[0]["registry_status"]["installed_status"], "")


if __name__ == "__main__":
    unittest.main()
