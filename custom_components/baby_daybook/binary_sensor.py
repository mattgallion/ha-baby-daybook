"""Timer binary sensors for Baby Daybook."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import BabyDaybookConfigEntry, BabyDaybookCoordinator
from .entity import (
    BabyDaybookEntity,
    add_entities_dynamically,
    default_enabled,
    duration_types,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BabyDaybookConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up timer binary sensors."""

    def factory(coordinator: BabyDaybookCoordinator):
        for baby_uid, baby in coordinator.data.items():
            for type_uid in duration_types(baby):
                yield TimerBinarySensor(coordinator, baby_uid, type_uid)

    add_entities_dynamically(entry.runtime_data, async_add_entities, factory)


class TimerBinarySensor(BabyDaybookEntity, BinarySensorEntity):
    """On while a timer (sleep, breastfeeding, ...) is running or paused."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING
    # Changes on every update while running; not worth a database row each time.
    _unrecorded_attributes = frozenset({"elapsed_minutes"})

    def __init__(self, coordinator: BabyDaybookCoordinator, baby_uid: str, type_uid: str) -> None:
        super().__init__(coordinator, baby_uid, f"timer_{type_uid}")
        self.type_uid = type_uid
        info = self.baby.type_info(type_uid)
        self._attr_name = f"{info.name} timer"
        self._attr_icon = info.icon
        self._attr_entity_registry_enabled_default = default_enabled(self.baby, type_uid)

    @property
    def is_on(self) -> bool:
        return self.type_uid in self.view.active_timers

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        now = self.view.now
        activity = self.view.active_timers.get(self.type_uid)
        if activity is None:
            return {}
        return {
            "started": activity.start.isoformat(),
            "elapsed_minutes": round(activity.elapsed(now).total_seconds() / 60, 1),
            "paused": activity.paused_at is not None,
            "side": activity.side or None,
            "notes": activity.notes or None,
        }
