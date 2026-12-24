# Blueprints

Ready-made automations for the Kinwall integration. Each one has an **Import** button: it opens
your Home Assistant and adds the blueprint. Then create an automation from it under **Settings →
Automations & scenes → Blueprints**.

To update a blueprint you already use, open it under **Settings → Automations & scenes →
Blueprints** and choose **Re-import blueprint**. Your automations keep their settings, and new
inputs start at their defaults.

- [Kinwall Free time unlocks a Nintendo Switch](#kinwall-free-time-unlocks-a-nintendo-switch)
- [Kinwall reward moves a Nintendo Switch bedtime](#kinwall-reward-moves-a-nintendo-switch-bedtime)
- [Kinwall Free time gates YouTube](#kinwall-free-time-gates-youtube)
- [Kinwall Free time keeps a display on DashCast](#kinwall-free-time-keeps-a-display-on-dashcast)
- [Kinwall Night screen while nobody's home](#kinwall-night-screen-while-nobodys-home)
- [Kinwall weekly meal kit import (HelloFresh)](#kinwall-weekly-meal-kit-import-hellofresh)
- [Kinwall meal kit deliveries (HelloFresh)](#kinwall-meal-kit-deliveries-hellofresh)

## Kinwall Free time unlocks a Nintendo Switch

Gives a Switch its play time only once Kinwall says the kid has [Free time](integration.md#free-time)
(earned with chores, or bonus Free time), and takes it back if a required chore is unticked during
the routine.

[![Import the blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Ffree_time_switch.yaml)

**You need:** the Kinwall integration 1.10.0 or later, a Kinwall server newer than 1.2.0 (newer
than 1.5.0 for bonus Free time), and Home Assistant's
[Nintendo Switch parental controls](https://www.home-assistant.io/integrations/nintendo_parental_controls/)
integration.

1. In the Switch's device in Home Assistant, find its **Max screentime today** and **Suspend
   software** entities.
2. In Kinwall, turn on Routine mode for the kid (**Settings → Family → Routine mode**). Their
   **Free time** sensor appears in Home Assistant.
3. Import the blueprint and create one automation per kid and console. Pick the kid's Free time
   sensor, the two Switch entities, and the **Daily allowance in minutes** (default 60, or `-1` for
   no limit until the Switch's own bedtime).

How it works:

- The allowance is a daily total: time already played today counts toward it.
- When Free time starts, it turns on Suspend software and grants the allowance. While required
  chores are unfinished or waiting for a grown-up's OK, it sets the allowance back to zero.
- It does nothing before the routine starts, after Free time ends, while Routine mode is off, or
  while an entity is unavailable. It checks again when Home Assistant starts.
- Changes reach the Switch through Nintendo's servers, so a console that's offline catches up
  later.
- Keep your school-time reset and Nintendo bedtime as they are (start the routine after the school
  reset), and turn off older checklist-based automations so they can't skip the chores.

### Bedtime from Kinwall (optional)

Two optional inputs let the automation manage the Switch's bedtime too. Leave both empty and
bedtime is never changed.

1. Create a **Text** helper for each automation, for example "Maya's Switch saved bedtime". A new,
   empty helper is fine.
2. Set **Switch bedtime (optional)** to the Switch's **Bedtime alarm** entity, and **Saved bedtime
   helper (optional)** to that helper.

Then:

- **Bedtime follows Kinwall.** Each day, bedtime moves to the time Free time ends in the kid's
  Kinwall routine (`effectiveCutoff`, which can differ by weekday), once the integration first
  checks the new day (within one check after midnight), and again whenever that time changes in
  Kinwall. Nothing follows while Routine mode is off.
- **A grown-up's change wins.** A bedtime changed on the Switch stays for the rest of the day. The
  helper notes the day bedtime last followed Kinwall (`2026-12-15 18:30:00`).
- **Free time past bedtime works.** Bonus Free time that starts after bedtime (say, saved minutes
  spent at 6:32 PM with bedtime at 6:30 PM) would otherwise leave the Switch locked. Now bedtime
  moves to when Free time ends (`bonusUntil`, or `validUntil`), rounded up to the next 5 minutes
  and at the latest 11:55 PM; more bonus time moves it again. When Free time ends, bedtime goes
  back. If a grown-up changes bedtime by hand in between, the automation leaves it alone until
  Free time ends.
- **It's safe to retry.** The automation saves the usual bedtime in the helper before moving it,
  and keeps it until the Switch reports it back, so a call to Nintendo that fails is retried on the
  next update. After a Home Assistant restart, bedtime goes back as soon as the Switch reports
  again. If the helper is unavailable, bedtime isn't changed.

## Kinwall reward moves a Nintendo Switch bedtime

When someone gets a chosen Kinwall reward (say "Nintendo Switch"), moves a Switch's bedtime later
for the rest of the day, then puts it back at midnight. It only ever moves bedtime later.

[![Import the blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Freward_switch_bedtime.yaml)

**You need:** the Kinwall integration 1.6.0 or later, **Chores & points** and rewards on in
Kinwall (**Settings → General → Features**), and Home Assistant's
[Nintendo Switch parental controls](https://www.home-assistant.io/integrations/nintendo_parental_controls/)
integration.

1. In the Switch's device in Home Assistant, find its **Bedtime alarm** entity.
2. Create a **Toggle** helper, for example "Switch bedtime moved". It notes that bedtime moved
   today, so midnight only resets it after a reward.
3. Import the blueprint and create an automation from it. Pick the **Reward name**, the **Switch
   bedtime** entity and the **Moved today helper**.

The inputs:

| Input | Default | What it does |
|---|---|---|
| **Reward name** | Nintendo Switch | The reward to watch for. Any reward whose name contains this counts. |
| **Move the bedtime** | When a parent marks it given | Or **When it's approved**: as soon as the reward is approved. A reward asked for on a parent's device, or one that needs no OK, is approved right away. |
| **Only for this Kinwall member (optional)** | Empty: anyone | A Kinwall member ID, to count the reward for one kid only. Find it in the `member_id` attribute of any of the kid's [chore sensors](integration.md#entities). |
| **Bedtime with the reward** | 6:30 PM | The later bedtime for the rest of the day. |
| **Child's Free time (optional)** | Empty | The kid's Free time sensor. Bedtime then goes back to the time Free time ends that day in their Kinwall routine (it can differ by weekday). If Kinwall hasn't checked the new day within an hour, it uses **Usual bedtime**. |
| **Usual bedtime** | 6:00 PM | What bedtime goes back to without a Free time sensor. |
| **Put it back at** | Midnight | When bedtime goes back. |

It follows the integration's signed reward events, so only your Kinwall can move the bedtime.

**Upgrading from the webhook version** (before integration 1.6.0): update the Kinwall
integration, re-import the blueprint, and delete the Kinwall webhook you made for it (**Settings →
Access → Advanced: connected apps, API keys and webhooks → Webhooks** in Kinwall). The old version
listened to an unsigned webhook that anyone with its address could call.

## Kinwall Free time gates YouTube

Turns off media players running YouTube unless every chosen kid has Free time.

[![Import the blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Ffree_time_youtube.yaml)

**You need:** the kids' [Free time](integration.md#free-time) sensors, and media players that
report the app they're running (`app_name`).

Pick the kids' Free time sensors and the media players. You can add actions to run when it blocks
YouTube, such as turning off a TV through its remote.

- If any kid loses Free time, or their sensor is unavailable, players showing YouTube are turned
  off. Other apps are left alone.
- It checks again when a kid's Free time changes, when a player updates, and when Home Assistant
  starts.
- It reacts after YouTube opens rather than stopping it from opening, and can't reach a player
  that's offline.

## Kinwall Free time keeps a display on DashCast

Sends a Cast display back to its dashboard whenever another app runs while any chosen kid doesn't
have Free time.

[![Import the blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Ffree_time_dashcast.yaml)

**You need:** the kids' [Free time](integration.md#free-time) sensors, a Cast display, and a way
to load your dashboard on it (DashCast, or a script you already have).

Pick the kids' Free time sensors, the display, and the actions that load your dashboard
(**Restore DashCast**).

- Other apps are allowed only when every chosen kid has Free time.
- It checks when the display or a kid's Free time changes, when Home Assistant starts, and every
  30 seconds. It leaves DashCast itself running, and skips a display that's offline.
- It only sees apps the display reports, so an app may show for a moment before the dashboard comes
  back, and it can't lock the display's launcher, voice assistant or settings.

## Kinwall Night screen while nobody's home

Starts the Night screen on the wall screens once nobody's home, and wakes them as soon as someone
arrives. While you're out, the walls show a dim clock (or their Night screen pictures) instead of
the calendar.

[![Import the blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Fnight_screen_away.yaml)

**You need:** a Kinwall server newer than 1.1.0.

| Input | Default | What it does |
|---|---|---|
| **Who has to be away** | `zone.home` (nobody home) | Or pick a person or a group of people. A person in another zone counts as away. |
| **Wall screens (optional)** | Empty: every wall screen | Or pick their [Night screen switches](integration.md#night-screen). |
| **Wait before starting** | 5 minutes | Keeps a quick trip outside from dimming the walls. |
| **Runs out after** | 12 hours | Ends the Night screen on its own if nobody comes home. |

A tap on a wall still wakes it while you're out.

## Kinwall weekly meal kit import (HelloFresh)

Once a week (Sunday 10:00 by default), puts your HelloFresh box on Kinwall's meal plan. Each meal
you picked for the next delivery becomes a Kinwall recipe, with its ingredients scaled to your
servings, its steps and a link to the recipe card, and is planned as a dinner: one a night from
delivery day on, skipping nights that already have a dinner. Ingredients that come in the box stay
off your grocery list; the pantry items you supply yourself (oil, salt, butter) go on it.

[![Import the blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Fmeal_kit_import.yaml)

**You need:** Home Assistant 2025.4 or later, Kinwall 1.5.0 or newer (newer than 1.5.0 to send
kit servings, below), and the [HelloFresh integration](https://github.com/kedube/ha-hellofresh)
for Home Assistant by Katherine Dubé (a HACS custom repository). Update the Kinwall server before
you re-import this blueprint.

1. Import the blueprint and create an automation from it.
2. Check the inputs. By default it imports the **next delivery** with meals picked, at your plan's
   number of people, as dinners from delivery day. You can change the day and time, which
   delivery, the **Servings**, the **First night** (days after delivery), the **Meal** (dinner,
   lunch…) and whether to skip weekends.
3. Optional: **Add dinners to calendar** takes a Kinwall calendar ID (empty by default: off). Each
   planned meal then also goes on that calendar, at your usual time for that meal (**Settings →
   Family → Meals** in Kinwall) and for as long as the recipe takes. Find the ID under **Settings
   → Calendars**: tap the calendar, and **Calendar ID** is at the bottom. A synced Google or
   Outlook calendar works too. The event follows the meal if you move or change it in Kinwall.
4. To import now (for example after changing your picks), open the automation and choose **Run**.

What to expect:

- Running it again updates the same recipes and finds the meals it already planned, even ones you
  moved to another night that week, so nothing is added twice.
- A meal that finds no free night in the seven it tries goes into the recipe library without being
  planned. A meal you doubled is scaled for twice your servings.
- Each HelloFresh step becomes a numbered step in Kinwall, with its short instructions as bullets
  you can tick off while cooking. With the HelloFresh integration 3.03 or newer, step photos,
  captions (as the step's title) and timers come along; in Kinwall's cooking mode a step's timers
  are its timer buttons ("Rice · 15 min").
- Each recipe also sends the delivery date, the number of kits in the box (doubled meals included)
  and the servings in each kit, so Kinwall can track the kits on hand next to the planned dinners.
  Each kit holds your plan's number of people (or the **Servings** input); when neither is known,
  no kit servings are sent.

## Kinwall meal kit deliveries (HelloFresh)

Keeps your HelloFresh deliveries on a Kinwall calendar. It checks every three hours and when Home
Assistant starts.

[![Import the blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/create-link/?redirect=blueprint_import&blueprint_url=https%3A%2F%2Fgithub.com%2FJohnDuprey%2Fkinwall-homeassistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fkinwall%2Fmeal_kit_deliveries.yaml)

**You need:** Home Assistant 2025.4 or later, the Kinwall integration 1.7.0 or later (1.14.0 for
the pantry list), a Kinwall server newer than 1.0.2 (1.4.0 or newer for the pantry list), and the
[HelloFresh integration](https://github.com/kedube/ha-hellofresh) for Home Assistant.

1. Make or pick a calendar in Kinwall for the deliveries (**Settings → Calendars**). It must be one
   made in Kinwall, not a synced Google or Outlook calendar. Copy its **Calendar ID** from the
   bottom of the calendar's settings.
2. Import the blueprint and create an automation from it with that **Kinwall calendar ID**.

What you get on the calendar:

- **📦 HelloFresh delivery** on each delivery day of a box that isn't skipped (the moved day when
  HelloFresh shifts it for a holiday). It's all day by default, so it doesn't fill the wall screen
  with a long timed block.
- Its notes start with the delivery window when HelloFresh gives a readable one ("Delivery 8 AM –
  8 PM"), then the meals you picked ("2 of 3 meals picked") and the box's extras (HelloFresh Market
  add-ons) under "Extras:", one per line, like "2× Garlic Chicken Gyoza".
- **Pick HelloFresh meals** for a box that still needs meals picked: a half-hour event ending at the
  selection deadline, in Home Assistant's time zone. When the deadline is before 6 AM, it's an
  all-day reminder the day before instead (its notes say "by 2:59 AM Saturday").

The inputs:

| Input | Default | What it does |
|---|---|---|
| **Weeks ahead** | 6 | How far ahead deliveries show. |
| **Show the delivery window as a timed event** | Off | Uses a readable window as the event's start and end. Without one, deliveries stay all day. |
| **Show deliveries as free** | On | Like "Show as: Free" in Google or Outlook: deliveries show striped and marked "Free", so a 12-hour window isn't "Now" all day and gets no leave-by time. The pick-meals reminders stay busy. |
| **Remind me to pick meals** | On | Adds the pick-meals reminders. |
| **Pantry list for extras** | Empty: off | A Kinwall pantry list for the box's extras. See below. |
| **Extras use-by** | 7 | Days after delivery for each extra's use-by date. |

**Pantry list for extras.** On delivery day (or the day after), each extra in the box goes on the
pantry list, with how many came as its quantity, its size in the notes when HelloFresh gives one
plus "HelloFresh extra, Dec 16 box", and a use-by date. Where it's kept is left empty, because
HelloFresh doesn't say whether an extra is refrigerated or frozen.

- Each extra is added once per box, even across restarts and after it's used up.
- An extra whose name is already on the list and not used up (one you added by hand, or the same
  extra from an earlier box) is left alone.
- Removing an extra on delivery day or the day after (for example with **Clear used up**) brings it
  back on the next run.

**Each run** replaces what it put on the calendar from today through the weeks ahead, so a skipped
or canceled delivery disappears and a changed window or pick updates its event. Past deliveries
stay, and events you add yourself on that calendar are never changed. If HelloFresh returns no
weeks (for example while it's signed out), the run stops without changing anything.

After you re-import the blueprint, reload automations. Deliveries become all day on the next run
unless you turn on **Show the delivery window as a timed event**.
