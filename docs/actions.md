# Kinwall actions

The integration adds five actions you can call from scripts and automations. All of them need
the integration's API key to be an **admin** key. With more than one Kinwall set up, pick one with
`config_entry`. Each returns Kinwall's answer, which you can keep with `response_variable`.

| Action | What it does | Kinwall server |
|---|---|---|
| [`kinwall.import_recipe`](#kinwallimport_recipe) | Adds a recipe, or updates one you imported before, and can plan it as a meal. | Any (some fields need newer) |
| [`kinwall.plan_meal`](#kinwallplan_meal) | Plans a meal from a recipe or a free-form title. | Any |
| [`kinwall.sync_events`](#kinwallsync_events) | Keeps a set of events from another source on a Kinwall calendar. | Newer than 1.0.2 |
| [`kinwall.add_list_items`](#kinwalladd_list_items) | Adds items to a Kinwall list, each one only once. | 1.4.0 or newer |
| [`kinwall.night_screen`](#kinwallnight_screen) | Starts or ends the Night screen on wall screens. | Newer than 1.1.0 |

## kinwall.import_recipe

Adds a recipe to Kinwall's recipe library from another app, such as a meal kit service. Importing
the same `source` and `external_id` again updates that recipe instead of adding a second one.

| Field | What it is |
|---|---|
| `source` | Where the recipe comes from. Default `hellofresh`. |
| `external_id` | The recipe's ID in that source. |
| `name`, `description` | The recipe's name and description. |
| `source_url`, `image_url` | A link to the recipe card, and a photo. |
| `servings` | How many servings the amounts are for (1 to 100). |
| `prep_minutes`, `total_minutes` | Prep time and total time, in minutes. |
| `ingredients` | Lines like `"1.5 tablespoon Sour Cream"`, or `{text, pantry, category}`. `pantry: false` means it comes in the kit, so it stays off grocery lists. |
| `steps` | Text, or `{text, bullets, image_url, title, timers}`: the step's short instructions, a photo, a short heading (`caption` works too) and timers as `[{name, minutes}]`. A text with several lines becomes bullets. Titles and timers need a Kinwall server newer than 1.0.2. |
| `kit_received`, `kit_quantity`, `kit_provider`, `kit_servings` | A meal kit delivery. See [Meal kits](#meal-kits). |
| `plan_date`, `plan_slot`, `plan_servings` | Also plan the recipe as a meal on that date. `plan_slot` is `breakfast`, `lunch`, `dinner` (the default) or `snack`. |
| `plan_calendar_id` | Also put the planned meal on this Kinwall calendar, at the family's usual time for that meal, unless it already has an event. Empty: no event. Find the ID in Kinwall under **Settings → Calendars**: tap the calendar, and **Calendar ID** is at the bottom. |

Returns `{recipeId, created, planned, mealId?, reason?, calendarEventId?, calendarError?}`.
`planned` is `false`, with a `reason`, when that slot already has a meal; `calendarError` says why
the meal got no calendar event.

### Meal kits

To track a meal kit from any provider, set `kit_received` to its delivery date (`YYYY-MM-DD`).
Kinwall then lists the kit as on hand for a week after delivery and puts it first in **Use it up**
and **Plan the week**; cooking the meal uses the kit. Needs Kinwall 1.5.0 or newer.

- `kit_quantity`: how many kits came, 1 to 20. Default 1.
- `kit_provider`: who sent it, up to 50 characters. Defaults to `source`.
- `kit_servings`: how many servings each kit holds, 1 to 100, so a 4-serving dinner uses both
  2-serving kits. Needs a Kinwall server newer than 1.5.0; older servers refuse the whole import
  when it's set, so leave it empty for them.

Importing the same recipe, provider and delivery date again updates the quantity instead of adding
a second kit. Without `kit_received`, no kit fields are sent, so imports keep working with older
servers.

## kinwall.plan_meal

Plans a meal: `date`, `slot` (default `dinner`), and either a `recipe_id` (such as the `recipeId`
that `kinwall.import_recipe` returns) or a `title` for a free-form meal, plus optional `servings`
and `notes`. Returns the meal.

## kinwall.sync_events

Keeps a set of events on a Kinwall calendar in step with another source, such as meal kit
deliveries. The calendar must be one made in Kinwall, not a synced Google or Outlook calendar.

| Field | What it is |
|---|---|
| `calendar_id` | The Kinwall calendar (see `plan_calendar_id` above for where to find its ID). |
| `source` | A name for this set of events, such as `ha:hellofresh`. Default `home_assistant`. |
| `events` | Every event the source has now, each `{external_id, title, start, end, all_day, notes, location, busy}`. All-day events take dates, with `end` the day after the last day; timed events take date-times in Home Assistant's time zone, without an offset. `busy: false` shows the event as free: it's on the calendar, but never "Now" and with no leave-by time. |
| `from`, `to` | Optional dates. Only events starting in this window are removed, so past ones stay. |

New events are added, changed ones updated, and events of that source missing from the list
removed. Events made in Kinwall and events of other sources are never touched, and sending the
same list again changes nothing. Returns `{created, updated, deleted}`.

## kinwall.add_list_items

Adds items to a Kinwall list. `list` is the list's to-do entity (or its Kinwall list ID), and
`items` is a list of `{title, external_id, quantity, notes, category, due_date}` with only `title`
required.

- On a pantry list, `category` is where it's kept (Fridge, Freezer, Pantry) and `due_date` its
  use-by date.
- An item with an `external_id` (your own ID for it) is added to that list only once: sending it
  again changes nothing, even after it's checked off.

Returns `{items}`, the items it added.

## kinwall.night_screen

Starts (`on: true`, the default) or ends (`on: false`) the Night screen.

- `displays`: which wall screens, by their Night screen switch, or a paired wall screen's name or
  Kinwall ID. Leave it empty for every wall screen.
- `hours`: when "on" runs out on its own, 0.5 to 168. Default 12.

Returns `{all, displays}`, the state of every wall screen.
