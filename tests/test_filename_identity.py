import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lightnovel_selector.classification import build_classification_plan
from lightnovel_selector.parsing import weak_file_name_query


class VolumeOnlyFilenameTests(unittest.TestCase):
    def test_local_title_supplies_missing_series_without_online_lookup(self) -> None:
        for filename in ("第08卷.txt", "Ｖｏｌ．０８.txt", "Book VIII.txt"):
            with self.subTest(filename=filename), TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                (root / filename).write_text("蓝海日记 第八卷", encoding="utf-8")
                with patch("lightnovel_selector.metadata.SeriesResolver._resolve_with_network") as network:
                    network.return_value = None
                    plan = build_classification_plan(root, use_network=True)[0]
                self.assertEqual(plan.series_name, "蓝海日记")
                self.assertEqual(plan.identity.volume_number, 8)
                self.assertEqual(plan.resolver_source, "本地内容提示")
                self.assertIsNone(plan.network_query)
                network.assert_not_called()

    def test_volume_without_content_keeps_the_whole_label(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "第08卷.pdf").touch()
            plan = build_classification_plan(root, use_network=False)[0]
            self.assertEqual(plan.series_name, "第08卷")
            self.assertEqual(plan.identity.volume_number, 8)

    def test_volume_labels_embedded_in_real_titles_remain_searchable(self) -> None:
        for filename in ("Book Club.txt", "Room 008.txt", "海岸日记 第08卷.txt", "Astral Vol.08.txt"):
            with self.subTest(filename=filename):
                self.assertFalse(weak_file_name_query(filename))


class BracketedSeriesTitleTests(unittest.TestCase):
    def test_distinct_series_titles_keep_bracketed_words(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            for subtitle in ("Discovered Worlds", "Nightcrawler", "Novelty"):
                (root / f"Chronicles [{subtitle}] Vol.01.txt").write_text(subtitle, encoding="utf-8")
            plans = build_classification_plan(root, use_network=False)
            self.assertEqual(
                {plan.target_dir.name for plan in plans},
                {"Chronicles [Discovered Worlds]", "Chronicles [Nightcrawler]", "Chronicles [Novelty]"},
            )

    def test_release_labels_remain_removable(self) -> None:
        with TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            for tag in ("Retail EPUB3", "整理插图版", "WEB-DL", "WebNovel", "OCR-PDF"):
                (root / f"[{tag}] Chronicles Vol.02.txt").write_text(tag, encoding="utf-8")
            plans = build_classification_plan(root, use_network=False)
            self.assertEqual({plan.target_dir.name for plan in plans}, {"Chronicles"})
