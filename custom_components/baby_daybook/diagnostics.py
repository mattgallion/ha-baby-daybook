"""Diagnostics support for Baby Daybook."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_REFRESH_TOKEN, CONF_USER_ID
from .coordinator import BabyDaybookConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: BabyDaybookConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    return {
        "entry": async_redact_data(dict(entry.data), {CONF_REFRESH_TOKEN, CONF_USER_ID}),
        "options": dict(entry.options),
        "sync": entry.runtime_data.diagnostics(),
    }
