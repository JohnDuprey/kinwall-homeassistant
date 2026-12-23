# Kinwall app

Runs [Kinwall](https://github.com/JohnDuprey/kinwall), the family organizer for your wall and every
phone, inside Home Assistant. Older Home Assistant versions call apps *add-ons*.

This app runs Kinwall itself. To use Kinwall in automations (calendars, chores, lists and sensors
in Home Assistant), also install the
[Kinwall integration](https://github.com/JohnDuprey/kinwall-homeassistant#install-the-integration)
from the Marketplace.

## Install

1. In Home Assistant, go to **Settings → Apps**, open the app store, then **⋮ → Repositories**, and
   add `https://github.com/JohnDuprey/kinwall-homeassistant`. In older versions this is
   **Settings → Add-ons → Add-on Store**.
2. Find **Kinwall** in the store and install it.
3. Set any [options](#options) you need, then start it. Turn on **Show in sidebar**: Kinwall
   appears there as **Family**.
4. Open **Family** from the sidebar. The first time, Kinwall's setup asks for a setup code: find it
   in the app's **Log** tab.

See Kinwall's [Home Assistant add-on](https://github.com/JohnDuprey/kinwall/blob/main/docs/getting-started/home-assistant-add-on.md)
page for passkeys inside Home Assistant.

## Options

All options are optional.

| Option | What it's for |
|---|---|
| `google_client_id`, `google_client_secret` | Your Google app's credentials, for two-way Google Calendar sync. See [Google Calendar](https://github.com/JohnDuprey/kinwall/blob/main/docs/calendars/google.md). |
| `microsoft_client_id`, `microsoft_client_secret` | Your Microsoft app's credentials, for two-way Outlook sync. See [Microsoft](https://github.com/JohnDuprey/kinwall/blob/main/docs/calendars/microsoft.md). |
| `public_url` | The address Kinwall is reached at, used to sign in to Google or Microsoft. Needed for Google or Microsoft sync. |
| `timezone` | The family's timezone, such as `America/New_York`. Used only the first time Kinwall starts; after that, change it in Kinwall under **Settings → General**. If it's empty, the first device to open Kinwall sets it from its own timezone. |

Credentials set here show in Kinwall as "Provided by your host" under **Settings → Calendars →
Calendar providers**, and can't be changed there.

## With the Kinwall integration

The integration's live updates work with this app out of the box. Kinwall normally only sends its
webhooks to public addresses; the app lets it reach Home Assistant on your home network.

The app's version is the Kinwall server version it runs.

## iPad kiosk setup

Opening Kinwall from the sidebar needs a signed-in Home Assistant session, which an always-on wall
tablet shouldn't depend on. Instead, the tablet can reach Kinwall directly on your home network.
This works on any tablet, not only an iPad.

1. In the app's **Configuration** tab, under **Network**, enter a host port for `8080/tcp` (such
   as `8080`). Save and restart the app.
2. On the tablet, open `http://<home-assistant-ip>:8080` in the browser, with your Home Assistant's
   local IP address (and your port, if you chose another).
3. Add it to the home screen (on an iPad: **Share → Add to Home Screen**), and from now on open
   Kinwall from that icon. It runs full screen.
4. Tap **Set up with a code**. The tablet shows a 6-digit code.
5. On a parent's phone or computer, open Kinwall's **Settings → Access → Paired devices → Add a
   device with a code**. Enter the **Code** and a **Name**, pick **Who uses this device?**
   (**Everyone (shared screen)** for a kitchen wall), and tap **Add device**.

See [Put it on the wall](https://github.com/JohnDuprey/kinwall/blob/main/docs/getting-started/put-it-on-the-wall.md)
in the Kinwall docs for more.

## Security

- Through the sidebar, Kinwall is protected by your Home Assistant login: anyone who can open your
  Home Assistant can open Kinwall.
- The direct port (8080) is off by default, isn't protected by Home Assistant's login, and uses
  plain http. Turn it on only on a trusted home network, and pair the tablet with a code rather
  than signing in as a parent on it.
- Kinwall's data, including its encryption key (`/data/encryption.key`, made on first start), lives
  in the app's storage. Include the app in your Home Assistant backups: without that key, calendar
  connections, webhooks and saved accounts can't be restored.
