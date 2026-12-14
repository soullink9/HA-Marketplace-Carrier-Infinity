# Dashboards and Automations

Everything here uses Home Assistant's built-in cards and automations: nothing extra to install. The examples use a
thermostat named **Home** with a zone named **Living Room**; replace the entity IDs with yours (see
[Entities](Entities.md)).

## What people use it for

- **One place for the whole home:** see and change every zone next to your lights and sensors, on a dashboard or by
  voice through Home Assistant's assistants.
- **Away when nobody's home:** switch to Carrier's Away activity when the last person leaves, and back when someone
  returns (the first automation below).
- **Weather-aware comfort:** use the outdoor temperature to warn you about a cold night, or to decide when to open
  the windows instead of cooling.
- **Energy tracking:** add the electricity meter to the Energy dashboard to see what heating and cooling cost
  you each day, month and year.
- **Keeping an eye on things:** get a notification when a zone is far from its target, or when the thermostat goes
  offline.

## Cards

### A thermostat per zone

The built-in **Thermostat** card shows a zone with its target, mode and presets:

```yaml
type: thermostat
entity: climate.home_living_room
features:
  - type: climate-hvac-modes
  - type: climate-preset-modes
    style: dropdown
  - type: climate-fan-modes
    style: icons
```

### Outdoor temperature and electricity

```yaml
type: entities
title: Heating and cooling
entities:
  - entity: sensor.home_outdoor_temperature
  - entity: sensor.home_electricity
```

For a history of the system's electricity, a **Statistics graph** card:

```yaml
type: statistics-graph
title: Heating and cooling electricity
entities:
  - sensor.home_electricity
stat_types:
  - change
period: day
chart_type: bar
days_to_show: 30
```

### The Energy dashboard

Add the **Electricity** sensor under **Individual devices** in **Settings → Dashboards → Energy**. It shows how much
of your home's electricity went to heating and cooling. Don't add it as grid consumption: it's one appliance, not
your whole home.

## Automations

### Away when everyone leaves

Holds the zone on Carrier's **Away** activity when nobody is home, and returns it to its schedule when someone comes
back:

```yaml
alias: Carrier away when everyone leaves
triggers:
  - trigger: state
    entity_id: zone.home
    to: "0"
    for: "00:10:00"
    id: left
  - trigger: numeric_state
    entity_id: zone.home
    above: 0
    id: back
actions:
  - action: climate.set_preset_mode
    target:
      entity_id: climate.home_living_room
    data:
      preset_mode: "{{ 'away' if trigger.id == 'left' else 'resume' }}"
```

`resume` is the **Resume schedule** preset: it drops the hold. Every zone has its own presets, so list each zone's
thermostat under `entity_id` to change them all.

### Tell me when it's cold outside

```yaml
alias: Cold outside
triggers:
  - trigger: numeric_state
    entity_id: sensor.home_outdoor_temperature
    below: 20
actions:
  - action: notify.notify
    data:
      message: "It's {{ states('sensor.home_outdoor_temperature') }}° outside."
```

The threshold is in your Home Assistant unit (°F or °C), whatever the thermostat shows.

### Good to know

- **The mode is shared by every zone.** `climate.set_hvac_mode` on one zone changes it for the whole system, as on
  the wall control.
- **Setting a temperature holds the zone** on its Manual activity indefinitely. Use the `resume` preset to go back
  to the schedule.
- Changes made by an automation show straight away, even while Carrier's cloud is still catching up
  ([How the Numbers Work](How-the-Numbers-Work.md#how-quickly-it-updates)).
