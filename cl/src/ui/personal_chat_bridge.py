"""PS-F02: opt-in personal chat safety without mutating legacy dirty sources.

This is an in-process admission fence, NOT a durable idempotency claim.
"""
from __future__ import annotations

from typing import Any

from .bridge import UIBridge, UIBridgeJSFacade


class PersonalChatBridge(UIBridge):
    """Fail-closed per-conversation Client POST fence with conservative GET-only readback."""

    def __init__(self, engine, hitl, client_runtime):
        super().__init__(engine, hitl, client_runtime)
        self._personal_attempts: dict[str, dict[str, Any]] = {}
        self._personal_reconciling: set[str] = set()

    def submit_prompt(self, text: str, files: list = None, conversation_id: str = None, memory_selection=None):
        # Reserve BEFORE spawning the worker, not after BUSY arrives on JS.
        with self._state_lock:
            if not self._client_runtime.ready:
                return super().submit_prompt(text, files, conversation_id, **({"memory_selection": memory_selection} if memory_selection is not None else {}))
            cid, _, _ = self.sessions.get_or_create(conversation_id)
            current = self._personal_attempts.get(cid)
            if current and current["state"] in ("QUEUED", "BUSY", "INDETERMINATE"):
                return {
                    "success": False,
                    "conversation_id": cid,
                    "error_code": "TURN_OUTCOME_UNKNOWN"
                    if current["state"] == "INDETERMINATE"
                    else "TURN_ALREADY_IN_PROGRESS",
                    "error": "Lượt gửi trước chưa xác định; chỉ được đọc lịch sử, không tự gửi lại.",
                }
            if cid in self._personal_reconciling:
                return {
                    "success": False, "conversation_id": cid,
                    "error_code": "RECONCILIATION_IN_PROGRESS",
                }
            generation = self._auth_generation
            self._personal_attempts[cid] = {
                "state": "QUEUED", "generation": generation, "execution_id": None,
                "server_turn_id": None, "turn_id_conflict": False,
            }
            try:
                result = super().submit_prompt(text, files, cid, **({"memory_selection": memory_selection} if memory_selection is not None else {}))
            except BaseException:
                self._personal_attempts.pop(cid, None)
                raise
            if not isinstance(result, dict) or not result.get("success"):
                self._personal_attempts.pop(cid, None)
            elif self._personal_attempts.get(cid, {}).get("state") == "QUEUED":
                self._personal_attempts[cid]["execution_id"] = result.get("execution_id")
            return result

    def render_block(self, *args, **kwargs):
        """Remember only the authenticated DIRECT SSE chunk's canonical turn."""
        data = kwargs.get("data")
        if (
            kwargs.get("role") == "assistant"
            and kwargs.get("btype") == "stream_content"
            and isinstance(data, dict)
            and data.get("object") == "gateway_stream_chunk"
        ):
            turn_id = data.get("turn_id")
            cid = kwargs.get("conversation_id")
            eid = kwargs.get("execution_id")
            generation = kwargs.get("auth_generation")
            if (
                isinstance(turn_id, str) and 0 < len(turn_id) <= 255
                and turn_id.strip() == turn_id
                and data.get("session_id") == cid
            ):
                with self._state_lock:
                    record = self._personal_attempts.get(cid)
                    if (
                        record and record["generation"] == generation
                        and generation == self._auth_generation
                        and record["execution_id"] in (None, eid)
                        and record["state"] in ("QUEUED", "BUSY")
                    ):
                        if record["server_turn_id"] not in (None, turn_id):
                            record["turn_id_conflict"] = True
                        else:
                            record["server_turn_id"] = turn_id
        return super().render_block(*args, **kwargs)

    def _emit_conversation_execution_state(
        self, conversation_id: str, execution_id: str, state: str, auth_generation: int,
    ):
        with self._state_lock:
            if auth_generation != self._auth_generation:
                return None
            record = self._personal_attempts.get(conversation_id)
            if record and record["generation"] == auth_generation:
                if record["execution_id"] not in (None, execution_id):
                    return None
                # An ambiguous terminal is sticky until authoritative proof.
                # Late BUSY/TERMINAL cannot silently reopen or unlock it.
                if record["state"] in ("INDETERMINATE", "TERMINAL", "FAILED", "CANCELLED"):
                    if state != record["state"]:
                        return None
                if state in ("BUSY", "INDETERMINATE", "TERMINAL", "FAILED", "CANCELLED"):
                    record["execution_id"] = execution_id
                    record["state"] = state
        return super()._emit_conversation_execution_state(
            conversation_id, execution_id, state, auth_generation
        )

    def _notify_identity_changed(self, authenticated: bool):
        with self._state_lock:
            self._personal_attempts.clear()
            self._personal_reconciling.clear()
            return super()._notify_identity_changed(authenticated)

    @staticmethod
    def _read_committed_turn(gateway, cid: str, turn_id: str) -> tuple[bool, int]:
        """Bounded Owner GET pages. Only SAME server turn's user+assistant prove commit."""
        cursor = 0
        user_seq = None
        assistant_seq = None
        count = 0
        for _ in range(4):
            rows = gateway.get_session_messages(cid, after_sequence=cursor, limit=500)
            if not isinstance(rows, list) or len(rows) > 500:
                raise ValueError("Invalid history page")
            last = cursor
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError("Invalid history row")
                seq = row.get("sequence")
                if type(seq) is not int or seq <= last:
                    raise ValueError("Noncanonical message sequence")
                if row.get("session_id") not in (None, cid):
                    raise ValueError("Foreign history row")
                last = seq
                if row.get("turn_id") == turn_id:
                    if row.get("role") == "user":
                        user_seq = seq if user_seq is None else -1
                    elif row.get("role") == "assistant":
                        assistant_seq = seq if assistant_seq is None else -1
            count += len(rows)
            if user_seq is not None and assistant_seq is not None:
                if user_seq > 0 and assistant_seq > user_seq:
                    return True, count
                raise ValueError("Ambiguous or reordered turn")
            if len(rows) < 500:
                break
            cursor = last
        return False, count

    def reconcile_indeterminate_turn(self, conversation_id: str):
        """Bounded Owner-only GET; prove only matching server-turn SQL commit.

        A missing canonical turn stays unknown; no automatic POST replay.
        """
        cid = str(conversation_id or "").strip()
        if not cid or len(cid) > 256:
            return {"success": False, "status": "INDETERMINATE", "error_code": "INVALID_CONVERSATION_ID"}
        with self._state_lock:
            record = self._personal_attempts.get(cid)
            if not record or record["state"] != "INDETERMINATE":
                return {"success": False, "status": "NOT_PENDING", "error_code": "NOT_INDETERMINATE"}
            if cid in self._personal_reconciling:
                return {
                    "success": False, "status": "INDETERMINATE",
                    "error_code": "RECONCILIATION_IN_PROGRESS",
                }
            generation = self._auth_generation
            execution_id = record["execution_id"]
            expected_turn_id = record.get("server_turn_id")
            turn_conflict = bool(record.get("turn_id_conflict"))
            self._personal_reconciling.add(cid)
        if execution_id:
            super()._emit_conversation_execution_state(
                cid, execution_id, "RECONCILING", generation
            )
        try:
            gateway = (
                getattr(self._client_runtime, "gateway", None)
                or getattr(self._engine, "gateway_client", None)
            )
            if not self._client_runtime.ready or gateway is None:
                raise RuntimeError("Authenticated Gateway client unavailable")
            if (
                isinstance(expected_turn_id, str)
                and not turn_conflict
                and callable(getattr(gateway, "get_session_messages", None))
            ):
                verified, message_count = self._read_committed_turn(
                    gateway, cid, expected_turn_id
                )
            else:
                # Older/uncorrelated stream: this read can never prove commit.
                session = gateway.get_session(cid)
                if (
                    not isinstance(session, dict)
                    or session.get("session_id") != cid
                    or not isinstance(session.get("messages"), list)
                ):
                    raise ValueError("Gateway readback identity/shape mismatch")
                message_count = len(session["messages"])
                verified = False
            with self._state_lock:
                current = self._personal_attempts.get(cid)
                if (
                    generation != self._auth_generation
                    or not current
                    or current["generation"] != generation
                    or current["execution_id"] != execution_id
                    or current.get("server_turn_id") != expected_turn_id
                    or current["state"] != "INDETERMINATE"
                ):
                    return {
                        "success": False, "status": "INDETERMINATE",
                        "resolved": False, "error_code": "OWNER_GENERATION_CHANGED",
                    }
                if verified and not current.get("turn_id_conflict"):
                    current["state"] = "RECOVERED_COMMITTED"
                else:
                    verified = False
            if verified:
                super()._emit_conversation_execution_state(
                    cid, execution_id, "RECOVERED_COMMITTED", generation
                )
                return {
                    "success": True, "conversation_id": cid,
                    "status": "RECOVERED_COMMITTED", "resolved": True,
                    "message_count": message_count,
                }
            return {
                "success": True,
                "conversation_id": cid,
                "status": "INDETERMINATE",
                "resolved": False,
                "message_count": message_count,
                "reason": "NO_AUTHORITATIVE_TURN_CORRELATION",
            }
        except Exception:
            # Never disclose another Owner's history, HTTP detail or token.
            return {
                "success": False, "status": "INDETERMINATE",
                "error_code": "GET_READBACK_UNAVAILABLE",
            }
        finally:
            with self._state_lock:
                # Old Owner's GET may not mutate new Owner's execution/UI.
                current = self._personal_attempts.get(cid)
                same_attempt = (
                    generation == self._auth_generation
                    and current is not None
                    and current["generation"] == generation
                    and current["execution_id"] == execution_id
                )
                if generation == self._auth_generation:
                    self._personal_reconciling.discard(cid)
                still_unknown = same_attempt and current["state"] == "INDETERMINATE"
            if still_unknown and execution_id:
                super()._emit_conversation_execution_state(
                    cid, execution_id, "INDETERMINATE", generation
                )


class PersonalChatJSFacade(UIBridgeJSFacade):
    """Small opt-in facade; preserves existing privileged method allowlist."""

    def submit_prompt(self, text: str, files: list = None, conversation_id: str = None, memory_selection=None):
        result = self._bridge.submit_prompt(text, files, conversation_id, **({"memory_selection": memory_selection} if memory_selection is not None else {}))
        # The existing frontend restores the draft/attachment queue in its
        # catch branch. A bare success:false silently discards the input.
        if isinstance(result, dict) and result.get("success") is False:
            code = result.get("error_code")
            if memory_selection is not None:
                raise RuntimeError("MEMORY_SELECTION_NOT_ACCEPTED")
            if code in {
                "TURN_OUTCOME_UNKNOWN",
                "TURN_ALREADY_IN_PROGRESS",
                "RECONCILIATION_IN_PROGRESS",
            }:
                raise RuntimeError(code)
        return result

    def reconcile_indeterminate_turn(self, conversation_id: str):
        return self._bridge.reconcile_indeterminate_turn(conversation_id)
