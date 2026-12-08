(() => {
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const toastRegion = $('#toast-region');
  const demoFiles = {
    'page.tsx': `import { DashboardShell } from '@/components/dashboard-shell';
import { RecentDocuments } from '@/components/recent-documents';
import { QuickActions } from '@/components/quick-actions';

export default function HomePage() {
  return (
    <DashboardShell title="Your workspace">
      <section className="dashboard-grid">
        <div className="welcome-card">
          <h1>Good morning</h1>
          <p>Everything you need, in one place.</p>
        </div>
        <QuickActions />
        <RecentDocuments />
      </section>
    </DashboardShell>
  );
}`,
    'layout.tsx': `import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'PaperPilot',
  description: 'Your document workspace',
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}`,
    'globals.css': `@tailwind base;
@tailwind components;
@tailwind utilities;

:root {
  color-scheme: light;
  --background: #f8fafc;
  --foreground: #172033;
}

body {
  margin: 0;
  background: var(--background);
  color: var(--foreground);
  font-family: Arial, sans-serif;
}`,
    'package.json': `{
  "name": "paperpilot",
  "private": true,
  "scripts": {
    "dev": "next dev",
    "build": "next build",
    "test": "vitest run"
  },
  "dependencies": {
    "next": "15.x",
    "react": "19.x",
    "react-dom": "19.x"
  }
}`,
    'tsconfig.json': `{
  "compilerOptions": {
    "target": "ES2020",
    "strict": true,
    "jsx": "preserve",
    "moduleResolution": "bundler"
  }
}`,
    'README.md': `# PaperPilot

A document workspace for converting, organizing and editing files.

## Development

Install dependencies, then run the development server.

## Architecture

- Next.js application routes
- Reusable dashboard components
- Document processing services
- Authentication and storage adapters
`
  };

  const syntaxEscape = (value) => value.replace(/[&<>]/g, (ch) => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[ch]));
  function showToast(message) {
    const item = document.createElement('div');
    item.className = 'toast';
    item.textContent = message;
    toastRegion.append(item);
    window.setTimeout(() => item.remove(), 3200);
  }

  function navigate(page) {
    const target = $('#page-' + page);
    if (!target) return;
    $$('.page-view').forEach((view) => view.classList.toggle('active', view === target));
    $$('.nav-item').forEach((item) => item.classList.toggle('active', item.dataset.page === page));
    const activeNav = $('.nav-item[data-page="' + page + '"]');
    $('#breadcrumb-current').textContent = activeNav ? activeNav.innerText.trim() : page;
    if (page === 'activity') void loadAuditHistory();
  }

  function renderFile(name) {
    const source = demoFiles[name] || '// This preview file is not available.';
    $('#active-file-name').textContent = name;
    $('#code-content').textContent = source;
    $('#line-numbers').innerHTML = source.split('\n').map((_, index) => index + 1).join('<br>');
    $$('.file-row').forEach((row) => row.classList.toggle('selected', row.dataset.file === name));
    $$('.editor-tab').forEach((tab) => tab.classList.toggle('active', tab.dataset.file === name));
    const type = name.endsWith('.css') ? 'CSS' : name.endsWith('.json') ? 'JSON' : name.endsWith('.md') ? 'Markdown' : 'TypeScript';
    $('.editor-crumb span:last-child').textContent = type;
  }

  function appendAgentMessage(kind, title, body) {
    const wrap = document.createElement('div');
    wrap.className = 'agent-message ' + kind;
    const heading = document.createElement('strong');
    heading.textContent = title;
    const paragraph = document.createElement('p');
    paragraph.textContent = body;
    wrap.append(heading, paragraph);
    $('#agent-body').append(wrap);
    $('#agent-body').scrollTop = $('#agent-body').scrollHeight;
  }

  function sendPrompt() {
    const input = $('#agent-prompt');
    const prompt = input.value.trim();
    if (!prompt) return;
    appendAgentMessage('user-message', 'You', prompt);
    input.value = '';
    appendAgentMessage('assistant-message', 'ULTRON · Preview mode',
      'I received your request. This workspace is currently showing demonstration project data only. Connect a real repository and integrate the approved agent service before I can inspect files, research, edit code or run tests. No files were read or changed, and no external request was made.');
    showToast('Preview response generated locally — no code was executed.');
  }

  function openModal(title, description) {
    $('#modal-title').textContent = title;
    $('#modal-description').textContent = description;
    $('#modal-backdrop').hidden = false;
    $('#modal-confirm').focus();
  }
  function closeModal() { $('#modal-backdrop').hidden = true; }

  document.addEventListener('click', (event) => {
    const pageButton = event.target.closest('[data-page]');
    if (pageButton) {
      navigate(pageButton.dataset.page);
      return;
    }
    const fileButton = event.target.closest('[data-file]');
    if (fileButton) {
      renderFile(fileButton.dataset.file);
      return;
    }
    const suggestion = event.target.closest('[data-prompt]');
    if (suggestion) {
      $('#agent-prompt').value = suggestion.dataset.prompt;
      $('#agent-prompt').focus();
      return;
    }
    const outputTab = event.target.closest('[data-output]');
    if (outputTab) {
      $$('.bottom-tab').forEach((tab) => tab.classList.toggle('active', tab === outputTab));
      const content = $('#output-content');
      const messages = {
        problems: ['No problems detected', 'Connect a repository to inspect diagnostics and run checks.'],
        terminal: ['Terminal is unavailable', 'A permission-scoped command runner has not been connected. No shell is exposed to this renderer.'],
        tests: ['No tests have been run', 'Test execution will be enabled after a project is connected and the command is approved.'],
        logs: ['No agent activity yet', 'Agent events and approvals will appear here after backend integration.']
      };
      const [title, detail] = messages[outputTab.dataset.output];
      content.innerHTML = '<div class="empty-output"><span class="output-check">·</span><div><strong>' + syntaxEscape(title) + '</strong><small>' + syntaxEscape(detail) + '</small></div></div>';
      return;
    }
    const folder = event.target.closest('.folder-row');
    if (folder) {
      const chevron = $('.tree-chevron', folder);
      chevron.textContent = chevron.textContent === '›' ? '⌄' : '›';
      showToast('Folder expansion is a visual preview; no local directory was accessed.');
    }
  });

  $('#send-prompt').addEventListener('click', sendPrompt);
  $('#agent-prompt').addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      sendPrompt();
    }
  });

  $('#connect-project').addEventListener('click', () => openModal(
    'Connect a project',
    'The secure project picker is not connected yet. The next integration step is a scoped Electron IPC flow that lets you choose an authorized folder and explicitly approve read-only or write access.'
  ));
  $('#workspace-info').addEventListener('click', () => openModal(
    'Workspace permissions',
    'This screen uses illustrative PaperPilot sample files. It has not scanned your computer, opened a repository or read local files.'
  ));
  $('#modal-close').addEventListener('click', closeModal);
  $('#modal-cancel').addEventListener('click', closeModal);
  $('#modal-confirm').addEventListener('click', closeModal);
  $('#modal-backdrop').addEventListener('click', (event) => {
    if (event.target === $('#modal-backdrop')) closeModal();
  });

  $('#collapse-sidebar').addEventListener('click', () => {
    $('.sidebar').classList.toggle('collapsed');
  });
  $('#toggle-output').addEventListener('click', () => {
    $('.bottom-panel').classList.toggle('collapsed');
    $('#toggle-output').textContent = $('.bottom-panel').classList.contains('collapsed') ? '⌃' : '⌄';
  });
  $('#file-search-toggle').addEventListener('click', () => {
    $('#explorer-search').classList.toggle('visible');
    if ($('#explorer-search').classList.contains('visible')) $('#file-search').focus();
  });
  $('#file-search').addEventListener('input', (event) => {
    const query = event.target.value.toLowerCase();
    $$('.file-row, .folder-row').forEach((row) => {
      row.hidden = query && !row.textContent.toLowerCase().includes(query);
    });
  });
  $('#open-command-palette').addEventListener('click', () => showToast('Command palette integration is planned; no system command is executed.'));
  $('#project-menu').addEventListener('click', () => openModal('Project options', 'Branch switching, repository settings and project actions will be available after the Git and workspace services are integrated.'));
  $('#attach-context').addEventListener('click', () => showToast('Context attachments are disabled until a project is connected.'));
  $('#agent-mode').addEventListener('click', () => showToast('Agent mode is preview-only. Tool execution requires Guardian approval.'));
  document.addEventListener('keydown', (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      showToast('Command palette is not connected yet.');
    }
    if (event.key === 'Escape') {
      if (!$('#modal-backdrop').hidden) closeModal();
      else void stopMission();
    }
  });

  async function syncDesktopStatus() {
    const host = window.ultronDesktop;
    if (!host || typeof host.getStatus !== 'function') {
      $('#engine-label').textContent = 'ENGINE STATUS UNAVAILABLE';
      $('#engine-detail').textContent = 'Browser preview / host bridge not detected';
      $('#engine-dot').style.background = '#71849a';
      return;
    }
    try {
      const status = await host.getStatus();
      renderEngineStatus(status.engine);
      if (status.updater) {
        $('#update-state').textContent = String(status.updater.state || 'unknown').toUpperCase();
        $('#update-label').textContent = status.updater.message || 'Desktop update service';
      }
    } catch {
      $('#engine-label').textContent = 'ENGINE STATUS UNAVAILABLE';
      $('#engine-detail').textContent = 'Could not read desktop status';
    }
    if (typeof host.onEngineStatus === 'function') {
      host.onEngineStatus((data) => renderEngineStatus(data && data.state));
    }
    if (typeof host.onUpdateStatus === 'function') {
      host.onUpdateStatus((data) => {
        $('#update-state').textContent = String((data && data.state) || 'unknown').toUpperCase();
        $('#update-label').textContent = (data && data.message) || 'Desktop update service';
      });
    }
  }

  function renderEngineStatus(state) {
    const value = String(state || 'unknown');
    const label = value.replace(/-/g, ' ').toUpperCase();
    $('#engine-label').textContent = 'ENGINE ' + label;
    $('#engine-detail').textContent = value === 'running' ? 'Local engine process active' : 'Local engine status';
    $('#overview-engine').textContent = label;
    $('#engine-dot').style.background = value === 'running' ? '#5bd5a2' : value === 'error' ? '#e27b7b' : '#d9a85f';
  }

  syncDesktopStatus();
  renderFile('page.tsx');

  let missionConfig = null;
  let missionSocket = null;

  async function missionRequest(path, options = {}) {
    if (!missionConfig) throw new Error('Mission Control API is not connected.');
    const response = await fetch(missionConfig.baseUrl + path, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        'X-ULTRON-Token': missionConfig.token,
        ...(options.headers || {})
      }
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.detail || 'Mission Control request failed (' + response.status + ').');
    return payload;
  }

  function addMissionEvent(type, payload = {}, occurredAt = new Date().toISOString()) {
    const list = $('#mission-events');
    if (!list) return;
    const empty = $('.event-empty', list);
    if (empty) empty.remove();
    const row = document.createElement('div');
    row.className = 'event-row';
    const mark = document.createElement('span');
    mark.className = 'event-mark';
    const content = document.createElement('div');
    const title = document.createElement('strong');
    title.textContent = String(type).replaceAll('_', ' ').toUpperCase();
    const detail = document.createElement('small');
    const detailText = payload.tool_id || payload.mode || payload.reason || payload.status || payload.action_id || 'Mission Control event';
    detail.textContent = String(detailText) + ' · ' + new Date(occurredAt).toLocaleTimeString();
    content.append(title, detail);
    row.append(mark, content);
    list.prepend(row);
    while (list.children.length > 20) list.lastElementChild.remove();
  }

  function renderApprovals(items) {
    const list = $('#approval-list');
    const count = $('#approval-count');
    if (!list || !count) return;
    count.textContent = String(items.length);
    list.replaceChildren();
    if (!items.length) {
      const empty = document.createElement('div');
      empty.className = 'empty-state';
      const icon = document.createElement('span');
      icon.textContent = '⌑';
      const title = document.createElement('strong');
      title.textContent = 'All clear';
      const detail = document.createElement('small');
      detail.textContent = 'Risky actions will pause here for your approval.';
      empty.append(icon, title, detail);
      list.append(empty);
      return;
    }
    for (const approval of items) {
      const card = document.createElement('article');
      card.className = 'approval-item';
      const head = document.createElement('div');
      head.className = 'approval-item-head';
      const title = document.createElement('strong');
      title.textContent = approval.tool_id || 'Requested action';
      const risk = document.createElement('span');
      risk.className = 'risk-label';
      risk.textContent = 'TIER ' + approval.risk_tier;
      head.append(title, risk);
      const reason = document.createElement('p');
      reason.textContent = approval.reason || approval.description || 'This action requires your approval.';
      const args = document.createElement('code');
      args.textContent = JSON.stringify(approval.arguments || {}, null, 2);
      card.append(head, reason, args);
      let confirmation = null;
      if (approval.approval_kind === 'typed_confirmation') {
        const prompt = document.createElement('p');
        prompt.textContent = 'Type exactly: ' + (approval.confirmation_phrase || 'CONFIRM');
        confirmation = document.createElement('input');
        confirmation.className = 'approval-confirm';
        confirmation.autocomplete = 'off';
        confirmation.spellcheck = false;
        confirmation.placeholder = 'Type confirmation phrase';
        card.append(prompt, confirmation);
      }
      const actions = document.createElement('div');
      actions.className = 'approval-actions';
      const deny = document.createElement('button');
      deny.className = 'approval-deny';
      deny.textContent = 'Deny';
      deny.addEventListener('click', () => decideApproval(approval.action_id, false, null));
      const allow = document.createElement('button');
      allow.className = 'approval-allow';
      allow.textContent = approval.approval_kind === 'typed_confirmation' ? 'Confirm & run' : 'Approve & run';
      allow.addEventListener('click', () => decideApproval(
        approval.action_id,
        true,
        confirmation ? confirmation.value : null
      ));
      actions.append(deny, allow);
      card.append(actions);
      list.append(card);
    }
  }

  async function decideApproval(actionId, approved, confirmation) {
    try {
      const result = await missionRequest('/api/approvals/' + encodeURIComponent(actionId), {
        method: 'POST',
        body: JSON.stringify({ approved, confirmation })
      });
      addMissionEvent(approved ? 'approval_decided' : 'approval_denied', result);
      showToast(result.status === 'completed' ? 'Approved action completed.' : 'Approval decision: ' + result.status);
      await refreshMissionState();
    } catch (error) {
      showToast(error.message || 'Could not submit approval.');
    }
  }

  async function refreshMissionState() {
    const state = await missionRequest('/api/state');
    $('#mode-select').value = state.mode;
    $('#overview-mode').textContent = state.mode.toUpperCase();
    const inference = state.inference || {};
    const primaryProvider = (inference.providers || [])[0];
    $('#provider-state').textContent = primaryProvider ? String(primaryProvider.provider).toUpperCase() : 'Free-only inference';
    $('#provider-name').textContent = primaryProvider ? String(primaryProvider.model) : 'Not configured';
    $('.provider-chip .status-dot').style.background = primaryProvider ? '#5bd5a2' : '#d9a85f';
    renderApprovals(state.pending_approvals || []);
  }

  async function stopMission() {
    if (!missionConfig) {
      showToast('Mission Control is not connected; no stop request was sent.');
      return;
    }
    try {
      const result = await missionRequest('/api/stop', { method: 'POST', body: '{}' });
      showToast('GLOBAL STOP sent. Pending approvals cancelled: ' + result.pending_approvals_cancelled);
      addMissionEvent('global_stop', result);
      await refreshMissionState();
    } catch (error) {
      showToast('STOP request failed: ' + error.message);
    }
  }


  async function loadAuditHistory() {
    const list = $('#activity-audit-list');
    if (!list) return;
    if (!missionConfig) {
      list.textContent = 'Mission Control is not connected; audit history is unavailable.';
      return;
    }
    try {
      const result = await missionRequest('/api/audit?limit=100');
      const badge = $('#audit-chain-status');
      badge.innerHTML = '<i></i> ' + (result.chain_valid ? 'CHAIN VALID' : 'CHAIN INVALID');
      badge.style.color = result.chain_valid ? '#85d8b8' : '#ff9ba3';
      list.replaceChildren();
      if (!(result.events || []).length) {
        const empty = document.createElement('div');
        empty.className = 'event-empty';
        empty.textContent = 'No Guardian events recorded yet.';
        list.append(empty);
        return;
      }
      for (const event of result.events) {
        const row = document.createElement('div');
        row.className = 'event-row';
        const mark = document.createElement('span');
        mark.className = 'event-mark';
        const content = document.createElement('div');
        const title = document.createElement('strong');
        title.textContent = String(event.event_type || 'event').replaceAll('_', ' ').toUpperCase() +
          ' · ' + String(event.actor || 'ultron');
        const detail = document.createElement('small');
        detail.textContent = [
          event.occurred_at,
          event.action_id ? 'Action ' + event.action_id : '',
          JSON.stringify(event.payload || {})
        ].filter(Boolean).join(' · ');
        content.append(title, detail);
        row.append(mark, content);
        list.append(row);
      }
    } catch (error) {
      list.textContent = 'Could not load audit history: ' + (error.message || 'unknown error');
    }
  }

  async function connectMissionControl() {
    const host = window.ultronDesktop;
    if (!host || typeof host.getMissionControlConfig !== 'function') {
      showToast('Mission Control API bridge is unavailable in this browser preview.');
      return;
    }
    try {
      missionConfig = await host.getMissionControlConfig();
      let ready = false;
      for (let attempt = 0; attempt < 16; attempt += 1) {
        try {
          const response = await fetch(missionConfig.baseUrl + '/health');
          if (response.ok) { ready = true; break; }
        } catch {}
        await new Promise((resolve) => window.setTimeout(resolve, 400));
      }
      if (!ready) throw new Error('Local Mission Control engine did not become ready.');
      await refreshMissionState();
      const auditSnapshot = await missionRequest('/api/audit?limit=12');
      (auditSnapshot.events || []).slice().reverse().forEach((event) => {
        addMissionEvent(event.event_type, event.payload, event.occurred_at);
      });
      $('#overview-engine').textContent = 'ONLINE';
      addMissionEvent('engine_connected', { status: 'ready' });
      const socketUrl = missionConfig.baseUrl.replace(/^http/, 'ws') +
        '/ws/events?token=' + encodeURIComponent(missionConfig.token);
      missionSocket = new WebSocket(socketUrl);
      missionSocket.addEventListener('message', async (message) => {
        try {
          const event = JSON.parse(message.data);
          addMissionEvent(event.type, event.payload, event.occurred_at);
          if (event.type === 'approval_requested' || event.type === 'approval_decided' ||
              event.type === 'action_result' || event.type === 'global_stop' || event.type === 'mode_changed') {
            await refreshMissionState();
            if ($('#page-activity').classList.contains('active')) await loadAuditHistory();
          }
        } catch {}
      });
      missionSocket.addEventListener('close', () => addMissionEvent('event_stream_closed', {}));
      $('#engine-label').textContent = 'MISSION CONTROL ONLINE';
      $('#engine-detail').textContent = 'Authenticated loopback session';
      $('#engine-dot').style.background = '#5bd5a2';
    } catch (error) {
      $('#engine-label').textContent = 'MISSION CONTROL OFFLINE';
      $('#engine-detail').textContent = error.message || 'Local API unavailable';
      $('#engine-dot').style.background = '#e27b7b';
      showToast(error.message || 'Mission Control could not connect.');
    }
  }

  $('#mode-select').addEventListener('change', async (event) => {
    try {
      const result = await missionRequest('/api/mode', {
        method: 'PUT',
        body: JSON.stringify({ mode: event.target.value })
      });
      $('#overview-mode').textContent = result.mode.toUpperCase();
      showToast('Guardian mode changed to ' + result.mode.toUpperCase() + '.');
    } catch (error) {
      showToast(error.message);
      event.target.value = 'safe';
    }
  });
  $('#global-stop').addEventListener('click', () => void stopMission());
  connectMissionControl();

})();