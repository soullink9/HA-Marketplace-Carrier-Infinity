# Troubleshooting

Start with the log: **Settings → System → Logs**, search for `carrier_infinity` (and `carrier_api` for the library).

## Setup says "Invalid username or password"

Use the username and password you sign in with in the Carrier app. Check you can sign in there first.

## Setup says "Could not reach the Carrier cloud"

Home Assistant couldn't get through to Carrier: no internet, or Carrier's cloud is down. Try again later.

## "This Carrier account is already set up"

That account is already added. One entry covers every thermostat on the account.

## "Reconfiguration required" / "Carrier password changed"

Carrier stopped accepting the saved password (you changed it in the Carrier app, for example). Open the notice and
enter the current password. Updates stop until you do, so a wrong password can't lock the account. If you know the
password is about to change, use **Reconfigure** on the integration's menu instead.

## "Something unexpected went wrong"

The sign-in check hit an error the integration doesn't recognise. Try again; if it keeps happening, the Home
Assistant log has the details (your password is blanked out of it), and an issue with that log helps.

## Changes from the wall or the app are slow to show

They normally arrive within seconds over Carrier's live connection. If that connection drops, the integration
reconnects (waiting longer each time it fails, up to 10 minutes), and the 5-minute refresh keeps things up to date
meanwhile. Turn on debug logging (below) to see "Carrier websocket dropped" messages.

## A change from Home Assistant seems to undo itself

For 5 minutes after a change, Home Assistant shows the value it sent, because Carrier's cloud keeps reporting the old
one for a while. If the cloud still reports the old value after that, Carrier didn't apply the change: check the
thermostat, and the log for **The Carrier cloud rejected the change**.

## Everything is unavailable

- **The thermostat is offline with Carrier.** Check it's connected (the Carrier app shows the same).
- **Carrier's cloud is down.** The log shows **Could not reach the Carrier cloud** or **Carrier cloud error**. It
  recovers on its own; the next try comes a minute later.
- **Carrier started sending something new** (a new preset or fan speed, for example) that the library can't read yet.
  The log shows **Carrier cloud error** with a `KeyError` or `ValueError`. This needs a newer
  [carrier_api](https://github.com/dahlb/carrier_api); please [open an issue](https://github.com/soullink9/HA-Marketplace-Carrier-Infinity/issues/new/choose).

## One zone is unavailable, or a zone is missing

A zone Carrier no longer reports is unavailable. A new zone (or a thermostat added to the account) gets its entities
at the next update, within 5 minutes; reload the integration (**Settings → Devices & services → Carrier Infinity
(Cloud) → ⋮ → Reload**) to see it sooner. A thermostat that's no longer on the account can be deleted from its device
page.

## A mode is missing

Only the modes your equipment supports are offered. Heat/Cool needs both heating and cooling; Fan only needs a fan.

## The electricity meter looks wrong

- Right after setup it starts at this year's usage so far, not your system's lifetime usage.
- It updates in steps, as Carrier updates its own figures.
- Around New Year it may wait a few days for Carrier to publish last year's final total.

[How the Numbers Work](How-the-Numbers-Work.md#the-electricity-meter) explains all three.

## Known limitations

- **It needs Carrier's cloud.** When your internet connection or Carrier's cloud is down, the entities are
  unavailable and changes can't be sent. The thermostat itself keeps running its schedule.
- **Carrier's private API can change.** Carrier doesn't publish it, so a change on their side can stop the integration
  until [carrier_api](https://github.com/dahlb/carrier_api) catches up.
- **Changes take a few minutes to settle in Carrier's cloud.** Home Assistant shows what you set straight away; see
  [A change from Home Assistant seems to undo itself](#a-change-from-home-assistant-seems-to-undo-itself).
- **The system mode is shared by every zone.** Changing it on one zone changes it on all of them, as at the wall.
- **Setting a temperature holds the zone's manual activity indefinitely**, as at the wall. Choose **Resume schedule**
  to return to the schedule.
- **No schedule editing, humidifier, ventilator or dehumidify controls, and no gas usage.** The integration shows what
  carrier_api reads reliably: zone controls, outdoor temperature and electricity.
- **The electricity meter starts at this year's usage so far** and only knows what Carrier reports per year (see
  [The electricity meter looks wrong](#the-electricity-meter-looks-wrong)).
- **A thermostat removed from your Carrier account isn't removed automatically.** Delete its device yourself (see
  [Installation](Installation.md#removing)).

## Debug logging

On the integration's page choose **Enable debug logging**, reproduce the problem, then **Disable debug logging** to
download the log. The password and Carrier's tokens are kept out of it, but it contains your thermostat's serial
number, so check it before posting.

**Download diagnostics** on the integration's page gives everything Carrier reports for your systems, with your
username, password, tokens and serial numbers redacted. Attach it to an issue alongside the log.

## Still stuck

[Open an issue](https://github.com/soullink9/HA-Marketplace-Carrier-Infinity/issues/new/choose) with the Carrier form:
your versions, the thermostat's model and software version, the log, and the diagnostics file.
