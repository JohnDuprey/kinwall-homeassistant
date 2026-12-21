# Kinwall for Home Assistant

[Home Assistant](https://www.home-assistant.io) integration and add-on for [Kinwall](https://github.com/JohnDuprey/kinwall), a
self-hosted, open-source family life organizer, on your wall and every phone. The main Kinwall server lives in a
separate repo; this repo has:

- **`custom_components/kinwall`** — an integration you install from Home Assistant's Marketplace
  (or [HACS](https://hacs.xyz) before Home Assistant 2026.11): calendars, to-do lists, and
  sensors for each family member, and Night screen switches for the wall screens, kept live via a
  push webhook.
- **`kinwall/`** — a Home Assistant add-on that runs the Kinwall server itself.

## Install the integration

1. Settings → Marketplace → **Add from link** (top right), enter
   `JohnDuprey/kinwall-homeassistant` and select **Add** (choose **Integration** if it asks for
   the type). The Marketplace needs your GitHub account connected to add a repository by link.
   Before Home Assistant 2026.11: HACS → ⋮ → Custom repositories → add
   `https://github.com/JohnDuprey/kinwall-homeassistant`, category "Integration".
2. Install "Kinwall", restart Home Assistant.
3. Settings → Devices & Services → Add Integration → "Kinwall".
4. Enter your Kinwall URL and an **admin**-scope API key (Settings → API keys in Kinwall). Admin
   scope is required once, to register the push webhook; day-to-day polling and writes only need the
   key you provided.

## Install the add-on

Settings → Apps → the store → ⋮ → Repositories → add
`https://github.com/JohnDuprey/kinwall-homeassistant`, then install "Kinwall" from the store.
Older Home Assistant versions call apps *add-ons* (Settings → Add-ons → Add-on Store). This is a
Home Assistant app, installed from the app store rather than the Marketplace; the Marketplace
is for the Kinwall integration above. Turn on **Show in sidebar**: Kinwall shows up as **Family**. See
[`kinwall/DOCS.md`](kinwall/DOCS.md) for configuration and iPad kiosk setup.

## Configuration

- **URL / API key**: set during setup; the API key can be replaced later via the reauth flow if it's
  revoked or rotated.
- **Points for chores created from Home Assistant** (integration Options, default 5): every chore added from an HA to-do list or an automation (`todo.add_item`) gets this many points.
- **Poll interval** (integration Options, default 60s since 1.9.1; a setup that saved 30s in Options keeps it): how often the integration checks
  `GET /api/rev`. Real-time updates don't depend on this — the integration also registers a Kinwall
  webhook and refreshes immediately when the server pushes a change. Every push is signed with a
  secret only Home Assistant and your Kinwall know; one that isn't signed, or doesn't match, is
  refused. Since 1.6.0 an older setup gets a secret (and a new Kinwall webhook) on its own when it
  next loads. Reloading the integration keeps its Kinwall webhook (before 1.9.1 a reload
  deleted it and updates fell back to polling); deleting the integration removes it. Diagnostics leave out the API key, the webhook secret, its ID and its URL.
- **What a refresh reads** (1.8.0): only what changed. A list change refetches the list overview and
  the items of the lists that changed (without the shopping suggestions); a chore change refetches
  chores and points; anything else refetches the calendar too, but not unchanged lists. A burst of
  pushes is one refresh (or two), and a new day refreshes everything once. This needs a Kinwall
  server from 2026-09-30 or later; with an older server the integration
  refreshes everything on each change, as before.

## Entities

One device per family member, plus a "Family" device for shared/aggregate entities, and one per
paired wall screen.

| Entity | Device | Description |
|---|---|---|
| `calendar.<member>` | Member | That member's events (any calendar where `memberIds` includes them). Supports creating/editing/deleting events on their first writable calendar. Kinwall changes a repeating event only as a whole series: open its first date and choose all future events, or change it in Kinwall. Editing or deleting just one date is refused rather than changing every date. |
| `calendar.family` | Family | Read-only, all members' events merged. |
| `todo.<member>` | Member | That day's chores assigned to them ("today" is the household's date, in the timezone set in Kinwall). Checking an item off calls Kinwall's complete endpoint; unchecking undoes it. Adding an item creates a one-off chore due today. Chores can't be deleted from Home Assistant, so "Clear completed items" can't remove them; delete a chore in Kinwall. |
| `todo.anyone` | Family | Unassigned chores due today. |
| `todo.<list>` | Family | One entity per Kinwall list (shopping/to-do/reusable) — see [Lists](#lists) below. |
| `sensor.<member>_points_today` | Member | Chore points earned today. |
| `sensor.<member>_points_this_week` | Member | Chore points earned this (household-timezone) week. |
| `sensor.<member>_chores_remaining_today` | Member | Count of today's chores not yet completed. |
| `binary_sensor.<member>_<chore>` | Member (or Family for unassigned) | One per chore: **on** once it's completed today, off while open or not due today. Attributes: `due_today`, `points`, `completed_at`, and `checklist` / `checklist_done` / `checklist_total` when the chore has a checklist. The thing to gate automations on ("is the after-school checklist done?"). New chores appear after reloading the integration. |
| `binary_sensor.<member>_free_time` | Member (children) | **On** only when Kinwall's routine mode says that child has Free time right now (earned, or bonus time). See [Free time](#free-time). |
| `switch.family_night_screen` | Family | The [Night screen](#night-screen) on every wall screen. |
| `switch.<display>_night_screen` | Wall screen | The Night screen on one paired display. |

### Kinwall's feature switches

The integration follows the features a family turns off in Kinwall (**Settings → General → Features**):

* **Chores & points** off: no points, chores-remaining or chore sensors and no chore to-do lists (`todo.<member>`, `todo.family`).
* **Lists** off: no list to-do entities.
* **Meals** off: `kinwall.import_recipe` and `kinwall.plan_meal` fail with "Meals are turned off in Kinwall".

Turning Chores & points or Lists off or on reloads the integration once, which removes or brings back those
entities (removed ones don't linger as unavailable). Until the reload, they're unavailable and
refuse changes with "Chores are turned off in Kinwall" (or Lists). Calendars and Night screen
switches don't depend on a switch. A Kinwall server without feature switches counts every feature
as on.

### Lists

Every non-archived Kinwall list (shopping, to-do, or reusable) shows up as its own `todo.*` entity,
added or removed automatically as lists are created, deleted, or archived. This is what lets voice
assistants and the Lovelace to-do card work directly against Kinwall lists — e.g. *"Hey Google, add
milk to the groceries list."*

Field mapping (`ListItem` → `TodoItem`):

| Kinwall `ListItem` | `TodoItem` |
|---|---|
| `id` | `uid` |
| `title` | `summary` |
| `done` | `status` (`COMPLETED` / `NEEDS_ACTION`) |
| `dueDate` | `due` |
| `notes`, plus `store`/`category`/`quantity` on shopping lists as a generated "Store · Category · qty" line | `description` |

Creating an item only sends the title (and due date/notes if you gave them), so the server's
"remember the store/category I last used for this title" behavior kicks in. Editing the description
only ever writes back your own notes — the generated store/category line is stripped out, never
overwritten.

### Events

The integration fires `kinwall_<type>` on the Home Assistant event bus for every signed Kinwall webhook it
receives (e.g. `kinwall_chore_completed`, `kinwall_events_changed`, and since 1.6.0
`kinwall_reward_redeemed`, `kinwall_reward_approved` and `kinwall_reward_given`), with the webhook's `data` payload
as the event data — use these in automations for anything the built-in entities don't cover directly.

### Free time

Needs a Kinwall server newer than 1.2.0 and a full-access Kinwall key. Each child gets a
**Free time** binary sensor that is on only when routine mode is on for them and their required
chores are done and approved (one still waiting for a grown-up's OK doesn't count). Its `reason`
attribute says why it's off: `routine` (chores left), `scheduled` (before the routine starts),
`bedtime` (after free time ends) or `off` (routine mode is off for them). Other attributes:
`remaining` (chores left), `effectiveStart`, `effectiveCutoff`, `checkedAt` and `validUntil`.

With a Kinwall server newer than 1.5.0, the sensor is also on while the child has **bonus Free
time**: extra time a grown-up gave, or a Free time reward they bought and started. Then `reason`
is `bonus` when chores aren't done or free time has ended, and `validUntil` is when the bonus
ends. Attributes: `bonusActive` (inside a bonus window now), `bonusUntil` (when the current Free
time ends, bonus included, or null), `bonusMinutesToday` and `savedMinutes` (Free time reward
minutes bought but not started). Older servers report no bonus: `bonusActive` is false.

The integration asks Kinwall again whenever anything in the family changes, when the next start
or end time passes, and at least every 15 minutes. If it can't get an answer the sensor becomes
unavailable rather than keeping an old "on". Older servers and keys without access simply don't
get the sensor, and turning Chores off in Kinwall removes it.

### Night screen

Needs a Kinwall server newer than 1.1.0 (with an older one, or a display key, the switches just
don't appear). The Night screen switches start the Night screen on Kinwall's wall screens and end
it again, the same as the moon button on the wall: each wall uses its own Night screen settings and
stays awake. **Family → Night screen** covers every wall screen, including devices with **Use as a
wall screen** on; each paired display also gets its own device with a Night screen switch. Turning
the Family switch on or off resets the per-screen ones.

* Walls start it within 30 seconds and wake within about 10 seconds of the switch going off.
* A tap on a wall still wakes it (the quiet-hours PIN only during quiet hours). It stays awake until
  the switch changes again or quiet hours start.
* "On" runs out on its own after 12 hours, and the switch goes off then too. Use
  `kinwall.night_screen` with `hours` for longer.
* Wall screens paired after setup appear after reloading the integration.

See the [Night screen while nobody's home](#kinwall-night-screen-while-nobodys-home) blueprint for
the usual automation.

### Actions

All five need the integration's API key to be an **admin** key (a display key gets a clear error). With more than one Kinwall set up, pick one with `config_entry`. Each returns Kinwall's answer (`response_variable`).

| Action | What it does |
|---|---|
| `kinwall.import_recipe` | Adds a recipe to Kinwall's recipe library from another app, such as a meal kit, or updates it when the same `source` + `external_id` was imported before. Fields: `source` (default `hellofresh`), `external_id`, `name`, `description`, `source_url` (recipe card), `image_url`, `servings` (what the amounts are for), `kit_received` + `kit_quantity` + `kit_provider` + `kit_servings` (a meal kit delivery, below), `ingredients` (lines like `"1.5 tablespoon Sour Cream"`, or `{text, pantry, category}` where `pantry: false` means it ships in the kit and stays off grocery lists), `steps` (text, or `{text, bullets, image_url, title, timers}` with the step's short instructions, photo, a short heading (`caption` works too) and timers as `[{name, minutes}]`; a text of several lines becomes bullets; titles and timers need a Kinwall server newer than 1.0.2), and optionally `plan_date` + `plan_slot` (default `dinner`) + `plan_servings` to plan it, and `plan_calendar_id` (a Kinwall calendar ID; empty = none) to also put the planned meal on that calendar at the family's usual time for that meal, unless it already has an event. Returns `{recipeId, created, planned, mealId?, reason?, calendarEventId?, calendarError?}`: `planned: false` with a `reason` when that slot already has a meal; `calendarError` says why the meal got no event. |
| `kinwall.sync_events` | Keeps a set of events on a Kinwall calendar made in Kinwall (not a synced one): `calendar_id`, `source` (default `home_assistant`; names the set, e.g. `ha:hellofresh`), `events` (every event the source has now: `{external_id, title, start, end, all_day, notes, location, busy}`; `busy: false` shows it as free in Kinwall, on the calendar but never "Now" and with no leave-by (1.7.0; an older Kinwall server shows it as busy); all-day events take dates with the end the day after the last day, timed ones date-times, in Home Assistant's time zone without an offset), and optionally `from` + `to` (dates). New events are added, changed ones updated, and ones of that source missing from the list removed; with `from`/`to`, only those starting in that window are removed, so past ones stay. Events made in Kinwall and events of other sources are never touched, and sending the same list again changes nothing. Returns `{created, updated, deleted}`. Needs a Kinwall server newer than 1.0.2. |
| `kinwall.add_list_items` | Adds items to a Kinwall list: `list` (the list's to-do entity, or its Kinwall list ID) and `items`, each `{title, external_id, quantity, notes, category, due_date}` with only `title` required. On a pantry list, `category` is where it's kept (Fridge, Freezer, Pantry) and `due_date` its use-by date. An item with an `external_id` (your own ID for it) is added to that list only once: sending it again, even after it's checked off, changes nothing. Returns `{items}`, the added items. Needs Kinwall 1.4.0 or newer. |
| `kinwall.night_screen` | Starts (`on: true`) or ends (`on: false`) the Night screen. `displays`: wall screens by their Night screen switch (or a paired display's name or Kinwall ID); leave it empty for every wall screen. `hours`: when "on" runs out on its own (default 12). Returns `{all, displays}`, the state of every wall screen. Needs a Kinwall server newer than 1.1.0. |
| `kinwall.plan_meal` | Plans a meal: `date`, `slot` (default `dinner`), and a `recipe_id` (such as `recipeId` from `import_recipe`) or a `title` for a free-form meal, plus optional `servings` and `notes`. Returns the meal. |

To track a meal kit from any provider, set `kit_received` on `kinwall.import_recipe` to its delivery date
(`YYYY-MM-DD`), with optional `kit_quantity` (a whole number from 1 to 20, default 1),
`kit_provider` (up to 50 characters, defaults to `source`) and `kit_servings` (how many servings
each kit holds, a whole number from 1 to 100, so a 4-serving dinner uses both 2-serving kits).
These need **Kinwall 1.5.0** or newer; `kit_servings` needs a Kinwall server with kit servings, as
older servers reject the whole import when it's set. Leave it unset (or `none`) for those.
Kinwall lists kits on hand for a week after delivery and puts them first in Use it up and Plan the
week; cooking the meal uses the kit. Importing the same recipe, provider and delivery date again
updates the quantity without adding a duplicate. Without `kit_received`, no kit fields are sent,
so existing recipe imports keep working with older servers; quantity and provider alone are ignored.

## Example automations

**Announce when all of a kid's chores are done**

```yaml
automation:
  - alias: "Announce when Avery's chores are done"
    trigger:
      - platform: state
        entity_id: sensor.avery_chores_remaining_today
        to: "0"
    condition:
      - condition: numeric_state
        entity_id: sensor.avery_points_today
        above: 0
    action:
      - service: tts.speak
        target:
          entity_id: tts.living_room
        data:
          message: "Avery finished all their chores today!"
```

**Flash the lights 10 minutes before an event**

```yaml
automation:
  - alias: "Flash lights before calendar events"
    trigger:
      - platform: calendar
        event: start
        entity_id: calendar.family
        offset: "-00:10:00"
    action:
      - service: light.turn_on
        target:
          entity_id: light.kitchen
        data:
          flash: short
```

**Add a chore when the dishwasher finishes**

```yaml
automation:
  - alias: "Unload dishwasher chore"
    trigger:
      - platform: state
        entity_id: sensor.dishwasher
        to: "Run finished"
    action:
      - service: todo.add_item
        target:
          entity_id: todo.anyone
        data:
          item: "Unload the dishwasher"
```

**Sensor-based reward**

```yaml
automation:
  - alias: "Unlock the tablet after 20 points"
    trigger:
      - platform: numeric_state
        entity_id: sensor.avery_points_today
        above: 19
    action:
      - service: switch.turn_on
        target:
          entity_id: switch.avery_tablet_time
```

## Development

### Versions and releases

This repo ships two things with independent versions:

- **The integration**: `version` in `custom_components/kinwall/manifest.json`. When a push to
  `main` changes it, the **Validate** workflow publishes a `v<version>` GitHub release, and the
  Marketplace (or HACS) installs those releases. Commits that don't bump the version, app updates
  included, don't reach integration users.
- **The app**: `version` in `kinwall/config.yaml`. It is the Kinwall server version it runs and
  the `ghcr.io/johnduprey/kinwall` image tag it pulls. The app store reads it from `main`, so
  merging a bump makes the update available.

### Tracking Kinwall server releases

The **Track Kinwall releases** workflow checks the latest published stable
[Kinwall release](https://github.com/JohnDuprey/kinwall/releases) hourly. You can also run it under
**Actions → Track Kinwall releases → Run workflow**. It waits until the matching Docker image has
both `linux/amd64` and `linux/arm64` builds, then opens a `chore(app): run Kinwall x.y.z` PR from
`app/kinwall-x.y.z` updating the app's `kinwall/config.yaml` and prepending the upstream release
notes to `kinwall/CHANGELOG.md`. The integration's version is not changed.

Each version gets one PR. Repeated checks leave existing PRs and review edits alone; closing an
update PR skips that version. Newer releases can get their own PR, and the changelog links to all
changes since the installed add-on version. Review and merge the update to make it available in
Home Assistant; nothing merges automatically. If the image is still building, the next check retries.

The workflow uses the repository's `GITHUB_TOKEN`. Enable **Settings → Actions → General →
Workflow permissions → Allow GitHub Actions to create and approve pull requests**. It only creates
PRs; it does not approve them. GitHub may require you to approve validation workflow runs on a
bot-created PR. The workflow creates bot commits on release branches for review.

Test the updater without installing Home Assistant:

```bash
python3 -m unittest discover -s scripts -p 'test_*.py'
```

### Integration tests

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/python -m pytest tests/
```

## License

AGPL-3.0-or-later — see [LICENSE](LICENSE). Same license as Kinwall itself.

## Blueprints

### Kinwall reward moves a Nintendo Switch bedtime

When someone gets a chosen Kinwall reward (say "Nintendo Switch"), move a Switch's bedtime later for the rest of the day (6:30 PM by default), then put it back at midnight. It only ever moves the bedtime later. Pick the child's **Free time** sensor and bedtime goes back to the time Free time ends that day in their Kinwall routine (it can differ by weekday); without it, or if Kinwall hasn't checked the new day within an hour, it goes back to the fixed **Usual bedtime** (6:00 PM by default).

[![Import the blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Freward_switch_bedtime.yaml)

1. Set up Home Assistant's [Nintendo Switch parental controls](https://www.home-assistant.io/integrations/nintendo_parental_controls/) integration and find the Switch's **Bedtime alarm** entity.
2. Create a **Toggle** helper, for example "Switch bedtime moved".
3. Set up the Kinwall integration (1.6.0 or later).
4. Import the blueprint and create an automation from it. Pick the reward name, the bedtime entity and the toggle.

The blueprint follows the integration's signed reward events, so only your Kinwall can move the bedtime. By default the bedtime moves when a parent taps **Mark given** on the reward. Set **Move the bedtime** to "When it's approved" to move it as soon as the reward is approved instead (a reward redeemed on a parent's device, or one with no OK needed, is approved right away).

**Upgrading from the webhook version** (before integration 1.6.0): re-import the blueprint (**Settings → Automations & scenes → Blueprints**, then **Re-import blueprint** on it), update the Kinwall integration, and delete the Kinwall webhook you made for it under **Settings → Access → Webhooks**. The old version listened to an unsigned webhook that anyone with its URL could call.

### Weekly meal kit import (HelloFresh)

Once a week (Sunday 10:00 by default), put your HelloFresh box on Kinwall's meal planner. Each meal you picked for the next delivery becomes a Kinwall recipe, with its ingredients scaled to your servings, its steps and a link to the recipe card, and is planned as a dinner: one a night from delivery day on, skipping nights that already have a dinner. Ingredients that ship in the box stay off your Kinwall grocery list; the pantry items you supply yourself (oil, salt, butter) go on it.

Each imported recipe also sends the delivery date, the number of kits in the box (including
doubled meals) and the servings in each kit, so Kinwall can track the kits on hand alongside the
planned dinners. Each kit holds your HelloFresh plan's number of people (or the **Servings** input);
when neither is known, no kit servings are sent. This blueprint needs **Kinwall 1.5.0** or newer for
kit tracking, and a Kinwall server with kit servings once it knows your servings; update the server
before re-importing the blueprint.

[![Import the blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Fmeal_kit_import.yaml)

1. Set up the [HelloFresh integration](https://github.com/kedube/ha-hellofresh) for Home Assistant by Katherine Dubé (a HACS custom repository), and this integration with an **admin** API key.
2. Import the blueprint and create an automation from it. The defaults import the **next delivery** with meals picked, at your plan's number of people, as dinners from delivery day; you can change the day and time, the servings, the first night (days after delivery), the meal (dinner, lunch…) and whether to skip weekends.
   **Add dinners to calendar** (empty by default: off) takes a Kinwall calendar ID. Each planned meal then also goes on that calendar, at your usual time for that meal (Kinwall Settings → Family → Meals) and as long as the recipe takes. Find the ID in Kinwall under **Settings → Calendars**: tap the calendar and it's at the bottom. A synced Google or Outlook calendar works too; the event shows up there as well. The event follows the meal if you move or change it in Kinwall. Needs the Kinwall server version that has meal calendar events.
3. To import now (for example after changing your picks), open the automation and choose **Run**.

Running it again updates the same recipes and finds the meals it already planned, even ones you moved to another night that week, so nothing is added twice. A meal that finds no free night in the seven it tries is imported to the recipe library without being planned. A meal you doubled is scaled for twice your servings. Needs Home Assistant 2025.4 or later.

Each HelloFresh step becomes a numbered step in Kinwall, with its short instructions as bullets you can tick off while cooking. Step photos, captions (as the step's title) and timers go along with the HelloFresh integration 3.03 or newer; in Kinwall's cooking mode a step's timers are its timer buttons, named ("Rice · 15 min"). Needs the Kinwall server version with recipe steps; an older server rejects the import, and step titles and timers need a Kinwall server newer than 1.0.2.

### Meal kit deliveries (HelloFresh)

Keeps your HelloFresh deliveries on a Kinwall calendar, checked every three hours and when Home Assistant starts. Each box that isn't skipped gets a **📦 HelloFresh delivery** event on its delivery day (the holiday-shifted day when HelloFresh moves it), all day by default so it does not fill the wall screen with a long timed block. When HelloFresh gives a readable window ("Wednesdays: 8AM - 8PM"), the first line of its notes says "Delivery 8 AM – 8 PM", followed by the meals you picked, for example "2 of 3 meals picked", and the extras in the box (HelloFresh Market add-ons) under "Extras:", one line each like "2× Garlic Chicken Gyoza", whether or not you set a pantry list for them. A box that still needs meals picked also gets a **Pick HelloFresh meals** reminder at the selection deadline, in Home Assistant's time zone: a half-hour event ending at the deadline, or, when the deadline is before 6 AM, an all-day reminder the day before (notes say "by 2:59 AM Saturday").

[![Import the blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Fmeal_kit_deliveries.yaml)

1. Set up the [HelloFresh integration](https://github.com/kedube/ha-hellofresh) for Home Assistant by Katherine Dubé (a HACS custom repository), and this integration (1.7.0 or later) with an **admin** API key.
2. Make or pick a calendar in Kinwall for the deliveries (**Settings → Calendars**; it must be one made in Kinwall, not a synced Google or Outlook calendar) and copy its ID from the bottom of the calendar's settings.
3. Import the blueprint and create an automation from it with that **Kinwall calendar ID**. **Show the delivery window as a timed event** (default off) uses a readable window as the event’s start and end instead; without one, deliveries stay all day. The window stays first in the notes either way. **Weeks ahead** (default 6) is how far ahead deliveries show; **Remind me to pick meals** (default on) adds the deadline reminders. **Show deliveries as free** (default on) puts deliveries on the calendar as free, like "Show as: Free" in Google or Outlook: they show striped and marked "Free", but a 12-hour delivery window isn't "Now" in Kinwall all day and gets no leave-by. The pick-meals reminders stay busy.

**Pantry list for extras** (empty by default, so off) adds the box's extras, the HelloFresh Market add-ons you picked (gyoza, bagels, salmon fillets, desserts), to a Kinwall pantry list on delivery day (the holiday-shifted day when there is one) or the day after. Each gets how many came as its quantity, notes with its size when HelloFresh gives one and "HelloFresh extra, Dec 16 box", and a use-by date **Extras use-by** days after delivery (default 7). Where it's kept is left empty: HelloFresh doesn't say whether an extra is refrigerated or frozen. Each extra is added once per box, even across restarts and after it's used up; an extra whose name is already on the list and not used up (one you added by hand, or the same extra from an earlier box) is left alone. Removing an extra from the list on delivery day or the day after (for example with **Clear used up**) brings it back on the next run. Needs this integration 1.14.0 or later and Kinwall 1.4.0 or later.

To update an existing automation, re-import the blueprint and reload automations. Its deliveries become all day on the next run unless you turn on **Show the delivery window as a timed event**.

Each run replaces what it put on the calendar from today through the weeks ahead, so a skipped or canceled delivery disappears and a changed window or pick updates its event. Past deliveries stay, and events you add yourself on that calendar are never changed. If HelloFresh returns no weeks (for example while it's signed out), the run stops without changing anything. Needs a Kinwall server newer than 1.0.2 and Home Assistant 2025.4 or later.

### Kinwall Night screen while nobody's home

Start the Night screen on the wall screens once nobody's home, and wake them as soon as someone
arrives. While you're out, the walls show a dim clock (or their Night screen slideshow) instead of
the calendar.

[![Import the blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Fnight_screen_away.yaml)

1. Set up this integration with an **admin** API key, against a Kinwall server newer than 1.1.0.
2. Import the blueprint and create an automation from it. **Who has to be away** is `zone.home` by
   default (0 people home), or pick a person or a group of people (a person in another zone counts
   as away). **Wall screens** is empty for every wall screen, or pick their Night screen switches.
   **Wait before starting** (default 5 minutes) keeps a quick trip outside from dimming the walls,
   and **Runs out after** (default 12 hours) ends it on its own if nobody comes home.

A tap on a wall still wakes it while you're out.

### Free time unlocks a Nintendo Switch

Give a Switch its play time only once Kinwall says the child has earned Free time (or has bonus
Free time, with a Kinwall server newer than 1.5.0), and take it back if a required chore is
unchecked during the routine.

[![Import the blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Ffree_time_switch.yaml)

1. Set up Home Assistant's [Nintendo Switch parental controls](https://www.home-assistant.io/integrations/nintendo_parental_controls/) integration and find the Switch's **Max screentime today** and **Suspend software** entities.
2. Set up the Kinwall integration (1.10.0 or later) with a full-access key, and turn on Free time for the child in Kinwall (a Kinwall server newer than 1.2.0). The child's **Free time** sensor appears (see [Free time](#free-time)).
3. Import the blueprint and create one automation per child and console. Pick the child's Free time sensor, the two Switch entities and the daily allowance in minutes (default 60, or `-1` for no limit until the Switch's own bedtime).

The allowance is a daily total: time already played today counts toward it. When Free time is
ready the automation turns on Suspend software and grants the allowance; while required chores
are unfinished or waiting for a grown-up's OK it sets the allowance back to zero. It does nothing
before the routine starts, after free time ends, when routine mode is off, or while an entity is
unavailable, and it checks again when Home Assistant starts. Keep your school-time reset and
Nintendo bedtime as they are (start the routine after the school reset), and turn off older
checklist-based automations so they can't skip the chores. Changes reach the Switch through
Nintendo's servers, so an offline console catches up later.

**Bedtime from Kinwall, and Free time past bedtime (optional).** Create a **Text** helper for
each automation (for example "Maya's Switch saved bedtime"), then set **Switch bedtime** to the
Switch's **Bedtime alarm** entity and **Saved bedtime helper** to that helper. Bedtime then
follows the time Free time ends in the child's Kinwall routine (`effectiveCutoff`, which can
differ by weekday): once a day, when the integration first checks the new day (within a poll
after midnight), and again whenever that time changes in Kinwall. Until that first check the
sensor still shows yesterday's routine, so nothing changes. A bedtime a grown-up changes on the
Switch stays for the rest of the day; the helper notes the day bedtime last followed Kinwall
(`2026-12-15 18:30:00`). Nothing follows while routine mode is off.

Without them, bonus Free time that starts after the Switch's bedtime (say, saved minutes spent
at 6:32 PM with bedtime at 6:30 PM) leaves the Switch locked. With them, when Free time turns on
and would run past bedtime, bedtime moves to when Free time ends (`bonusUntil`, or `validUntil`), rounded up to the
next 5 minutes and at the latest 11:55 PM; more bonus time moves it again. When Free time ends,
bedtime goes back to what it was. The helper keeps the usual bedtime until the Switch reports it
back, so a call to Nintendo that fails is retried on the next update. If a grown-up changes bedtime by hand in between, the automation
leaves it alone until Free time ends. Leave both empty and bedtime is never changed. A new, empty
helper is fine: the automation saves bedtime there before moving it, and only moves it once it's
saved. After a Home Assistant restart, bedtime goes back as soon as the Switch reports it again. If
the helper is unavailable, bedtime isn't changed. Re-import the blueprint to get these inputs and
fixes; existing automations keep working without them.

### YouTube only when everyone has Free time

Turn off media players running YouTube unless every chosen child has Free time.

[![Import the blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Ffree_time_youtube.yaml)

Pick the children's Free time sensors and the media players (they need to report `app_name`).
If any child loses Free time, or their sensor is unavailable, players showing YouTube are turned
off; other apps are left alone. It checks again when a child's Free time changes, when a player
updates and when Home Assistant starts, and can run extra actions (for example turning off a TV
through its remote). It reacts after YouTube opens rather than stopping it from opening, and
can't reach an offline player.

### DashCast until everyone has Free time

Send a Cast display back to its dashboard whenever another app runs while any chosen child
doesn't have Free time.

[![Import the blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Ffree_time_dashcast.yaml)

Pick the children's Free time sensors, the display and the actions that load your dashboard
(DashCast, or a script you already have). Other apps are allowed only when every chosen child
has Free time. It checks when the display or a child's Free time changes, when Home Assistant
starts and every 30 seconds, and leaves DashCast itself running; offline displays are skipped.
It only sees apps the display reports, so an app may show for a moment before the dashboard comes
back, and it can't lock the display's launcher, voice assistant or settings.

## Pet family members

With a Kinwall server that supports pet members, pet calendars remain available. Points sensors, human chore lists and Free time decisions exclude pets. Existing human-assigned pet-care chore sensors and signed chore-completed events work normally; a chore covering several pets still has one completion. Older servers without member kind keep their previous behavior. Upgrade this integration before creating pets in Kinwall.
