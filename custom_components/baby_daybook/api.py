"""Minimal async client for the Firebase backend used by Baby Daybook.

Baby Daybook has no public API. The mobile apps sync through Google Firebase
(Firebase Auth + Cloud Firestore), and this module talks to the same REST
endpoints with the signed-in user's own credentials. All access is still
governed by Baby Daybook's Firestore security rules, so it can only read data
that the account can already see in the app.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
import logging
import time
from typing import Any
from urllib.parse import quote

import aiohttp

from .const import (
    ANDROID_CERT_SHA1,
    ANDROID_PACKAGE,
    FIREBASE_API_KEY,
    FIREBASE_PROJECT_ID,
)

_LOGGER = logging.getLogger(__name__)

IDENTITY_URL = "https://identitytoolkit.googleapis.com/v1"
TOKEN_URL = "https://securetoken.googleapis.com/v1/token"
DOCUMENTS_ROOT = f"projects/{FIREBASE_PROJECT_ID}/databases/(default)/documents"
FIRESTORE_URL = f"https://firestore.googleapis.com/v1/{DOCUMENTS_ROOT}"
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=60)

# Firebase Auth error codes that mean the stored credentials are no longer usable.
_AUTH_FAILURE_CODES = (
    "INVALID_PASSWORD",
    "INVALID_LOGIN_CREDENTIALS",
    "EMAIL_NOT_FOUND",
    "USER_DISABLED",
    "USER_NOT_FOUND",
    "TOKEN_EXPIRED",
    "INVALID_REFRESH_TOKEN",
    "INVALID_GRANT_TYPE",
    "MISSING_REFRESH_TOKEN",
    "INVALID_EMAIL",
)


class BabyDaybookError(Exception):
    """Base error."""


class BabyDaybookAuthError(BabyDaybookError):
    """Credentials are invalid or expired."""


class BabyDaybookApiError(BabyDaybookError):
    """The backend returned an unexpected error or could not be reached."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def _android_headers() -> dict[str, str]:
    # The app's API key is restricted to the Android app, so Google rejects
    # requests that don't identify themselves as coming from it.
    return {"X-Android-Package": ANDROID_PACKAGE, "X-Android-Cert": ANDROID_CERT_SHA1}


def _firebase_error_code(payload: Any) -> str:
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict):
            return str(err.get("message", ""))
        if isinstance(err, str):
            return err
    return ""


async def _read_json(response: aiohttp.ClientResponse) -> Any:
    try:
        return await response.json(content_type=None)
    except (aiohttp.ContentTypeError, ValueError):
        return {"error": {"message": (await response.text())[:200]}}


async def async_sign_in_with_email(
    session: aiohttp.ClientSession, email: str, password: str
) -> tuple[str, str]:
    """Sign in with email/password. Returns (refresh_token, user_id)."""
    try:
        async with session.post(
            f"{IDENTITY_URL}/accounts:signInWithPassword",
            params={"key": FIREBASE_API_KEY},
            headers=_android_headers(),
            json={"email": email, "password": password, "returnSecureToken": True},
            timeout=REQUEST_TIMEOUT,
        ) as response:
            payload = await _read_json(response)
            if response.status != 200:
                code = _firebase_error_code(payload)
                if response.status == 400 and code.startswith(_AUTH_FAILURE_CODES):
                    raise BabyDaybookAuthError(code)
                raise BabyDaybookApiError(f"Sign-in failed: {code}", response.status)
    except (aiohttp.ClientError, TimeoutError) as err:
        raise BabyDaybookApiError(f"Could not reach Firebase: {err}") from err
    return payload["refreshToken"], payload["localId"]


async def async_send_password_reset(session: aiohttp.ClientSession, email: str) -> None:
    """Ask Firebase to email a "set a new password" link to the account.

    Accounts created with the app's emailed-code login have no password; this
    standard Firebase flow lets the owner add one so the integration can sign in.
    """
    try:
        async with session.post(
            f"{IDENTITY_URL}/accounts:sendOobCode",
            params={"key": FIREBASE_API_KEY},
            headers=_android_headers(),
            json={"requestType": "PASSWORD_RESET", "email": email},
            timeout=REQUEST_TIMEOUT,
        ) as response:
            payload = await _read_json(response)
            if response.status != 200:
                code = _firebase_error_code(payload)
                if response.status == 400 and code.startswith(("EMAIL_NOT_FOUND", "INVALID_EMAIL")):
                    raise BabyDaybookAuthError(code)
                raise BabyDaybookApiError(f"Password reset failed: {code}", response.status)
    except (aiohttp.ClientError, TimeoutError) as err:
        raise BabyDaybookApiError(f"Could not reach Firebase: {err}") from err


# --------------------------------------------------------------------------
# Firestore value decoding
# --------------------------------------------------------------------------


def parse_timestamp(value: str) -> datetime:
    """Parse an RFC 3339 timestamp from Firestore (which may carry nanoseconds)."""
    value = value.rstrip("Z")
    if "." in value:
        base, frac = value.split(".", 1)
        value = f"{base}.{frac[:6].ljust(6, '0')}"
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


def format_timestamp(value: datetime) -> str:
    """Format a datetime for a Firestore timestampValue."""
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def decode_value(value: dict[str, Any]) -> Any:
    """Decode a single Firestore REST value."""
    if "nullValue" in value:
        return None
    if "stringValue" in value:
        return value["stringValue"]
    if "booleanValue" in value:
        return value["booleanValue"]
    if "integerValue" in value:
        return int(value["integerValue"])
    if "doubleValue" in value:
        return float(value["doubleValue"])
    if "timestampValue" in value:
        return parse_timestamp(value["timestampValue"])
    if "arrayValue" in value:
        return [decode_value(v) for v in value["arrayValue"].get("values", [])]
    if "mapValue" in value:
        return decode_fields(value["mapValue"].get("fields", {}))
    if "referenceValue" in value:
        return value["referenceValue"]
    return None


def decode_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """Decode a Firestore REST fields map."""
    return {key: decode_value(val) for key, val in fields.items()}


def decode_document(document: dict[str, Any]) -> dict[str, Any]:
    """Decode a Firestore document, adding its id as `_id`."""
    data = decode_fields(document.get("fields", {}))
    data["_id"] = document["name"].rsplit("/", 1)[-1]
    return data


def baby_doc_id(baby_uid: str) -> str:
    """Return the Firestore document id for a baby."""
    return baby_uid if baby_uid.startswith("babyUid_") else f"babyUid_{baby_uid}"


# --------------------------------------------------------------------------
# Client
# --------------------------------------------------------------------------


class BabyDaybookApi:
    """Authenticated Firestore client for one Baby Daybook account."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        refresh_token: str,
        on_refresh_token: Callable[[str], Awaitable[None] | None] | None = None,
    ) -> None:
        self._session = session
        self._refresh_token = refresh_token
        self._on_refresh_token = on_refresh_token
        self._id_token: str | None = None
        self._expires_at = 0.0
        self._user_id: str | None = None
        self._lock = asyncio.Lock()

    @property
    def refresh_token(self) -> str:
        """Current refresh token (Firebase may rotate it)."""
        return self._refresh_token

    @property
    def user_id(self) -> str | None:
        """Firebase user id, known after the first token refresh."""
        return self._user_id

    async def async_get_id_token(self, force: bool = False) -> str:
        """Return a valid ID token, refreshing it if needed."""
        async with self._lock:
            if not force and self._id_token and self._expires_at - time.time() > 60:
                return self._id_token
            try:
                async with self._session.post(
                    TOKEN_URL,
                    params={"key": FIREBASE_API_KEY},
                    headers=_android_headers(),
                    data={
                        "grant_type": "refresh_token",
                        "refresh_token": self._refresh_token,
                    },
                    timeout=REQUEST_TIMEOUT,
                ) as response:
                    payload = await _read_json(response)
                    if response.status != 200:
                        code = _firebase_error_code(payload)
                        if response.status in (400, 401, 403) and code.startswith(
                            _AUTH_FAILURE_CODES
                        ):
                            raise BabyDaybookAuthError(code)
                        raise BabyDaybookApiError(
                            f"Token refresh failed: {code}", response.status
                        )
            except (aiohttp.ClientError, TimeoutError) as err:
                raise BabyDaybookApiError(f"Could not reach Firebase: {err}") from err

            self._id_token = payload["id_token"]
            self._expires_at = time.time() + int(payload.get("expires_in", 3600))
            self._user_id = payload.get("user_id", self._user_id)
            new_refresh = payload.get("refresh_token")
            if new_refresh and new_refresh != self._refresh_token:
                self._refresh_token = new_refresh
                if self._on_refresh_token:
                    result = self._on_refresh_token(new_refresh)
                    if asyncio.iscoroutine(result):
                        await result
            return self._id_token

    async def _request(
        self, method: str, url: str, *, json: Any = None, params: Any = None
    ) -> Any:
        for attempt in range(2):
            token = await self.async_get_id_token(force=attempt > 0)
            try:
                async with self._session.request(
                    method,
                    url,
                    json=json,
                    params=params,
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=REQUEST_TIMEOUT,
                ) as response:
                    payload = await _read_json(response)
                    if response.status == 401 and attempt == 0:
                        continue
                    if response.status == 401:
                        raise BabyDaybookAuthError("Firestore rejected the token")
                    if response.status >= 400:
                        detail = _firebase_error_code(payload) or str(payload)[:200]
                        raise BabyDaybookApiError(
                            f"Firestore {method} failed ({response.status}): {detail}",
                            response.status,
                        )
                    return payload
            except (aiohttp.ClientError, TimeoutError) as err:
                raise BabyDaybookApiError(f"Could not reach Firestore: {err}") from err
        raise BabyDaybookApiError("unreachable")

    async def async_get_document(self, path: str) -> dict[str, Any] | None:
        """Get a single document, or None if it does not exist."""
        try:
            payload = await self._request("GET", f"{FIRESTORE_URL}/{quote(path)}")
        except BabyDaybookApiError as err:
            if err.status == 404:
                return None
            raise
        return decode_document(payload)

    async def async_list_collection(self, path: str) -> list[dict[str, Any]]:
        """List every document in a collection (including soft-deleted ones)."""
        documents: list[dict[str, Any]] = []
        page_token: str | None = None
        while True:
            params = {"pageSize": "1000"}
            if page_token:
                params["pageToken"] = page_token
            payload = await self._request(
                "GET", f"{FIRESTORE_URL}/{quote(path)}", params=params
            )
            documents.extend(decode_document(d) for d in payload.get("documents", []))
            page_token = payload.get("nextPageToken")
            if not page_token:
                return documents

    async def async_query_changed_since(
        self, parent: str, collection: str, since: datetime
    ) -> list[dict[str, Any]]:
        """Return documents in a sub-collection whose server time (svt) is after `since`."""
        body = {
            "structuredQuery": {
                "from": [{"collectionId": collection}],
                "where": {
                    "fieldFilter": {
                        "field": {"fieldPath": "svt"},
                        "op": "GREATER_THAN",
                        "value": {"timestampValue": format_timestamp(since)},
                    }
                },
                "orderBy": [{"field": {"fieldPath": "svt"}, "direction": "ASCENDING"}],
            }
        }
        payload = await self._request(
            "POST", f"{FIRESTORE_URL}/{quote(parent)}:runQuery", json=body
        )
        return [decode_document(row["document"]) for row in payload if "document" in row]

    async def async_list_babies(self) -> list[dict[str, Any]]:
        """Return all non-deleted babies the user owns or has been invited to."""
        if self._user_id is None:
            await self.async_get_id_token()
        user_path = f"userData/{self._user_id}"
        created, accepted = await asyncio.gather(
            self.async_list_collection(f"{user_path}/createdBabies"),
            self.async_list_collection(f"{user_path}/acceptedInvites"),
        )
        baby_ids: list[str] = []
        for link in (*created, *accepted):
            if is_true(link.get("deleted")):
                continue
            uid = str(link.get("babyUid") or link["_id"]).removeprefix("babyUid_")
            if uid not in baby_ids:
                baby_ids.append(uid)

        babies = await asyncio.gather(
            *(self.async_get_document(f"babyData/{baby_doc_id(uid)}") for uid in baby_ids)
        )
        result = []
        for uid, baby in zip(baby_ids, babies, strict=True):
            if baby is None or is_true(baby.get("deleted")):
                continue
            baby.setdefault("uid", uid)
            baby.pop("photoBase64", None)  # can be large; not needed
            result.append(baby)
        return result


def is_true(value: Any) -> bool:
    """Baby Daybook stores booleans as either bools or 0/1 integers."""
    return value is True or value == 1
