# Disclosure

This project was primarily created for personal use and for my family. While I may provide updates, they are not guaranteed. However, if you've stumbled upon this and find it interesting, feel free to download and use it. I had a great time building this and hope you enjoy it.

Note: Built with the assistance of Claude.ai. I'm putting it here now so you don't have to hunt for it below.

<p align="center">
  <img src="docs/images/logo.png" alt="soullink9 logo" width="200">
</p>

# Carrier Infinity (Cloud)

Brings Carrier Infinity thermostats into Home Assistant through the same cloud account as the Carrier app: a
thermostat for every zone, the outdoor temperature, and a lifetime electricity meter. For anyone with an Infinity
system who wants to see and control it next to the rest of their home.

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=soullink9&repository=HA-Marketplace-Carrier-Infinity&category=integration)

[![Open your Home Assistant instance and start setting up Carrier Infinity (Cloud).](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=carrier_infinity)

- **A thermostat for every zone:** mode, temperatures, fan speed, and Carrier's activities (home, away, sleep, wake,
  manual, vacation) as presets, plus **Resume schedule**.
- **Changes show straight away:** what you change in Home Assistant shows at once, and changes made at the wall or in
  the Carrier app arrive within seconds.
- **Outdoor temperature**, from the outdoor unit.
- **One electricity meter for the whole system** that only counts up and never resets, ready for the Energy dashboard.
- **New thermostats and zones appear by themselves**, without reloading.
- Setup and settings are done entirely in the UI, with no YAML, API keys or extra packages.

Everything appears on one device per thermostat. This is a **cloud** integration and a hobby project: it needs
internet access and a Carrier account, and it stops working if Carrier changes its private API until the library
underneath catches up. Newer Infinity thermostat firmware has no local option that works without extra hardware or
modified firmware; the [Local Control](docs/Local-Control.md) page covers what exists.

## Install

**Needs:** Home Assistant 2026.11 or newer.

1. **Download.** Install **Carrier Infinity (Cloud)** from the Marketplace (**Settings → Marketplace**), or copy
   `custom_components/carrier_infinity` into `/config/custom_components/` and restart.
2. **Add the integration.** **Settings → Devices & services → Add integration → Carrier Infinity (Cloud)**, and sign
   in with your Carrier app username and password.
3. **Configure.** There is nothing else to set: every thermostat on the account is added. To track the system's
   electricity, add its **Electricity** sensor under **Individual devices** in the Energy dashboard's settings. To
   change the saved password later, use **Reconfigure** on the integration's menu. [Installation](docs/Installation.md)
   has the details.

## Documentation

The other pages here cover everything else:

| Page | What's in it |
|---|---|
| [Installation](docs/Installation.md) | What it needs, supported devices, installing, signing in, password changes, updating and removing. |
| [Entities](docs/Entities.md) | Every entity, with its entity ID, units, and what each control does on your system. |
| [Dashboards and Automations](docs/Dashboards-and-Automations.md) | What people use it for, ready-made cards and automation examples. |
| [How the Numbers Work](docs/How-the-Numbers-Work.md) | Where each value comes from, how quickly it updates, and how the lifetime electricity total is counted. |
| [Troubleshooting](docs/Troubleshooting.md) | Slow updates, unavailable entities, known limitations, debug logs and diagnostics. |
| [Privacy](docs/Privacy.md) | Every request it sends, telemetry (none), and how your password is kept. |
| [Local Control](docs/Local-Control.md) | Why this uses Carrier's cloud, and the local options that exist. |
| [Development](docs/Development.md) | How it works inside, the file map, and the tests. |

## Privacy and Security

No extra accounts, no API keys and no tracking. The only outside connections are to Carrier's own cloud, the same
servers the Carrier app uses: your username and password to sign in, then requests for your systems' status,
settings and energy figures, a live connection for changes, and the changes you make. Your password is stored by
Home Assistant in the config entry like any other integration's sign-in, and is kept out of the logs and the
diagnostics file. There is no telemetry: nothing reports usage anywhere, and the repository's workflows turn off the
GitHub CLI's opt-out telemetry. See [Privacy](docs/Privacy.md) and [SECURITY.md](SECURITY.md).

## Contributing

Bug reports and pull requests are welcome: [open an issue](https://github.com/soullink9/HA-Marketplace-Carrier-Infinity/issues/new/choose).
[Development](docs/Development.md) explains how it works inside, and [CONTRIBUTING.md](CONTRIBUTING.md) how to check
and release a change.

## Credits

- **Carrier's cloud** (Carrier Global Corporation): the thermostats' data and controls, through the same service the
  Carrier app uses.
- **[carrier_api](https://github.com/dahlb/carrier_api)** by [dahlb](https://github.com/dahlb) (MIT licence): every
  exchange with Carrier's cloud goes through this library, which Home Assistant installs as a requirement. The
  recorded Carrier responses in `tests/fixtures` come from its test suite, with its licence alongside.

Carrier and Infinity are trademarks of Carrier. This project is not affiliated with or endorsed by Carrier.

The icon is original artwork made for this project.

Everything else was written for this project, with help from Claude, Anthropic's AI model.

## License

[MIT License](custom_components/carrier_infinity/LICENSE). You may use, copy, change and share this integration
freely, as long as you keep the copyright notice. The data it reads stays under Carrier's terms.
