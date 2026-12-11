"""Data model and derived statistics for Baby Daybook records.

Pure Python (no Home Assistant imports) so it is easy to unit test.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, tzinfo
from typing import Any

from .api import is_true
from .const import BUILTIN_TYPES

ML_PER_FL_OZ = 29.5735295625
RECENT_LIMIT = 50
RECENTLY_USED = timedelta(days=30)
# Types that count as "eating" for the Last feeding sensor.
FEEDING_EVENT_TYPES = frozenset({"breastfeeding", "bottle", "food"})
# The app's default day/night split (minutes after midnight), used when the
# baby has no valid "daytimeRange" setting.
DEFAULT_DAYTIME = (7 * 60, 20 * 60)


def parse_daytime_range(value: Any) -> tuple[int, int]:
    """Parse the app's "HH:MM-HH:MM" day range into minutes after midnight."""
    try:
        start_s, end_s = str(value).split("-")
        sh, sm = (int(x) for x in start_s.split(":"))
        eh, em = (int(x) for x in end_s.split(":"))
    except (TypeError, ValueError):
        return DEFAULT_DAYTIME
    start, end = sh * 60 + sm, eh * 60 + em
    if not (0 <= start < end <= 24 * 60):
        return DEFAULT_DAYTIME
    return start, end


def _at(day: date, minutes: int, tz: tzinfo) -> datetime:
    return datetime(day.year, day.month, day.day, minutes // 60, minutes % 60, tzinfo=tz)


def _overlap(activity: Activity, start: datetime, end: datetime, now: datetime) -> timedelta:
    lo = max(activity.start, start)
    hi = min(activity.effective_end(now), end, now)
    return hi - lo if hi > lo else timedelta(0)


def _ms_to_dt(value: Any) -> datetime | None:
    if isinstance(value, (int, float)) and value > 0:
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    return None


def _num(value: Any) -> float:
    return float(value) if isinstance(value, (int, float)) else 0.0


@dataclass(slots=True)
class ActivityType:
    """An activity type (built-in or user-defined)."""

    uid: str
    name: str
    icon: str
    has_duration: bool
    builtin: bool

    @classmethod
    def from_doc(cls, doc: dict[str, Any]) -> ActivityType:
        uid = str(doc.get("uid") or doc["_id"])
        builtin = BUILTIN_TYPES.get(uid)
        title = str(doc.get("title") or "").strip()
        return cls(
            uid=uid,
            name=title or (builtin[0] if builtin else uid.replace("_", " ").capitalize()),
            icon=builtin[1] if builtin else "mdi:star-outline",
            has_duration=is_true(doc.get("hasDuration"))
            if "hasDuration" in doc
            else bool(builtin and builtin[2]),
            builtin=builtin is not None,
        )

    @classmethod
    def fallback(cls, uid: str) -> ActivityType:
        return cls.from_doc({"_id": uid})


@dataclass(slots=True)
class Activity:
    """One logged activity (a "daily action" in Baby Daybook's data model)."""

    uid: str
    type: str
    start: datetime
    end: datetime | None
    duration_ms: float
    in_progress: bool
    paused_at: datetime | None
    side: str
    left_ms: float
    right_ms: float
    volume: float
    amount: float
    amount_unit: str
    temperature: float
    reaction: str
    pee: bool
    poo: bool
    hair_wash: bool
    notes: str
    group_uid: str
    user_uid: str
    deleted: bool

    @classmethod
    def from_doc(cls, doc: dict[str, Any]) -> Activity | None:
        start = _ms_to_dt(doc.get("startMillis"))
        if start is None:
            return None
        in_progress = is_true(doc.get("inProgress"))
        end = _ms_to_dt(doc.get("endMillis"))
        pause = _ms_to_dt(doc.get("pauseMillis"))
        return cls(
            uid=str(doc.get("uid") or doc["_id"]),
            type=str(doc.get("type") or "other"),
            start=start,
            end=end,
            duration_ms=_num(doc.get("duration")),
            in_progress=in_progress,
            # A paused timer has inProgress=false, a pause time and no end.
            paused_at=pause if (not in_progress and end is None) else None,
            side=str(doc.get("side") or ""),
            left_ms=_num(doc.get("leftDuration")),
            right_ms=_num(doc.get("rightDuration")),
            volume=_num(doc.get("volume")),
            amount=_num(doc.get("amount")),
            amount_unit=str(doc.get("amountUnit") or ""),
            temperature=_num(doc.get("temperature")),
            reaction=str(doc.get("reaction") or ""),
            pee=is_true(doc.get("pee")),
            poo=is_true(doc.get("poo")),
            hair_wash=is_true(doc.get("hairWash")),
            notes=str(doc.get("notes") or ""),
            group_uid=str(doc.get("groupUid") or ""),
            user_uid=str(doc.get("userUid") or ""),
            deleted=is_true(doc.get("deleted")),
        )

    @property
    def timer_active(self) -> bool:
        """True while a timer is running or paused."""
        return self.in_progress or self.paused_at is not None

    def elapsed(self, now: datetime) -> timedelta:
        """Duration so far (running), until the pause (paused) or the final duration."""
        if self.in_progress:
            return max(now - self.start, timedelta(0))
        if self.paused_at is not None:
            return max(self.paused_at - self.start, timedelta(0))
        if self.duration_ms > 0:
            return timedelta(milliseconds=self.duration_ms)
        if self.end is not None:
            return max(self.end - self.start, timedelta(0))
        return timedelta(0)

    def effective_end(self, now: datetime) -> datetime:
        """End time used for overlap calculations."""
        return self.start + self.elapsed(now)


@dataclass(slots=True)
class BabyData:
    """Everything cached for one baby."""

    uid: str
    name: str
    birthday: datetime | None = None
    types: dict[str, ActivityType] = field(default_factory=dict)
    groups: dict[str, str] = field(default_factory=dict)
    activities: dict[str, Activity] = field(default_factory=dict)
    imperial: bool = False
    daytime: tuple[int, int] = DEFAULT_DAYTIME
    view: BabyView | None = None

    def refresh_view(self, now: datetime, tz: tzinfo) -> BabyView:
        """Compute everything the entities show, once per update.

        A busy account has tens of thousands of activities, so entities must
        never scan or sort the full history themselves.
        """
        visible = self.visible(now)
        last: dict[str, Activity] = {}
        last_ended: dict[str, Activity] = {}
        timers: dict[str, Activity] = {}
        last_feeding: Activity | None = None
        recently_used: set[str] = set()
        used_cutoff = now - RECENTLY_USED
        for activity in visible:
            last.setdefault(activity.type, activity)
            if activity.timer_active:
                timers.setdefault(activity.type, activity)
            elif activity.type not in last_ended:
                last_ended[activity.type] = activity
            if last_feeding is None and activity.type in FEEDING_EVENT_TYPES:
                last_feeding = activity
            if activity.start >= used_cutoff:
                recently_used.add(activity.type)

        today = now.astimezone(tz).date()
        day_start = _at(today, 0, tz)
        self.view = BabyView(
            now=now,
            recent=visible[:RECENT_LIMIT],
            last_by_type=last,
            last_ended=last_ended,
            active_timers=timers,
            last_feeding=last_feeding,
            recently_used=recently_used,
            today=self._day_stats(visible, day_start, now),
            sleep=self._sleep_summary(visible, today, now, tz),
        )
        return self.view

    def _sleep_summary(
        self, visible: list[Activity], today: date, now: datetime, tz: tzinfo
    ) -> SleepSummary:
        """Day sleep so far today and the current or most recent night.

        Each sleep is counted whole, in the bucket where most of it falls, not
        sliced at the day/night boundary. So a morning lie-in that ends after
        wake-up hour counts entirely as night sleep instead of leaking its tail
        into a phantom nap, and a daytime nap is counted in full.
        """
        day_from, day_to = self.daytime
        day_start = _at(today, day_from, tz)
        day_end = _at(today, day_to, tz)
        yesterday, tomorrow = today - timedelta(days=1), today + timedelta(days=1)
        if now < day_end:
            # Early morning (night still going) or daytime (last night is over).
            night = (_at(yesterday, day_to, tz), day_start)
        else:
            night = (day_end, _at(tomorrow, day_from, tz))

        summary = SleepSummary(night_start=night[0], night_end=night[1])
        horizon = night[0] - timedelta(days=1)
        for activity in visible:
            if activity.start < horizon:
                break
            if activity.type != "sleeping":
                continue
            dur = activity.elapsed(now)
            night_ov = _overlap(activity, night[0], night[1], now)
            day_ov = _overlap(activity, day_start, day_end, now)
            if night_ov > timedelta(0) and night_ov >= day_ov:
                # Primarily a night sleep: count the whole session as night.
                summary.night += dur
                summary.night_sessions += 1
            elif day_start <= activity.start < day_end:
                # A nap that started within today's daytime window.
                summary.day += dur
                summary.naps += 1
        summary.night_in_progress = night[0] <= now < night[1]
        return summary

    # ---- lookups -------------------------------------------------------

    def type_info(self, uid: str) -> ActivityType:
        return self.types.get(uid) or ActivityType.fallback(uid)

    def visible(self, now: datetime) -> list[Activity]:
        """Non-deleted activities, newest first, ignoring far-future entries."""
        cutoff = now + timedelta(minutes=1)
        items = [a for a in self.activities.values() if not a.deleted and a.start <= cutoff]
        items.sort(key=lambda a: (a.start, a.uid), reverse=True)
        return items

    def last_by_type(self, now: datetime) -> dict[str, Activity]:
        latest: dict[str, Activity] = {}
        for activity in self.visible(now):
            latest.setdefault(activity.type, activity)
        return latest

    def active_timers(self, now: datetime) -> dict[str, Activity]:
        timers: dict[str, Activity] = {}
        for activity in self.visible(now):
            if activity.timer_active:
                timers.setdefault(activity.type, activity)
        return timers

    # ---- presentation --------------------------------------------------

    def describe(self, activity: Activity, now: datetime, live: bool = True) -> str:
        """Short human readable details, e.g. 'Formula · 120 mL'.

        With ``live=False`` a running or paused timer is described without its
        elapsed time, so the text only changes when something actually happens.
        Use that for entity states: a state that ticks every minute floods the
        logbook and history.
        """
        parts: list[str] = []
        if group := self.groups.get(activity.group_uid):
            parts.append(group)
        if activity.type in ("diaper_change", "potty"):
            if activity.pee and activity.poo:
                parts.append("Wet + dirty")
            elif activity.pee:
                parts.append("Wet")
            elif activity.poo:
                parts.append("Dirty")
            else:
                parts.append("Dry")
        if activity.volume > 0:
            parts.append(self.format_volume(activity.volume))
        if activity.amount > 0:
            parts.append(f"{activity.amount:g} {activity.amount_unit}".strip())
        if activity.type == "temperature" and activity.temperature > 0:
            parts.append(self.format_temperature(activity.temperature))
        if activity.side:
            parts.append(activity.side.capitalize())
        if self.type_info(activity.type).has_duration:
            minutes = int(activity.elapsed(now).total_seconds() // 60)
            text = f"{minutes // 60}h {minutes % 60}m" if minutes >= 60 else f"{minutes}m"
            if activity.in_progress:
                text = f"{text} (running)" if live else "running"
            elif activity.paused_at is not None:
                text = f"{text} (paused)" if live else "paused"
            parts.append(text)
        if activity.reaction:
            parts.append(activity.reaction.capitalize())
        if activity.hair_wash:
            parts.append("Hair wash")
        return " · ".join(parts)

    def format_volume(self, ml: float) -> str:
        if self.imperial:
            return f"{ml / ML_PER_FL_OZ:.1f}".removesuffix(".0") + " oz"
        return f"{ml:.0f} mL"

    def format_temperature(self, celsius: float) -> str:
        if self.imperial:
            return f"{celsius * 1.8 + 32:.1f} °F"
        return f"{celsius:.1f} °C"

    def as_dict(self, activity: Activity, now: datetime) -> dict[str, Any]:
        """Serialisable representation used in entity attributes."""
        info = self.type_info(activity.type)
        data: dict[str, Any] = {
            "id": activity.uid,
            "type": activity.type,
            "name": info.name,
            "start": activity.start.isoformat(),
            "details": self.describe(activity, now),
        }
        if info.has_duration:
            data["duration_minutes"] = round(activity.elapsed(now).total_seconds() / 60, 1)
            if activity.end:
                data["end"] = activity.end.isoformat()
        if activity.timer_active:
            data["in_progress"] = activity.in_progress
            data["paused"] = activity.paused_at is not None
        if activity.group_uid and activity.group_uid in self.groups:
            data["group"] = self.groups[activity.group_uid]
        if activity.side:
            data["side"] = activity.side
        if activity.left_ms or activity.right_ms:
            data["left_minutes"] = round(activity.left_ms / 60000, 1)
            data["right_minutes"] = round(activity.right_ms / 60000, 1)
        if activity.volume:
            data["volume_ml"] = round(activity.volume, 1)
            if self.imperial:
                data["volume_oz"] = round(activity.volume / ML_PER_FL_OZ, 2)
        if activity.amount:
            data["amount"] = activity.amount
            data["amount_unit"] = activity.amount_unit
        if activity.type == "temperature" and activity.temperature:
            data["temperature_c"] = round(activity.temperature, 2)
            if self.imperial:
                data["temperature_f"] = round(activity.temperature * 1.8 + 32, 1)
        if activity.type in ("diaper_change", "potty"):
            data["pee"] = activity.pee
            data["poo"] = activity.poo
        if activity.reaction:
            data["reaction"] = activity.reaction
        if activity.notes:
            data["notes"] = activity.notes
        return data

    # ---- daily statistics ----------------------------------------------

    def day_stats(self, day_start: datetime, now: datetime) -> DayStats:
        """Statistics for activities from `day_start` until `now`."""
        return self._day_stats(self.visible(now), day_start, now)

    def _day_stats(
        self, visible: list[Activity], day_start: datetime, now: datetime
    ) -> DayStats:
        stats = DayStats()
        # Only sessions that could overlap today matter; `visible` is newest
        # first, so stop once we are well before the start of the day.
        horizon = day_start - timedelta(days=2)
        for activity in visible:
            if activity.start < horizon:
                break
            info = self.type_info(activity.type)
            if info.has_duration:
                # Count time that overlaps today, including sessions that began yesterday.
                overlap_start = max(activity.start, day_start)
                overlap_end = min(activity.effective_end(now), now)
                if overlap_end > overlap_start:
                    stats.duration[activity.type] = (
                        stats.duration.get(activity.type, timedelta(0))
                        + (overlap_end - overlap_start)
                    )
            if activity.start < day_start:
                continue
            stats.count[activity.type] = stats.count.get(activity.type, 0) + 1
            if activity.volume:
                stats.volume[activity.type] = stats.volume.get(activity.type, 0) + activity.volume
            if activity.type == "diaper_change":
                stats.wet += activity.pee
                stats.dirty += activity.poo
        return stats


@dataclass(slots=True)
class DayStats:
    """Aggregates for one day."""

    count: dict[str, int] = field(default_factory=dict)
    duration: dict[str, timedelta] = field(default_factory=dict)
    volume: dict[str, float] = field(default_factory=dict)
    wet: int = 0
    dirty: int = 0


@dataclass(slots=True)
class SleepSummary:
    """Sleep split by the baby's day/night hours, as the app does."""

    night_start: datetime
    night_end: datetime
    day: timedelta = timedelta(0)
    naps: int = 0
    night: timedelta = timedelta(0)
    night_sessions: int = 0
    night_in_progress: bool = False


@dataclass(slots=True)
class BabyView:
    """Precomputed values for entities, refreshed on every coordinator update."""

    now: datetime
    recent: list[Activity]
    last_by_type: dict[str, Activity]
    last_ended: dict[str, Activity]
    active_timers: dict[str, Activity]
    last_feeding: Activity | None
    recently_used: set[str]
    today: DayStats
    sleep: SleepSummary
