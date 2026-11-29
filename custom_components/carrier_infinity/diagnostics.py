"""Diagnostics: the "Download diagnostics" file Home Assistant offers on the integration's page.

It holds the config entry and everything Carrier reports for each system, for attaching to a bug report: the values as
carrier_api read them, and Carrier's raw status as it arrived (so a reading carrier_api could not read, such as a blank
outdoor temperature, shows what Carrier actually sent). The
account's username (also the entry's title and unique id), its password, any token and the equipment's serial numbers
are replaced by REDACTED.
"""

from typing import Any

from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.redact import async_redact_data

from .coordinator import CarrierConfigEntry

# async_redact_data replaces the value of these keys at any depth, in dicts and in lists of dicts.
TO_REDACT = {
    CONF_USERNAME,
    CONF_PASSWORD,
    "title",  # the entry's title is the username
    "unique_id",  # so is its unique id
    "access_token",
    "refresh_token",
    "id_token",
    "token",
    # Serial numbers of the thermostat and the indoor and outdoor units, as carrier_api names them and as Carrier does.
    "serial",
    "indoor_serial",
    "outdoor_serial",
    "indoorSerial",
    "outdoorSerial",
}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: CarrierConfigEntry) -> dict[str, Any]:
    """The config entry and each system's data from Carrier, with the account details and secrets taken out."""
    coordinator = entry.runtime_data
    return async_redact_data(
        {
            "entry": entry.as_dict(),
            "last_update_success": coordinator.last_update_success,
            "systems": [
                {**system.as_dict(), "raw_status": system.status.raw} for system in (coordinator.data or {}).values()
            ],
        },
        TO_REDACT,
    )
