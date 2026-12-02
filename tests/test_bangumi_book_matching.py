from unittest.mock import patch

from lightnovel_selector.providers import BangumiProvider


def resolve(names: list[str]):
    items = [{"type": 1, "name": name, "platform": "小说"} for name in names]
    with patch("lightnovel_selector.providers.bangumi.bangumi_search_items", return_value=items):
        return BangumiProvider().resolve_book("青空物语 第3卷", series_name="青空物语", timeout=1)


def test_same_volume_from_an_unrelated_series_is_rejected():
    assert resolve(["星舰远征 第3卷"]) is None


def test_different_volume_of_the_right_series_is_rejected():
    assert resolve(["青空物语 第4卷"]) is None


def test_series_level_result_survives_an_unrelated_exact_volume():
    metadata = resolve(["星舰远征 第3卷", "青空物语"])
    assert metadata is not None
    assert metadata.title == "青空物语"


def test_correct_series_and_volume_wins_over_series_level_metadata():
    metadata = resolve(["青空物语", "青空物语 第3卷"])
    assert metadata is not None
    assert metadata.title == "青空物语 第3卷"
