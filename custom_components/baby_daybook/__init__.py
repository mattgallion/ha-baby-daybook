"""The Baby Daybook integration."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import BabyDaybookApi
from .const import BUILTIN_TYPES, CONF_REFRESH_TOKEN
from .coordinator import BabyDaybookConfigEntry, BabyDaybookCoordinator

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: BabyDaybookConfigEntry) -> bool:
    """Set up Baby Daybook from a config entry."""

    @callback
    def _store_refresh_token(token: str) -> None:
        # Firebase can rotate the refresh token; keep the newest one.
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_REFRESH_TOKEN: token}
        )

    api = BabyDaybookApi(
        async_get_clientsession(hass), entry.data[CONF_REFRESH_TOKEN], _store_refresh_token
    )
    coordinator = BabyDaybookCoordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    _remove_retired_entities(hass, coordinator)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BabyDaybookConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


# Entities from version 0.1.x that were replaced by clearer ones.
_RETIRED_KEYS = frozenset({"feedings_today", "sleep_today", "last_temperature"})


def _remove_retired_entities(hass: HomeAssistant, coordinator: BabyDaybookCoordinator) -> None:
    """Drop registry entries for entities this version no longer creates."""
    timed = {uid for uid, (_, _, has_duration) in BUILTIN_TYPES.items() if has_duration}
    for baby in coordinator.data.values():
        timed |= {uid for uid, info in baby.types.items() if info.has_duration}
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, coordinator.config_entry.entry_id):
        key = entity.unique_id.split("_", 1)[1] if "_" in entity.unique_id else ""
        if (
            key in _RETIRED_KEYS
            or key.startswith("timer_started_")
            or (key.startswith("last_") and key.removeprefix("last_") in timed)
        ):
            registry.async_remove(entity.entity_id)
