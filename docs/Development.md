# Development

How the integration works inside. [CONTRIBUTING.md](../CONTRIBUTING.md) says how to check, commit and release a
change.

## File structure

```text
custom_components/carrier_infinity/
  __init__.py      setup, unload, and deleting a device Carrier no longer lists
  const.py         the domain, platforms and every timing
  helpers.py       small pure functions (is a reading a usable number)
  coordinator.py   the cloud connection: 5-minute refresh, websocket, sign-in retry, just-written values, log redaction
  entity.py        the base entity: one device per Carrier system, availability, the entity ID change hook
  climate.py       the thermostat for each zone
  sensor.py        outdoor temperature and the lifetime electricity meter
  config_flow.py   sign-in, the password-changed form (reauth) and Reconfigure
  diagnostics.py   the "Download diagnostics" file, secrets and serial numbers redacted
  quality_scale.yaml  Home Assistant's quality scale, rule by rule (done, or exempt and why)
  translations/en.json  form text, entity and preset names, error messages
  icons.json       the entities' icons, by translation key
  brand/           icon.png (256×256) and icon@2x.png (512×512); the source art is docs/images/icon.svg
  LICENSE          MIT, the same as the repository's (it ships in the zip)
  manifest.json    metadata and the one version number
```

## How an update works

`CarrierCoordinator` (in `coordinator.py`) is created per Carrier account and owns the cloud connection
(`carrier_api.ApiConnectionGraphql`, on Home Assistant's shared web session).

- **Full refresh, every 5 minutes** (`FULL_REFRESH`): `api.load_data()` loads every system. If the saved session has
  expired, it signs in again once with the password; a rejected password raises `ConfigEntryAuthFailed`, which stops
  updates and starts the reauth form. A connection blip is retried once after 10 seconds; if Carrier is still
  unreachable, `UpdateFailed` makes the entities unavailable and the next try comes after a minute. Carrier data the
  library can't parse (`KeyError`, `ValueError`) is also `UpdateFailed`. Every one of these has its message in
  `translations/en.json` under `exceptions`.
- **Websocket, in between:** `websocket_loop` runs as a config-entry background task. Carrier pushes changes;
  `WebsocketDataUpdater` patches the loaded `System` objects in place, and the coordinator redraws the entities. A
  dropped socket reconnects after 10 seconds, doubling each time up to 10 minutes, and back to 10 seconds once it has
  stayed up for 5 minutes. While waiting for a new password, it doesn't reconnect.
- **New systems and zones:** each platform listens to the coordinator and adds entities for any system or zone it
  hasn't seen, so they appear without a reload. Nothing is removed automatically (see the trade-offs below).

### Showing just-written values

After Home Assistant changes something, Carrier's cloud keeps reporting (and re-broadcasting) the old value for a few
minutes. So each change records the values it produces with `coordinator.expect(key, value)`, and
`coordinator.shown(key, actual)` returns that value for `EXPECT_SECONDS` (5 minutes) instead of Carrier's. Keys are
`(serial, zone id, field)`, with zone `None` for the system-wide mode. If a change only partly goes through, nothing
is shown as written and the coordinator refreshes straight away.

## Data shapes

- `coordinator.data` is `{system serial: carrier_api System}`. A `System` has `profile` (name, model, firmware,
  serial), `status` (temperatures, humidity, what each zone is doing, outdoor temperature, unit, online or not),
  `config` (mode, zones with their activities, setpoints, fan and hold) and `energy` (per-year figures by category).
- A zone is in two halves: its configuration (`ConfigZone`) and its status (`StatusZone`), matched by `api_id`.
- Readings pass through `helpers.finite`: anything that isn't a finite number is treated as missing.
- The electricity meter saves `total`, `last`, `year`, `prior`, `tail_from` and `seen` with Home Assistant's restore
  state (`extra_restore_state_data`). Adding a key is safe; renaming or reshaping one needs a conversion in
  `Electricity.async_added_to_hass`. Its module docstring explains how Carrier's yearly figures become one total.

## Entity naming and IDs

- Every entity has `has_entity_name`. Sensor names come from `translations/en.json` (`outdoor_temperature`,
  `electricity`); a zone's thermostat is named after the zone, as Carrier reports it. Icons come from `icons.json` by
  translation key.
- Unique IDs never change: `<serial>_<zone id>`, `<serial>_outdoor_temperature` and `<serial>_electricity`. Changing
  one would orphan people's entities, history and Energy dashboard settings.
- One device per system, identified by `(carrier_infinity, <serial>)`.
- The config entry's unique ID is the username in lower case (see the trade-offs below).

## Data sources

Only Carrier's cloud, through [carrier_api](https://github.com/dahlb/carrier_api) (MIT), pinned exactly in
`manifest.json`. The integration never builds its own requests to Carrier: carrier_api knows Carrier's private API
and is updated when Carrier changes it. The thermostat's design (how Carrier's modes, activities and fan speeds map
onto Home Assistant, holds on the manual activity, showing just-written values) follows
[ha_carrier](https://github.com/dahlb/ha_carrier) by the same author. Every host it contacts is listed in
[Privacy](Privacy.md).

## Quality scale and trade-offs

The integration meets the **Platinum** tier of Home Assistant's
[integration quality scale](https://developers.home-assistant.io/docs/core/integration-quality-scale/), and
`manifest.json` says so. [quality_scale.yaml](../custom_components/carrier_infinity/quality_scale.yaml) lists every
rule as done or exempt, with the reason for each exemption, in the same format core integrations use. hassfest only
checks that file for core integrations, so `tests/test_release.py` checks it here, and fails if the manifest claims a
tier whose rules aren't all met.

- **Strict typing:** `mypy --strict` against Home Assistant's own type hints (`scripts/check.sh typing`).
- **Test coverage:** above 95% of the integration's lines, and all of `config_flow.py`, measured by
  `scripts/check_coverage.py` with Python's standard library (so the plain-script tests need no extra package).
- **Commands one at a time:** the climate platform has `PARALLEL_UPDATES = 1`, so a scene changing several zones
  sends them to Carrier in turn; the sensors stay at 0, as they only read the coordinator.

What doesn't apply, and what was decided against:

- **Unique ID from the username.** Carrier identifies an account only by its username (every query takes it), so
  there is no separate account ID, even though the username is often an email address. Reconfigure refuses a
  different username for that reason.
- **No Configure (options) form.** There is nothing to set: refresh timings follow Carrier's behaviour.
- **One device per thermostat**, not one service device: each Carrier system is real equipment with its own model
  and firmware.
- **Devices are never removed automatically.** Carrier sometimes leaves a system out of a refresh; removing its
  device would take the electricity meter's lifetime total and history with it. Instead `async_remove_config_entry_device`
  lets the user delete a device once Carrier no longer lists it.
- **Requests are carrier_api's.** Timeouts, TLS and redirects are set by carrier_api and gql (HTTPS and a secure
  websocket with certificate checks, fixed addresses), not by the integration.
- **A change shows its value for 5 minutes, without an immediate refresh.** Carrier's cloud keeps serving the old
  value for minutes after a change, so a refresh straight away would only fetch stale data; the websocket confirms
  the change instead. A change that partly fails does refresh straight away.
- **Setpoint bounds, ID shape checks and extra locking were considered and left out**: Carrier refuses an invalid
  change itself, IDs come only from Carrier's own replies, and Home Assistant runs the integration on one event loop.
- **Tests use stand-ins for Home Assistant**, not pytest-homeassistant-custom-component, until that package has a
  release for current Home Assistant (see [tests/README.md](../tests/README.md)). Its newest release brings Home
  Assistant 2026.10.4 and fails to load on 2026.12. The type check does use the real Home Assistant.

## Testing

Every check is one script, `scripts/check.sh`, the same one both CI systems run:

```sh
uv venv -p 3.14 .venv && source .venv/bin/activate
scripts/check.sh          # ruff, mypy --strict, every test with coverage, and the zip
```

`scripts/check_coverage.py` runs the two integration test scripts below, each under a small line recorder built on
Python's `sys.monitoring`, prints a table of covered lines per file, and fails below the quality scale's bars.

- `tests/test_integration.py` runs the whole integration against stand-ins for Home Assistant (`tests/stubs.py`) and
  recorded Carrier data (`tests/fixtures/`, from carrier_api's test suite): refresh and re-sign-in, reauth and
  Reconfigure, websocket messages, every control, the sensors, new systems and zones, diagnostics, log redaction,
  translations and icons. Nothing touches Carrier's cloud.
- `tests/test_energy_soak.py` plays years of a thermostat hour by hour (restarts, crashes, outages of up to 20 months,
  bad readings, Carrier's New Year quirks) and checks the electricity meter ends within a few kWh of Carrier's
  figures. `SOAK_YEARS=30 SOAK_SEEDS=6 scripts/check.sh test` is the full check before releasing a meter change.
- `tests/test_release.py` checks the release scripts and the workflows.

## Test and release files

Gitea is the main copy of this repository; it push-mirrors to GitHub, the public copy people install from.

| File | What it does |
|---|---|
| `scripts/check.sh` | Every check: ruff (from `requirements-ci.txt`, pinned by hash), mypy (`requirements-typing.txt`), the tests with coverage (`requirements_test.txt`), and building and checking the zip |
| `scripts/check_coverage.py` | Runs the integration tests and measures their line coverage with the standard library; fails at 95% or below, or if `config_flow.py` isn't fully covered |
| `scripts/versions.py` | What a date version and its tag look like, and how versions compare (number by number) |
| `scripts/release_notes.py` | Checks the tag against `manifest.json` and `CHANGELOG.md`, gives the release's title, writes the notes |
| `scripts/build_package.py` | Builds `dist/carrier_infinity.zip`, the same bytes every time, and checks it with `check_package.py` |
| `scripts/check_package.py` | Checks the zip the way it gets installed: one `carrier_infinity/` folder, the manifest at the repository's version, both brand icons at their sizes, the licence, exactly the integration's files |
| `scripts/publish_gitea_release.py` | Creates or updates the Gitea release and uploads its zip, through Gitea's API |
| `scripts/plan_github_releases.py` | Lists the version tags GitHub has no published release for yet, oldest first, and which becomes "Latest" |
| `scripts/publish_github_release.sh` | Publishes one release on GitHub with `gh` |
| `.gitea/workflows/test.yml` | Every push and pull request on Gitea: `scripts/check.sh`, in a pinned Python image, no actions |
| `.gitea/workflows/release.yml` | A pushed version tag (or Run workflow): checks the tag, runs every check, publishes on Gitea |
| `.github/workflows/ci.yml` | Every push, pull request and Monday: lint, hassfest, the type check, tests with coverage and the zip |
| `.github/workflows/validate.yml` | The Marketplace's own checks (the HACS action), daily |
| `.github/workflows/release.yml` | Every mirror push: publishes each version tag GitHub has no release for, with the same files, title and notes as Gitea |
| `tests/test_release.py` | Tests all of the scripts (publishing against a fake Gitea server), that every workflow turns telemetry off, runs bash and pins what it uses, and that `quality_scale.yaml` lists every rule |

Actions are pinned by commit, with the version in a comment; the Gitea image by digest. To update a pin, look up the
new commit (`git ls-remote https://github.com/actions/checkout refs/tags/v7.0.1`), digest or hashes, and replace
every occurrence (`grep -rn` the old value).
