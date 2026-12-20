"""One climate entity per Carrier zone.

How Carrier's model maps onto Home Assistant's:
- The system mode (heat, cool, auto, fan only, off) is shared by every zone: changing it on one zone
  changes it on all of them, exactly as on the wall control.
- Each zone runs an "activity" (home, away, sleep, wake, manual, vacation), each with its own heat and
  cool setpoints and fan speed. Home Assistant shows the activity as the preset.
- Setting a temperature writes the zone's "manual" activity and holds it indefinitely, like changing
  the temperature on the wall control. The "Resume schedule" preset drops the hold.
"""

from collections.abc import Awaitable, Callable
import copy
from functools import partial
from typing import Any

from carrier_api import (
    ActivityTypes,
    CarrierApiError,
    ConfigZone,
    ConfigZoneActivity,
    FanModes,
    StatusZone,
    SystemModes,
    TemperatureUnits,
)
from homeassistant.components.climate import (
    ATTR_TARGET_TEMP_HIGH,
    ATTR_TARGET_TEMP_LOW,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import CarrierConfigEntry, CarrierCoordinator
from .entity import CarrierEntity
from .helpers import finite

# Changes go to Carrier one at a time: the coordinator does all the fetching, so this only queues actions (a scene
# setting several zones sends them in turn rather than all at once, which Carrier's cloud may throttle).
PARALLEL_UPDATES = 1

# Carrier system mode -> Home Assistant HVAC mode.
MODES = {
    SystemModes.OFF: HVACMode.OFF,
    SystemModes.HEAT: HVACMode.HEAT,
    SystemModes.COOL: HVACMode.COOL,
    SystemModes.AUTO: HVACMode.HEAT_COOL,
    SystemModes.FAN_ONLY: HVACMode.FAN_ONLY,
}
# Carrier fan speed -> Home Assistant fan mode. Carrier's "off" means the fan runs only when needed.
FANS = {FanModes.OFF: "auto", FanModes.LOW: "low", FanModes.MED: "medium", FanModes.HIGH: "high"}
# Extra preset (not a Carrier activity) that drops any hold and returns the zone to its schedule.
RESUME = "resume"


def _fan_name(fan: FanModes | None) -> str | None:
    """Home Assistant's name for a Carrier fan speed; None for a speed carrier-api doesn't know, or none."""
    return FANS.get(fan) if fan is not None else None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CarrierConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a climate entity for every zone of every system on the account, and for any that appear later."""
    coordinator = entry.runtime_data
    added: set[tuple[str, str]] = set()  # (serial, zone id) of the entities already added

    @callback
    def add_new_zones() -> None:
        """Add the zones Carrier lists that have no entity yet (a new thermostat, or a re-zoned system)."""
        zones = []
        for serial, system in coordinator.data.items():
            for zone in system.config.zones:
                if (serial, zone.api_id) not in added:
                    added.add((serial, zone.api_id))
                    zones.append(CarrierZone(coordinator, serial, zone.api_id))
        if zones:
            async_add_entities(zones)

    add_new_zones()
    entry.async_on_unload(coordinator.async_add_listener(add_new_zones))


class CarrierZone(CarrierEntity, ClimateEntity):
    """A single Carrier zone as a Home Assistant thermostat."""

    _attr_translation_key = "zone"  # for the preset names in translations/en.json
    _attr_fan_modes = list(FANS.values())

    def __init__(self, coordinator: CarrierCoordinator, serial: str, zone_id: str) -> None:
        """Build the entity, offering only the modes this system's equipment supports."""
        self._zone_id = zone_id
        super().__init__(coordinator, serial)
        self._attr_unique_id = f"{serial}_{zone_id}"
        self._attr_name = self._config_zone.name  # the zone's name from the thermostat
        caps = self._system.supported_hvac_capabilities()  # from carrier_api: heat / cool / fan
        features = (
            ClimateEntityFeature.TURN_ON
            | ClimateEntityFeature.TURN_OFF
            | ClimateEntityFeature.TARGET_TEMPERATURE
            | ClimateEntityFeature.PRESET_MODE
        )
        modes = [HVACMode.OFF]
        if caps["heat"]:
            modes.append(HVACMode.HEAT)
        if caps["cool"]:
            modes.append(HVACMode.COOL)
        if caps["heat"] and caps["cool"]:
            modes.append(HVACMode.HEAT_COOL)
            features |= ClimateEntityFeature.TARGET_TEMPERATURE_RANGE
        if caps["fan"]:
            modes.append(HVACMode.FAN_ONLY)
            features |= ClimateEntityFeature.FAN_MODE
        self._attr_hvac_modes = modes
        self._attr_supported_features = features
        # carrier-api drops activities of a type it doesn't know, so every one listed has a type
        self._attr_preset_modes = [a.type.value for a in self._config_zone.activities if a.type is not None] + [RESUME]

    # --- where the data comes from -----------------------------------------------------------------
    # Carrier splits a zone in two: its configuration (activities, setpoints, schedule, hold) and its
    # status (temperature, humidity, what it is doing right now).

    def _find_config_zone(self) -> ConfigZone | None:
        """This zone's configuration, or None if Carrier no longer lists the zone."""
        return next((z for z in self._system.config.zones if z.api_id == self._zone_id), None)

    def _find_status_zone(self) -> StatusZone | None:
        """This zone's live status, or None if Carrier no longer lists the zone."""
        return next((z for z in self._system.status.zones if z.api_id == self._zone_id), None)

    @property
    def _config_zone(self) -> ConfigZone:
        """This zone's configuration.

        Home Assistant only reads the zone's state, and only runs its actions, while the entity is available, and
        `available` is false whenever Carrier doesn't list the zone. So a missing zone here is a bug, not bad data.
        """
        if (zone := self._find_config_zone()) is None:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="zone_missing")
        return zone

    @property
    def _status_zone(self) -> StatusZone:
        """This zone's live status (present whenever the entity is available; see _config_zone)."""
        if (zone := self._find_status_zone()) is None:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="zone_missing")
        return zone

    def _shown[T](self, name: str, actual: T, zone: bool = True) -> T:
        """The value to display for a field: a value Home Assistant just wrote, else Carrier's."""
        key = (self._serial, self._zone_id if zone else None, name)  # the mode is system-wide: no zone
        return self.coordinator.shown(key, actual)

    @property
    def _activity_type(self) -> ActivityTypes | None:
        """The activity the zone is running (or was just set to from Home Assistant).

        None when Carrier reports an activity carrier-api doesn't know, or none at all.
        """
        reported = self._status_zone.current_status_activity_type
        shown = self._shown("preset", reported.value if reported is not None else None)
        return ActivityTypes(shown) if shown is not None else None

    @property
    def _activity(self) -> ConfigZoneActivity | StatusZone:
        """The activity the zone is running. Its setpoints come from the configuration, which Carrier
        updates sooner than the status after a change; the status is the fallback."""
        activity = self._config_zone.find_activity(self._activity_type)
        return activity or self._status_zone

    @property
    def available(self) -> bool:
        """Unavailable if Carrier stops reporting this zone (for example after re-zoning)."""
        return super().available and self._find_config_zone() is not None and self._find_status_zone() is not None

    # --- state shown in Home Assistant -------------------------------------------------------------

    @property
    def native_temperature_unit(self) -> str:
        """The unit the thermostat is set to display; Home Assistant converts if yours differs."""
        if self._system.status.temperature_unit == TemperatureUnits.CELSIUS:
            return UnitOfTemperature.CELSIUS
        return UnitOfTemperature.FAHRENHEIT

    @property
    def target_temperature_step(self) -> float:
        """Carrier accepts whole degrees Fahrenheit, or half degrees Celsius."""
        return 0.5 if self.native_temperature_unit == UnitOfTemperature.CELSIUS else 1.0

    @property
    def native_current_temperature(self) -> float | None:
        """Room temperature measured by the zone's sensor."""
        return finite(self._status_zone.temperature)

    @property
    def current_humidity(self) -> float | None:
        """Room humidity measured by the zone's sensor."""
        return finite(self._status_zone.humidity)

    @property
    def hvac_mode(self) -> HVACMode | None:
        """The system mode (shared by all zones); None if Carrier reports one we don't know."""
        actual: HVACMode | None
        try:
            actual = MODES[SystemModes(self._system.config.mode)]
        except KeyError, ValueError:
            actual = None
        return self._shown("mode", actual, zone=False)

    @property
    def hvac_action(self) -> HVACAction | None:
        """What the zone is doing right now, from Carrier's zone conditioning status."""
        if self.hvac_mode == HVACMode.OFF:
            return HVACAction.OFF
        conditioning = self._status_zone.conditioning or ""  # e.g. "active_heat", "idle"
        if conditioning.startswith("active_heat"):
            return HVACAction.HEATING
        if conditioning.startswith("active_cool"):
            return HVACAction.COOLING
        return HVACAction.IDLE if self.fan_mode == "auto" else HVACAction.FAN

    @property
    def _heat(self) -> float | None:
        """Heat setpoint of the running activity."""
        setpoint: float | None = self._activity.heat_set_point  # None when Carrier sends none
        return self._shown("heat", setpoint)

    @property
    def _cool(self) -> float | None:
        """Cool setpoint of the running activity."""
        setpoint: float | None = self._activity.cool_set_point  # None when Carrier sends none
        return self._shown("cool", setpoint)

    @property
    def native_target_temperature(self) -> float | None:
        """Single target in heat or cool mode (heat_cool uses the low/high pair below)."""
        if self.hvac_mode == HVACMode.HEAT:
            return self._heat
        if self.hvac_mode == HVACMode.COOL:
            return self._cool
        return None

    @property
    def native_target_temperature_low(self) -> float | None:
        """Heat setpoint, in heat_cool (auto) mode."""
        return self._heat if self.hvac_mode == HVACMode.HEAT_COOL else None

    @property
    def native_target_temperature_high(self) -> float | None:
        """Cool setpoint, in heat_cool (auto) mode."""
        return self._cool if self.hvac_mode == HVACMode.HEAT_COOL else None

    @property
    def fan_mode(self) -> str | None:
        """Fan speed of the running activity."""
        return self._shown("fan", _fan_name(self._activity.fan))

    @property
    def preset_mode(self) -> str | None:
        """The running activity (home, away, sleep, wake, manual or vacation)."""
        return activity.value if (activity := self._activity_type) is not None else None

    # --- changes from Home Assistant ---------------------------------------------------------------

    async def _run(self, expect: dict[str, Any], *calls: Callable[[], Awaitable[Any]]) -> None:
        """Send one or more changes to Carrier, then show the result straight away.

        `expect` holds the values the change produces (field name -> value). They are shown for a few
        minutes instead of re-reading the cloud, which keeps serving the old values for a while.
        """
        done = 0
        try:
            for call in calls:
                await call()
                done += 1
        except CarrierApiError as err:
            if done:
                # Part of the change went through (say the setpoints, but not the hold): nothing is shown as written,
                # so reload from Carrier rather than leave Home Assistant showing what the zone had before.
                await self.coordinator.async_request_refresh()
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="change_rejected",
                translation_placeholders={"error": str(err)},
            ) from err
        for name, value in expect.items():
            zone = None if name == "mode" else self._zone_id
            self.coordinator.expect((self._serial, zone, name), value)
        self.coordinator.async_update_listeners()

    @staticmethod
    def _expect_activity(activity: ConfigZoneActivity) -> dict[str, Any]:
        """The values a zone shows once it switches to this activity."""
        return {
            "preset": activity.type.value if activity.type is not None else None,
            "heat": activity.heat_set_point,
            "cool": activity.cool_set_point,
            "fan": _fan_name(activity.fan),
        }

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Change the system mode (applies to every zone)."""
        mode = next(k for k, v in MODES.items() if v == hvac_mode)
        await self._run({"mode": hvac_mode}, partial(self.coordinator.api.set_config_mode, self._serial, mode))

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        """Change the fan speed of the activity the zone is running."""
        fan = next(k for k, v in FANS.items() if v == fan_mode)
        activity = self._config_zone.find_activity(self._activity_type)
        if activity is None or activity.type is None:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="activity_unknown")
        await self._run(
            {"fan": fan_mode},
            partial(self.coordinator.api.update_fan, self._serial, self._zone_id, activity.type, fan),
        )

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Hold the zone on an activity indefinitely, or (RESUME) return it to its schedule."""
        api, zone = self.coordinator.api, self._config_zone
        if preset_mode == RESUME:
            # Work out which activity the schedule resumes, on a copy without the hold (the live data
            # stays as Carrier reported it until Carrier confirms the change).
            unheld = copy.copy(zone)
            unheld.hold = False
            activity = unheld.current_scheduled_activity()
            expect = self._expect_activity(activity) if activity else {}
            await self._run(expect, partial(api.resume_schedule, self._serial, self._zone_id))
            return
        activity = zone.find_activity(ActivityTypes(preset_mode))
        expect = self._expect_activity(activity) if activity else {"preset": preset_mode}
        await self._run(
            expect,
            partial(api.set_config_hold, self._serial, self._zone_id, ActivityTypes(preset_mode)),
        )

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Write the setpoints to the zone's manual activity and hold it indefinitely, like the wall unit.

        Carrier always stores both setpoints, so the one not being changed keeps its current value. Home Assistant
        has already converted the values to the thermostat's own unit (native_temperature_unit).
        """
        manual = self._config_zone.find_activity(ActivityTypes.MANUAL)
        if manual is None:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_manual_activity")
        heat = kwargs.get(ATTR_TARGET_TEMP_LOW, self._heat)
        cool = kwargs.get(ATTR_TARGET_TEMP_HIGH, self._cool)
        if (temp := kwargs.get(ATTR_TEMPERATURE)) is not None:
            if self.hvac_mode == HVACMode.COOL:
                cool = temp
            else:
                heat = temp
        api = self.coordinator.api
        await self._run(
            {"preset": ActivityTypes.MANUAL.value, "heat": heat, "cool": cool},
            partial(api.set_config_manual_activity, self._serial, self._zone_id, str(heat), str(cool), manual.fan),
            partial(api.set_config_hold, self._serial, self._zone_id, ActivityTypes.MANUAL),
        )
