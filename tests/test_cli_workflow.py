from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lightnovel_selector.constants import REPORT_FILE_NAME
from lightnovel_selector.report_history import (
    archive_classification_report,
    list_classification_reports,
    resolve_classification_report,
)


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

    def test_separate_cli_batches_can_be_undone_from_history(self) -> None:
        arguments = (str(self.library), "--no-network", "--quiet")
        first = self.invoke(*arguments)
        self.assertEqual(first.returncode, 0, first.stderr)
        report = self.library / REPORT_FILE_NAME
        first_id = json.loads(report.read_text(encoding="utf-8"))["execution_id"]
        second_source = self.library / "另一个系列 第2卷.txt"
        second_source.write_text("独立批次", encoding="utf-8")
        second = self.invoke(*arguments)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(list_classification_reports(self.library)["total_count"], 2)
        archive = resolve_classification_report(self.library, first_id)
        undo = self.invoke("--undo-report", str(archive))
        self.assertEqual(undo.returncode, 0, undo.stderr)
        self.assertTrue(self.source.is_file())
        self.assertFalse(second_source.exists())
        self.assertTrue(
            next(
                item for item in list_classification_reports(self.library)["reports"] if item["report_id"] == first_id
            )["undo_completed"]
        )

    def test_undo_updates_both_latest_report_and_its_archive(self) -> None:
        result = self.invoke(str(self.library), "--no-network")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = self.library / REPORT_FILE_NAME
        archive = archive_classification_report(report)
        assert archive is not None
        result = self.invoke("--undo-report", str(archive))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.source.is_file())
        updated = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(updated["undo_summary"], {"restored": 1, "skipped": 0})
        self.assertEqual(json.loads(archive.read_text(encoding="utf-8")), updated)
        repeated = self.invoke("--undo-report", str(report))
        self.assertEqual(repeated.returncode, 0, repeated.stderr)
        self.assertEqual(json.loads(report.read_text(encoding="utf-8")), updated)

    def test_unavailable_archive_preserves_previous_report_and_new_source(self) -> None:
        report = self.library / REPORT_FILE_NAME
        first = self.invoke(str(self.library), "--no-network")
        self.assertEqual(first.returncode, 0, first.stderr)
        original = report.read_bytes()
        archive = archive_classification_report(report)
        assert archive is not None
        archive.unlink()
        archive.parent.rmdir()
        archive.parent.write_text("路径被占用", encoding="utf-8")
        new_source = self.library / "新书 第1卷.txt"
        new_source.write_text("新书", encoding="utf-8")
        result = self.invoke(str(self.library), "--no-network")
        self.assertEqual(result.returncode, 1)
        self.assertIn("历史", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(original, report.read_bytes())
        self.assertTrue(new_source.is_file())
