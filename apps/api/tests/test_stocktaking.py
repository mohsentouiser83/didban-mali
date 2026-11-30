from pathlib import Path

from test_api_delivery import scenario


def test_stocktaking_quantity_only_shortage_surplus(tmp_path: Path):
    scenario(
        tmp_path,
        r"""
from datetime import date
from uuid import uuid4

from didban.accounting_models import Account
from didban.inventory_service import add_item, add_warehouse
from didban.warehouse_voucher_service import create_voucher

with transaction() as db:
    manager = db.get(m.User, users["finance_manager"])
    db.add(Account(company_id="company-a", code="10301", name="موجودی کالا"))
    db.flush()
    item_a = add_item(db, "company-a", manager, {"name": "کالای الف"})
    item_b = add_item(db, "company-a", manager, {"name": "کالای ب"})
    item_c = add_item(db, "company-a", manager, {"name": "کالای ج"})
    warehouse = add_warehouse(db, "company-a", manager, {"name": "انبار مرکزی"})

    create_voucher(db, "company-a", manager, "warehouse_receipt", {
        "date": date(2026, 9, 1), "warehouse_id": warehouse["id"],
        "reference": "", "description": "رسید اول",
        "items": [
            {"item_id": item_a["id"], "quantity": 5},
            {"item_id": item_b["id"], "quantity": 5},
        ],
    })

inv_base = base + "/accounting/inventory"
st_base = inv_base + "/stocktaking"
manager_client = client_for("finance_manager")
viewer = client_for("viewer")
outsider = client_for("outsider")

# Permissions & isolation
assert viewer.get(st_base + "/options").json() == {"can_create": False, "warehouses": []}
assert outsider.get(st_base).status_code == 404
assert outsider.get(st_base.replace("company-a", "company-b")).json()["items"] == []

# Sheet shows quantity-only book balances
sheet = manager_client.get(st_base + f"/sheet?warehouse_id={warehouse['id']}&as_of=2026-09-05")
assert sheet.status_code == 200, sheet.text
by_id = {row["item_id"]: row for row in sheet.json()["items"]}
assert by_id[item_a["id"]]["system_quantity"] == 5
assert by_id[item_b["id"]]["system_quantity"] == 5
assert by_id[item_c["id"]]["system_quantity"] == 0
assert "latest_unit_cost_irr" not in by_id[item_a["id"]]

# Reject zero-variance count
no_diff = command(manager_client, "POST", st_base, {
    "date": "2026-09-05", "warehouse_id": warehouse["id"],
    "items": [{"item_id": item_b["id"], "counted_quantity": 5}],
})
assert no_diff.status_code == 409

# Record quantity-only stocktaking: item_a=1 (shortage 4), item_b=5 (match), item_c=2 (surplus 2)
key = str(uuid4())
created = command(manager_client, "POST", st_base, {
    "date": "2026-09-05", "warehouse_id": warehouse["id"],
    "reference": "ST-1405-01", "description": "انبارگردانی پایان شهریور",
    "items": [
        {"item_id": item_a["id"], "counted_quantity": 1},
        {"item_id": item_b["id"], "counted_quantity": 5},
        {"item_id": item_c["id"], "counted_quantity": 2},
    ],
}, key=key)
assert created.status_code == 201, created.text
assert not created.json()["financial_effect"]
assert created.json()["draft"] is None
assert command(manager_client, "POST", st_base, {
    "date": "2026-09-05", "warehouse_id": warehouse["id"],
    "reference": "ST-1405-01", "description": "انبارگردانی پایان شهریور",
    "items": [
        {"item_id": item_a["id"], "counted_quantity": 1},
        {"item_id": item_b["id"], "counted_quantity": 5},
        {"item_id": item_c["id"], "counted_quantity": 2},
    ],
}, key=key).json() == created.json()

sheet_after = {r["item_id"]: r["system_quantity"] for r in manager_client.get(st_base + f"/sheet?warehouse_id={warehouse['id']}").json()["items"]}
assert sheet_after[item_a["id"]] == 1
assert sheet_after[item_b["id"]] == 5
assert sheet_after[item_c["id"]] == 2

listing = manager_client.get(st_base).json()["items"]
assert len(listing) == 1
assert listing[0]["state"] == "posted"
assert listing[0]["counted_item_count"] == 3
assert listing[0]["variance_item_count"] == 2
assert listing[0]["shortage_count"] == 1
assert listing[0]["surplus_count"] == 1
""",
    )
