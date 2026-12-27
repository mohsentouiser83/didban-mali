"""Posted acquisition evidence and exact period depreciation for fixed assets."""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import date

from didban.access import service
from didban.company.jalali import new_year
from didban.fixed_assets import reconciliation, schedule
from didban.http.security import SESSION_COOKIE
from didban.persistence.database import transaction
from tests.journal_helpers import post_zero_opening
from tests.test_journals_api import (
    _OPENING_DATE,
    _PERIOD,
    Books,
    _create_journal,
    _created,
    _ok,
    _post,
    books,
)
from tests.test_trade_documents_api import _reject

__all__ = ["books"]


def _reconcile(books: Books, on: str) -> dict:
    with transaction(consistent_snapshot=True) as session:
        actor = service.resolve_session(session, books.manager.cookies[SESSION_COOKIE])
        assert actor is not None
        access = service.load_access(session, actor, uuid.UUID(books.base.split("/")[-1]))
        return asdict(reconciliation.reconciliation(session, access, date.fromisoformat(on)))


def _category(books: Books) -> dict:
    return _created(
        books.manager.post(
            f"{books.base}/fixed-assets/categories",
            json={
                "code": "EQ",
                "name": "Equipment",
                "cost_account_id": books.chart["20104"],
                "accumulated_account_id": books.chart["20203"],
                "expense_account_id": books.chart["80206"],
            },
        )
    )


def _source(books: Books, key: str, *, opening: bool = False) -> dict:
    journal = books.draft(key, "10000", opening=opening)
    journal["lines"] = [
        {
            "account_id": books.chart["20104"],
            "side": "debit",
            "amount": "10000",
            "unit": "rial",
        }
    ]
    if opening:
        journal["lines"].extend(
            [
                {
                    "account_id": books.chart["20203"],
                    "side": "credit",
                    "amount": "2000",
                    "unit": "rial",
                },
                {
                    "account_id": books.chart["50402"],
                    "side": "credit",
                    "amount": "8000",
                    "unit": "rial",
                },
            ]
        )
    else:
        journal["lines"].append(
            {
                "account_id": books.chart["10101"],
                "side": "credit",
                "amount": "10000",
                "unit": "rial",
                "detail1_id": books.cash_box_id,
            }
        )
    created = _created(_create_journal(books.manager, books.base, journal))
    return _ok(_post(books, created))


def _asset_input(category: dict, source: dict, *, basis: str = "acquired") -> dict:
    return {
        "code": "EQ-1",
        "name": "Equipment",
        "category_id": category["id"],
        "location": "Main floor",
        "custodian": "Facilities",
        "acquired_on": source["document_date"],
        "basis": basis,
        "source_journal_id": source["id"],
        "cost_position": 1,
        "cost_irr": "10000",
        "evidence": "Approved asset receipt",
    }


def _commission(books: Books, path: str, day: str, days: int) -> dict:
    return _created(
        books.manager.post(
            f"{path}/commission",
            json={
                "in_service_on": day,
                "method": "straight_line",
                "life_days": days,
                "residual_irr": "1000",
                "evidence": "Approved in-service certificate and useful life",
            },
        )
    )


def _approval(draft: dict) -> dict:
    return {key: draft["journal"][key] for key in ("version", "digest")}


def _impairment_account(books: Books) -> str:
    return _created(books.manager.post(f"{books.base}/chart-of-accounts/accounts", json={
        "code": "20204", "level": "subsidiary", "parent_id": books.chart["202"],
        "title": "Equipment impairment allowance", "normal_balance": "credit",
    }))["id"]


def _post_impairment(books: Books, path: str, review: dict) -> dict:
    detail = f"{path}/{review['journal']['id']}"
    assert _ok(books.manager.get(detail)) == review
    result = _ok(books.manager.post(f"{detail}/post", json=_approval(review)))
    assert _ok(books.manager.post(f"{detail}/post", json=_approval(review))) == result
    return result


def _assert_asset_posting(books: Books, draft: dict, module: str, asset_id: str) -> None:
    journal = draft["journal"]
    summary = next(
        row for row in _ok(books.manager.get(f"{books.base}/journals/summaries"))
        if row["id"] == journal["id"]
    )
    assert summary["can_post"] and journal["can_post"]
    assert summary["asset_posting"] == journal["asset_posting"] == {
        "module": module, "asset_id": asset_id,
        "fiscal_year": draft.get("quote", {}).get("fiscal_year"),
        "month": draft.get("quote", {}).get("month"),
    }
    assert (summary["version"], summary["digest"]) == (journal["version"], journal["digest"])
    owner = _ok(books.owner.get(f"{books.base}/journals/{journal['id']}"))
    assert not owner["can_post"] and owner["asset_posting"] is None


def test_asset_impairment_rebases_monthly_depreciation_and_reversal_caps_recovery(books: Books):
    post_zero_opening(books)
    manager = books.manager
    root = f"{books.base}/fixed-assets"
    asset = _created(manager.post(root, json=_asset_input(
        _category(books), _source(books, "asset subject to impairment"),
    )))
    path = f"{root}/{asset['id']}"
    _commission(books, path, "2026-04-11", 40)
    assessments = f"{path}/impairments"
    loss = {
        "effective_on": "2026-04-15", "recoverable_irr": "5000", "residual_irr": "1000",
        "contra_account_id": _impairment_account(books), "result_account_id": books.chart["80403"],
        "evidence": "Reviewed equipment valuation", "reason": "Damage and reduced recoverability",
    }
    key = {"Idempotency-Key": "initial-assessment"}
    review = _created(manager.post(assessments, headers=key, json=loss))
    _assert_asset_posting(books, review, "asset_impairment", asset["id"])
    assert (review["carrying_before_irr"], review["change_irr"]) == ("8875", "3875")
    assert _post(books, review["journal"]).status_code == 409
    assert books.owner.post(
        f"{assessments}/{review['journal']['id']}/post", json=_approval(review),
    ).status_code == 403
    assert _ok(manager.get(path))["impairment_irr"] == "0"
    posted_loss = _post_impairment(books, assessments, review)
    assert _created(manager.post(assessments, headers=key, json=loss)) == posted_loss
    position = _ok(manager.get(path))
    assert (position["accumulated_irr"], position["carrying_irr"]) == ("1125", "5000")

    month = f"{path}/depreciation/{_PERIOD}/1"
    depreciation = _ok(manager.put(month, json={"version": None}))
    quote = depreciation["quote"]
    assert (quote["depreciation_irr"], quote["earlier_charge_in_period_irr"]) == ("571", "1125")
    _ok(manager.post(f"{month}/post", json=_approval(depreciation)))
    recovered = _created(manager.post(
        assessments, headers={"Idempotency-Key": "recovery-assessment"},
        json={**loss, "effective_on": "2026-04-25", "recoverable_irr": "8000",
              "reason": "Verified restoration of operating capacity"},
    ))
    assert (recovered["carrying_before_irr"], recovered["carrying_irr"]) == ("3857", "6625")
    assert recovered["change_irr"] == "-2768"
    _post_impairment(books, assessments, recovered)
    assert [row["change_irr"] for row in _ok(manager.get(assessments))] == ["-2768", "3875"]

    reconciled = _reconcile(books, "2026-04-25")
    assert reconciled["differences"] == 0
    assert {line["control"]: line["ledger_irr"] for line in reconciled["accounts"]} == {
        "cost": "10000", "accumulated_depreciation": "2268", "impairment": "1107",
    }
    retirement = f"{path}/retirement"
    drafted = _ok(manager.put(retirement, json={
        "version": None, "retired_on": "2026-05-02",
        "reason": "Retired after failure", "evidence": "Approved disposal record",
    }))
    assert drafted["loss_irr"] == "5275"
    _ok(manager.post(f"{retirement}/post", json=_approval(drafted)))
    report = _reconcile(books, "2026-05-02")
    assert _ok(manager.get(root, params={"scope": "depreciation"})) == []
    assert report["differences"] == 0
    assert all(row["ledger_irr"] == "0" for row in report["accounts"])


def test_fixed_asset_cash_sale_derecognizes_cost_and_posts_the_realized_gain(books: Books) -> None:
    post_zero_opening(books)
    client, base = books.manager, books.base
    category = _category(books)
    asset = _created(client.post(f"{base}/fixed-assets", json=_asset_input(
        category, _source(books, "asset sold for cash"),
    )))
    path = f"{base}/fixed-assets/{asset['id']}/retirement"
    sales = f"{base}/fixed-assets/sales"
    assert _ok(client.get(sales)) == []
    assert [row["asset_id"] for row in _ok(client.get(sales, params={"available": True}))] == [
        asset["id"]
    ]
    draft = _ok(client.put(path, json={
        "version": None, "retired_on": "2026-04-20", "reason": "Asset sold",
        "evidence": "Reviewed sale agreement and receipt", "proceeds_irr": "13000",
        "instrument_kind": "cash_box", "instrument_id": books.cash_box_id,
    }))
    [sale] = _ok(client.get(sales))
    _assert_asset_posting(books, draft, "asset_retirement", asset["id"])
    assert (sale["asset_id"], sale["status"], sale["proceeds_irr"]) == (
        asset["id"], "draft", "13000",
    )
    assert _ok(client.get(sales, params={"available": True})) == []
    approval = _approval(draft)
    posted = _ok(client.post(f"{path}/post", json=approval))
    assert _ok(client.get(sales)) == [{**sale, "status": "posted"}]
    assert _ok(client.post(f"{path}/post", json=approval)) == posted
    assert (posted["proceeds_irr"], posted["gain_irr"], posted["loss_irr"]) == (
        "13000", "3000", "0",
    )
    assert {(line["account_code"], line["side"], line["amount_irr"])
            for line in posted["journal"]["lines"]} == {
        ("10101", "debit", "13000"), ("20104", "credit", "10000"), ("60303", "credit", "3000"),
    }


def test_linked_component_blocks_incomplete_parent_retirement(books: Books) -> None:
    post_zero_opening(books)
    client, base = books.manager, books.base
    category = _category(books)
    parent = _created(client.post(f"{base}/fixed-assets", json=_asset_input(
        category, _source(books, "parent acquisition"),
    )))
    component = _created(client.post(f"{base}/fixed-assets", json={
        **_asset_input(category, _source(books, "capitalized replacement component")),
        "code": "EQ-COMP", "parent_asset_id": parent["id"],
    }))
    assert component["parent_asset_id"] == parent["id"]
    rejected = client.put(f"{base}/fixed-assets/{parent['id']}/retirement", json={
        "version": None, "retired_on": "2026-04-20", "reason": "Asset retirement",
        "evidence": "Reviewed cost schedule",
    })
    assert rejected.status_code == 409


def test_depreciation_starts_at_commissioning_and_posts_exactly_once(books: Books) -> None:
    post_zero_opening(books)
    manager = books.manager
    root = f"{books.base}/fixed-assets"
    source = _source(books, "equipment purchase")
    body = _asset_input(_category(books), source)
    asset = _created(manager.post(root, json=body))
    _reject(manager.post(root, json={**body, "code": "DUP-1"}), "cost_position")
    path = f"{root}/{asset['id']}"
    month_one = f"{path}/depreciation/{_PERIOD}/1"
    month_two = f"{path}/depreciation/{_PERIOD}/2"
    assert manager.get(f"{month_one}/preview").status_code == 422
    assert _ok(manager.get(root, params={"scope": "depreciation"})) == []
    _commission(books, path, "2026-04-11", 14)
    assert _ok(manager.get(root, params={"scope": "depreciation"})) == [asset]
    assert _ok(manager.get(root, params={"scope": "opening"})) == []
    quote = _ok(manager.get(f"{month_one}/preview"))
    assert quote["period_end"] == "2026-04-20"
    assert quote["depreciation_irr"] == "6429"
    assert manager.put(month_two, json={"version": None}).status_code == 409

    monthly = _ok(manager.put(month_one, json={"version": None}))
    _assert_asset_posting(books, monthly, "asset_depreciation", asset["id"])
    assert monthly["quote"] == quote
    assert _post(books, monthly["journal"]).status_code == 409
    approved = _ok(manager.post(f"{month_one}/post", json=_approval(monthly)))
    assert _ok(manager.post(f"{month_one}/post", json=_approval(monthly))) == approved
    assert {
        (line["account_code"], line["side"], line["amount_irr"])
        for line in approved["journal"]["lines"]
    } == {
        ("80206", "debit", "6429"),
        ("20203", "credit", "6429"),
    }

    second = _ok(manager.put(month_two, json={"version": None}))
    assert second["quote"]["depreciation_irr"] == "2571"
    _ok(manager.post(f"{month_two}/post", json=_approval(second)))
    carrying = _ok(manager.get(path))
    assert (carrying["accumulated_irr"], carrying["carrying_irr"]) == ("9000", "1000")
    previous = _ok(manager.get(path, params={"as_of": "2026-04-19"}))
    assert previous["carrying_irr"] == "10000"
    report = _reconcile(books, "2026-05-22")
    assert report["differences"] == 0
    assert {row["control"]: row["ledger_irr"] for row in report["accounts"]} == {
        "cost": "10000",
        "accumulated_depreciation": "9000",
    }
    _source(books, "equipment left out of register")
    diff = _reconcile(books, "2026-05-22")
    assert diff["differences"] == 1
    assert diff["accounts"][0]["difference_irr"] == "-10000"
    assert (
        manager.post(
            f"{books.base}/journals/{source['id']}/corrections",
            json={
                "request_key": "undo recognized cost",
                "version": source["version"],
                "digest": source["digest"],
                "reason": "Correction test",
            },
        ).status_code
        == 409
    )


def test_opening_cost_and_accumulated_lines_can_be_allocated_without_reposting(
    books: Books,
) -> None:
    manager = books.manager
    root = f"{books.base}/fixed-assets"
    source = _source(books, "imported asset opening", opening=True)
    body = {
        **_asset_input(_category(books), source, basis="opening"),
        "acquired_on": "2025-03-25",
        "accumulated_position": 2,
        "opening_accumulated_irr": "2000",
    }
    _reject(
        manager.post(root, json={**body, "opening_accumulated_irr": "2001"}), "accumulated_position"
    )
    asset = _created(manager.post(root, json=body))
    path = f"{root}/{asset['id']}"
    assert _ok(manager.get(root, params={"scope": "opening"})) == [asset]
    opening = _ok(manager.get(path, params={"as_of": _OPENING_DATE}))
    assert (opening["accumulated_irr"], opening["carrying_irr"]) == ("2000", "8000")
    _commission(books, path, "2025-04-01", 100)
    preview = _ok(manager.get(f"{path}/depreciation/{_PERIOD}/1/preview"))
    assert preview["basis_start"] == _OPENING_DATE
    assert preview["depreciation_irr"] == "2170"
    assert preview["ending_carrying_irr"] == "5830"


def test_retirement_without_proceeds_closes_the_register_and_stops_depreciation(
    books: Books,
) -> None:
    post_zero_opening(books)
    manager = books.manager
    root = f"{books.base}/fixed-assets"
    asset = _created(
        manager.post(root, json=_asset_input(_category(books), _source(books, "retired asset")))
    )
    path = f"{root}/{asset['id']}"
    _commission(books, path, "2026-04-11", 90)
    movement = {
        "version": 0,
        "moved_on": "2026-04-12",
        "location": "Workshop",
        "custodian": "Maintenance",
        "evidence": "Approved location handoff",
    }
    relocated = _created(manager.post(f"{path}/custody", json=movement))
    _reject(manager.post(f"{path}/custody", json=movement), "version", status=409)
    before_move = _ok(manager.get(path, params={"as_of": "2026-04-11"}))
    assert before_move["custody"]["location"] == "Main floor"
    assert _ok(manager.get(f"{path}/custody")) == [relocated]
    retirement = f"{path}/retirement"
    draft = _ok(
        manager.put(
            retirement,
            json={
                "version": None,
                "retired_on": "2026-04-20",
                "reason": "Permanent retirement",
                "evidence": "Approved retirement record without proceeds",
            },
        )
    )
    assert _post(books, draft["journal"]).status_code == 409
    approval = _approval(draft)
    posted = _ok(manager.post(f"{retirement}/post", json=approval))
    assert _ok(manager.post(f"{retirement}/post", json=approval)) == posted
    assert {
        (line["account_code"], line["side"], line["amount_irr"])
        for line in posted["journal"]["lines"]
    } == {
        ("80206", "debit", "900"),
        ("20203", "credit", "900"),
        ("20203", "debit", "900"),
        ("80403", "debit", "9100"),
        ("20104", "credit", "10000"),
    }
    retired = _ok(manager.get(path, params={"as_of": "2026-04-20"}))
    assert (retired["retired_on"], retired["carrying_irr"]) == ("2026-04-20", "0")
    assert retired["custody"]["location"] == "Workshop"
    _reject(
        manager.post(
            f"{path}/custody",
            json={**movement, "version": 1, "moved_on": "2026-04-21"},
        ),
        "moved_on",
        status=409,
    )
    previous = _ok(manager.get(path, params={"as_of": "2026-04-19"}))
    assert (previous["retired_on"], previous["carrying_irr"]) == (None, "10000")
    assert (
        manager.put(f"{path}/depreciation/{_PERIOD}/2", json={"version": None}).status_code == 409
    )
    report = _reconcile(books, "2026-04-20")
    assert report["differences"] == 0
    assert all(row["ledger_irr"] == "0" for row in report["accounts"])


def test_group_policies_and_annual_depreciation(books: Books) -> None:
    post_zero_opening(books)
    root = f"{books.base}/fixed-assets"
    manager = books.manager
    category = _category(books)
    assert category["life_days"] is None and category["depreciation_method"] is None
    body = {key: value for key, value in category.items() if key != "id"}
    body.update(code="new", life_days=1095)
    _reject(manager.post(f"{root}/categories", json=body), "depreciation_method")
    _reject(manager.post(f"{root}/categories", json={
        **body, "depreciation_method": "straight_line", "life_days": 0,
    }), "life_days")
    for method, charge in (
        ("straight_line", "140"), ("declining_balance", "155"),
        ("double_declining", "311"), ("sum_of_years", "210"),
    ):
        group = _created(manager.post(f"{root}/categories", json={
            **body, "code": method, "depreciation_method": method,
        }))
        assert group["depreciation_method"] == method and group["life_days"] == 1095
        source = _source(books, method)
        asset = _created(manager.post(root, json={
            **_asset_input(group, source), "code": method,
        }))
        path = f"{root}/{asset['id']}"
        _created(manager.post(f"{path}/commission", json={
            "in_service_on": source["document_date"], "method": method,
            "life_days": 1095, "residual_irr": "1000", "evidence": "Certificate",
        }))
        month = f"{path}/depreciation/{_PERIOD}/1"
        draft = _ok(manager.put(month, json={"version": None}))
        assert draft["quote"]["depreciation_irr"] == charge
        _ok(manager.post(f"{month}/post", json=_approval(draft)))
    assert len(_ok(manager.get(f"{root}/categories"))) == 5


def test_production_evidence_and_exact_approval(books: Books) -> None:
    post_zero_opening(books)
    manager = books.manager
    root = f"{books.base}/fixed-assets"
    source = _source(books, "production")
    asset = _created(manager.post(root, json=_asset_input(_category(books), source)))
    path = f"{root}/{asset['id']}"
    policy = {
        "in_service_on": source["document_date"], "method": "units_of_production",
        "life_days": 365, "residual_irr": "1000", "evidence": "Certificate",
    }
    _reject(manager.post(f"{path}/commission", json=policy), "expected_units")
    _created(manager.post(f"{path}/commission", json={**policy, "expected_units": "100"}))
    first = f"{path}/depreciation/{_PERIOD}/1"
    second = f"{path}/depreciation/{_PERIOD}/2"
    _reject(manager.get(f"{first}/preview"), "month")
    body = {"version": 0, "units": "0", "evidence": "Idle"}
    _reject(manager.put(f"{second}/production", json=body), "month")
    _ok(manager.put(f"{first}/production", json=body))
    assert _ok(manager.get(f"{first}/preview"))["depreciation_irr"] == "0"
    _reject(manager.put(f"{second}/production", json={**body, "units": "101"}), "units")
    output = {"version": 0, "units": "30", "evidence": "Production report"}
    _ok(manager.put(f"{second}/production", json=output))
    draft = _ok(manager.put(second, json={"version": None}))
    assert draft["quote"]["depreciation_irr"] == "2700"
    _ok(manager.put(f"{second}/production", json={**output, "version": 1, "units": "40"}))
    _reject(manager.post(f"{second}/post", json=_approval(draft)), "version", status=409)
    revised = _ok(manager.put(second, json={"version": draft["journal"]["version"]}))
    assert revised["quote"]["depreciation_irr"] == "3600"
    assert revised["quote"]["production_version"] == 2
    _ok(manager.post(f"{second}/post", json=_approval(revised)))
    _reject(manager.put(f"{second}/production", json={**output, "version": 2}), "month", status=409)
    assert _ok(manager.get(path))["carrying_irr"] == "6400"


def test_service_anniversaries_include_leap_day_and_preserve_residual() -> None:
    start = new_year(1403)
    life = (new_year(1406) - start).days
    assert life == 1096
    for method, first, second in (
        ("declining_balance", 3000, 5000),
        ("double_declining", 6000, 8000),
        ("sum_of_years", 4000, 6667),
    ):
        assert schedule.target(method, start, life, 366, 9000, 1000) == first
        assert schedule.target(method, start, life, 731, 9000, 1000) == second
        assert schedule.target(method, start, life, life, 9000, 1000) == 8000
        assert schedule.target(method, start, life, life + 1, 9000, 1000) == 8000
