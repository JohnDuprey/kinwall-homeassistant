"""Member subject/actor rules, compatible with older servers."""
from typing import Any


def human_members(members: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pets stay in calendars, never human points, chores or permission controls."""
    return [member for member in members if member.get("kind") != "pet"]


def is_child(member: dict[str, Any]) -> bool:
    """Only an explicitly marked human child can have Free time."""
    return member.get("kind") != "pet" and member.get("grownUp") is False

