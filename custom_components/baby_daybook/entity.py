"""Base entity for Baby Daybook."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DEFAULT_ENABLED_TYPES, DOMAIN
from .coordinator import BabyDaybookCoordinator
from .models import BabyData, BabyView


class BabyDaybookEntity(CoordinatorEntity[BabyDaybookCoordinator]):
    """An entity that belongs to one baby."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: BabyDaybookCoordinator, baby_uid: str, key: str) -> None:
        super().__init__(coordinator)
        self.baby_uid = baby_uid
        self._attr_unique_id = f"{baby_uid}_{key}"
        baby = coordinator.data[baby_uid]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, baby_uid)},
            name=baby.name,
            manufacturer="Baby Daybook",
            model="Baby",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def baby(self) -> BabyData:
        return self.coordinator.data[self.baby_uid]

    @property
    def view(self) -> BabyView:
        view = self.baby.view
        assert view is not None  # set by the coordinator before entities exist
        return view

    @property
    def available(self) -> bool:
        return super().available and self.baby_uid in self.coordinator.data


def add_entities_dynamically(
    coordinator: BabyDaybookCoordinator,
    async_add_entities: AddConfigEntryEntitiesCallback,
    factory: Callable[[BabyDaybookCoordinator], Iterable[Entity]],
) -> None:
    """Add entities now and whenever new babies or activity types appear."""
    known: set[str] = set()

    @callback
    def _add_new() -> None:
        new = [e for e in factory(coordinator) if e.unique_id not in known]
        known.update(e.unique_id for e in new if e.unique_id)
        if new:
            async_add_entities(new)

    _add_new()
    coordinator.config_entry.async_on_unload(coordinator.async_add_listener(_add_new))


def duration_types(baby: BabyData) -> list[str]:
    """Activity types that use a timer."""
    seen = set(baby.types) | {a.type for a in baby.activities.values()}
    return sorted(t for t in seen if baby.type_info(t).has_duration)


def all_types(baby: BabyData) -> list[str]:
    """Every activity type configured or used for this baby."""
    return sorted(set(baby.types) | {a.type for a in baby.activities.values() if not a.deleted})


def default_enabled(baby: BabyData, type_uid: str) -> bool:
    """Whether entities for an activity type start out enabled.

    Types logged in the last 30 days are on; others start disabled and can be
    enabled in the entity settings. A brand-new baby with no recent activity
    falls back to the common types. Custom types are always on.
    """
    info = baby.type_info(type_uid)
    if not info.builtin:
        return True
    recent = baby.view.recently_used if baby.view else set()
    if recent:
        return type_uid in recent
    return type_uid in DEFAULT_ENABLED_TYPES
