import unittest
from unittest.mock import patch

from lightnovel_selector.identity import identity_from_filename
from lightnovel_selector.parsing import acceptance_threshold, score_title, title_has_volume
from lightnovel_selector.providers.anilist import AniListProvider


class EnglishVolumeMarkerTests(unittest.TestCase):
    def test_words_in_titles_are_not_roman_volume_markers(self) -> None:
        for title in ("The Book Club", "A Civil War", "A Vivid World", "The Levi", "Demo Vol. IIX"):
            with self.subTest(title=title):
                identity = identity_from_filename(f"{title}.epub")
                self.assertEqual(identity.series_name, title)
                self.assertIsNone(identity.volume_number)
                self.assertFalse(title_has_volume(title, 150))

    def test_real_marker_survives_after_words_resembling_markers(self) -> None:
        for label in ("Vol. IV", "Book 4", "v4", "Ｖｏｌ．Ⅳ"):
            title = f"The Book Club {label}"
            with self.subTest(title=title):
                identity = identity_from_filename(f"{title}.epub")
                self.assertEqual(identity.series_name, "The Book Club")
                self.assertEqual(identity.volume_number, 4)
                self.assertTrue(title_has_volume(title, 4))

    def test_compact_numeric_release_marker(self) -> None:
        identity = identity_from_filename("AstralTravelerVol04.epub")
        self.assertEqual((identity.series_name, identity.volume_number), ("AstralTraveler", 4))


class OnlineTitleMatchingTests(unittest.TestCase):
    def test_provider_declines_short_fragment_in_unrelated_title(self) -> None:
        query = "The Library at the End of the World"
        results = {"data": {"Page": {"media": [{"title": {"english": "A"}}]}}}
        with patch("lightnovel_selector.providers.anilist.http_json", return_value=results):
            self.assertIsNone(AniListProvider().resolve_series(query, timeout=1))

    def test_short_series_can_still_match_an_explicit_volume_or_subtitle(self) -> None:
        for title, series in (("86 Vol. IV", "86"), ("星海纪行 - 初航", "星海纪行"), ("Extra Tales", "Extra Tale")):
            with self.subTest(title=title):
                self.assertGreaterEqual(score_title(title, series), acceptance_threshold(title))
