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
  }

  function renderFile(name) {
    const source = demoFiles[name] || '// This preview file is not available.';
    $('#active-file-name').textContent = name;
    $('#code-content').textContent = source;
    $('#line-numbers').textContent = source.split('\\n').map((_, index) => index + 1).join('\\n');
    $$('.file-row').forEach((row) => row.classList.toggle('selected', row.dataset.file === name));
    $$('.editor-tab').forEach((tab) => tab.classList.toggle('active', tab.dataset.file === name));
    const type = name.endsWith('.css') ? 'CSS' : name.endsWith('.json') ? 'JSON' : name.endsWith('.md') ? 'Markdown' : name.endsWith('.html') ? 'HTML' : name.endsWith('.js') ? 'JavaScript' : name.endsWith('.py') ? 'Python' : 'TypeScript';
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

  const stopButton = $('#emergency-stop');
  if (stopButton) {
    stopButton.addEventListener('click', async () => {
      stopButton.disabled = true;
      try {
        const result = await window.ultronDesktop.request({ method: 'POST', path: '/v1/stop' });
        const scope = result && result.result ? result.result.scope : 'unknown';
        showToast('STOP acknowledged: ' + scope + '. No code-runner process is active.');
      } catch (error) {
        showToast('STOP could not be confirmed: ' + String(error.message || error));
      } finally {
        stopButton.disabled = false;
      }
    });
  }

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
    if (event.key === 'Escape') closeModal();
  });

  let engineStatusSubscription = null;
  let updateStatusSubscription = null;

  async function refreshBridgeStatus() {
    const host = window.ultronDesktop;
    if (!host || typeof host.request !== 'function') return;
    try {
      const response = await host.request({ method: 'GET', path: '/v1/status' });
      const status = response.status || {};
      if (status.developerStudio) {
        $('#engine-detail').textContent = status.developerStudio.runnerAvailable
          ? 'Bridge ready · sandbox runner available'
          : 'Bridge ready · isolated execution not enabled';
      }
    } catch { /* bridge readiness may still be pending */ }
  }

  async function syncDesktopStatus() {
    const host = window.ultronDesktop;
    if (!host || typeof host.getStatus !== 'function') {
      $('#engine-label').textContent = 'ENGINE STATUS UNAVAILABLE';
      $('#engine-detail').textContent = 'Browser preview / host bridge not detected';
      $('#engine-dot').style.background = '#71849a';
      return;
    }
    try {
      const hostStatus = await host.getStatus();
      let status = null;
      if (typeof host.request === 'function' && hostStatus.bridgeReady) {
        const response = await host.request({ method: 'GET', path: '/v1/status' });
        status = response.status || null;
      }
      renderEngineStatus(hostStatus.engine);
      if (status && status.developerStudio) {
        $('#engine-detail').textContent = status.developerStudio.runnerAvailable ? 'Bridge ready · sandbox runner available' : 'Bridge ready · execution safely disabled';
      }
      if (hostStatus.updater) {
        $('#update-state').textContent = String(hostStatus.updater.state || 'unknown').toUpperCase();
        $('#update-label').textContent = hostStatus.updater.message || 'Desktop update service';
      }
    } catch {
      $('#engine-label').textContent = 'ENGINE STATUS UNAVAILABLE';
      $('#engine-detail').textContent = 'Could not read desktop status';
    }
    if (typeof host.onEngineStatus === 'function' && !engineStatusSubscription) {
      engineStatusSubscription = host.onEngineStatus((data) => {
        renderEngineStatus(data && data.state);
        if (data && data.bridgeReady) void refreshBridgeStatus();
      });
    }
    if (typeof host.onUpdateStatus === 'function' && !updateStatusSubscription) {
      updateStatusSubscription = host.onUpdateStatus((data) => {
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
})();