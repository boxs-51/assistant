// PS-F02: opt-in read-only reconciliation for an unresolved personal chat.
// No chat POST is issued by this module.
import {
  getActiveConversationId,
  getActiveExecutionState,
  getConversationExecutionState,
  isCurrentAuthGeneration,
  getAuthGeneration,
  beginConversationReconciliation,
  setConversationExecutionState,
} from './state/conversationStore.js';

function mountReconciliation() {
  const area = document.querySelector('.action-right');
  if (!area || document.getElementById('ps-f02-reconcile')) return;

  const button = document.createElement('button');
  button.id = 'ps-f02-reconcile';
  button.type = 'button';
  button.className = 'btn-primary-sm';
  button.textContent = 'Đối soát lịch sử';
  button.title = 'Chỉ đọc lịch sử; không gửi lại yêu cầu hoặc tự mở khóa.';
  button.hidden = true;

  const status = document.createElement('span');
  status.id = 'ps-f02-readback-status';
  status.setAttribute('role', 'status');
  status.setAttribute('aria-live', 'polite');
  status.style.fontSize = '0.75rem';
  status.style.maxWidth = '20rem';

  area.insertBefore(button, area.firstChild);
  area.appendChild(status);

  let reading = false;
  let readingConversationId = null;

  function refresh() {
    const pending = getActiveExecutionState()?.state === 'INDETERMINATE';
    button.hidden = !pending;
    button.disabled = !pending || reading;
    if (!pending && !reading &&
        getActiveExecutionState()?.state !== 'RECOVERED_COMMITTED') {
      status.textContent = '';
    }
  }

  button.addEventListener('click', async () => {
    const cid = getActiveConversationId();
    if (!cid || getActiveExecutionState()?.state !== 'INDETERMINATE' || reading) return;
    if (!window.pywebview?.api?.reconcile_indeterminate_turn) {
      status.textContent = 'Chưa có API đối soát chỉ đọc.';
      return;
    }
    const execution = getActiveExecutionState();
    const generation = getAuthGeneration();
    if (!beginConversationReconciliation(cid, execution.executionId, generation)) return;
    reading = true;
    readingConversationId = cid;
    status.textContent = 'Đang đọc lịch sử, không gửi lại...';
    refresh();
    try {
      const result = await window.pywebview.api.reconcile_indeterminate_turn(cid);
      if (getActiveConversationId() !== readingConversationId ||
          !isCurrentAuthGeneration(generation) ||
          getConversationExecutionState(cid).executionId !== execution.executionId) return;
      if (result?.success && result?.status === 'RECOVERED_COMMITTED' &&
          result?.resolved === true &&
          getConversationExecutionState(cid).state === 'RECOVERED_COMMITTED') {
        status.textContent = 'Đã xác minh lượt chat đã lưu. Có thể tiếp tục gửi tin nhắn mới.';
      } else if (result?.success && result?.status === 'INDETERMINATE') {
        const total = Number.isInteger(result.message_count) ? result.message_count : '?';
        status.textContent = 'Đã đọc ' + total + ' tin nhắn. Chưa thể xác minh lượt gửi; không tự gửi lại.';
      } else {
        status.textContent = 'Chưa đối soát được. Lượt gửi vẫn đang khóa an toàn.';
      }
    } catch {
      if (getActiveConversationId() === readingConversationId &&
          isCurrentAuthGeneration(generation)) {
        status.textContent = 'Không đọc được lịch sử. Lượt gửi vẫn đang khóa an toàn.';
      }
    } finally {
      const current = getConversationExecutionState(cid);
      if (isCurrentAuthGeneration(generation) &&
          current.executionId === execution.executionId &&
          current.state === 'RECONCILING') {
        setConversationExecutionState(cid, execution.executionId,
                                      'INDETERMINATE', generation);
      }
      reading = false;
      readingConversationId = null;
      refresh();
    }
  });

  function wrapStateHandler() {
    const previous = window.onConversationExecutionState;
    if (typeof previous !== 'function' || previous.__psF02Wrapped) return;
    const wrapped = (payload) => {
      // Prevent a late new BUSY event overwriting an unresolved execution.
      if (payload?.state === 'BUSY' && isCurrentAuthGeneration(payload?.auth_generation)) {
        const existing = getConversationExecutionState(payload?.conversation_id);
        if (existing.state === 'INDETERMINATE') {
          refresh();
          return false;
        }
      }
      const result = previous(payload);
      refresh();
      return result;
    };
    wrapped.__psF02Wrapped = true;
    window.onConversationExecutionState = wrapped;
  }

  window.addEventListener('clui:conversation-active-changed', refresh);
  window.addEventListener('pywebviewready', () => queueMicrotask(wrapStateHandler));
  queueMicrotask(wrapStateHandler);
  refresh();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', mountReconciliation, { once: true });
} else {
  mountReconciliation();
}
