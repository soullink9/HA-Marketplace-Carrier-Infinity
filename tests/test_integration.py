"""Integration test: the whole Home Assistant side (coordinator, climate, sensors, config flow, log filter) against
Home Assistant stand-ins (stubs.py) and recorded Carrier data (tests/fixtures). Nothing touches Carrier's cloud: the
coordinator is given a fake API that records what would have been sent.

Run: python3 tests/test_integration.py      (needs carrier-api: pip install -r requirements_test.txt)
"""

import asyncio
import copy
from datetime import datetime, timedelta
import importlib
import json
import logging
from pathlib import Path
import re
import sys
import types

sys.path.insert(0, str(Path(__file__).parent))  # for stubs.py

import stubs  # noqa: I001 - must come first: it installs the Home Assistant stand-ins
from stubs import NOW, REPO, SAVED, TZ, ConfigEntry, ConfigEntryAuthFailed, HVACAction, HVACMode
from stubs import HomeAssistantError, UpdateFailed, load_systems, message

from carrier_api import (
    ActivityTypes,
    CarrierApiAuthError,
    CarrierApiConnectionError,
    CarrierApiGraphqlError,
    EnergyPeriod,
    TemperatureUnits,
)

import carrier_infinity
from carrier_infinity import climate, config_flow, coordinator as coord_mod, diagnostics, sensor
from carrier_infinity.helpers import finite
from carrier_infinity.const import DOMAIN, EXPECT_SECONDS

RESULTS = {"pass": 0, "fail": 0}


def check(name, ok, detail=""):
    """Record one check and print it."""
    RESULTS["pass" if ok else "fail"] += 1
    print(f"  {'ok  ' if ok else 'FAIL'} {name}{'' if ok else f'  ({detail})'}")


class FakeApi:
    """Stands in for carrier_api's ApiConnectionGraphql: serves the fixtures and records every change sent."""

    def __init__(self):
        """Start with a valid session, no recorded calls and no failures queued."""
        self.calls, self.refresh_token, self.fail_with, self.fail_on = [], "token", [], None
        self.api_websocket = types.SimpleNamespace(callback_add=lambda cb: None)

    async def load_data(self):
        """The fixture systems, or the next queued failure."""
        if self.fail_with:
            raise self.fail_with.pop(0)
        return load_systems()

    async def cleanup(self):
        """Nothing to close."""

    def __getattr__(self, name):
        """Any change (set_config_mode, update_fan, set_config_hold, ...): record it, or raise a queued failure."""

        async def call(*args, **kwargs):
            if self.fail_with:
                raise self.fail_with.pop(0)
            if name == self.fail_on:
                raise CarrierApiGraphqlError(f"{name} refused")
            self.calls.append((name, [a.value if hasattr(a, "value") else a for a in args]))

        return call


async def new_coordinator():
    """A coordinator with the fake API and the fixture data loaded."""
    entry = ConfigEntry({"username": "me@example.com", "password": "pw"}, unique_id="me@example.com")
    coordinator = coord_mod.CarrierCoordinator(object(), entry)
    coordinator.api = FakeApi()
    coordinator.data = await coordinator._async_update_data()
    return coordinator


async def test_coordinator():
    """Full refresh, the one-time silent sign-in retry, wrong passwords, cloud errors and websocket messages."""
    print("coordinator")
    real = coord_mod.CarrierCoordinator(object(), ConfigEntry({"username": "me@example.com", "password": "pw"}))
    check("the cloud connection uses Home Assistant's shared web session", real.api.api_session is stubs.SHARED_SESSION)
    c = await new_coordinator()
    serial = next(iter(c.data))
    check("loads every system, keyed by serial", list(c.data) == ["SERIALXXX"], list(c.data))
    check("full refresh every 5 minutes", c.update_interval == timedelta(minutes=5), c.update_interval)

    c.api.fail_with = [CarrierApiAuthError("expired")]
    data = await c._async_update_data()
    check("expired session: signs in again once and carries on", serial in data and c.api.refresh_token is None)

    c.api.refresh_token, c.api.fail_with = "token", [CarrierApiAuthError("a"), CarrierApiAuthError("b")]
    try:
        await c._async_update_data()
        check("wrong password: asks the user (reauth)", False, "no error")
    except ConfigEntryAuthFailed as err:
        check("wrong password: asks the user (reauth), with a translated message", err.translation_key == "auth_failed")

    c.api.fail_with = [CarrierApiGraphqlError("down")]
    try:
        await c._async_update_data()
        check("cloud error: entities go unavailable until the next refresh", False, "no error")
    except UpdateFailed as err:
        check("cloud error: entities go unavailable until the next refresh", err.translation_key == "update_failed")

    coord_mod.RETRY_PAUSE = 0  # the real pause is 10 seconds
    blip = "Carrier connection failed during GraphQL operation: getInfinitySystems"
    c.api.fail_with = [CarrierApiConnectionError(blip)]
    data = await c._async_update_data()
    check("connection blip: tries once more and carries on", serial in data and not c.api.fail_with)

    c.api.fail_with = [CarrierApiConnectionError(blip), TimeoutError()]
    try:
        await c._async_update_data()
        check("cloud unreachable: unavailable, tries again in a minute", False, "no error")
    except UpdateFailed as err:
        check(
            "cloud unreachable: unavailable, tries again in a minute",
            (err.retry_after, err.translation_key) == (60, "cloud_unreachable"),
            (err.retry_after, err.translation_key),
        )

    c.data = await c._async_update_data()
    before = c.listener_updates
    await c._on_message(message("status_zone_rh", serial))
    zone = c.data[serial].status.zones[0]
    check(
        "websocket message updates the data and the entities", zone.humidity == 34 and c.listener_updates == before + 1
    )
    with CapturedLog(coord_mod._LOGGER) as log:
        await c._on_message("not json")
        # a temperature unit carrier-api can't read still fails the whole message
        await c._on_message('{"messageType":"InfinityStatus","deviceId":"' + serial + '","cfgem":"private-body"}')
    check("a broken websocket message is ignored", c.listener_updates == before + 1)
    check(
        "an ignored websocket message is logged by type and size, never its body",
        "private-body" not in log.text and "not json" not in log.text and "InfinityStatus" in log.text,
        log.text,
    )
    await c._on_message('{"messageType":"InfinityStatus","deviceId":"OTHER","zones":[{"id":"1","rh":99}]}')
    check("a message for another system changes nothing", c.data[serial].status.zones[0].humidity == 34)
    await c._on_message(message("heartbeat_with_no_device_id", serial))
    check("keep-alive messages change nothing", c.data[serial].status.zones[0].humidity == 34)


async def test_climate():
    """The thermostat entity: what it shows, every control, and showing writes before the cloud catches up."""
    print("climate")
    c = await new_coordinator()
    serial = next(iter(c.data))
    zones = [climate.CarrierZone(c, serial, z.api_id) for z in c.data[serial].config.zones]
    z = zones[0]
    check("one entity per enabled zone, named after the zone", [e._attr_name for e in zones] == ["ZONE 1"])
    check("unique id is serial + zone", z._attr_unique_id == f"{serial}_1", z._attr_unique_id)
    check(
        "modes follow the equipment",
        z._attr_hvac_modes == [HVACMode.OFF, HVACMode.HEAT, HVACMode.COOL, HVACMode.HEAT_COOL, HVACMode.FAN_ONLY],
        z._attr_hvac_modes,
    )
    check(
        "presets are the zone's activities plus resume",
        z._attr_preset_modes[-1] == "resume" and "manual" in z._attr_preset_modes,
    )
    check("fan modes", z._attr_fan_modes == ["auto", "low", "medium", "high"], z._attr_fan_modes)
    check("device info from the profile", z._attr_device_info["model"] == "SYSTXCCWIC01-B", z._attr_device_info)
    check(
        "state from the fixture",
        (
            z.hvac_mode,
            z.native_current_temperature,
            z.current_humidity,
            z.preset_mode,
            z.native_target_temperature,
            z.fan_mode,
        )
        == (HVACMode.HEAT, 74.0, 32, "wake", 74.0, "medium"),
        (
            z.hvac_mode,
            z.native_current_temperature,
            z.current_humidity,
            z.preset_mode,
            z.native_target_temperature,
            z.fan_mode,
        ),
    )
    check("heating while the zone is actively heating", z.hvac_action == HVACAction.HEATING, z.hvac_action)
    check("whole degrees in Fahrenheit", (z.native_temperature_unit, z.target_temperature_step) == ("°F", 1.0))

    await z.async_set_hvac_mode(HVACMode.COOL)
    await z.async_set_temperature(temperature=71.0)
    check(
        "set cool 71: sent as manual setpoints plus an indefinite hold",
        [n for n, _ in c.api.calls] == ["set_config_mode", "set_config_manual_activity", "set_config_hold"],
        c.api.calls,
    )
    check("set cool 71: the heat setpoint is kept", c.api.calls[1][1][2:4] == ["74.0", "71.0"], c.api.calls[1])
    check(
        "set cool 71: shown straight away",
        (z.hvac_mode, z.native_target_temperature, z.preset_mode) == (HVACMode.COOL, 71.0, "manual"),
    )

    c.data = await c._async_update_data()  # the cloud still serves the pre-change values for a while
    await c._on_message(message("status_zone_htsp", serial))
    check(
        "stale cloud data does not undo the change", (z.hvac_mode, z.native_target_temperature) == (HVACMode.COOL, 71.0)
    )

    await z.async_set_temperature(target_temp_low=66.0, target_temp_high=77.0)
    check("range in heat_cool form: both setpoints sent", c.api.calls[-2][1][2:4] == ["66.0", "77.0"], c.api.calls[-2])

    await z.async_set_preset_mode("away")
    away = c.data[serial].config.zones[0].find_activity(ActivityTypes.AWAY)
    check(
        "preset away: hold sent and away's setpoints shown",
        c.api.calls[-1] == ("set_config_hold", [serial, "1", "away"])
        and z.native_target_temperature == away.cool_set_point,
    )

    await z.async_set_fan_mode("high")
    check(
        "fan high: sent for the running activity",
        c.api.calls[-1] == ("update_fan", [serial, "1", "away", "high"]),
        c.api.calls[-1],
    )

    live_zone = c.data[serial].config.zones[0]
    live_zone.hold, hold_before = True, True
    await z.async_set_preset_mode("resume")
    check("resume: schedule resumed", c.api.calls[-1] == ("resume_schedule", [serial, "1"]), c.api.calls[-1])
    check("resume: Carrier's own data is not changed locally", live_zone.hold == hold_before)

    c.api.fail_with = [CarrierApiGraphqlError("nope")]
    try:
        await z.async_set_hvac_mode(HVACMode.OFF)
        check("a rejected change is reported", False, "no error")
    except HomeAssistantError as err:
        check("a rejected change is reported, with a translated message", err.translation_key == "change_rejected")
    check("a rejected change is not shown", z.hvac_mode == HVACMode.COOL, z.hvac_mode)
    refreshes = getattr(c, "refresh_requests", 0)
    check("a change rejected outright doesn't reload from Carrier", refreshes == 0, refreshes)

    c.api.fail_on = "set_config_hold"  # the setpoints are written, the hold is refused
    try:
        await z.async_set_temperature(temperature=69.0)
        check("half-applied change (setpoints but no hold) is reported", False, "no error")
    except HomeAssistantError:
        check("half-applied change (setpoints but no hold) is reported", True)
    check("half-applied change: reloads from Carrier to show what the zone has now", c.refresh_requests == 1)
    check("half-applied change: the requested values aren't shown as if written", z.native_target_temperature != 69.0)
    c.api.fail_on = None

    real = coord_mod.monotonic
    coord_mod.monotonic = lambda: real() + EXPECT_SECONDS + 1
    check("after the override window, Carrier's values are shown again", z.hvac_mode == HVACMode.HEAT, z.hvac_mode)
    coord_mod.monotonic = real

    zone_status = c.data[serial].status.zones[0]
    zone_status.temperature, zone_status.humidity = float("nan"), "junk"
    check(
        "a room temperature or humidity that isn't a number shows as Unknown",
        (z.native_current_temperature, z.current_humidity) == (None, None),
    )

    z.async_entity_id_changed("climate.old_name")
    check(
        "renaming the entity ID is handled in place (the hook reaches Home Assistant's)",
        z.entity_id_changes == ["climate.old_name"],
    )

    c.data[serial].status.is_disconnected = True
    check("unavailable while the thermostat is offline with Carrier", not z.available)


async def test_climate_edges():
    """The less common states: Celsius, unknown modes, each HVAC action, missing activities and a vanished zone."""
    print("climate edge cases")
    c = await new_coordinator()
    serial = next(iter(c.data))
    z = climate.CarrierZone(c, serial, c.data[serial].config.zones[0].api_id)
    system = c.data[serial]

    system.status.temperature_unit = TemperatureUnits.CELSIUS
    check("half degrees in Celsius", (z.native_temperature_unit, z.target_temperature_step) == ("°C", 0.5))
    system.status.temperature_unit = TemperatureUnits.FAHRENHEIT

    system.config.mode = "dehumidify"
    check("a system mode Home Assistant has no name for shows as unknown", z.hvac_mode is None, z.hvac_mode)
    check("and then no single target temperature", z.native_target_temperature is None)

    status = system.status.zones[0]
    actions = {}
    c.expect((serial, z._zone_id, "fan"), "auto")  # the fan runs only when heating or cooling
    for mode, conditioning in (("off", "idle"), ("cool", "active_cool"), ("heat", "idle")):
        system.config.mode, status.conditioning = mode, conditioning
        actions[mode] = z.hvac_action
    check(
        "HVAC action: off, cooling, and idle while the fan only runs on demand",
        actions == {"off": HVACAction.OFF, "cool": HVACAction.COOLING, "heat": HVACAction.IDLE},
        actions,
    )
    c.expect((serial, z._zone_id, "fan"), "high")
    check("HVAC action: fan when the fan runs without heating or cooling", z.hvac_action == HVACAction.FAN)

    system.config.mode = "heat"
    check(
        "heat mode: no low/high pair",
        (z.native_target_temperature_low, z.native_target_temperature_high) == (None, None),
    )
    system.config.mode = "auto"
    check(
        "heat_cool mode: the low/high pair is the heat and cool setpoints",
        (z.native_target_temperature_low, z.native_target_temperature_high) == (z._heat, z._cool),
    )

    await z.async_set_temperature(temperature=70.0)
    check("one temperature outside cool mode sets the heat setpoint", c.api.calls[-2][1][2] == "70.0", c.api.calls[-2])

    zone = system.config.zones[0]
    zone.activities = [a for a in zone.activities if a.type is not ActivityTypes.MANUAL]
    try:
        await z.async_set_temperature(temperature=70.0)
        check("no manual activity: refused with a translated message", False, "no error")
    except HomeAssistantError as err:
        check("no manual activity: refused with a translated message", err.translation_key == "no_manual_activity")
    c.expect((serial, z._zone_id, "preset"), "manual")  # running an activity the zone no longer has
    try:
        await z.async_set_fan_mode("low")
        check("fan change for an unknown activity: refused with a translated message", False, "no error")
    except HomeAssistantError as err:
        check(
            "fan change for an unknown activity: refused with a translated message",
            err.translation_key == "activity_unknown",
        )

    # carrier-api reads an activity or fan speed it doesn't know (newer firmware) as None instead of failing
    c._expected.clear()  # show what Carrier reports, not the earlier writes
    status.current_status_activity_type = None
    check("an activity carrier-api doesn't know shows no preset", z.preset_mode is None, z.preset_mode)
    check("and its setpoints come from the zone's status", z._activity is status)
    status.fan = None
    check("a fan speed carrier-api doesn't know shows no fan mode", z.fan_mode is None, z.fan_mode)
    try:
        await z.async_set_fan_mode("low")
        check("fan change with no known activity: refused with a translated message", False, "no error")
    except HomeAssistantError as err:
        check(
            "fan change with no known activity: refused with a translated message",
            err.translation_key == "activity_unknown",
        )

    system.config.zones.clear()
    system.status.zones.clear()
    check("a zone Carrier stops listing goes unavailable", not z.available)
    for name in ("_config_zone", "_status_zone"):
        try:
            getattr(z, name)
            check(f"reading a vanished zone ({name}) raises a translated error", False, "no error")
        except HomeAssistantError as err:
            check(f"reading a vanished zone ({name}) raises a translated error", err.translation_key == "zone_missing")


class FakeHass:
    """Just enough of Home Assistant for setting up and unloading a config entry."""

    def __init__(self):
        """No platforms set up yet."""
        self.forwarded, self.unloaded = [], []
        self.config_entries = self

    async def async_forward_entry_setups(self, entry, platforms):
        """Record the platforms Home Assistant would set up."""
        self.forwarded = list(platforms)

    async def async_unload_platforms_or_raise(self, entry, platforms):
        """Record the platforms Home Assistant would unload."""
        self.unloaded = list(platforms)


class FakeSocket:
    """Carrier's websocket: each listen ends at once (a dropped connection), raising the next queued error if any."""

    def __init__(self, errors):
        """Queue the errors the listens raise."""
        self.callbacks, self.errors, self.listens = [], list(errors), 0

    def callback_add(self, callback):
        """Record the message handler."""
        self.callbacks.append(callback)

    async def listener(self):
        """One connection: raise the next queued error, or return as a clean close."""
        self.listens += 1
        if self.errors:
            raise self.errors.pop(0)


async def test_setup():
    """Setting up and unloading an entry, and the websocket loop's reconnects and back-off."""
    print("setup and websocket")
    hass, entry = FakeHass(), ConfigEntry({"username": "me@example.com", "password": "pw"}, unique_id="me@example.com")
    entry.unloads, entry.tasks = [], []
    entry.async_on_unload = entry.unloads.append
    entry.async_create_background_task = lambda hass, coro, name: entry.tasks.append((name, coro))
    real_class = coord_mod.CarrierCoordinator

    class Coordinator(real_class):
        """The real coordinator, with the fake API and a first refresh that loads the fixtures."""

        def __init__(self, hass, entry):
            super().__init__(hass, entry)
            self.api = FakeApi()

        async def async_config_entry_first_refresh(self):
            self.data = await self._async_update_data()

    carrier_infinity.CarrierCoordinator = Coordinator
    await carrier_infinity.async_setup_entry(hass, entry)
    carrier_infinity.CarrierCoordinator = real_class
    check("setup stores the coordinator on the entry", isinstance(entry.runtime_data, Coordinator))
    check("setup sets up the climate and sensor platforms", [str(p) for p in hass.forwarded] == ["climate", "sensor"])
    check(
        "the websocket runs as a background task tied to the entry",
        [n for n, _ in entry.tasks] == ["carrier_websocket"],
    )
    check("the cloud session is closed on unload", entry.unloads == [entry.runtime_data.api.cleanup])
    entry.tasks[0][1].close()  # not run here: the loop is tested below
    await carrier_infinity.async_unload_entry(hass, entry)
    check("unload removes the platforms", hass.unloaded == hass.forwarded)

    c = await new_coordinator()
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) >= 4:
            raise asyncio.CancelledError  # Home Assistant cancels the task on unload

    real_sleep, coord_mod.asyncio.sleep = coord_mod.asyncio.sleep, fake_sleep
    c.api.api_websocket = FakeSocket([ConnectionError("reset"), OSError("gone")])
    with CapturedLog(coord_mod._LOGGER) as log:
        try:
            await c.websocket_loop()
        except asyncio.CancelledError:
            pass
    check("the websocket handler is registered once", c.api.api_websocket.callbacks == [c._on_message])
    check("a dropped websocket reconnects, backing off 10, 20, 40, 80 s", sleeps == [10, 20, 40, 80], sleeps)
    check(
        "a dropped websocket is logged at debug level, without a traceback",
        "ConnectionError: reset" in log.text and "Traceback" not in log.text,
        log.text,
    )

    sleeps.clear()
    c.last_exception = ConfigEntryAuthFailed()
    try:
        await c.websocket_loop()
    except asyncio.CancelledError:
        pass
    check("while the password is wrong, the websocket waits instead of reconnecting", sleeps == [600] * 4, sleeps)
    c.last_exception = None

    sleeps.clear()
    c.api.api_websocket = None
    await c.websocket_loop()
    check("no websocket after sign-in: the loop ends and the full refresh carries on", sleeps == [])
    coord_mod.asyncio.sleep = real_sleep

    check(
        "a websocket message that is JSON but not an object is logged as unknown",
        coord_mod._message_type("[1]") == "unknown",
    )


async def test_sensors():
    """Outdoor temperature, and the electricity meter's start, growth, glitches, New Year and saved state."""
    print("sensors")
    c = await new_coordinator()
    serial = next(iter(c.data))
    out = sensor.OutdoorTemperature(c, serial)
    check("outdoor temperature", (out.native_value, out.native_unit_of_measurement) == (30.0, "°F"))
    status = c.data[serial].status
    status.temperature_unit = TemperatureUnits.CELSIUS
    check("outdoor temperature stays in °F on a thermostat set to °C", out.native_unit_of_measurement == "°F")
    status.temperature_unit = TemperatureUnits.FAHRENHEIT
    status.outdoor_temperature = float("inf")
    check("an outdoor temperature that isn't a number shows as Unknown", out.native_value is None, out.native_value)
    check(
        "only finite numbers count as readings",
        [finite(v) for v in (1, 2.5, None, "3", float("nan"), float("-inf"), True)]
        == [1.0, 2.5, None, None, None, None, None],
    )

    def set_energy(y1, y2=None):
        """Replace year1 (and year2) in the fixture: cooling carries the number, gas must be ignored."""
        for period, value in ((EnergyPeriod.YEAR_1, y1), (EnergyPeriod.YEAR_2, y2)):
            m = c.data[serial].energy.measurement_for_period(period)
            for metric in sensor.ELECTRIC:
                setattr(m, metric.value, 0)
            m.cooling, m.gas = value, 99999

    async def meter():
        e = sensor.Electricity(c, serial)
        await e.async_added_to_hass()
        return e

    def read(e, when, y1, y2):
        NOW[0] = when
        set_energy(y1, y2)
        e._handle_coordinator_update()
        return e.native_value

    SAVED.clear()
    NOW[0] = datetime(2026, 10, 18, 12, tzinfo=TZ)
    set_energy(2400, 4100)
    e = await meter()
    check("starts at this year so far (gas excluded)", e.native_value == 2400, e.native_value)
    t = NOW[0]
    check("adds growth", read(e, t + timedelta(hours=1), 2410, 4100) == 2410)
    check("ignores a dip", read(e, t + timedelta(hours=2), 2405, 4100) == 2410)
    check("ignores a single zero reading", read(e, t + timedelta(hours=3), 0, 0) == 2410)
    check("no double count when it recovers", read(e, t + timedelta(hours=4), 2420, 4100) == 2420)

    SAVED[e._attr_unique_id] = e.extra_restore_state_data.as_dict()
    set_energy(2500, 4100)
    e = await meter()
    check("restart: total carried over and the missed growth added", e.native_value == 2500, e.native_value)

    ny = datetime(2027, 1, 1, 1, tzinfo=TZ)
    steps = [(ny - timedelta(hours=2), 2520, 4100), (ny, 3, 4100), (ny + timedelta(hours=1), 3, 4100),
             (ny + timedelta(hours=2), 5, 2530), (ny + timedelta(hours=3), 5, 2530)]  # fmt: skip
    values = [read(e, *s) for s in steps]
    check(
        "New Year: reset confirmed on a second reading, then last year finished from its final total",
        values == [2520, 2520, 2523, 2525, 2535],
        values,
    )
    check("never goes down", all(b >= a for a, b in zip(values, values[1:], strict=False)))
    before = e.native_value
    check("a NaN reading adds nothing", read(e, ny + timedelta(hours=4), float("nan"), 2530) == before)
    check("and the meter keeps counting after it", read(e, ny + timedelta(hours=5), 15, 2530) == before + 10)
    e.async_entity_id_changed("sensor.old_name")
    check(
        "the meter declares its own entity ID hook (it loads saved state)", e.entity_id_changes == ["sensor.old_name"]
    )

    # A save without a "year" key (it has "rolled" instead): a reading in October 2026, before New Year.
    SAVED.clear()
    SAVED[f"{serial}_electricity"] = {"total": 1520.0, "last": 1520, "prior": 4100,
                                     "seen": datetime(2026, 10, 17, 14, tzinfo=TZ).timestamp(), "rolled": None}  # fmt: skip
    NOW[0] = datetime(2026, 10, 18, 12, tzinfo=TZ)
    set_energy(1523, 4100)
    e = await meter()
    check("loads a save without a year key", (e.native_value, e._year) == (1523, 2026), (e.native_value, e._year))


async def test_config_flow():
    """Sign-in form: success, wrong password, cloud down, duplicate account; and the password-changed form."""
    print("config flow")

    class FakeLogin:
        """Stands in for carrier_api's sign-in: succeeds, or raises whatever `outcome` is set to."""

        outcome = None

        def __init__(self, username, password, client_session=None):
            self.password, FakeLogin.session = password, client_session

        async def login(self):
            if FakeLogin.outcome:
                raise FakeLogin.outcome

        async def cleanup(self):
            pass

    config_flow.ApiConnectionGraphql = FakeLogin
    user = {"username": "Me@Example.com", "password": "pw"}
    flow = config_flow.CarrierConfigFlow()
    result = await flow.async_step_user(user)
    check("good sign-in creates the entry", result["type"] == "create_entry" and flow.unique_id == "me@example.com")
    check("the sign-in check uses Home Assistant's shared web session", FakeLogin.session is stubs.SHARED_SESSION)
    for error, expected in (
        (CarrierApiAuthError("x"), "invalid_auth"),
        (CarrierApiGraphqlError("x"), "cannot_connect"),
    ):
        FakeLogin.outcome = error
        result = await config_flow.CarrierConfigFlow().async_step_user(user)
        check(f"{expected} shown on the form", result["errors"] == {"base": expected}, result)
    FakeLogin.outcome = CarrierApiAuthError("x")
    flow = config_flow.CarrierConfigFlow()
    first = await flow.async_step_user(user)
    FakeLogin.outcome = None
    result = await flow.async_step_user(user)
    check(
        "after an error, the same form can be sent again and creates the entry",
        first["errors"] == {"base": "invalid_auth"}
        and result["type"] == "create_entry"
        and result["data"] == user
        and result["title"] == "Me@Example.com"
        and flow.unique_id == "me@example.com",
        result,
    )
    form = await config_flow.CarrierConfigFlow().async_step_user()
    check("the sign-in form starts empty, without errors", form["step_id"] == "user" and form["errors"] == {}, form)
    config_flow.CarrierConfigFlow.existing_unique_ids = {"me@example.com"}
    try:
        await config_flow.CarrierConfigFlow().async_step_user(user)
        check("the same account can't be added twice", False, "no abort")
    except stubs.AbortFlow as abort:
        check("the same account can't be added twice", abort.reason == "already_configured")

    FakeLogin.outcome = RuntimeError("something new")
    with CapturedLog(config_flow._LOGGER) as log:
        result = await config_flow.CarrierConfigFlow().async_step_user({"username": "x@example.com", "password": "pw9"})
    check("an unexpected error shows 'unknown' on the form", result["errors"] == {"base": "unknown"}, result)
    check("and its log line keeps the password out", "pw9" not in log.text and "something new" in log.text, log.text)
    FakeLogin.outcome = None

    flow = config_flow.CarrierConfigFlow()
    flow.reauth_entry = ConfigEntry({"username": "me@example.com", "password": "old"})
    form = await flow.async_step_reauth({})
    check("password-changed form names the account", form["placeholders"] == {"username": "me@example.com"}, form)
    FakeLogin.outcome = CarrierApiAuthError("x")
    form = await flow.async_step_reauth_confirm({"password": "still wrong"})
    check("password-changed form shows a wrong password", form["errors"] == {"base": "invalid_auth"}, form)
    FakeLogin.outcome = None
    result = await flow.async_step_reauth_confirm({"password": "new"})
    check(
        "new password saved and the integration reloaded",
        flow.reauth_entry.data["password"] == "new" and result["reason"] == "reauth_successful",
    )

    entry = ConfigEntry({"username": "me@example.com", "password": "old"}, unique_id="me@example.com")
    flow = config_flow.CarrierConfigFlow()
    flow.reconfigure_entry = entry
    form = await flow.async_step_reconfigure()
    check(
        "reconfigure form starts from the saved username", form["schema"]["suggested"] == {"username": "me@example.com"}
    )
    result = await flow.async_step_reconfigure({"username": "ME@example.com", "password": "newer"})
    check(
        "reconfigure: the new sign-in is checked, saved, and the integration reloaded",
        result["reason"] == "reconfigure_successful" and entry.data["password"] == "newer" and entry.reloaded == 1,
        result,
    )
    try:
        await flow.async_step_reconfigure({"username": "someone.else@example.com", "password": "pw"})
        check("reconfigure refuses a different account", False, "no abort")
    except stubs.AbortFlow as abort:
        check("reconfigure refuses a different account", abort.reason == "wrong_account")
    FakeLogin.outcome = CarrierApiAuthError("x")
    result = await flow.async_step_reconfigure({"username": "me@example.com", "password": "wrong"})
    check("reconfigure shows a wrong password on the form", result["errors"] == {"base": "invalid_auth"}, result)
    FakeLogin.outcome = None
    result = await flow.async_step_reconfigure({"username": "me@example.com", "password": "right"})
    check(
        "reconfigure: after an error the same form can be sent again",
        result["reason"] == "reconfigure_successful" and entry.data["password"] == "right",
        result,
    )
    config_flow.CarrierConfigFlow.existing_unique_ids = set()


async def test_platforms():
    """Entities for systems and zones that appear later, and deleting a device Carrier no longer lists."""
    print("platforms")
    c = await new_coordinator()
    entry = c.config_entry
    entry.runtime_data, entry.unloads = c, []
    entry.async_on_unload = entry.unloads.append
    added = []
    await climate.async_setup_entry(object(), entry, added.extend)
    await sensor.async_setup_entry(object(), entry, added.extend)
    check("one thermostat per zone and two sensors per system at setup", len(added) == 3, added)

    c.async_update_listeners()  # an ordinary update: nothing new
    check("an update with nothing new adds nothing", len(added) == 3, added)
    second = load_systems()[0]
    second.profile.serial = "SERIAL2"
    c.data["SERIAL2"] = second
    c.async_update_listeners()
    new = [(type(e).__name__, e._attr_unique_id) for e in added[3:]]
    check(
        "a thermostat added to the account gets its entities without a reload",
        sorted(new) == [("CarrierZone", "SERIAL2_1"), ("Electricity", "SERIAL2_electricity"),
                        ("OutdoorTemperature", "SERIAL2_outdoor_temperature")],
        new,
    )  # fmt: skip
    check("the listeners are removed on unload", len(entry.unloads) == 2)

    device = stubs.types.SimpleNamespace(identifiers={(DOMAIN, "SERIAL2")})
    check(
        "a device Carrier still lists can't be deleted",
        not await carrier_infinity.async_remove_config_entry_device(object(), entry, device),
    )
    del c.data["SERIAL2"]
    check(
        "a device Carrier no longer lists can be deleted",
        await carrier_infinity.async_remove_config_entry_device(object(), entry, device),
    )


class CapturedLog(logging.Handler):
    """Collects what a logger writes, formatted as a log file would show it (with tracebacks)."""

    def __init__(self, logger):
        """Capture `logger` (a Logger or a name) at debug level while in a with block."""
        super().__init__(logging.DEBUG)
        self.logger = logging.getLogger(logger) if isinstance(logger, str) else logger
        self.lines = []

    def emit(self, record):
        """Keep the formatted line."""
        self.lines.append(self.format(record))

    @property
    def text(self):
        """Everything captured, as one string."""
        return "\n".join(self.lines)

    def __enter__(self):
        """Start capturing."""
        self.level_before = self.logger.level
        self.logger.setLevel(logging.DEBUG)
        self.logger.addHandler(self)
        return self

    def __exit__(self, *exc):
        """Stop capturing."""
        self.logger.removeHandler(self)
        self.logger.setLevel(self.level_before)


async def test_diagnostics():
    """The diagnostics download: Carrier's data is there, the account and its secrets are not."""
    print("diagnostics")
    c = await new_coordinator()
    c.config_entry.runtime_data = c
    result = await diagnostics.async_get_config_entry_diagnostics(object(), c.config_entry)
    text = json.dumps(result, default=str)
    check(
        "username, password, title and unique id are redacted",
        "me@example.com" not in text and '"pw"' not in text and result["entry"]["data"]["password"] == "**REDACTED**",
        result["entry"],
    )
    check("each system's data is included", [s["profile"]["model"] for s in result["systems"]] == ["SYSTXCCWIC01-B"])
    check("serial numbers are redacted", "SERIALXXX" not in text and "serial" in text)
    check("Carrier's raw status is included", result["systems"][0]["raw_status"]["oat"] == "30")


def test_log_redaction():
    """Passwords and tokens are blanked in the log; the rest of each line, and every line, is kept."""
    print("log redaction")
    gql_body = '{"query": "mutation assistedLogin", "variables": {"input": {"password": "hunter2", "username": "me"}}}'
    reply = '{"data": {"assistedLogin": {"data": {"access_token": "AT.123", "refresh_token": "RT-456"}}}}'
    with CapturedLog("gql.transport.aiohttp") as log:
        logging.getLogger("gql.transport.aiohttp").info(">>> %s", gql_body)
        logging.getLogger("gql.transport.aiohttp").info("<<< %s", reply)
        logging.getLogger("gql.transport.aiohttp").info("%s", {"password": "pw2", "zones": []})
    check(
        "gql's sign-in request and reply: password and tokens blanked, lines kept",
        len(log.lines) == 3
        and not any(s in log.text for s in ("hunter2", "AT.123", "RT-456", "pw2"))
        and "assistedLogin" in log.text
        and "'zones': []" in log.text,
        log.text,
    )

    with CapturedLog(coord_mod._LOGGER) as log:
        coord_mod._LOGGER.debug("dropped: %s", "403, url='wss://realtime.example/?Token=eyJ.secret.sig'")
        coord_mod._LOGGER.debug("headers %s", {"Authorization": "Bearer eyJ.other.sig"})
        try:
            raise ValueError("connect to wss://realtime.example/?Token=eyJ.in.traceback failed")
        except ValueError:
            coord_mod._LOGGER.debug("websocket failed", exc_info=True)
    check(
        "a token in a URL, a Bearer header or a traceback is blanked",
        "eyJ" not in log.text
        and "?Token=**REDACTED**'" in log.text
        and "Bearer **REDACTED**" in log.text
        and "ValueError: connect to wss://realtime.example/?Token=**REDACTED** failed" in log.text,
        log.text,
    )
    check(
        "an ordinary line mentioning a password is kept whole",
        coord_mod.redact("Carrier rejected the saved password") == "Carrier rejected the saved password",
    )

    def ours(name):
        return [f for f in logging.getLogger(name).filters if getattr(f, "carrier_infinity", False)]

    coord_mod.install_log_redaction()  # every setup (and so every reload) runs this
    importlib.reload(coord_mod)  # and the module loading again adds no second copy either
    check(
        "the filter is on each logger exactly once, after a reload",
        all(len(ours(name)) == 1 for name in coord_mod._REDACTED_LOGGERS),
        {name: len(ours(name)) for name in coord_mod._REDACTED_LOGGERS},
    )


def test_files():
    """Translations covering every key the code uses, and the version in one place per file."""
    print("files")

    base = REPO / "custom_components" / DOMAIN
    tr = json.loads((base / "translations" / "en.json").read_text())
    presets = set(tr["entity"]["climate"]["zone"]["state_attributes"]["preset_mode"]["state"])
    check("every preset has a name", presets == {a.value for a in ActivityTypes} | {climate.RESUME}, presets)
    needed = {("config", "step", "user"), ("config", "step", "reauth_confirm"), ("config", "error", "invalid_auth"),
              ("config", "error", "cannot_connect"), ("config", "abort", "already_configured"),
              ("config", "abort", "reauth_successful"), ("entity", "sensor", "outdoor_temperature"),
              ("entity", "sensor", "electricity")}  # fmt: skip
    needed |= {("config", "step", "reconfigure"), ("config", "error", "unknown"),
               ("config", "abort", "reconfigure_successful"), ("config", "abort", "wrong_account")}  # fmt: skip
    missing = [k for k in needed if k[2] not in tr[k[0]][k[1]]]
    check("every form, error and sensor has its text", not missing, missing)
    check(
        "the English entity names never change (a new name would rename people's entities)",
        {k: v["name"] for k, v in tr["entity"]["sensor"].items()}
        == {"outdoor_temperature": "Outdoor temperature", "electricity": "Electricity"},
    )
    undescribed = [
        (step, field)
        for step, form in tr["config"]["step"].items()
        for field in form.get("data", {})
        if field not in form.get("data_description", {})
    ]
    check("every form field has a description", not undescribed, undescribed)

    code = "\n".join(p.read_text() for p in base.glob("*.py"))
    used = set(re.findall(r'translation_key\s*=\s*"([a-z_]+)"', code))
    entity_keys = {"zone", "outdoor_temperature", "electricity"}
    check(
        "every error the code raises has its message",
        used - entity_keys <= set(tr["exceptions"]) and used >= entity_keys,
        sorted(used - entity_keys - set(tr["exceptions"])),
    )

    def strings(node):
        if isinstance(node, dict):
            for value in node.values():
                yield from strings(value)
        elif isinstance(node, str):
            yield node

    urls = [s for s in strings(tr) if re.search(r"https?://|www\.", s)]
    check("no URL in any translation string (hassfest rejects them)", not urls, urls)

    icons = json.loads((base / "icons.json").read_text())["entity"]
    check(
        "every entity has an icon by its translation key",
        {(p, k) for p, keys in icons.items() for k in keys}
        == {("climate", "zone"), ("sensor", "outdoor_temperature"), ("sensor", "electricity")}
        and all("default" in v for keys in icons.values() for v in keys.values()),
        icons,
    )

    manifest = json.loads((base / "manifest.json").read_text())
    # The newest released section: a heading that starts with a version number, so "## Unreleased" (where changes
    # wait for the next release, above the newest version) is skipped.
    changelog = re.search(r"^## (\d\S*)", (REPO / "CHANGELOG.md").read_text(), re.M)
    check(
        "manifest version matches the newest CHANGELOG entry",
        changelog and changelog.group(1) == manifest["version"],
        (manifest["version"], changelog and changelog.group(1)),
    )
    check(
        "manifest keys in Home Assistant's order",
        list(manifest)[:2] == ["domain", "name"] and list(manifest)[2:] == sorted(list(manifest)[2:]),
    )


async def main():
    """Run every test and exit non-zero if any check failed."""
    snapshot = copy.deepcopy(SAVED)
    await test_coordinator()
    await test_climate()
    await test_climate_edges()
    await test_sensors()
    await test_platforms()
    await test_config_flow()
    await test_diagnostics()
    await test_setup()
    test_files()
    test_log_redaction()  # last: it reloads the coordinator module
    SAVED.clear()
    SAVED.update(snapshot)
    print(f"\n{RESULTS['pass']} passed, {RESULTS['fail']} failed")
    sys.exit(1 if RESULTS["fail"] else 0)


if __name__ == "__main__":
    asyncio.run(main())
