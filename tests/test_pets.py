"""Pet identity is a calendar subject, never a points or Free time participant."""
from custom_components.kinwall.members import human_members, is_child


def test_pet_eligibility():
    members = [{"id": "alex", "grownUp": True}, {"id": "maya", "kind": "person", "grownUp": False}, {"id": "mochi", "kind": "pet", "grownUp": False}]
    assert [m["id"] for m in human_members(members)] == ["alex", "maya"]
    assert is_child(members[1])
    assert not is_child(members[2])
    assert len(members) == 3

