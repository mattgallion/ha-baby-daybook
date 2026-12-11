"""The Baby Daybook integration."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .api import BabyDaybookApi
from .const import BUILTIN_TYPES, CONF_REFRESH_TOKEN, DOMAIN
from .coordinator import BabyDaybookConfigEntry, BabyDaybookCoordinator

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

FRONTEND_DIR = Path(__file__).parent / "frontend"
CARD_BASE_URL = "/baby_daybook"
CARD_FILES = (
    "baby-daybook-timer-card.js",
    "baby-daybook-summary-card.js",
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the dashboard cards and load them in every dashboard."""
    if "frontend" not in hass.config.components or hass.http is None:
        return True
    from homeassistant.components.frontend import add_extra_js_url  # noqa: PLC0415

    integration = await async_get_integration(hass, DOMAIN)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_BASE_URL, str(FRONTEND_DIR), cache_headers=True)]
    )
    # Cache-bust on the integration version, so an update is fetched after an
    # upgrade but the cards are cached between restarts otherwise.
    for name in CARD_FILES:
        add_extra_js_url(hass, f"{CARD_BASE_URL}/{name}?v={integration.version}")
    return True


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
