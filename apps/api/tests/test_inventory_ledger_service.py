from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest
from sqlalchemy import select

from didban.errors import InvalidInputError
from didban.inventory.costing import CostTarget, plan_allocations
from didban.inventory.ledger import (
    LaterStockIssueError,
    PostedMovement,
    StockPosition,
    StockSource,
    change_state,
    complete_transfer,
    post_inbound,
    post_outbound,
    transfer,
)
from didban.persistence.database import transaction
from didban.persistence.inventory_ledger_models import (
    InventoryCostLayer,
    InventoryStockBalance,
)
from didban.persistence.inventory_models import PurchaseReceiptLayer
from didban.persistence.journal_models import Journal
from tests import test_sales_dispatch_posting_api as dispatch_api
from tests.journal_helpers import post_zero_opening
from tests.test_purchase_receipt_posting_api import _approval, _ok
from tests.test_trade_documents_api import TradeDrafts

admin = dispatch_api.admin
drafts = dispatch_api.drafts
books = dispatch_api.books


@dataclass(frozen=True)
class Stock:
    company_id: uuid.UUID
    position: StockPosition
    journal_id: uuid.UUID
    posted_by: uuid.UUID


@pytest.fixture
def stock(books: TradeDrafts) -> Stock:
    post_zero_opening(books)
    first, _ = books.order_lines
    path, receipt, draft = dispatch_api._receipt(
        books, "ledger-service", dispatch_api._ORDER_DATE, (first, "1", "100")
    )
    _ok(books.manager.post(f"{path}/post", json=_approval(draft)))
    company_id = uuid.UUID(books.company)
    with transaction(company_id) as session:
        layer = session.scalars(
            select(PurchaseReceiptLayer).where(
                PurchaseReceiptLayer.company_id == company_id,
                PurchaseReceiptLayer.receipt_id == uuid.UUID(receipt["id"]),
            )
        ).one()
        posted_by = session.scalar(
            select(Journal.posted_by).where(
                Journal.company_id == company_id, Journal.id == layer.journal_id
            )
        )
        assert posted_by is not None
        position = StockPosition(layer.item_id, layer.warehouse_id, layer.branch_id)
    value = Stock(company_id, position, layer.journal_id, posted_by)
    assert _issue(value, dispatch_api._ORDER_DATE, "1").value_irr == Decimal(100)
    assert _balance(value)[:2] == (Decimal(0), Decimal(0))
    return value


def _source(stock: Stock, day: str) -> StockSource:
    return StockSource(
        "ledger_test",
        uuid.uuid4(),
        uuid.uuid4(),
        date.fromisoformat(day),
        stock.journal_id,
        stock.posted_by,
    )


def _receive(stock: Stock, day: str, quantity: str, value: str) -> PostedMovement:
    with transaction(stock.company_id) as session:
        return post_inbound(
            session,
            company_id=stock.company_id,
            kind="purchase_receipt",
            position=stock.position,
            source=_source(stock, day),
            quantity=Decimal(quantity),
            value_irr=Decimal(value),
        )


def _issue(stock: Stock, day: str, quantity: str) -> PostedMovement:
    with transaction(stock.company_id) as session:
        return post_outbound(
            session,
            company_id=stock.company_id,
            kind="sales_issue",
            position=stock.position,
            source=_source(stock, day),
            quantity=Decimal(quantity),
        )


def _balance(stock: Stock) -> tuple[Decimal, Decimal, int]:
    with transaction(stock.company_id) as session:
        balance = session.scalars(
            select(InventoryStockBalance).where(
                InventoryStockBalance.company_id == stock.company_id,
                InventoryStockBalance.item_id == stock.position.item_id,
                InventoryStockBalance.warehouse_id == stock.position.warehouse_id,
                InventoryStockBalance.stock_state == "available",
            )
        ).one()
        return balance.quantity, balance.value_irr, balance.last_posting_sequence


def test_fifo_issues_round_cumulative_layer_cost_and_keep_balances(stock: Stock) -> None:
    older = _receive(stock, "2026-12-13", "3", "100")
    newer = _receive(stock, "2026-12-13", "2", "90")
    assert newer.posting_sequence == older.posting_sequence + 1
    assert _balance(stock) == (Decimal(5), Decimal(190), newer.posting_sequence)
    issues = [_issue(stock, "2026-12-14", "1") for _ in range(3)]
    assert [issue.value_irr for issue in issues] == [Decimal(33), Decimal(34), Decimal(33)]
    spanning = _issue(stock, "2026-12-14", "1.5")
    assert spanning.value_irr == Decimal(68)
    assert _balance(stock) == (Decimal("0.5"), Decimal(22), spanning.posting_sequence)


def test_transfer_preserves_fifo_value_in_transit_and_links_both_movements(
    books: TradeDrafts,
) -> None:
    post_zero_opening(books)
    first, _ = books.order_lines
    path, _, draft = dispatch_api._receipt(
        books, "transfer-stock", dispatch_api._ORDER_DATE, (first, "2", "200")
    )
    _ok(books.manager.post(f"{path}/post", json=_approval(draft)))
    company_id = UUID(books.company)
    with transaction(company_id) as session:
        layer = session.scalar(
            select(PurchaseReceiptLayer).where(PurchaseReceiptLayer.company_id == company_id)
        )
        assert layer is not None
        source = StockPosition(layer.item_id, layer.warehouse_id, layer.branch_id)
        destination = StockPosition(layer.item_id, UUID(books.annex), layer.branch_id)
        posted_by = session.scalar(select(Journal.posted_by).where(Journal.id == layer.journal_id))
        outgoing, incoming = transfer(
            session,
            company_id=company_id,
            source=source,
            destination=destination,
            document=StockSource(
                "ledger_test",
                uuid.uuid4(),
                uuid.uuid4(),
                date.fromisoformat(dispatch_api._DISPATCH_DATE),
                layer.journal_id,
                posted_by,
            ),
            quantity=Decimal(1),
        )
        assert outgoing.value_irr == incoming.value_irr == Decimal(100)
        assert incoming.movement_id


def test_complete_transfer_moves_in_transit_stock_to_available_destination(
    books: TradeDrafts,
) -> None:
    post_zero_opening(books)
    first, _ = books.order_lines
    path, _, draft = dispatch_api._receipt(
        books, "complete-transfer-stock", dispatch_api._ORDER_DATE, (first, "2", "200")
    )
    _ok(books.manager.post(f"{path}/post", json=_approval(draft)))
    company_id = UUID(books.company)
    with transaction(company_id) as session:
        layer = session.scalar(
            select(PurchaseReceiptLayer).where(PurchaseReceiptLayer.company_id == company_id)
        )
        assert layer
        source = StockPosition(layer.item_id, layer.warehouse_id, layer.branch_id)
        destination = StockPosition(layer.item_id, UUID(books.annex), layer.branch_id)
        document = StockSource(
            "ledger_test",
            uuid.uuid4(),
            uuid.uuid4(),
            date.fromisoformat(dispatch_api._DISPATCH_DATE),
            layer.journal_id,
            session.scalar(select(Journal.posted_by).where(Journal.id == layer.journal_id)),
        )
        transfer(
            session,
            company_id=company_id,
            source=source,
            destination=destination,
            document=document,
            quantity=Decimal(1),
        )
        out, inc = complete_transfer(
            session,
            company_id=company_id,
            transit=StockPosition(
                layer.item_id, UUID(books.annex), layer.branch_id, None, "in_transit"
            ),
            destination=destination,
            document=document,
            quantity=Decimal(1),
        )
        assert out.value_irr == inc.value_irr == Decimal(100)


def test_late_purchase_cost_splits_between_remaining_and_consumed_stock(stock: Stock) -> None:
    movement = _receive(stock, "2026-12-14", "2", "100")
    _issue(stock, "2026-12-15", "1")
    with transaction(stock.company_id) as session:
        layer = session.scalar(
            select(InventoryCostLayer).where(InventoryCostLayer.movement_id == movement.movement_id)
        )
        assert layer
        allocations = plan_allocations(
            session,
            company_id=stock.company_id,
            basis="value",
            amount_irr=Decimal(20),
            cost_date=date(2026, 12, 16),
            targets=(CostTarget(layer.id, movement.movement_id),),
        )
        assert allocations[0].remaining_share_irr == Decimal(10)


def test_entries_before_a_later_issue_are_rejected(stock: Stock) -> None:
    _receive(stock, "2026-12-13", "2", "10")
    later = _issue(stock, "2026-12-15", "1")
    with pytest.raises(LaterStockIssueError) as blocked:
        _receive(stock, "2026-12-14", "1", "5")
    assert blocked.value.document_date == date(2026, 12, 15)
    assert later.movement_id


def test_invalid_quantities_and_missing_stock_post_nothing(stock: Stock) -> None:
    with pytest.raises(InvalidInputError):
        _receive(stock, "2026-12-13", "1.0000001", "5")
    with pytest.raises(InvalidInputError):
        _receive(stock, "2026-12-13", "1", "5.5")
    _receive(stock, "2026-12-14", "1", "5")
    with pytest.raises(InvalidInputError):
        _issue(stock, "2026-12-13", "1")


def test_quarantine_and_release_preserve_quantity_value_and_counterpart(stock: Stock) -> None:
    _receive(stock, "2026-12-14", "2", "100")
    with transaction(stock.company_id) as session:
        q_out, q_in = change_state(
            session,
            company_id=stock.company_id,
            item_id=stock.position.item_id,
            warehouse_id=stock.position.warehouse_id,
            branch_id=stock.position.branch_id,
            lot_id=None,
            from_state="available",
            to_state="quarantined",
            source=_source(stock, "2026-12-15"),
            quantity=Decimal(1),
        )
        r_out, r_in = change_state(
            session,
            company_id=stock.company_id,
            item_id=stock.position.item_id,
            warehouse_id=stock.position.warehouse_id,
            branch_id=stock.position.branch_id,
            lot_id=None,
            from_state="quarantined",
            to_state="available",
            source=_source(stock, "2026-12-16"),
            quantity=Decimal(1),
        )
        assert q_out.value_irr == q_in.value_irr == Decimal(50)
        assert r_out.value_irr == r_in.value_irr == Decimal(50)
    assert _balance(stock)[:2] == (Decimal(2), Decimal(100))
