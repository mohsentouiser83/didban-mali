"""Identity for journals controlled by the cross-branch inventory transfer workflow."""

from __future__ import annotations

WORKFLOW = "inventory_branch_transfer"


def managed(operation: dict | None) -> bool:
    return bool(operation and operation.get("workflow") == WORKFLOW)
