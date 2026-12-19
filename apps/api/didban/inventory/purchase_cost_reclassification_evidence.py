"""Identity for automatic purchase-cost reclassification journals."""
WORKFLOW = "purchase_cost_reclassification"

def managed(operation: dict | None) -> bool:
    return bool(operation and operation.get("workflow") == WORKFLOW)
