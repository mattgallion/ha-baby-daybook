"""Config flow for Baby Daybook."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    BabyDaybookApi,
    BabyDaybookAuthError,
    BabyDaybookError,
    async_send_password_reset,
    async_sign_in_with_email,
)
from .const import (
    CONF_RECENT_COUNT,
    CONF_REFRESH_TOKEN,
    CONF_USER_ID,
    DEFAULT_RECENT_COUNT,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

EMAIL_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): TextSelector(
            TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
        ),
        vol.Required(CONF_PASSWORD): TextSelector(
            TextSelectorConfig(
                type=TextSelectorType.PASSWORD, autocomplete="current-password"
            )
        ),
    }
)
SET_PASSWORD_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): TextSelector(
            TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
        )
    }
)
TOKEN_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_REFRESH_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)


class BabyDaybookConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Baby Daybook."""

    VERSION = 1
    _email: str = ""

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return BabyDaybookOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the user pick how to sign in."""
        return self.async_show_menu(step_id="user", menu_options=["email", "set_password", "token"])

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle expired credentials."""
        return self.async_show_menu(step_id="reauth", menu_options=["email", "set_password", "token"])

    async def async_step_email(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Sign in with the email and password of the Baby Daybook account."""
        errors: dict[str, str] = {}
        if user_input is not None:
            session = async_get_clientsession(self.hass)
            try:
                refresh_token, _ = await async_sign_in_with_email(
                    session, user_input[CONF_EMAIL].strip(), user_input[CONF_PASSWORD]
                )
                return await self._async_finish(refresh_token, user_input[CONF_EMAIL])
            except BabyDaybookAuthError:
                errors["base"] = "invalid_auth"
            except BabyDaybookError:
                _LOGGER.exception("Error signing in to Baby Daybook")
                errors["base"] = "cannot_connect"
        return self.async_show_form(
            step_id="email",
            data_schema=self.add_suggested_values_to_schema(
                EMAIL_SCHEMA, user_input or {CONF_EMAIL: self._email}
            ),
            errors=errors,
        )

    async def async_step_set_password(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Email the user a link to add a password to a code-login account."""
        errors: dict[str, str] = {}
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            try:
                await async_send_password_reset(async_get_clientsession(self.hass), email)
            except BabyDaybookAuthError:
                errors["base"] = "email_not_found"
            except BabyDaybookError:
                _LOGGER.exception("Error requesting Baby Daybook password email")
                errors["base"] = "cannot_connect"
            else:
                self._email = email
                return await self.async_step_password_sent()
        return self.async_show_form(
            step_id="set_password",
            data_schema=self.add_suggested_values_to_schema(SET_PASSWORD_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_password_sent(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Wait for the user to set the password, then continue to sign in."""
        if user_input is not None:
            return await self.async_step_email()
        return self.async_show_form(
            step_id="password_sent",
            description_placeholders={"email": self._email},
        )

    async def async_step_token(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Use a Firebase refresh token (for Google / Apple sign-in accounts)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                return await self._async_finish(
                    user_input[CONF_REFRESH_TOKEN].strip(), None
                )
            except BabyDaybookAuthError:
                errors["base"] = "invalid_auth"
            except BabyDaybookError:
                _LOGGER.exception("Error validating Baby Daybook token")
                errors["base"] = "cannot_connect"
        return self.async_show_form(
            step_id="token", data_schema=TOKEN_SCHEMA, errors=errors
        )

    async def _async_finish(
        self, refresh_token: str, title: str | None
    ) -> ConfigFlowResult:
        api = BabyDaybookApi(async_get_clientsession(self.hass), refresh_token)
        babies = await api.async_list_babies()
        user_id = api.user_id
        assert user_id is not None
        data = {CONF_REFRESH_TOKEN: api.refresh_token, CONF_USER_ID: user_id}

        await self.async_set_unique_id(user_id)
        if self.source == SOURCE_REAUTH:
            self._abort_if_unique_id_mismatch(reason="wrong_account")
            return self.async_update_reload_and_abort(
                self._get_reauth_entry(), data_updates=data
            )
        self._abort_if_unique_id_configured()
        if not babies:
            _LOGGER.warning("Baby Daybook account has no babies yet")
        names = ", ".join(b.get("name", "") for b in babies)
        return self.async_create_entry(
            title=title or (f"Baby Daybook ({names})" if names else "Baby Daybook"),
            data=data,
        )


class BabyDaybookOptionsFlow(OptionsFlow):
    """Options for Baby Daybook."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(
                data={CONF_RECENT_COUNT: int(user_input[CONF_RECENT_COUNT])}
            )
        schema = vol.Schema(
            {
                vol.Required(CONF_RECENT_COUNT): NumberSelector(
                    NumberSelectorConfig(min=1, max=50, mode=NumberSelectorMode.BOX)
                )
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                schema,
                {
                    CONF_RECENT_COUNT: self.config_entry.options.get(
                        CONF_RECENT_COUNT, DEFAULT_RECENT_COUNT
                    )
                },
            ),
        )
