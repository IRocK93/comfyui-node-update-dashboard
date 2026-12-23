import unittest
from unittest import mock

import checker


class SemverTagTests(unittest.TestCase):
    def test_semver_key_accepts_common_tags(self):
        self.assertEqual(checker.semver_key("v1.2.3"), (1, 2, 3))
        self.assertEqual(checker.semver_key("1.2.3"), (1, 2, 3))
        self.assertEqual(checker.semver_key("V2.0"), (2, 0, 0))

    def test_semver_key_ignores_other_names(self):
        for tag in ("v1.2.3-beta", "1.2.3+build", "latest", "release-1", "", None):
            self.assertIsNone(checker.semver_key(tag), tag)

    def test_best_semver_tag_picks_highest(self):
        tags = ["v0.3.0", "v0.10.0", "v0.9.9", "v0.10.0-alpha", "nightly"]
        self.assertEqual(checker.best_semver_tag(tags), "v0.10.0")

    def test_best_semver_tag_returns_empty_without_versions(self):
        self.assertEqual(checker.best_semver_tag(["main", "v1.0.0-rc1"]), "")

    def test_best_semver_tag_ignores_non_version_tags(self):
        self.assertEqual(checker.best_semver_tag(["backup", "v0.9.0", "nightly"]), "v0.9.0")

    def test_parse_ls_remote_ignores_tag_lines(self):
        out = (
            "ref: refs/heads/main\tHEAD\n"
            "abc123\tHEAD\n"
            "abc123\trefs/heads/main\n"
            "111111\trefs/tags/v1.0.0\n"
        )
        self.assertEqual(checker.parse_ls_remote(out), ("abc123", "refs/heads/main", {"main": "abc123"}))

    def test_parse_ls_remote_tags_skips_peeled_lines(self):
        out = (
            "ref: refs/heads/main\tHEAD\n"
            "abc123\tHEAD\n"
            "abc123\trefs/heads/main\n"
            "111111\trefs/tags/v1.0.0\n"
            "222222\trefs/tags/v1.1.0\n"
            "333333\trefs/tags/v1.1.0^{}\n"
        )
        self.assertEqual(checker.parse_ls_remote_tags(out), ["v1.0.0", "v1.1.0"])

    def test_compare_tags(self):
        self.assertEqual(checker.compare_tags("v1.0.0", "v1.1.0"), "behind")
        self.assertEqual(checker.compare_tags("v1.2.0", "v1.1.9"), "ahead")
        self.assertEqual(checker.compare_tags("v1.1.0", "1.1.0"), "same")
        self.assertEqual(checker.compare_tags("", "v1.1.0"), "")
        self.assertEqual(checker.compare_tags("v1.0.0", ""), "")


class GitTagCheckTests(unittest.TestCase):
    def run_check(self, responses):
        """Run check_git_node with a fake run_cmd. Return the item and the commands."""
        calls = []

        def fake(cmd, timeout=None, network=False):
            calls.append(cmd)
            key = " ".join(cmd[3:]) if len(cmd) > 3 else " ".join(cmd)
            return responses.get(key, (1, "", "not mocked"))

        with mock.patch.object(checker, "CUSTOM", "/nonexistent-custom-nodes"), \
                mock.patch.object(checker, "run_cmd", side_effect=fake):
            item = checker.check_git_node("node")
        return item, calls

    def test_up_to_date_on_old_tag_is_flagged_behind(self):
        remote = (
            "ref: refs/heads/main\tHEAD\n"
            "abc1234\tHEAD\n"
            "abc1234\trefs/heads/main\n"
            "1111111\trefs/tags/v1.0.0\n"
            "2222222\trefs/tags/v1.2.0\n"
        )
        item, calls = self.run_check({
            "status --porcelain=v1 --untracked-files=no -b": (0, "## main...origin/main", ""),
            "diff --name-only HEAD": (0, "", ""),
            "show -s --format=%H%n%cI HEAD": (0, "abc1234\n2026-01-01T00:00:00+00:00", ""),
            "tag --merged HEAD": (0, "v0.9.0\nv1.0.0", ""),
            "rev-list --count v1.0.0..HEAD": (0, "0", ""),
            "config --get remote.origin.url": (0, "https://example.com/node.git", ""),
            "ls-remote --symref https://example.com/node.git HEAD refs/tags/* refs/heads/main": (0, remote, ""),
        })
        self.assertEqual(item["status"], "up-to-date")
        self.assertEqual(item["local_tag"], "v1.0.0")
        self.assertEqual(item["remote_tag"], "v1.2.0")
        self.assertEqual(item["tag_status"], "behind")
        self.assertTrue(any("refs/tags/*" in c for c in calls))

    def test_counts_commits_after_local_tag(self):
        remote = (
            "abc1234\tHEAD\n"
            "9999999\trefs/tags/v2.0.0\n"
        )
        item, _ = self.run_check({
            "status --porcelain=v1 --untracked-files=no -b": (0, "## main...origin/main", ""),
            "diff --name-only HEAD": (0, "", ""),
            "show -s --format=%H%n%cI HEAD": (0, "def9999full\n2026-01-01T00:00:00+00:00", ""),
            "tag --merged HEAD": (0, "v1.0.0\nbackup", ""),
            "rev-list --count v1.0.0..HEAD": (0, "3", ""),
            "config --get remote.origin.url": (0, "https://example.com/node.git", ""),
            "ls-remote --symref https://example.com/node.git HEAD refs/tags/* refs/heads/main": (0, remote, ""),
        })
        self.assertEqual(item["local_tag"], "v1.0.0")
        self.assertEqual(item["local_tag_distance"], 3)
        self.assertEqual(item["remote_tag"], "v2.0.0")
        self.assertEqual(item["tag_status"], "behind")

    def test_no_remote_keeps_empty_tag_fields(self):
        item, _ = self.run_check({
            "status --porcelain=v1 --untracked-files=no -b": (0, "## main", ""),
            "diff --name-only HEAD": (0, "", ""),
            "show -s --format=%H%n%cI HEAD": (0, "abc1234full\n2026-01-01T00:00:00+00:00", ""),
            "tag --merged HEAD": (0, "v1.0.0", ""),
        })
        self.assertEqual(item["status"], "no-remote")
        self.assertEqual(item["local_tag"], "v1.0.0")
        self.assertEqual(item["local_tag_distance"], 0)
        self.assertEqual(item["remote_tag"], "")
        self.assertEqual(item["tag_status"], "")

    def test_tag_error_keeps_empty_tag_fields(self):
        remote = (
            "ref: refs/heads/main\tHEAD\n"
            "abc1234\tHEAD\n"
        )
        item, _ = self.run_check({
            "status --porcelain=v1 --untracked-files=no -b": (0, "## main...origin/main", ""),
            "diff --name-only HEAD": (0, "", ""),
            "show -s --format=%H%n%cI HEAD": (0, "abc1234full\n2026-01-01T00:00:00+00:00", ""),
            "tag --merged HEAD": (1, "", "git tag failed"),
            "config --get remote.origin.url": (0, "https://example.com/node.git", ""),
            "ls-remote --symref https://example.com/node.git HEAD refs/tags/* refs/heads/main": (0, remote, ""),
        })
        self.assertEqual(item["local_tag"], "")
        self.assertEqual(item["remote_tag"], "")
        self.assertEqual(item["tag_status"], "")


if __name__ == "__main__":
    unittest.main()
