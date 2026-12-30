# Kinwall for Home Assistant

Brings [Kinwall](https://github.com/JohnDuprey/kinwall), the self-hosted family organizer for your
wall and every phone, into [Home Assistant](https://www.home-assistant.io). This repository has two
parts; use either or both:

- **The Kinwall integration** connects Home Assistant to a Kinwall you already run. Each family
  member gets a calendar, a chore to-do list and points sensors; every Kinwall list becomes a to-do
  list; and you get Free time sensors for kids and Night screen switches for the wall screens.
  Changes show up in Home Assistant right away.
- **The Kinwall app** (an *add-on* in older Home Assistant versions) runs Kinwall itself inside
  Home Assistant.

## Install the integration

You need Home Assistant 2025.1 or newer, a running Kinwall (the app below works) and a parent's
device signed in to it.

1. In Home Assistant, go to **Settings → Marketplace → Add from link** (top right), enter
   `JohnDuprey/kinwall-homeassistant` and select **Add**. Choose **Integration** if it asks for
   the type. Adding a repository by link needs your GitHub account connected to the Marketplace.
   Before Home Assistant 2026.11, use [HACS](https://hacs.xyz) instead: **HACS → ⋮ → Custom
   repositories**, add `https://github.com/JohnDuprey/kinwall-homeassistant` with the type
   **Integration**.
2. Install **Kinwall**, then restart Home Assistant.
3. In Kinwall, on a parent's device, make an admin API key: **Settings → Access → Advanced:
   connected apps, API keys and webhooks → API Keys → New admin key**, then **Copy key**. Kinwall
   shows it only once.
4. In Home Assistant, go to **Settings → Devices & services → Add integration**, choose
   **Kinwall**, and enter your Kinwall address and the key.

## Install the app

1. In Home Assistant, go to **Settings → Apps**, open the app store, then **⋮ → Repositories**, and
   add `https://github.com/JohnDuprey/kinwall-homeassistant`. In older versions this is
   **Settings → Add-ons → Add-on Store**.
2. Install **Kinwall** from the store and start it.
3. Turn on **Show in sidebar**: Kinwall appears there as **Family**.

The app comes from the app store, not the Marketplace. See the
[app's documentation](https://github.com/JohnDuprey/kinwall-homeassistant/blob/main/kinwall/DOCS.md)
for its options, the setup code and a tablet kiosk.

## Quick start

Once the integration is set up:

- Open **Settings → Devices & services → Kinwall** to see a device for each family member and one
  for the **Family**.
- Add the to-do lists to a dashboard: tick off a chore in Home Assistant and it's done in Kinwall.
  Voice assistants work with your Kinwall lists too ("add milk to the groceries list").
- Import a [blueprint](#blueprints), or start from the
  [example automations](https://github.com/JohnDuprey/kinwall-homeassistant/blob/main/docs/automations.md).

## Documentation

- [The integration](https://github.com/JohnDuprey/kinwall-homeassistant/blob/main/docs/integration.md):
  options, every entity, Free time, the Night screen and events.
- [Actions](https://github.com/JohnDuprey/kinwall-homeassistant/blob/main/docs/actions.md):
  `kinwall.import_recipe`, `kinwall.plan_meal`, `kinwall.sync_events`, `kinwall.add_list_items`
  and `kinwall.night_screen`.
- [Blueprints](https://github.com/JohnDuprey/kinwall-homeassistant/blob/main/docs/blueprints.md):
  setup and inputs for each one.
- [Example automations](https://github.com/JohnDuprey/kinwall-homeassistant/blob/main/docs/automations.md).
- [The app](https://github.com/JohnDuprey/kinwall-homeassistant/blob/main/kinwall/DOCS.md):
  options, tablet kiosk and security.
- [Kinwall's own Home Assistant page](https://github.com/JohnDuprey/kinwall/blob/main/docs/integrations/home-assistant.md),
  for wiring Kinwall to Home Assistant yourself.

## Blueprints

Ready-made automations. **Import** opens your Home Assistant and adds the blueprint; the
[blueprint docs](https://github.com/JohnDuprey/kinwall-homeassistant/blob/main/docs/blueprints.md)
say what each one needs and what its inputs do.

| Blueprint | What it does | |
|---|---|---|
| **Kinwall Free time unlocks a Nintendo Switch** | Gives a Switch its play time once a kid has Free time, and can move its bedtime to when Free time ends. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Ffree_time_switch.yaml) |
| **Kinwall reward moves a Nintendo Switch bedtime** | Moves a Switch's bedtime later for the day when a kid gets a chosen reward. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Freward_switch_bedtime.yaml) |
| **Kinwall Free time gates YouTube** | Turns off YouTube on media players unless every chosen kid has Free time. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Ffree_time_youtube.yaml) |
| **Kinwall Free time keeps a display on DashCast** | Sends a Cast display back to its dashboard unless every chosen kid has Free time. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Ffree_time_dashcast.yaml) |
| **Kinwall Night screen while nobody's home** | Dims the wall screens when everyone's out, and wakes them when someone gets home. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Fnight_screen_away.yaml) |
| **Kinwall weekly meal kit import (HelloFresh)** | Puts each week's HelloFresh meals on Kinwall's meal plan as recipes and dinners. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Fmeal_kit_import.yaml) |
| **Kinwall meal kit deliveries (HelloFresh)** | Keeps HelloFresh deliveries and pick-your-meals deadlines on a Kinwall calendar. | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Fmeal_kit_deliveries.yaml) |

## Which Kinwall version you need

Some features need a newer Kinwall server. With an older one they don't appear, or the action
says why it can't run.

| Feature | Kinwall server |
|---|---|
| `kinwall.sync_events`, recipe step titles and timers | Newer than 1.0.2 |
| Refreshing only what changed | 1.1.0 or newer |
| Night screen switches and `kinwall.night_screen` | Newer than 1.1.0 |
| Free time sensors | Newer than 1.2.0 |
| `kinwall.add_list_items` | 1.4.0 or newer |
| Meal kit tracking (`kit_received`) | 1.5.0 or newer |
| Bonus Free time, `kit_servings`, pets as family members | Newer than 1.5.0 |
| Optional chores on days with no school (left out of the counts) | Newer than 1.5.0 |

## Development

See [Development](https://github.com/JohnDuprey/kinwall-homeassistant/blob/main/docs/development.md)
for running the tests, how releases work, and the workflow that tracks Kinwall releases.

## License

AGPL-3.0-or-later, the same as Kinwall. See [LICENSE](https://github.com/JohnDuprey/kinwall-homeassistant/blob/main/LICENSE).
