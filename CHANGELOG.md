# Changelog

## 2026.12.20

Dependency update. Nothing changes in how the integration works, apart from what carrier-api brings.

- **carrier-api 3.16.2** (was 3.12.5). A value Carrier sends that the library doesn't recognise (an activity or fan
  speed from newer thermostat firmware, an empty list of zones or schedules, a "no value" placeholder) is now read as
  missing instead of failing the whole update, so the thermostat stays available. The zone then shows no preset or
  no fan speed until Carrier reports one it knows, and changing the fan speed is refused with a message instead of
  failing. It also reads more readings from the outdoor and indoor units, which the integration doesn't use yet.
- **A message from the live connection that can't be read is logged without its error text.** The newer
  carrier-api's errors can quote a value from the message, so the debug line now names only the kind of error,
  alongside the message type and size.

### Repository

- ruff 0.17.8 (was 0.17.7), pinned by the hash of every wheel.
- The type check runs against Home Assistant 2026.12.3 (was 2026.12.2) with mypy 2.5.0 (was 2.4.1);
  `requirements-typing.txt` is refrozen (newer boto3, grpcio, josepy, multidict, python-dateutil, regex, s3transfer
  and urllib3, and six is gone). Home Assistant 2026.12.3 adds no requirements, so the integration still asks for
  2026.11.0.
- The Gitea jobs' `python:3.14-trixie` image moves to its current digest.
- New tests cover an activity and fan speed carrier-api doesn't know; the broken-message test uses a message the
  newer carrier-api still rejects (it now accepts a zone list that isn't a list).
- Checked and already current: actions/checkout v7.0.1, actions/setup-python v7.1.0, hassfest 2026.11.0, the HACS
  action's main. carrier-api adds no dependencies and connects nowhere new (the same GraphQL query, with more
  fields); none of the updated packages send telemetry. pytest-homeassistant-custom-component still has no release
  newer than 0.13.375 (Home Assistant 2026.10.4), so the tests stay plain scripts.

## 2026.12.13

The integration now meets the **Platinum** tier of Home Assistant's integration quality scale, the highest. Almost
nothing changes in how it works.

- **Changes from Home Assistant go to Carrier one at a time.** A scene or automation that changes several zones
  sends them in turn instead of all at once, so Carrier's cloud is less likely to throttle them. Each zone still
  shows its new value straight away.
- **New docs:** which thermostats are supported ([Installation](docs/Installation.md#supported-devices)), known
  limitations ([Troubleshooting](docs/Troubleshooting.md#known-limitations)) and what people use it for
  ([Dashboards and Automations](docs/Dashboards-and-Automations.md#what-people-use-it-for)).

### Repository

- `custom_components/carrier_infinity/quality_scale.yaml` tracks every quality scale rule (done, or exempt and why),
  in the format core integrations use, and `manifest.json` declares `"quality_scale": "platinum"`. A test checks the
  file lists every rule and that the declared tier's rules are all met.
- Strict typing: the code passes `mypy --strict` against Home Assistant 2026.12.2's type hints. A zone Carrier stops
  listing is now handled explicitly (the entity was already unavailable then). New CI step `scripts/check.sh typing`
  with `requirements-typing.txt` (mypy 2.4.1 and Home Assistant's packages, pinned exactly, installed only for their
  types); a new `typing` job in GitHub's CI.
- Test coverage: 98.5% of the integration's lines and all of `config_flow.py`, measured by the new
  `scripts/check_coverage.py` (standard library only), which fails at 95% or below. New tests cover setup and unload,
  the websocket's reconnects and back-off, every climate edge case, and each form recovering after an error.
- The `Carrier_Firmware/` folder is no longer tracked (it stays ignored by `.gitignore`), so firmware files are not
  part of the repository from this release on.
- pytest-homeassistant-custom-component's newest release (0.13.375, Home Assistant 2026.10.4) fails to load on Home
  Assistant 2026.12, so the tests stay plain scripts for now.

## 2026.12.12

Dependency update. Nothing changes in how the integration works, apart from the fixes carrier-api brings.

- **carrier-api 3.12.5** (was 3.12.0). An unrecognised message from Carrier no longer writes its raw contents, which
  can include the Carrier username, to Home Assistant's error log; only its type goes there, and the rest stays at
  debug level. When Carrier throttles sign-ins, the saved session is kept and tried again later instead of falling
  back to a password sign-in in the same window, which could make the throttling worse. Reminder notices from the
  thermostat (such as "Change humidifier pad") are skipped quietly instead of logged as unknown.

### Repository

- ruff 0.17.7 (was 0.17.6), pinned by the hash of every wheel. It now escapes file paths and messages in its GitHub
  Actions output, so a crafted file name can't inject a workflow command.
- The Gitea jobs' `python:3.14-trixie` image moves to its current digest (Python 3.14.11 and Debian's latest security
  updates).
- Checked and already current: actions/checkout v7.0.1, actions/setup-python v7.1.0, hassfest 2026.11.0, the HACS
  action's main. No published advisories for carrier-api or the packages it pulls in (aiohttp, gql, deepmerge).
- Checked against Home Assistant 2026.12.2: the integration imports cleanly and every Home Assistant API it uses is
  still there and not deprecated, so it still asks for 2026.11.0. The tests stay plain scripts:
  pytest-homeassistant-custom-component still has no release for Home Assistant 2026.11 or 2026.12.

## 2026.11.29

Versions are now the release date. This release brings the project in line with how all of soullink9's Home Assistant
integrations are built and released. The Marketplace offers it as an update to 1.4.2 as usual.

- **Reconfigure.** The integration's menu now has **Reconfigure**, to change the saved Carrier password (or how the
  username is written) at any time, checked with Carrier before it's saved. It has to stay the same Carrier account.
- **New thermostats and zones appear by themselves.** A thermostat added to the Carrier account, or a zone added to a
  system, gets its entities at the next update, without reloading the integration.
- **Delete a thermostat that's gone.** Once Carrier no longer lists a thermostat, its device can be deleted from its
  device page. Devices are never removed automatically, so a thermostat Carrier briefly leaves out keeps its history
  and electricity total.
- **Readings that aren't numbers show as Unknown.** A room or outdoor temperature, or a humidity, that Carrier sends
  as something other than a number shows as Unknown instead of a wrong value, and the electricity meter skips such a
  reading instead of adding it to the lifetime total.
- **Clearer error messages.** A rejected change, a wrong password and an unreachable Carrier cloud now show
  Home Assistant's translated messages. An unexpected error while signing in shows "Something unexpected went wrong"
  on the form instead of a broken form.
- **Diagnostics leave out serial numbers.** The **Download diagnostics** file now also redacts the serial numbers of
  the thermostat and the indoor and outdoor units.
- Renaming an entity's ID now updates it in place, as Home Assistant 2026.11 introduced (it becomes required in
  2027.11). Every form field has a short description under it. Nothing changes in the entities' names or IDs.

### Repository

- **MIT licence** (was GPL-3.0), in the repository root and inside `custom_components/carrier_infinity/`, so it ships
  in the zip.
- Versions are dates (`YYYY.M.D`, with a fourth number for a second release on the same day) and tags `vYYYY.M.D`;
  the release scripts refuse anything else and compare versions number by number. Releases are never pre-releases.
- Every check is one script, `scripts/check.sh`, which the Gitea and GitHub workflows both call. GitHub's publish
  step is `scripts/publish_github_release.sh`.
- No telemetry: every workflow sets `GH_TELEMETRY=false` and `DO_NOT_TRACK=1`, and a test checks it. GitHub's CI
  gets the code with plain git instead of `actions/checkout`, which reports to GitHub on pull requests. Every
  workflow runs bash.
- Gitea's jobs run in `python:3.14-trixie`, pinned by digest (was `python:3.14-bookworm`, unpinned), and pass their
  token to git through the environment only.
- ruff is pinned by version and wheel hashes in `requirements-ci.txt`; the tests' requirements moved to
  `requirements_test.txt`.
- The zip check also requires `brand/icon@2x.png` at 512×512, `brand/icon.png` at 256×256 and the licence.
- The schema library is probatio, as Home Assistant 2026.11 uses (was voluptuous). No `from __future__` imports.
- Docs reorganised into the standard pages: Installation, Entities, Dashboards and Automations, How the Numbers
  Work, Troubleshooting, Privacy and Development (plus Local Control). New `SECURITY.md`; CONTRIBUTING.md
  rewritten.
- The tests stay plain scripts for now: pytest-homeassistant-custom-component has no release for Home Assistant 2026.11
  yet.

## 1.4.2 (2026-11-23)

Fixes for the outdoor temperature sensor.

### Integration

- The outdoor temperature is always read as °F, which is how Carrier sends it (as ha_carrier found). On a thermostat
  set to °C it was labelled °C, so the number was wrong; Home Assistant now converts it to your unit.
- **Download diagnostics** now also holds Carrier's raw status for each system as it arrived, so a reading the
  integration could not use (an outdoor temperature showing Unknown, for example) shows what Carrier actually sent.

## 1.4.1 (2026-11-22)

Fixes from a security review.

### Integration

- Passwords and tokens are now blanked out of log lines (shown as `**REDACTED**`) instead of the whole line being
  dropped, so debug logs keep the rest of what Carrier sent. This covers the gql and carrier_api loggers and the
  integration's own, including a token in the websocket's address or in an error's traceback.
- A websocket message the integration can't read is logged by its type and size, no longer with its whole body.
- New **Download diagnostics** on the integration's page: the config entry and everything Carrier reports for each
  system, with the username, password and tokens redacted. Attach it to bug reports.
- If a change only partly goes through (for example Carrier accepts the new setpoints but refuses the hold), the
  integration now reloads from Carrier straight away, so the thermostat shows what the zone really has.
- Reloading the integration no longer risks adding the log filter a second time.

### Repository

- GitHub workflows pin every action to a commit (actions/checkout v7.0.1, actions/setup-python v7.1.0, hassfest
  2026.11.0, and the HACS action's current main), and each job gets only the permissions it needs: read-only
  everywhere except the job that publishes GitHub releases. Checkouts no longer keep the job's token.
- Gitea releases: a re-run uploads the new file before removing the old one, so a failed upload leaves the release
  with its previous file instead of none.
- New tests for all of the above.

## 1.4.0 (2026-11-20)

### Integration

- Uses carrier-api 3.12.0 (was 3.8.0). When Carrier rejects a request's token before it was due to expire, the
  library now refreshes it and tries the request again by itself, and signs in again with the saved password if the
  refresh is rejected too. A websocket message for a thermostat that isn't on the account is skipped quietly.
- Talks to Carrier's cloud through Home Assistant's shared web session instead of opening one of its own, as Home
  Assistant recommends for integrations. The sign-in check in the setup and password forms does the same.

### Repository

- GitHub workflows use actions/checkout v7 and actions/setup-python v7 (were v5 and v6). Nothing else changes in
  what they run.
- New tests: the coordinator and the sign-in forms pass Home Assistant's shared session to carrier-api, and a
  websocket message for another system leaves the data alone.

## 1.3.1 (2026-11-19)

### Integration

- A one-off failure to reach Carrier's cloud no longer logs an error or makes the thermostats unavailable. When the
  5-minute refresh can't connect (for example "Carrier connection failed during GraphQL operation:
  getInfinitySystems"), it waits 10 seconds and asks once more before giving up.
- If Carrier is still unreachable, the entities go unavailable as before, but the next try comes after 1 minute
  instead of 5, so they come back soon after Carrier does.

## 1.3.0 (2026-11-15)

Built for Home Assistant 2026.11 only.

### Integration

- **Needs Home Assistant 2026.11 or newer.** The Marketplace won't offer this release to older versions; stay on
  1.2.1 until you update Home Assistant.
- The thermostats use Home Assistant 2026.11's new temperature names (`native_temperature_unit`,
  `native_current_temperature`, `native_target_temperature` and its low/high pair). On 2026.11, 1.2.1 logged a
  deprecation warning for each of them at every start, and the old names stop working in 2027.11. Nothing changes
  in what the thermostats show or do: Home Assistant still converts to your units as before.
- Setting up and unloading follow Home Assistant 2026.11's pattern: they return nothing and raise on failure, so
  if the entities ever fail to unload, Home Assistant says why instead of only marking the entry as failed.

### Repository

- `hacs.json` asks for Home Assistant 2026.11.0, and the README and installation guide say so.
- The test stand-ins match Home Assistant 2026.11, and fail if the thermostat goes back to a deprecated name.
- Ruff targets Python 3.14 (what Home Assistant 2026.11 runs on), so it formats for 3.14's syntax.
- CONTRIBUTING.md: the integration tracks the latest Home Assistant release only, with no code kept for older ones.

## 1.2.1 (2026-11-15)

### Integration

- Uses carrier-api 3.8.0 (was 3.6.2). Signing in again after a session expires now goes through Carrier's own
  service, so it works for accounts that sign in with Microsoft as well as Okta, and parallel requests no longer
  refresh the same token twice. Changes to a zone's activities pushed over the live connection now update the right
  activity (3.6.2 could merge them into the wrong one). Nothing changes in how the integration is set up or used.

### Repository

- Gitea is the main copy: its runner checks every push and publishes releases (`.gitea/workflows/`), with nothing
  downloaded from GitHub, so it keeps working when GitHub can't be reached. Gitea push-mirrors to GitHub, and every
  push from it publishes on GitHub the releases GitHub doesn't have yet, with the same files and notes, where the
  Marketplace installs from.
- The release helpers live in `scripts/` and are used by both: the version check and notes, building the zip, and
  publishing on Gitea. Every release's notes now start with how to install it.
- The release's zip is now always `carrier_infinity.zip` (it had the version in its name), so
  `.../releases/latest/download/carrier_infinity.zip` always gets the newest. Each zip is checked before it's published.
- The test that the manifest's version matches the changelog skips `## Unreleased` and reads the newest released
  version, so changes can wait under Unreleased without failing the tests.

## 1.2.0 (2026-11-04)

- Moved to its own repository, [HA-Marketplace-Carrier-Infinity](https://github.com/soullink9/HA-Marketplace-Carrier-Infinity), so it can be installed and updated
  from the Home Assistant Marketplace (Home Assistant 2026.11 and newer). Installing by hand works as before.
- Lists its categories, so it shows up in the right place when browsing the Marketplace. No other changes to how
  the integration works.

## 1.1.1 (2026-11-02)

- No changes to the integration.

## 1.1.0 (2026-11-01)

- No changes to the integration.

## 1.0.2 (2026-11-01)

- A new icon: original artwork of a thermostat, in place of the Carrier logo. The logo images are removed, so
  Home Assistant shows the icon where a logo would go.

## 1.0.0 (2026-11-01)

Initial release.

- A thermostat (climate entity) for every zone: heat, cool, heat/cool, fan only and off; setpoints; fan speed;
  Carrier's activities (home, away, sleep, wake, manual, vacation) as presets, plus "Resume schedule".
- Changing the temperature holds the zone on its manual activity, like the wall control.
- Changes appear in Home Assistant straight away, even while Carrier's cloud is still catching up.
- Changes made on the wall control or in the Carrier app arrive within seconds over Carrier's live connection.
- An outdoor temperature sensor, and one lifetime electricity meter for the whole system that never resets
  (ready for the Energy dashboard).
- Setup and password changes are all in the UI.
