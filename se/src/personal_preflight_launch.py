"""Opt-in strict personal-server startup: preflight BEFORE binding localhost.

This is not a replacement of the existing, protected main.py lifespan.
It does not create or migrate databases. Use only with provisioned SQLite.
"""
from __future__ import annotations

from .personal_preflight import assert_personal_database_ready
from .personal_server import create_personal_app, load_personal_config


def main() -> None:
    import uvicorn
    config=load_personal_config()
    evidence=assert_personal_database_ready(config)
    if evidence.get("migration_status")!="HEAD_VERIFIED":
        raise ValueError("Personal SQLite Alembic revision is not provisioned.")
    uvicorn.run(
        create_personal_app(config),
        host="127.0.0.1",
        port=config.gateway.port,
        reload=False,
        workers=1,
    )


if __name__=="__main__":
    main()
