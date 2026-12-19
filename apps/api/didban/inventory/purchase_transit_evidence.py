"""Identity for purchase-in-transit physical arrival journals."""

WORKFLOW = "purchase_transit_arrival"


def managed(operation: dict | None) -> bool:
    return bool(operation and operation.get("workflow") == WORKFLOW)
