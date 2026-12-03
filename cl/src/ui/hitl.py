import json
import logging
import threading
import time
import uuid

logger = logging.getLogger(__name__)


class HitlManager:
    def __init__(self, eval_js_cb, execution_local, timeout=300.0):
        self._eval_js = eval_js_cb
        self._execution_local = execution_local
        self._approval_lock = threading.RLock()
        self._approval_ui_lock = threading.Lock()
        self._pending_approvals = {}
        self._timeout = timeout

    @staticmethod
    def _coerce_choice(choice) -> bool:
        if isinstance(choice, bool):
            return choice
        if isinstance(choice, str):
            return choice.strip().lower() in {"1", "true", "yes", "approve"}
        return False

    def respond(self, choice: bool, approval_id: str = None):
        # PyWebView is a JSON boundary. Non-boolean/non-string objects must
        # never resolve a pending privileged approval through truthiness.
        if not isinstance(choice, (bool, str)):
            return False
        selected_id = approval_id.strip() if isinstance(approval_id, str) else approval_id
        if not selected_id:
            return False

        with self._approval_lock:
            pending = self._pending_approvals.get(selected_id)
            if (not pending or pending["resolved"]
                    or (pending.get("cancellation_event") is not None
                        and pending["cancellation_event"].is_set())):
                return False

            pending["resolved"] = True
            pending["response"] = self._coerce_choice(choice)
            pending["event"].set()
            return True

    def show_dialog(self, req_data: dict, *, cancellation_event=None) -> bool:
        request = (
            dict(req_data)
            if isinstance(req_data, dict)
            else {"message": str(req_data)}
        )
        approval_id = uuid.uuid4().hex
        request["approval_id"] = approval_id

        execution_id = getattr(self._execution_local, "execution_id", None)
        if execution_id:
            request["execution_id"] = execution_id

        # Waiting for the single UI surface is cancellable as well as
        # waiting for the currently displayed approval.
        if cancellation_event is None:
            self._approval_ui_lock.acquire()
        else:
            while not cancellation_event.is_set():
                if self._approval_ui_lock.acquire(timeout=0.05):
                    break
            else:
                return False
        try:
            if cancellation_event is not None and cancellation_event.is_set():
                return False
            event = threading.Event()
            pending = {
                "event": event,
                "response": None,
                "resolved": False,
                "execution_id": execution_id,
                "cancellation_event": cancellation_event,
            }
            with self._approval_lock:
                self._pending_approvals[approval_id] = pending

            try:
                displayed_id = self._eval_js(
                    "window.showApprovalBar && window.showApprovalBar("
                    + json.dumps(request, ensure_ascii=False)
                    + ")"
                )
                if displayed_id != approval_id:
                    logger.warning(
                        "HITL approval UI display acknowledgement mismatch; "
                        "failing closed: expected=%s actual=%r",
                        approval_id,
                        displayed_id,
                    )
                    return False

                if cancellation_event is None:
                    completed = event.wait(timeout=self._timeout)
                else:
                    deadline = time.monotonic() + self._timeout
                    completed = False
                    while not cancellation_event.is_set():
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            break
                        if event.wait(timeout=min(remaining, 0.05)):
                            completed = True
                            break
                with self._approval_lock:
                    response = pending.get("response") if completed else False
            finally:
                with self._approval_lock:
                    self._pending_approvals.pop(approval_id, None)

            hidden = self._eval_js(
                "window.hideApprovalBar && window.hideApprovalBar("
                + json.dumps(approval_id)
                + ")"
            )
            if hidden is not True:
                logger.warning(
                    "HITL approval UI hide dispatch failed: %s",
                    approval_id,
                )
            return bool(response) and (
                cancellation_event is None or not cancellation_event.is_set()
            )
        finally:
            self._approval_ui_lock.release()
