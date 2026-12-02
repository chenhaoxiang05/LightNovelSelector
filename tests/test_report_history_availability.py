"""History browsing must keep the current batch accessible when its archive is unavailable."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lightnovel_selector.application import ApplicationService
from lightnovel_selector.classification import build_classification_plan, execute_classification_plan
from lightnovel_selector.classification_recovery import library_write_lease
from lightnovel_selector.constants import REPORT_FILE_NAME, REPORT_HISTORY_ROOT_DIR_NAME
from lightnovel_selector.models import AppSettings
from lightnovel_selector.report_history import classification_report_history_directory


class HistoryAvailabilityTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        (self.root / "Demo Vol.01.txt").write_text("book", encoding="utf-8")
        self.report_path = self.root / REPORT_FILE_NAME
        plans = build_classification_plan(self.root, use_network=False)
        execute_classification_plan(plans, report_path=self.report_path)
        with (
            patch("lightnovel_selector.application.load_app_settings", return_value=AppSettings(use_network=False)),
            patch("lightnovel_selector.application.try_save_app_settings"),
        ):
            self.service = ApplicationService()
            self.service.set_folder(str(self.root))

    def test_current_report_survives_unavailable_archive(self) -> None:
        occupied = self.root / REPORT_HISTORY_ROOT_DIR_NAME
        occupied.write_bytes(b"occupied")

        history = self.service.report_history()

        self.assertEqual(history["total_count"], 1)
        self.assertTrue(history["reports"][0]["can_undo"])
        self.assertTrue(history["reports"][0]["is_latest"])
        self.assertIn("历史", history["warning"])
        self.assertEqual(occupied.read_bytes(), b"occupied")

    def test_history_waits_to_archive_until_writer_releases_library(self) -> None:
        with library_write_lease(self.root):
            pending = self.service.report_history()
            self.assertEqual(pending["total_count"], 1)
            self.assertIsNone(classification_report_history_directory(self.root))

        completed = self.service.report_history()
        self.assertIsNone(completed["warning"])
        archive = classification_report_history_directory(self.root)
        self.assertIsNotNone(archive)
        assert archive is not None
        self.assertEqual(len(list(archive.glob("*.json"))), 1)
