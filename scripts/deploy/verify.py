"""Select checks since the last successful main workflow, including failed pushes."""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

TESTS = Path("apps/api/tests")
API = Path("apps/api/didban")

# HTTP workflows exercise domain services indirectly. Include dependent workflows
# explicitly and run the entire suite for shared infrastructure or unknown modules.
WORKFLOWS = {
    "treasury": (
        "treasury_* checks bank_reconciliation daily_liquidity settlements settlement_reversals "
        "collection_review employee_loans standard_reports report_studio fiscal_close_controls "
        "phase2_commercial_workflows opening_subledgers workbook_import journals "
        "supplier_advance_applications fx_invoice_settlements"
    ),
    "inventory": (
        "inventory_* stocktakes purchase_* sales_* trade_* margin_variance opening_* "
        "standard_reports report_studio fiscal_* period_close_packages phase2_commercial_workflows "
        "workbook_import journals"
    ),
    "trade": (
        "trade_* purchase_* sales_* inventory_* supplier_advance_applications invoice_hints "
        "fx_invoice_settlements settlements collection_review margin_variance standard_reports "
        "report_studio phase2_commercial_workflows phase_four_workflows workbook_import"
    ),
    "settlement": (
        "settlement* supplier_advance_applications fx_invoice_settlements treasury_* checks "
        "collection_review counterparty_reconciliation daily_liquidity purchase_* sales_* "
        "opening_* fiscal_* standard_reports report_studio phase2_commercial_workflows"
    ),
    "payroll": "payroll_* employee_loans fiscal_* period_close_packages standard_reports",
    "fixed_assets": "fixed_assets fiscal_* period_close_packages standard_reports report_studio",
    "tax": "tax fiscal_* period_close_packages settings_exports standard_reports",
    "budgets": "purchase_* trade_* phase2_commercial_workflows standard_reports",
    "reporting": (
        "standard_reports report_studio margin_variance collection_review inventory_reports "
        "daily_liquidity fiscal_* period_close_packages phase_four_* phase2_commercial_workflows"
    ),
    "assistant": (
        "phase_four_* invoice_hints model_usage sales_invoice_posting purchase_invoice_posting "
        "bank_reconciliation counterparty_reconciliation workbook_import"
    ),
    "reconciliation": (
        "bank_reconciliation counterparty_reconciliation collection_review daily_liquidity "
        "phase_four_* fiscal_* period_close_packages"
    ),
    "fx_rates": "fx_* settlements settlement_reversals trade_documents* fiscal_* standard_reports",
    "workbooks": (
        "workbook_import settings_exports standard_reports report_studio margin_variance "
        "collection_review phase2_commercial_workflows phase_four_* trade_* treasury_* tax"
    ),
}

ROUTES = {
    "treasury": ("treasury_", "check_", "commitment_", "liquidity_", "employee_loan_"),
    "budgets": ("purchase_budget_",),
    "inventory": ("inventory_", "stocktake_", "purchase_cost_"),
    "trade": ("trade_", "purchase_", "sales_", "receipt_posting_", "invoice_posting_"),
    "reporting": ("studio_", "standard_report_", "report_delivery_", "finance_work_"),
    "assistant": ("assistant_", "invoice_intake_"),
    "reconciliation": ("reconciliation_", "assisted_reconciliation_"),
    "fx_rates": ("fx_rate_",),
    "workbooks": ("workbook_", "control_export_"),
    "payroll": ("payroll_",),
    "fixed_assets": ("fixed_asset_",),
    "tax": ("tax_routes",),
    "settlement": ("settlement_",),
}


def changed_files(base: str) -> set[Path] | None:
    if not re.fullmatch(r"[a-f0-9]{40}", base):
        return None
    if subprocess.run(["git", "merge-base", "--is-ancestor", base, "HEAD"], check=False).returncode:
        return None
    paths = subprocess.check_output(
        ["git", "diff", "--no-renames", "--name-only", "-z", base, "HEAD"]
    )
    return {Path(os.fsdecode(path)) for path in paths.split(b"\0") if path}


def workflow_tests(path: Path) -> set[Path] | None:
    if not path.is_relative_to(API):
        return None
    domain = path.relative_to(API).parts[0]
    if domain == "http":
        domain = next(
            (name for name, prefixes in ROUTES.items() if path.name.startswith(prefixes)), ""
        )
    if domain not in WORKFLOWS or path.name == "__init__.py":
        return None
    related = {
        test
        for pattern in WORKFLOWS[domain].split()
        for test in TESTS.glob(f"test_{pattern}_api.py")
    }
    if domain == "inventory":
        related.update(TESTS.glob("test_inventory_*.py"))
    if domain == "trade":
        related.add(TESTS / "test_trade_matching.py")
    if domain == "fx_rates":
        related.add(TESTS / "test_fx_settlement.py")
    return related


def test_dependents(changed: set[Path]) -> set[Path]:
    """Include direct imports and callers of changed test helpers across domains."""
    dependencies: dict[Path, set[Path]] = {}
    for path in TESTS.glob("test_*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imports: set[Path] = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom) or not node.module:
                continue
            module = Path("apps/api", *node.module.split("."))
            imports.add(module.with_suffix(".py"))
            imports.update(module / f"{alias.name}.py" for alias in node.names)
        dependencies[path] = imports
    affected = set(changed)
    while callers := {
        path for path, imports in dependencies.items() if path not in affected and imports & affected
    }:
        affected.update(callers)
    return {path for path in affected if path.parent == TESTS}


def plan(paths: set[Path] | None) -> tuple[bool, bool, list[Path]]:
    full = (True, True, [TESTS])
    if paths is None:
        return full
    web = False
    lint = False
    tests: set[Path] = set()
    changed_modules: set[Path] = set()
    for path in paths:
        if path.is_relative_to("docs") or path in {
            Path("README.md"), Path("AGENTS.md"), Path("design.md")
        }:
            continue
        if path.is_relative_to("apps/web/app/fonts/iranyekanx"):
            return full
        if path.is_relative_to("apps/web") or path == Path("contracts/openapi.json"):
            web = True
        elif path.is_relative_to("scripts/deploy") or path == Path(".github/workflows/deploy.yml"):
            lint = True
        elif path.parent == TESTS and re.fullmatch(r"test_\w+\.py", path.name) and path.is_file():
            changed_modules.add(path)
        elif path.is_relative_to(API) and path.suffix == ".py" and path.is_file():
            related = workflow_tests(path)
            if not related:
                return full
            tests.update(related)
            tests.add(TESTS / "test_architecture.py")
            changed_modules.add(path)
        else:
            return full
    if changed_modules:
        tests.update(test_dependents(changed_modules))
    return web, lint or bool(tests), sorted(tests)


def main() -> None:
    web, lint, tests = plan(changed_files(sys.argv[1]))
    print(f"web={str(web).lower()}")
    print(f"python={str(lint).lower()}")
    print("tests=" + " ".join(map(str, tests)))


if __name__ == "__main__":
    main()
