"""Migration command: ``python -m didban.migrate``.

Stop the API and worker and take verified backups before upgrading an
existing installation.
"""

from __future__ import annotations

import logging
import os
import sys

from didban.persistence.migrator import MigrationError, apply_migrations
from didban.settings import get_settings

logger = logging.getLogger("didban.migrate")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    settings = get_settings()
    if settings.migration_database_url is None:
        logger.error("DIDBAN_MIGRATION_DATABASE_URL is required")
        return 2
    app_role = os.environ.get("DIDBAN_APP_DB_ROLE", "didban_app")
    try:
        applied = apply_migrations(settings.migration_url, app_role)
    except MigrationError as exc:
        logger.error("migration stopped: %s", exc)
        return 1
    logger.info("applied migrations: %s", ", ".join(applied) if applied else "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
