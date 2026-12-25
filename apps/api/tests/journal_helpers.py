"""Open a test ledger through the same review and approval path as the application."""

from typing import Protocol

from fastapi.testclient import TestClient


class Ledger(Protocol):
    manager: TestClient
    base: str


def post_zero_opening(books: Ledger, year: int = 1405) -> dict:
    return post_empty_year(books.manager, books.base, year)


def post_empty_year(manager: TestClient, base: str, year: int) -> dict:
    journals = f"{base}/journals"
    created = manager.post(
        f"{journals}/opening-balances/{year}",
        json={"request_key": f"opening-{year}", "lines": [], "zero_balance_confirmed": True},
    )
    assert created.status_code == 201, created.text
    draft = created.json()
    posted = manager.post(
        f"{journals}/{draft['id']}/post",
        json={"version": draft["version"], "digest": draft["digest"]},
    )
    assert posted.status_code == 200, posted.text
    assert posted.json()["number"] == f"JV-{year}-000001"
    return posted.json()
