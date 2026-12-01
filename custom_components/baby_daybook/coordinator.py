"""Data update coordinator for Baby Daybook.

Sync strategy: on start (and every few hours) download each baby's full
activity history once, then on every poll ask Firestore only for documents
whose server timestamp (`svt`) is newer than the newest one seen. Every write
by the app, including soft deletes, bumps `svt`, so this keeps the local copy
complete while each poll transfers almost nothing.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

from .api import (
    BabyDaybookApi,
    BabyDaybookApiError,
    BabyDaybookAuthError,
    baby_doc_id,
    is_true,
)
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN, FULL_RESYNC_INTERVAL
from .models import Activity, ActivityType, BabyData, parse_daytime_range

_LOGGER = logging.getLogger(__name__)

type BabyDaybookConfigEntry = ConfigEntry[BabyDaybookCoordinator]


@dataclass(slots=True)
class _SyncState:
    max_svt: datetime | None = None
    incremental: bool = True


class BabyDaybookCoordinator(DataUpdateCoordinator[dict[str, BabyData]]):
    """Keeps a local mirror of each baby's Baby Daybook data."""

    config_entry: BabyDaybookConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: BabyDaybookConfigEntry, api: BabyDaybookApi
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=DEFAULT_SCAN_INTERVAL,
            always_update=True,  # elapsed timer values change even when no data does
        )
        self.api = api
        self._babies: dict[str, BabyData] = {}
        self._sync: dict[str, _SyncState] = {}
        self._last_full_sync: datetime | None = None
        # Newest server timestamp seen by the most recent full load, per baby.
        self._loaded_svt: dict[str, datetime | None] = {}

    async def _async_update_data(self) -> dict[str, BabyData]:
        try:
            now = dt_util.utcnow()
            if self._last_full_sync is None or now - self._last_full_sync >= FULL_RESYNC_INTERVAL:
                await self._async_full_sync()
                self._last_full_sync = now
            else:
                await asyncio.gather(
                    *(self._async_incremental_sync(baby) for baby in self._babies.values())
                )
        except BabyDaybookAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except BabyDaybookApiError as err:
            raise UpdateFailed(str(err)) from err
        self._refresh_views()
        return dict(self._babies)

    def _refresh_views(self) -> None:
        now = dt_util.utcnow()
        tz = dt_util.get_default_time_zone()
        imperial = self.hass.config.units is US_CUSTOMARY_SYSTEM
        for baby in self._babies.values():
            baby.imperial = imperial
            baby.refresh_view(now, tz)

    # ------------------------------------------------------------------

    async def _async_full_sync(self) -> None:
        babies = await self.api.async_list_babies()
        new_babies: dict[str, BabyData] = {}
        for doc in babies:
            uid = str(doc["uid"]).removeprefix("babyUid_")
            birthday_ms = doc.get("birthdayMillis")
            new_babies[uid] = BabyData(
                uid=uid,
                name=str(doc.get("name") or "Baby"),
                daytime=parse_daytime_range(doc.get("daytimeRange")),
                birthday=dt_util.utc_from_timestamp(birthday_ms / 1000)
                if isinstance(birthday_ms, (int, float)) and birthday_ms > 0
                else None,
            )
        await asyncio.gather(*(self._async_load_baby(baby) for baby in new_babies.values()))
        self._babies = new_babies
        self._sync = {uid: self._sync.get(uid, _SyncState()) for uid in new_babies}
        for uid in new_babies:
            self._sync[uid].max_svt = self._loaded_svt.get(uid)

    async def _async_load_baby(self, baby: BabyData) -> None:
        parent = f"babyData/{baby_doc_id(baby.uid)}"
        await self._async_load_metadata(baby)
        docs = await self.api.async_list_collection(f"{parent}/dailyActions")
        baby.activities = {}
        svts: list[datetime] = []
        for doc in docs:
            if isinstance(doc.get("svt"), datetime):
                svts.append(doc["svt"])
            activity = Activity.from_doc(doc)
            if activity:
                baby.activities[activity.uid] = activity
        self._loaded_svt[baby.uid] = max(svts) if svts else None
        _LOGGER.debug("Loaded %d activities for %s", len(baby.activities), baby.name)

    async def _async_load_metadata(self, baby: BabyData) -> None:
        parent = f"babyData/{baby_doc_id(baby.uid)}"
        type_docs, group_docs = await asyncio.gather(
            self.api.async_list_collection(f"{parent}/daTypes"),
            self.api.async_list_collection(f"{parent}/groups"),
        )
        baby.types = {}
        for doc in type_docs:
            if not is_true(doc.get("deleted")):
                info = ActivityType.from_doc(doc)
                baby.types[info.uid] = info
        baby.groups = {
            str(doc.get("uid") or doc["_id"]): str(doc.get("title") or "")
            for doc in group_docs
            if not is_true(doc.get("deleted"))
        }

    async def _async_incremental_sync(self, baby: BabyData) -> None:
        state = self._sync[baby.uid]
        parent = f"babyData/{baby_doc_id(baby.uid)}"
        if not state.incremental or state.max_svt is None:
            # Either queries are not permitted for this account or we have no
            # anchor yet: fall back to re-reading the whole collection.
            await self._async_load_baby(baby)
            state.max_svt = self._loaded_svt.get(baby.uid)
            return
        try:
            docs = await self.api.async_query_changed_since(
                parent, "dailyActions", state.max_svt
            )
        except BabyDaybookApiError as err:
            if err.status in (400, 403):
                _LOGGER.warning(
                    "Incremental sync is not available (%s); falling back to full "
                    "downloads on every update",
                    err,
                )
                state.incremental = False
                await self._async_load_baby(baby)
                return
            raise

        refresh_metadata = False
        for doc in docs:
            svt = doc.get("svt")
            if isinstance(svt, datetime) and svt > state.max_svt:
                state.max_svt = svt
            activity = Activity.from_doc(doc)
            if activity is None:
                continue
            baby.activities[activity.uid] = activity
            if activity.type not in baby.types or (
                activity.group_uid and activity.group_uid not in baby.groups
            ):
                refresh_metadata = True
        if refresh_metadata:
            await self._async_load_metadata(baby)

    # ------------------------------------------------------------------

    def diagnostics(self) -> dict[str, Any]:
        """Summary for the diagnostics download."""
        return {
            "babies": {
                uid: {
                    "activities": len(baby.activities),
                    "types": sorted(baby.types),
                    "groups": len(baby.groups),
                    "incremental": self._sync.get(uid, _SyncState()).incremental,
                    "max_svt": str(self._sync.get(uid, _SyncState()).max_svt),
                }
                for uid, baby in self._babies.items()
            },
            "last_full_sync": str(self._last_full_sync),
        }
