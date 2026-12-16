"""Background job handlers by outbox topic.

Handlers receive the scoped session and the payload. They must be idempotent
for the message's request identity and must revalidate authority at execution.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

Handler = Callable[[Session, dict[str, Any]], None]


class PermanentJobError(Exception):
    """The message cannot succeed on retry."""


def _system_ping(_session: Session, _payload: dict[str, Any]) -> None:
    """Installation health check for the worker path."""


def _prepare_workbook(session: Session, payload: dict[str, Any]) -> None:
    from didban.workbooks.service import process_job  # noqa: PLC0415

    process_job(session, payload)


def _run_automation(session: Session, payload: dict[str, Any]) -> None:
    from didban.reporting.automation import process  # noqa: PLC0415

    process(session, payload)


HANDLERS: dict[str, Handler] = {
    "system.ping": _system_ping,
    "workbook.prepare": _prepare_workbook,
    "finance.automation": _run_automation,
}
