# Privacy

The only outside connections are to **Carrier's cloud**, the same servers the Carrier app uses, through the
[carrier_api](https://github.com/dahlb/carrier_api) library. There are no other services: no analytics, no update
check, no crash reporting.

| Sent to | What is sent | Why | How often |
|---|---|---|---|
| `dataservice.infinity.iot.carrier.com` (HTTPS) | your username and password, or the refresh token Carrier gave at sign-in | to sign in | at setup, when you change the password, and when Carrier's session expires |
| `dataservice.infinity.iot.carrier.com` (HTTPS) | your username and an access token; each system's serial number | to read every system's profile, status, settings and energy figures | every 5 minutes |
| `realtime.infinity.iot.carrier.com` (secure websocket) | an access token | to receive changes made at the wall or in the Carrier app as they happen | one connection kept open while the integration runs |
| `dataservice.infinity.iot.carrier.com` (HTTPS) | the change, the system's serial number and the zone, with an access token | to apply what you change: mode, setpoints, fan, holds, resuming the schedule | when you make a change |

No location is sent: the integration doesn't use your home's location.

## Telemetry

There is none. Nothing in the integration reports how it is used, and the repository's tools are checked for
telemetry and have it turned off where it's on by default. Every workflow sets `GH_TELEMETRY=false` and
`DO_NOT_TRACK=1`, and a test (`tests/test_release.py`) fails if one doesn't.

| Tool | Status |
|---|---|
| GitHub CLI (`gh`), used by GitHub's release workflow | Telemetry on by default; turned off with `GH_TELEMETRY` and `DO_NOT_TRACK` |
| `actions/checkout` on pull requests to a public repository | Sends GitHub a report with no switch to turn it off; the workflows that run on pull requests get the code with plain `git` instead |
| hassfest, the Marketplace's HACS action, `actions/setup-python`, ruff | Checked: no telemetry |
| mypy, and Home Assistant installed only for its type hints (the type check) | Checked: mypy has no telemetry, and Home Assistant is never run |
| carrier_api and the libraries it uses (gql, aiohttp) | Checked: no telemetry; they contact only Carrier's servers above |
| pip installing from PyPI | Its User-Agent (operating system, Python version) feeds PyPI's public download statistics. That is PyPI's own server log, not code in this repository, and can't be switched off |

## Security

- **Where your password lives:** in Home Assistant's config entry for the integration, like any other integration's
  sign-in, and nowhere else. It is sent only to Carrier.
- **It's kept out of the logs.** The library underneath logs whole requests and replies at debug level; the integration
  replaces the password and Carrier's access and refresh tokens in those lines with `**REDACTED**` and keeps the rest,
  including a token in the live connection's address or in an error's traceback. A message from the live connection
  that can't be read is logged by its type, its size and the kind of error only, not its contents.
- **It's kept out of diagnostics.** The **Download diagnostics** file has your username, password, tokens and the
  equipment's serial numbers replaced with `**REDACTED**`.
- **It's never retried blindly.** If Carrier rejects it, the integration stops and asks you for the new one, so a
  wrong password can't lock your Carrier account. An expired session is renewed once with the saved password before
  it gives up.
- **Connections:** carrier_api talks to Carrier over HTTPS and a secure websocket with certificate checks on, at the
  fixed addresses above; nothing you enter changes where it connects.
- **What the integration can change:** only what the Carrier app can: the mode, setpoints, fan speed, holds and
  resuming the schedule. Anyone who can use the thermostats in your Home Assistant can make those changes, so think
  about who has access (for example, hide them from dashboards shared with guests).
- **Before you share a log:** debug logs contain your thermostat's serial number and your home's settings. Check
  them before posting anywhere.
- **Reporting a vulnerability:** privately, through GitHub's **Report a vulnerability** button; see
  [SECURITY.md](../SECURITY.md).
