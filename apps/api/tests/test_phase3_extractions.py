"""Phase 3 characterization tests for extracted domain modules."""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from didban import (
    commercial_doc_math,
    commercial_doc_service,
    db,
    db_security,
    treasury_chequebook_service,
    treasury_service,
)
from didban.errors import DomainError


def test_db_security_reexports_match_db_module():
    assert db.IMMUTABLE is db_security.IMMUTABLE
    assert db.resolve_immutable_tables is db_security.resolve_immutable_tables
    assert db.postgres_security_statements is db_security.postgres_security_statements
    assert db.native_invoice_source_guards is db_security.native_invoice_source_guards
    assert db.install_missing_money_constraints is db_security.install_missing_money_constraints


def test_commercial_doc_math_d24_d27_largest_remainder_characterization():
    assert commercial_doc_service.allocate_invoice_discount is commercial_doc_math.allocate_invoice_discount
    # Equal lines with remainder 1 -> tie breaks by earlier line index (D27)
    shares = commercial_doc_math.allocate_invoice_discount(
        [Decimal("100"), Decimal("100"), Decimal("100")], Decimal("10")
    )
    assert shares == [Decimal("4"), Decimal("3"), Decimal("3")]
    assert sum(shares) == Decimal("10")

    with pytest.raises(DomainError, match="تخفیف کل نمی‌تواند از جمع خالص ردیف‌ها بیشتر باشد"):
        commercial_doc_math.allocate_invoice_discount([Decimal("100")], Decimal("101"))


def test_commercial_doc_math_d30_fifo_and_proportional_return_characterization():
    layers = [
        {"journal_id": "j1", "quantity": 3, "unit_cost_irr": "1000"},
        {"journal_id": "j2", "quantity": 5, "unit_cost_irr": "1200"},
    ]
    prior: dict[str, int] = {"j1": 2}
    restored, cost = commercial_doc_math._restore_fifo_layers(layers, 3, prior)
    assert restored == [
        {"journal_id": "j1", "quantity": 1, "unit_cost_irr": "1000"},
        {"journal_id": "j2", "quantity": 2, "unit_cost_irr": "1200"},
    ]
    assert cost == Decimal("3400")

    line = SimpleNamespace(quantity=3, net_amount_irr="100")
    first_ret = commercial_doc_math._proportional_return_net(line, 1, 0, Decimal("0"))
    second_ret = commercial_doc_math._proportional_return_net(line, 2, 1, first_ret)
    assert first_ret == Decimal("33")
    assert second_ret == Decimal("67")
    assert first_ret + second_ret == Decimal("100")


def test_treasury_chequebook_service_reexports():
    assert treasury_service.list_chequebooks is treasury_chequebook_service.list_chequebooks
    assert treasury_service.create_chequebook is treasury_chequebook_service.create_chequebook
    assert treasury_service.update_chequebook is treasury_chequebook_service.update_chequebook
    assert treasury_chequebook_service._normalize_cheque_number("۱۲۳۴۵", "شماره") == "12345"
