"""Tests for the review and safety fact checks (standard library only).

Run with:
    python -m unittest discover -s tests
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import checker  # noqa: E402
import server  # noqa: E402


def make_ctx(**over):
    ctx = {
        "name": "TestNode",
        "branch": "main",
        "local_head": "a" * 40,
        "remote_head": "b" * 40,
        "changed_files": ["nodes.py", "README.md"],
        "changed_files_all": ["nodes.py", "README.md", "extra.py"],
        "changed_files_total": 3,
        "changed_files_omitted": 0,
        "commits": ["b123456 Add feature"],
        "commit_count": 1,
        "commits_omitted": 0,
        "stat": " nodes.py | 2 +-",
        "stat_truncated": False,
        "diff": "diff --git a/nodes.py b/nodes.py\n+print(1)\n",
        "diff_truncated": False,
        "diff_files_included": ["nodes.py", "README.md", "extra.py"],
        "diff_files_omitted": [],
        "dirty_files": [],
        "untracked_files": [],
        "untracked_files_total": 0,
        "local_diff": "",
        "local_diff_truncated": False,
        "base_is_ancestor": True,
        "fast_forward": True,
        "local_commits_ahead": 0,
    }
    ctx.update(over)
    return ctx


class ClauseStripTests(unittest.TestCase):
    def test_local_advice_kept(self):
        cases = [
            "Back up your local files before you update.",
            "Review your local modifications before updating.",
            "To avoid losing local changes, save them first.",
            "Commit or stash uncommitted changes before updating.",
            "There are no uncommitted local changes.",
            "The update overwrites local work, so back it up first.",
        ]
        for text in cases:
            out, removed = server.strip_false_local_claims(text)
            self.assertTrue(out.strip(), text)
        out, removed = server.strip_false_local_claims(
            "The update overwrites local work, so back it up first."
        )
        self.assertTrue(removed)
        self.assertIn("back it up", out.lower())

    def test_local_false_claims_removed(self):
        cases = [
            "Local changes exist in nodes.py.",
            "The update overwrites local changes.",
            "The update also changes local files and conflicts with your edits.",
            "Your uncommitted changes will be lost.",
            "Local changes were made that match upstream.",
        ]
        for text in cases:
            out, removed = server.strip_false_local_claims(text)
            self.assertTrue(removed, text)
            self.assertEqual(out, "", text)

    def test_safety_advice_kept(self):
        none = {"static_findings": [], "dependency_vulnerabilities": []}
        for text in [
            "Use subprocess with shell=False.",
            "The subprocess call should use a list of arguments, not shell=True.",
            "Verify that torch.load uses weights_only=True.",
            "Replace eval with ast.literal_eval.",
            "Check for raw IP URLs in the code.",
            "Do not assume the node is safe.",
        ]:
            out, ri, rs = server.strip_unsupported_safety_claims(text, none)
            self.assertFalse(ri, text)
            self.assertFalse(rs, text)
            self.assertTrue(out.strip(), text)

    def test_safety_false_claims_removed(self):
        none = {"static_findings": [], "dependency_vulnerabilities": []}
        for text in [
            "The node has no eval() but uses pickle.",
            "The subprocess call is dangerous.",
            "It could allow arbitrary code execution.",
            "The node is safe.",
        ]:
            out, ri, rs = server.strip_unsupported_safety_claims(text, none)
            self.assertTrue(ri or rs, text)

    def test_safety_real_finding_kept(self):
        result = {
            "static_findings": [{"issue": "subprocess"}],
            "dependency_vulnerabilities": [],
        }
        out, ri, rs = server.strip_unsupported_safety_claims(
            "The subprocess call in nodes.py runs a command.", result
        )
        self.assertFalse(ri)
        self.assertIn("subprocess", out)


class FitDiffTests(unittest.TestCase):
    def test_keeps_whole_files(self):
        diff = (
            "diff --git a/a.py b/a.py\n" + "+" + "x" * 40 + "\n"
            "diff --git a/b.py b/b.py\n" + "+" + "y" * 40 + "\n"
        )
        text, inc, om = checker.fit_diff_to_limit(diff, 200)
        self.assertEqual(inc, ["a.py", "b.py"])
        self.assertEqual(om, [])

    def test_omitted_files_and_cut_first(self):
        diff = (
            "diff --git a/a.py b/a.py\n" + "+" + "x" * 80 + "\n"
            "diff --git a/b.py b/b.py\n" + "+" + "y" * 80 + "\n"
        )
        text, inc, om = checker.fit_diff_to_limit(diff, 100)
        self.assertIn("file diff truncated", text)
        self.assertEqual(inc, ["a.py"])
        self.assertEqual(om, ["b.py"])


class ReviewFactsTests(unittest.TestCase):
    def test_clean_facts(self):
        facts = server.review_facts(make_ctx())
        text = "\n".join(facts)
        self.assertIn("Incoming upstream commits: 1", text)
        self.assertIn("Commit: b123456 Add feature", text)
        self.assertIn("Fast-forward: yes", text)
        self.assertIn("Tracked uncommitted local files: none", text)
        self.assertIn("Untracked local files: none", text)
        self.assertIn("Overlap between local files and the update: none", text)

    def test_dirty_and_untracked_overlap(self):
        ctx = make_ctx(
            dirty_files=["nodes.py"],
            untracked_files=["README.md"],
            untracked_files_total=1,
        )
        comp = server.review_computed(ctx)
        self.assertTrue(comp["has_local_changes"])
        self.assertEqual(comp["overwritten_files"], ["nodes.py", "README.md"])
        text = "\n".join(server.review_facts(ctx))
        self.assertIn("Overlap: the update also changes these local files: nodes.py, README.md", text)
        self.assertIn("not in dirty_files", text)

    def test_diverged_facts(self):
        ctx = make_ctx(fast_forward=False, base_is_ancestor=False, local_commits_ahead=2)
        text = "\n".join(server.review_facts(ctx))
        self.assertIn("Fast-forward: no", text)
        self.assertIn("2 commit(s)", text)

    def test_truncated_diff_facts(self):
        ctx = make_ctx(diff_truncated=True, diff_files_included=["nodes.py"], diff_files_omitted=["extra.py"])
        text = "\n".join(server.review_facts(ctx))
        self.assertIn("Diff omitted for 1 file(s): extra.py", text)


class ApplyReviewFactsTests(unittest.TestCase):
    def test_clean_update_kept(self):
        parsed = {
            "summary": "Updates nodes.py.",
            "changes": ["nodes.py adds a print."],
            "risk": "low",
            "risk_reason": "Small change.",
            "recommendation": "update",
            "reason": "Updates nodes.py with a small fix.",
            "conflicts": "No local changes.",
            "evidence": ["nodes.py", "commit b123456"],
            "limits": "None.",
        }
        out = server.apply_review_facts(parsed, make_ctx())
        self.assertEqual(out["recommendation"], "update")
        self.assertEqual(out["recommendation_text"], server.UPDATE_RECOMMENDATION)
        self.assertEqual(out["local_changed_files"], [])
        self.assertEqual(out["overwritten_files"], [])
        self.assertTrue(out["parsed_ok"])
        self.assertEqual(out["validation_notes"], [])
        self.assertIn("No files will be overwritten", out["conflicts"])

    def test_overlap_forces_review(self):
        parsed = {"recommendation": "update", "reason": "Safe to update.", "summary": "x"}
        out = server.apply_review_facts(parsed, make_ctx(dirty_files=["nodes.py"]))
        self.assertEqual(out["recommendation"], "review")
        self.assertEqual(out["overwritten_files"], ["nodes.py"])
        self.assertIn("nodes.py", out["local_changed_files"])
        self.assertTrue(any("recommendation changed to review" in n for n in out["validation_notes"]))

    def test_untracked_overlap_forces_review(self):
        parsed = {"recommendation": "update", "reason": "Safe.", "summary": "x"}
        ctx = make_ctx(untracked_files=["nodes.py"], untracked_files_total=1)
        out = server.apply_review_facts(parsed, ctx)
        self.assertEqual(out["recommendation"], "review")
        self.assertEqual(out["overwritten_files"], ["nodes.py"])

    def test_diverged_forces_review(self):
        parsed = {"recommendation": "update", "reason": "Safe.", "summary": "x"}
        ctx = make_ctx(fast_forward=False, base_is_ancestor=False, local_commits_ahead=2)
        out = server.apply_review_facts(parsed, ctx)
        self.assertEqual(out["recommendation"], "review")
        self.assertTrue(any("not fast-forward" in n for n in out["validation_notes"]))

    def test_false_local_claim_skip_becomes_review(self):
        parsed = {
            "summary": "Update.",
            "recommendation": "skip",
            "reason": "Local changes exist in nodes.py.",
            "conflicts": "Local files conflict.",
        }
        out = server.apply_review_facts(parsed, make_ctx())
        self.assertEqual(out["recommendation"], "review")
        self.assertNotIn("Local changes exist", out["reason"])
        self.assertTrue(any("local-change claim" in n for n in out["validation_notes"]))

    def test_true_local_claims_kept_when_local_exists(self):
        parsed = {
            "summary": "Updates nodes.py.",
            "recommendation": "review",
            "reason": "The update overwrites local changes in nodes.py.",
            "conflicts": "Local changes exist in nodes.py.",
            "limits": "The local diff is truncated.",
        }
        out = server.apply_review_facts(parsed, make_ctx(dirty_files=["nodes.py"]))
        self.assertIn("overwrites local changes", out["reason"])
        self.assertIn("Local changes exist in nodes.py", out["conflicts"])
        self.assertIn("local diff is truncated", out["limits"])
        self.assertFalse(
            any("removed local-change" in n for n in out["validation_notes"]),
            out["validation_notes"],
        )
        self.assertEqual(out["recommendation"], "review")

    def test_advice_kept_without_local_changes(self):
        parsed = {
            "summary": "Update.",
            "recommendation": "update",
            "reason": "Back up local files before you update.",
        }
        out = server.apply_review_facts(parsed, make_ctx())
        self.assertIn("Back up local files", out["reason"])
        self.assertEqual(out["recommendation"], "update")

    def test_unknown_file_evidence_dropped_and_noted(self):
        parsed = {
            "summary": "Updates nodes.py and missing.py.",
            "recommendation": "update",
            "reason": "nodes.py changes.",
            "evidence": ["nodes.py changes", "missing.py calls eval"],
        }
        out = server.apply_review_facts(parsed, make_ctx())
        self.assertEqual(out["evidence"], ["nodes.py changes"])
        notes = " ".join(out["validation_notes"])
        self.assertIn("removed AI evidence", notes)
        self.assertIn("missing.py", notes)
        self.assertIn("names files that are not in the change set", notes)

    def test_parse_failure_falls_back_to_review(self):
        out = server.apply_review_facts({}, make_ctx(), parsed_ok=False)
        self.assertFalse(out["parsed_ok"])
        self.assertEqual(out["recommendation"], "review")
        self.assertIn("could not be parsed", out["summary"])
        self.assertTrue(any("not valid JSON" in n for n in out["validation_notes"]))

    def test_changes_string_becomes_list(self):
        out = server.apply_review_facts(
            {"summary": "x", "recommendation": "review", "changes": "nodes.py fix"},
            make_ctx(),
        )
        self.assertEqual(out["changes"], ["nodes.py fix"])

    def test_truncated_diff_note(self):
        ctx = make_ctx(
            diff_truncated=True,
            diff_files_included=["nodes.py"],
            diff_files_omitted=["extra.py"],
        )
        out = server.apply_review_facts(
            {"summary": "x", "recommendation": "review"}, ctx
        )
        notes = " ".join(out["validation_notes"])
        self.assertIn("cut at 8,000 characters", notes)
        self.assertIn("extra.py", notes)


class SafetyGroundingTests(unittest.TestCase):
    def test_no_findings_disclaimer_and_false_claim(self):
        result = {
            "static_findings": [],
            "dependency_vulnerabilities": [],
            "complete": True,
            "status": "ok",
            "static_files_scanned": 2,
            "packages_total": 0,
        }
        facts = server.safety_facts(result)
        self.assertTrue(any("Verdict: no pattern match" in f for f in facts))
        text = server.apply_safety_facts(result, "The node uses eval and is safe.")
        self.assertNotIn("uses eval", text)
        self.assertIn("not proof", text.lower())

    def test_real_finding_kept(self):
        result = {
            "static_findings": [{"file": "nodes.py", "line": 5, "issue": "subprocess", "snippet": "subprocess.run(x)"}],
            "dependency_vulnerabilities": [],
            "complete": True,
            "status": "warning",
            "static_files_scanned": 1,
            "packages_total": 0,
        }
        text = server.apply_safety_facts(
            result, "The subprocess call in nodes.py:5 runs a command. This scan is basic and not proof of safety."
        )
        self.assertIn("subprocess call", text)


if __name__ == "__main__":
    unittest.main()
