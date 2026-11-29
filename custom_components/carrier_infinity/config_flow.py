"""The setup forms: sign in with the Carrier app account, re-enter the password if Carrier stops accepting it, and
Reconfigure (change the saved password, or the username's spelling, at any time).

One config entry is one Carrier account; every thermostat (system) on the account is added under it.
"""

from collections.abc import Mapping
import logging
from typing import Any

from carrier_api import ApiConnectionGraphql, CarrierApiAuthError, CarrierApiError
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType
import probatio

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))  # a masked password box
# Secret keeps the password out of any validation error Home Assistant reports.
SCHEMA = probatio.Schema(
    {probatio.Required(CONF_USERNAME): str, probatio.Required(probatio.Secret(CONF_PASSWORD)): PASSWORD}
)
REAUTH_SCHEMA = probatio.Schema({probatio.Required(probatio.Secret(CONF_PASSWORD)): PASSWORD})


async def _check_login(hass: HomeAssistant, username: str, password: str) -> dict[str, str]:
    """Try to sign in to Carrier. Returns the form errors: none if it worked (labels in translations/en.json)."""
    api = ApiConnectionGraphql(username, password, client_session=async_get_clientsession(hass))
    try:
        await api.login()
    except CarrierApiAuthError:
        return {"base": "invalid_auth"}
    except CarrierApiError:
        return {"base": "cannot_connect"}
    except Exception:  # noqa: BLE001 - anything else still gets an answer on the form instead of a broken flow
        # The coordinator's log filter blanks any password or token in this traceback.
        _LOGGER.exception("Unexpected error while signing in to Carrier")
        return {"base": "unknown"}
    finally:
        await api.cleanup()  # this was only a test sign-in (the shared session itself stays open)
    return {}


def _account_id(username: str) -> str:
    """The entry's unique ID: the username, ignoring case.

    Carrier identifies an account only by its username (every query it answers takes the username), so there is no
    separate account ID to use instead, even though the username is often an email address.
    """
    return username.lower()


class CarrierConfigFlow(ConfigFlow, domain=DOMAIN):
    """Adds a Carrier account to Home Assistant."""

    VERSION = 1
    MINOR_VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the Carrier app username and password, and check them before saving."""
        errors: dict[str, str] = {}
        if user_input is not None:
            # The account can only be added once.
            await self.async_set_unique_id(_account_id(user_input[CONF_USERNAME]))
            self._abort_if_unique_id_configured()
            errors = await _check_login(self.hass, user_input[CONF_USERNAME], user_input[CONF_PASSWORD])
            if not errors:
                return self.async_create_entry(title=user_input[CONF_USERNAME], data=user_input)
        return self.async_show_form(step_id="user", data_schema=SCHEMA, errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Started by Home Assistant when the coordinator reports that Carrier rejected the saved password."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the new password, check it, save it and reload the integration."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await _check_login(self.hass, entry.data[CONF_USERNAME], user_input[CONF_PASSWORD])
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: user_input[CONF_PASSWORD]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=REAUTH_SCHEMA,
            errors=errors,
            description_placeholders={"username": entry.data[CONF_USERNAME]},
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Change the saved sign-in from the integration's menu (Reconfigure), checked before saving.

        It stays the same Carrier account: a different username is refused, because the entities and the electricity
        meter's total belong to this account's thermostats. To move to another account, add it as a new entry.
        """
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            await self.async_set_unique_id(_account_id(user_input[CONF_USERNAME]))
            self._abort_if_unique_id_mismatch(reason="wrong_account")
            errors = await _check_login(self.hass, user_input[CONF_USERNAME], user_input[CONF_PASSWORD])
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, title=user_input[CONF_USERNAME], data_updates=user_input
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(SCHEMA, {CONF_USERNAME: entry.data[CONF_USERNAME]}),
            errors=errors,
        )
