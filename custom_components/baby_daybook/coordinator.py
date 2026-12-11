"""Data update coordinator for Baby Daybook.

Sync strategy: on start (and every few hours) download each baby's full
activity history once, then on every poll ask Firestore only for documents
whose server timestamp (`svt`) is newer than the newest one seen. Every write
by the app, including soft deletes, bumps `svt`, so this keeps the local copy
complete while each poll transfers almost nothing.

When a poll fails, the coordinator keeps the last good data, backs off
exponentially, and after a couple of failures attempts one full resync to
recover. It deliberately never re-downloads the whole history on every poll:
for a busy account that is tens of thousands of reads every 30 seconds, which
is self-defeating and can trip the backend's abuse limits.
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
from .const import (
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    FULL_RESYNC_INTERVAL,
    MAX_BACKOFF_INTERVAL,
    RECOVER_AFTER_FAILURES,
)
from .models import Activity, ActivityType, BabyData, parse_daytime_range

_LOGGER = logging.getLogger(__name__)

type BabyDaybookConfigEntry = ConfigEntry[BabyDaybookCoordinator]


@dataclass(slots=True)
class _SyncState:
    max_svt: datetime | None = None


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
        self._consecutive_failures = 0
        self._force_full_sync = False

    async def _async_update_data(self) -> dict[str, BabyData]:
        now = dt_util.utcnow()
        need_full = (
            not self._babies
            or self._last_full_sync is None
            or self._force_full_sync
            or now - self._last_full_sync >= FULL_RESYNC_INTERVAL
            or any(state.max_svt is None for state in self._sync.values())
        )
        try:
            if need_full:
                await self._async_full_sync()
                self._last_full_sync = now
            else:
                await asyncio.gather(
                    *(self._async_incremental_sync(baby) for baby in self._babies.values())
                )
        except BabyDaybookAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except BabyDaybookApiError as err:
            self._register_failure(err)
            raise UpdateFailed(str(err)) from err
        self._register_success()
        self._refresh_views()
        return dict(self._babies)

    def _register_failure(self, err: BabyDaybookApiError) -> None:
        """Back off, and after a couple of failures arm a recovery full resync."""
        self._consecutive_failures += 1
        if self._consecutive_failures >= RECOVER_AFTER_FAILURES:
            # Re-establish the sync anchor with one full load, instead of
            # retrying the (failing) incremental query forever.
            self._force_full_sync = True
        backoff = DEFAULT_SCAN_INTERVAL * 2 ** min(self._consecutive_failures, 6)
        self.update_interval = min(backoff, MAX_BACKOFF_INTERVAL)
        if "app check" in str(err).lower():
            _LOGGER.warning(
                "Baby Daybook rejected the request with a Firebase App Check error. "
                "They may be enforcing App Check, which blocks access from outside "
                "their official app. Retrying with backoff; this may not recover. (%s)",
                err,
            )

    def _register_success(self) -> None:
        self._consecutive_failures = 0
        self._force_full_sync = False
        if self.update_interval != DEFAULT_SCAN_INTERVAL:
            self.update_interval = DEFAULT_SCAN_INTERVAL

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
        """Fetch only activities changed since the last poll.

        Any API error propagates: the coordinator then keeps the last good data,
        backs off, and schedules a recovery full resync. We never fall back to
        re-downloading the whole collection on every poll.
        """
        state = self._sync[baby.uid]
        parent = f"babyData/{baby_doc_id(baby.uid)}"
        assert state.max_svt is not None  # a None anchor forces a full sync instead
        docs = await self.api.async_query_changed_since(parent, "dailyActions", state.max_svt)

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
                    "max_svt": str(self._sync.get(uid, _SyncState()).max_svt),
                }
                for uid, baby in self._babies.items()
            },
            "last_full_sync": str(self._last_full_sync),
            "consecutive_failures": self._consecutive_failures,
            "update_interval_seconds": (
                self.update_interval.total_seconds() if self.update_interval else None
            ),
        }
