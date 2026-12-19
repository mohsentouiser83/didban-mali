"""Identity for approved stock issues for standalone promotional gifts."""

WORKFLOW = "inventory_promotional_issue"


def managed(operation: dict | None) -> bool:
    return bool(operation and operation.get("workflow") == WORKFLOW)
