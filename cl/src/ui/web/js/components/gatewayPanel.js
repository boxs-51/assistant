import { safeEnum } from '../utils/security.js';
import { getAuthGeneration, getActiveConversationId, getMemorySelectionContext, stageMemorySelection, clearMemorySelection } from '../state/conversationStore.js';

const state = {
  snapshot: null,
  activeTab: 'overview',
  selectedTool: null,
  authMode: 'login',
};
let agentPollTimer = null;
let agentMonitor = null;
let agentStart = null;

const RISK_PRESENTATION_VALUES = ['low', 'medium', 'high', 'critical'];

function normalizeRiskPresentation(value) {
  return safeEnum(value, RISK_PRESENTATION_VALUES, 'medium');
}

const escapeHtml = (value = '') => String(value)
  .replaceAll('&', '&amp;')
  .replaceAll('<', '&lt;')
  .replaceAll('>', '&gt;')
  .replaceAll('"', '&quot;')
  .replaceAll("'", '&#039;');

function resultText(value) {
  return typeof value === 'string' ? value : JSON.stringify(value, null, 2);
}

function setOutput(panel, value, error = false) {
  const output = panel.querySelector('#studio-output');
  output.textContent = resultText(value);
  output.classList.toggle('error', error);
}

async function callBridge(method, ...args) {
  const target = window.pywebview?.api?.[method];
  if (!target) throw new Error(`Bridge method '${method}' chưa sẵn sàng.`);
  const response = await target(...args);
  if (response?.success === false) throw new Error(response.error || 'Thao tác thất bại.');
  return response?.data ?? response;
}

function capabilityItems(kind) {
  return (state.snapshot?.capabilities || []).filter(item => item.kind === kind);
}

function renderOverview(panel) {
  const view = panel.querySelector('[data-view="overview"]');
  const gateway = state.snapshot?.gateway || {};
  const preferences = state.snapshot?.preferences || {};
  const connected = Boolean(gateway.connected);
  const ownerOnly = Boolean(gateway.owner_only);
  const principalLabel = gateway.principal_type === 'guest' ? 'Guest' : 'User';
  const agents = state.snapshot?.agents || [];
  view.innerHTML = `
    <div class="studio-card status-card">
      <div><span class="studio-kicker">GATEWAY</span><h3>${connected ? `Connected · ${principalLabel}` : (gateway.auth_required ? 'Sign in required' : 'Disconnected')}</h3></div>
      <span class="studio-dot ${connected ? 'online' : ''}"></span>
    </div>
    ${gateway.error ? `<div class="studio-alert">${escapeHtml(gateway.error)}</div>` : ''}
    ${connected && gateway.principal_type === 'user' ? `<button id="studio-logout" class="gateway-button secondary wide">${ownerOnly ? "Sign out" : "Sign out and continue as guest"}</button>` : ''}
    <div class="studio-card">
      <span class="studio-kicker">CHAT RUNTIME</span>
      <label>Provider</label>
      <select id="studio-provider">
        ${['gemini', 'openai', 'ollama', 'mock'].map(name => `<option ${preferences.provider === name ? 'selected' : ''}>${name}</option>`).join('')}
      </select>
      <label>Model</label>
      <div class="studio-inline">
        <input id="studio-model" list="studio-model-options" value="${escapeHtml(preferences.model || '')}" placeholder="Model ID">
        <datalist id="studio-model-options"></datalist>
        <button id="studio-load-models" class="gateway-button secondary">Load</button>
      </div>
      <label class="studio-toggle">
        <input id="studio-agent-enabled" type="checkbox" ${preferences.agent_enabled ? 'checked' : ''}>
        <span>Use server Agent</span>
      </label>
      <label>Chat agent</label>
      <select id="studio-agent-id" ${preferences.agent_enabled ? '' : 'disabled'}>
        <option value="">No agent selected (fallback to chat_direct)</option>
        ${agents.map(agent => `<option value="${escapeHtml(agent.name)}" ${preferences.agent_id === agent.name ? 'selected' : ''}>${escapeHtml(agent.name)}</option>`).join('')}
      </select>
      <button id="studio-save-runtime" class="gateway-button primary wide">Use for chat & agents</button>
    </div>
    <div class="studio-card studio-summary">
      <div><strong>${mergedSkills().length}</strong><span>Skills</span></div>
      <div><strong>${mergedTools().length}</strong><span>Tools</span></div>
      <div><strong>${state.snapshot?.agents?.length || 0}</strong><span>Agents</span></div>
    </div>
  `;

  view.querySelector('#studio-logout')?.addEventListener('click', async () => {
    try {
      await callBridge('logout');
      await refresh(panel, 'overview');
      setOutput(panel, { message: ownerOnly ? 'Signed out. Sign in as Owner to continue.' : 'Signed out. A guest session is now active.' });
    } catch (error) {
      setOutput(panel, error.message, true);
    }
  });

  view.querySelector('#studio-load-models').addEventListener('click', async () => {
    try {
      const provider = view.querySelector('#studio-provider').value;
      const response = await callBridge('list_models', provider);
      const models = Array.isArray(response) ? response : (response?.data || []);
      view.querySelector('#studio-model-options').innerHTML = models
        .map(item => `<option value="${escapeHtml(item.id || item.name || '')}"></option>`)
        .join('');
      setOutput(panel, { loaded_models: models.length, provider });
    } catch (error) {
      setOutput(panel, error.message, true);
    }
  });

  view.querySelector('#studio-agent-enabled').addEventListener('change', event => {
    view.querySelector('#studio-agent-id').disabled = !event.target.checked;
  });

  view.querySelector('#studio-save-runtime').addEventListener('click', async () => {
    try {
      const data = await callBridge('set_chat_preferences', {
        provider: view.querySelector('#studio-provider').value,
        model: view.querySelector('#studio-model').value,
        agent_enabled: view.querySelector('#studio-agent-enabled').checked,
        agent_id: view.querySelector('#studio-agent-id').value || null,
      });
      state.snapshot.preferences = data;
      setOutput(panel, { message: 'Chat runtime updated', ...data });
    } catch (error) {
      setOutput(panel, error.message, true);
    }
  });
}

function mergedSkills() {
  const byName = new Map();
  (state.snapshot?.skills || []).forEach(skill => byName.set(skill.name, skill));
  capabilityItems('SKILL').forEach(item => {
    const definition = item.definition || {};
    const name = item.capability_id || definition.name;
    byName.set(name, {
      ...(byName.get(name) || {}),
      name,
      description: definition.description || byName.get(name)?.description,
      base_risk: definition.metadata?.base_risk ?? byName.get(name)?.base_risk ?? 'MEDIUM',
      loaded: true,
      callerPublished: definition.source === 'HTTP_CALLER' &&
        definition.metadata?.provenance === 'HTTP_CALLER' &&
        definition.metadata?.server_managed === false,
      serverManaged: !(definition.source === 'HTTP_CALLER' &&
        definition.metadata?.provenance === 'HTTP_CALLER' &&
        definition.metadata?.server_managed === false),
    });
  });
  return [...byName.values()];
}

function renderSkills(panel) {
  const view = panel.querySelector('[data-view="skills"]');
  const skills = mergedSkills();
  view.innerHTML = `
    <div class="studio-section-head"><div><span class="studio-kicker">WORKFLOWS</span><h3>Skills</h3></div><span>${skills.length} discovered</span></div>
    <div class="studio-list">
      ${skills.length ? skills.map(skill => `
        <article class="studio-card resource-card">
          <div class="resource-title"><strong>${escapeHtml(skill.name)}</strong><span class="risk ${normalizeRiskPresentation(skill.base_risk)}">${normalizeRiskPresentation(skill.base_risk).toUpperCase()}</span></div>
          <p>${escapeHtml(skill.description || '')}</p>
          <button class="gateway-button ${skill.loaded ? 'secondary' : 'primary'}" ${skill.serverManaged ? 'disabled' : `data-skill="${escapeHtml(skill.name)}" data-action="${skill.callerPublished ? 'revoke' : skill.loaded ? 'deactivate' : 'activate'}"`}>
            ${skill.serverManaged ? 'Server ready' : (skill.callerPublished ? 'Revoke (permanent)' : skill.loaded ? 'Unload' : 'Activate')}
          </button>
        </article>`).join('') : '<div class="studio-empty">Không tìm thấy Skill.</div>'}
    </div>
  `;
  view.querySelectorAll('[data-skill]').forEach(button => {
    button.addEventListener('click', async () => {
      button.disabled = true;
      try {
        const action = button.dataset.action;
        if (action === 'revoke' && !window.confirm('Thu hoi Skill vinh vien? ID nay khong the kich hoat lai theo chinh sach hien tai.')) {
          button.disabled = false;
          return;
        }
        const method = action === 'activate' ? 'activate_skill' : 'deactivate_skill';
        if (action === 'revoke') await callBridge(method, button.dataset.skill, true);
        else await callBridge(method, button.dataset.skill);
        await refresh(panel, 'skills');
        setOutput(panel, `${button.dataset.skill}: ${button.dataset.action} thành công.`);
      } catch (error) {
        button.disabled = false;
        setOutput(panel, error.message, true);
      }
    });
  });
}

function mergedTools() {
  const byName = new Map();
  (state.snapshot?.tools || []).forEach(tool => byName.set(tool.name, tool));
  capabilityItems('TOOL').forEach(item => {
    const definition = item.definition || {};
    const name = item.capability_id || definition.name;
    byName.set(name, {
      ...(byName.get(name) || {}),
      name,
      description: definition.description || byName.get(name)?.description,
      parameters: definition.parameters || definition.input_schema || byName.get(name)?.parameters || { type: 'object' },
      source: definition.source || byName.get(name)?.source || 'SERVER',
      available: (item.implementations || []).some(impl => ['ENABLED', 'DEGRADED'].includes(impl.state)),
    });
  });
  return [...byName.values()];
}

function schemaInputs(schema = {}) {
  const properties = schema.properties || {};
  const required = new Set(schema.required || []);
  if (!Object.keys(properties).length) {
    return '<div class="studio-empty">Tool không yêu cầu tham số.</div>';
  }
  return Object.entries(properties).map(([name, spec]) => `
    <label>${escapeHtml(spec.title || name)}${required.has(name) ? ' *' : ''}</label>
    <input data-arg="${escapeHtml(name)}" data-type="${escapeHtml(spec.type || 'string')}" placeholder="${escapeHtml(spec.description || spec.type || '')}">
  `).join('');
}

function renderTools(panel) {
  const view = panel.querySelector('[data-view="tools"]');
  const tools = mergedTools();
  view.innerHTML = `
    <div class="studio-section-head"><div><span class="studio-kicker">CAPABILITIES</span><h3>Tools</h3></div><span>${tools.length} available</span></div>
    <div class="studio-list tool-list">
      ${tools.map(tool => `
        <button class="studio-card tool-card" data-tool="${escapeHtml(tool.name)}">
          <span><strong>${escapeHtml(tool.name)}</strong><small>${escapeHtml(tool.source || 'TOOL')}</small></span>
          <p>${escapeHtml(tool.description || '')}</p>
        </button>`).join('') || '<div class="studio-empty">Không tìm thấy Tool.</div>'}
    </div>
    <div id="tool-runner" class="studio-card tool-runner hidden"></div>
  `;
  view.querySelectorAll('[data-tool]').forEach(button => {
    button.addEventListener('click', () => {
      state.selectedTool = tools.find(tool => tool.name === button.dataset.tool);
      const runner = view.querySelector('#tool-runner');
      runner.classList.remove('hidden');
      runner.innerHTML = `
        <div class="studio-section-head"><h3>Run ${escapeHtml(state.selectedTool.name)}</h3><span>${escapeHtml(state.selectedTool.base_risk || 'HITL')}</span></div>
        <div id="tool-args">${schemaInputs(state.selectedTool.parameters)}</div>
        <button id="run-selected-tool" class="gateway-button primary wide">Run tool</button>
      `;
      runner.querySelector('#run-selected-tool').addEventListener('click', async () => {
        try {
          const args = {};
          runner.querySelectorAll('[data-arg]').forEach(input => {
            if (!input.value) return;
            const type = input.dataset.type;
            if (type === 'number' || type === 'integer') args[input.dataset.arg] = Number(input.value);
            else if (type === 'boolean') args[input.dataset.arg] = ['true', '1', 'yes'].includes(input.value.toLowerCase());
            else if (type === 'object' || type === 'array') args[input.dataset.arg] = JSON.parse(input.value);
            else args[input.dataset.arg] = input.value;
          });
          const result = await callBridge('execute_tool', state.selectedTool.name, args);
          setOutput(panel, result);
          await refresh(panel, 'tools');
        } catch (error) {
          setOutput(panel, error.message, true);
        }
      });
    });
  });
}

function assignmentOptions(items, field) {
  return items.map(item => `
    <label class="studio-check"><input type="checkbox" data-assignment="${field}" value="${escapeHtml(item.name || item.capability_id)}"> ${escapeHtml(item.name || item.capability_id)}</label>
  `).join('') || '<span class="studio-empty">None</span>';
}

function stopAgentMonitor() {
  if (agentPollTimer !== null) clearInterval(agentPollTimer);
  agentPollTimer = null;
  agentMonitor = null;
}

const terminalAgentTask = task => ['COMPLETED','FAILED','CANCELLED'].includes(task.status);

function updateAgentRunButton(panel) {
  const button = panel.querySelector('#run-agent');
  if (button) button.disabled = Boolean(agentStart ||
    (agentMonitor && !terminalAgentTask(agentMonitor.task)));
}

function monitorAgentTask(panel, initialTask, generation) {
  stopAgentMonitor();
  if (generation !== getAuthGeneration()) return;
  const taskId = initialTask.task_id;
  const active = {task: initialTask, paint: null};
  agentMonitor = active;
  let finished = false;
  let pending = false;
  let timer = null;
  const current = () => !finished && generation === getAuthGeneration() &&
    agentMonitor === active && agentPollTimer === timer;
  const stop = () => {
    finished = true;
    if (agentMonitor === active && agentPollTimer === timer) {
      clearInterval(timer);
      agentPollTimer = null;
      updateAgentRunButton(panel);
    }
  };
  const terminal = terminalAgentTask;
  const paint = task => {
    if (agentMonitor !== active || generation !== getAuthGeneration()) return;
    active.task = task;
    const monitor = panel.querySelector('#agent-monitor');
    if (!monitor) return;
    monitor.classList.remove('hidden');
    updateAgentRunButton(panel);
    const warnings = Array.isArray(task.tool_risk_warnings) ? task.tool_risk_warnings : [];
    monitor.innerHTML = `
      <div class="resource-title"><strong>Task ${escapeHtml(task.task_id)}</strong><span class="gateway-status ${terminal(task) ? (task.status === 'COMPLETED' ? 'success' : 'idle') : 'running'}">${escapeHtml(task.status || 'UNKNOWN')}</span></div>
      ${warnings.length ? `<div class="agent-tool-warnings"><strong>Tool risk warnings</strong><ul>${warnings.map(warning =>
        `<li>${escapeHtml(warning.capability_id)} · ${escapeHtml(warning.sources.join(', '))} · attempt ${escapeHtml(warning.attempt)}</li>`
      ).join('')}</ul></div>` : ''}
      ${task.output != null ? `<pre class="gateway-result">${escapeHtml(resultText(task.output))}</pre>` : '<p>' + escapeHtml(task.error || (task.status === 'WAITING' ? 'Waiting: ' + (task.wait_reasons || []).join(', ') : 'Task status: ' + (task.status || 'UNKNOWN'))) + '</p>'}
      ${terminal(task) || finished ? '' : '<button id="cancel-running-agent" class="gateway-button secondary wide">Cancel task</button>'}
    `;
    if (finished && !terminal(task)) {
      monitor.innerHTML += '<button id="refresh-agent-status" class="gateway-button secondary wide">Refresh task status</button>';
      monitor.querySelector('#refresh-agent-status')?.addEventListener('click', () => {
        if (agentMonitor === active && generation === getAuthGeneration()) monitorAgentTask(panel, active.task, generation);
      });
    }
    monitor.querySelector('#cancel-running-agent')?.addEventListener('click', async () => {
      if (!current() || pending) return;
      pending = true;
      try {
        const result = await window.pywebview.api.cancel_agent_task(taskId,generation);
        if (!current()) return;
        if (!result?.success || result.auth_generation !== generation || result.data?.task_id !== taskId)
          throw new Error(result?.error || 'Task cancellation not confirmed.');
        paint(result.data);
        if (terminal(result.data)) stop();
      } catch (error) {
        if (current()) setOutput(panel,error.message,true);
      } finally { pending = false; }
    });
  };
  active.paint = () => paint(active.task);
  paint(initialTask);
  if (terminal(initialTask)) {
    finished = true;
    return;
  }
  timer = setInterval(async () => {
    if (!current()) { stop(); return; }
    if (pending) return;
    pending = true;
    try {
      const result = await window.pywebview.api.get_agent_task_status(taskId,generation);
      if (!current()) { stop(); return; }
      if (!result?.success || result.auth_generation !== generation || result.data?.task_id !== taskId)
        throw new Error(result?.error || 'Task status not confirmed.');
      paint(result.data);
      if (terminal(result.data)) {
        stop();
        setOutput(panel,result.data,result.data.status === 'FAILED');
      }
    } catch (error) {
      if (current()) setOutput(panel,error.message,true);
      stop();
      active.paint();
    } finally { pending = false; }
  },1000);
  agentPollTimer = timer;
}

function renderAgents(panel) {
  const view = panel.querySelector('[data-view="agents"]');
  const agents = state.snapshot?.agents || [];
  const skills = mergedSkills().filter(item => item.loaded);
  const tools = mergedTools();
  const generation = getAuthGeneration();
  let copiedDefinition = null;
  const ownAgentIds = new Set(capabilityItems('AGENT').filter(item =>
    item.definition?.source === 'HTTP_CALLER' &&
    item.definition?.metadata?.provenance === 'HTTP_CALLER' &&
    item.definition?.metadata?.caller_owner_user_id === state.snapshot?.gateway?.user_id
  ).map(item => item.capability_id));
  view.innerHTML = `
    <div class="studio-section-head"><div><span class="studio-kicker">AUTOMATION</span><h3>Agents</h3></div><span>${agents.length} registered</span></div>
    <details class="studio-card" open>
      <summary id="agent-form-title">Create agent</summary>
      <p id="agent-copy-note" class="hidden">Save a changed configuration under a new ID. Existing Agent and Task history stay unchanged.</p>
      <label>Name</label><input id="agent-name" placeholder="review-agent">
      <label>Goal</label><input id="agent-goal" placeholder="Review the project">
      <label>Instruction</label><textarea id="agent-instruction" placeholder="Act carefully and report findings."></textarea>
      <label>Skills</label><div class="studio-checks" id="agent-skills-choices">${assignmentOptions(skills, 'skills')}</div>
      <label>Tools</label><div class="studio-checks" id="agent-tools-choices">${assignmentOptions(tools, 'tools')}</div>
      <button id="save-agent" class="gateway-button primary wide">Save agent</button>
    </details>
    <div class="studio-card">
      <label>Run agent</label>
      <select id="run-agent-id"><option value="">Select agent</option>${agents.map(agent => `<option value="${escapeHtml(agent.name)}">${escapeHtml(agent.name)}</option>`).join('')}</select>
      <textarea id="run-agent-prompt" placeholder="Describe the task..."></textarea>
      <button id="run-agent" class="gateway-button primary wide">Start task</button>
    </div>
    <div class="studio-card">
      <label>Recent tasks</label>
      <button id="load-agent-history" class="gateway-button secondary wide">Load recent tasks</button>
      <select id="agent-history-id"><option value="">Select a saved task</option></select>
      <button id="reopen-agent-task" class="gateway-button secondary wide">Open task status</button>
    </div>
    <div id="agent-monitor" class="studio-card hidden"></div>
    <div class="studio-list">${agents.map(agent => `<article class="studio-card resource-card"><strong>${escapeHtml(agent.name)}</strong><p>${escapeHtml(agent.goal || '')}</p><small>${agent.skills?.length || 0} skills · ${agent.tools?.length || 0} tools</small>${ownAgentIds.has(agent.name) ? `<button class="gateway-button secondary" data-copy-agent="${escapeHtml(agent.name)}">Copy / edit</button>` : ''}</article>`).join('')}</div>
  `;
  let copyRequest = 0;
  view.querySelectorAll('[data-copy-agent]').forEach(button => button.addEventListener('click', async () => {
    const request = ++copyRequest;
    try {
      const result = await window.pywebview.api.get_personal_agent_configuration(button.dataset.copyAgent, generation);
      if (request !== copyRequest || generation !== getAuthGeneration() || !view.contains(button)) return;
      if (!result?.success || result.auth_generation !== generation || result.data?.state !== 'ACTIVE') {
        throw new Error(result?.error || 'Agent configuration is unavailable.');
      }
      const definition = result.data.definition;
      if (definition?.name !== button.dataset.copyAgent) throw new Error('Agent identity mismatch.');
      copiedDefinition = definition;
      view.querySelector('#agent-form-title').textContent = 'Copy / edit Agent';
      view.querySelector('#agent-copy-note').classList.remove('hidden');
      view.querySelector('#agent-name').value = definition.name + '-v2';
      view.querySelector('#agent-goal').value = definition.goal;
      view.querySelector('#agent-instruction').value = definition.instruction;
      for (const field of ['skills','tools']) {
        const wrapper = view.querySelector('#agent-' + field + '-choices');
        const available = field === 'skills' ? skills : tools;
        const present = new Set(available.map(item => item.name || item.capability_id));
        const missing = (definition[field] || []).filter(name => !present.has(name));
        wrapper.innerHTML = assignmentOptions([...available,...missing.map(name => ({name}))],field);
        for (const input of wrapper.querySelectorAll('input')) input.checked = (definition[field] || []).includes(input.value);
      }
    } catch (error) {
      if (request === copyRequest && generation === getAuthGeneration()) setOutput(panel,error.message,true);
    }
  }));
  view.querySelector('#save-agent').addEventListener('click', async () => {
    if (generation !== getAuthGeneration()) return;
    const selected = field => [...view.querySelectorAll(`[data-assignment="${field}"]:checked`)].map(input => input.value);
    const payload = {
      ...(copiedDefinition || {}),
      name: view.querySelector('#agent-name').value.trim(),
      goal: view.querySelector('#agent-goal').value.trim(),
      instruction: view.querySelector('#agent-instruction').value.trim(),
      skills: selected('skills'),
      tools: selected('tools'),
    };
    if (copiedDefinition && payload.name === copiedDefinition.name) {
      setOutput(panel, 'Use a new Agent ID; the existing definition is immutable.', true);
      return;
    }
    try {
      const result = await window.pywebview.api.save_agent(payload, generation);
      if (generation !== getAuthGeneration()) return;
      if (!result?.success || result.auth_generation !== generation) {
        throw new Error(result?.error || 'Agent save not confirmed.');
      }
      setOutput(panel, result.data);
      await refresh(panel, 'agents');
    } catch (error) {
      if (generation === getAuthGeneration()) setOutput(panel, error.message, true);
    }
  });
  const historyButton = view.querySelector('#load-agent-history');
  const historySelect = view.querySelector('#agent-history-id');
  const reopenButton = view.querySelector('#reopen-agent-task');
  let historyIds = new Set();
  let historySequence = 0;
  historyButton.addEventListener('click', async () => {
    if (generation !== getAuthGeneration()) return;
    const request = ++historySequence;
    try {
      const result = await window.pywebview.api.list_agent_tasks(generation);
      if (generation !== getAuthGeneration() || request !== historySequence ||
          !view.contains(historyButton)) return;
      if (!result?.success || result.auth_generation !== generation || !Array.isArray(result.data))
        throw new Error(result?.error || 'Task history unavailable.');
      historyIds = new Set(result.data.map(task => task.task_id));
      historySelect.innerHTML = '<option value="">Select a saved task</option>' +
        result.data.map(task => '<option value="' + escapeHtml(task.task_id) + '">' +
          escapeHtml(task.assigned_agent_id + ' · ' + task.status + ' · ' + task.task_id) +
          '</option>').join('');
    } catch (error) {
      if (generation === getAuthGeneration() && request === historySequence && view.contains(historyButton))
        setOutput(panel,error.message,true);
    }
  });
  reopenButton.addEventListener('click', async () => {
    const taskId = historySelect.value;
    if (generation !== getAuthGeneration() || !historyIds.has(taskId) || agentStart ||
        (agentMonitor && !terminalAgentTask(agentMonitor.task))) return;
    const start = {};
    agentStart = start;
    updateAgentRunButton(panel);
    try {
      const result = await window.pywebview.api.get_agent_task_status(taskId,generation);
      if (generation !== getAuthGeneration() || agentStart !== start) return;
      if (!result?.success || result.auth_generation !== generation || result.data?.task_id !== taskId)
        throw new Error(result?.error || 'Task status unavailable.');
      monitorAgentTask(panel,result.data,generation);
      setOutput(panel,result.data,result.data.status === 'FAILED');
    } catch (error) {
      if (generation === getAuthGeneration() && agentStart === start) setOutput(panel,error.message,true);
    } finally {
      if (agentStart === start) {
        agentStart = null;
        updateAgentRunButton(panel);
      }
    }
  });
  const runButton = view.querySelector('#run-agent');
  if (agentMonitor) agentMonitor.paint();
  updateAgentRunButton(panel);
  runButton.addEventListener('click', async () => {
    if (generation !== getAuthGeneration() || runButton.disabled || agentStart ||
        (agentMonitor && !terminalAgentTask(agentMonitor.task))) return;
    const start = {};
    agentStart = start;
    updateAgentRunButton(panel);
    try {
      const result = await window.pywebview.api.run_agent({
        agent_id: view.querySelector('#run-agent-id').value,
        prompt: view.querySelector('#run-agent-prompt').value,
      }, generation);
      if (generation !== getAuthGeneration() || agentStart !== start) return;
      if (!result?.success || result.auth_generation !== generation || !result.data?.task?.task_id)
        throw new Error(result?.error || 'Task start not confirmed.');
      setOutput(panel, result.data);
      monitorAgentTask(panel, result.data.task, generation);
    } catch (error) {
      if (generation === getAuthGeneration()) setOutput(panel, error.message, true);
    } finally {
      if (agentStart === start) {
        agentStart = null;
        updateAgentRunButton(panel);
      }
    }
  });
}

function renderActivity(panel) {
  const view = panel.querySelector('[data-view="activity"]');
  const items = state.snapshot?.activity || [];
  view.innerHTML = `
    <div class="studio-section-head"><div><span class="studio-kicker">OBSERVABILITY</span><h3>Activity</h3></div><span>${items.length} events</span></div>
    <div class="studio-list">${items.map(item => `
      <article class="studio-card activity-item ${escapeHtml(item.status)}">
        <div><strong>${escapeHtml(item.action)}</strong><time>${new Date(item.created_at * 1000).toLocaleTimeString()}</time></div>
        <p>${escapeHtml(resultText(item.detail ?? ''))}</p>
      </article>`).join('') || '<div class="studio-empty">Chưa có hoạt động.</div>'}</div>
  `;
}

let memoryViewEpoch = 0;

function renderMemory(panel) {
  const view = panel.querySelector('[data-view="memory"]');
  const epoch = ++memoryViewEpoch;
  const generation = getAuthGeneration();
  const eligible = state.snapshot?.gateway?.connected && state.snapshot?.gateway?.principal_type === 'user';
  view.innerHTML = `<div class="studio-card">
    <span class="studio-kicker">OWNER MEMORY</span><h3>Memory</h3>
    <p>Review stored Memory for a conversation. Corrections do not overwrite the source. Revocation hides the record; it is not physical deletion.</p>
    ${eligible ? `<label>Session ID</label><input id="memory-session" value="${escapeHtml(getActiveConversationId() || '')}" maxlength="256">
    <button id="memory-load" class="gateway-button secondary">Load Memory</button>
    <label>Memory record</label><select id="memory-record"></select>
    <div class="studio-inline"><button id="memory-read" class="gateway-button secondary">Read</button><button id="memory-next" class="gateway-button secondary">Next page</button></div>
    <pre id="memory-content" class="gateway-result"></pre>
    <button id="memory-select" class="gateway-button secondary">Add to next DIRECT chat</button>
    <p>Selected content will be sent to the configured model for one text-only turn. Tools are disabled. Revocation cannot retract data already sent.</p>
    <button id="memory-clear-selection" class="gateway-button secondary">Clear next-chat selection</button>
    <label>Owner correction</label><textarea id="memory-correction" maxlength="262144" rows="4"></textarea>
    <button id="memory-correct" class="gateway-button primary">Save correction</button>
    <label class="studio-toggle"><input type="checkbox" id="memory-confirm-revoke">Confirm permanent revocation</label>
    <button id="memory-revoke" class="gateway-button secondary">Revoke Memory</button>
    <p id="memory-status" role="status"></p>` : '<p>Sign in as Owner to manage Memory.</p>'}
    </div>`;
  if (!eligible) return;
  const el = id => view.querySelector('#memory-' + id);
  let items = [], loadedSession = null, detail = null, detailContext = null, busy = false, serial = 0;
  const current = () => epoch === memoryViewEpoch && generation === getAuthGeneration();
  const status = message => { if (current()) el('status').textContent = message; };
  function clearDetail() {
    detail = null;
    detailContext = null;
    el('content').textContent = '';
    el('correction').value = '';
    el('confirm-revoke').checked = false;
  }
  function clearList() {
    items = []; loadedSession = null;
    el('record').innerHTML = '';
    clearDetail();
  }
  clearList();
  el('session').addEventListener('input', () => { ++serial; clearList(); });
  el('record').addEventListener('change', () => { ++serial; clearDetail(); });
  async function load(after = null) {
    const sid = el('session').value.trim();
    const request = ++serial;
    clearList();
    const rows = await callBridge('list_session_memory', sid, 20, after, generation);
    if (!current() || request !== serial || sid !== el('session').value.trim()) return;
    items = rows;
    loadedSession = sid;
    el('record').innerHTML = rows.map(item => `<option value="${escapeHtml(item.memory_id)}">${escapeHtml(item.memory_id.slice(0, 12))} · ${escapeHtml(item.state)} · r${escapeHtml(item.revision)}</option>`).join('');
    status(rows.length ? `${rows.length} records. Select Read to view content.` : 'No Memory found.');
  }
  async function run(fn) {
    if (!current() || busy) return;
    busy = true;
    try { await fn(); }
    catch { if (current()) { clearDetail(); status('Memory state not confirmed. Reload before retrying.'); } }
    finally { busy = false; }
  }
  el('load').addEventListener('click', () => run(() => load()));
  el('next').addEventListener('click', () => run(async () => {
    if (items.length === 20 && loadedSession === el('session').value.trim()) await load(items.at(-1).memory_id);
  }));
  el('read').addEventListener('click', () => run(async () => {
    const id = el('record').value;
    const sid = loadedSession;
    if (!sid || sid !== el('session').value.trim() || !items.some(item => item.memory_id === id)) return;
    clearDetail();
    const request = ++serial;
    const context = getMemorySelectionContext();
    const row = await callBridge('read_session_memory', sid, id, generation);
    if (!current() || request !== serial || sid !== el('session').value.trim() || id !== el('record').value) return;
    detail = row;
    detailContext = context;
    el('content').textContent = resultText(row.content);
    status(`Revision ${row.revision} · ${row.state}`);
  }));
  el('select').addEventListener('click', () => run(async () => {
    if (!detail || loadedSession !== el('session').value.trim() ||
        detail.memory_id !== el('record').value) { status('Read the record first.'); return; }
    if (!stageMemorySelection(loadedSession, {memory_id: detail.memory_id,
        expected_revision: detail.revision}, detailContext)) {
      status('Open the conversation and read again, or clear the four-record selection.'); return;
    }
    status('Selected for next DIRECT chat only.');
  }));
  el('clear-selection').addEventListener('click', () => { clearMemorySelection(); status('Selection cleared.'); });
  async function update(action) {
    if (!detail || loadedSession !== el('session').value.trim() || detail.memory_id !== el('record').value) return;
    if (action === 'revoke' && !el('confirm-revoke').checked) { status('Confirm revocation first.'); return; }
    const value = action === 'correct' ? el('correction').value : null;
    if (action === 'correct' && !value.trim()) { status('Enter a correction.'); return; }
    const sid = loadedSession, id = detail.memory_id, revision = detail.revision;
    const request = ++serial;
    clearMemorySelection();
    clearDetail();
    await callBridge('update_session_memory', sid, id, revision, action, value, generation);
    if (!current() || request !== serial || sid !== el('session').value.trim()) return;
    await load();
    if (!current() || sid !== el('session').value.trim()) return;
    status(action === 'correct' ? 'Correction saved. Read again to verify.' : 'Memory revoked.');
  }
  el('correct').addEventListener('click', () => run(() => update('correct')));
  el('revoke').addEventListener('click', () => run(() => update('revoke')));
}

function showTab(panel, tab) {
  state.activeTab = tab;
  renderMemory(panel);
  panel.querySelectorAll('[data-tab]').forEach(button => button.classList.toggle('active', button.dataset.tab === tab));
  panel.querySelectorAll('[data-view]').forEach(view => view.classList.toggle('active', view.dataset.view === tab));
}

function render(panel) {
  renderOverview(panel);
  renderSkills(panel);
  renderTools(panel);
  renderAgents(panel);
  renderActivity(panel);
  showTab(panel, state.activeTab);
  const ownerOnly = Boolean(state.snapshot?.gateway?.owner_only);
  if (ownerOnly && state.authMode !== 'login') showAuthMode(panel, 'login');
  for (const mode of ['register', 'reset']) {
    const tab = panel.querySelector('[data-auth-mode="' + mode + '"]');
    const view = panel.querySelector('[data-auth-view="' + mode + '"]');
    if (tab) tab.style.display = ownerOnly ? 'none' : '';
    if (view) view.style.display = ownerOnly ? 'none' : '';
  }
  const connected = Boolean(state.snapshot?.gateway?.connected);
  const badge = panel.querySelector('#studio-connection');
  badge.textContent = connected ? 'Online' :
    (state.snapshot?.gateway?.auth_required ? 'Sign in required' : 'Offline');
  badge.className = `gateway-status ${connected ? 'success' : 'idle'}`;
}

let refreshSequence = 0;
async function refresh(panel, keepTab = state.activeTab) {
  const generation = getAuthGeneration();
  const request = ++refreshSequence;
  state.activeTab = keepTab;
  try {
    const snapshot = await callBridge('get_app_snapshot');
    if (generation !== getAuthGeneration() || request !== refreshSequence) return;
    state.snapshot = snapshot;
    render(panel);
  } catch (error) {
    if (generation === getAuthGeneration() && request === refreshSequence) setOutput(panel, error.message, true);
  }
}

function showAuthMode(panel, mode) {
  state.authMode = mode;
  panel.querySelectorAll('[data-auth-mode]').forEach(button => {
    button.classList.toggle('active', button.dataset.authMode === mode);
  });
  panel.querySelectorAll('[data-auth-view]').forEach(view => {
    view.classList.toggle('active', view.dataset.authView === mode);
  });
}

function setAuthPending(form, pending) {
  form.querySelectorAll('button, input').forEach(control => {
    control.disabled = pending;
  });
}

function assertMatchingPasswords(password, confirmation) {
  if (password.length < 6) throw new Error('Password must contain at least 6 characters.');
  if (password !== confirmation) throw new Error('Passwords do not match.');
}

export function resetGatewayPanelIdentity() {
  stopAgentMonitor();
  agentStart = null;
  ++refreshSequence;
  state.snapshot = null;
  state.selectedTool = null;
  const panel = document.getElementById('gateway-panel');
  if (!panel) return;
  setOutput(panel, 'Ready.');
  render(panel);
  refresh(panel);
}

export function initGatewayPanel() {
  const panel = document.getElementById('gateway-panel');
  if (!panel) return;
  panel.innerHTML = `
    <div class="gateway-heading studio-heading">
      <div><span class="gateway-eyebrow">AGENT STUDIO</span><h2>Control Center</h2></div>
      <span id="studio-connection" class="gateway-status idle">Loading</span>
    </div>
    <section class="gateway-auth studio-card" aria-label="Gateway account">
      <div class="gateway-auth-tabs" role="tablist">
        <button type="button" data-auth-mode="login" class="active">Sign in</button>
        <button type="button" data-auth-mode="register">Register</button>
        <button type="button" data-auth-mode="reset">Forgot password</button>
      </div>
      <form class="gateway-auth-view active" data-auth-view="login">
        <input id="auth-email" type="email" autocomplete="username" placeholder="Email" required>
        <input id="auth-password" type="password" autocomplete="current-password" placeholder="Password" required>
        <button class="gateway-button primary wide" type="submit">Sign in</button>
      </form>
      <form class="gateway-auth-view" data-auth-view="register">
        <input id="register-name" autocomplete="name" placeholder="Full name">
        <input id="register-email" type="email" autocomplete="username" placeholder="Email" required>
        <input id="register-password" type="password" autocomplete="new-password" minlength="6" placeholder="Password (6+ characters)" required>
        <input id="register-password-confirm" type="password" autocomplete="new-password" minlength="6" placeholder="Confirm password" required>
        <div class="gateway-auth-verification" data-register-verification hidden>
          <input id="register-otp" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="one-time-code" placeholder="6-digit verification code">
          <button id="register-verify" class="gateway-button primary wide" type="button">Verify and sign in</button>
        </div>
        <button id="register-send" class="gateway-button primary wide" type="submit">Send verification code</button>
      </form>
      <form class="gateway-auth-view" data-auth-view="reset">
        <input id="reset-email" type="email" autocomplete="username" placeholder="Account email" required>
        <div class="gateway-auth-verification" data-reset-verification hidden>
          <input id="reset-otp" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="one-time-code" placeholder="6-digit reset code">
          <input id="reset-password" type="password" autocomplete="new-password" minlength="6" placeholder="New password">
          <input id="reset-password-confirm" type="password" autocomplete="new-password" minlength="6" placeholder="Confirm new password">
          <button id="reset-confirm" class="gateway-button primary wide" type="button">Set new password</button>
        </div>
        <button id="reset-send" class="gateway-button primary wide" type="submit">Send reset code</button>
      </form>
    </section>
    <nav class="studio-tabs">
      ${['overview', 'skills', 'tools', 'agents', 'memory', 'activity'].map(tab => `<button data-tab="${tab}">${tab}</button>`).join('')}
    </nav>
    <div class="studio-views">
      ${['overview', 'skills', 'tools', 'agents', 'memory', 'activity'].map(tab => `<section class="studio-view" data-view="${tab}"></section>`).join('')}
    </div>
    <div class="studio-output-wrap"><span class="studio-kicker">RESULT</span><pre id="studio-output" class="gateway-result">Ready.</pre></div>
  `;

  panel.querySelectorAll('[data-tab]').forEach(button => button.addEventListener('click', () => showTab(panel, button.dataset.tab)));
  panel.querySelectorAll('[data-auth-mode]').forEach(button => {
    button.addEventListener('click', () => showAuthMode(panel, button.dataset.authMode));
  });

  const loginForm = panel.querySelector('[data-auth-view="login"]');
  loginForm.addEventListener('submit', async event => {
    event.preventDefault();
    setAuthPending(loginForm, true);
    try {
      const response = await callBridge('login', {
        email: panel.querySelector('#auth-email').value.trim(),
        password: panel.querySelector('#auth-password').value,
      });
      setOutput(panel, response.user || response);
      await refresh(panel);
    } catch (error) {
      setOutput(panel, error.message, true);
    } finally {
      setAuthPending(loginForm, false);
    }
  });

  const registerForm = panel.querySelector('[data-auth-view="register"]');
  registerForm.addEventListener('submit', async event => {
    event.preventDefault();
    setAuthPending(registerForm, true);
    try {
      assertMatchingPasswords(
        panel.querySelector('#register-password').value,
        panel.querySelector('#register-password-confirm').value,
      );
      const response = await callBridge('register', {
        name: panel.querySelector('#register-name').value.trim() || null,
        email: panel.querySelector('#register-email').value.trim(),
        password: panel.querySelector('#register-password').value,
      });
      panel.querySelector('[data-register-verification]').hidden = false;
      panel.querySelector('#register-send').textContent = 'Resend verification code';
      setOutput(panel, response);
    } catch (error) {
      setOutput(panel, error.message, true);
    } finally {
      setAuthPending(registerForm, false);
    }
  });

  panel.querySelector('#register-verify').addEventListener('click', async () => {
    setAuthPending(registerForm, true);
    try {
      const response = await callBridge('verify_registration', {
        email: panel.querySelector('#register-email').value.trim(),
        otp: panel.querySelector('#register-otp').value.trim(),
      });
      setOutput(panel, response.user || response);
      await refresh(panel);
    } catch (error) {
      setOutput(panel, error.message, true);
    } finally {
      setAuthPending(registerForm, false);
    }
  });

  const resetForm = panel.querySelector('[data-auth-view="reset"]');
  resetForm.addEventListener('submit', async event => {
    event.preventDefault();
    setAuthPending(resetForm, true);
    try {
      const response = await callBridge('initiate_password_reset', {
        email: panel.querySelector('#reset-email').value.trim(),
      });
      panel.querySelector('[data-reset-verification]').hidden = false;
      panel.querySelector('#reset-send').textContent = 'Resend reset code';
      setOutput(panel, response);
    } catch (error) {
      setOutput(panel, error.message, true);
    } finally {
      setAuthPending(resetForm, false);
    }
  });

  panel.querySelector('#reset-confirm').addEventListener('click', async () => {
    setAuthPending(resetForm, true);
    try {
      assertMatchingPasswords(
        panel.querySelector('#reset-password').value,
        panel.querySelector('#reset-password-confirm').value,
      );
      const response = await callBridge('confirm_password_reset', {
        email: panel.querySelector('#reset-email').value.trim(),
        otp: panel.querySelector('#reset-otp').value.trim(),
        new_password: panel.querySelector('#reset-password').value,
      });
      resetForm.reset();
      panel.querySelector('[data-reset-verification]').hidden = true;
      panel.querySelector('#reset-send').textContent = 'Send reset code';
      showAuthMode(panel, 'login');
      setOutput(panel, response);
    } catch (error) {
      setOutput(panel, error.message, true);
    } finally {
      setAuthPending(resetForm, false);
    }
  });
  showAuthMode(panel, state.authMode);
  refresh(panel);
}
