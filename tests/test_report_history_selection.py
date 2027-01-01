"""A selected history batch should remain readable when the current report changes."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lightnovel_selector.application import ApplicationService
from lightnovel_selector.classification import (
    build_classification_plan,
    execute_classification_plan,
    load_classification_report,
)
from lightnovel_selector.constants import REPORT_FILE_NAME
from lightnovel_selector.models import AppSettings
from lightnovel_selector.report_history import archive_classification_report


class ReportSelectionTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.book = self.root / "Demo Vol.01.txt"
        self.book.write_text("one", encoding="utf-8")
        self.report_path = self.root / REPORT_FILE_NAME
        plans = build_classification_plan(self.root, use_network=False)
        execute_classification_plan(plans, report_path=self.report_path)
        with (
            patch("lightnovel_selector.application.load_app_settings", return_value=AppSettings(use_network=False)),
            patch("lightnovel_selector.application.try_save_app_settings"),
        ):
            self.service = ApplicationService()
            self.service.set_folder(str(self.root))

    def test_invalid_current_report_does_not_overwrite_its_valid_archive(self) -> None:
        archive = archive_classification_report(self.report_path)
        assert archive is not None
        archived_bytes = archive.read_bytes()
        damaged = load_classification_report(self.report_path)
        damaged["items"] = None
        self.report_path.write_text(json.dumps(damaged), encoding="utf-8")

        history = self.service.report_history()
        self.assertEqual(archive.read_bytes(), archived_bytes)
        self.assertEqual(history["invalid_count"], 1)
        self.assertEqual(history["reports"][0]["path"], str(archive))
        detail = self.service.report_summary(damaged["execution_id"])
        self.assertEqual(detail["path"], str(archive))
        self.assertEqual(detail["item_count"], 1)

    def test_details_use_the_selected_batch_even_when_a_writer_replaces_latest(self) -> None:
        original = load_classification_report(self.report_path)
        replacement = dict(original, execution_id="f" * 32, items=[])

        def read_during_replacement(path: Path, *, recover_pending: bool) -> dict:
            report = load_classification_report(path, recover_pending=recover_pending)
            self.report_path.write_text(json.dumps(replacement), encoding="utf-8")
            return report

        with patch(
            "lightnovel_selector.report_history.load_classification_report",
            side_effect=read_during_replacement,
        ):
            detail = self.service.report_summary(original["execution_id"])

        self.assertEqual(detail["report_id"], original["execution_id"])
        self.assertEqual(detail["items"][0]["source_path"], str(self.book))

    def test_listed_archive_with_uppercase_extension_can_be_opened(self) -> None:
        archive = archive_classification_report(self.report_path)
        assert archive is not None
        renamed = archive.rename(archive.with_suffix(".JSON"))
        self.report_path.unlink()
        record = self.service.report_history()["reports"][0]
        self.assertEqual(self.service.report_summary(record["report_id"])["path"], str(renamed))
