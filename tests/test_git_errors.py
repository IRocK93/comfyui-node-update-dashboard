"""Tests for git remote error classification."""

import unittest
from unittest import mock

import checker


class ClassifyGitErrorTests(unittest.TestCase):
    def test_missing_repository_messages(self):
        cases = [
            "remote: Repository not found.\nfatal: repository 'https://github.com/r-vage/ComfyUI_SmartLLM/' not found",
            "ERROR: Repository not found.\nfatal: Could not read from remote repository.",
            "remote: The project you were looking for could not be found or you don't have permission to view it.",
            "fatal: 'https://example.com/nope' does not appear to be a git repository",
            "fatal: unable to access 'https://example.com/x': The requested URL returned error: 404",
        ]
        for text in cases:
            self.assertEqual(checker.classify_git_error(text), "remote-missing", text)

    def test_auth_messages(self):
        cases = [
            "fatal: Authentication failed for 'https://github.com/example/node/'",
            "git@github.com: Permission denied (publickey).\nfatal: Could not read from remote repository.",
            "fatal: could not read Username for 'https://github.com': terminal prompts disabled",
            "fatal: unable to access 'https://example.com/x': The requested URL returned error: 403",
        ]
        for text in cases:
            self.assertEqual(checker.classify_git_error(text), "auth", text)

    def test_network_messages(self):
        cases = [
            ("Timed out after 30s", 124, "remote"),
            ("fatal: unable to access 'https://github.com/x/y/': Could not resolve host: github.com", 128, "remote"),
            ("fatal: unable to access 'https://github.com/x/y/': Failed to connect to github.com port 443", 128, "remote"),
            ("ssh: connect to host github.com port 22: Connection refused", 128, "remote"),
            ("fatal: unable to access 'https://example.com/x': The requested URL returned error: 503", 128, "remote"),
        ]
        for text, rc, stage in cases:
            self.assertEqual(checker.classify_git_error(text, rc, stage), "network", text)

    def test_local_and_unknown_messages(self):
        self.assertEqual(checker.classify_git_error("whatever happened", 1, "local"), "local")
        self.assertEqual(checker.classify_git_error("fatal: some new git message"), "unknown")
        self.assertEqual(checker.classify_git_error(""), "")


class GitErrorKindTests(unittest.TestCase):
    def run_check(self, responses):
        def fake(cmd, timeout=None, network=False):
            key = " ".join(cmd[3:]) if len(cmd) > 3 else " ".join(cmd)
            return responses.get(key, (1, "", "not mocked"))

        with mock.patch.object(checker, "CUSTOM", "/nonexistent-custom-nodes"), \
                mock.patch.object(checker, "run_cmd", side_effect=fake):
            return checker.check_git_node("node")

    def local_ok(self):
        return {
            "status --porcelain=v1 --untracked-files=no -b": (0, "## main...origin/main", ""),
            "diff --name-only HEAD": (0, "", ""),
            "show -s --format=%H%n%cI HEAD": (0, "abc1234full\n2026-01-01T00:00:00+00:00", ""),
            "tag --merged HEAD": (0, "v1.0.0", ""),
            "rev-list --count v1.0.0..HEAD": (0, "0", ""),
            "config --get remote.origin.url": (0, "https://example.com/node.git", ""),
        }

    def test_ls_remote_not_found_sets_remote_missing(self):
        responses = self.local_ok()
        responses["ls-remote --symref https://example.com/node.git HEAD refs/tags/* refs/heads/main"] = (
            128, "",
            "remote: Repository not found.\nfatal: repository 'https://example.com/node.git' not found",
        )
        item = self.run_check(responses)
        self.assertEqual(item["status"], "error")
        self.assertEqual(item["error_kind"], "remote-missing")
        self.assertIn("not found", item["error"])

    def test_ls_remote_timeout_sets_network(self):
        responses = self.local_ok()
        responses["ls-remote --symref https://example.com/node.git HEAD refs/tags/* refs/heads/main"] = (
            124, "", "Timed out after 30s",
        )
        item = self.run_check(responses)
        self.assertEqual(item["status"], "error")
        self.assertEqual(item["error_kind"], "network")

    def test_ls_remote_ssh_auth_sets_auth(self):
        responses = self.local_ok()
        responses["ls-remote --symref https://example.com/node.git HEAD refs/tags/* refs/heads/main"] = (
            128, "",
            "git@github.com: Permission denied (publickey).\nfatal: Could not read from remote repository.",
        )
        item = self.run_check(responses)
        self.assertEqual(item["status"], "error")
        self.assertEqual(item["error_kind"], "auth")

    def test_local_status_failure_sets_local(self):
        item = self.run_check({
            "status --porcelain=v1 --untracked-files=no -b": (128, "", "fatal: not a git repository"),
        })
        self.assertEqual(item["status"], "error")
        self.assertEqual(item["error_kind"], "local")

    def test_no_remote_head_sets_unknown(self):
        responses = self.local_ok()
        responses["ls-remote --symref https://example.com/node.git HEAD refs/tags/* refs/heads/main"] = (0, "", "")
        item = self.run_check(responses)
        self.assertEqual(item["status"], "error")
        self.assertEqual(item["error_kind"], "unknown")


if __name__ == "__main__":
    unittest.main()
