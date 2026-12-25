"""Migration 0022 rebuilds posted receipt and dispatch stock in the shared ledger exactly.

Posted workflows fill the existing receipt-layer and dispatch-allocation tables. Each
check reruns the backfill and verification section of 0022 in an owner transaction
that is rolled back, so the migrated schema and other tests are unaffected.
"""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import ProgrammingError

from didban.persistence.migrator import MIGRATIONS_DIR
from tests import test_sales_dispatch_posting_api as dispatch_api
from tests.journal_helpers import post_zero_opening
from tests.test_purchase_receipt_posting_api import _approval, _ok
from tests.test_trade_documents_api import TradeDrafts

admin = dispatch_api.admin
drafts = dispatch_api.drafts
books = dispatch_api.books
sales_books = dispatch_api.sales_books

# Lift FORCE on the ledger tables for the owner and empty them in dependency order.
_RESET_LEDGER = """
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'inventory_layer_consumptions', 'inventory_adjustment_consumptions',
        'inventory_layer_adjustments', 'inventory_cost_layers', 'inventory_stock_balances',
        'inventory_reservations', 'inventory_valuation_allowances', 'inventory_movements',
        'inventory_posting_counters', 'inventory_item_barcodes', 'inventory_unit_conversions',
        'inventory_lots', 'inventory_item_profiles'
    ] LOOP
        EXECUTE format('ALTER TABLE %I NO FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('DELETE FROM %I', t);
    END LOOP;
END $$;
"""


def _backfill_sql() -> str:
    sql = (MIGRATIONS_DIR / "0022_inventory_ledger.sql").read_text("utf-8")
    start = sql.index("-- Backfill ")
    end = sql.index("-- Company isolation ")
    return sql[start:end]


def _rerun_backfill(conn: Connection) -> None:
    conn.exec_driver_sql(_RESET_LEDGER, execution_options={"no_parameters": True})
    conn.exec_driver_sql(_backfill_sql(), execution_options={"no_parameters": True})


def _post_history(books: TradeDrafts) -> dict[str, UUID]:
    post_zero_opening(books)
    manager = books.manager
    first, second = books.order_lines
    newer_path, newer, newer_draft = dispatch_api._receipt(
        books, "ledger-newer", dispatch_api._LATER_RECEIPT_DATE, (first, "1.5", "450")
    )
    _ok(manager.post(f"{newer_path}/post", json=_approval(newer_draft)))
    older_path, older, older_draft = dispatch_api._receipt(
        books, "ledger-older", dispatch_api._ORDER_DATE, (first, "0.5", "50"), (second, "1", "200")
    )
    _ok(manager.post(f"{older_path}/post", json=_approval(older_draft)))

    documents, order_line, _ = dispatch_api._sale_order(books, "ledger-sale", "2.5")
    lines: dict[str, UUID] = {
        "older_a": UUID(older["lines"][0]["id"]),
        "older_b": UUID(older["lines"][1]["id"]),
        "newer": UUID(newer["lines"][0]["id"]),
    }
    for name, quantity in (("dispatch", "2"), ("followup", "0.25")):
        path, movement = dispatch_api._dispatch(
            books, documents, order_line, quantity, f"ledger-{name}"
        )
        draft = _ok(manager.put(path, json=dispatch_api._evidence()))
        _ok(manager.post(f"{path}/post", json=_approval(draft)))
        lines[name] = UUID(movement["lines"][0]["id"])
    return lines


def test_backfill_reproduces_posted_fifo_stock(
    sales_books: TradeDrafts, owner_engine: Engine
) -> None:
    lines = _post_history(sales_books)
    company = UUID(sales_books.company)
    with owner_engine.connect() as conn:
        transaction = conn.begin()
        try:
            _rerun_backfill(conn)
            movements = conn.execute(
                text(
                    "SELECT posting_sequence, movement_kind, direction, source_line_id,"
                    " quantity, value_irr, journal_id IS NOT NULL, profile_version"
                    " FROM inventory_movements WHERE company_id = :c ORDER BY posting_sequence"
                ),
                {"c": company},
            ).all()
            assert [tuple(row) for row in movements] == [
                (
                    1,
                    "purchase_receipt",
                    "in",
                    lines["older_a"],
                    Decimal("0.5"),
                    Decimal(50),
                    True,
                    1,
                ),
                (
                    2,
                    "purchase_receipt",
                    "in",
                    lines["older_b"],
                    Decimal("1"),
                    Decimal(200),
                    True,
                    1,
                ),
                (
                    3,
                    "purchase_receipt",
                    "in",
                    lines["newer"],
                    Decimal("1.5"),
                    Decimal(450),
                    True,
                    1,
                ),
                (4, "sales_issue", "out", lines["dispatch"], Decimal("2"), Decimal(400), True, 1),
                (5, "sales_issue", "out", lines["followup"], Decimal("0.25"), Decimal(75), True, 1),
            ]

            layers = conn.execute(
                text(
                    "SELECT movement.source_line_id, layer.posting_sequence, layer.quantity,"
                    " layer.value_irr, layer.stock_state"
                    " FROM inventory_cost_layers AS layer JOIN inventory_movements AS movement"
                    " ON movement.company_id = layer.company_id"
                    " AND movement.id = layer.movement_id"
                    " WHERE layer.company_id = :c"
                    " ORDER BY layer.received_on, layer.posting_sequence"
                ),
                {"c": company},
            ).all()
            assert [tuple(row) for row in layers] == [
                (lines["older_a"], 1, Decimal("0.5"), Decimal(50), "available"),
                (lines["older_b"], 2, Decimal("1"), Decimal(200), "available"),
                (lines["newer"], 3, Decimal("1.5"), Decimal(450), "available"),
            ]

            consumptions = conn.execute(
                text(
                    "SELECT issue.source_line_id, receipt.source_line_id,"
                    " used.quantity, used.value_irr"
                    " FROM inventory_layer_consumptions AS used"
                    " JOIN inventory_movements AS issue"
                    " ON issue.company_id = used.company_id AND issue.id = used.movement_id"
                    " JOIN inventory_cost_layers AS layer"
                    " ON layer.company_id = used.company_id AND layer.id = used.layer_id"
                    " JOIN inventory_movements AS receipt"
                    " ON receipt.company_id = layer.company_id AND receipt.id = layer.movement_id"
                    " WHERE used.company_id = :c"
                ),
                {"c": company},
            ).all()
            assert {(row[0], row[1]): (row[2], row[3]) for row in consumptions} == {
                (lines["dispatch"], lines["older_a"]): (Decimal("0.5"), Decimal(50)),
                (lines["dispatch"], lines["older_b"]): (Decimal("1"), Decimal(200)),
                (lines["dispatch"], lines["newer"]): (Decimal("0.5"), Decimal(150)),
                (lines["followup"], lines["newer"]): (Decimal("0.25"), Decimal(75)),
            }

            balances = conn.execute(
                text(
                    "SELECT warehouse_id, lot_id, stock_state, ownership, quantity, value_irr,"
                    " last_posting_sequence FROM inventory_stock_balances WHERE company_id = :c"
                ),
                {"c": company},
            ).all()
            assert [tuple(row) for row in balances] == [
                (
                    UUID(sales_books.warehouse),
                    None,
                    "available",
                    "owned",
                    Decimal("0.75"),
                    Decimal(225),
                    5,
                )
            ]
            assert (
                conn.execute(
                    text(
                        "SELECT last_sequence FROM inventory_posting_counters WHERE company_id = :c"
                    ),
                    {"c": company},
                ).scalar_one()
                == 5
            )

            profiles = conn.execute(
                text(
                    "SELECT profile.version, profile.base_unit = item.unit, profile.quantity_scale,"
                    " profile.valuation_method, profile.tracks_lots"
                    " FROM inventory_item_profiles AS profile JOIN master_data_records AS item"
                    " ON item.company_id = profile.company_id AND item.id = profile.item_id"
                    " WHERE profile.company_id = :c"
                ),
                {"c": company},
            ).all()
            assert profiles and {tuple(row) for row in profiles} == {(1, True, 6, "fifo", False)}

            forced = conn.execute(
                text(
                    "SELECT count(*) FROM pg_class WHERE relnamespace = 'public'::regnamespace"
                    " AND relname IN"
                    " ('journals', 'purchase_receipt_layers', 'sales_dispatch_allocations')"
                    " AND relforcerowsecurity"
                )
            ).scalar_one()
            assert forced == 3
        finally:
            transaction.rollback()


def test_backfill_stops_when_history_disagrees(
    sales_books: TradeDrafts, owner_engine: Engine
) -> None:
    lines = _post_history(sales_books)
    with owner_engine.connect() as conn:
        transaction = conn.begin()
        try:
            conn.execute(
                text("SELECT set_config('didban.company_id', :c, true)"), {"c": sales_books.company}
            )
            changed = conn.execute(
                text(
                    "UPDATE sales_dispatch_allocations SET cost_irr = cost_irr + 1"
                    " WHERE dispatch_line_id = :line AND receipt_line_id = :layer"
                ),
                {"line": lines["followup"], "layer": lines["newer"]},
            )
            assert changed.rowcount == 1
            with pytest.raises(ProgrammingError, match="0022: 1 issues do not match"):
                _rerun_backfill(conn)
        finally:
            transaction.rollback()
