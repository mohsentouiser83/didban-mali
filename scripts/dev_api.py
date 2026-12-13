"""Run the development API against the Compose database: ``pnpm dev:api``.

Builds the restricted application role's URL from .env so no credentialed URL
is stored in files.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dev_env import APP_ROLE, REPO_ROOT, database_url, setting  # noqa: E402


def main() -> None:
    os.environ.setdefault("DIDBAN_ENVIRONMENT", "development")
    os.environ.setdefault("DIDBAN_WEB_ORIGIN", setting("DIDBAN_WEB_ORIGIN", "http://127.0.0.1:3000"))
    os.environ["DIDBAN_DATABASE_URL"] = database_url(APP_ROLE, "didban")
    os.environ["PYTHONPATH"] = str(REPO_ROOT / "apps" / "api")
    python = str(REPO_ROOT / ".venv" / "bin" / "python")
    os.execv(python, [python, "-m", "uvicorn", "didban.api:app", "--host", "127.0.0.1",  # noqa: S606
                      "--port", setting("DIDBAN_API_PORT", "8000"), "--reload",
                      "--reload-dir", str(REPO_ROOT / "apps" / "api" / "didban")])


if __name__ == "__main__":
    main()
