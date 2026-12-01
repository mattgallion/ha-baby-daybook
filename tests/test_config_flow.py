"""Config flow tests."""

from __future__ import annotations

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.baby_daybook.api import IDENTITY_URL
from custom_components.baby_daybook.const import DOMAIN

from .conftest import USER, FakeBackend


async def test_email_flow(hass: HomeAssistant, backend: FakeBackend) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "email"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "me@example.com", "password": "pw"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == USER
    assert result["data"] == {"refresh_token": "refresh-rotated", "user_id": USER}
    assert "password" not in result["data"]


async def test_email_flow_bad_password(hass: HomeAssistant, backend: FakeBackend) -> None:
    backend.mock.clear_requests()
    backend.mock.post(
        f"{IDENTITY_URL}/accounts:signInWithPassword",
        status=400,
        json={"error": {"message": "INVALID_LOGIN_CREDENTIALS"}},
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "email"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "me@example.com", "password": "bad"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_token_flow(hass: HomeAssistant, backend: FakeBackend) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "token"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"refresh_token": " abc "})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Baby Daybook (Ada)"


async def test_set_password_then_sign_in(hass: HomeAssistant, backend: FakeBackend) -> None:
    backend.mock.post(f"{IDENTITY_URL}/accounts:sendOobCode", json={"email": "me@example.com"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "set_password"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": " me@example.com "})
    assert result["step_id"] == "password_sent"
    assert result["description_placeholders"] == {"email": "me@example.com"}
    sent = [c for c in backend.mock.mock_calls if ":sendOobCode" in str(c[1])]
    assert sent[0][2] == {"requestType": "PASSWORD_RESET", "email": "me@example.com"}

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "email"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "me@example.com", "password": "newpw1"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_set_password_unknown_email(hass: HomeAssistant, backend: FakeBackend) -> None:
    backend.mock.post(
        f"{IDENTITY_URL}/accounts:sendOobCode", status=400, json={"error": {"message": "EMAIL_NOT_FOUND"}}
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "set_password"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": "nobody@example.com"})
    assert result["errors"] == {"base": "email_not_found"}
