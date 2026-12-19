"""Identity for linked branch purchase-cost correction journals."""

WORKFLOW = "linked_purchase_cost"


def managed(operation: dict | None) -> bool:
    return bool(operation and operation.get("workflow") == WORKFLOW)
