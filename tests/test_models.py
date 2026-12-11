"""Pure model tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from custom_components.baby_daybook.api import parse_timestamp
from custom_components.baby_daybook.models import Activity, ActivityType, BabyData


def _ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
MIDNIGHT = datetime(2026, 12, 1, 0, 0, tzinfo=UTC)


def _baby(*docs: dict) -> BabyData:
    baby = BabyData(uid="b", name="Ada")
    baby.types = {t.uid: t for t in (ActivityType.from_doc({"_id": "sleeping", "title": ""}),)}
    for d in docs:
        a = Activity.from_doc({"_id": d["uid"], **d})
        baby.activities[a.uid] = a
    return baby


def test_parse_nanosecond_timestamp() -> None:
    assert parse_timestamp("2026-12-01T09:00:00.123456789Z") == datetime(2026, 12, 1, 9, 0, 0, 123456, tzinfo=UTC)
    assert parse_timestamp("2026-12-01T09:00:00Z") == datetime(2026, 12, 1, 9, tzinfo=UTC)


def test_sleep_crossing_midnight_counts_only_today() -> None:
    baby = _baby(
        {"uid": "s1", "type": "sleeping", "startMillis": _ms(MIDNIGHT - timedelta(hours=2)),
         "endMillis": _ms(MIDNIGHT + timedelta(hours=6)), "duration": 8 * 3_600_000},
        {"uid": "s2", "type": "sleeping", "startMillis": _ms(NOW - timedelta(minutes=30)), "inProgress": True},
    )
    stats = baby.day_stats(MIDNIGHT, NOW)
    assert stats.duration["sleeping"] == timedelta(hours=6, minutes=30)
    assert stats.count["sleeping"] == 1  # only the one that started today
    assert set(baby.active_timers(NOW)) == {"sleeping"}


def test_custom_type_name_and_deleted_filtered() -> None:
    baby = _baby(
        {"uid": "x", "type": "abc123", "startMillis": _ms(NOW), "deleted": 1},
    )
    baby.types["abc123"] = ActivityType.from_doc({"_id": "abc123", "title": "Vitamins", "hasDuration": 0})
    assert baby.type_info("abc123").name == "Vitamins"
    assert not baby.type_info("abc123").builtin
    assert baby.visible(NOW) == []


def test_refresh_view_and_imperial_formatting() -> None:
    baby = _baby(
        {"uid": "b1", "type": "bottle", "startMillis": _ms(NOW - timedelta(hours=1)), "volume": 133.08088303850343},
        {"uid": "s1", "type": "sleeping", "startMillis": _ms(NOW - timedelta(minutes=30)), "inProgress": 1},
        {"uid": "old", "type": "bottle", "startMillis": _ms(NOW - timedelta(days=400)), "volume": 90},
    )
    view = baby.refresh_view(NOW, UTC)
    assert [a.uid for a in view.recent] == ["s1", "b1", "old"]
    assert view.last_by_type["bottle"].uid == "b1"
    assert set(view.active_timers) == {"sleeping"}
    assert view.today.count == {"bottle": 1, "sleeping": 1}
    assert round(view.today.volume["bottle"], 3) == 133.081

    assert baby.describe(view.last_by_type["bottle"], NOW) == "133 mL"
    baby.imperial = True
    assert baby.describe(view.last_by_type["bottle"], NOW) == "4.5 oz"
    attrs = baby.as_dict(view.last_by_type["bottle"], NOW)
    assert attrs["volume_ml"] == 133.1 and attrs["volume_oz"] == 4.5


def test_refresh_view_is_fast_with_large_history() -> None:
    import time

    docs = [
        {"uid": f"a{i}", "type": "diaper_change", "startMillis": _ms(NOW - timedelta(hours=i)), "pee": 1}
        for i in range(20000)
    ]
    baby = _baby(*docs)
    start = time.perf_counter()
    baby.refresh_view(NOW, UTC)
    assert time.perf_counter() - start < 0.5


def test_sleep_split_by_day_and_night() -> None:
    """Daytime 07:00-20:00 (the app's default); NOW is 09:00 UTC."""
    baby = _baby(
        # Last night: 19:30 -> 02:00, then 02:30 -> 06:45 (one wake-up).
        {"uid": "n1", "type": "sleeping", "startMillis": _ms(MIDNIGHT - timedelta(hours=4, minutes=30)),
         "endMillis": _ms(MIDNIGHT + timedelta(hours=2))},
        {"uid": "n2", "type": "sleeping", "startMillis": _ms(MIDNIGHT + timedelta(hours=2, minutes=30)),
         "endMillis": _ms(MIDNIGHT + timedelta(hours=6, minutes=45))},
        # Morning nap 08:00 -> 08:40.
        {"uid": "d1", "type": "sleeping", "startMillis": _ms(MIDNIGHT + timedelta(hours=8)),
         "endMillis": _ms(MIDNIGHT + timedelta(hours=8, minutes=40))},
        {"uid": "b1", "type": "food", "startMillis": _ms(NOW - timedelta(minutes=10))},
    )
    view = baby.refresh_view(NOW, UTC)
    # Each session is counted whole in its primary bucket: n1 (6h30m) + n2
    # (4h15m) = 10h45m of night, including n1's 19:30-20:00 start.
    assert view.sleep.night == timedelta(hours=10, minutes=45)
    assert view.sleep.night_sessions == 2
    assert not view.sleep.night_in_progress
    assert view.sleep.day == timedelta(minutes=40)
    assert view.sleep.naps == 1
    assert view.last_ended["sleeping"].uid == "d1"
    assert view.last_feeding.uid == "b1"


def test_morning_lie_in_counts_as_night_not_day() -> None:
    """A single overnight sleep ending after wake-up hour stays all night.

    Regression: the tail past 07:00 used to be sliced off into a phantom nap,
    inflating day sleep and deflating night sleep by the same amount.
    """
    baby = _baby(
        # One continuous night: 19:25 -> 07:55 (12h30m), ending after wake hour.
        {"uid": "n1", "type": "sleeping",
         "startMillis": _ms(MIDNIGHT - timedelta(hours=4, minutes=35)),
         "endMillis": _ms(MIDNIGHT + timedelta(hours=7, minutes=55))},
    )
    view = baby.refresh_view(NOW, UTC)
    assert view.sleep.night == timedelta(hours=12, minutes=30)
    assert view.sleep.night_sessions == 1
    assert view.sleep.day == timedelta(0)
    assert view.sleep.naps == 0


def test_in_progress_nap_counts_full_duration() -> None:
    """A nap still running is counted up to now, not split or dropped."""
    baby = _baby(
        {"uid": "d1", "type": "sleeping",
         "startMillis": _ms(NOW - timedelta(minutes=41)), "inProgress": True},
    )
    view = baby.refresh_view(NOW, UTC)
    assert view.sleep.day == timedelta(minutes=41)
    assert view.sleep.naps == 1
    assert view.sleep.night == timedelta(0)


def test_parse_daytime_range() -> None:
    from custom_components.baby_daybook.models import DEFAULT_DAYTIME, parse_daytime_range

    assert parse_daytime_range("06:30-19:45") == (390, 1185)
    assert parse_daytime_range(None) == DEFAULT_DAYTIME
    assert parse_daytime_range("garbage") == DEFAULT_DAYTIME
