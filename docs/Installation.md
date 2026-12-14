# Installation

**Needs:** Home Assistant 2026.11 or newer, internet access to Carrier's cloud (`*.infinity.iot.carrier.com`; see
[Privacy](Privacy.md)), and a Carrier account that works in the Carrier app (the same username and password). Which
thermostats work is listed under [Supported devices](#supported-devices).

## Supported devices

| Equipment | Works? |
|---|---|
| Carrier Infinity thermostats that you can control in the Carrier app (Infinity Touch, Infinity System Control) | Yes. Built and tested with an Infinity Touch (SYSTXCCITC01-C) |
| Every zone of a zoned Infinity system | Yes, a thermostat for each zone |
| Several thermostats on one Carrier account | Yes, a device for each |
| Bryant Evolution thermostats | Not tried. [carrier_api](https://github.com/dahlb/carrier_api) supports them, so a Bryant account may work too |
| Carrier Côr, Edge or other non-Infinity thermostats | No: they use a different service |
| Infinity thermostats that aren't connected to Carrier's cloud | No: see [Local Control](Local-Control.md) |

Which modes a thermostat offers (heat, cool, heat/cool, fan only) follows the equipment it controls, as
[Entities](Entities.md) explains.

## From the Marketplace

Open **Settings → Marketplace**, search for **Carrier Infinity (Cloud)** and install it. The first install needs no
restart: go straight on to [Add the integration](#add-the-integration).

If it isn't listed, add it as a custom repository with the **Marketplace** button in the [README](../README.md), or
from its address, `https://github.com/soullink9/HA-Marketplace-Carrier-Infinity` (category: Integration).

## By hand

Download `carrier_infinity.zip` from the [latest release](https://github.com/soullink9/HA-Marketplace-Carrier-Infinity/releases/latest)
and unzip it into `/config/custom_components/` (so you end up with
`/config/custom_components/carrier_infinity/manifest.json`), or copy the
[`custom_components/carrier_infinity`](../custom_components/carrier_infinity) folder from this repository there. Then
restart Home Assistant.

Home Assistant installs the one library it needs, [carrier_api](https://github.com/dahlb/carrier_api), by itself.

## Add the integration

Go to **Settings → Devices & services → Add integration → Carrier Infinity (Cloud)**, and enter the username and
password you use in the Carrier app. Home Assistant checks them with Carrier before saving.

One entry is one Carrier account. Every thermostat (Carrier calls each one a system) on the account is added, each as
a device with:

- a **thermostat** for every zone,
- an **Outdoor temperature** sensor,
- an **Electricity** meter for the whole system.

[Entities](Entities.md) explains each one. Adding the same account twice is refused. A thermostat added to the account
later, or a new zone, appears by itself at the next update.

If you also use another Carrier integration (such as `ha_carrier`), remove it, so the two don't both control the
thermostat.

## The Energy dashboard (optional)

To track the system's electricity, open **Settings → Dashboards → Energy** and add the **Electricity** sensor under
**Individual devices**. [How the Numbers Work](How-the-Numbers-Work.md) explains how it counts and how accurate it is.

## Changing the password

- **Before Carrier asks:** on the integration's page, open the **⋮** menu and choose **Reconfigure**, then enter the
  username and the new password. It has to stay the same Carrier account; a different account is added as a new
  entry.
- **When Carrier stops accepting it:** Home Assistant shows a **Reconfiguration required** notice ("Carrier password
  changed"). Open it and enter the current password from the Carrier app; the integration reconnects. It doesn't keep
  retrying a rejected password, so a wrong password can't lock your Carrier account.

## Updating

The Marketplace offers new releases under **Settings → Updates**. After an update, restart Home Assistant: it offers
the restart as a repair. By hand, replace the `carrier_infinity` folder with the new version and restart. The
[changelog](../CHANGELOG.md) lists what changed. Your entities and the electricity meter's total carry over.

## Removing

1. **Settings → Devices & services → Carrier Infinity (Cloud) → ⋮ → Delete**.
2. Remove it in the Marketplace (or delete the `/config/custom_components/carrier_infinity` folder) and restart.

Removing it doesn't change anything on the thermostat: schedules, holds and settings stay as they are.

A single thermostat that's no longer on your Carrier account can be removed on its own: open its device page and
choose **Delete** (offered once Carrier no longer lists it).
