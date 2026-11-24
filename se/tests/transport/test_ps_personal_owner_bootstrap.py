"""PS personal-server first-Owner CLI acceptance using isolated SQLite only."""
from __future__ import annotations
import asyncio
import importlib
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from se.src.infrastructure.storage.models.sql.base import Base
import se.src.main  # register canonical SQL models
from se.src.transport.gateway.authentication.password import verify_password


def owner_tool():
    return importlib.import_module("se.src.personal_owner")


async def database_ready(path: Path):
    engine=create_async_engine("sqlite+aiosqlite:///"+path.as_posix())
    try:
        async with engine.begin() as db:
            await db.run_sync(Base.metadata.create_all)
    finally:
        await engine.dispose()


def user_counts(path):
    with closing(sqlite3.connect(path)) as db:
        return tuple(db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
                     for name in ("users","organizations","members","roles"))


@pytest.mark.asyncio
async def test_owner_cli_provisions_exactly_one_login_ready_owner(tmp_path):
    database=tmp_path/"owner.sqlite"
    await database_ready(database)
    password="Synthetic-Strong-Passphrase-2026"
    result=await owner_tool().provision_first_owner(
        database, email="personal-owner@example.com", name="Personal Owner",
        password=password,
    )
    assert result["created"] is True
    assert user_counts(database)==(1,1,1,1)
    with closing(sqlite3.connect(database)) as db:
        user=db.execute("SELECT id,password_hash,status FROM users").fetchone()
        memberships=db.execute(
            "SELECT m.user_id,m.organization_id,r.name"
            " FROM members m JOIN member_roles mr"
            " ON mr.member_user_id=m.user_id AND mr.member_organization_id=m.organization_id"
            " JOIN roles r ON r.id=mr.role_id"
        ).fetchall()
    assert user[0] and user[1]!=password and verify_password(password,user[1])
    assert user[2]=="active"
    assert len(memberships)==1 and memberships[0][0]==user[0]
    assert memberships[0][2]=="admin"
    assert password not in str(result)


@pytest.mark.asyncio
async def test_owner_cli_refuses_second_user_without_mutating_existing_rows(tmp_path):
    database=tmp_path/"owner.sqlite"
    await database_ready(database)
    await owner_tool().provision_first_owner(
        database,email="first@example.com",name="First",
        password="Synthetic-Strong-Passphrase-2026",
    )
    before=user_counts(database)
    with pytest.raises((ValueError,RuntimeError),match="Owner|users|existing"):
        await owner_tool().provision_first_owner(
            database,email="other@example.com",name="Other",
            password="Different-Strong-Passphrase-2026",
        )
    assert user_counts(database)==before


@pytest.mark.asyncio
async def test_owner_cli_fails_closed_for_missing_or_uninitialized_database(tmp_path):
    missing=tmp_path/"missing.sqlite"
    with pytest.raises((FileNotFoundError,ValueError)):
        await owner_tool().provision_first_owner(
            missing,email="owner@example.com",name="Owner",
            password="Synthetic-Strong-Passphrase-2026",
        )
    assert not missing.exists()
    wrong=tmp_path/"wrong.sqlite"
    with closing(sqlite3.connect(wrong)) as db:
        db.execute("CREATE TABLE users(id TEXT)")
    with pytest.raises((ValueError,RuntimeError),match="schema|table"):
        await owner_tool().provision_first_owner(
            wrong,email="owner@example.com",name="Owner",
            password="Synthetic-Strong-Passphrase-2026",
        )
    assert not (tmp_path / 'missing.sqlite').exists()


@pytest.mark.asyncio
async def test_owner_cli_rejects_weak_password_before_disk_changes(tmp_path):
    database=tmp_path/"owner.sqlite"
    await database_ready(database)
    with pytest.raises((ValueError,RuntimeError),match="password|Password"):
        await owner_tool().provision_first_owner(
            database,email="owner@example.com",name="Owner",
            password="short",
        )
    assert user_counts(database)==(0,0,0,0)


def test_owner_cli_never_accepts_password_in_shell_arguments():
    import inspect
    code=inspect.getsource(owner_tool().main)
    assert "--password" not in code
    assert "getpass" in code
    assert "provision_first_owner" in code
