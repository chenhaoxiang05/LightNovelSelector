from lightnovel_selector.provider_reliability import ProviderReliabilityController, ProviderReliabilityPolicy


def test_refresh_moves_a_miss_behind_older_entries_when_full():
    now = 0.0
    controller = ProviderReliabilityController(
        ProviderReliabilityPolicy(minimum_interval_seconds=0, maximum_negative_entries=2, negative_cache_seconds=5),
        monotonic=lambda: now,
    )
    controller.record_no_result("demo", "series", "first")
    now += 1
    controller.record_no_result("demo", "series", "second")
    now += 1
    controller.record_no_result("demo", "series", "first")
    now += 1
    controller.record_no_result("demo", "series", "third")

    assert controller.before_call("demo", "series", "second").allowed
    assert controller.before_call("demo", "series", "first").availability == "negative_cache"
    now = 7
    assert controller.before_call("demo", "series", "first").allowed
    assert controller.before_call("demo", "series", "third").availability == "negative_cache"
