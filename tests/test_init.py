"""End-to-end tests against the fake backend."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.baby_daybook.const import DEFAULT_SCAN_INTERVAL, DOMAIN

from .conftest import BABY, USER, FakeBackend, action, doc, ms


def action_end(backend: FakeBackend, uid: str) -> str:
    for raw in backend.actions:
        if raw["name"].endswith(f"/{uid}"):
            end_ms = int(raw["fields"]["endMillis"]["integerValue"])
            return dt_util.utc_from_timestamp(end_ms / 1000).isoformat()
    raise KeyError(uid)


async def _setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=USER,
        data={"refresh_token": "refresh-0", "user_id": USER},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_setup_creates_entities(hass: HomeAssistant, backend: FakeBackend) -> None:
    entry = await _setup(hass)
    assert entry.state is ConfigEntryState.LOADED
    # Rotated refresh token is persisted.
    assert entry.data["refresh_token"] == "refresh-rotated"

    recent = hass.states.get("sensor.ada_recent_activity")
    assert recent.state == "Diaper change · Wet"
    acts = recent.attributes["activities"]
    assert [a["type"] for a in acts] == ["diaper_change", "bottle", "temperature", "sleeping", "breastfeeding"]
    assert acts[1]["details"] == "Formula · 120 mL"

    bottle = hass.states.get("sensor.ada_last_bottle")
    assert bottle.attributes["volume_ml"] == 120
    assert bottle.attributes["group"] == "Formula"

    assert hass.states.get("binary_sensor.ada_sleep_timer").state == "off"
    assert hass.states.get("sensor.ada_sleep_started").state == "unknown"
    assert float(hass.states.get("sensor.ada_current_sleep").state) == 0

    # Timed activities report when they ended, not when they started.
    last_sleep = hass.states.get("sensor.ada_last_sleep_ended")
    delta = dt_util.parse_datetime(last_sleep.state) - dt_util.parse_datetime(
        action_end(backend, "a3")
    )
    assert abs(delta.total_seconds()) < 1
    assert last_sleep.attributes["duration_minutes"] == 60.0
    assert "started" in last_sleep.attributes

    # Last feeding covers bottles, breastfeeding and food.
    feeding = hass.states.get("sensor.ada_last_feeding")
    assert feeding.attributes["feeding_type"] == "Bottle"

    # Temperature shows the reading itself.
    temp = hass.states.get("sensor.ada_temperature")
    assert float(temp.state) == 37.4
    assert "measured_at" in temp.attributes

    # Types never used recently start disabled.
    assert hass.states.get("binary_sensor.ada_tummy_time_timer") is None
    diapers = hass.states.get("sensor.ada_diapers_today")
    assert diapers.state == "1"
    assert diapers.attributes["wet"] == 1
    assert diapers.attributes["dirty"] == 0
    assert float(hass.states.get("sensor.ada_bottle_volume_today").state) == 120
    assert hass.states.get("sensor.ada_bottles_today").state == "1"


async def test_incremental_update_starts_timer(
    hass: HomeAssistant, backend: FakeBackend, freezer: FrozenDateTimeFactory
) -> None:
    await _setup(hass)
    now = backend.now
    new_svt = backend.svt + timedelta(seconds=50)
    backend.query_rows = [
        {"document": action("a4", "sleeping", now - timedelta(minutes=20), new_svt, inProgress=1)},
        # Soft-deleted diaper change disappears from "last".
        {"document": action("a2", "diaper_change", now - timedelta(hours=1), new_svt, deleted=1)},
    ]
    backend.register()

    freezer.tick(timedelta(seconds=31))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)

    # Only the incremental query hit dailyActions, not a full listing.
    paths = [str(call[1]) for call in backend.mock.mock_calls]
    assert any(p.endswith(":runQuery") for p in paths)
    assert not any(p.endswith("/dailyActions") for p in paths)

    timer = hass.states.get("binary_sensor.ada_sleep_timer")
    assert timer.state == "on"
    assert timer.attributes["paused"] is False
    assert 19 < timer.attributes["elapsed_minutes"] < 22
    assert hass.states.get("sensor.ada_sleep_started").state != "unknown"
    current = hass.states.get("sensor.ada_current_sleep")
    assert 19 < float(current.state) < 22
    assert current.attributes["running"] is True
    assert hass.states.get("sensor.ada_last_diaper_change").state == "unknown"
    # The finished sleep is still the "last ended" one while a new one runs.
    assert hass.states.get("sensor.ada_last_sleep_ended").state != "unknown"
    # A running timer's elapsed time stays out of the state (it would change
    # every minute), but is still in the attributes.
    recent = hass.states.get("sensor.ada_recent_activity")
    assert recent.state == "Sleep · running"
    assert "(running)" in recent.attributes["activities"][0]["details"]


async def test_incremental_failure_backs_off_then_recovers(
    hass: HomeAssistant, backend: FakeBackend
) -> None:
    """A forbidden incremental query must not trigger a full re-download every poll.

    Instead the coordinator keeps the last good data, backs off, and after a
    couple of failures does one recovery full sync (which still works, since it
    reads documents rather than running the query).
    """
    entry = await _setup(hass)
    coord = entry.runtime_data

    # A new activity exists, but the incremental query is now forbidden.
    backend.actions.append(
        action(
            "a5", "breastfeeding", backend.now - timedelta(minutes=5),
            backend.svt + timedelta(seconds=50),
            inProgress=0, pauseMillis=ms(backend.now - timedelta(minutes=2)), side="left",
        )
    )
    backend.query_status = 403
    backend.query_rows = {"error": {"message": "PERMISSION_DENIED"}}
    backend.register()

    # First forbidden poll: failure, backoff, and crucially no full re-download.
    await coord.async_refresh()
    assert coord.last_update_success is False
    assert coord.update_interval > DEFAULT_SCAN_INTERVAL
    # Entities go unavailable on a failed update rather than the integration
    # re-downloading the whole collection (register() cleared the call log).
    assert hass.states.get("binary_sensor.ada_breastfeeding_timer").state == "unavailable"
    assert not any(str(c[1]).endswith("/dailyActions") for c in backend.mock.mock_calls)

    # Second failure arms the recovery full sync.
    await coord.async_refresh()
    assert coord.last_update_success is False

    # Recovery: the next poll full-syncs (document reads, which still work) and
    # picks up the new activity, then returns to the normal interval.
    await coord.async_refresh()
    await hass.async_block_till_done()
    assert coord.last_update_success is True
    assert coord.update_interval == DEFAULT_SCAN_INTERVAL
    timer = hass.states.get("binary_sensor.ada_breastfeeding_timer")
    assert timer.state == "on"
    assert timer.attributes["paused"] is True
    assert timer.attributes["side"] == "left"


async def test_caregiver_only_account(hass: HomeAssistant, backend: FakeBackend) -> None:
    """A service account that only has the baby shared with it (owns no babies)."""
    backend.created_babies = []
    backend.accepted_invites = [
        doc(f"userData/{USER}/acceptedInvites/{BABY}", babyUid=BABY, acceptedMillis=1),
        # Sharing that was revoked must not appear.
        doc(f"userData/{USER}/acceptedInvites/revoked", babyUid="revoked", deleted=1),
    ]
    backend.register()

    entry = await _setup(hass)
    assert entry.state is ConfigEntryState.LOADED
    assert list(entry.runtime_data.data) == [BABY]
    assert hass.states.get("sensor.ada_recent_activity").state == "Diaper change · Wet"


async def test_retired_entities_are_removed(hass: HomeAssistant, backend: FakeBackend) -> None:
    """Entities from 0.1.x that were renamed don't linger as unavailable."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=USER, data={"refresh_token": "r", "user_id": USER}
    )
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    for key in ("last_sleeping", "timer_started_sleeping", "feedings_today", "last_bottle"):
        registry.async_get_or_create(
            "sensor", DOMAIN, f"{BABY}_{key}", config_entry=entry, suggested_object_id=f"old_{key}"
        )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    remaining = {e.unique_id for e in er.async_entries_for_config_entry(registry, entry.entry_id)}
    assert f"{BABY}_last_bottle" in remaining  # still current, kept
    for key in ("last_sleeping", "timer_started_sleeping", "feedings_today"):
        assert f"{BABY}_{key}" not in remaining
