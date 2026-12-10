"""Reference operations create exact drafts, never imported or final journal effects."""

import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select
from test_accounting import workspace as workspace

from didban import models as m
from didban.accounting_models import Account, Draft
from didban.errors import DomainError
from didban.operation_models import OperationDraft
from didban.operation_service import build, create


def test_reference_j01_to_j08_exact_template_lines(workspace):
    db = workspace
    db.add(m.CompanyModule(company_id="c", key="employees", enabled=True))
    ref = json.loads((Path(__file__).parents[3] / "docs/validation/accounting-v1/reference.json").read_text())
    for alias in ref["account_aliases"]:
        db.add(Account(company_id="c", code=alias["alias"], name=alias["label_fa"]))
    db.flush()
    accounts = {a.code: a.id for a in db.scalars(select(Account).where(Account.company_id == "c"))}
    cases = [
        ("sale_service", {"amount": "1000"}),
        ("purchase_service", {"amount": "400"}),
        ("receipt", {"amount": "600"}),
        ("payment", {"amount": "250"}),
        ("expense", {"amount": "12"}),
        ("transfer", {"amount": "200", "fee": "2"}),
        (
            "payroll",
            {
                "gross": "1000",
                "employee_insurance": "70",
                "employer_insurance": "230",
                "payroll_tax": "50",
                "other_deductions": "20",
                "net_pay": "860",
            },
        ),
        ("payroll_payment", {"amount": "860"}),
    ]
    from didban.operation_service import catalogue

    for index, (kind, amounts) in enumerate(cases):
        spec = next(item for item in catalogue()["items"] if item["kind"] == kind)
        mapping = {role["key"]: accounts[role["key"]] for role in spec["roles"] if not role.get("optional")}
        # J05 names the specific expense; template uses any explicit expense account.
        if kind == "expense":
            mapping["service_expense"] = accounts["internet_expense"]
        result = create(
            db,
            "c",
            db.get(m.User, "advisor"),
            dict(
                kind=kind,
                period_id="p",
                date=date(2026, 11, 2),
                description=kind,
                source_reference=kind,
                unit="TOMAN" if index == 4 else "IRR",
                party_id="party",
                accounts=mapping,
                amounts=amounts,
                cheque_event_id=None,
            ),
        )
        rows = result["draft"]["lines"]
        expected = ref["journal_cases"][index]["lines"]
        actual = [
            (
                next(code for code, identifier in accounts.items() if identifier == line["account_id"]),
                line["debit"],
                line["credit"],
            )
            for line in rows
        ]
        assert sorted(actual) == sorted([(line["account"], line["debit"], line["credit"]) for line in expected])
        assert result["financial_effect"] is False
    assert len(list(db.scalars(select(OperationDraft)))) == 8
    assert len(list(db.scalars(select(Draft)))) == 8
    assert db.scalar(select(m.JournalLine.id)) is None
    assert db.scalar(select(m.Settlement.id)) is None


@pytest.mark.parametrize(
    "patch",
    [
        {"amounts": {"amount": "NaN"}},
        {"amounts": {"amount": "-1"}},
        {"amounts": {"amount": "0"}},
        {"accounts": {"trade_receivable": "a", "service_revenue": "a"}},
    ],
)
def test_bad_amounts_and_same_account_rejected(patch):
    with pytest.raises((DomainError, ValueError)):
        build(
            dict(
                kind="sale_service",
                party_id="p",
                accounts={"trade_receivable": "a", "service_revenue": "b"},
                amounts={"amount": "1"},
            )
            | patch
        )


def test_payroll_net_and_transfer_fee_validation():
    with pytest.raises(DomainError):
        build(
            dict(
                kind="payroll",
                party_id="p",
                accounts={},
                amounts={
                    "gross": "1000",
                    "employee_insurance": "70",
                    "employer_insurance": "230",
                    "payroll_tax": "50",
                    "other_deductions": "20",
                    "net_pay": "900",
                },
            )
        )
    lines = build(
        dict(
            kind="transfer",
            party_id="",
            accounts={"bank_b": "b", "bank_a": "a"},
            amounts={"amount": "9007199254740993", "fee": "0"},
        )
    )
    assert lines[0]["debit"] == "9007199254740993" and lines[1]["credit"] == "9007199254740993"


def test_http_operation_replay_scoped_authority_and_immutable_origin(tmp_path):
    from test_api_delivery import scenario

    scenario(
        tmp_path,
        r"""
from didban.accounting_models import Account,Draft
from didban.operation_models import OperationDraft
with transaction('company-a') as db:
    db.add_all([Account(id='ar',company_id='company-a',code='001',name='مطالبات'),Account(id='rev',company_id='company-a',code='002',name='درآمد')])
owner=client_for('owner');viewer=client_for('viewer');outsider=client_for('outsider')
path=base+'/accounting/operations'
body={'kind':'sale_service','period_id':period_id,'date':'2026-09-01','description':'فروش','source_reference':'INV-001','unit':'TOMAN','party_id':'client','accounts':{'trade_receivable':'ar','service_revenue':'rev'},'amounts':{'amount':'120'}}
assert command(viewer,'POST',path,body).status_code==403
assert command(outsider,'POST',path,body).status_code==404
key=str(uuid4());result=command(owner,'POST',path,body,key=key)
assert result.status_code==201,result.text
assert result.json()['draft']['lines'][0]['debit']=='1200'
assert command(owner,'POST',path,body,key=key).json()==result.json()
second=command(owner,'POST',path,{k:v for k,v in body.items() if k!='source_reference'})
assert second.status_code==201,second.text
assert second.json()['source_reference'] != result.json()['source_reference']
assert result.json()['source_reference'] != 'INV-001'
with transaction('company-a') as db:
    assert len(list(db.scalars(select(OperationDraft))))==2
    assert len(list(db.scalars(select(Draft))))==2
    assert db.scalar(select(m.JournalLine.id)) is None
try:
    with transaction('company-a') as db:db.execute(update(OperationDraft).values(kind='expense'))
except IntegrityError:pass
else:raise AssertionError('Operation evidence must remain immutable')
""",
    )


def test_cheque_event_draft_requires_posted_origin_and_rejects_reuse(tmp_path):
    from test_api_delivery import scenario

    scenario(
        tmp_path,
        r"""
from didban.accounting_models import Account
from didban.accounting_setup_models import CompanyAccountingSetup
from didban.posting_models import NativeJournal
owner=client_for('owner');manager=client_for('finance_manager')
with transaction('company-a') as db:
    db.add(CompanyAccountingSetup(company_id='company-a',mode='primary'))
    db.add_all([Account(id=key,company_id='company-a',code=key,name=key) for key in ('ar','notes','in_coll','bank')])
cheque=command(owner,'POST',base+'/cheques',{'period_id':period_id,'direction':'received','number':'C1','bank_name':'بانک','bank_account':'drawer','party_id':'customer','amount':'300','unit':'IRR','issue_date':'2026-09-01','due_date':'2026-10-01'}).json()
event=owner.get(base+'/cheques/'+cheque['id']+'/events').json()['items'][0]
body={'kind':'cheque_received','period_id':period_id,'date':'2026-09-01','description':'دریافت چک','source_reference':'C1','unit':'IRR','party_id':'customer','accounts':{'notes_receivable':'notes','trade_receivable':'ar'},'amounts':{'amount':'300'},'cheque_event_id':event['id']}
result=command(owner,'POST',base+'/accounting/operations',body)
assert result.status_code==201,result.text
draft=result.json()['draft'];preview=manager.get(base+'/accounting/drafts/'+draft['id']+'/posting-preview').json()
assert command(manager,'POST',base+'/accounting/postings',{'items':[{key:preview[key] for key in ('draft_id','expected_version','digest')}]}).status_code==201
assert command(owner,'POST',base+'/accounting/operations',body).status_code==409
returned=command(owner,'POST',base+'/cheques/'+cheque['id']+'/actions',{'action':'return','period_id':period_id,'event_date':'2026-09-02','reason':'برگشت'},version=1)
assert returned.status_code==200,returned.text
latest=owner.get(base+'/cheques/'+cheque['id']+'/events').json()['items'][0]
result=command(owner,'POST',base+'/accounting/operations',{**body,'kind':'cheque_received_return','date':'2026-09-02','source_reference':'return','accounts':{'trade_receivable':'ar','notes_receivable':'notes'},'cheque_event_id':latest['id']})
assert result.status_code==201,result.text
draft=result.json()['draft'];preview=manager.get(base+'/accounting/drafts/'+draft['id']+'/posting-preview').json()
assert command(manager,'POST',base+'/accounting/postings',{'items':[{key:preview[key] for key in ('draft_id','expected_version','digest')}]}).status_code==201
with transaction('company-a') as db:
    journals=list(db.scalars(select(NativeJournal)))
    assert len(journals)==2
    assert db.scalar(select(m.Settlement.id)) is None
    assert db.scalar(select(m.JournalLine.id)) is None
""",
    )


def test_transfer_combined_amount_overflow_is_domain_validation():
    with pytest.raises(DomainError) as error:
        build(
            dict(
                kind="transfer",
                party_id="",
                accounts={"bank_a": "a", "bank_b": "b", "bank_fee_expense": "fee"},
                amounts={"amount": "99999999999999999999999999999999", "fee": "1"},
            )
        )
    assert error.value.code == "invalid_amount"


def test_endorsement_keeps_customer_and_creditor_separate_and_pins_reviewed_event(tmp_path):
    from test_api_delivery import scenario

    scenario(
        tmp_path,
        r"""
from didban.accounting_models import Account
from didban.accounting_setup_models import CompanyAccountingSetup
from didban.posting_models import NativeJournal
owner=client_for('owner');manager=client_for('finance_manager')
with transaction('company-a') as db:
    db.add(CompanyAccountingSetup(company_id='company-a',mode='primary'))
    db.add_all([Account(id=key,company_id='company-a',code=key,name=key) for key in ('ar','notes','ap')])
def post(draft):
    view=manager.get(base+'/accounting/drafts/'+draft['id']+'/posting-preview')
    assert view.status_code==200,view.text
    preview=view.json()
    result=command(manager,'POST',base+'/accounting/postings',{'items':[{key:preview[key] for key in ('draft_id','expected_version','digest')}]})
    assert result.status_code==201,result.text
    return result.json()['items'][0]
cheque=command(owner,'POST',base+'/cheques',{'period_id':period_id,'direction':'received','number':'END1','bank_name':'بانک','bank_account':'drawer','party_id':'original-customer','amount':'300','unit':'IRR','issue_date':'2026-09-01','due_date':'2026-10-01'}).json()
event=owner.get(base+'/cheques/'+cheque['id']+'/events').json()['items'][0]
body={'kind':'cheque_received','period_id':period_id,'date':'2026-09-01','description':'دریافت چک','source_reference':'END1','unit':'IRR','party_id':'original-customer','accounts':{'notes_receivable':'notes','trade_receivable':'ar'},'amounts':{'amount':'300'},'cheque_event_id':event['id']}
created=command(owner,'POST',base+'/accounting/operations',body);assert created.status_code==201,created.text
post(created.json()['draft'])
act=command(owner,'POST',base+'/cheques/'+cheque['id']+'/actions',{'action':'endorse','period_id':period_id,'event_date':'2026-09-02','reason':'واگذاری بابت بدهی','endorsed_to':'creditor-one'},version=1)
assert act.status_code==200,act.text
first=owner.get(base+'/cheques/'+cheque['id']+'/events').json()['items'][0]
body={**body,'kind':'cheque_endorsed','date':'2026-09-02','source_reference':'endorsement','accounts':{'trade_payable':'ap','notes_receivable':'notes'},'amounts':{'amount':'300.000000'},'cheque_event_id':first['id'],'endorsee_party_id':'wrong-creditor'}
assert command(owner,'POST',base+'/accounting/operations',body).status_code==409
created=command(owner,'POST',base+'/accounting/operations',{**body,'endorsee_party_id':'creditor-one'})
assert created.status_code==201,created.text
draft=created.json()['draft']
assert draft['lines'][0]['party_id']=='creditor-one' and draft['lines'][1]['party_id']=='original-customer'
# Later lifecycle changes must not rewrite the already reviewed immutable origin.
assert command(owner,'POST',base+'/cheques/'+cheque['id']+'/actions',{'action':'return','period_id':period_id,'event_date':'2026-09-03','reason':'بازگشت از دارنده'},version=2).status_code==200
assert command(owner,'POST',base+'/cheques/'+cheque['id']+'/actions',{'action':'endorse','period_id':period_id,'event_date':'2026-09-04','reason':'واگذاری تازه','endorsed_to':'creditor-two'},version=3).status_code==200
options=owner.get(base+'/accounting/operations/cheque-options',params={'kind':'cheque_endorsed'})
assert options.status_code==200,options.text
items=options.json()['items']
assert next(row for row in items if row['id']==first['id'])['endorsee_party_id'] is None
assert items[0]['endorsee_party_id']=='creditor-two'
journal=post(draft)
assert journal['snapshot']['lines'][0]['party_id']=='creditor-one'
assert journal['snapshot']['lines'][1]['party_id']=='original-customer'
""",
    )


def test_cheque_posting_rejects_bank_proof_removed_by_new_manifest(tmp_path):
    from test_api_delivery import scenario

    scenario(
        tmp_path,
        r"""
from didban.accounting_models import Account
from didban.accounting_setup_models import CompanyAccountingSetup
from didban.posting_models import NativeJournal
owner=client_for('owner');manager=client_for('finance_manager')
with transaction('company-a') as db:
    db.add(CompanyAccountingSetup(company_id='company-a',mode='primary'))
    db.add_all([Account(id=key,company_id='company-a',code=key,name=key) for key in ('ar','notes','in_coll','bank')])
    db.add(m.SourceFile(id='bank-file',company_id='company-a',session_id=source_session,name='bank.csv',sha256='x',size=1,storage_key='unused',row_count=1,scan_status='test'));db.flush()
    db.add(m.SourceRow(id='bank-row',company_id='company-a',file_id='bank-file',sheet='bank',row_number=2,values={'amount':'300'}));db.flush()
    db.add(m.BankMovement(id='bank-proof',company_id='company-a',source_row_id='bank-row',session_id=source_session,original_unit='IRR',original_amount='300',account='real-bank',date=date(2026,9,2),amount='300',reference='REAL',kind='movement',party_id='customer'));db.flush()
    db.add(m.ProcessingSession(id='bank-source',company_id='company-a',period_id=period_id,actor_id=users['owner'],state='completed'));db.flush()
    db.add(m.ResultManifest(company_id='company-a',session_id='bank-source',period_id=period_id,digest='bank-valid',selection={'row_ids':['bank-row']},metrics=[],details={}))
cheque=command(owner,'POST',base+'/cheques',{'period_id':period_id,'direction':'received','number':'BANK1','bank_name':'بانک','bank_account':'drawer','party_id':'customer','amount':'300','unit':'IRR','issue_date':'2026-09-01','due_date':'2026-10-01'}).json()
event=owner.get(base+'/cheques/'+cheque['id']+'/events').json()['items'][0]
body={'kind':'cheque_received','period_id':period_id,'date':'2026-09-01','description':'دریافت چک','source_reference':'BANK1','unit':'IRR','party_id':'customer','accounts':{'notes_receivable':'notes','trade_receivable':'ar'},'amounts':{'amount':'300'},'cheque_event_id':event['id']}
created=command(owner,'POST',base+'/accounting/operations',body)
assert created.status_code==201,created.text
draft=created.json()['draft'];preview=manager.get(base+'/accounting/drafts/'+draft['id']+'/posting-preview').json()
assert command(manager,'POST',base+'/accounting/postings',{'items':[{key:preview[key] for key in ('draft_id','expected_version','digest')}]}).status_code==201
deposited=command(owner,'POST',base+'/cheques/'+cheque['id']+'/actions',{'action':'deposit','period_id':period_id,'event_date':'2026-09-02','reason':'واگذاری به بانک'},version=1)
assert deposited.status_code==200,deposited.text
dep_event=owner.get(base+'/cheques/'+cheque['id']+'/events').json()['items'][0]
dep_op=command(owner,'POST',base+'/accounting/operations',{**body,'kind':'cheque_deposited','date':'2026-09-02','source_reference':'deposit','accounts':{'notes_in_collection':'in_coll','notes_receivable':'notes'},'cheque_event_id':dep_event['id']})
assert dep_op.status_code==201,dep_op.text
dep_draft=dep_op.json()['draft'];dep_preview=manager.get(base+'/accounting/drafts/'+dep_draft['id']+'/posting-preview').json()
assert command(manager,'POST',base+'/accounting/postings',{'items':[{key:dep_preview[key] for key in ('draft_id','expected_version','digest')}]}).status_code==201
cleared=command(owner,'POST',base+'/cheques/'+cheque['id']+'/actions',{'action':'clear','period_id':period_id,'event_date':'2026-09-02','reason':'گردش بررسی شد','bank_id':'bank-proof'},version=2)
assert cleared.status_code==200,cleared.text
event=owner.get(base+'/cheques/'+cheque['id']+'/events').json()['items'][0]
created=command(owner,'POST',base+'/accounting/operations',{**body,'kind':'cheque_collected','date':'2026-09-02','source_reference':'clear','accounts':{'bank_a':'bank','notes_in_collection':'in_coll'},'cheque_event_id':event['id']})
assert created.status_code==201,created.text
draft=created.json()['draft'];preview=manager.get(base+'/accounting/drafts/'+draft['id']+'/posting-preview').json()
# Source replacement after review must prevent financial posting of the old bank proof.
with transaction('company-a') as db:
    from didban.operation_service import validate_posting
    from didban.accounting_models import Draft
    # The bank amount is already fully reserved by operational clearance; this
    # check must accept it without attempting a second reservation.
    assert validate_posting(db,'company-a',db.get(Draft,draft['id']))==cheque['id']
with transaction('company-a') as db:
    db.add(m.ProcessingSession(id='new-source',company_id='company-a',period_id=period_id,actor_id=users['owner'],state='completed'));db.flush()
    db.add(m.ResultManifest(company_id='company-a',session_id='new-source',period_id=period_id,digest='bank-removed',selection={'row_ids':[]},metrics=[],details={}))
result=command(manager,'POST',base+'/accounting/postings',{'items':[{key:preview[key] for key in ('draft_id','expected_version','digest')}]})
assert result.status_code==409 and result.json()['code']=='cheque_inactive_bank_evidence',result.text
with transaction('company-a') as db:
    assert len(list(db.scalars(select(NativeJournal))))==2
    assert db.scalar(select(m.JournalLine.id)) is None
""",
    )



def test_legacy_module_setting_does_not_block_operation_or_manual_journal(tmp_path):
    from test_api_delivery import scenario

    scenario(
        tmp_path,
        r"""
from didban.accounting_models import Account
from didban.accounting_setup_models import CompanyAccountingSetup
from didban.posting_models import NativeJournal
owner=client_for('owner');manager=client_for('finance_manager')
with transaction('company-a') as db:
    db.add(CompanyAccountingSetup(company_id='company-a',mode='primary'))
    db.add_all([Account(id=key,company_id='company-a',code=key,name=key) for key in ('ar','rev')])
body={'kind':'sale_service','period_id':period_id,'date':'2026-09-01','description':'فروش','source_reference':'SALE','unit':'IRR','party_id':'customer','accounts':{'trade_receivable':'ar','service_revenue':'rev'},'amounts':{'amount':'300'}}
result=command(owner,'POST',base+'/accounting/operations',body)
assert result.status_code==201,result.text
draft=result.json()['draft'];preview=manager.get(base+'/accounting/drafts/'+draft['id']+'/posting-preview').json()
with transaction('company-a') as db:db.add(m.CompanyModule(company_id='company-a',key='receivables',enabled=False))
result=command(manager,'POST',base+'/accounting/postings',{'items':[{key:preview[key] for key in ('draft_id','expected_version','digest')}]})
assert result.status_code==201,result.text
# Generic manual journals retain their own independent posting authority.
manual=command(owner,'POST',base+'/accounting/drafts',{'period_id':period_id,'date':'2026-09-02','description':'ثبت دستی مستقل','document_number':'DOC-300','unit':'IRR','lines':[{'account_id':'ar','party_id':'customer','debit':'100','credit':'0'},{'account_id':'rev','party_id':'customer','debit':'0','credit':'100'}]})
assert manual.status_code==201,manual.text
preview=manager.get(base+'/accounting/drafts/'+manual.json()['id']+'/posting-preview').json()
result=command(manager,'POST',base+'/accounting/postings',{'items':[{key:preview[key] for key in ('draft_id','expected_version','digest')}]})
assert result.status_code==201,result.text
with transaction('company-a') as db:assert len(list(db.scalars(select(NativeJournal))))==2
""",
    )


def test_sale_and_purchase_numbers_share_goods_namespace_and_follow_patterns(workspace):
    from didban.numbering_models import NumberingSystem
    from didban.numbering_service import ensure_defaults
    from didban.operation_schemas import OperationInput

    db = workspace
    ensure_defaults(db, "c")
    rules = {row.entity_type: row for row in db.scalars(select(NumberingSystem).where(NumberingSystem.company_id == "c"))}
    rules["sales_invoice"].prefix = "SALE-"
    rules["sales_invoice"].current_number = 8
    rules["purchase_invoice"].prefix = "BUY-"
    rules["purchase_invoice"].current_number = 12
    accounts = list(db.scalars(select(Account).where(Account.company_id == "c")))
    common = {
        "period_id": "p", "date": date(2026, 11, 2), "description": "عملیات",
        "unit": "IRR", "party_id": "party", "amounts": {"amount": "50"},
    }
    sales = OperationInput.model_validate(common | {
        "kind": "sale_service",
        "accounts": {"trade_receivable": accounts[0].id, "service_revenue": accounts[1].id},
    }).model_dump()
    first = create(db, "c", db.get(m.User, "advisor"), sales)
    assert first["source_reference"] == "SALE-008"
    second = create(db, "c", db.get(m.User, "advisor"), sales | {"source_reference": "MANUAL"})
    assert second["source_reference"] == "SALE-009"
    purchase = create(db, "c", db.get(m.User, "advisor"), common | {
        "kind": "purchase_service",
        "accounts": {"service_expense": accounts[0].id, "trade_payable": accounts[1].id},
    })
    assert purchase["source_reference"] == "BUY-012"


def test_service_and_expense_templates_support_optional_vat(workspace):
    db = workspace
    ar = Account(company_id="c", code="1201", name="دریافتنی")
    ap = Account(company_id="c", code="2101", name="پرداختنی")
    rev = Account(company_id="c", code="4101", name="درآمد")
    exp = Account(company_id="c", code="5101", name="هزینه")
    bank = Account(company_id="c", code="1101", name="بانک")
    vat_out = Account(company_id="c", code="2201", name="مالیات فروش")
    vat_in = Account(company_id="c", code="1301", name="مالیات خرید")
    db.add_all([ar, ap, rev, exp, bank, vat_out, vat_in])
    db.flush()

    sale_lines = build({
        "kind": "sale_service",
        "party_id": "p1",
        "accounts": {"trade_receivable": ar.id, "service_revenue": rev.id, "vat_sale_payable": vat_out.id},
        "amounts": {"amount": "1000", "vat_amount": "100"},
    })
    assert sale_lines == [
        {"account_id": ar.id, "party_id": "p1", "debit": "1100", "credit": "0"},
        {"account_id": rev.id, "party_id": "p1", "debit": "0", "credit": "1000"},
        {"account_id": vat_out.id, "party_id": "p1", "debit": "0", "credit": "100"},
    ]

    purchase_lines = build({
        "kind": "purchase_service",
        "party_id": "p2",
        "accounts": {"service_expense": exp.id, "trade_payable": ap.id, "vat_purchase_receivable": vat_in.id},
        "amounts": {"amount": "500", "vat_amount": "50"},
    })
    assert purchase_lines == [
        {"account_id": exp.id, "party_id": "p2", "debit": "500", "credit": "0"},
        {"account_id": vat_in.id, "party_id": "p2", "debit": "50", "credit": "0"},
        {"account_id": ap.id, "party_id": "p2", "debit": "0", "credit": "550"},
    ]

    expense_lines = build({
        "kind": "expense",
        "party_id": "p3",
        "accounts": {"service_expense": exp.id, "bank_a": bank.id, "vat_purchase_receivable": vat_in.id},
        "amounts": {"amount": "200", "vat_amount": "20"},
    })
    assert expense_lines == [
        {"account_id": exp.id, "party_id": "p3", "debit": "200", "credit": "0"},
        {"account_id": vat_in.id, "party_id": "p3", "debit": "20", "credit": "0"},
        {"account_id": bank.id, "party_id": "p3", "debit": "0", "credit": "220"},
    ]

    cash_sale_lines = build({
        "kind": "sale_service",
        "party_id": "p1",
        "settlement_type": "cash",
        "accounts": {"cash_bank": bank.id, "service_revenue": rev.id, "vat_sale_payable": vat_out.id},
        "amounts": {"amount": "1000", "vat_amount": "100"},
        "cash_amount": "1100",
    })
    assert cash_sale_lines == [
        {"account_id": bank.id, "party_id": "", "debit": "1100", "credit": "0"},
        {"account_id": rev.id, "party_id": "p1", "debit": "0", "credit": "1000"},
        {"account_id": vat_out.id, "party_id": "p1", "debit": "0", "credit": "100"},
    ]

    with pytest.raises(DomainError) as exc_info:
        build({
            "kind": "sale_service",
            "party_id": "p1",
            "accounts": {"trade_receivable": ar.id, "service_revenue": rev.id},
            "amounts": {"amount": "1000", "vat_amount": "100"},
        })
    assert exc_info.value.code == "operation_account_missing"


def test_sayadi_deposit_collection_and_guarantee_cheque_operations(workspace):
    from didban.accounting_setup_models import CompanyAccountingSetup
    from didban.cheque_service import act as cheque_act, create as cheque_create
    from didban.operation_service import validate_posting

    db = workspace
    owner = db.get(m.User, "owner")
    db.add(CompanyAccountingSetup(company_id="c", mode="primary"))
    ar = Account(company_id="c", code="1201", name="مطالبات")
    nr = Account(company_id="c", code="1202", name="اسناد دریافتنی")
    nic = Account(company_id="c", code="1203", name="اسناد در جریان وصول")
    bank = Account(company_id="c", code="1101", name="بانک")
    memo = Account(company_id="c", code="9101", name="حساب‌های انتظامی")
    memo_c = Account(company_id="c", code="9201", name="طرف حساب‌های انتظامی")
    db.add_all([ar, nr, nic, bank, memo, memo_c])
    db.flush()

    chq = cheque_create(
        db,
        "c",
        owner,
        {
            "period_id": "p",
            "direction": "received",
            "number": "SAY-01",
            "bank_name": "ملی",
            "bank_account": "111",
            "party_id": "party",
            "amount": "500",
            "unit": "IRR",
            "issue_date": date(2026, 11, 1),
            "due_date": date(2026, 11, 10),
        },
    )
    dep = cheque_act(
        db,
        "c",
        owner,
        chq["id"],
        {"action": "deposit", "period_id": "p", "event_date": date(2026, 11, 2), "reason": "واگذاری به بانک جهت وصول"},
        chq["version"],
    )
    from didban.cheque_models import ChequeEvent

    dep_ev = db.scalar(
        select(ChequeEvent).where(ChequeEvent.company_id == "c", ChequeEvent.cheque_id == chq["id"], ChequeEvent.action == "deposit")
    )
    dep_op = create(
        db,
        "c",
        owner,
        {
            "kind": "cheque_deposited",
            "period_id": "p",
            "date": date(2026, 11, 2),
            "description": "واگذاری به بانک جهت وصول",
            "unit": "IRR",
            "party_id": "party",
            "accounts": {"notes_in_collection": nic.id, "notes_receivable": nr.id},
            "amounts": {"amount": "500"},
            "cheque_event_id": dep_ev.id,
        },
    )
    assert [(l["account_id"], l["party_id"], l["debit"], l["credit"]) for l in dep_op["draft"]["lines"]] == [
        (nic.id, "party", "500", "0"),
        (nr.id, "party", "0", "500"),
    ]

    # Guarantee cheque accounting uses memo / memo_contra
    g_in = cheque_create(
        db,
        "c",
        owner,
        {
            "period_id": "p",
            "direction": "guarantee_in",
            "number": "G-101",
            "bank_name": "ملت",
            "bank_account": "222",
            "party_id": "party",
            "amount": "1000",
            "unit": "IRR",
            "issue_date": date(2026, 11, 1),
            "due_date": date(2026, 12, 1),
        },
    )
    g_reg_ev = db.scalar(
        select(ChequeEvent).where(ChequeEvent.company_id == "c", ChequeEvent.cheque_id == g_in["id"], ChequeEvent.action == "registered")
    )
    g_op = create(
        db,
        "c",
        owner,
        {
            "kind": "cheque_guarantee_in",
            "period_id": "p",
            "date": date(2026, 11, 1),
            "description": "دریافت چک تضمین",
            "unit": "IRR",
            "party_id": "party",
            "accounts": {"memo": memo.id, "memo_contra": memo_c.id},
            "amounts": {"amount": "1000"},
            "cheque_event_id": g_reg_ev.id,
        },
    )
    assert [(l["account_id"], l["party_id"], l["debit"], l["credit"]) for l in g_op["draft"]["lines"]] == [
        (memo.id, "party", "1000", "0"),
        (memo_c.id, "party", "0", "1000"),
    ]
    g_ret = cheque_act(
        db,
        "c",
        owner,
        g_in["id"],
        {"action": "return", "period_id": "p", "event_date": date(2026, 11, 5), "reason": "عودت تضمین"},
        g_in["version"],
    )
    assert g_ret["state"] == "returned"
    g_ret_ev = db.scalar(
        select(ChequeEvent).where(ChequeEvent.company_id == "c", ChequeEvent.cheque_id == g_in["id"], ChequeEvent.action == "return")
    )
    g_ret_op = create(
        db,
        "c",
        owner,
        {
            "kind": "cheque_guarantee_in_return",
            "period_id": "p",
            "date": date(2026, 11, 5),
            "description": "عودت چک تضمین",
            "unit": "IRR",
            "party_id": "party",
            "accounts": {"memo_contra": memo_c.id, "memo": memo.id},
            "amounts": {"amount": "1000"},
            "cheque_event_id": g_ret_ev.id,
        },
    )
    assert [(l["account_id"], l["party_id"], l["debit"], l["credit"]) for l in g_ret_op["draft"]["lines"]] == [
        (memo_c.id, "party", "1000", "0"),
        (memo.id, "party", "0", "1000"),
    ]
    # Cannot post guarantee return before guarantee_in origin is posted
    with pytest.raises(DomainError) as orig_err:
        validate_posting(db, "c", db.get(Draft, g_ret_op["draft"]["id"]))
    assert orig_err.value.code == "cheque_origin_not_posted"
