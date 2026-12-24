"""Thin async client for the Kinwall API (see the kinwall repo's docs/integrations/rest-api.md)."""
from __future__ import annotations

import ipaddress
import json
import socket
from urllib.parse import quote, urlparse
from typing import Any

from aiohttp import ClientSession, ClientTimeout


def is_private_host(url: str) -> bool:
    """Kinwall on your own network: localhost, a name with no dot (a LAN or Docker name),
    .local/.lan/.home/.internal/.localhost names, and private, link-local or CGNAT addresses.
    The config flow adds http:// only for these, and setup uses Home Assistant's internal URL only for these."""
    host = (urlparse(url if "//" in url else f"//{url}").hostname or "").lower().rstrip(".")
    if not host:
        return False
    if host == "localhost" or host.endswith((".local", ".internal", ".localhost", ".lan", ".home")):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        try:  # 134744072, 0x8080808 or 0x8.0x8.0x8.0x8: an IPv4 address in a form the network stack accepts
            ip = ipaddress.IPv4Address(socket.inet_aton(host))
        except OSError:
            return "." not in host  # a single-label name never resolves on the public internet
    return ip.is_private or ip in ipaddress.ip_network("100.64.0.0/10")  # CGNAT / Tailscale


REQUEST_TIMEOUT = 15  # seconds


def describe(err: BaseException) -> str:
    """An error's message for logs and setup retries; a timeout's own message is empty."""
    if isinstance(err, TimeoutError):
        return f"timed out after {REQUEST_TIMEOUT} seconds"
    return str(err) or type(err).__name__


class KinwallAuthError(Exception):
    """Raised on 401 responses."""


class KinwallApiError(Exception):
    """Raised on other non-2xx responses. `reason` is the server's `error` field when it sent JSON."""

    def __init__(self, message: str, status: int | None = None, body: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.reason: str | None = None
        if body:
            try:
                parsed = json.loads(body)
                if isinstance(parsed, dict) and isinstance(parsed.get("error"), str):
                    self.reason = parsed["error"]
            except ValueError:
                pass


class KinwallClient:
    """Minimal REST client. JSON bodies are camelCase, matching the server."""

    def __init__(self, session: ClientSession, base_url: str, api_key: str) -> None:
        self._session = session
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key

    async def _request(
        self, method: str, path: str, *, json: dict[str, Any] | None = None, params: dict[str, Any] | None = None
    ) -> Any:
        url = f"{self._base_url}{path}"
        headers = {"Authorization": f"Bearer {self._api_key}"}
        async with self._session.request(
            method, url, headers=headers, json=json, params=params, timeout=ClientTimeout(total=REQUEST_TIMEOUT)
        ) as resp:
            if resp.status == 401:
                raise KinwallAuthError("invalid or expired API key")
            if resp.status >= 400:
                body = await resp.text()
                raise KinwallApiError(f"{method} {path} -> {resp.status}: {body}", resp.status, body)
            if resp.status == 204:
                return None
            return await resp.json()

    # -- system / settings -------------------------------------------------
    async def get_settings(self) -> dict[str, Any]:
        return await self._request("GET", "/api/settings")

    async def get_rev(self) -> int:
        return (await self.get_rev_info())["rev"]

    async def get_rev_info(self) -> dict[str, Any]:
        """{rev, revs?, nightScreen}: `revs` ({events, lists, chores}) is missing on older servers."""
        return await self._request("GET", "/api/rev")

    # -- members -------------------------------------------------------
    async def get_members(self) -> list[dict[str, Any]]:
        return await self._request("GET", "/api/members")

    async def get_routine(self, member_id: str) -> dict[str, Any]:
        """Parent/own-child decision; never fetch opaque native app choices."""
        return await self._request("GET", f"/api/routine-mode/{quote(member_id, safe='')}")

    # -- calendars / events ----------------------------------------------
    async def get_calendars(self) -> list[dict[str, Any]]:
        return await self._request("GET", "/api/calendars")

    async def get_events(self, start: str, end: str, member_id: str | None = None) -> list[dict[str, Any]]:
        params = {"from": start, "to": end}
        if member_id:
            params["memberId"] = member_id
        return await self._request("GET", "/api/events", params=params)

    async def get_event(self, event_id: str) -> dict[str, Any]:
        """The event itself: for a repeating Kinwall event, the series (its first date)."""
        return await self._request("GET", f"/api/events/{event_id}")

    async def create_event(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("POST", "/api/events", json=payload)

    async def update_event(self, event_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("PATCH", f"/api/events/{event_id}", json=payload)

    async def delete_event(self, event_id: str) -> None:
        await self._request("DELETE", f"/api/events/{event_id}")

    # -- chores -------------------------------------------------------
    async def get_chores(self) -> list[dict[str, Any]]:
        return await self._request("GET", "/api/chores")

    async def get_chores_day(self, date: str) -> list[dict[str, Any]]:
        return await self._request("GET", "/api/chores/day", params={"date": date})

    async def create_chore(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("POST", "/api/chores", json=payload)

    async def complete_chore(self, chore_id: str, date: str, member_id: str | None = None) -> None:
        payload: dict[str, Any] = {"date": date}
        if member_id:
            payload["memberId"] = member_id
        await self._request("POST", f"/api/chores/{chore_id}/complete", json=payload)

    async def uncomplete_chore(self, chore_id: str, date: str) -> None:
        await self._request("DELETE", f"/api/chores/{chore_id}/complete", params={"date": date})

    # -- lists -------------------------------------------------------
    async def get_lists(self) -> list[dict[str, Any]]:
        return await self._request("GET", "/api/lists")

    async def get_list_detail(self, list_id: str) -> dict[str, Any]:
        # suggestions=false: just the list and its items (older servers ignore it and send everything).
        return await self._request("GET", f"/api/lists/{list_id}", params={"suggestions": "false"})

    async def create_list_items(self, list_id: str, items: dict[str, Any] | list[dict[str, Any]]) -> list[dict[str, Any]]:
        return await self._request("POST", f"/api/lists/{list_id}/items", json=items)

    async def update_list_item(self, list_id: str, item_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("PATCH", f"/api/lists/{list_id}/items/{item_id}", json=payload)

    async def delete_list_item(self, list_id: str, item_id: str) -> None:
        await self._request("DELETE", f"/api/lists/{list_id}/items/{item_id}")

    async def reorder_list_items(self, list_id: str, item_ids: list[str]) -> None:
        await self._request("POST", f"/api/lists/{list_id}/reorder", json={"itemIds": item_ids})

    async def clear_completed_list_items(self, list_id: str) -> dict[str, Any]:
        return await self._request("POST", f"/api/lists/{list_id}/clear-completed")

    # -- meals (admin only) --------------------------------------------
    async def import_recipe(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("POST", "/api/recipes/import", json=payload)

    async def sync_events(self, calendar_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("PUT", f"/api/calendars/{quote(calendar_id, safe='')}/events/sync", json=payload)

    async def create_meal(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("POST", "/api/meals", json=payload)

    # -- night screen (admin only; Kinwall newer than 1.1.0) -------------
    async def get_night_screen(self) -> dict[str, Any]:
        return await self._request("GET", "/api/displays/night-screen")

    async def set_night_screen(self, on: bool, displays: list[str] | None = None, hours: float | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"on": on}
        if displays:
            payload["displays"] = displays
        if hours is not None:
            payload["hours"] = hours
        return await self._request("POST", "/api/displays/night-screen", json=payload)

    # -- webhooks (admin only) --------------------------------------------
    async def create_webhook(self, url: str, secret: str, events: list[str]) -> dict[str, Any]:
        payload = {"url": url, "secret": secret, "events": events}
        return await self._request("POST", "/api/webhooks", json=payload)

    async def delete_webhook(self, webhook_id: str) -> None:
        await self._request("DELETE", f"/api/webhooks/{webhook_id}")
