# EVCC Card for Home Assistant

[![hacs_badge](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://github.com/hacs/integration) [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE) [![HACS Validate](https://github.com/mkshb/hass-evcc-card/actions/workflows/validate.yaml/badge.svg)](https://github.com/mkshb/hass-evcc-card/actions/workflows/validate.yaml) <!-- LANGUAGES_START -->![Supported languages](https://img.shields.io/badge/languages-de%20%7C%20en%20%7C%20es%20%7C%20fr%20%7C%20hr%20%7C%20it%20%7C%20nl%20%7C%20pl%20%7C%20pt-blue)<!-- LANGUAGES_END --> [![GitHub Stars](https://img.shields.io/github/stars/mkshb/hass-evcc-card?style=flat)](https://github.com/mkshb/hass-evcc-card/stargazers) [![Last Commit](https://img.shields.io/github/last-commit/mkshb/hass-evcc-card)](https://github.com/mkshb/hass-evcc-card/commits/main) [![Open Issues](https://img.shields.io/github/issues/mkshb/hass-evcc-card)](https://github.com/mkshb/hass-evcc-card/issues)

A custom Lovelace card for [Home Assistant](https://www.home-assistant.io/) that provides a comprehensive dashboard for [EVCC](https://evcc.io/) - the open-source EV charging controller - using the [ha-evcc integration](https://github.com/marq24/ha-evcc).

All charge points and site entities are **automatically discovered** via the HA entity registry - no manual entity mapping required. Starting with v0.5.0, the card includes a **native visual editor** - just add the card and configure everything interactively.

---

## Screenshots

<table>
<tr>
<td align="center"><b>Charge Point</b></td>
<td align="center"><b>Site</b></td>
<td align="center"><b>Flow</b></td>
<td align="center"><b>Grid</b></td>
</tr>
<tr>
<td>
<a href="#loadpoint-default"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/loadpoint-dark.png" width="200"></a>
<a href="#loadpoint-default"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/loadpoint-light.png" width="200"></a>
</td>
<td>
<a href="#site"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/site-dark.png" width="200"></a>
<a href="#site"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/site-light.png" width="200"></a>
</td>
<td>
<a href="#flow"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/flow-dark.png" width="200"></a>
<a href="#flow"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/flow-light.png" width="200"></a>
</td>
<td>
<a href="#grid"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/grid-dark.png" width="200"></a>
<a href="#grid"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/grid-light.png" width="200"></a>
</td>
</tr>
<tr>
<td align="center"><b>Statistics</b></td>
<td align="center"><b>Battery</b></td>
<td align="center"><b>Compact</b></td>
<td align="center"><b>Plan</b></td>
</tr>
<tr>
<td>
<a href="#stats"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/stats-dark.png" width="200"></a>
<a href="#stats"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/stats-light.png" width="200"></a>
</td>
<td>
<a href="#battery"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/battery-dark.png" width="200"></a>
<a href="#battery"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/battery-light.png" width="200"></a>
</td>
<td>
<a href="#compact"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/compact-dark.png" width="200"></a>
<a href="#compact"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/compact-light.png" width="200"></a>
</td>
<td>
<a href="#plan"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/plan-dark.png" width="200"></a>
<a href="#plan"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/plan-light.png" width="200"></a>
</td>
</tr>
<tr>
<td align="center"><b>Priority</b></td>
<td align="center"><b>Repeat plan</b></td>
<td align="center"><b>Vehicle</b></td>
<td align="center"><b>Optimizer</b></td>
</tr>
<tr>
<td>
<a href="#priority"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/priority-dark.png" width="200"></a>
<a href="#priority"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/priority-light.png" width="200"></a>
</td>
<td>
<a href="#repeatplan"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/repeatplan-dark.png" width="200"></a>
<a href="#repeatplan"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/repeatplan-light.png" width="200"></a>
</td>
<td>
<a href="#vehicle"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/vehicle-dark.png" width="200"></a>
<a href="#vehicle"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/vehicle-light.png" width="200"></a>
</td>
<td>
<a href="#optimizer"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/optimizer-dark.png" width="200"></a>
<a href="#optimizer"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/optimizer-light.png" width="200"></a>
</td>
</tr>
<tr>
<td align="center"><b>Forecast</b></td>
</tr>
<tr>
<td>
<a href="#forecast"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/forecast-dark.png" width="200"></a>
<a href="#forecast"><img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/forecast-light.png" width="200"></a>
</td>
</tr>
</table>

---

## Features

| Feature | Description |
|---|---|
| **Auto-discovery** | Automatically detects all charge points and site entities via the HA entity registry - zero configuration |
| **Visual editor** | Native card editor in Home Assistant - configure everything interactively, no YAML needed |
| **Live updates** | Power, SoC and status update in real time without full re-render |
| **Responsive scaling** | Card automatically scales to fit larger screens via CSS container queries; can be overridden with a fixed `size` |
| **SoC display** | Vehicle state of charge as a progress bar with percentage and estimated range |
| **Slider controls** | Adjust Target SoC, Min SoC, Priority, smart charging limit, feed-in priority limit, battery boost, solar share, Max current and Min current inline |
| **Phase switching** | Auto / 1-phase / 3-phase control built in |
| **Plan strategies** | Continuous charging and battery preconditioning settings inline in the plan block |
| **Repeating plans** | `repeatplan` mode lists evcc's weekly repeating charge plans per vehicle and toggles them on/off |
| **Vehicle view** | `vehicle` mode shows one vehicle, plugged in or not: charge level, range, odometer, plans and totals from evcc, plus lock, doors, location and commands from the vehicle's own integration |
| **Live plan preview** | In `plan` mode, a live chart previews the planned charging window over the upcoming tariff/forecast, with duration, power and average price/CO₂ |
| **Session statistics** | `stats` mode is powered directly by evcc's charging-session history: no helper sensors or recorder setup, with energy, cost, savings, solar share and a breakdown by vehicle or charge point |
| **Heating loadpoints** | Heat-pump / heating loadpoints are detected automatically: no EV charge plan, and the target/limit is shown as a temperature |
| **Action indicators** | Pending phase switches (1↔3 phase) and PV-charging start/stop shown as inline countdown chips |
| **Diagnostics** | Built-in `debug` mode collects card / HA / integration state into a copy-paste-ready bug report |
| **Multi-language** | Support for various languages - auto-detected from HA language setting, easily extensible |

---

## Prerequisites

- [Home Assistant](https://www.home-assistant.io/) **2024.9 or newer**: the visual editor needs the folded sections of its forms
- [ha-evcc](https://github.com/marq24/ha-evcc) **2026.6.4 or newer**, installed and configured, with a running [EVCC](https://evcc.io/) instance connected to it. This is the first release whose WebSocket data API delivers what the plan preview, plans in kWh and the statistics rely on. On an older ha-evcc the plan preview and the statistics show a note with the required version instead, and the debug view says so too.
- [EVCC](https://evcc.io/) **0.316 or newer** is recommended. Older versions with the **PV** and **Min+PV** modes still work, but from 0.11.0 on the card will need evcc 0.316, see [Charge modes](#charge-modes).
- For the SoC forecast of the optimizer, grid discharging and the clear button of the grid charge limit in the `battery` mode, ha-evcc **2026.10.1 or newer** is required, for the button that recomputes the forecast **2026.10.2 or newer**. The `optimizer` mode needs ha-evcc **2026.10.1 or newer** as well.

---

## Installation

### Via the Marketplace or HACS (recommended)

`hass-evcc-card` is part of the **default catalog** - no custom repository setup needed. Since Home Assistant 2026.11, HACS is built into Home Assistant as the **Marketplace**; before that, the same steps work in HACS.

1. Open **Settings → Marketplace** in Home Assistant (before 2026.11: **HACS**)
2. Search for **EVCC Card**
3. Click **Download**
4. Reload your browser

[![Open in the Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=mkshb&repository=hass-evcc-card&category=plugin)

> **Note for YAML mode users:** If your Lovelace is configured with `mode: yaml` in `configuration.yaml`, the Marketplace (or HACS) cannot register the resource automatically. Add the resource entry manually - see [Manual resource registration](#manual-resource-registration) below.

### Manual installation

1. Download `evcc-card.js` and the `locales/` folder from the [latest release](../../releases/latest)
2. Copy them to `config/www/hass-evcc-card/` in your Home Assistant instance, preserving the folder structure:

```
config/www/hass-evcc-card/
├── evcc-card.js
└── locales/
    ├── index.json
    └── *.json
```

3. Register the resource - see [Manual resource registration](#manual-resource-registration) below.
4. Reload your browser

### Manual resource registration

Depending on how your Lovelace is set up, register the resource in one of two ways:

**UI mode** (default): Go to **Settings → Dashboards → ⋮ → Resources** and add:

```yaml
url: /local/community/hass-evcc-card/evcc-card.js  # if installed via the Marketplace or HACS
# or
url: /local/hass-evcc-card/evcc-card.js            # if installed manually
type: module
```

**YAML mode** (`lovelace_mode: yaml` in `configuration.yaml`): Add the resource to your Lovelace YAML configuration file (typically `ui-lovelace.yaml` or referenced via `lovelace: !include`):

```yaml
resources:
  - url: /local/community/hass-evcc-card/evcc-card.js  # if installed via the Marketplace or HACS
    type: module
  # or
  - url: /local/hass-evcc-card/evcc-card.js            # if installed manually
    type: module
```

The former HACS path `/hacsfiles/hass-evcc-card/evcc-card.js` keeps working; with resources in YAML, Home Assistant 2026.11 shows a repair that reminds you to change it to `/local/community/`.

Then restart Home Assistant or reload the Lovelace resources.

---

## Configuration

Add the card to any Lovelace dashboard and use the **visual editor** to configure it - all options are available interactively, and the editor shows only the options relevant to the selected mode.

Adding an evcc entity to a dashboard offers the card straight away: the picker suggests the **Loadpoint** and **Compact** views for a charge point entity and the **Site** and **Flow** views for a site, meter or vehicle entity, with the charge point already filled in.

### Configuration options

| Option | Type | Default | Description |
|---|---|---|---|
| `mode` | `string` | `loadpoint` | Card mode: `loadpoint`, `compact`, `battery`, `optimizer`, `forecast`, `site`, `flow`, `grid`, `stats`, `plan`, `repeatplan`, `priority`, `vehicle`, `debug` |
| `title` | `string` | *(auto)* | Replaces the default card header |
| `loadpoint` | `string` | *(the only one)* | `loadpoint`, `compact` and `plan` mode: the charge point of the card, by name. One card shows one charge point, add a card for each further one. Can be left out when evcc has just one charge point, see [One charge point per card](#one-charge-point-per-card) |
| `loadpoints` | `list` | *(all)* | `priority` mode: filter charge points by name |
| `language` | `string` | *(auto)* | Override the language of the texts, numbers, dates and times |
| `size` | `string` | *(auto)* | Fixed card scale: `small`, `medium` or `large`. When unset, the card auto-scales to its container width |
| `no_plan` | `boolean` / `list` | *(none)* | Hide the charge plan block: `true` for the charge point(s) of the card, or a list of charge point names. The vehicle stays selectable in the header, and `compact` drops its plan tab |
| `vehicle` | `string` | *(the only one)* | The vehicle of the `vehicle` and `repeatplan` mode, by the name ha-evcc uses in its entity ids (`ex30` for `sensor.evcc_ex30_configvehicle_soc`). Can be left out when evcc knows just one vehicle. See [`vehicle`](#vehicle) |
| `vehicle_device` | `string` | *(auto)* | `vehicle` mode: the Home Assistant device of the vehicle's own integration, as a device id; `none` keeps the card without one |
| `vehicle_image` | `string` | *(none)* | `vehicle` mode: a picture of the car, from the HA media (`media-source://...`), a path (`/local/ex30.png`) or an http(s) address |
| `vehicle_image_connected` | `string` | *(none)* | `vehicle` mode: the picture while the car is plugged in at an evcc charge point, same forms as `vehicle_image` |
| `vehicle_image_charging` | `string` | *(none)* | `vehicle` mode: the picture while the car charges at an evcc charge point, same forms as `vehicle_image` |
| `vehicle_actions` | `boolean` | `false` | `vehicle` mode: `true` lets the card send commands to the vehicle (lock, climate, the device's buttons) |
| `vehicle_entities` | `map` | *(auto)* | `vehicle` mode: assigns entities to the roles of the vehicle by hand, see [Assigning entities](#assigning-entities) |
| `no_pv` | `boolean` / `list` | *(none)* | YAML only. `true` for the charge point(s) of the card, or a list of charge point names: treat them as having **no PV system**: the **Smart** mode is offered only when a dynamic tariff is configured (otherwise only **Off** / **Fast** remain), the solar share slider is hidden. evcc itself does this only when neither a PV meter nor a grid meter is configured, so most installations do not need it. See [Charge modes](#charge-modes) below |
| `disabled_loadpoints` | `string` | `hide` | How to treat charge points disabled in the evcc configuration (ha-evcc 2026.8.8+), `loadpoint` and `compact` modes only: `hide` removes them from the card, `dim` shows them grayed out with a "Disabled" badge, `show` keeps the previous behavior. `plan` and `priority` always leave them out |
| `site_details` | `string` | `expanded` | `collapsed` to hide the IN/OUT detail table by default in `site` and `flow` mode |
| `charge_current_settings` | `string` | `collapsed` | `expanded` to show charge settings expanded by default |
| `hide_settings` | `list` | *(none)* | Remove individual settings from the `loadpoint` / `compact` card: `limit_soc`, `min_soc`, `phases`, `max_current`, `min_current`, `battery_boost`, `solar_share`, `priority`, `smart_cost_limit`, `smart_feed_in_priority_limit`. See [Slider settings](#slider-settings) |
| `hide_soc_chart` | `boolean` | `false` | `battery` mode: `true` leaves out the state of charge chart, for a card that is only used for the settings. Highest and lowest SoC of the optimizer stay in the status |
| `sections` | `list` | *(all)* | `forecast` mode: what the card shows, any of `solar`, `price` (with the price in the header and the feed-in rate) and `co2` (only while evcc optimizes for CO₂) |
| `hide_disabled_hint` | `boolean` | `false` | `true` hides the warning triangle that the `loadpoint`, `compact`, `plan`, `battery`, `optimizer` and `vehicle` modes show administrators while an entity they need is disabled in Home Assistant. See [Disabled entities](#disabled-entities) |
| `slider_steps` | `map` | *(entity)* | Override the step of a number slider per setting (visual editor: **Advanced**), e.g. `{ smart_cost_limit: 0.01, limit_soc: 5 }`. Keys are ha-evcc feature names and are matched exactly. Also sets the increment of the − / + buttons in the direct-input panel. Number entities only. See [Slider settings](#slider-settings) |
| `stats_period` | `string` | *(see note)* | Statistics period: `month`, `year`, `total`, `none`. Unconfigured, the `stats` mode opens on the most recent month and the footer under `site`/`grid`/`flow` summarises everything; `none` hides that footer. The older values `30d`, `365d` and `thisYear` are still accepted and show the month (`30d`) or the year (`365d`, `thisYear`) |
| `stats_exclude_loadpoints` | `list` | | Charge points the statistics leave out, in the `stats` mode (charging and heating) and in the summary row under `site`/`grid`/`flow`: `[wp]`. Takes the charge point names the card uses elsewhere, or their evcc titles |
| `prefix` | `string` | *(auto)* | Entity prefix, auto-detected from ha-evcc. With more than one ha-evcc entry the visual editor offers the instance to use; the first entry is the default and needs no `prefix` |

> **Invalid values are rejected.** `mode`, `size`, `disabled_loadpoints` and `stats_period` only accept the values listed above, and `prefix`, `language`, `loadpoint` and `loadpoints` have to be non-empty; `loadpoint` and `loadpoints` cannot be combined, and a `loadpoint`, `compact`, `plan` or `repeatplan` card takes one charge point or vehicle. A dashboard carrying something else shows the Home Assistant error card naming the option, instead of quietly falling back to another view.

### One charge point per card

A `loadpoint`, `compact` or `plan` card shows one charge point, set with `loadpoint`. With a single charge point in evcc it can be left out. A card without `loadpoint` while evcc has several asks to pick one and lists the available ones; a list of several under `loadpoints` is rejected with the Home Assistant error card. **What to do:** pick the charge point of the card under **Charge point** in the visual editor (or set `loadpoint: <name>`) and add a card for each further one.

The same goes for the vehicles of a `repeatplan` card: set the card's vehicle with `vehicle`. Without it, a card asks to pick one while several vehicles have repeating plans, and a list of several under `repeating_plan_vehicles` is rejected.

The `priority` mode stays a list of all charge points, narrowed with `loadpoints` if wanted.

---

## Modes

### `loadpoint` (default)

The main charge point view. For each discovered charge point it shows:

- Charge mode buttons (Off / Smart / Fast, plus the **Always charge** row of the Smart mode) - see [Charge modes](#charge-modes) for when which mode is shown
- The vehicle at the charge point, picked right there as in evcc: its name is a list of the vehicles evcc knows, plus the guest vehicle (or *no vehicle* while nothing is plugged in). A pick assigns the vehicle in evcc, also with `no_plan`. Not on heating charge points
- Vehicle SoC progress bar with percentage and estimated range
- Current charging session: energy, cost, duration, phases
- Sliders: Target SoC, Min SoC - tap the value next to any slider to enter it directly, see [Slider settings](#slider-settings)
- Charge plan block

A tap on a value in the header opens the more-info dialog of the ha-evcc entity behind it, as the rows of the `site` and `flow` views do: the status badge and the remaining time, the vehicle's SoC and range, the charging power, current and phases, and the figures of the charging session. The sliders keep their own action.

#### Charge modes

The card renders the modes the ha-evcc mode entity offers, so it follows whatever evcc version is behind it:

| evcc version | Modes shown |
| --- | --- |
| 0.316 and newer | **Off** / **Smart** / **Fast**, plus an **Always charge** row (Off / On / Once) under the buttons while the Smart mode is active |
| before 0.316 | **Off** / **PV** / **Min+PV** / **Fast** |

evcc 0.316 replaced the **PV** mode with **Smart** and turned **Min+PV** into the **Always charge** setting of the Smart mode: charge without interruption at least at the minimum current, either permanently (**On**) or for the running session only (**Once**). ha-evcc 2026.8.3 or newer detects this on startup, so after updating evcc, reload the ha-evcc integration once (or restart Home Assistant) for the new modes to appear. Switch devices (a heat pump with SG-Ready, a heating rod) get no Always charge row, as in evcc itself.

> **Upcoming:** the card still shows the PV and Min+PV modes of evcc before 0.316. From 0.11.0 on it will only support the Smart mode, so please update evcc to 0.316 or newer.

**Heating loadpoints** carry evcc's own labels: **Normal** / **Smart** / **Boost** instead of Off / Smart / Fast.

The **`no_pv`** option (YAML only) mirrors evcc's mode logic for an installation without a PV meter and without a grid meter, where the Smart mode depends on a dynamic electricity tariff. With a grid meter evcc keeps the solar modes, so the card does too and the option is not needed:

| Situation | Modes shown |
| --- | --- |
| `no_pv` set + dynamic tariff available | **Off** / **Smart** / **Fast** |
| `no_pv` set + no dynamic tariff | **Off** / **Fast** |

> A dynamic tariff is detected via the `tariff_grid` (price) or `tariff_co2` (CO2) sensor; if neither reports a value, only **Off** / **Fast** are offered. On an evcc before 0.316 the card does what evcc did then: **PV** is relabelled as **Smart** and still sets the underlying `pv` mode, **Min+PV** is dropped.

Under the loadpoint header a row of chips names what drives the charge point right now, as evcc does in its vehicle status:

- **Charge plan:** *"Charging plan starts 02:00"* or *"Charging plan active until 06:30"*, and a warning *"Goal will be reached 1 h 20 min later"* when evcc projects the end after the target time. A tap jumps to the plan block; in `compact` mode, where the chip sits above the tabs, it opens the plan tab. Not on heating loadpoints or with `no_plan`.
- **Minimum charge:** *"Minimum charging to 20 %"* while a connected vehicle is below its minimum SoC. A tap opens the minimum SoC entity.
- **Vehicle limit:** *"Vehicle limit 80 %"* when the charge limit set in the vehicle itself lies below evcc's limit, *"Vehicle limit 80 % reached"* once the SoC stands at it, and a warning *"Vehicle limit 80 % below charging goal"* when the plan aims higher; that one jumps to the plan, which repeats the warning. The limit is also a grey marker on the SoC bar. Heating loadpoints with a limit of their own show their *"Heater limit 60 °C"*. Reads `sensor.evcc_<loadpoint>_vehicle_limit_soc`; ha-evcc reports evcc's own limit there when the vehicle or heater sets none, so a value equal to it shows nothing.
- **Live action indicators** when evcc has scheduled a pending phase switch or PV-charging change, e.g. *"Switching to 3-phase in 0:42"* or *"PV charging on in 1:15"*. Like in evcc, the chip shows only while there is time to count down and disappears once the action is executed. Requires ha-evcc with the `phase_action` / `pv_action` sensors exposed.

The **CHARGE SETTINGS** section is collapsed by default and can be toggled using the gear icon. It contains:
- Phase switch: Auto / 1-phase / 3-phase
- Max current / Min current sliders
- Solar share - how much of the minimum charging power has to come from solar before evcc charges on surplus, 0 to 100 % in steps of 10, with evcc's explanation below the slider (for heating loadpoints the heating power). At 100 % charging starts once the surplus covers the minimum charging power, at 0 % as soon as there is any surplus. evcc ignores the setting while a power threshold is configured for the loadpoint (`enable_threshold` / `disable_threshold`), so the card shows it locked with a hint, as evcc does. Needs evcc 0.316 and ha-evcc 2026.9.5 (`number.evcc_<loadpoint>_solar_share`); not shown with `no_pv`
- Battery boost - lets the vehicle draw from the home battery; the slider sets the battery SoC threshold above which boosting is allowed. Only shown when ha-evcc exposes the battery boost entities (`battery_boost_limit`, `battery_boost`)
- Priority - PV-surplus priority of this charge point relative to the others
- Smart charging limit - threshold below which charging starts automatically. Without a limit the slider reads "none", 0 and negative prices are limits like any other, and the clear button removes it. The "active" hint comes from evcc itself (the `smart_cost_active` sensor). EVCC supports either CO2-based (g/kWh) **or** price-based (EUR/kWh) - not both simultaneously; the active mode is reflected in the entity's unit
- Feed-in priority limit - threshold above which EVCC prioritizes feeding into the grid over charging from PV surplus, shown directly under the smart charging limit. EVCC compares it with the feed-in tariff, so it is always a price, also while the smart charging limit is in g/kWh. It has a slider, an "active" hint (from the `smart_feed_in_priority_active` sensor) and a clear button. The `smart_feed_in_priority_limit` / `smart_feed_in_priority_active` entities ship **disabled by default** in ha-evcc, so the row stays hidden until you enable them

> **Price mode - slider range issue:** When switching the smart charging mode in EVCC from CO2-based to price-based, ha-evcc may not recreate the limit entity. The slider then still shows the CO2 range (0-500 g/kWh) instead of the price range. To fix this, go to Settings -> Devices & Services -> ha-evcc -> **Reconfigure**, and enable the option **"Remove and recreate all Devices"**.

#### Slider settings

Every slider in the card (target SoC, min SoC, current limits, battery boost, solar share, priority, smart charging limit, feed-in priority limit, and the target SoC of the charge plan) can also be set without dragging:

- **Direct input** - tap the value next to the slider. A touch-sized row opens below it with **−** and **+** buttons, a number field with the unit, and apply / cancel. The buttons walk the slider step (for the current sliders: the next available option), the field accepts an exact value with either a comma or a dot and is clamped to the slider range. **Enter** or **✓** writes the value, **Escape** or **✕** discards it. Only one panel is open at a time.
- **Keyboard** - with the slider focused, the arrow keys, Home / End and PageUp / PageDown change the value and write it as well. Everything else that reacts to a tap (the more-info rows, the flow graphic that folds the detail table, the buttons and chips) is reachable with Tab and fires on Enter or Space.
- **Step size** - the step comes from the ha-evcc entity (for example 0.005 for the smart charging limit). Use `slider_steps` to make a slider coarser or finer per setting; the − / + buttons follow the same step. The visual editor has a field per slider in its folded **Advanced** section, in YAML it reads:

  ```yaml
  type: custom:evcc-card
  slider_steps:
    smart_cost_limit: 0.01
    limit_soc: 5
  ```

  The key is the ha-evcc feature name and has to match it exactly: `limit_soc` steers the target SoC and nothing else, `soc` steers nothing at all. `slider_steps` applies to settings ha-evcc provides as a `number` entity. The current limits, the min SoC and, depending on the ha-evcc version, the target SoC come as a `select`; their sliders walk the option list, so a step configured for them has no effect and the card says so in the browser console.

- **Hide settings** - settings you never touch can be removed from the card with `hide_settings` (also available in the visual editor). The list applies to every charge point on the card; use a card per charge point (`loadpoint`) if charge points need different sets. When everything in the charge settings section is hidden, the section and its gear button disappear:

  ```yaml
  type: custom:evcc-card
  hide_settings:
    - smart_feed_in_priority_limit
    - priority
    - phases
  ```

> **Resetting a limit:** the smart charging limit and the feed-in priority limit have a **clear** button that removes the limit in evcc. The other sliders have no default value in evcc, so there is nothing to reset them to.
>
> The clear buttons (`button.evcc_<loadpoint>_smart_cost_limit`, `button.evcc_<loadpoint>_smart_feed_in_priority_limit`) ship **disabled by default** in ha-evcc. Without its clear button a limit could be set but never removed again, so the card offers the limit only once the button is enabled. See [Disabled entities](#disabled-entities).

<img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/slider-input-dark.png" width="400"> <img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/slider-input-light.png" width="400">

<img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/loadpoint-dark.png" width="400"> <img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/loadpoint-light.png" width="400">

---

### `site`

Full site energy overview:

- PV production bar split into: home consumption / charging / battery / feed-in
- Individual PV string values (e.g. BKW, Dach) shown as indented sub-rows
- Live power table with IN/OUT sections: Grid import/export, PV generation, home consumption, charging, battery
- Battery SoC shown inline in the charging/discharging row
- Every charge point shown as an indented sub-row under the charging row
- The table keeps its rows while the power moves, so the card keeps its height and the dashboard stays still: everything the installation has is listed, without power dimmed. Grid and battery are one row each on the side the power flows (import and discharge under IN, export and charge under OUT, idle under IN)

The IN/OUT detail table can be toggled by clicking the power bar. It opens expanded by default; set `site_details` to `collapsed` in the editor to start collapsed instead.

<img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/site-dark.png" width="400"> <img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/site-light.png" width="400">

---

### `flow`

Sankey-style energy flow diagram showing how energy is distributed from sources to consumers in real time:

- **Sources** (left): PV strings, battery (discharging), grid import — each as a colored node
- **Consumers** (right): home consumption, individual charge points, battery (charging), grid export
- Flowing bands connect sources to consumers, with width proportional to power — PV is distributed first, then battery, then grid
- Each node shows an MDI icon and current power value; battery and vehicle nodes include SoC as a sub-label
- All nodes are clickable to open the Home Assistant entity detail dialog
- Collapsible IN/OUT detail table below — click the diagram to toggle (same as `site` mode)
- The diagram has a fixed height per installation, room for every node it could show, so nodes coming and going only redistribute the bands and the card keeps its height

<img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/flow-dark.png" width="400"> <img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/flow-light.png" width="400">

---

### `grid`

Compact site energy overview with a focus on the current grid status:

- Large net grid value with color coding: red for import, green for export
- Solar self-sufficiency badge (e.g. `86 % Solar`), dimmed at 0 %
- Three sections of chips: generation (PV), grid & battery (saying the direction: import or export, charging or discharging), consumption (home and every charge point with vehicle SoC/temperature)
- Chips without power stay, dimmed, so the card keeps its height while the power moves (on a card of about 400 px or less the direction labels of grid and battery can still wrap their section)

<img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/grid-dark.png" width="400"> <img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/grid-light.png" width="400">

---

### `stats`

Charging statistics, powered directly by evcc's **charging-session history**, and heating statistics from evcc's **energy history**. No helper sensors and no HA Recorder setup are required: the card reads the data via the integration's WebSocket data API and computes everything in the browser.

- **Period:** **Month**, **Year** or **Total**, with one stepper in the header to pick the month or year
- **Overview:** charged energy, cost and the amount **saved** against the grid price evcc compares with, plus a bar splitting the energy into **solar** and **grid**
- **History:** bars for the period, energy split into solar and grid; switch them to **Cost** or **CO₂** where the sessions carry those values. Hover or tap a bar for its values
- **By vehicle / by charge point:** one bar per vehicle or charge point with energy, sessions and cost. Shown when there is more than one of them
- **Totals:** sessions, charge duration, average price and, where available, average CO₂

| Period | Bars |
|---|---|
| **Month** | One bar per day of the selected month |
| **Year** | One bar per month of the selected year |
| **Total** | One bar per year (falls back to monthly when only one year of data exists) |

- The charging data comes from a single request that is cached for 5 minutes on the card and additionally cached inside the integration, so switching periods, metrics and groupings is instant and puts practically no load on evcc.
- A compact summary of the charging statistics also appears as a footer row at the bottom of `site` and `grid` cards. The period shown there is controlled via `stats_period` (default: `total`); set `stats_period` to `none` to hide the footer entirely.

**Charging and heating:** evcc creates a session for a heating loadpoint (a heat pump with SG Ready, a heating rod) only when it boosts it itself, the energy of its normal operation is only in evcc's energy history. With ha-evcc 2026.12.4 or newer (WebSocket command `evcc_intg/energy_history`) and evcc 0.311 or newer, a switch **Charging | Heating** appears next to the period:

- **Charging** shows the statistics above, without the heating loadpoints
- **Heating** shows the energy of the heating loadpoints from evcc's energy history: the total of the period, bars per day, month or year (stacked by device with more than one) and the energy by device. The energy history has no solar share, cost or CO₂ per loadpoint, so the heating view shows energy only
- Without heating loadpoints there is no switch; with heating loadpoints only, the card shows the heating view directly
- The heating view asks for the months since the start of the history and, in the month scope, for the days of that month. The card keeps each answer for 5 minutes, the integration until evcc has written its next 15 minute slot

With an ha-evcc before 2026.12.4, heating loadpoints are included in the charging statistics like any other loadpoint, as before. To leave a loadpoint out of the statistics altogether, list it in `stats_exclude_loadpoints`.

> **Saved** is what the charged energy would have cost at the grid price evcc compares against (`referencePricePerKWh` of each session), minus what it actually cost. Sessions without that price are left out of it.

<img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/stats-dark.png" width="400"> <img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/stats-light.png" width="400">

---

### `battery`

Home battery, built after evcc's battery view:

- **Status**: state of charge, stored energy of the total capacity and the charging or discharging power. With several batteries each one gets a row of its own
- **State of charge**: chart of the last two days from the Home Assistant recorder, paged back day by day up to 30 days. Dashed lines mark the priority and buffer SoC. Hover, tap or the arrow keys (with Shift by the hour) pick a time; below the chart its state of charge, the forecast after now, and whether grid charging or discharging was on or is planned. The title opens the more-info dialog of the SoC. `hide_soc_chart: true` leaves the chart out
- **Battery usage**: where the solar surplus goes first (priority SoC), the battery as charging buffer (buffer SoC and when solar charging starts) and the discharge lock, worded as in evcc
- **Grid charging**: price or CO₂ limit, the active time and the tariff of the next 24 hours with the slots at or below the limit highlighted. With ha-evcc's clear button (`button.<prefix>battery_grid_charge_limit`, ha-evcc 2026.10.1+, disabled by default) a switch turns grid charging on and off; without it the limit can only be moved
- **Grid discharging** (experimental in evcc): a tab of its own with ha-evcc 2026.10.1+. ha-evcc ships its entities **disabled by default**, so enable at least `switch.<prefix>battery_grid_discharge`, together with `number.<prefix>battery_grid_discharge_limit` and `binary_sensor.<prefix>battery_grid_discharge_active` for the limit and its status. The switch allows discharging into the grid and sets the feed-in limit to the current feed-in rate; switched off, evcc drops the limit. Like the grid charging tab, it shows the tariff of the next 24 hours, here the feed-in rate, with the slots at or above the limit in amber (grid charging: green)
- The settings tab picked last comes back the next time the card is opened, per browser and ha-evcc instance: whoever charges from the grid every day in winter lands right there
- Every value opens the Home Assistant detail dialog of its entity

**evcc optimizer.** When evcc's optimizer (experimental) runs, the card shows what it adds without any configuration:

- The optimizer's suggestion for each battery, as long as it differs from what the battery does anyway
- The SoC forecast as a dashed line; the chart then covers a day back and a day ahead
- Highest and lowest SoC with their time, "full" or "empty" when the battery reaches its limit
- A button that has evcc compute the forecast again, with ha-evcc's optimize button (`button.<prefix>optimize`, ha-evcc 2026.10.2+, disabled by default; administrators see the warning triangle in the battery header to enable it; see the note on the optimizer entities below). The card also presses it after changing the grid charge limit or grid discharging, so the forecast follows the new setting within seconds
- **Automatic control**: when the optimizer controls the home battery itself (evcc's automatic control at "Home battery" or "Home battery & charging points"), evcc no longer takes the discharge lock and the grid charge limit. The card then shows the discharge lock off and locked, grid charging with evcc's note and the tariff only, and no planned grid charging or discharging in the chart, as the limits no longer decide it. Grid discharging stays as it is: evcc still asks for the opt-in. The card reads the level from `select.<prefix>optimizer_automatic` (ha-evcc 2026.11.2+, disabled by default); while the optimizer runs, administrators see the warning triangle to enable it

> **Optimizer entities:** since ha-evcc 2026.12.2 the optimize button, `switch.<prefix>optimizer`, `select.<prefix>optimizer_automatic` and the optimizer's other settings only exist when ha-evcc has the evcc admin password and evcc reports an active sponsorship. Without both, ha-evcc does not create them at all, not even disabled: the card then shows no button, no automatic control and no warning triangle for them.

The suggestion comes from ha-evcc's battery SoC sensors. Forecast, highest and lowest need the ha-evcc WebSocket command `evcc_intg/optimizer` (ha-evcc 2026.10.1+); with an older ha-evcc the chart ends at "now". The card picks up a new optimizer result within 30 seconds, and a few seconds after the grid charge limit or grid discharging is changed in the card, as soon as evcc has computed it again (evcc releases after 0.316.2 do so right after the change).

<img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/battery-dark.png" width="400"> <img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/battery-light.png" width="400">

---

### `optimizer`

What evcc's optimizer (experimental in evcc) plans for the coming hours, to read along:

- **Header**: the status of the last run, when it was computed, what the grid costs over the plan (import at the grid price less export at the feed-in rate) and, with a fixed tariff, the price itself. The button next to the status has evcc compute the plan again (`button.<prefix>optimize`, ha-evcc 2026.10.2+, disabled by default; administrators see the warning triangle to enable it)
- **Automatic control**: below the header the level of evcc's automatic control (off, home battery, home battery & charging points) as a select, with what it means, as on evcc's optimizer page. It needs `select.<prefix>optimizer_automatic` (ha-evcc 2026.11.2+, disabled by default). Since ha-evcc 2026.12.2 this select, the optimize button and `switch.<prefix>optimizer` only exist when ha-evcc has the evcc admin password and evcc reports an active sponsorship; without them the header shows neither the select nor the button. With `switch.<prefix>optimizer` enabled and the optimizer switched off, the card says so and offers the switch to turn it on
- **Summary**: per home battery what it does now, until when and what follows, with the highest and lowest SoC; per vehicle its next charge window, the power and the SoC it reaches, and its target when it has a plan
- **Plan as a chart**: one chart per lane on a shared time axis, a day per page, drawn like the state of charge chart of the `battery` mode. The grid price when it changes over the plan; the power as bars like the tariff chart of the plan (consumption and the charging of vehicles and battery above zero, the battery's discharging below it), with the solar forecast and the grid (import above, export below zero) as lines; the SoC of each home battery and vehicle, dashed and hatched like the forecast in the `battery` mode, with what the battery does (solar charging, grid charging, discharging, holding) and when the vehicle charges as faint bands behind it. A click on an entry of the power legend hides that series and fits the scale to the rest. Hover, tap or the arrow keys pick a time slot, its values show below the chart
- **Plan as a list**: the moments something changes, grouped by day. An entry opens the chart at its time. The view picked last comes back, per browser and ha-evcc instance

evcc's own suggestions are not part of what ha-evcc passes on, so the card reads the battery's action off the plan: charging or discharging power, the state of charge against its limits and the grid. A battery that only pauses for one slot keeps its action in the summary and the list. The plan comes from the ha-evcc WebSocket command `evcc_intg/optimizer` (ha-evcc 2026.10.1+), the card asks for it again every minute. While the optimizer is off, the card says so.

```yaml
type: custom:evcc-card
mode: optimizer
```

<img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/optimizer-dark.png" width="400"> <img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/optimizer-light.png" width="400">

---

### `forecast`

What the coming hours bring, to read off: when the grid is cheap and how much the sun delivers, for a dynamic tariff in particular.

- **Header**: the grid price now, large, green in the cheapest third of the known prices and red in the dearest. Beside it the lowest and highest price ahead with their time, below it whether the price is cheap now and until when, or from when it turns cheap and how long until then. A tap on a time shows it in the chart
- **Chart**: the solar forecast on top and the grid price below it on one time axis, a day per page, drawn like the chart of the `optimizer` mode. The price bars start at zero; the cheapest third is green. The smart cost limit of each charge point and the grid charge limit of the home battery are drawn as lines when they are set (a tap on one in the legend opens its entity). A rest of today shorter than twelve hours shares the page with tomorrow, so the prices published for tomorrow stand on the first page; a day the tariff has no prices for yet says so. When evcc optimizes for CO₂, a lane with its emission forecast follows under the price, the cleanest third green and the limits set in g/kWh as lines. Next to the solar forecast the energy of the days on the page. Hover, tap or the arrow keys pick a time slot; below the chart its solar power, grid price, CO₂ intensity and feed-in rate, and how long until then

With a fixed price the card shows the price and the solar forecast only. The data comes from the ha-evcc WebSocket command `evcc_intg/forecast` (kinds `grid`, `feedin` and `solar`, the CO₂ forecast from `planner`, which ha-evcc passes on only while evcc optimizes for CO₂); the card renders again every minute and asks ha-evcc for the forecast every five minutes.

```yaml
type: custom:evcc-card
mode: forecast
```

<img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/forecast-dark.png" width="400"> <img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/forecast-light.png" width="400">

---

### `priority`

PV surplus priority management: reorder all loadpoints by drag-and-drop to set which one is preferred when distributing PV excess. Higher position = higher priority.

- One row per discovered loadpoint, sorted by current priority (highest at top)
- The list follows evcc until you drag a row. While Home Assistant has no value for one of the priorities, that row shows a dash and nothing can be dragged or applied
- Drag the ⋮⋮ handle to reorder; the rendered target value updates live
- By keyboard: focus the handle, the arrow keys, Home and End move the row
- Rows with a target that differs from the current entity state are highlighted in amber and show the old value as `(N)` next to the target
- **Apply** writes the new priorities via `number.set_value` for every loadpoint whose value would change. Values are assigned contiguously: top = `N-1`, bottom = `0`
- **Reset** discards unapplied changes and re-syncs the visible order to the current state
- Respects the `loadpoints` config filter; loadpoints without a `priority` entity are shown disabled

<img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/priority-dark.png" width="400"> <img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/priority-light.png" width="400">

---

### `compact`

Same content as `loadpoint`, but organized into four tabs - ideal for dashboards where vertical space is limited or several charge points are shown side by side, one card each:

| Tab | Contents |
|---|---|
| **Control** | Charge mode buttons, vehicle select and SoC bar, current charging power |
| **Settings** | Target SoC, Min SoC sliders, phase switch, current limits, battery boost, priority, smart charging limit, feed-in priority limit (each can be hidden via `hide_settings`, values can be typed directly, see [Slider settings](#slider-settings)) |
| **Plan** | Charge plan: target time, target SoC, activate/delete. Not shown with `no_plan` |
| **Session** | Energy, cost, duration and phases of the current session |

The selected tab is remembered per charge point across re-renders.

<img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/compact-dark.png" width="400"> <img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/compact-light.png" width="400">

---

### `plan`

Minimalist charge plan view:

- Vehicle selector, including evcc's **Guest vehicle** (no vehicle assigned while a car is plugged in; **No vehicle** when nothing is plugged in). The loadpoint header names the guest vehicle as well
- Target time picker
- Target SoC slider (tap the value to type it, see [Slider settings](#slider-settings))
- **Live preview** - as soon as a target SoC and time are set, a chart previews the planned charging window over the upcoming tariff/forecast, with the expected duration, charging power and the average price or CO₂ of the plan. It updates while you drag and is debounced and cached so it never floods evcc
- **Continuous charging** toggle - keeps the charge running without interruption once started
- **Preconditioning** select - pre-heats/cools the battery before reaching the target SoC (off / minutes / hours / all)
- Activate / delete plan

> **Note:** The *Continuous charging* and *Preconditioning* controls only appear when ha-evcc exposes the corresponding entities (`plan_strategy_continuous`, `plan_strategy_precondition`). The same controls also show up in the plan block of the `loadpoint` and `compact` modes.

> **Heating loadpoints:** loadpoints that evcc marks as heating (for example a heat pump) do not get an EV charge plan; the plan block is skipped for them and their target/limit is shown as a temperature instead of a state of charge.

> **Vehicles without a state of charge:** the card decides like evcc. A vehicle that reports a SoC and has a known capacity is planned with a target in percent on the vehicle. A guest vehicle, or a vehicle that reports no SoC, is planned on the charge point with an energy target in kWh (1 kWh up to the vehicle's capacity, or 100 kWh when evcc knows none); the live preview then works in kWh as well. Like evcc, the loadpoint then shows the energy charged instead of a SoC, and an energy limit (**Limit**, `limit_energy`) in place of the SoC sliders; `hide_settings: [limit_soc]` hides that limit too.

> **Two ha-evcc instances:** the card names its own instance (`config_entry_id`) in every plan call, which ha-evcc 2026.9.4 or newer honours. An older ha-evcc ignores the field and sends the plan to the instance that was set up last, so with two instances a plan can land on the other evcc; update ha-evcc in that case.

<img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/plan-dark.png" width="400"> <img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/plan-light.png" width="400">

---

### `repeatplan`

Repeating charge plans per vehicle - evcc's weekly departure schedules:

- The repeating plans of one vehicle (`vehicle`), add a card for each further one
- Active weekdays shown as badges, plus the departure time and target SoC
- On/off toggle to activate or deactivate a plan directly from the dashboard

> **Note:** Repeating plans can only be **created and edited in evcc itself** - the card only switches them on or off (an info icon in the header points this out).

<img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/repeatplan-dark.png" width="400"> <img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/repeatplan-light.png" width="400">

---

### `vehicle`

One card shows one vehicle, whether it is plugged in or parked somewhere else. A household with several cars puts one card per vehicle next to each other.

```yaml
type: custom:evcc-card
mode: vehicle
vehicle: ex30
```

`vehicle` is the name ha-evcc uses for the vehicle in its entity ids. When evcc knows only one vehicle, the option can be left out; with several the card asks and lists the names it found. In the visual editor the vehicle is picked from a list.

What the card shows:

- **Header** with the vehicle title from evcc, the charge point it is plugged into, the remaining charging time while it charges and a status badge: *Charging* or *Connected* at an evcc charge point, *Driving* or *Parked* when the vehicle's own integration says so, otherwise *Not connected*
- **Picture** of the real car, when one is configured (`vehicle_image`) or the vehicle's integration offers an image entity. The card draws no vehicle of its own. Two more pictures follow the evcc charge point: `vehicle_image_connected` while the car is plugged in there, `vehicle_image_charging` while it charges. A missing one falls back to the next (charging, plugged in, the vehicle picture, the image entity), and so does one that does not load. Plugged in elsewhere, as the car's own integration may report, the vehicle picture stays
- **Charge level, range and odometer**, with the limit evcc charges to as a marker on the bar, the limit set in the vehicle itself as a grey one and the minimum charge tinted as at the charge point. The tooltip tells how old a value is; a tap opens the entity
- **Chips** for the lock, open doors and windows, warnings and the location
- **Charge plan** while the vehicle is plugged into an evcc charge point, folded to one line with the planned time, the target and whether it charges by plan. Unfolded: target time, target in % (or in kWh for a vehicle evcc plans on the charge point), plan strategy, live preview, set and delete, the same block as in the [`plan`](#plan) mode but without its vehicle selector. A vehicle that is not plugged in shows no plan: ha-evcc reports the plan of a vehicle only through the charge point it is at
- **Repeating plans** of the vehicle, folded to one line that says how many are on; unfolded with the on/off toggle of the [`repeatplan`](#repeatplan) mode
- **Charged in total**: energy, cost and charging time of all sessions of the vehicle
- **Vehicle details**: everything else the vehicle's device reports, folded away

<img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/vehicle-dark.png" width="400"> <img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/vehicle-light.png" width="400">

#### Where the values come from

While the vehicle is plugged into an evcc charge point, charge level, range and odometer come from that charge point, as evcc polls a charging vehicle far more often. Unplugged, two sources are left: the vehicle sensors of ha-evcc (`sensor.evcc_<vehicle>_configvehicle_soc`, `_range`, `_odometer`, `_limitsoc`) and the device of the vehicle's own integration. The value that changed last wins. evcc's limit and minimum charge come from the charge point the vehicle is assigned to, plugged in or not, so a limit set there for the next charge shows at once. A vehicle at no charge point shows evcc's settings of it (`sensor.evcc_<vehicle>_limit_soc`, `_min_soc`, ha-evcc 2026.11.2+); its capacity (`_vehicle_capacity`) is in the details when the vehicle's own integration does not report one.

> **Extended vehicle data:** ha-evcc only fills its vehicle sensors when the integration has the evcc admin password and the option for extended vehicle data is switched on. Without the password the sensors are created disabled. While they are disabled, the vehicle header shows administrators the **warning triangle** described under [Disabled entities](#disabled-entities), unless a device of the vehicle's own integration supplies the values. A vehicle with neither gets a hint in place of the values.

#### The vehicle's own integration

Most cars have an integration of their own in Home Assistant. The card finds its device on its own: a device whose name or model contains the vehicle's evcc title and that reports a charge level and a distance. `vehicle_device` names the device by hand (device id), `vehicle_device: none` keeps the card without one. The visual editor offers a list of devices.

From the device the card sorts the entities into roles: charge level, range, odometer, capacity, charge limit, lock, location, picture, driving, charging, plugged in and climate. Doors and windows become the *All closed* chip, warning flags the *No warnings* chip. The remaining buttons of the device are the vehicle's **actions**.

#### Commands to the vehicle

With `vehicle_actions: true` the card sends commands to the vehicle's integration:

- The **lock chip** becomes a switch. Locking happens at once, unlocking asks first
- **Climate** starts and stops preconditioning, through a climate entity, a switch or a pair of start and stop buttons
- **Actions** lists the other buttons of the device (flash lights, honk, refresh, ...). Each one asks before it is pressed

The option is off by default, so a card on a wall tablet cannot unlock the car by a stray tap. Charging itself stays with evcc: the card sends no charge commands to the vehicle's integration.

#### Assigning entities

Where the automatic sorting picks the wrong entity, or a vehicle has no device at all, `vehicle_entities` assigns the roles by hand. Every role takes an entity id, or `none` to switch the role off. `actions` is the list of functions; it replaces the buttons of the device, and an empty list shows none. Buttons, scripts and scenes can be actions, and a switch can take the lock role.

```yaml
type: custom:evcc-card
mode: vehicle
vehicle: ex30
vehicle_actions: true
vehicle_entities:
  location: device_tracker.ex30
  odometer: none
  climate_start: button.ex30_start_climate
  climate_stop: button.ex30_stop_climate
  actions:
    - button.ex30_flash
    - script.car_find_me
```

| Role | Takes |
|---|---|
| `soc`, `target_soc` | a sensor in % (`target_soc` also a number) |
| `range`, `odometer` | a distance sensor |
| `capacity` | an energy sensor in kWh |
| `lock` | a lock or a switch |
| `location` | a device tracker or a sensor |
| `image` | an image or camera entity |
| `driving`, `charging`, `plugged` | a binary sensor or a sensor |
| `climate` | a climate entity or a switch |
| `climate_start`, `climate_stop` | a button, script or scene |

The visual editor has a block **Adjust mapping** with a searchable picker per role and a button beside each field that switches the role off. It offers the entities of the vehicle's device first, but any fitting entity in Home Assistant can be chosen. For evcc's own values (charge level, range, odometer) `none` only switches off the device's entity; the ha-evcc sensor stays the source.

---

### `debug`

Diagnostics view for bug reports. Shows everything the card has detected:

- Card, Home Assistant and browser versions
- ha-evcc integration status (entity count, detected prefix vs. configured prefix)
- All discovered charge points with their feature coverage and the list of missing entity suffixes
- Site features (found vs. missing)
- Orphan entity groups (loadpoint-like but missing `charge_power` — usually meters or devices with non-standard names)
- Entities ha-evcc ships disabled that the card can use, with an **Enable** button for administrators (see [Disabled entities](#disabled-entities))
- The current card configuration
- Loaded translation files

The **Copy report** button copies a Markdown-formatted summary to the clipboard, ready to paste into a [bug report](../../issues/new?template=bug_report.yaml). An optional **Mask names** toggle anonymises loadpoint, vehicle and title strings before copying. No live state values or sensor data are included.

> **Tip:** If your card shows *"No loadpoints found"*, click the **Open debug mode** link in the empty state — orphan groups in the meters bucket are usually the hint to why discovery missed your charge points.

---

## Entity detection

The card automatically detects all ha-evcc entities via the **Home Assistant entity registry** (`platform: evcc_intg`). The entity prefix is derived automatically - no configuration needed.

Entities follow the [ha-evcc](https://github.com/marq24/ha-evcc) naming convention:

```
sensor.evcc_<loadpoint_name>_<entity_type>
select.evcc_<loadpoint_name>_mode
number.evcc_<loadpoint_name>_limit_soc
...
```

> **Multiple EVCC instances:** every ha-evcc entry gets its own prefix from its title (`evcc` → `evcc_`, `evcc demo` → `evcc_demo_`). The visual editor then shows an **ha-evcc instance** field; the first entry is used unless another one is picked. In YAML the same choice is the `prefix` option:
>
> ```yaml
> type: custom:evcc-card
> prefix: evcc_demo_
> ```
>
> A card sees only its own instance, also when one prefix starts with another (`evcc_` next to `evcc_demo_`).

### Disabled entities

ha-evcc creates some entities **disabled** in Home Assistant, and a disabled entity has no state the card could read. Most of them only add detail (lifetime energy counters, repeating plans 5 to 10). A few are needed for a control or a value of the `loadpoint` / `compact` card:

| Entity | Without it |
|---|---|
| `button.evcc_<loadpoint>_smart_cost_limit` | no price / CO₂ limit (it could not be cleared again) |
| `number.evcc_<loadpoint>_smart_feed_in_priority_limit` | no feed-in priority limit |
| `button.evcc_<loadpoint>_smart_feed_in_priority_limit` | no feed-in priority limit (it could not be cleared again) |
| `number.evcc_<loadpoint>_limit_energy` | no limit for vehicles without SoC |
| `sensor.evcc_<loadpoint>_phase_action` | no countdown while the phases switch |
| `sensor.evcc_<loadpoint>_charge_currents_0` … `_2` | only the offered current instead of the measured current per phase |

While one of them is disabled, the charge point header shows a small **warning triangle** to administrators. It links to the list in the [`debug`](#debug) view; the visual editor shows the same list. From there an administrator can enable each entity, or all needed ones at once. Home Assistant reloads ha-evcc about 30 seconds later and the control or value appears. Nothing shows for a setting hidden with `hide_settings`, and `hide_disabled_hint: true` switches the triangle off for good.

---

## Translations

<!-- LANGUAGES_START -->
![Supported languages](https://img.shields.io/badge/languages-de%20%7C%20en%20%7C%20es%20%7C%20fr%20%7C%20hr%20%7C%20it%20%7C%20nl%20%7C%20pl%20%7C%20pt-blue)
<!-- LANGUAGES_END -->

The card ships with multiple languages and automatically uses the language configured in Home Assistant. You can override it per card in the visual editor or via the `language` config option.

Translations are stored as simple JSON files in the `dist/locales/` folder. Adding a new language takes only two steps:

1. Create a new file `dist/locales/<lang>.json` by copying an existing one (e.g. `en.json`) and translating the values
2. Add the language code to `dist/locales/index.json`

**Want to contribute a translation?** Pull requests for new languages are very welcome! Have a look at [`dist/locales/en.json`](dist/locales/en.json) as a starting point and open a PR with your new language file.

---

## FAQ

### Why does the solar share show 0 % or nothing for older charging sessions?

The solar share is taken from each charging session's recorded solar percentage. Sessions that evcc recorded before it started tracking that value are missing the underlying data, so a correct solar share cannot be calculated retroactively. Only sessions recorded after upgrading to a recent evcc/ha-evcc version will show solar share data.

---

## Scope and requests

The card shows the values ha-evcc provides and the controls evcc offers. It does not
compute figures of its own from them, and it is built to work for most installations
without extra options, not tailored to a single setup.

Requests are welcome. To keep them manageable:

- One topic per issue: what you want and why, in a few sentences.
- Questions about evcc itself, inverters or other integrations belong in their own projects.
- A request that helps only a few setups may be closed as not planned.

## Contributing

Pull requests are welcome! Please open an issue first to discuss what you'd like to change.

[CONTRIBUTING.md](CONTRIBUTING.md) has the details: project layout, how the
mixins fit together, the test groups and the checks a pull request has to pass.

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/my-feature`
3. Commit your changes: `git commit -m 'Add my feature'`
4. Push to the branch: `git push origin feature/my-feature`
5. Open a Pull Request

### Development

The card is written as plain ES modules under `src/` and bundled with Rollup into
`dist/evcc-card.js`, the file HACS installs. The bundle is committed, so every
change under `src/` needs a rebuild before the commit (CI rejects a stale bundle):

```bash
npm ci            # once per clone, installs Rollup
npm run build     # src/ -> dist/evcc-card.js
npm run watch     # rebuild on every save
python3 test/run.py   # headless tests against a mock Home Assistant, see test/README.md
```

`git config core.hooksPath .githooks` activates a pre-commit hook that rebuilds
the bundle and regenerates the README screenshots for you.

Contributions that are especially appreciated:

- **New translations** - see the [Translations](#translations) section above
- **Bug reports and fixes**
- **Feature suggestions and implementations**

---

## Videos & Blog Posts

The card was featured in YouTube videos - showing installation, configuration and usage in practice. Note: the videos are in **German**.

<table>
<tr>
<td align="center">
<a href="https://www.youtube.com/watch?v=o-EA3kuslmQ">
<img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/yt-o-EA3kuslmQ.jpg" width="360">
</a>
</td>
<td align="center">
<a href="https://www.youtube.com/watch?v=nQyiFg1RPy8">
<img src="https://raw.githubusercontent.com/mkshb/hass-evcc-card/main/images/yt-nQyiFg1RPy8.jpg" width="360">
</a>
</td>
</tr>
</table>

[![Blog](https://img.shields.io/badge/Blog-smarterkram.de-blue)](https://smarterkram.de/9659/evcc-card-fuer-home-assistant/)

A detailed blog post about the card is available on [smarterkram.de](https://smarterkram.de/9659/evcc-card-fuer-home-assistant/) (German).

---

## License

[MIT](LICENSE)

---

## Related projects

- [EVCC](https://evcc.io/) - the EV charging controller this card is built for
- [ha-evcc](https://github.com/marq24/ha-evcc) - the Home Assistant integration providing all entities
