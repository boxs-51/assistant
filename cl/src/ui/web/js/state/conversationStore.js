const conversations = new Map();

let activeConversationId = null;
let selectionGeneration = 0;
let authGeneration = 0;

function normalizeId(value) {
  const normalized = String(value || '').trim();
  if (!normalized) throw new Error('conversation_id is required');
  if (normalized.length > 256) throw new Error('conversation_id is too long');
  return normalized;
}

function ensureConversation(conversationId) {
  const id = normalizeId(conversationId);
  if (!conversations.has(id)) {
    conversations.set(id, {
      conversationId: id,
      selectionGeneration: 0,
      selectionState: 'IDLE',
      selectionError: null,
      executionId: null,
      executionState: 'IDLE',
      draftText: '',
    });
  }
  return conversations.get(id);
}

function newConversationId() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();

  const bytes = new Uint8Array(16);
  if (globalThis.crypto?.getRandomValues) {
    globalThis.crypto.getRandomValues(bytes);
  } else {
    for (let index = 0; index < bytes.length; index += 1) {
      bytes[index] = Math.floor(Math.random() * 256);
    }
  }
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (value) => value.toString(16).padStart(2, '0'));
  return [
    hex.slice(0, 4).join(''),
    hex.slice(4, 6).join(''),
    hex.slice(6, 8).join(''),
    hex.slice(8, 10).join(''),
    hex.slice(10, 16).join(''),
  ].join('-');
}

export function beginConversationSelection(conversationId) {
  clearMemorySelection();
  const id = normalizeId(conversationId);
  selectionGeneration += 1;
  activeConversationId = id;
  const record = ensureConversation(id);
  record.selectionGeneration = selectionGeneration;
  record.selectionState = 'LOADING_HISTORY';
  record.selectionError = null;
  return { conversationId: id, generation: selectionGeneration };
}

export function createNewConversation() {
  clearMemorySelection();
  const id = newConversationId();
  selectionGeneration += 1;
  activeConversationId = id;
  const record = ensureConversation(id);
  record.selectionGeneration = selectionGeneration;
  record.selectionState = 'NEW_DRAFT';
  record.selectionError = null;
  return { conversationId: id, generation: selectionGeneration };
}

export function getActiveConversationId() {
  return activeConversationId;
}

export function setConversationDraftText(conversationId, text) {
  const record = ensureConversation(conversationId);
  record.draftText = String(text ?? '');
  return record.draftText;
}

export function getConversationDraftText(conversationId) {
  if (!conversationId) return '';
  try {
    const id = normalizeId(conversationId);
    return conversations.get(id)?.draftText || '';
  } catch {
    return '';
  }
}

export function restoreConversationDraftAfterSubmitFailure(conversationId, text) {
  const id = normalizeId(conversationId);
  setConversationDraftText(id, text);
  return activeConversationId === id;
}

export function isCurrentSelection(conversationId, generation) {
  return activeConversationId === String(conversationId || '')
    && selectionGeneration === generation;
}

export function markSelectionReady(conversationId, generation) {
  if (!isCurrentSelection(conversationId, generation)) return false;
  const record = ensureConversation(conversationId);
  record.selectionState = 'ACTIVE_READY';
  record.selectionError = null;
  return true;
}

export function markSelectionError(conversationId, generation, error) {
  if (!isCurrentSelection(conversationId, generation)) return false;
  const record = ensureConversation(conversationId);
  record.selectionState = 'LOAD_ERROR';
  record.selectionError = String(error || 'Session load failed');
  return true;
}

export function isCurrentAuthGeneration(generation) {
  if (generation === null || generation === undefined) return true;
  return Number(generation) === authGeneration;
}

export function setConversationExecutionState(conversationId, executionId, state, generation = null) {
  if (!isCurrentAuthGeneration(generation)) return false;
  let id;
  try {
    id = normalizeId(conversationId);
  } catch {
    return false;
  }
  const normalizedExecutionId = String(executionId || '').trim();
  if (!normalizedExecutionId) return false;

  const record = ensureConversation(id);
  const normalizedState = String(state || '').toUpperCase();
  if (normalizedState === 'BUSY') {
    if (record.executionState === 'BUSY') {
      return record.executionId === normalizedExecutionId;
    }
    if (['INDETERMINATE', 'RECONCILING'].includes(record.executionState)) return false;
    if (record.executionState === 'RECOVERED_COMMITTED' &&
        record.executionId === normalizedExecutionId) return false;
    record.executionId = normalizedExecutionId;
    record.executionState = 'BUSY';
    return true;
  }

  if (!record.executionId || record.executionId !== normalizedExecutionId) return false;

  if (normalizedState === 'RECONCILING') {
    if (record.executionState === 'RECONCILING') return true;
    if (record.executionState !== 'INDETERMINATE') return false;
    record.executionState = 'RECONCILING';
    return true;
  }
  if (normalizedState === 'RECOVERED_COMMITTED') {
    if (record.executionState !== 'RECONCILING') return false;
    record.executionState = 'RECOVERED_COMMITTED';
    return true;
  }
  if (normalizedState === 'INDETERMINATE' &&
      record.executionState === 'RECONCILING') {
    record.executionState = 'INDETERMINATE';
    return true;
  }
  if (['INDETERMINATE', 'RECONCILING', 'RECOVERED_COMMITTED'].includes(
      record.executionState)) return false;

  const terminalStates = new Set(['TERMINAL', 'FAILED', 'INDETERMINATE', 'CANCELLED']);
  if (!terminalStates.has(normalizedState)) return false;
  record.executionState = normalizedState;
  return true;
}

export function beginConversationReconciliation(conversationId, executionId, generation = null) {
  // UI-only singleflight. The Python Owner bridge is the authoritative lock.
  if (!isCurrentAuthGeneration(generation)) return false;
  let id;
  try { id = normalizeId(conversationId); } catch { return false; }
  if (activeConversationId !== id) return false;
  const record = ensureConversation(id);
  if (record.executionId !== executionId ||
      record.executionState !== 'INDETERMINATE') return false;
  return setConversationExecutionState(id, executionId, 'RECONCILING', generation);
}

export function getConversationExecutionState(conversationId) {
  if (!conversationId || !conversations.has(conversationId)) {
    return { executionId: null, state: 'IDLE' };
  }
  const record = conversations.get(conversationId);
  return {
    executionId: record.executionId,
    state: record.executionState,
  };
}

export function getActiveExecutionState() {
  return getConversationExecutionState(activeConversationId);
}

export function shouldAcceptConversationEvent(payload) {
  if (!isCurrentAuthGeneration(payload?.auth_generation)) return false;
  const conversationId = String(payload?.conversation_id || '').trim();
  if (!conversationId || conversationId !== activeConversationId) return false;

  const executionId = String(payload?.execution_id || '').trim();
  if (!executionId) return true;

  const record = ensureConversation(conversationId);
  return !record.executionId || record.executionId === executionId;
}

export function resetConversationState(nextAuthGeneration = null) {
  clearMemorySelection();
  conversations.clear();
  activeConversationId = null;
  selectionGeneration += 1;
  const parsedGeneration = Number(nextAuthGeneration);
  if (Number.isInteger(parsedGeneration) && parsedGeneration >= 0) {
    authGeneration = parsedGeneration;
  } else {
    authGeneration += 1;
  }
  return authGeneration;
}

export function getAuthGeneration() {
  return authGeneration;
}

// Only explicit per-turn reference pins live here; never Memory content.
let pendingMemory = null;

function notifyMemorySelectionChanged() {
  if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
    window.dispatchEvent(new Event('clui:memory-selection-changed'));
  }
}

export function clearMemorySelection() {
  pendingMemory = null;
  notifyMemorySelectionChanged();
}

export function getMemorySelectionContext() {
  return { conversationId: activeConversationId, generation: selectionGeneration,
    authGeneration };
}

export function stageMemorySelection(sessionId, ref, context) {
  if (!context || context.authGeneration !== authGeneration
      || !isCurrentSelection(sessionId, context.generation)
      || context.conversationId !== sessionId
      || conversations.get(sessionId)?.selectionState !== 'ACTIVE_READY'
      || typeof ref?.memory_id !== 'string' || !/^[0-9a-f]{64}$/.test(ref.memory_id)
      || !Number.isInteger(ref.expected_revision) || ref.expected_revision < 0
      || ref.expected_revision > 2147483647) return false;
  const refs = (pendingMemory?.refs || []).filter(item => item.memory_id !== ref.memory_id);
  if (refs.length >= 4) return false;
  refs.push({ memory_id: ref.memory_id, expected_revision: ref.expected_revision });
  pendingMemory = { session_id: sessionId, auth_generation: authGeneration, refs };
  notifyMemorySelectionChanged();
  return true;
}

export function getMemorySelection() {
  if (!pendingMemory || pendingMemory.session_id !== activeConversationId
      || pendingMemory.auth_generation !== authGeneration) return null;
  return { ...pendingMemory, refs: pendingMemory.refs.map(ref => ({ ...ref })) };
}

export function consumeMemorySelection(sessionId) {
  const selection = getMemorySelection();
  if (!selection || selection.session_id !== sessionId) return null;
  clearMemorySelection();
  return selection;
}
