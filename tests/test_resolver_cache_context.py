from pathlib import Path
from unittest.mock import patch

from lightnovel_selector import (
    BangumiProvider,
    BookMetadata,
    PersistentMetadataCache,
    ProviderReliabilityController,
    ProviderReliabilityPolicy,
    ResolveResult,
    SeriesResolver,
)


def test_offline_series_fallback_keeps_each_file_identity(tmp_path: Path) -> None:
    resolver = SeriesResolver(use_network=False, persistent_cache=PersistentMetadataCache(tmp_path / "cache.json"))
    first = resolver.resolve("青空物语 第1卷.epub")
    second = resolver.resolve("青空物语 第2卷.epub")
    assert second.series_name == first.series_name == "青空物语"
    assert second.identity.volume_number == 2
    assert second.metadata_title == "青空物语 第2卷"


def test_provider_recovery_replaces_local_fallback_after_cooldown(tmp_path: Path) -> None:
    now = 1.0
    controller = ProviderReliabilityController(
        ProviderReliabilityPolicy(minimum_interval_seconds=0), monotonic=lambda: now
    )
    provider = BangumiProvider()
    resolver = SeriesResolver(
        persistent_cache=PersistentMetadataCache(tmp_path / "cache.json"), providers=[provider], reliability=controller
    )
    success = ResolveResult(series_name="青空物语", confidence=1.0)
    with patch.object(provider, "resolve_series", side_effect=[TimeoutError("timeout"), success]) as request:
        assert resolver.resolve("青空物语 第1卷.epub").source == "本地规则（联网失败）"
        assert resolver.resolve("青空物语 第2卷.epub").source == "本地规则（联网失败）"
        assert request.call_count == 1
        now += controller.policy.failure_cooldown_seconds
        assert resolver.resolve("青空物语 第3卷.epub").source == "Bangumi"
        assert resolver.resolve("青空物语 第4卷.epub").source == "Bangumi"
        assert request.call_count == 2


def test_book_cache_preserves_series_hint_in_memory_and_on_disk(tmp_path: Path) -> None:
    path = tmp_path / "cache.json"
    provider = BangumiProvider()
    controller = ProviderReliabilityController(ProviderReliabilityPolicy(minimum_interval_seconds=0))
    resolver = SeriesResolver(
        persistent_cache=PersistentMetadataCache(path), providers=[provider], reliability=controller
    )
    with patch.object(
        provider,
        "resolve_book",
        side_effect=[BookMetadata(title="青空物语 第2卷"), BookMetadata(title="夜之航路 第2卷")],
    ) as request:
        for series in ("青空物语", "夜之航路"):
            metadata = resolver.resolve_book_metadata_for_query("第2卷", series_name=series)
            assert metadata is not None and metadata.title == f"{series} 第2卷"
        restored = SeriesResolver(persistent_cache=PersistentMetadataCache(path), providers=[provider])
        for series in ("青空物语", "夜之航路"):
            metadata = restored.resolve_book_metadata_for_query("第2卷", series_name=series)
            assert metadata is not None and metadata.title == f"{series} 第2卷"
        assert request.call_count == 2


def test_book_miss_does_not_block_another_series_hint(tmp_path: Path) -> None:
    provider = BangumiProvider()
    controller = ProviderReliabilityController(ProviderReliabilityPolicy(minimum_interval_seconds=0))
    resolver = SeriesResolver(
        persistent_cache=PersistentMetadataCache(tmp_path / "cache.json"), providers=[provider], reliability=controller
    )
    with patch.object(provider, "resolve_book", side_effect=[None, BookMetadata(title="青空物语 第2卷")]) as request:
        assert resolver.resolve_book_metadata_for_query("第2卷", series_name="未知系列") is None
        assert resolver.resolve_book_metadata_for_query("第2卷", series_name="未知系列") is None
        metadata = resolver.resolve_book_metadata_for_query("第2卷", series_name="青空物语")
        assert metadata is not None and metadata.title == "青空物语 第2卷"
        assert request.call_count == 2
