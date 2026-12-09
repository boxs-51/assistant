"""Phase 6.3 realtime invocation multiplexing.

This module is the transport-facing boundary between ConnectionRegistry and
remote capability invocation. AgentRuntime is intentionally absent here.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from inspect import isawaitable
from typing import Any, Awaitable, Callable, Dict, Optional

from .multiplexer import ConnectionMultiplexer, RemoteConnectionLost
from .protocol import CAPABILITY_AUTHORITY_V1, RealtimeEnvelope
from .registry import ConnectionRegistry, ConnectionStateError


class RemoteCapabilityError(RuntimeError):
    """Structured remote client capability execution error."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "REMOTE_CAPABILITY_ERROR",
        details: Any = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.details = details
        self.retryable = bool(retryable)


ProgressHandler = Callable[[RealtimeEnvelope], Awaitable[None] | None]
DispatchAuthorityCheck = Callable[[RealtimeEnvelope], Awaitable[None]]


class RemoteDispatchAuthorityUnavailable(RuntimeError):
    """The selected connection cannot perform the required authority check."""


@dataclass
class _PendingDispatchAuthority:
    request: RealtimeEnvelope
    socket: Any
    terminal: asyncio.Future[Any]
    check: DispatchAuthorityCheck
    deadline: float
    checked: bool = False
    allowed: bool = False


class RealtimeMultiplexer:
    """Multiplex invocations over active connection sockets."""

    TERMINAL_TYPES = {
        "capability.result",
        "capability.error",
        "capability.cancelled",
    }

    def __init__(
        self,
        registry: ConnectionRegistry,
        *,
        multiplexer: Optional[ConnectionMultiplexer] = None,
        default_timeout: float = 60.0,
        progress_handler: Optional[ProgressHandler] = None,
    ) -> None:
        if default_timeout <= 0:
            raise ValueError("default_timeout must be > 0")

        self.registry = registry
        self.multiplexer = multiplexer or ConnectionMultiplexer()
        # Execution terminal frames and reconciliation responses share the
        # same logical invocation_id, but they are different correlation
        # domains. A late result/error/cancelled frame from execution must not
        # resolve or cancel a newer reconciliation waiter.
        self.reconciliation_multiplexer = (
            ConnectionMultiplexer()
        )
        self.default_timeout = float(default_timeout)
        self.progress_handler = progress_handler
        self._dispatch_authority: dict[str, _PendingDispatchAuthority] = {}

    @staticmethod
    def _reconciliation_correlation_id(
        invocation_id: str,
        connection_id: str,
    ) -> str:
        """Scope reconciliation correlation to one connection generation.

        R7-J may reconcile the same durable invocation concurrently from two
        distinct reconnect generations.  The wire response carries both the
        logical invocation_id and the immutable connection_id, so that pair is
        the narrowest correlation identity available without weakening generic
        ConnectionMultiplexer duplicate-registration semantics.
        """
        return f"{len(connection_id)}:{connection_id}{invocation_id}"

    @staticmethod
    def _drain_owned_future(
        future: asyncio.Future[Any],
    ) -> None:
        """Release caller ownership of one correlation future.

        A Future completed with an exception must have that exception
        retrieved before the final reference is dropped, otherwise asyncio
        reports "Future exception was never retrieved".  If the Future is
        still pending, cancellation is the correct local ownership release;
        it does not imply any rollback of a remote side effect.
        """
        if future.cancelled():
            return
        if future.done():
            future.exception()
            return
        future.cancel()

    async def _abandon_pending(
        self,
        invocation_id: str,
        connection_id: str,
        future: asyncio.Future[Any],
        *,
        multiplexer: ConnectionMultiplexer | None = None,
    ) -> None:
        """Remove local correlation ownership without remote semantics."""
        owner = multiplexer or self.multiplexer
        await owner.cancel(
            invocation_id,
            connection_id,
            expected_future=future,
        )
        self._drain_owned_future(future)

    async def _cancel_remote_and_abandon(
        self,
        connection_id: str,
        invocation_id: str,
        future: asyncio.Future[Any],
    ) -> None:
        """Best-effort remote cancel plus deterministic local cleanup."""
        try:
            await self.cancel(
                connection_id,
                invocation_id,
            )
        except Exception:
            # Cancellation cleanup must not replace the caller's original
            # TimeoutError/CancelledError with a secondary transport failure.
            pass
        finally:
            await self._abandon_pending(
                invocation_id,
                connection_id,
                future,
            )

    async def invoke(
        self,
        envelope: RealtimeEnvelope,
        *,
        timeout: Optional[float] = None,
        before_send: Callable[[RealtimeEnvelope], Awaitable[None] | None] | None = None,
        after_approval: DispatchAuthorityCheck | None = None,
    ) -> Any:
        if envelope.type != "capability.invoke":
            raise ValueError("RealtimeMultiplexer.invoke requires capability.invoke")
        if not envelope.connection_id:
            raise ValueError("capability.invoke requires connection_id")
        if not envelope.invocation_id:
            raise ValueError("capability.invoke requires invocation_id")

        effective_timeout = (
            self.default_timeout if timeout is None else float(timeout)
        )
        if effective_timeout <= 0:
            raise TimeoutError("Realtime invocation timeout must be > 0")

        socket = self.registry.require_active_socket(envelope.connection_id)
        if after_approval is not None:
            if self.registry.get(envelope.connection_id).metadata.get(CAPABILITY_AUTHORITY_V1) is not True:
                raise RemoteDispatchAuthorityUnavailable("The Client must support the final Tool authority check.")
            envelope = envelope.model_copy(update={"payload": {
                **envelope.payload, "dispatch_id": envelope.message_id,
            }})
        future = await self.multiplexer.register(
            envelope.invocation_id,
            envelope.connection_id,
        )

        if before_send is not None:
            try:
                checked = before_send(envelope)
                if isawaitable(checked):
                    await checked
                if self.registry.require_active_socket(envelope.connection_id) is not socket:
                    raise ConnectionStateError("The invocation connection changed before dispatch.")
                if future.done():
                    # Continuation can receive a terminal result from an earlier attempt.
                    return await future
            except BaseException:
                await self._abandon_pending(envelope.invocation_id, envelope.connection_id, future)
                raise

        authority = None
        if after_approval is not None:
            authority = _PendingDispatchAuthority(
                envelope, socket, future, after_approval,
                deadline=asyncio.get_running_loop().time() + effective_timeout,
            )
            self._dispatch_authority[envelope.invocation_id] = authority
        try:
            try:
                await socket.send_json(envelope.model_dump(mode="json"))
            except asyncio.CancelledError:
                await self._abandon_pending(envelope.invocation_id, envelope.connection_id, future)
                raise
            except Exception as exc:
                # A failed send leaves the wire outcome uncertain.
                await self._abandon_pending(envelope.invocation_id, envelope.connection_id, future)
                raise RemoteConnectionLost(envelope.connection_id, envelope.invocation_id) from exc

            try:
                return await asyncio.wait_for(asyncio.shield(future), timeout=effective_timeout)
            except (asyncio.TimeoutError, asyncio.CancelledError):
                await self._cancel_remote_and_abandon(envelope.connection_id, envelope.invocation_id, future)
                raise
        finally:
            if authority is not None and self._dispatch_authority.get(envelope.invocation_id) is authority:
                del self._dispatch_authority[envelope.invocation_id]

    async def _confirm_dispatch_authority(self, envelope: RealtimeEnvelope) -> bool:
        invocation_id = envelope.invocation_id
        pending = self._dispatch_authority.get(invocation_id)
        if pending is None or pending.checked or pending.terminal.done():
            return False
        request = pending.request
        fingerprint = request.payload.get("request_fingerprint")
        if (
            envelope.connection_id != request.connection_id
            or envelope.execution_id != request.execution_id
            or envelope.payload.get("dispatch_id") != request.message_id
            or not isinstance(fingerprint, str)
            or envelope.payload.get("request_fingerprint") != fingerprint
        ):
            return False
        pending.checked = True
        loop = asyncio.get_running_loop()
        remaining = pending.deadline - loop.time()
        if remaining <= 0:
            return False
        denial = None
        try:
            await asyncio.wait_for(pending.check(request), timeout=remaining)
        except asyncio.TimeoutError:
            return False
        except Exception as exc:
            denial = exc
        if (
            self._dispatch_authority.get(invocation_id) is not pending
            or pending.terminal.done()
            or loop.time() >= pending.deadline
            or not self.registry.is_active(request.connection_id)
            or self.registry.get_socket(request.connection_id) is not pending.socket
        ):
            return False

        result = RealtimeEnvelope(
            type="capability.authority.decision", message_id=f"authority-{request.message_id}",
            connection_id=request.connection_id, session_id=request.session_id,
            execution_id=request.execution_id, invocation_id=invocation_id, trace_id=request.trace_id,
            payload={"dispatch_id": request.message_id, "request_fingerprint": fingerprint,
                     "allowed": denial is None},
        )
        try:
            await pending.socket.send_json(result.model_dump(mode="json"))
        except Exception:
            await self.multiplexer.reject(
                invocation_id, RemoteConnectionLost(request.connection_id, invocation_id), request.connection_id,
                expected_future=pending.terminal,
            )
            return False
        pending.allowed = denial is None
        if denial is not None:
            await self.multiplexer.reject(
                invocation_id, denial, request.connection_id, expected_future=pending.terminal,
            )
        return True

    async def reconcile(
        self,
        envelope: RealtimeEnvelope,
        *,
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Query client-side invocation state without granting execution."""
        if envelope.type != "capability.reconcile":
            raise ValueError(
                "RealtimeMultiplexer.reconcile requires capability.reconcile"
            )
        if not envelope.connection_id:
            raise ValueError("capability.reconcile requires connection_id")
        if not envelope.invocation_id:
            raise ValueError("capability.reconcile requires invocation_id")

        effective_timeout = (
            self.default_timeout if timeout is None else float(timeout)
        )
        if effective_timeout <= 0:
            raise TimeoutError("Realtime reconciliation timeout must be > 0")

        socket = self.registry.require_active_socket(
            envelope.connection_id
        )
        correlation_id = self._reconciliation_correlation_id(
            envelope.invocation_id,
            envelope.connection_id,
        )
        future = await self.reconciliation_multiplexer.register(
            correlation_id,
            envelope.connection_id,
        )
        try:
            await socket.send_json(
                envelope.model_dump(mode="json")
            )
        except asyncio.CancelledError:
            await self._abandon_pending(
                correlation_id,
                envelope.connection_id,
                future,
                multiplexer=self.reconciliation_multiplexer,
            )
            raise
        except Exception as exc:
            failure = RemoteConnectionLost(
                envelope.connection_id,
                envelope.invocation_id,
            )
            await self._abandon_pending(
                correlation_id,
                envelope.connection_id,
                future,
                multiplexer=self.reconciliation_multiplexer,
            )
            raise failure from exc

        try:
            result = await asyncio.wait_for(
                asyncio.shield(future),
                timeout=effective_timeout,
            )
            return dict(result)
        except asyncio.TimeoutError:
            # Reconciliation timeout only abandons the query.  It must never
            # send capability.cancel because reconcile carries no execution
            # permission.
            await self._abandon_pending(
                correlation_id,
                envelope.connection_id,
                future,
                multiplexer=self.reconciliation_multiplexer,
            )
            raise
        except asyncio.CancelledError:
            # Same rule as timeout: reconciliation is query-only and caller
            # cancellation must not be converted into capability.cancel.
            await self._abandon_pending(
                correlation_id,
                envelope.connection_id,
                future,
                multiplexer=self.reconciliation_multiplexer,
            )
            raise

    async def cancel(
        self,
        connection_id: str,
        invocation_id: str,
    ) -> bool:
        cancelled = await self.multiplexer.cancel(invocation_id, connection_id)
        if not cancelled:
            return False

        socket = self.registry.get_socket(connection_id)
        if socket is None or not self.registry.is_active(connection_id):
            return True

        envelope = RealtimeEnvelope(
            type="capability.cancel",
            message_id=f"cancel-{invocation_id}",
            session_id=self.registry.session_for_connection(connection_id),
            connection_id=connection_id,
            invocation_id=invocation_id,
            payload={},
        )
        await socket.send_json(envelope.model_dump(mode="json"))
        return True

    async def handle_inbound(
        self,
        connection_id: str,
        envelope: RealtimeEnvelope,
    ) -> bool:
        correlated_types = {
            "capability.result",
            "capability.error",
            "capability.cancelled",
            "capability.progress",
            "capability.reconciliation",
            "capability.authority.check",
        }
        if envelope.type in correlated_types and envelope.connection_id != connection_id:
            raise ValueError(
                "Realtime envelope connection_id does not match transport connection"
            )

        if envelope.type in correlated_types and not self.registry.is_active(connection_id):
            return False

        if envelope.type == "capability.authority.check":
            return await self._confirm_dispatch_authority(envelope)

        if envelope.type == "capability.result":
            authority = self._dispatch_authority.get(envelope.invocation_id)
            if authority is not None and not authority.allowed:
                return False
            return await self.multiplexer.resolve(
                envelope.invocation_id or "",
                envelope.payload.get("output"),
                connection_id,
            )

        if envelope.type == "capability.error":
            message = str(envelope.payload.get("message", "Remote capability failed"))
            return await self.multiplexer.reject(
                envelope.invocation_id or "",
                RemoteCapabilityError(
                    message,
                    code=str(envelope.payload.get("code", "REMOTE_CAPABILITY_ERROR")),
                    details=envelope.payload.get("details"),
                    retryable=bool(envelope.payload.get("retryable", False)),
                ),
                connection_id,
            )

        if envelope.type == "capability.cancelled":
            return await self.multiplexer.cancel(
                envelope.invocation_id or "",
                connection_id,
            )

        if envelope.type == "capability.reconciliation":
            correlation_id = self._reconciliation_correlation_id(
                envelope.invocation_id or "",
                connection_id,
            )
            return await self.reconciliation_multiplexer.resolve(
                correlation_id,
                dict(envelope.payload),
                connection_id,
            )

        if envelope.type == "capability.progress":
            if self.progress_handler is None:
                return False
            if await self.multiplexer.connection_for_invocation(
                envelope.invocation_id or ""
            ) != connection_id:
                return False
            result = self.progress_handler(envelope)
            if asyncio.iscoroutine(result):
                await result
            return True

        if envelope.type == "connection.heartbeat":
            self.registry.heartbeat(connection_id)
            return True

        return False

    async def disconnect(
        self,
        connection_id: str,
        error: Optional[BaseException] = None,
    ) -> int:
        execution_failed = await self.multiplexer.fail_connection(
            connection_id,
            error,
        )
        reconciliation_failed = (
            await self.reconciliation_multiplexer.fail_connection(
                connection_id,
                error,
            )
        )
        return execution_failed + reconciliation_failed
