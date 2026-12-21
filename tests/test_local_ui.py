"""Run the Node UI logic tests with the Python test suite (stdlib only)."""

import os
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class LocalUiTests(unittest.TestCase):
    def test_local_ui(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js is not installed.")
        test_file = os.path.join(ROOT, "tests", "test_local_ui.mjs")
        result = subprocess.run(
            [node, "--test", test_file],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + "\n" + result.stderr)


if __name__ == "__main__":
    unittest.main()
