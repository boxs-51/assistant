// js/app.js

import {
  renderBlock,
  showPendingIndicator,
  removePendingIndicator,
  clearConversationConsole,
  replaceConversationHistory,
} from './components/console.js';
import { initApprovalBar, showApprovalBar, hideApprovalBar } from './components/approvalBar.js';
import {
  initInputFrame,
  setInputState,
  getTextDraft,
  setTextDraft,
  hasUnsentAttachments,
  resetInputForIdentity,
} from './components/inputFrame.js';
import { initSidebar, SessionsPage } from './components/sidebar.js';
import { initEditor } from './components/editor.js';
import { initResizers } from './components/resizer.js';
import { initGatewayPanel, resetGatewayPanelIdentity } from './components/gatewayPanel.js';
import {
  beginConversationSelection,
  createNewConversation,
  getActiveConversationId,
  getAuthGeneration,
  getMemorySelection,
  consumeMemorySelection,
  clearMemorySelection,
  getConversationDraftText,
  restoreConversationDraftAfterSubmitFailure,
  getActiveExecutionState,
  isCurrentSelection,
  markSelectionReady,
  markSelectionError,
  resetConversationState,
  setConversationDraftText,
  setConversationExecutionState,
  shouldAcceptConversationEvent,
} from './state/conversationStore.js';

const canonicalObjectUrls = new Set();

async function resolveCanonicalAssetContent(attachment, options = {}) {
  const generation = getAuthGeneration();
  const assetId = attachment?.asset_id;
  if (!assetId) return null;
  if (!window.pywebview?.api?.read_asset_content) {
    throw new Error('Canonical asset content resolver is unavailable.');
  }
  const maxBytes = options?.maxBytes ?? null;
  const result = await window.pywebview.api.read_asset_content(
    assetId,
    null,
    maxBytes,
    generation,
  );
  if (generation !== getAuthGeneration() || result?.auth_generation !== generation) {
    throw new Error('Asset identity changed.');
  }
  if (!result?.success) {
    throw new Error(result?.error || 'Unable to read canonical asset content.');
  }
  return result.data;
}

function base64ToObjectUrl(base64Data, mimeType) {
  const binary = atob(base64Data || '');
  const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0));
  return URL.createObjectURL(new Blob([bytes], {
    type: mimeType || 'application/octet-stream',
  }));
}

async function createCanonicalAssetObjectUrl(attachment, options = {}) {
  const generation = getAuthGeneration();
  const content = await resolveCanonicalAssetContent(attachment, options);
  if (!content || generation !== getAuthGeneration()) return null;
  const url = base64ToObjectUrl(content.base64_data, content.mime_type);
  canonicalObjectUrls.add(url);
  return {
    url,
    content,
  };
}

function notifyActiveConversationChanged() {
  if (typeof window.dispatchEvent === 'function') {
    window.dispatchEvent(new Event('clui:conversation-active-changed'));
  }
}

function syncActiveConversationExecutionUi() {
  const execution = getActiveExecutionState();
  if (execution?.state === 'BUSY') {
    setInputState(false);
    showPendingIndicator();
  } else if (execution?.state === 'INDETERMINATE' || execution?.state === 'RECONCILING') {
    // An ambiguous POST must not become an implicit resend of the same turn.
    removePendingIndicator();
    setInputState(false);
  } else {
    removePendingIndicator();
    setInputState(true);
  }
}

function persistActiveTextDraft() {
  const active = getActiveConversationId();
  if (!active) return;
  setConversationDraftText(active, getTextDraft());
}

function restoreConversationTextDraft(conversationId) {
  setTextDraft(conversationId ? getConversationDraftText(conversationId) : '');
}

function canSwitchConversation(targetConversationId) {
  const active = getActiveConversationId();
  if (active === targetConversationId) return true;
  return !hasUnsentAttachments();
}

async function selectConversation(sessionId) {
  if (!window.pywebview?.api?.get_session) {
    throw new Error('Session detail API is unavailable.');
  }

  persistActiveTextDraft();
  const selection = beginConversationSelection(sessionId);
  setTextDraft('');
  clearConversationConsole();
  removePendingIndicator();
  setInputState(false);
  notifyActiveConversationChanged();

  try {
    const session = await window.pywebview.api.get_session(sessionId);
    if (!isCurrentSelection(sessionId, selection.generation)) return false;
    if (!session || String(session.session_id || '') !== sessionId) {
      throw new Error('Session identity mismatch.');
    }

    replaceConversationHistory(session.messages || []);
    markSelectionReady(sessionId, selection.generation);
    restoreConversationTextDraft(sessionId);
    syncActiveConversationExecutionUi();
    notifyActiveConversationChanged();
    return true;
  } catch (error) {
    if (isCurrentSelection(sessionId, selection.generation)) {
      markSelectionError(sessionId, selection.generation, String(error?.message || error));
      clearConversationConsole();
      removePendingIndicator();
      restoreConversationTextDraft(sessionId);
      setInputState(false);
    }
    throw error;
  }
}

function startNewConversation() {
  persistActiveTextDraft();
  const selection = createNewConversation();
  setTextDraft('');
  clearConversationConsole();
  removePendingIndicator();
  setInputState(true);
  notifyActiveConversationChanged();
  return selection.conversationId;
}

function handleConversationBlock(payload) {
  if (!shouldAcceptConversationEvent(payload)) return false;
  renderBlock(payload);
  return true;
}

function handleConversationExecutionState(payload) {
  const applied = setConversationExecutionState(
    payload?.conversation_id,
    payload?.execution_id,
    payload?.state,
    payload?.auth_generation,
  );
  if (!applied) return false;
  if (payload?.conversation_id === getActiveConversationId()) {
    syncActiveConversationExecutionUi();
  }
  return true;
}

function handleConversationIdentityChanged(payload = {}) {
  resetConversationState(payload?.generation);
  resetGatewayPanelIdentity();
  for (const url of canonicalObjectUrls) URL.revokeObjectURL(url);
  canonicalObjectUrls.clear();
  clearConversationConsole();
  removePendingIndicator();
  resetInputForIdentity(Boolean(payload?.authenticated), getAuthGeneration());
  notifyActiveConversationChanged();
  setTimeout(() => {
    SessionsPage.load();
  }, 0);
}

function syncMemorySelectionNotice() {
  const notice = document.getElementById('next-memory-notice');
  const label = document.getElementById('next-memory-label');
  const selection = getMemorySelection();
  if (notice) notice.hidden = !selection;
  if (label) label.textContent = selection
    ? `${selection.refs.length} Memory selected for next DIRECT chat; sent to model, tools disabled.`
    : '';
}

function setupApp() {
  window.onConversationBlock = handleConversationBlock;
  window.onConversationExecutionState = handleConversationExecutionState;
  window.onConversationIdentityChanged = handleConversationIdentityChanged;

  initSidebar({
    canSwitch: canSwitchConversation,
    isActive: (sessionId) => getActiveConversationId() === sessionId,
    selectSession: selectConversation,
    newChat: startNewConversation,
  });
  initEditor();
  initResizers();
  initApprovalBar();
  initGatewayPanel();

  window.addEventListener('clui:conversation-active-changed', syncActiveConversationExecutionUi);
  window.addEventListener('clui:memory-selection-changed', syncMemorySelectionNotice);
  document.getElementById('next-memory-clear')?.addEventListener('click', clearMemorySelection);
  syncMemorySelectionNotice();

  initInputFrame(async (text, files) => {
    if (!window.pywebview?.api?.submit_prompt) {
      throw new Error('Gateway submit API is unavailable.');
    }

    let conversationId = getActiveConversationId();
    if (!conversationId) {
      conversationId = createNewConversation().conversationId;
      clearConversationConsole();
      notifyActiveConversationChanged();
    }
    setConversationDraftText(conversationId, text);
    const generation = getAuthGeneration();
    // Consume once even if submit fails; explicit re-selection is required.
    const selected = consumeMemorySelection(conversationId);
    try {
      const result = selected
        ? await window.pywebview.api.submit_prompt(text, files, conversationId, selected)
        : await window.pywebview.api.submit_prompt(text, files, conversationId);
      if (result?.success === false) throw new Error('Chat submission not accepted.');
      if (generation !== getAuthGeneration()) return result;
      setConversationDraftText(conversationId, '');
      return result;
    } catch (error) {
      if (generation !== getAuthGeneration()) throw error;
      const restoreVisibleText = restoreConversationDraftAfterSubmitFailure(
        conversationId,
        text,
      );
      if (restoreVisibleText) {
        setTextDraft(text);
      }
      throw error;
    }
  });

  // Legacy non-conversation-scoped callbacks remain available for bounded
  // non-chat UI surfaces. Primary chat lifecycle uses the scoped handlers above.
  window.renderBlock = renderBlock;
  window.resolveCanonicalAssetContent = resolveCanonicalAssetContent;
  window.createCanonicalAssetObjectUrl = createCanonicalAssetObjectUrl;
  window.showPendingIndicator = showPendingIndicator;
  window.removePendingIndicator = removePendingIndicator;
  window.showApprovalBar = showApprovalBar;
  window.hideApprovalBar = hideApprovalBar;
  window.setInputState = setInputState;
}

if (window.pywebview) {
  setupApp();
} else {
  window.addEventListener('pywebviewready', setupApp);
}
