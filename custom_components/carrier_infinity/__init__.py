"""Carrier Infinity (cloud) for Home Assistant.

Connects to the same Carrier cloud account as the Carrier app (through the carrier_api library) and
creates one climate entity per zone, plus outdoor temperature and lifetime electricity sensors.

File map:
- const.py        shared constants (domain, timings)
- helpers.py      small pure functions (checking a reading is a usable number)
- coordinator.py  the cloud connection, the 5-minute refresh, the websocket and the log redaction
- diagnostics.py  the "Download diagnostics" file, with the account and its secrets redacted
- entity.py       the base class (one device per Carrier system)
- climate.py      the zone thermostats
- sensor.py       outdoor temperature and the lifetime electricity meter
- config_flow.py  the sign-in form, the "password changed" form and Reconfigure
- translations/   the text shown in the UI (forms, errors, entity and preset names)
- icons.json      the entities' icons
- brand/          the icon Home Assistant shows for the integration
"""

from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntry

from .const import DOMAIN, PLATFORMS
from .coordinator import CarrierConfigEntry, CarrierCoordinator, install_log_redaction


async def async_setup_entry(hass: HomeAssistant, entry: CarrierConfigEntry) -> None:
    """Set up one Carrier account: sign in, load the systems, start the websocket, add the entities.

    Returns nothing: a failure raises instead (ConfigEntryAuthFailed or ConfigEntryNotReady, from the first refresh).
    """
    install_log_redaction()  # once per logger, however often the entry is reloaded
    coordinator = CarrierCoordinator(hass, entry)
    entry.async_on_unload(coordinator.api.cleanup)  # stop the websocket on unload (or failed setup)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    # A background task tied to the entry: Home Assistant cancels it when the entry unloads.
    entry.async_create_background_task(hass, coordinator.websocket_loop(), "carrier_websocket")
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: CarrierConfigEntry) -> None:
    """Unload the entities; the websocket task and cloud session are closed by the hooks above.

    If a platform fails to unload, Home Assistant raises a ConfigEntryError that tells the user why.
    """
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)


async def async_remove_config_entry_device(hass: HomeAssistant, entry: CarrierConfigEntry, device: DeviceEntry) -> bool:
    """Let the user delete a thermostat's device from the UI, but only once Carrier no longer lists it.

    Devices are never removed automatically: Carrier sometimes leaves a system out of one refresh, and removing the
    device then would take its electricity meter's lifetime total and its history with it.
    """
    serials = {identifier for domain, identifier in device.identifiers if domain == DOMAIN}
    return not serials & set(entry.runtime_data.data)
