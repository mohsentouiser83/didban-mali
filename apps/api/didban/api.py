"""ASGI entry point: ``uvicorn didban.api:app``."""

from didban.http.app import create_app

app = create_app()
