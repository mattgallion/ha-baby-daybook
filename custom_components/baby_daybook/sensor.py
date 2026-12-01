"""Sensors for Baby Daybook."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfTemperature, UnitOfTime, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_RECENT_COUNT, DEFAULT_RECENT_COUNT
from .coordinator import BabyDaybookConfigEntry, BabyDaybookCoordinator
from .entity import (
    BabyDaybookEntity,
    add_entities_dynamically,
    all_types,
    default_enabled,
    duration_types,
)
from .models import BabyView


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BabyDaybookConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up sensors."""

    def factory(coordinator: BabyDaybookCoordinator):
        for baby_uid, baby in coordinator.data.items():
            yield RecentActivitiesSensor(coordinator, baby_uid)
            yield LastFeedingSensor(coordinator, baby_uid)
            for description in VIEW_SENSORS:
                yield ViewSensor(coordinator, baby_uid, description)
            timed = set(duration_types(baby))
            for type_uid in all_types(baby):
                if type_uid == "temperature":
                    yield TemperatureSensor(coordinator, baby_uid)
                elif type_uid in timed:
                    yield LastEndedSensor(coordinator, baby_uid, type_uid)
                else:
                    yield LastActivitySensor(coordinator, baby_uid, type_uid)
            for type_uid in timed:
                yield StartedSensor(coordinator, baby_uid, type_uid)
                yield CurrentDurationSensor(coordinator, baby_uid, type_uid)

    add_entities_dynamically(entry.runtime_data, async_add_entities, factory)


# ---------------------------------------------------------------------------
# Totals computed from the precomputed view
# ---------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class ViewSensorDescription(SensorEntityDescription):
    """A sensor whose value comes straight from the baby's view."""

    value_fn: Callable[[BabyView], float | int]
    attrs_fn: Callable[[BabyView], dict[str, Any]] = lambda _: {}
    # Enabled by default only if this activity type is in use.
    uses: str


def _minutes(td: Any) -> float:
    return round(td.total_seconds() / 60, 1) if td else 0


VIEW_SENSORS: tuple[ViewSensorDescription, ...] = (
    ViewSensorDescription(
        key="bottles_today",
        name="Bottles today",
        icon="mdi:baby-bottle-outline",
        state_class=SensorStateClass.MEASUREMENT,
        uses="bottle",
        value_fn=lambda v: v.today.count.get("bottle", 0),
    ),
    ViewSensorDescription(
        key="bottle_volume_today",
        name="Bottle volume today",
        icon="mdi:baby-bottle",
        device_class=SensorDeviceClass.VOLUME,
        native_unit_of_measurement=UnitOfVolume.MILLILITERS,
        suggested_display_precision=1,
        state_class=SensorStateClass.TOTAL_INCREASING,
        uses="bottle",
        value_fn=lambda v: round(v.today.volume.get("bottle", 0), 1),
    ),
    ViewSensorDescription(
        key="meals_today",
        name="Meals today",
        icon="mdi:food-apple-outline",
        state_class=SensorStateClass.MEASUREMENT,
        uses="food",
        value_fn=lambda v: v.today.count.get("food", 0),
    ),
    ViewSensorDescription(
        key="diapers_today",
        name="Diapers today",
        icon="mdi:human-baby-changing-table",
        state_class=SensorStateClass.MEASUREMENT,
        uses="diaper_change",
        value_fn=lambda v: v.today.count.get("diaper_change", 0),
        attrs_fn=lambda v: {"wet": v.today.wet, "dirty": v.today.dirty},
    ),
    ViewSensorDescription(
        key="day_sleep_today",
        name="Day sleep today",
        icon="mdi:weather-sunny",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_unit_of_measurement=UnitOfTime.HOURS,
        suggested_display_precision=1,
        state_class=SensorStateClass.MEASUREMENT,
        uses="sleeping",
        value_fn=lambda v: _minutes(v.sleep.day),
        attrs_fn=lambda v: {"naps": v.sleep.naps},
    ),
    ViewSensorDescription(
        key="night_sleep",
        name="Night sleep",
        icon="mdi:weather-night",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_unit_of_measurement=UnitOfTime.HOURS,
        suggested_display_precision=1,
        state_class=SensorStateClass.MEASUREMENT,
        uses="sleeping",
        value_fn=lambda v: _minutes(v.sleep.night),
        attrs_fn=lambda v: {
            "night_start": v.sleep.night_start.isoformat(),
            "night_end": v.sleep.night_end.isoformat(),
            "in_progress": v.sleep.night_in_progress,
            "wake_ups": max(v.sleep.night_sessions - 1, 0),
        },
    ),
    ViewSensorDescription(
        key="breastfeeding_today",
        name="Breastfeeding today",
        icon="mdi:mother-nurse",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        state_class=SensorStateClass.MEASUREMENT,
        uses="breastfeeding",
        value_fn=lambda v: _minutes(v.today.duration.get("breastfeeding")),
    ),
    ViewSensorDescription(
        key="pump_volume_today",
        name="Pumped volume today",
        icon="mdi:water-pump",
        device_class=SensorDeviceClass.VOLUME,
        native_unit_of_measurement=UnitOfVolume.MILLILITERS,
        suggested_display_precision=1,
        state_class=SensorStateClass.TOTAL_INCREASING,
        uses="pump",
        value_fn=lambda v: round(v.today.volume.get("pump", 0), 1),
    ),
)


class ViewSensor(BabyDaybookEntity, SensorEntity):
    """A total for today or for the current night."""

    entity_description: ViewSensorDescription

    def __init__(
        self,
        coordinator: BabyDaybookCoordinator,
        baby_uid: str,
        description: ViewSensorDescription,
    ) -> None:
        super().__init__(coordinator, baby_uid, description.key)
        self.entity_description = description
        self._attr_entity_registry_enabled_default = default_enabled(
            self.baby, description.uses
        )

    @property
    def native_value(self) -> float | int:
        return self.entity_description.value_fn(self.view)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self.entity_description.attrs_fn(self.view)


# ---------------------------------------------------------------------------
# Per activity type
# ---------------------------------------------------------------------------


class _TypeSensor(BabyDaybookEntity, SensorEntity):
    """Base for sensors tied to one activity type."""

    def __init__(
        self, coordinator: BabyDaybookCoordinator, baby_uid: str, type_uid: str, key: str
    ) -> None:
        super().__init__(coordinator, baby_uid, key)
        self.type_uid = type_uid
        self.info = self.baby.type_info(type_uid)
        self._attr_icon = self.info.icon
        self._attr_entity_registry_enabled_default = default_enabled(self.baby, type_uid)

    @property
    def _label(self) -> str:
        return self.info.name.lower() if self.info.builtin else self.info.name

    def _attrs_for(self, activity: Any) -> dict[str, Any]:
        attrs = self.baby.as_dict(activity, self.view.now) if activity else {}
        for key in ("type", "name"):
            attrs.pop(key, None)
        attrs["count_today"] = self.view.today.count.get(self.type_uid, 0)
        return attrs


class LastActivitySensor(_TypeSensor):
    """When a one-off activity (bottle, diaper, medicine...) was last logged."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: BabyDaybookCoordinator, baby_uid: str, type_uid: str) -> None:
        super().__init__(coordinator, baby_uid, type_uid, f"last_{type_uid}")
        self._attr_name = f"Last {self._label}"

    @property
    def native_value(self) -> datetime | None:
        activity = self.view.last_by_type.get(self.type_uid)
        return activity.start if activity else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = self._attrs_for(self.view.last_by_type.get(self.type_uid))
        attrs.pop("start", None)
        return attrs


class LastEndedSensor(_TypeSensor):
    """When the last finished session of a timed activity (sleep...) ended.

    "Last sleep ended 2 hours ago" is what a parent wants to know; a session
    that is still running is shown by the timer entities instead.
    """

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: BabyDaybookCoordinator, baby_uid: str, type_uid: str) -> None:
        super().__init__(coordinator, baby_uid, type_uid, f"last_ended_{type_uid}")
        self._attr_name = f"Last {self._label} ended"

    @property
    def native_value(self) -> datetime | None:
        activity = self.view.last_ended.get(self.type_uid)
        return activity.effective_end(self.view.now) if activity else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = self._attrs_for(self.view.last_ended.get(self.type_uid))
        if "start" in attrs:
            attrs["started"] = attrs.pop("start")
        attrs.pop("end", None)
        return attrs


class StartedSensor(_TypeSensor):
    """Start of the running timer: a dashboard shows 'Sleep started 23 minutes ago'."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: BabyDaybookCoordinator, baby_uid: str, type_uid: str) -> None:
        super().__init__(coordinator, baby_uid, type_uid, f"started_{type_uid}")
        self._attr_name = f"{self.info.name} started"
        self._attr_icon = "mdi:timer-outline"

    @property
    def native_value(self) -> datetime | None:
        activity = self.view.active_timers.get(self.type_uid)
        return activity.start if activity else None


class CurrentDurationSensor(_TypeSensor):
    """How long the running (or paused) session has lasted: 'Current sleep 1 h 28 min'.

    Updates on every poll and reads 0 when nothing is running. It has a unit,
    so Home Assistant keeps it out of the logbook.
    """

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: BabyDaybookCoordinator, baby_uid: str, type_uid: str) -> None:
        super().__init__(coordinator, baby_uid, type_uid, f"current_{type_uid}")
        self._attr_name = f"Current {self._label}"
        self._attr_icon = "mdi:timer-sand"  # the base class sets the type's icon

    @property
    def native_value(self) -> float:
        activity = self.view.active_timers.get(self.type_uid)
        if activity is None:
            return 0
        return round(activity.elapsed(self.view.now).total_seconds() / 60, 1)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        activity = self.view.active_timers.get(self.type_uid)
        if activity is None:
            return {"running": False}
        attrs: dict[str, Any] = {
            "running": activity.in_progress,
            "paused": activity.paused_at is not None,
            "started": activity.start.isoformat(),
        }
        if activity.paused_at is not None:
            attrs["paused_at"] = activity.paused_at.isoformat()
        return attrs


class TemperatureSensor(_TypeSensor):
    """The most recent temperature reading (Home Assistant converts to °F)."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 1
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: BabyDaybookCoordinator, baby_uid: str) -> None:
        super().__init__(coordinator, baby_uid, "temperature", "temperature")
        self._attr_name = "Temperature"

    @property
    def native_value(self) -> float | None:
        activity = self.view.last_by_type.get("temperature")
        return round(activity.temperature, 2) if activity and activity.temperature else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        activity = self.view.last_by_type.get("temperature")
        if activity is None:
            return {}
        attrs: dict[str, Any] = {"measured_at": activity.start.isoformat()}
        if activity.notes:
            attrs["notes"] = activity.notes
        return attrs


class LastFeedingSensor(BabyDaybookEntity, SensorEntity):
    """When the baby last ate: breastfeeding, bottle or food, whichever was latest.

    Counted from the start of the feed, which is how feeding intervals are
    usually measured.
    """

    _attr_name = "Last feeding"
    _attr_icon = "mdi:silverware-fork-knife"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: BabyDaybookCoordinator, baby_uid: str) -> None:
        super().__init__(coordinator, baby_uid, "last_feeding")

    @property
    def native_value(self) -> datetime | None:
        activity = self.view.last_feeding
        return activity.start if activity else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        activity = self.view.last_feeding
        if activity is None:
            return {}
        attrs = self.baby.as_dict(activity, self.view.now)
        attrs.pop("start", None)
        attrs["feeding_type"] = attrs.pop("name")
        attrs.pop("type", None)
        return attrs


# ---------------------------------------------------------------------------
# Recent activity feed
# ---------------------------------------------------------------------------


class RecentActivitiesSensor(BabyDaybookEntity, SensorEntity):
    """The latest activity as state; the most recent N as an attribute list."""

    _attr_name = "Recent activity"
    _attr_icon = "mdi:format-list-bulleted"
    # The list changes constantly and is large; keep it out of the database.
    _unrecorded_attributes = frozenset({"activities"})

    def __init__(self, coordinator: BabyDaybookCoordinator, baby_uid: str) -> None:
        super().__init__(coordinator, baby_uid, "recent_activities")

    @property
    def native_value(self) -> str | None:
        if not self.view.recent:
            return None
        latest = self.view.recent[0]
        # No live elapsed time here: the state must not change every minute.
        details = self.baby.describe(latest, self.view.now, live=False)
        text = self.baby.type_info(latest.type).name + (f" · {details}" if details else "")
        return text[:255]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        count = self.coordinator.config_entry.options.get(CONF_RECENT_COUNT, DEFAULT_RECENT_COUNT)
        now = self.view.now
        return {"activities": [self.baby.as_dict(a, now) for a in self.view.recent[:count]]}
