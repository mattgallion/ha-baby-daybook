"""Fixtures: a fake Firebase backend for Baby Daybook."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.baby_daybook.api import FIRESTORE_URL, TOKEN_URL, IDENTITY_URL

USER = "user123"
BABY = "baby456"
PARENT = f"{FIRESTORE_URL}/babyData/babyUid_{BABY}"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable custom integrations."""
    yield


def encode(value: Any) -> dict[str, Any]:
    if isinstance(value, bool):
        return {"booleanValue": value}
    if isinstance(value, int):
        return {"integerValue": str(value)}
    if isinstance(value, float):
        return {"doubleValue": value}
    if isinstance(value, datetime):
        return {"timestampValue": value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f") + "123Z"}
    return {"stringValue": str(value)}


def doc(path: str, **fields: Any) -> dict[str, Any]:
    return {
        "name": f"projects/baby-daybook-app/databases/(default)/documents/{path}",
        "fields": {k: encode(v) for k, v in fields.items()},
    }


def ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


def action(uid: str, type_: str, start: datetime, svt: datetime, **extra: Any) -> dict[str, Any]:
    fields = {
        "uid": uid,
        "type": type_,
        "startMillis": ms(start),
        "endMillis": 0,
        "pauseMillis": 0,
        "inProgress": 0,
        "volume": 0,
        "pee": 0,
        "poo": 0,
        "groupUid": "",
        "notes": "",
        "svt": svt,
    }
    fields.update(extra)
    return doc(f"babyData/babyUid_{BABY}/dailyActions/{uid}", **fields)


class FakeBackend:
    """Registers canned Firebase responses."""

    def __init__(self, mock: AiohttpClientMocker) -> None:
        self.mock = mock
        now = datetime.now(UTC)
        self.now = now
        self.svt = now - timedelta(minutes=1)
        self.actions = [
            action("a1", "bottle", now - timedelta(hours=2), self.svt, volume=120, groupUid="g1"),
            action("a2", "diaper_change", now - timedelta(hours=1), self.svt, pee=1, poo=0),
            action(
                "a3",
                "sleeping",
                now - timedelta(hours=4),
                self.svt,
                endMillis=ms(now - timedelta(hours=3)),
                duration=3_600_000,
            ),
            action(
                "a0",
                "breastfeeding",
                now - timedelta(hours=6),
                self.svt,
                endMillis=ms(now - timedelta(hours=5, minutes=40)),
                duration=1_200_000,
                side="left",
            ),
            action("t1", "temperature", now - timedelta(hours=3), self.svt, temperature=37.4),
        ]
        self.created_babies = [doc(f"userData/{USER}/createdBabies/{BABY}", babyUid=BABY)]
        self.accepted_invites: list[dict[str, Any]] = []
        self.query_rows: list[dict[str, Any]] = [{"readTime": "x"}]
        self.query_status = 200

    def register(self) -> None:
        m = self.mock
        m.clear_requests()
        m.post(
            TOKEN_URL,
            json={
                "id_token": "idtok",
                "refresh_token": "refresh-rotated",
                "user_id": USER,
                "expires_in": "3600",
            },
        )
        m.post(
            f"{IDENTITY_URL}/accounts:signInWithPassword",
            json={"refreshToken": "refresh-1", "localId": USER, "idToken": "x", "expiresIn": "3600"},
        )
        m.get(
            f"{FIRESTORE_URL}/userData/{USER}/createdBabies",
            json={"documents": self.created_babies},
        )
        m.get(
            f"{FIRESTORE_URL}/userData/{USER}/acceptedInvites",
            json={"documents": self.accepted_invites},
        )
        m.get(
            PARENT,
            json=doc(f"babyData/babyUid_{BABY}", uid=BABY, name="Ada", birthdayMillis=ms(self.now - timedelta(days=90))),
        )
        m.get(
            f"{PARENT}/daTypes",
            json={
                "documents": [
                    doc(f"babyData/babyUid_{BABY}/daTypes/bottle", uid="bottle", title="", hasDuration=False),
                    doc(f"babyData/babyUid_{BABY}/daTypes/sleeping", uid="sleeping", title="", hasDuration=True),
                    doc(f"babyData/babyUid_{BABY}/daTypes/diaper_change", uid="diaper_change", title=""),
                    doc(f"babyData/babyUid_{BABY}/daTypes/breastfeeding", uid="breastfeeding", title="", hasDuration=True),
                ]
            },
        )
        m.get(
            f"{PARENT}/groups",
            json={"documents": [doc(f"babyData/babyUid_{BABY}/groups/g1", uid="g1", title="Formula", daType="bottle")]},
        )
        m.get(f"{PARENT}/dailyActions", json={"documents": self.actions})
        m.post(f"{PARENT}:runQuery", json=self.query_rows, status=self.query_status)


@pytest.fixture
def backend(aioclient_mock: AiohttpClientMocker) -> FakeBackend:
    fake = FakeBackend(aioclient_mock)
    fake.register()
    return fake
