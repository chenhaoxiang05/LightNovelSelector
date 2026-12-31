from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lightnovel_selector.models import BookIdentity
from lightnovel_selector.scan_cache import FileSnapshot, LocalFileAnalysis, PersistentScanCache


class ScanCachePersistenceTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "scan-cache.json"
        self.cache = PersistentScanCache(self.path)

    def remember(self, index: int) -> None:
        name = f'海与星✨ "{index}"'
        with patch("lightnovel_selector.scan_cache.time.time", return_value=float(index)):
            self.cache.remember_local_analysis(
                Path(f"{index}.txt"),
                FileSnapshot(100, 1, 1, 1, index),
                LocalFileAnalysis(BookIdentity(name, name), name, False),
            )

    def test_utf8_byte_budget_keeps_newest_prefix_including_exact_fit(self) -> None:
        self.remember(3)
        self.remember(2)
        self.assertIsNone(self.cache.flush())
        exact = self.path.stat().st_size
        for limit, expected in [(exact, ["file:1:3", "file:1:2"]), (exact - 1, ["file:1:3"])]:
            with self.subTest(limit=limit), patch("lightnovel_selector.scan_cache.SCAN_CACHE_MAX_BYTES", limit):
                self.remember(1)
                self.assertIsNone(self.cache.flush())
                self.assertLessEqual(self.path.stat().st_size, limit)
                self.assertEqual(list(json.loads(self.path.read_bytes())["entries"]), expected)
                self.assertEqual(self.cache.stats.entries, len(expected))
                reopened = PersistentScanCache(self.path)
                self.assertEqual(reopened.stats.entries, len(expected))
                hit = reopened.get_local_analysis(Path("3.txt"), FileSnapshot(100, 1, 1, 1, 3))
                self.assertEqual(hit.identity_query if hit else None, '海与星✨ "3"')

    def test_escaped_surrogate_in_file_name_is_round_trippable(self) -> None:
        name = "book-\udcff.txt"
        snapshot = FileSnapshot(100, 2, 2, 1, 2)
        analysis = LocalFileAnalysis(BookIdentity("海", "海"), "海", True)
        self.cache.remember_local_analysis(Path(name), snapshot, analysis)
        self.assertIsNone(self.cache.flush())
        self.assertEqual(PersistentScanCache(self.path).get_local_analysis(Path(name), snapshot), analysis)

    def test_entry_limit_retains_most_recent_even_when_inserted_first(self) -> None:
        for index in (3, 1, 2):
            self.remember(index)
        with patch("lightnovel_selector.scan_cache.SCAN_CACHE_MAX_ENTRIES", 2):
            self.assertIsNone(self.cache.flush())
        self.assertEqual(list(json.loads(self.path.read_bytes())["entries"]), ["file:1:3", "file:1:2"])

    def test_failed_replace_preserves_previous_cache_and_allows_retry(self) -> None:
        self.remember(1)
        self.cache.flush()
        original = self.path.read_bytes()
        self.remember(2)
        with patch("lightnovel_selector.storage.os.replace", side_effect=OSError("busy")):
            self.assertIsInstance(self.cache.flush(), OSError)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.assertIsNone(self.cache.flush())
        self.assertIsNone(self.cache.stats.write_warning)
        self.assertEqual(PersistentScanCache(self.path).stats.entries, 2)

    def test_invalid_timestamp_only_discards_affected_entry(self) -> None:
        self.remember(1)
        self.remember(2)
        self.cache.flush()
        raw = json.loads(self.path.read_bytes())
        raw["entries"]["file:1:1"]["last_used_at"] = 10**400
        self.path.write_text(json.dumps(raw), encoding="utf-8")
        reopened = PersistentScanCache(self.path)
        self.assertEqual(reopened.stats.entries, 1)
        self.assertIsNone(reopened.flush())
        self.assertEqual(list(json.loads(self.path.read_bytes())["entries"]), ["file:1:2"])

    def test_tiny_budget_does_not_replace_good_cache_with_oversized_file(self) -> None:
        self.remember(1)
        self.cache.flush()
        original = self.path.read_bytes()
        self.remember(2)
        with patch("lightnovel_selector.scan_cache.SCAN_CACHE_MAX_BYTES", 1):
            self.assertIsInstance(self.cache.flush(), OSError)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(self.cache.stats.entries, 2)
