"""Canonical SQLite adaptation of Stage-A publication semantics.

An independent connection pool on the SAME canonical database uses explicit
BEGIN IMMEDIATE for writes, not SQLite FOR UPDATE; reads use BEGIN.
"""
from contextvars import ContextVar
from pathlib import Path
from sqlalchemy import event, text
from sqlalchemy.engine import make_url, URL
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from .capability_publications import (
    CapabilityPublicationRepository, PublicationAuthorityUnavailable,
    PublicationPermissionDenied, SKILL_PUBLICATION_HEAD,
    SKILL_PUBLICATION_SCHEMA, SKILL_PUBLICATION_VERSION_TABLE,
)


_write_transaction = ContextVar("personal_publication_write", default=False)


class PersonalSQLitePublicationRepository(CapabilityPublicationRepository):
    def __init__(self, session_factory):
        super().__init__(session_factory)
        self._publisher = ContextVar("personal_publication_publisher", default=None)

    async def _require_schema_head(self, session):
        from sqlalchemy.exc import SQLAlchemyError
        try:
            version = (await session.execute(text(
                f"SELECT version_num FROM {SKILL_PUBLICATION_VERSION_TABLE}"
            ))).scalar_one()
            if version != SKILL_PUBLICATION_HEAD:
                raise PublicationAuthorityUnavailable("Personal Skill publication schema mismatch.")
            publisher = self._publisher.get()
            if publisher is not None:
                active = (await session.execute(text(
                    "SELECT 1 FROM users WHERE id=:id AND status='active'"
                ), {"id": publisher})).scalar_one_or_none()
                if active is None:
                    raise PublicationPermissionDenied("Active user required for Skill publication.")
        except SQLAlchemyError as exc:
            raise self._wrap_unavailable(exc) from exc

    async def _as_user(self, publisher, operation, *args, write=True, **kwargs):
        if not isinstance(publisher, str) or not publisher.strip() or len(publisher)>255:
            raise PublicationPermissionDenied("Authenticated user required.")
        token = self._publisher.set(publisher)
        write_token = _write_transaction.set(write)
        try:
            return await operation(*args, **kwargs)
        finally:
            _write_transaction.reset(write_token)
            self._publisher.reset(token)

    async def reserve_system_namespace(self, definition, **kwargs):
        token = _write_transaction.set(True)
        try:
            return await super().reserve_system_namespace(definition, **kwargs)
        finally:
            _write_transaction.reset(token)

    async def publish_system_direct_context(self, definition, **kwargs):
        # Stage-A trusted SYSTEM publication remains a PG/operator-only lane.
        raise PublicationPermissionDenied("Trusted SYSTEM publication requires PostgreSQL authority.")

    async def publish_user_context(self, definition, *, publisher_id):
        return await self._as_user(publisher_id, super().publish_user_context,
                                   definition, publisher_id=publisher_id)

    async def reserve_user_namespace(self, definition, *, publisher_id):
        return await self._as_user(publisher_id, super().reserve_user_namespace,
                                   definition, publisher_id=publisher_id)

    async def reserve_user_namespaces(self, definitions, *, publisher_id):
        return await self._as_user(publisher_id, super().reserve_user_namespaces,
                                   definitions, publisher_id=publisher_id)

    async def revoke_user_context(self, capability_id, *, publisher_id):
        return await self._as_user(publisher_id, super().revoke_user_context,
                                   capability_id, publisher_id=publisher_id)

    async def list_visible_definitions(self, identity):
        return await self._as_user(getattr(identity, "user_id", None),
                                   super().list_visible_definitions, identity, write=False)


async def open_personal_sqlite_publication_authority(db_url):
    url = make_url(db_url)
    if (url.drivername != "sqlite+aiosqlite" or not url.database
            or url.query or url.host or url.username or url.password
            or not Path(url.database).is_file()):
        raise PublicationAuthorityUnavailable("Existing canonical SQLite database required.")
    # SQLite mode=rw prevents a deleted/missing path from being recreated.
    path = Path(url.database).resolve(strict=True)
    uri_url = URL.create("sqlite+aiosqlite", database=path.as_uri(),
                         query={"mode": "rw", "uri": "true"})
    engine = create_async_engine(uri_url, execution_options={
        "schema_translate_map": {SKILL_PUBLICATION_SCHEMA: None}
    }, connect_args={"timeout": 5.0})

    @event.listens_for(engine.sync_engine, "connect")
    def explicit_transactions(connection, _record):
        connection.isolation_level = None

    @event.listens_for(engine.sync_engine, "begin")
    def begin_immediate(connection):
        connection.exec_driver_sql("BEGIN IMMEDIATE" if _write_transaction.get() else "BEGIN")

    authority = PersonalSQLitePublicationRepository(
        async_sessionmaker(engine, expire_on_commit=False))
    try:
        await authority.ensure_ready()
    except BaseException:
        await engine.dispose()
        raise
    return engine, authority
