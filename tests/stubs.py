"""A minimal stand-in for Home Assistant, so the integration's own code can run without it.

Not a substitute for real Home Assistant: it checks our code paths (the coordinator, entities, websocket handling,
the electricity meter, the config flow) against small fakes of the Home Assistant APIs we use, written to match
Home Assistant 2026.11. If Home Assistant changes one of those APIs, update the fake here to match.

It also replaces the network layer under carrier_api (aiohttp, gql), so nothing can reach Carrier's cloud.
Needs carrier-api installed (pip install -r requirements_test.txt).
"""

from datetime import UTC, datetime
import enum
import json
from pathlib import Path
import sys
import types
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "tests" / "fixtures"
sys.path.insert(0, str(REPO / "custom_components"))  # so `import carrier_infinity` finds the integration

TZ = ZoneInfo("America/New_York")
NOW = [datetime(2026, 10, 18, 12, 0, tzinfo=TZ)]  # the clock the integration sees; tests move it
SAVED = {}  # restore-state data by unique_id: what Home Assistant would have saved before a restart


def mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    sys.modules[name] = m
    return m


# --- carrier_api's network layer (never used: the tests give the coordinator a fake API) -------------------------
class ClientError(Exception): ...


mod(
    "aiohttp",
    ClientError=ClientError,
    ClientResponseError=type("ClientResponseError", (ClientError,), {}),
    ClientSession=MagicMock,
    ClientWebSocketResponse=object,
    WSMsgType=MagicMock(),
)
mod("gql", Client=MagicMock, gql=lambda q: q, GraphQLRequest=object)
mod("gql.transport")
mod("gql.transport.aiohttp", AIOHTTPTransport=MagicMock)
mod(
    "gql.transport.exceptions",
    **{
        n: type(n, (Exception,), {})
        for n in (
            "TransportQueryError",
            "TransportServerError",
            "TransportProtocolError",
            "TransportClosed",
            "TransportAlreadyConnected",
            "TransportError",
            "TransportConnectionFailed",
        )
    },
)
mod("graphql", GraphQLError=type("GraphQLError", (Exception,), {}), get_introspection_query=lambda: "")


# --- homeassistant -----------------------------------------------------------------------------------------------
class Generic:
    def __class_getitem__(cls, _):
        return cls


class StrEnum(str, enum.Enum):
    def __str__(self):
        return self.value


class HVACMode(StrEnum):
    OFF = "off"
    HEAT = "heat"
    COOL = "cool"
    HEAT_COOL = "heat_cool"
    AUTO = "auto"
    DRY = "dry"
    FAN_ONLY = "fan_only"


class HVACAction(StrEnum):
    OFF = "off"
    HEATING = "heating"
    COOLING = "cooling"
    IDLE = "idle"
    FAN = "fan"


class ClimateEntityFeature(enum.IntFlag):
    TARGET_TEMPERATURE = 1
    TARGET_TEMPERATURE_RANGE = 2
    TARGET_HUMIDITY = 4
    FAN_MODE = 8
    PRESET_MODE = 16
    TURN_OFF = 128
    TURN_ON = 256


class UnitOfTemperature(StrEnum):
    CELSIUS = "°C"
    FAHRENHEIT = "°F"


class UnitOfEnergy(StrEnum):
    KILO_WATT_HOUR = "kWh"


class Platform(StrEnum):
    CLIMATE = "climate"
    SENSOR = "sensor"


class SensorDeviceClass(StrEnum):
    TEMPERATURE = "temperature"
    ENERGY = "energy"


class SensorStateClass(StrEnum):
    MEASUREMENT = "measurement"
    TOTAL_INCREASING = "total_increasing"


class HomeAssistantError(Exception):
    def __init__(self, *args, translation_domain=None, translation_key=None, translation_placeholders=None):
        super().__init__(*args or ((translation_key,) if translation_key else ()))
        self.translation_domain, self.translation_key = translation_domain, translation_key
        self.translation_placeholders = translation_placeholders


class ConfigEntryAuthFailed(HomeAssistantError): ...


class UpdateFailed(HomeAssistantError):
    def __init__(self, *args, retry_after=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.retry_after = retry_after


class AbortFlow(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class ConfigEntry(Generic):
    def __init__(self, data, unique_id=None):
        self.data, self.unique_id = dict(data), unique_id
        self.title = data.get("username")
        self.reloaded = 0
        self.runtime_data = None

    def as_dict(self):
        return {"domain": "carrier_infinity", "title": self.title, "data": dict(self.data), "unique_id": self.unique_id}


class DataUpdateCoordinator(Generic):
    def __init__(self, hass, logger, *, config_entry=None, name, update_interval=None):
        self.hass, self.config_entry, self.name, self.update_interval = hass, config_entry, name, update_interval
        self.data = None
        self.last_update_success, self.last_exception = True, None
        self.listener_updates = 0

    def async_update_listeners(self):
        self.listener_updates += 1
        for listener in list(getattr(self, "listeners", [])):
            listener()

    def async_add_listener(self, listener):
        self.listeners = [*getattr(self, "listeners", []), listener]
        return lambda: self.listeners.remove(listener)

    async def async_request_refresh(self):
        self.refresh_requests = getattr(self, "refresh_requests", 0) + 1


class CoordinatorEntity(Generic):
    def __init__(self, coordinator, context=None):
        self.coordinator = coordinator
        self.writes = 0

    @property
    def available(self):
        return self.coordinator.last_update_success

    async def async_added_to_hass(self):
        pass

    def _handle_coordinator_update(self):
        self.async_write_ha_state()

    def async_write_ha_state(self):
        self.writes += 1


class Entity:
    def async_entity_id_changed(self, old_entity_id):
        self.entity_id_changes = [*getattr(self, "entity_id_changes", []), old_entity_id]


class ClimateEntity(Entity):
    # Renamed in Home Assistant 2026.11 (the old names log a warning, and stop working in 2027.11).
    DEPRECATED = ("temperature_unit", "current_temperature", "target_temperature", "target_temperature_high",
                  "target_temperature_low")  # fmt: skip

    def __init_subclass__(cls, **kw):
        super().__init_subclass__(**kw)
        for name in cls.DEPRECATED:
            if any(name in vars(c) or f"_attr_{name}" in vars(c) for c in cls.__mro__ if c is not ClimateEntity):
                raise TypeError(f"{cls.__name__} uses {name}, deprecated in Home Assistant 2026.11: use native_{name}")


class SensorEntity(Entity):
    @property
    def native_unit_of_measurement(self):
        return getattr(self, "_attr_native_unit_of_measurement", None)  # as in Home Assistant


class RestoredExtraData:
    def __init__(self, json_dict):
        self.json_dict = json_dict

    def as_dict(self):
        return self.json_dict


class RestoreEntity(Entity):
    async def async_get_last_extra_data(self):
        saved = SAVED.get(self._attr_unique_id)
        return RestoredExtraData(json.loads(json.dumps(saved))) if saved is not None else None  # via JSON, like HA


class ConfigFlow:
    """Just enough of Home Assistant's ConfigFlow for our forms."""

    existing_unique_ids: set = set()  # unique ids of entries already set up

    def __init_subclass__(cls, domain=None, **kw):
        super().__init_subclass__(**kw)
        cls.domain = domain

    def __init__(self):
        self.hass = object()
        self.unique_id = None
        self.reauth_entry = None
        self.reconfigure_entry = None

    async def async_set_unique_id(self, unique_id):
        self.unique_id = unique_id

    def _abort_if_unique_id_configured(self):
        if self.unique_id in self.existing_unique_ids:
            raise AbortFlow("already_configured")

    def _abort_if_unique_id_mismatch(self, *, reason="unique_id_mismatch"):
        entry = self.reauth_entry or self.reconfigure_entry
        if entry.unique_id != self.unique_id:
            raise AbortFlow(reason)

    def add_suggested_values_to_schema(self, schema, suggested):
        return {"schema": schema, "suggested": suggested}

    def async_show_form(self, *, step_id, data_schema=None, errors=None, description_placeholders=None):
        return {"type": "form", "step_id": step_id, "errors": errors or {}, "placeholders": description_placeholders,
                "schema": data_schema}  # fmt: skip

    def async_create_entry(self, *, title, data):
        return {"type": "create_entry", "title": title, "data": data}

    def _get_reauth_entry(self):
        return self.reauth_entry

    def _get_reconfigure_entry(self):
        return self.reconfigure_entry

    def async_update_reload_and_abort(self, entry, *, title=None, data_updates):
        entry.data.update(data_updates)
        if title is not None:
            entry.title = title
        entry.reloaded += 1
        return {
            "type": "abort",
            "reason": "reauth_successful" if entry is self.reauth_entry else "reconfigure_successful",
        }


class TextSelectorType(StrEnum):
    PASSWORD = "password"


def _dt_now():
    return NOW[0]


mod("homeassistant")
mod(
    "homeassistant.const",
    CONF_USERNAME="username",
    CONF_PASSWORD="password",
    ATTR_TEMPERATURE="temperature",
    Platform=Platform,
    UnitOfTemperature=UnitOfTemperature,
    UnitOfEnergy=UnitOfEnergy,
)
mod("homeassistant.core", HomeAssistant=object, callback=lambda func: func)
mod("homeassistant.config_entries", ConfigEntry=ConfigEntry, ConfigFlow=ConfigFlow, ConfigFlowResult=dict)
mod("homeassistant.exceptions", HomeAssistantError=HomeAssistantError, ConfigEntryAuthFailed=ConfigEntryAuthFailed)
mod("homeassistant.helpers")
mod("homeassistant.helpers.device_registry", DeviceInfo=dict, DeviceEntry=types.SimpleNamespace)
SHARED_SESSION = MagicMock(name="Home Assistant's shared aiohttp session")
mod("homeassistant.helpers.aiohttp_client", async_get_clientsession=lambda hass: SHARED_SESSION)
REDACTED = "**REDACTED**"


def async_redact_data(data, to_redact):
    """Like Home Assistant's: the value of each key in to_redact becomes REDACTED, at any depth."""
    if isinstance(data, list):
        return [async_redact_data(item, to_redact) for item in data]
    if not isinstance(data, dict):
        return data
    return {k: REDACTED if k in to_redact else async_redact_data(v, to_redact) for k, v in data.items()}


mod("homeassistant.helpers.redact", async_redact_data=async_redact_data, REDACTED=REDACTED)
mod("homeassistant.helpers.entity_platform", AddConfigEntryEntitiesCallback=object)
mod(
    "homeassistant.helpers.update_coordinator",
    DataUpdateCoordinator=DataUpdateCoordinator,
    CoordinatorEntity=CoordinatorEntity,
    UpdateFailed=UpdateFailed,
)
mod("homeassistant.helpers.restore_state", RestoreEntity=RestoreEntity, RestoredExtraData=RestoredExtraData)
mod(
    "homeassistant.helpers.selector",
    TextSelector=lambda config: ("text_selector", config),
    TextSelectorConfig=lambda **kw: kw,
    TextSelectorType=TextSelectorType,
)
mod("homeassistant.components")
mod(
    "homeassistant.components.climate",
    ATTR_TARGET_TEMP_HIGH="target_temp_high",
    ATTR_TARGET_TEMP_LOW="target_temp_low",
    ClimateEntity=ClimateEntity,
    ClimateEntityFeature=ClimateEntityFeature,
    HVACAction=HVACAction,
    HVACMode=HVACMode,
)
mod(
    "homeassistant.components.sensor",
    SensorEntity=SensorEntity,
    SensorDeviceClass=SensorDeviceClass,
    SensorStateClass=SensorStateClass,
)
mod("homeassistant.util")
mod(
    "homeassistant.util.dt",
    now=_dt_now,
    utc_from_timestamp=lambda ts: datetime.fromtimestamp(ts, tz=UTC),
    as_local=lambda d: d.astimezone(TZ),
)
sys.modules["homeassistant.util"].dt = sys.modules["homeassistant.util.dt"]
mod("probatio", Schema=lambda s: s, Required=lambda k: k, Secret=lambda k: k)


# --- Carrier data from the fixtures -------------------------------------------------------------------------------
def load_systems():
    """carrier_api System objects built from the recorded cloud responses in tests/fixtures."""
    from carrier_api import Config, Energy, Profile, Status, System

    raw = json.loads((FIXTURES / "systems.json").read_text())["infinitySystems"]
    energy = json.loads((FIXTURES / "energy.json").read_text())["infinityEnergy"]
    return [System(Profile(s["profile"]), Status(s["status"]), Config(s["config"]), Energy(energy)) for s in raw]


def message(name, serial):
    """A recorded websocket message, addressed to the system with this serial."""
    return (FIXTURES / "messages" / f"{name}.json").read_text().replace("SERIALXXX", serial)
