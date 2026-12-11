"""Constants for the Baby Daybook integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "baby_daybook"

CONF_REFRESH_TOKEN: Final = "refresh_token"
CONF_USER_ID: Final = "user_id"
CONF_RECENT_COUNT: Final = "recent_count"

DEFAULT_SCAN_INTERVAL: Final = timedelta(seconds=30)
FULL_RESYNC_INTERVAL: Final = timedelta(hours=6)
# When a poll fails, back off up to this long and, after this many consecutive
# failures, try one full resync to recover instead of hammering the backend.
MAX_BACKOFF_INTERVAL: Final = timedelta(minutes=30)
RECOVER_AFTER_FAILURES: Final = 2
DEFAULT_RECENT_COUNT: Final = 15

# Firebase project used by the Baby Daybook Android app. These identify the app
# to Google; they are public values embedded in every copy of the app.
FIREBASE_API_KEY: Final = "AIzaSyDIjjUS-7888pKeaVgNM1g2lSLOX4i6Na8"
FIREBASE_PROJECT_ID: Final = "baby-daybook-app"
ANDROID_PACKAGE: Final = "com.drillyapps.babydaybook"
ANDROID_CERT_SHA1: Final = "F63803E1E071269A0DDAB71664A1A55F6F27F8D4"

# Built-in activity types: uid -> (English name, mdi icon, has_duration)
BUILTIN_TYPES: Final[dict[str, tuple[str, str, bool]]] = {
    "breastfeeding": ("Breastfeeding", "mdi:mother-nurse", True),
    "bottle": ("Bottle", "mdi:baby-bottle-outline", False),
    "diaper_change": ("Diaper change", "mdi:human-baby-changing-table", False),
    "sleeping": ("Sleep", "mdi:sleep", True),
    "food": ("Food", "mdi:food-apple-outline", False),
    "pump": ("Pump", "mdi:water-pump", False),
    "drink": ("Drink", "mdi:cup-water", False),
    "bath": ("Bath", "mdi:bathtub-outline", False),
    "potty": ("Potty", "mdi:toilet", False),
    "toothbrushing": ("Toothbrushing", "mdi:toothbrush", False),
    "medicine": ("Medicine", "mdi:pill", False),
    "temperature": ("Temperature", "mdi:thermometer", False),
    "doctor_visit": ("Doctor visit", "mdi:stethoscope", False),
    "vaccination": ("Vaccination", "mdi:needle", False),
    "symptom": ("Symptom", "mdi:emoticon-sick-outline", False),
    "crying": ("Crying", "mdi:emoticon-cry-outline", True),
    "tummy_time": ("Tummy time", "mdi:baby", True),
    "walking_outside": ("Walk outside", "mdi:baby-carriage", True),
    "playtime": ("Playtime", "mdi:toy-brick-outline", True),
    "other": ("Other", "mdi:pencil-outline", False),
}

# Types whose "last ..." sensor is enabled by default. Everything else is
# created but disabled so the entity list stays manageable.
DEFAULT_ENABLED_TYPES: Final = frozenset(
    {
        "breastfeeding",
        "bottle",
        "diaper_change",
        "sleeping",
        "pump",
        "food",
        "medicine",
        "temperature",
    }
)
