"""Ejercita la entrada pública sin usar un servidor Zimbra."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "zimbra_mailbox_restore.py"


class CliHelpTests(unittest.TestCase):
    def test_help_lists_real_arguments_without_creating_files(self):
        options = {
            "init": ("--operation", "--backup-dir", "--source-backup-id"),
            "inspect": ("--backup-dir", "--output"),
            "plan": ("--messages", "--components", "--environment"),
            "precheck": ("--plan-sha256", "--checkpoint-id"),
            "restore": ("--precheck-report", "--confirmation", "--defer-uncertain"),
            "status": ("--operation", "--plan", "--plan-sha256", "--journal"),
            "resume": ("--operation", "--journal", "--precheck-report", "--defer-uncertain", "--account"),
            "fix": ("--dry-run", "--apply"),
            "verify": ("--journal", "--output"),
            "reconcile": ("--journal", "--output"),
            "rollback-plan": ("--checkpoint-id", "--output"),
        }
        with tempfile.TemporaryDirectory() as directory:
            for phase, flags in options.items():
                with self.subTest(phase=phase):
                    result = subprocess.run(
                        [sys.executable, "-B", str(CLI), phase, "--help"],
                        cwd=directory, capture_output=True, encoding="utf-8",
                        env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=15,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    for flag in flags:
                        self.assertIn(flag, result.stdout)
            self.assertEqual(list(Path(directory).iterdir()), [])
