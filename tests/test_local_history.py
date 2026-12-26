"""Tests for local notes/lists and the short check history (stdlib only)."""

import concurrent.futures
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import checker  # noqa: E402
import server  # noqa: E402


def make_run(at, items, counts=None, manual=None):
    return {
        "generated_at": at,
        "duration_seconds": 2.5,
        "git": {
            "counts": counts or {},
            "items": items,
        },
        "manual": {
            "counts": {},
            "items": manual or [],
        },
    }


def git_item(name, status, head="a" * 40):
    return {"name": name, "status": status, "dirty": False, "local_head": head}


def manual_item(name, version_state, version="1.0.0", latest="1.2.0", matched=True):
    return {
        "name": name,
        "matched": matched,
        "version_state": version_state,
        "local": {"version": version},
        "pack": {"version": latest} if matched else None,
    }


class LocalCleanTests(unittest.TestCase):
    def test_clean_notes(self):
        out = checker.clean_notes({
            "GoodNode": "  custom fix applied  ",
            "": "x",
            "../bad": "x",
            "LongNode": "x" * (checker.LOCAL_NOTE_MAX + 400),
            "Off": "",
        })
        self.assertEqual(out["GoodNode"], "custom fix applied")
        self.assertEqual(len(out["LongNode"]), checker.LOCAL_NOTE_MAX)
        self.assertNotIn("", out)
        self.assertNotIn("../bad", out)
        self.assertNotIn("Off", out)

    def test_clean_ignored_and_pins(self):
        self.assertEqual(
            checker.clean_ignored(["A", "A", "", "a/b", 5, "B"]),
            ["A", "5", "B"],
        )
        pins = checker.clean_pins({
            "A": {"commit": "b" * 40, "at": "2026-01-01"},
            "B": {"commit": "", "version": "1.2.3"},
            "C": {},
            "../D": {"commit": "x"},
        })
        self.assertEqual(set(pins), {"A", "B"})
        self.assertEqual(pins["A"], {"commit": "b" * 40, "version": ""})
        self.assertEqual(pins["B"], {"commit": "", "version": "1.2.3"})

    def test_manager_registry_folder_is_listed_with_manual(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = os.path.join(tmp, "custom_nodes")
            os.makedirs(os.path.join(custom, "RegNode"))
            os.makedirs(os.path.join(custom, "ManNode"))
            with open(os.path.join(custom, "RegNode", ".tracking"), "w", encoding="utf-8") as f:
                f.write("__init__.py\n")
            with open(os.path.join(custom, "RegNode", "pyproject.toml"), "w", encoding="utf-8") as f:
                f.write('[project]\nname = "regnode"\nversion = "1.0.0"\n')
            for attr, value in (
                ("CUSTOM", custom),
                ("DATA", tmp),
                ("MANAGER_HISTORY", os.path.join(tmp, "none")),
                ("MANAGER_CACHE", os.path.join(tmp, "none")),
                ("LATEST", os.path.join(tmp, "latest.json")),
                ("PREV", os.path.join(tmp, "prev.json")),
            ):
                self.addCleanup(setattr, checker, attr, getattr(checker, attr))
                setattr(checker, attr, value)
            result = checker.check_all()
            items = {x["name"]: x for x in result["manual"]["items"]}
            self.assertEqual(sorted(items), ["ManNode", "RegNode"])
            self.assertEqual(items["RegNode"]["source"], "manager-registry")
            self.assertEqual(items["ManNode"]["source"], "manual")
            self.assertEqual(result["totals"]["manager_registry"], 1)
            self.assertEqual(result["totals"]["manual"], 1)
            self.assertEqual(result["manual"]["counts"]["total"], 2)

    def test_local_payload_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.notes_paths(tmp):
                checker.save_local_config({
                    "notes": {"A": "note"},
                    "ignored": ["B"],
                    "pins": {"A": {"commit": "abc", "version": ""}},
                })
                with open(checker.CONFIG, encoding="utf-8") as f:
                    saved_cfg = json.load(f)
                self.assertNotIn("notes", saved_cfg)
                self.assertEqual(saved_cfg["ignored"], ["B"])
                with open(checker.NOTES, encoding="utf-8") as f:
                    saved_notes = json.load(f)
                self.assertEqual(saved_notes["version"], 1)
                self.assertEqual(saved_notes["notes"], {"A": "note"})
                payload = server.local_payload(checker.load_config())
                self.assertEqual(payload["notes"], {"A": "note"})
                self.assertEqual(payload["ignored"], ["B"])
                self.assertEqual(payload["pins"]["A"]["commit"], "abc")

    def test_notes_move_out_of_old_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.notes_paths(tmp):
                with open(checker.CONFIG, "w", encoding="utf-8") as f:
                    json.dump({"data_dir": "", "notes": {"Old": "keep me"}, "ignored": ["X"]}, f)
                self.assertEqual(checker.load_notes(), {"Old": "keep me"})
                self.assertTrue(os.path.isfile(checker.NOTES))
                self.assertEqual(checker.load_notes(), {"Old": "keep me"})
                with open(checker.CONFIG, encoding="utf-8") as f:
                    cfg = json.load(f)
                self.assertNotIn("notes", cfg)
                self.assertEqual(cfg["ignored"], ["X"])

    @staticmethod
    def notes_paths(tmp):
        class Paths:
            def __enter__(self_inner):
                self_inner.saved = (checker.CONFIG, checker.NOTES_DIR, checker.NOTES)
                checker.CONFIG = os.path.join(tmp, "config.json")
                checker.NOTES_DIR = os.path.join(tmp, "data", "notes")
                checker.NOTES = os.path.join(checker.NOTES_DIR, "notes.json")
                self_inner.tmp = tmp
                return self_inner

            def __exit__(self_inner, *exc):
                checker.CONFIG, checker.NOTES_DIR, checker.NOTES = self_inner.saved
        return Paths()


class QuietHandler(server.Handler):
    def log_message(self, fmt, *args):  # noqa: A003
        pass


class LocalApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.orig_config = checker.CONFIG
        checker.CONFIG = os.path.join(self.tmp.name, "config.json")
        self.addCleanup(setattr, checker, "CONFIG", self.orig_config)
        self.orig_notes = (checker.NOTES_DIR, checker.NOTES)
        checker.NOTES_DIR = os.path.join(self.tmp.name, "data", "notes")
        checker.NOTES = os.path.join(checker.NOTES_DIR, "notes.json")
        self.addCleanup(lambda: setattr(checker, "NOTES_DIR", self.orig_notes[0]))
        self.addCleanup(lambda: setattr(checker, "NOTES", self.orig_notes[1]))
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        server.SERVER_STATE["stopped"] = False
        self.addCleanup(lambda: server.SERVER_STATE.update(stopped=False))
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def request_json(self, path, body=None):
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            url, data=data, headers={"Content-Type": "application/json"},
            method="POST" if body is not None else "GET",
        )
        with urllib.request.urlopen(req, timeout=5) as res:
            return json.load(res)

    def test_shutdown_and_start_keep_page_available(self):
        stopped = self.request_json("/api/shutdown", {})
        self.assertTrue(stopped["stopped"])
        self.assertTrue(self.request_json("/api/status")["stopped"])
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.request_json("/api/settings")
        self.assertEqual(cm.exception.code, 503)
        started = self.request_json("/api/start", {})
        self.assertTrue(started["started"])
        self.assertFalse(self.request_json("/api/status")["stopped"])
        self.assertIn("data_dir", self.request_json("/api/settings"))

    def test_local_toggles_save_and_next_refresh_keeps_them(self):
        saved = self.request_json("/api/local", {
            "ignored": ["IgnoredNode"],
            "pins": {"ManualNode": {"commit": "", "version": "1.0.0"}},
        })
        self.assertEqual(saved["ignored"], ["IgnoredNode"])
        self.assertEqual(saved["pins"]["ManualNode"], {"commit": "", "version": "1.0.0"})

        # The next refresh writes latest.json and history.json. Local toggles must stay saved.
        orig = (checker.LATEST, checker.PREV, checker.HISTORY)
        try:
            checker.LATEST = os.path.join(self.tmp.name, "latest.json")
            checker.PREV = os.path.join(self.tmp.name, "latest.prev.json")
            checker.HISTORY = os.path.join(self.tmp.name, "history.json")
            checker.save_result(make_run(
                "2026-01-01T10:00:00+00:00",
                [git_item("IgnoredNode", "up-to-date")],
                manual=[manual_item("ManualNode", "older")],
            ))
        finally:
            checker.LATEST, checker.PREV, checker.HISTORY = orig

        after = self.request_json("/api/local")
        self.assertEqual(after["ignored"], ["IgnoredNode"])
        self.assertEqual(after["pins"], {"ManualNode": {"commit": "", "version": "1.0.0"}})
        self.assertEqual(checker.load_config()["ignored"], ["IgnoredNode"])

    def test_local_toggle_saves_do_not_drop_each_other(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            ignore_save = ex.submit(self.request_json, "/api/local", {"ignored": ["IgnoredNode"]})
            pin_save = ex.submit(self.request_json, "/api/local", {
                "pins": {"ManualNode": {"commit": "", "version": "2.0.0"}},
            })
            ignore_save.result()
            pin_save.result()
        after = self.request_json("/api/local")
        self.assertEqual(after["ignored"], ["IgnoredNode"])
        self.assertEqual(after["pins"], {"ManualNode": {"commit": "", "version": "2.0.0"}})


class HistoryTests(unittest.TestCase):
    def test_history_run_is_small(self):
        result = make_run("2026-01-01T10:00:00+00:00", [git_item("A", "update-available")],
                          {"update-available": 1})
        run = checker.history_run(result)
        self.assertEqual(run["at"], "2026-01-01T10:00:00+00:00")
        self.assertEqual(run["git"]["A"]["status"], "update-available")
        self.assertEqual(run["git_counts"]["update-available"], 1)
        self.assertNotIn("path", run["git"]["A"])

    def test_waiting_days_and_errors(self):
        runs = [
            checker.history_run(make_run(
                "2026-01-01T10:00:00+00:00",
                [git_item("Wait", "update-available"), git_item("Bad", "error")],
            )),
            checker.history_run(make_run(
                "2026-01-03T10:00:00+00:00",
                [git_item("Wait", "update-available"), git_item("Bad", "error")],
            )),
            checker.history_run(make_run(
                "2026-01-06T10:00:00+00:00",
                [git_item("Wait", "update-available"), git_item("Bad", "up-to-date")],
            )),
        ]
        summary = checker.summarize_history({"version": 1, "runs": runs})
        self.assertEqual(summary["total_runs"], 3)
        wait = summary["nodes"]["Wait"]
        self.assertEqual(wait["waiting_since"], "2026-01-01T10:00:00+00:00")
        self.assertEqual(wait["waiting_days"], 5.0)
        self.assertEqual(summary["nodes"]["Bad"]["error_count"], 2)
        self.assertEqual(summary["nodes"]["Bad"]["last_error_at"], "2026-01-03T10:00:00+00:00")
        self.assertEqual(len(summary["runs"]), 3)

    def test_updated_events(self):
        runs = [
            checker.history_run(make_run(
                "2026-01-01T10:00:00+00:00",
                [git_item("A", "update-available", "a" * 40)],
            )),
            checker.history_run(make_run(
                "2026-01-02T10:00:00+00:00",
                [git_item("A", "up-to-date", "b" * 40)],
            )),
        ]
        summary = checker.summarize_history({"version": 1, "runs": runs})
        self.assertEqual(len(summary["updated"]), 1)
        ev = summary["updated"][0]
        self.assertEqual(ev["name"], "A")
        self.assertEqual(ev["to"], "up-to-date")
        self.assertEqual(ev["old_head"], "a" * 40)
        self.assertEqual(ev["new_head"], "b" * 40)
        self.assertEqual(summary["nodes"]["A"]["waiting_days"], 0)

    def test_waiting_resets_when_update_was_applied(self):
        runs = [
            checker.history_run(make_run(
                "2026-01-01T10:00:00+00:00",
                [git_item("A", "update-available")],
            )),
            checker.history_run(make_run(
                "2026-01-02T10:00:00+00:00",
                [git_item("A", "up-to-date")],
            )),
            checker.history_run(make_run(
                "2026-01-05T10:00:00+00:00",
                [git_item("A", "update-available")],
            )),
        ]
        summary = checker.summarize_history({"version": 1, "runs": runs})
        self.assertEqual(summary["nodes"]["A"]["waiting_since"], "2026-01-05T10:00:00+00:00")
        self.assertEqual(summary["nodes"]["A"]["waiting_days"], 0)

    def test_empty_history(self):
        summary = checker.summarize_history(None)
        self.assertEqual(summary["total_runs"], 0)
        self.assertEqual(summary["nodes"], {})
        self.assertEqual(summary["runs"], [])

    def test_unchanged_check_is_not_added(self):
        old = checker.HISTORY
        try:
            target = os.path.join(ROOT, "data", "_test_history.json")
            checker.HISTORY = target
            if os.path.exists(target):
                os.remove(target)
            data = checker.append_history(make_run(
                "2026-01-01T10:00:00+00:00",
                [git_item("A", "update-available")],
                manual=[manual_item("M", "older")],
            ))
            self.assertEqual(len(data["runs"]), 1)
            # Same node status and manual version: no new record.
            data = checker.append_history(make_run(
                "2026-01-02T10:00:00+00:00",
                [git_item("A", "update-available")],
                manual=[manual_item("M", "older")],
            ), data)
            self.assertEqual(len(data["runs"]), 1)
            self.assertEqual(data["last_check_at"], "2026-01-02T10:00:00+00:00")
            # A manual version change adds a record.
            data = checker.append_history(make_run(
                "2026-01-03T10:00:00+00:00",
                [git_item("A", "update-available")],
                manual=[manual_item("M", "same", "1.2.0", "1.2.0")],
            ), data)
            self.assertEqual(len(data["runs"]), 2)
            # A git status change adds a record.
            data = checker.append_history(make_run(
                "2026-01-04T10:00:00+00:00",
                [git_item("A", "up-to-date")],
                manual=[manual_item("M", "same", "1.2.0", "1.2.0")],
            ), data)
            self.assertEqual(len(data["runs"]), 3)
            saved = checker.load_history()
            self.assertEqual(len(saved["runs"]), 3)
            self.assertEqual(saved["last_check_at"], "2026-01-04T10:00:00+00:00")
            logger = checker.summarize_history(saved)
            self.assertEqual(logger["total_runs"], 3)
            os.remove(target)
        finally:
            checker.HISTORY = old
            if os.path.exists(os.path.join(ROOT, "data", "_test_history.json")):
                os.remove(os.path.join(ROOT, "data", "_test_history.json"))

    def test_waiting_days_use_last_check_time(self):
        runs = [
            checker.history_run(make_run(
                "2026-01-01T10:00:00+00:00", [git_item("Wait", "update-available")],
            )),
            checker.history_run(make_run(
                "2026-01-02T10:00:00+00:00", [git_item("Wait", "update-available")],
            )),
        ]
        history = {"version": 1, "runs": runs[:1], "last_check_at": "2026-01-06T10:00:00+00:00"}
        summary = checker.summarize_history(history)
        self.assertEqual(summary["total_runs"], 1)
        self.assertEqual(summary["nodes"]["Wait"]["waiting_since"], "2026-01-01T10:00:00+00:00")
        self.assertEqual(summary["nodes"]["Wait"]["waiting_days"], 5.0)

    def test_manual_in_history_run(self):
        result = make_run(
            "2026-01-01T10:00:00+00:00",
            [],
            manual=[manual_item("ManualA", "older", "1.0.0", "1.2.0")],
        )
        run = checker.history_run(result)
        self.assertEqual(run["manual"]["ManualA"], {
            "matched": True, "version_state": "older", "version": "1.0.0", "latest": "1.2.0",
        })

    def test_manual_waiting_updated_and_changes(self):
        runs = [
            checker.history_run(make_run(
                "2026-01-01T10:00:00+00:00", [],
                manual=[
                    manual_item("WaitManual", "older", "1.0.0", "1.2.0"),
                    manual_item("FixManual", "older", "1.0.0", "1.2.0"),
                    manual_item("GainMatch", "unknown", "2.0.0", "", matched=False),
                ],
            )),
            checker.history_run(make_run(
                "2026-01-04T10:00:00+00:00", [],
                manual=[
                    manual_item("WaitManual", "older", "1.0.0", "1.2.0"),
                    manual_item("FixManual", "same", "1.2.0", "1.2.0"),
                    manual_item("GainMatch", "same", "2.0.0", "2.0.0", matched=True),
                ],
            )),
        ]
        summary = checker.summarize_history({"version": 1, "runs": runs})
        wait = summary["manual"]["WaitManual"]
        self.assertEqual(wait["version_state"], "older")
        self.assertEqual(wait["waiting_since"], "2026-01-01T10:00:00+00:00")
        self.assertEqual(wait["waiting_days"], 3.0)
        self.assertEqual(wait["version"], "1.0.0")
        self.assertEqual(wait["latest"], "1.2.0")

        updated = [u for u in summary["updated"] if u["kind"] == "manual"]
        self.assertEqual(len(updated), 1)
        self.assertEqual(updated[0]["name"], "FixManual")
        self.assertEqual(updated[0]["from"], "older")
        self.assertEqual(updated[0]["to"], "same")
        self.assertEqual(updated[0]["old_version"], "1.0.0")
        self.assertEqual(updated[0]["new_version"], "1.2.0")

        changes = summary["manual_changes"]
        self.assertTrue(any(c["name"] == "FixManual" and c["field"] == "version" for c in changes))
        self.assertTrue(any(
            c["name"] == "GainMatch" and c["field"] == "match"
            and c["from"] == "unmatched" and c["to"] == "matched"
            for c in changes
        ))
        self.assertEqual(summary["runs"][0]["manual_nodes"], 3)

    def test_old_runs_without_manual_data(self):
        runs = [
            {"at": "2026-01-01T10:00:00+00:00", "git": {"A": {"status": "update-available"}}},
            checker.history_run(make_run(
                "2026-01-02T10:00:00+00:00", [git_item("A", "update-available")],
                manual=[manual_item("M", "older")],
            )),
        ]
        summary = checker.summarize_history({"version": 1, "runs": runs})
        self.assertEqual(summary["manual"]["M"]["waiting_days"], 0)
        self.assertEqual(summary["nodes"]["A"]["waiting_days"], 1.0)
        self.assertEqual(summary["updated"], [])
        self.assertEqual(summary["manual_changes"], [])
        self.assertEqual(summary["runs"][-1]["manual_nodes"], 0)
        self.assertEqual(summary["runs"][0]["manual_nodes"], 1)

    def test_history_cap(self):
        data = {"version": 1, "runs": [], "last_check_at": ""}
        old = checker.HISTORY
        try:
            target = os.path.join(ROOT, "data", "_test_history.json")
            checker.HISTORY = target
            for i in range(checker.HISTORY_MAX_RUNS + 5):
                status = "up-to-date" if i % 2 == 0 else "update-available"
                data = checker.append_history(
                    make_run(f"2026-01-01T10:00:{i % 60:02d}+00:00", [git_item("A", status)]),
                    data,
                )
            saved = checker.load_history()
            self.assertEqual(len(saved["runs"]), checker.HISTORY_MAX_RUNS)
            self.assertEqual(len(data["runs"]), checker.HISTORY_MAX_RUNS)
            os.remove(target)
        finally:
            checker.HISTORY = old
            if os.path.exists(os.path.join(ROOT, "data", "_test_history.json")):
                os.remove(os.path.join(ROOT, "data", "_test_history.json"))


if __name__ == "__main__":
    unittest.main()
