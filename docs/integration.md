# The Kinwall integration

What the integration adds to Home Assistant, and how it behaves. To install it, see the
[README](../README.md#install-the-integration).

## Setup and options

When you add the integration you give it two things:

- **Kinwall address**: where Kinwall runs, such as `http://kinwall.local:8080`. If you leave off
  `http://` or `https://`, it's added for you: `http://` for an address on your home network (such
  as `kinwall.lan`, `nas` or `192.168.1.20`), `https://` for anything else.
- **API key (admin)**: make one in Kinwall on a parent's device under **Settings → Access →
  Advanced: connected apps, API keys and webhooks → API Keys → New admin key**. Kinwall shows it
  once; copy it and paste it into Home Assistant. Keep it private, like a password.

If Kinwall later refuses the key (it was deleted or replaced), Home Assistant asks you to sign in
again with a new admin key.

Two settings live under the integration's **Configure** button:

| Option | Default | What it does |
|---|---|---|
| **Points for new chores** | 5 | Points for each chore created from Home Assistant: added to a to-do list or by an automation (`todo.add_item`). 0 to 1000. |
| **Check every (seconds)** | 60 | How often Home Assistant checks Kinwall as a backup. 10 to 3600. A setup that saved 30 seconds earlier keeps it. |

### How updates reach Home Assistant

The integration registers its own webhook in Kinwall, so a change in Kinwall shows up in Home
Assistant right away; the regular check is only a backup. With the Kinwall app there's nothing to
set up.

- Every push is signed with a secret only Home Assistant and your Kinwall know. A push that isn't
  signed, or doesn't match, is refused.
- Reloading the integration keeps its Kinwall webhook. Deleting the integration removes it.
- With Kinwall 1.1.0 or newer, a change refreshes only what changed: a list change rereads the
  lists that changed, a chore change rereads chores and points, and anything else rereads the
  calendar too. A burst of changes is one refresh, and a new day refreshes everything once. Older
  servers refresh everything on each change.
- If you run Kinwall yourself on your home network (Docker, a NAS), start it with
  `ALLOW_PRIVATE_WEBHOOK_URLS=1`. Without it Kinwall refuses Home Assistant's home-network address,
  and Home Assistant logs why once and checks Kinwall at the **Check every** interval instead.
- If Kinwall runs outside your home network, it can only reach Home Assistant through an external
  address. Home Assistant shows a repair asking you to set one (**Settings → System → Network →
  Home Assistant URL**); until then the integration checks every minute instead.
- Diagnostics leave out the API key and everything about the webhook (its secret, ID and URL).

## Entities

You get one device per family member, a **Family** device for shared things, and one device per
paired wall screen. Entity IDs follow the device name: a member called Avery gets
`sensor.avery_points_today`.

When someone is removed from Kinwall, their entities show as unavailable and keep their history.
To remove them, open their device and choose **Delete**; it's offered only once Kinwall no longer
has that member.

| Entity | Device | What it is |
|---|---|---|
| `calendar.<member>` | Member | That member's events. You can add, edit and delete events; they go on the member's first calendar that can be edited. A repeating event changes only as a whole series: open its first date and choose all future events, or change it in Kinwall. Editing or deleting just one date is refused rather than changing every date. |
| `calendar.family` | Family | Everyone's events together. Read-only. |
| `todo.<member>` | Member | That member's chores for today, by the family's timezone set in Kinwall. Checking one off completes it in Kinwall; unchecking undoes it. Adding an item creates a one-off chore due today. Chores can't be deleted from Home Assistant, so **Clear completed items** does nothing to them; delete a chore in Kinwall. A chore that's only required on school days is optional on a day with no school: it stays off the list until someone ticks it in Kinwall, so it never counts as open. |
| `todo.family` | Family | Chores for **Anyone** (nobody assigned) due today. |
| `todo.family_<list>` | Family | One per Kinwall list (shopping, to-do or reusable). See [Lists](#lists). |
| `sensor.<member>_points_today` | Member | Chore points earned today. |
| `sensor.<member>_points_this_week` | Member | Chore points earned this week. |
| `sensor.<member>_chores_remaining_today` | Member | Today's chores not done yet. Optional chores (on a day with no school) don't count, ticked or not. |
| `binary_sensor.<member>_<chore>` | Member, or Family for Anyone chores | One per chore: **on** once it's done today, off while it's open or not due today. Attributes: `chore_id`, `member_id` (the Kinwall member's ID), `due_today`, `optional` (true when it's on today but not required, because there's no school), `points`, `completed_at`, and `checklist`, `checklist_done` and `checklist_total` when the chore has a checklist. Use it to wait for "the after-school checklist is done". Chores added later appear after you reload the integration. |
| `binary_sensor.<member>_free_time` | Member (kids) | **On** while the kid has Free time. See [Free time](#free-time). |
| `switch.family_night_screen` | Family | The [Night screen](#night-screen) on every wall screen. |
| `switch.<wall_screen>_night_screen` | Wall screen | The Night screen on one paired wall screen. |

### When a feature is off in Kinwall

The integration follows the features a family turns off in Kinwall (**Settings → General →
Features**):

- **Chores & points** off: no points, chores-left or chore sensors, no Free time sensors and no
  chore to-do lists (`todo.<member>`, `todo.family`).
- **Lists** off: no list to-do lists.
- **Meals** off: `kinwall.import_recipe` and `kinwall.plan_meal` fail with "Meals are turned off
  in Kinwall".

Turning **Chores & points** or **Lists** off or on reloads the integration once, which removes or
brings back those entities; removed ones don't linger as unavailable. Calendars and Night screen
switches don't depend on any feature. A Kinwall server without feature switches counts every
feature as on.

### Lists

Every Kinwall list that isn't archived shows up as its own to-do list, added or removed as lists
are created, deleted or archived. That lets voice assistants and the to-do card work with Kinwall
lists, as in *"Hey Google, add milk to the groceries list."*

| Kinwall list item | Home Assistant to-do item |
|---|---|
| Title | Summary |
| Done | Status (completed or needs action) |
| Due date | Due |
| Notes, plus a "Store · Category · qty" line on shopping lists | Description |

Adding an item sends only its title (and due date and notes, if you gave them), so Kinwall fills
in the store and category it remembers for that title. Editing the description writes back only
your own notes; the store and category line is never overwritten.

### Pets

With a Kinwall server newer than 1.5.0, pets can be family members. Pets keep their calendars, but
get no points sensors, chore to-do lists or Free time sensor. A pet-care chore assigned to a person
works as usual, and a chore covering several pets is still one chore. If an older version of this
integration already made points, chores or Free time entities for a pet, updating removes them; a
person's entities are never touched.

## Events

Each signed push from Kinwall also fires `kinwall_<type>` on Home Assistant's event bus, with the
push's details as the event data. Use these in automations for anything the entities don't cover:

| Event | When |
|---|---|
| `kinwall_chore_completed`, `kinwall_chore_uncompleted`, `kinwall_chore_changed` | A chore is ticked off, unticked, or added or changed. |
| `kinwall_list_changed`, `kinwall_list_item_changed` | A list, or an item on it, changes. |
| `kinwall_events_changed`, `kinwall_calendar_changed`, `kinwall_calendar_synced` | Calendar events change, a calendar changes, or a calendar finishes syncing. |
| `kinwall_member_changed`, `kinwall_settings_changed` | A family member or a family setting changes. |
| `kinwall_reward_redeemed`, `kinwall_reward_approved`, `kinwall_reward_given` | A reward is asked for, approved, or marked given. |
| `kinwall_display_night_screen` | The Night screen starts or ends from outside the wall. |

## Free time

Free time is the kid's side of Kinwall's [Routine mode](https://github.com/JohnDuprey/kinwall/blob/main/docs/using/routine-mode.md):
a parent turns it on for a kid under **Settings → Family → Routine mode**, and the kid sees it
under **Chores → Free time**. Needs a Kinwall server newer than 1.2.0.

Each kid with Routine mode gets a **Free time** binary sensor. It's on when the kid's required
chores are done and approved (one still waiting for a grown-up's OK doesn't count), between the
routine's start and the time Free time ends. With a Kinwall server newer than 1.5.0 it's also on
during **bonus Free time**: minutes a grown-up gave under **Chores → Free time**, or a Free time
reward the kid bought and started.

| Attribute | What it says |
|---|---|
| `enabled` | Whether Routine mode is on for this kid. |
| `locked` | Whether Kinwall has the kid's Free time locked right now. |
| `reason` | Why it's on or off: `ready` (chores done), `bonus` (on only because of bonus Free time), `routine` (chores left), `scheduled` (before the routine starts), `bedtime` (after Free time ends) or `off` (Routine mode is off for this kid). |
| `remaining`, `total` | How many required chores are left, and how many there are in all. |
| `effectiveStart`, `effectiveCutoff` | When today's routine starts, and when Free time ends. Either can differ by weekday. |
| `validUntil` | When this answer next changes (the end of a bonus, for example). |
| `checkedAt`, `timezone` | When Kinwall worked this out, and the family timezone it used. |
| `bonusActive` | Whether bonus Free time is running now. False on servers without bonus Free time. |
| `bonusUntil` | When the current Free time ends, bonus included, or empty. |
| `bonusMinutesToday` | Bonus minutes given today. |
| `savedMinutes` | Free time reward minutes bought but not started yet. |

The integration asks Kinwall again whenever anything in the family changes, when the next start
or end time passes, and at least every 15 minutes. If it can't get an answer, the sensor becomes
unavailable rather than keeping an old "on". Servers without Routine mode don't get the sensor.

## Night screen

The Night screen switches start and end the Night screen on Kinwall's wall screens, the same as
the moon button on the wall: each wall uses its own Night screen settings and stays awake. See
[Night](https://github.com/JohnDuprey/kinwall/blob/main/docs/using/night.md#start-it-from-home-assistant)
in the Kinwall docs. Needs a Kinwall server newer than 1.1.0.

- **Family Night screen** covers every wall screen, including devices with **Use as a wall
  screen** on. Each paired wall screen also gets its own switch. Turning the Family switch on or
  off resets the per-screen ones.
- Walls start it within 30 seconds, and wake within about 10 seconds of the switch going off.
- A tap still wakes a wall (with the PIN to wake, if the family set one, only during the night
  hours). It stays awake until the switch changes again or the night hours start.
- "On" runs out on its own after 12 hours, and the switch turns off then too. For longer, use
  [`kinwall.night_screen`](actions.md#kinwallnight_screen) with `hours`.
- Wall screens paired after setup appear after you reload the integration.

The [Night screen while nobody's home](blueprints.md#kinwall-night-screen-while-nobodys-home)
blueprint is the usual automation.
