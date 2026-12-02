from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lightnovel_selector.constants import REPORT_FILE_NAME


class CommandLineWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name)
        self.library = base / "书库"
        self.library.mkdir()
        self.environment = {**os.environ, "LOCALAPPDATA": str(base / "settings"), "PYTHONUTF8": "1"}
        self.source = self.library / "青空物语 第1卷.txt"
        self.source.write_text("样本", encoding="utf-8")

    def invoke(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(Path(__file__).resolve().parents[1] / "lightnovel_classifier.py"), *arguments],
            capture_output=True,
            encoding="utf-8",
            env=self.environment,
            check=False,
        )

    def test_repeated_run_preserves_last_undoable_report(self) -> None:
        report = self.library / REPORT_FILE_NAME
        arguments = (str(self.library), "--no-network", "--quiet")
        first = self.invoke(*arguments)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertFalse(self.source.exists())
        original = report.read_bytes()
        for options in ((), ("--recursive",)):
            with self.subTest(options=options):
                repeated = self.invoke(*arguments, *options)
                self.assertEqual(repeated.returncode, 0, repeated.stderr)
                self.assertEqual(report.read_bytes(), original)
        undo = self.invoke("--undo-report", str(report))
        self.assertEqual(undo.returncode, 0, undo.stderr)
        self.assertEqual(self.source.read_text(encoding="utf-8"), "样本")

    def test_dry_run_with_undo_cannot_move_files(self) -> None:
        applied = self.invoke(str(self.library), "--no-network")
        self.assertEqual(applied.returncode, 0, applied.stderr)
        report = self.library / REPORT_FILE_NAME
        original = report.read_bytes()
        result = self.invoke("--dry-run", "--undo-report", str(report))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("--dry-run", result.stderr)
        self.assertIn("--undo-report", result.stderr)
        self.assertFalse(self.source.exists())
        self.assertEqual(report.read_bytes(), original)
