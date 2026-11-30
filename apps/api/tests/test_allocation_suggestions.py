def test_allocation_suggestions_matches_party_and_amount(tmp_path):
    from test_api_delivery import scenario

    scenario(
        tmp_path,
        r"""
from datetime import date
from sqlalchemy import select
from didban.models import BankMovement, Invoice, ProcessingSession, ResultManifest, SourceFile, SourceRow, User

owner = client_for("owner")

with transaction("company-a") as db:
    actor_id = db.scalar(select(User.id).limit(1))
    session = ProcessingSession(company_id="company-a", actor_id=actor_id, period_id=period_id, state="completed")
    db.add(session)
    db.flush()

    sf = SourceFile(
        company_id="company-a",
        session_id=session.id,
        name="data.csv",
        sha256="0" * 64,
        size=10,
        storage_key="k",
        scan_status="clean",
        row_count=2,
    )
    db.add(sf)
    db.flush()

    r_bank = SourceRow(company_id="company-a", file_id=sf.id, sheet="Sheet1", row_number=1, values={})
    r_inv = SourceRow(company_id="company-a", file_id=sf.id, sheet="Sheet1", row_number=2, values={})
    db.add_all([r_bank, r_inv])
    db.flush()

    db.add(
        ResultManifest(
            company_id="company-a",
            session_id=session.id,
            period_id=period_id,
            digest="d",
            selection={"row_ids": [r_bank.id, r_inv.id]},
            metrics=[],
            details={},
        )
    )
    db.add(
        BankMovement(
            company_id="company-a",
            session_id=session.id,
            source_row_id=r_bank.id,
            account="1010",
            date=date(2026, 11, 10),
            amount="2500000",
            original_unit="IRR",
            original_amount="2500000",
            reference="BNK-77",
            party_id="p-1",
            kind="movement",
        )
    )
    db.add(
        Invoice(
            company_id="company-a",
            session_id=session.id,
            source_row_id=r_inv.id,
            reference="INV-77",
            party_id="p-1",
            date=date(2026, 11, 8),
            amount="2500000",
            original_unit="IRR",
            original_amount="2500000",
            direction="sales",
        )
    )

res = owner.get(base + "/allocations/suggestions")
assert res.status_code == 200, res.text
items = res.json()["items"]
assert len(items) == 1
assert items[0]["direction"] == "received"
assert items[0]["suggested_amount"] == "2500000"
assert items[0]["confidence"] == 95
""",
    )
