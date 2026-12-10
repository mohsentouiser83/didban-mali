"""Phase 1 architecture boundary tests for apps/api/didban."""

import ast
from datetime import date
from pathlib import Path

from didban.domain_contracts import (
    DOMAIN_OWNERSHIP,
    ENTITY_CONTRACTS,
    DraftDiscardedEvent,
    JournalPostedEvent,
    ProcessingJobEvent,
)

DIDBAN_ROOT = Path(__file__).resolve().parents[1] / "didban"

KNOWN_LEGACY_TWO_CYCLES: frozenset[tuple[str, str]] = frozenset(
    {
        ("accounting_service", "commercial_service"),
        ("accounting_service", "inventory_service"),
        ("accounting_service", "native_roles_service"),
        ("accounting_service", "operation_service"),
        ("accounting_service", "payroll_service"),
        ("accounting_service", "period_lock_service"),
        ("bot_intake_service", "bot_service"),
        ("bot_posting_service", "bot_service"),
        ("bot_service", "bot_text_intake_service"),
        ("cheque_service", "treasury_service"),
        ("closing_service", "posting_service"),
        ("collection_assistant_service", "control_service"),
        ("commercial_doc_service", "commercial_service"),
        ("commercial_service", "operation_service"),
        ("forecast_workflow", "workflow"),
        ("group_match_service", "reconciliation_service"),
        ("inventory_service", "warehouse_voucher_service"),
        ("native_invoice_revisions", "native_invoice_service"),
        ("native_reporting_service", "services"),
        ("period_checklist_service", "period_lock_service"),
        ("period_lock_service", "services"),
        ("period_lock_service", "workflow"),
        ("services", "treasury_service"),
    }
)

KNOWN_ROUTE_MODEL_IMPORTS: frozenset[tuple[str, str]] = frozenset(
    {
        ("routes/accounting.py", "accounting_models"),
        ("routes/accounting_operations.py", "operation_models"),
        ("routes/auth.py", "db"),
        ("routes/auth.py", "models"),
        ("routes/bot_intake.py", "bot_intake_models"),
        ("routes/bot_intake.py", "models"),
        ("routes/bots.py", "models"),
        ("routes/cheques.py", "cheque_models"),
        ("routes/cheques.py", "models"),
        ("routes/commercial.py", "models"),
        ("routes/companies.py", "db"),
        ("routes/companies.py", "models"),
        ("routes/control.py", "control_models"),
        ("routes/dimensions.py", "dimensions_models"),
        ("routes/document_archive.py", "document_archive_models"),
        ("routes/financial_operations.py", "models"),
        ("routes/manual_groups.py", "manual_group_models"),
        ("routes/model_admin.py", "models"),
        ("routes/native_forecasts.py", "models"),
        ("routes/native_forecasts.py", "native_forecast_models"),
        ("routes/native_reporting.py", "native_reporting_models"),
        ("routes/operations.py", "models"),
        ("routes/periods.py", "models"),
        ("routes/posting.py", "models"),
        ("routes/posting.py", "posting_models"),
        ("routes/processing.py", "models"),
        ("routes/reconciliation.py", "models"),
        ("routes/report_builder.py", "models"),
        ("routes/report_builder.py", "report_builder_models"),
        ("routes/reporting.py", "models"),
        ("routes/scenarios.py", "native_scenario_models"),
        ("routes/sources.py", "models"),
    }
)

READ_ONLY_AI_PREFIXES = (
    "analytical_",
    "financial_evidence_service",
    "financial_decomposition_service",
    "assistant_service",
)
MUTATING_FINANCIAL_SERVICES = {
    "posting_service",
    "treasury_service",
    "commercial_doc_service",
    "inventory_service",
    "payroll_service",
    "closing_service",
}
RETIRED_MODULES = {"company_groups", "consolidation"}


def _extract_internal_imports(file_path: Path, rel: str) -> set[str]:
    tree = ast.parse(file_path.read_text(encoding="utf-8"))
    deps: set[str] = set()
    is_route = rel.startswith("routes/")
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module == "didban":
                for alias in node.names:
                    deps.add(alias.name.split(".")[0])
            elif node.level == 0 and node.module and node.module.startswith("didban."):
                deps.add(node.module[7:].split(".")[0])
            elif (node.level == 1 and not is_route) or (node.level == 2 and is_route):
                if node.module:
                    deps.add(node.module.split(".")[0])
                else:
                    for alias in node.names:
                        deps.add(alias.name.split(".")[0])
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("didban."):
                    deps.add(alias.name[7:].split(".")[0])
    return deps


def find_boundary_violations(root: Path) -> dict[str, list]:
    """Scan a didban package root for layer, cycle, AI, and retired-module violations."""
    top_graph: dict[str, set[str]] = {}
    service_to_routes: list[tuple[str, str]] = []
    ai_to_write: list[tuple[str, str]] = []
    route_to_models: set[tuple[str, str]] = set()
    retired_hits: list[str] = []

    for py_file in sorted(root.rglob("*.py")):
        if "__pycache__" in py_file.parts:
            continue
        rel = str(py_file.relative_to(root))
        stem = py_file.stem
        if any(r in rel for r in RETIRED_MODULES):
            retired_hits.append(rel)

        deps = _extract_internal_imports(py_file, rel)
        if py_file.parent == root and stem != "__init__":
            top_graph[stem] = deps

        is_route = rel.startswith("routes/")
        if not is_route and rel != "api.py":
            for dep in sorted(deps):
                if dep in ("routes", "api"):
                    service_to_routes.append((rel, dep))

        if any(rel.startswith(prefix) for prefix in READ_ONLY_AI_PREFIXES):
            for dep in sorted(deps):
                if dep in MUTATING_FINANCIAL_SERVICES:
                    ai_to_write.append((rel, dep))

        if is_route:
            for dep in deps:
                if dep == "db" or dep == "models" or dep.endswith("_models"):
                    route_to_models.add((rel, dep))

        for dep in deps:
            if dep in RETIRED_MODULES:
                retired_hits.append(f"{rel}->{dep}")

    two_cycles: set[tuple[str, str]] = set()
    for a, deps in top_graph.items():
        for b in deps:
            if a < b and a in top_graph.get(b, set()):
                # Ignore SQLAlchemy Base <-> *_models registration pairs
                if (a == "models" and b.endswith("_models")) or (b == "models" and a.endswith("_models")):
                    continue
                two_cycles.add((a, b))

    return {
        "service_to_routes": service_to_routes,
        "ai_to_write": ai_to_write,
        "two_cycles": sorted(two_cycles),
        "route_to_models": sorted(route_to_models),
        "retired_hits": sorted(set(retired_hits)),
    }


def test_no_service_imports_routes_or_api():
    violations = find_boundary_violations(DIDBAN_ROOT)
    assert violations["service_to_routes"] == []


def test_read_only_ai_services_never_import_mutating_financial_services():
    violations = find_boundary_violations(DIDBAN_ROOT)
    assert violations["ai_to_write"] == []


def test_operational_orchestrator_cannot_call_posting_or_statement_approval():
    source = (DIDBAN_ROOT / "operational_orchestrator.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    forbidden = {"post_batch", "approve_statement", "approve_report"}
    called = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in forbidden:
                called.add(node.func.id)
            elif isinstance(node.func, ast.Attribute) and node.func.attr in forbidden:
                called.add(node.func.attr)
    assert called == set()


def test_no_retired_consolidation_or_company_group_modules():
    violations = find_boundary_violations(DIDBAN_ROOT)
    assert violations["retired_hits"] == []


def test_no_new_two_cycles_beyond_legacy_baseline():
    violations = find_boundary_violations(DIDBAN_ROOT)
    current = set(violations["two_cycles"])
    new_cycles = current - KNOWN_LEGACY_TWO_CYCLES
    assert not new_cycles, f"New circular dependencies introduced: {sorted(new_cycles)}"


def test_no_new_direct_route_model_or_db_imports():
    violations = find_boundary_violations(DIDBAN_ROOT)
    current = set(violations["route_to_models"])
    new_imports = current - KNOWN_ROUTE_MODEL_IMPORTS
    assert not new_imports, f"New direct route->model/db imports introduced: {sorted(new_imports)}"


def test_domain_contracts_dataclasses_and_ownership_map():
    assert len(DOMAIN_OWNERSHIP) == 10
    expected_entities = {
        "CommercialCounterparty",
        "ProformaInvoice",
        "CommercialDocument",
        "CommercialDocumentLine",
        "CommercialReturn",
        "CounterpartyCredit",
        "OperationDraft",
        "Draft",
        "NativeJournal",
        "InventoryMovement",
        "NativeInvoice",
        "TreasuryDocument",
        "TreasuryAllocation",
        "Cheque",
    }
    assert expected_entities.issubset(ENTITY_CONTRACTS.keys())
    for contract in ENTITY_CONTRACTS.values():
        assert contract["owner"] in DOMAIN_OWNERSHIP
        assert contract["lifecycle"]
    evt = JournalPostedEvent(
        company_id="c1",
        journal_id="j1",
        draft_id="d1",
        draft_version=2,
        period_id="p1",
        posting_date=date(2026, 12, 8),
        sequence=1,
        digest="abc",
        actor_id="u1",
        snapshot={},
        permission_provenance={},
    )
    discard = DraftDiscardedEvent(
        company_id="c1",
        draft_id="d1",
        actor_id="u1",
        reason="cancelled",
        previous_version=1,
    )
    job = ProcessingJobEvent(company_id="c1", job_id="job1", session_id="s1", fence=1, attempt=1)
    assert evt.journal_id == "j1"
    assert discard.previous_version == 1
    assert job.fence == 1


def test_architecture_checker_catches_forbidden_dependencies(tmp_path: Path):
    (tmp_path / "routes").mkdir()
    (tmp_path / "routes" / "bad_route.py").write_text("from didban import commercial_models\n", encoding="utf-8")
    (tmp_path / "bad_service.py").write_text("from . import routes\n", encoding="utf-8")
    (tmp_path / "analytical_bad.py").write_text("from . import posting_service\n", encoding="utf-8")
    (tmp_path / "cycle_a.py").write_text("from . import cycle_b\n", encoding="utf-8")
    (tmp_path / "cycle_b.py").write_text("from . import cycle_a\n", encoding="utf-8")

    violations = find_boundary_violations(tmp_path)
    assert violations["service_to_routes"] == [("bad_service.py", "routes")]
    assert violations["ai_to_write"] == [("analytical_bad.py", "posting_service")]
    assert ("cycle_a", "cycle_b") in violations["two_cycles"]
    assert ("routes/bad_route.py", "commercial_models") in violations["route_to_models"]
