"""Opt-in one-time personal Owner enrollment on an existing isolated/paused SQLite.

Run only from an interactive local console. This does not enable user
registration, send OTP, create a database, or modify the normal server startup.
"""
from __future__ import annotations

import argparse
import asyncio
from contextlib import closing
import getpass
from pathlib import Path
import sqlite3
import sys

from sqlalchemy import func, select, text

from .domain.schemas.auth import UserCreateSchema
from .infrastructure.config.schemas import DriverConfig
from .infrastructure.storage.core.unit_of_work import SqlAlchemyUnitOfWork
from .infrastructure.storage.drivers.sqlite.driver import SQLiteDriver
from .infrastructure.storage.models.sql.user_data.user import User
from .infrastructure.storage.models.sql.user_data.organization import Organization
from .personal_storage import _inspect
from .transport.gateway.authentication.password import get_password_hash


async def provision_first_owner(
    database: str | Path,
    *,
    email: str,
    name: str,
    password: str,
) -> dict:
    """One-owner transactional provisioning. Never creates a missing database."""
    path = Path(database).expanduser()
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError("Existing canonical SQLite database is required.")
    path = path.resolve(strict=True)
    if not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise ValueError("Owner password must be 12-256 characters.")
    validated = UserCreateSchema(
        email=email.strip().lower(),
        name=name.strip() or "Personal Owner",
        password=password,
    )
    # Validate the DB before opening any writer. Never silently create a schema.
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as readback:
        _inspect(readback)

    driver = SQLiteDriver(DriverConfig(enabled=True, required=True, options={"path":str(path)}))
    try:
        async with SqlAlchemyUnitOfWork(driver) as uow:
            # Two simultaneous local bootstrap attempts serialize at the SQLite
            # single-writer boundary before inspecting whether any owner exists.
            await uow.session.execute(text("BEGIN IMMEDIATE"))
            users = await uow.session.scalar(select(func.count()).select_from(User))
            organizations = await uow.session.scalar(
                select(func.count()).select_from(Organization)
            )
            if users or organizations:
                raise ValueError("Personal Owner already exists; refusing additional users.")
            existing = await uow.users.get_by_email(str(validated.email))
            if existing:
                raise ValueError("Owner already exists.")
            owner = await uow.users.create(
                email=str(validated.email),
                hashed_password=get_password_hash(password),
                name=validated.name,
            )
            organization = await uow.organizations.create(
                name="Personal Workspace", owner_id=owner.id,
            )
            await uow.members.create(
                organization_id=organization.id,
                user_id=owner.id,
                role="admin",
            )
            await uow.commit()
        # Never return credentials, password hashes, email or bearer tokens.
        return {"created":True}
    finally:
        await driver.disconnect()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create ONLY the first Owner on an existing personal SQLite DB."
    )
    parser.add_argument("--database", required=True, type=Path)
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.error("Interactive local terminal required; never use a piped password.")
    email = input("Owner email: ").strip()
    name = input("Owner display name: ").strip()
    password = getpass.getpass("New Owner password (12+ chars): ")
    confirmation = getpass.getpass("Confirm password: ")
    if password != confirmation:
        parser.error("Passwords differ; no account created.")
    result = asyncio.run(provision_first_owner(
        args.database, email=email, name=name, password=password,
    ))
    assert result["created"]
    print("Personal Owner created. You can now log in through the regular Auth API.")


if __name__ == "__main__":
    main()
