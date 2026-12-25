"""Change one user's test access through the public access-profile workflow."""

import uuid

from fastapi.testclient import TestClient
from httpx2 import Response

from didban.access.entities import expand_legacy_permissions

_original_assignments: dict[tuple[str, str, str], list[str]] = {}


def change_access(client: TestClient, path: str, *, json: dict) -> Response:
    member_path, permission_path = path.split("/permissions/", 1)
    module, action = permission_path.split("/", 1)
    member = client.get(member_path)
    assert member.status_code == 200, member.text
    detail = member.json()
    company_path = member_path.split("/members/", 1)[0]
    key = (member_path, module, action)
    if json["effect"] == "inherit":
        ids = _original_assignments.pop(key)
    else:
        _original_assignments[key] = detail["profile_ids"]
        permissions = {
            (entry["module"], entry["action"])
            for entry in detail["permissions"]
            if entry["effective"]
        }
        affected = expand_legacy_permissions([(module, action)])
        if json["effect"] == "deny":
            permissions.difference_update(affected)
        else:
            permissions.update(affected)
        profile = client.post(
            f"{company_path}/access-profiles",
            json={"name": f"Test access {uuid.uuid4()}", "permissions": sorted(permissions)},
        )
        assert profile.status_code == 201, profile.text
        ids = [profile.json()["id"]]
    return client.put(
        f"{member_path}/access-profiles",
        json={"version": json["version"], "profile_ids": ids},
    )
