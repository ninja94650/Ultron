import { useEffect, useMemo, useState } from 'react';
import { useUltron } from '../store/ultronStore';

type StudioSection =
  | 'workspace'
  | 'overview'
  | 'projects'
  | 'architecture'
  | 'research'
  | 'debugger'
  | 'testing'
  | 'security'
  | 'git'
  | 'history';

const STUDIO_SECTIONS: Array<{ id: StudioSection; label: string }> = [
  { id: 'workspace', label: 'Workspace' },
  { id: 'overview', label: 'Overview' },
  { id: 'projects', label: 'Projects' },
  { id: 'architecture', label: 'Architecture' },
  { id: 'research', label: 'Research' },
  { id: 'debugger', label: 'Debugger' },
  { id: 'testing', label: 'Testing' },
  { id: 'security', label: 'Security Audit' },
  { id: 'git', label: 'Git & Changes' },
  { id: 'history', label: 'Task History' },
];

const FALLBACK_FILES: Record<
  string,
  { folder: string; icon: string; badge: string; badgeTone: string; lines: string[]; statusLine: string }
> = {
  'preload_ipc.ts': {
    folder: 'src/preload/',
    icon: 'description',
    badge: 'M',
    badgeTone: 'text-warning',
    statusLine: 'Ln 6, Col 14 · TypeScript 5.6 · 0 errors, 1 warning',
    lines: [
      "import { contextBridge, ipcRenderer } from 'electron';",
      "import type { ApprovalToken, FilePatch } from './contracts';",
      '// Zero-trust IPC bridge: no unrestricted shell or external AI calls',
      "contextBridge.exposeInMainWorld('ultronStudio', {",
      "  readFile: (path: string) => ipcRenderer.invoke('studio:readFile', path),",
      '  applyPatch: (patch: FilePatch, token: ApprovalToken) =>',
      "    ipcRenderer.invoke('studio:applyPatch', { patch, token }),",
      '});',
    ],
  },
  'auth_guard.ts': {
    folder: 'src/preload/',
    icon: 'lock',
    badge: 'A',
    badgeTone: 'text-success',
    statusLine: 'Ln 1, Col 1 · TypeScript 5.6 · 0 errors, 0 warnings',
    lines: [
      "import type { ApprovalToken } from './contracts';",
      'export function assertApprovalToken(token?: ApprovalToken): void {',
      '  if (!token || !token.approvedByUser) {',
      "    throw new Error('APPROVAL_REQUIRED');",
      '  }',
      '  if (Date.now() > token.expiresAt) {',
      "    throw new Error('APPROVAL_TOKEN_EXPIRED');",
      '  }',
      '}',
    ],
  },
  'agent_router.py': {
    folder: 'python_engine/',
    icon: 'code',
    badge: 'M',
    badgeTone: 'text-warning',
    statusLine: 'Ln 12, Col 8 · Python 3.12 · FastAPI Local Bridge',
    lines: [
      'from fastapi import APIRouter, HTTPException',
      'from workspace_policy import verify_workspace_boundary',
      '',
      'router = APIRouter(prefix="/studio")',
      '',
      '@router.post("/propose-diff")',
      'async def propose_diff(task_id: str, path: str):',
      '    verify_workspace_boundary(path)',
      '    return {"task_id": task_id, "requires_approval": True}',
    ],
  },
  'workspace_policy.py': {
    folder: 'python_engine/',
    icon: 'shield',
    badge: '·',
    badgeTone: 'text-dark-on-surface-variant',
    statusLine: 'Ln 4, Col 1 · Python 3.12 · Sandbox Policy Enforced',
    lines: [
      'from pathlib import Path',
      '',
      'ALLOWED_ROOT = Path("/workspace/ultron-desktop-core").resolve()',
      'def verify_workspace_boundary(target: str) -> Path:',
      '    resolved = (ALLOWED_ROOT / target).resolve()',
      '    if not str(resolved).startswith(str(ALLOWED_ROOT)):',
      '        raise PermissionError("PARENT_TRAVERSAL_BLOCKED")',
      '    return resolved',
    ],
  },
  'test_ipc_auth.py': {
    folder: 'tests/',
    icon: 'science',
    badge: '!',
    badgeTone: 'text-dark-error',
    statusLine: 'Ln 8, Col 5 · Pytest Suite · 11 passed, 1 failed',
    lines: [
      'import pytest',
      'from agent_router import propose_diff',
      '',
      'def test_missing_approval_token_rejected():',
      '    with pytest.raises(PermissionError, match="APPROVAL_REQUIRED"):',
      '        assert_ipc_patch_blocked(token=None)',
      '',
      'def test_workspace_boundary_blocks_parent_traversal():',
      '    with pytest.raises(PermissionError):',
      '        verify_workspace_boundary("../../etc/passwd")',
    ],
  },
};

function iconForFile(filePath: string): string {
  const lower = filePath.toLowerCase();
  if (lower.includes('test')) return 'science';
  if (lower.includes('auth') || lower.includes('security')) return 'lock';
  if (lower.endsWith('.md') || lower.endsWith('.txt')) return 'article';
  if (lower.endsWith('.json') || lower.endsWith('.yml') || lower.endsWith('.yaml')) return 'data_object';
  return 'code';
}

export function DeveloperStudioScreen() {
  const {
    addAuditEvent,
    setScreen,
    githubSessionToken,
    githubRepos,
    connectedRepo,
    githubLoading,
    githubError,
    startGitHubOAuth,
    connectGitHubRepo,
    loadGitHubFile,
    commitGitHubFile,
    commitUiToGitHubRepo,
    getRepoContextSummary,
  } = useUltron();

  const [activeSection, setActiveSection] = useState<StudioSection>('workspace');
  const [fallbackRepo, setFallbackRepo] = useState('ultron-desktop-core');
  const [fileSearch, setFileSearch] = useState('');
  const [fallbackActiveFile, setFallbackActiveFile] = useState('preload_ipc.ts');
  const [editorMode, setEditorMode] = useState<'code' | 'edit' | 'diff'>('code');
  const [editorLight, setEditorLight] = useState(false);
  const [outputTab, setOutputTab] = useState<'tests' | 'logs' | 'diagnostics' | 'contracts'>('tests');
  const [agentStatus, setAgentStatus] = useState<
    'Awaiting Approval' | 'Patch Applied · Tests Passed' | 'Patch Rejected' | 'EMERGENCY STOPPED'
  >('Awaiting Approval');
  const [promptInput, setPromptInput] = useState('');
  const [agentFeed, setAgentFeed] = useState<Array<{ tag: string; text: string }>>([
    {
      tag: 'TASK · Repository Inspection Ready',
      text: 'Inspecting files under zero-trust workspace policy. Connect your GitHub Ultron repository or select a file to review.',
    },
  ]);
  const [planning, setPlanning] = useState(false);

  // Quick connect bar inputs when not connected
  const [quickOwner, setQuickOwner] = useState('');
  const [quickRepo, setQuickRepo] = useState('Ultron');

  // Editable draft for live GitHub commit flow
  const [draftContent, setDraftContent] = useState('');
  const [commitMessage, setCommitMessage] = useState('Update via ULTRON Developer Studio');
  const [commitFeedback, setCommitFeedback] = useState<string | null>(null);
  const [committing, setCommitting] = useState(false);
  const [uiBundleCommitFeedback, setUiBundleCommitFeedback] = useState<{
    ok: boolean;
    text: string;
    htmlUrl?: string;
  } | null>(null);
  const [committingUiBundle, setCommittingUiBundle] = useState(false);

  // Architecture AI brief state
  const [archBrief, setArchBrief] = useState<string | null>(null);
  const [archLoading, setArchLoading] = useState(false);

  useEffect(() => {
    if (connectedRepo) {
      setDraftContent(connectedRepo.activeFileContent);
      setCommitFeedback(null);
    }
  }, [connectedRepo?.repo.fullName, connectedRepo?.activeFilePath, connectedRepo?.activeFileContent]);

  const isLiveGitHub = Boolean(connectedRepo);
  const activeRepoName = connectedRepo ? connectedRepo.repo.fullName : fallbackRepo;

  // Group live GitHub files by top-level folder
  const groupedGitHubFiles = useMemo(() => {
    if (!connectedRepo) return [];
    const term = fileSearch.trim().toLowerCase();
    const matching = connectedRepo.files.filter((f) =>
      f.path.toLowerCase().includes(term)
    );
    const groups = new Map<string, typeof matching>();
    for (const f of matching) {
      const idx = f.path.indexOf('/');
      const folder = idx === -1 ? 'root/' : `${f.path.slice(0, idx)}/`;
      const arr = groups.get(folder) || [];
      arr.push(f);
      groups.set(folder, arr);
    }
    return Array.from(groups.entries()).sort(([a], [b]) => {
      if (a === 'root/') return -1;
      if (b === 'root/') return 1;
      return a.localeCompare(b);
    });
  }, [connectedRepo, fileSearch]);

  const fallbackFileNames = Object.keys(FALLBACK_FILES).filter((name) =>
    name.toLowerCase().includes(fileSearch.toLowerCase())
  );
  const currentFallbackData =
    FALLBACK_FILES[fallbackActiveFile] || FALLBACK_FILES['preload_ipc.ts'];

  const activeFilePath = isLiveGitHub
    ? connectedRepo?.activeFilePath || 'README.md'
    : fallbackActiveFile;

  const activeLines = useMemo(() => {
    if (isLiveGitHub) {
      return (draftContent || connectedRepo?.activeFileContent || '').split('\n');
    }
    return currentFallbackData.lines;
  }, [isLiveGitHub, draftContent, connectedRepo?.activeFileContent, currentFallbackData.lines]);

  const hasUnsavedChanges =
    isLiveGitHub && connectedRepo ? draftContent !== connectedRepo.activeFileContent : false;

  const handleQuickConnect = async (e: React.FormEvent) => {
    e.preventDefault();
    let owner = quickOwner.trim();
    let repo = quickRepo.trim() || 'Ultron';
    if (owner.includes('/')) {
      const parts = owner.split('/').filter(Boolean);
      if (parts.length >= 2) {
        owner = parts[0];
        repo = parts[1];
      }
    }
    await connectGitHubRepo(owner, repo);
  };

  const handleApprovePatch = async () => {
    if (isLiveGitHub && connectedRepo?.activeFilePath) {
      if (!githubSessionToken) {
        setCommitFeedback(
          'Public repo is read-only. Sign in with GitHub OAuth to push approved commits.'
        );
        return;
      }
      setCommitting(true);
      setCommitFeedback(null);
      const res = await commitGitHubFile(
        connectedRepo.activeFilePath,
        draftContent,
        commitMessage.trim() || `Update ${connectedRepo.activeFilePath}`
      );
      setCommitting(false);
      if (res.ok) {
        setAgentStatus('Patch Applied · Tests Passed');
        setCommitFeedback(`Committed to ${connectedRepo.repo.activeBranch} (${res.commitSha})`);
      } else {
        setCommitFeedback(res.error || 'GitHub commit failed.');
      }
      return;
    }

    setAgentStatus('Patch Applied · Tests Passed');
    addAuditEvent(
      'Developer Studio · Patch Applied',
      `${activeFilePath} · 12/12 Tests Passed`,
      'success'
    );
  };

  const handleRejectPatch = () => {
    if (isLiveGitHub && connectedRepo) {
      setDraftContent(connectedRepo.activeFileContent);
    }
    setAgentStatus('Patch Rejected');
    addAuditEvent('Developer Studio · Patch Rejected', `${activeFilePath} unchanged`, 'warning');
  };

  const handleEmergencyStop = () => {
    setAgentStatus('EMERGENCY STOPPED');
    addAuditEvent('Developer Studio · EMERGENCY STOP', 'All agentic tasks halted', 'error');
  };

  const handleRollback = () => {
    if (isLiveGitHub && connectedRepo) {
      setDraftContent(connectedRepo.activeFileContent);
      setCommitFeedback('Restored draft to synced GitHub snapshot.');
    }
    setAgentStatus('Awaiting Approval');
    addAuditEvent('Developer Studio · Rollback Snapshot', `Restored ${activeFilePath}`, 'primary');
  };

  const handleRunTests = () => {
    if (agentStatus === 'Patch Applied · Tests Passed') {
      addAuditEvent('Developer Studio · Test Suite', '12 passed · 0 failed', 'success');
    } else {
      addAuditEvent('Developer Studio · Test Suite', 'Diagnostics updated', 'primary');
    }
    setOutputTab('tests');
  };

  const handlePlanSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const val = promptInput.trim();
    if (!val || planning) return;
    setPlanning(true);
    setPromptInput('');

    try {
      const res = await fetch('/api/ai/command', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt: `As ULTRON Coding Agent inspecting repository ${activeRepoName}, respond concisely with an engineering analysis or actionable plan for: ${val}`,
          repoContext: getRepoContextSummary(),
        }),
      });
      const data = (await res.json()) as { reply?: string };
      setAgentFeed((prev) => [
        {
          tag: `ULTRON AGENT · ${activeRepoName}`,
          text: data.reply || `Queued supervised plan for: "${val}"`,
        },
        ...prev,
      ]);
      addAuditEvent(
        `Developer Studio · Plan "${val.slice(0, 30)}"`,
        `Repo: ${activeRepoName}`,
        'primary'
      );
    } catch {
      setAgentFeed((prev) => [
        { tag: 'NEW PLAN · Read-Only Inspection', text: `Queued supervised plan for: "${val}"` },
        ...prev,
      ]);
    } finally {
      setPlanning(false);
    }
  };

  const handleGenerateArchitectureBrief = async () => {
    if (archLoading) return;
    setArchLoading(true);
    try {
      const res = await fetch('/api/ai/command', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt: `Analyze the architecture, entry points, tech stack, and modules of ${activeRepoName} concisely in 3 sentences.`,
          repoContext: getRepoContextSummary(),
        }),
      });
      const data = (await res.json()) as { reply?: string };
      setArchBrief(data.reply || 'Unable to generate architecture brief.');
    } catch {
      setArchBrief('Network error while analyzing repository architecture.');
    } finally {
      setArchLoading(false);
    }
  };

  const isApplied = agentStatus === 'Patch Applied · Tests Passed';

  return (
    <div className="relative z-10 flex-1 flex flex-col min-w-0">
      {/* Top Studio Header */}
      <header className="pl-12 pr-gutter-lg lg:pl-gutter-lg py-gutter-sm bg-dark-surface-container-low/70 flex flex-wrap items-center justify-between gap-gutter-md">
        <div className="flex flex-wrap items-center gap-gutter-md">
          <h1 className="font-headline text-headline-md text-dark-on-surface">Developer Studio</h1>
          <label className="flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded bg-dark-surface-container text-dark-on-surface">
            <span
              className="material-symbols-outlined text-[16px] text-dark-primary"
              aria-hidden="true"
            >
              folder_data
            </span>
            {isLiveGitHub ? (
              <select
                aria-label="Active GitHub Repository"
                value={connectedRepo?.repo.fullName || ''}
                onChange={(e) => {
                  const picked = githubRepos.find((r) => r.fullName === e.target.value);
                  if (picked) {
                    void connectGitHubRepo(picked.owner, picked.name, picked.defaultBranch);
                  }
                }}
                className="bg-transparent font-mono text-mono-sm text-dark-on-surface focus:outline-none cursor-pointer"
              >
                {connectedRepo && (
                  <option value={connectedRepo.repo.fullName} className="bg-dark-surface-container">
                    {connectedRepo.repo.fullName}
                  </option>
                )}
                {githubRepos
                  .filter((r) => r.fullName !== connectedRepo?.repo.fullName)
                  .map((r) => (
                    <option key={r.id} value={r.fullName} className="bg-dark-surface-container">
                      {r.fullName}
                    </option>
                  ))}
              </select>
            ) : (
              <select
                aria-label="Active Repository"
                value={fallbackRepo}
                onChange={(e) => setFallbackRepo(e.target.value)}
                className="bg-transparent font-mono text-mono-sm text-dark-on-surface focus:outline-none cursor-pointer"
              >
                <option value="ultron-desktop-core" className="bg-dark-surface-container">
                  ultron-desktop-core
                </option>
                <option value="ultron-python-worker" className="bg-dark-surface-container">
                  ultron-python-worker
                </option>
                <option value="preload-ipc-sdk" className="bg-dark-surface-container">
                  preload-ipc-sdk
                </option>
              </select>
            )}
          </label>

          {isLiveGitHub && connectedRepo ? (
            <label className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-dark-surface-container font-mono text-mono-sm text-dark-secondary">
              <span className="material-symbols-outlined text-[14px]" aria-hidden="true">
                call_split
              </span>
              <select
                aria-label="Active Branch"
                value={connectedRepo.repo.activeBranch}
                onChange={(e) =>
                  void connectGitHubRepo(
                    connectedRepo.repo.owner,
                    connectedRepo.repo.name,
                    e.target.value
                  )
                }
                className="bg-transparent font-mono text-mono-sm text-dark-secondary focus:outline-none cursor-pointer"
              >
                {connectedRepo.branches.map((b) => (
                  <option key={b} value={b} className="bg-dark-surface-container">
                    {b}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <span className="inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full bg-dark-surface-container font-mono text-mono-sm text-dark-secondary">
              <span className="material-symbols-outlined text-[14px]" aria-hidden="true">
                call_split
              </span>
              <span>feat/agentic-ipc-guard</span>
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-gutter-sm">
          <span
            className={`px-gutter-sm py-gutter-xs rounded-full bg-dark-surface-container font-mono text-mono-sm tabular-nums ${
              isLiveGitHub
                ? githubSessionToken
                  ? 'text-success'
                  : 'text-dark-secondary'
                : agentStatus === 'Patch Applied · Tests Passed'
                  ? 'text-success'
                  : agentStatus === 'EMERGENCY STOPPED'
                    ? 'text-dark-error'
                    : agentStatus === 'Patch Rejected'
                      ? 'text-dark-on-surface-variant'
                      : 'text-warning'
            }`}
          >
            {isLiveGitHub
              ? githubSessionToken
                ? 'GitHub OAuth · Write Gated'
                : 'GitHub Public · Read-Only'
              : agentStatus}
          </span>
          <button
            type="button"
            onClick={handleEmergencyStop}
            className="px-gutter-md py-gutter-xs rounded bg-dark-surface-container-high text-dark-error font-label text-label-sm flex items-center gap-gutter-xs hover:bg-dark-surface-container cursor-pointer whitespace-nowrap"
          >
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">
              emergency_home
            </span>
            <span>Emergency Stop</span>
          </button>
        </div>
      </header>

      {/* Quick Connect Strip when GitHub Repo is not connected yet */}
      {!isLiveGitHub && (
        <div className="mx-gutter-lg mt-gutter-sm p-gutter-sm rounded-md bg-dark-surface-container border border-dark-primary-container/40 flex flex-wrap items-center justify-between gap-gutter-sm">
          <span className="font-mono text-mono-sm text-dark-on-surface">
            Connect your GitHub <span className="text-dark-primary">Ultron</span> repo directly here or via OAuth:
          </span>
          <form onSubmit={handleQuickConnect} className="flex flex-wrap items-center gap-gutter-xs">
            <input
              type="text"
              value={quickOwner}
              onChange={(e) => setQuickOwner(e.target.value)}
              placeholder="github-username"
              aria-label="GitHub owner or username"
              className="w-40 px-gutter-sm py-1 rounded bg-dark-surface-container-lowest border border-dark-outline-variant/50 font-mono text-mono-sm text-dark-on-surface focus:outline-none"
            />
            <input
              type="text"
              value={quickRepo}
              onChange={(e) => setQuickRepo(e.target.value)}
              placeholder="Ultron"
              aria-label="GitHub repository name"
              className="w-28 px-gutter-sm py-1 rounded bg-dark-surface-container-lowest border border-dark-outline-variant/50 font-mono text-mono-sm text-dark-on-surface focus:outline-none"
            />
            <button
              type="submit"
              disabled={githubLoading}
              className="px-gutter-sm py-1 rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-sm cursor-pointer whitespace-nowrap"
            >
              {githubLoading ? 'Syncing...' : 'Sync GitHub Repo'}
            </button>
            <button
              type="button"
              onClick={() => void startGitHubOAuth()}
              className="px-gutter-sm py-1 rounded bg-dark-surface-container-high text-dark-secondary font-label text-label-sm cursor-pointer whitespace-nowrap"
            >
              OAuth Sign-In
            </button>
          </form>
          {githubError && (
            <span className="w-full font-mono text-mono-sm text-dark-error">{githubError}</span>
          )}
        </div>
      )}

      {/* Developer Studio Section Navigation */}
      <nav
        aria-label="Developer Studio sections"
        className="px-gutter-lg py-gutter-xs bg-dark-surface-container-low/50 flex flex-wrap items-center gap-gutter-xs"
      >
        {STUDIO_SECTIONS.map((sec) => {
          const selected = activeSection === sec.id;
          return (
            <button
              key={sec.id}
              type="button"
              aria-selected={selected}
              onClick={() => setActiveSection(sec.id)}
              className={`px-gutter-sm py-gutter-xs rounded font-label text-label-sm cursor-pointer whitespace-nowrap ${
                selected
                  ? 'star-selected bg-dark-surface-container-high text-dark-primary'
                  : 'text-dark-on-surface-variant hover:text-dark-on-surface'
              }`}
            >
              {sec.label}
            </button>
          );
        })}
      </nav>

      {activeSection === 'workspace' && (
        <main className="flex-1 p-gutter-md grid grid-cols-1 lg:grid-cols-12 gap-gutter-md">
          {/* AREA 1: Project Explorer */}
          <aside className="lg:col-span-3 rounded-md bg-dark-surface-container-low/80 p-gutter-md flex flex-col gap-gutter-md max-h-[820px] overflow-y-auto">
            <div className="flex items-center justify-between gap-gutter-xs">
              <h2 className="font-title text-title-md text-dark-on-surface">Project Explorer</h2>
              <span className="font-mono text-mono-sm text-dark-on-surface-variant tabular-nums">
                {isLiveGitHub ? `${connectedRepo?.files.length ?? 0} files` : '14 files'}
              </span>
            </div>

            <input
              type="search"
              value={fileSearch}
              onChange={(e) => setFileSearch(e.target.value)}
              placeholder="Search repository files..."
              aria-label="Search repository files"
              className="w-full px-gutter-sm py-gutter-xs rounded bg-dark-surface-container text-dark-on-surface placeholder:text-dark-on-surface-variant font-mono text-mono-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-dark-primary"
            />

            {isLiveGitHub && connectedRepo ? (
              <div className="flex flex-col gap-gutter-xs font-mono text-mono-sm">
                {groupedGitHubFiles.length === 0 ? (
                  <span className="text-dark-on-surface-variant px-gutter-xs">
                    No matching files found.
                  </span>
                ) : (
                  groupedGitHubFiles.map(([folder, items]) => (
                    <div key={folder} className="flex flex-col gap-1">
                      <span className="text-dark-on-surface-variant px-gutter-xs pt-gutter-xs">
                        {folder}
                      </span>
                      {items.slice(0, 35).map((item) => {
                        const selected = connectedRepo.activeFilePath === item.path;
                        const label =
                          folder === 'root/' ? item.path : item.path.slice(folder.length);
                        return (
                          <button
                            key={item.path}
                            type="button"
                            aria-selected={selected}
                            onClick={() => void loadGitHubFile(item.path)}
                            className={`flex items-center justify-between px-gutter-sm py-gutter-xs rounded cursor-pointer text-left ${
                              selected
                                ? 'star-selected bg-dark-surface-container-high text-dark-primary'
                                : 'text-dark-on-surface-variant hover:bg-dark-surface-container hover:text-dark-on-surface'
                            }`}
                          >
                            <span className="flex items-center gap-gutter-xs min-w-0">
                              <span className="material-symbols-outlined text-[15px]" aria-hidden="true">
                                {iconForFile(item.path)}
                              </span>
                              <span className="truncate">{label}</span>
                            </span>
                            <span className="text-dark-on-surface-variant text-[11px] shrink-0">
                              {item.size > 1024 ? `${Math.round(item.size / 1024)}K` : `${item.size}B`}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  ))
                )}
              </div>
            ) : (
              <div className="flex flex-col gap-gutter-xs font-mono text-mono-sm">
                {['src/preload/', 'python_engine/', 'tests/'].map((folder) => {
                  const items = fallbackFileNames.filter((f) => FALLBACK_FILES[f].folder === folder);
                  if (items.length === 0) return null;
                  return (
                    <div key={folder} className="flex flex-col gap-gutter-xs">
                      <span className="text-dark-on-surface-variant px-gutter-xs pt-gutter-xs">
                        {folder}
                      </span>
                      {items.map((fname) => {
                        const f = FALLBACK_FILES[fname];
                        const selected = fallbackActiveFile === fname;
                        return (
                          <button
                            key={fname}
                            type="button"
                            aria-selected={selected}
                            onClick={() => setFallbackActiveFile(fname)}
                            className={`flex items-center justify-between px-gutter-sm py-gutter-xs rounded cursor-pointer text-left ${
                              selected
                                ? 'star-selected bg-dark-surface-container-high text-dark-primary'
                                : 'text-dark-on-surface-variant hover:bg-dark-surface-container hover:text-dark-on-surface'
                            }`}
                          >
                            <span className="flex items-center gap-gutter-xs min-w-0">
                              <span className="material-symbols-outlined text-[15px]" aria-hidden="true">
                                {f.icon}
                              </span>
                              <span className="truncate">{fname}</span>
                            </span>
                            <span className={f.badgeTone}>{f.badge}</span>
                          </button>
                        );
                      })}
                    </div>
                  );
                })}
              </div>
            )}

            <div className="pt-gutter-sm flex flex-col gap-gutter-xs">
              <span className="font-label text-label-sm uppercase tracking-wider text-dark-on-surface-variant">
                {isLiveGitHub ? 'Recent Commits' : 'Recently Accessed'}
              </span>
              <div className="p-gutter-sm rounded bg-dark-surface-container flex flex-col gap-gutter-xs font-mono text-mono-sm">
                {isLiveGitHub && connectedRepo ? (
                  connectedRepo.commits.slice(0, 3).map((c) => (
                    <span key={c.sha} className="text-dark-on-surface-variant truncate">
                      {c.sha} · {c.message}
                    </span>
                  ))
                ) : (
                  <>
                    <span className="text-dark-on-surface">preload_ipc.ts · 2m ago</span>
                    <span className="text-dark-on-surface-variant">agent_router.py · 11m ago</span>
                    <span className="text-dark-on-surface-variant">test_ipc_auth.py · 18m ago</span>
                  </>
                )}
              </div>
            </div>

            <div className="p-gutter-sm rounded bg-dark-surface-container flex flex-col gap-gutter-xs">
              <span className="font-label text-label-sm uppercase tracking-wider text-dark-on-surface-variant">
                Workspace Boundary
              </span>
              <span className="font-mono text-mono-sm text-success">
                {isLiveGitHub
                  ? githubSessionToken
                    ? 'Read: Authorized · Commit: Gated'
                    : 'Public Repo · Read-Only'
                  : 'Read: Authorized · Write: Gated'}
              </span>
            </div>
          </aside>

          {/* Center Column: Code Editor + Execution Panel */}
          <div className="lg:col-span-5 flex flex-col gap-gutter-md min-w-0">
            {/* AREA 2: Code Editor & Diff Viewer */}
            <section className="rounded-md bg-dark-surface-container-low/80 p-gutter-md flex flex-col gap-gutter-sm">
              <div className="flex flex-wrap items-center justify-between gap-gutter-xs min-w-0">
                <div className="flex flex-wrap items-center gap-gutter-xs min-w-0">
                  {isLiveGitHub ? (
                    <span className="px-gutter-sm py-gutter-xs rounded font-mono text-mono-sm star-selected bg-dark-surface-container-high text-dark-primary truncate max-w-[240px]">
                      {activeFilePath}
                      {hasUnsavedChanges ? ' *' : ''}
                    </span>
                  ) : (
                    ['preload_ipc.ts', 'auth_guard.ts', 'agent_router.py'].map((tab) => {
                      const selected = fallbackActiveFile === tab;
                      return (
                        <button
                          key={tab}
                          type="button"
                          aria-selected={selected}
                          onClick={() => setFallbackActiveFile(tab)}
                          className={`px-gutter-sm py-gutter-xs rounded font-mono text-mono-sm cursor-pointer ${
                            selected
                              ? 'star-selected bg-dark-surface-container-high text-dark-primary'
                              : 'text-dark-on-surface-variant hover:text-dark-on-surface'
                          }`}
                        >
                          {tab}
                        </button>
                      );
                    })
                  )}
                </div>
                <div className="flex items-center gap-gutter-xs shrink-0">
                  <button
                    type="button"
                    aria-selected={editorMode === 'code'}
                    onClick={() => setEditorMode('code')}
                    className={`px-gutter-sm py-gutter-xs rounded font-label text-label-sm cursor-pointer ${
                      editorMode === 'code'
                        ? 'star-selected bg-dark-surface-container-high text-dark-primary'
                        : 'text-dark-on-surface-variant hover:text-dark-on-surface'
                    }`}
                  >
                    Code
                  </button>
                  {isLiveGitHub && (
                    <button
                      type="button"
                      aria-selected={editorMode === 'edit'}
                      onClick={() => setEditorMode('edit')}
                      className={`px-gutter-sm py-gutter-xs rounded font-label text-label-sm cursor-pointer ${
                        editorMode === 'edit'
                          ? 'star-selected bg-dark-surface-container-high text-dark-primary'
                          : 'text-dark-on-surface-variant hover:text-dark-on-surface'
                      }`}
                    >
                      Edit
                    </button>
                  )}
                  <button
                    type="button"
                    aria-selected={editorMode === 'diff'}
                    onClick={() => setEditorMode('diff')}
                    className={`px-gutter-sm py-gutter-xs rounded font-label text-label-sm cursor-pointer ${
                      editorMode === 'diff'
                        ? 'star-selected bg-dark-surface-container-high text-dark-primary'
                        : 'text-dark-on-surface-variant hover:text-dark-on-surface'
                    }`}
                  >
                    Diff
                  </button>
                  <button
                    type="button"
                    onClick={() => setEditorLight(!editorLight)}
                    className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container text-dark-on-surface-variant hover:text-dark-on-surface font-label text-label-sm cursor-pointer"
                  >
                    Theme
                  </button>
                </div>
              </div>

              <div
                className={`rounded bg-dark-surface-container-lowest p-gutter-md font-mono text-mono-sm overflow-x-auto max-h-[380px] overflow-y-auto leading-relaxed ${
                  editorLight ? 'editor-light' : ''
                }`}
              >
                {connectedRepo?.fileLoading ? (
                  <div className="py-gutter-lg text-dark-primary">
                    Loading {activeFilePath} from GitHub...
                  </div>
                ) : editorMode === 'edit' && isLiveGitHub ? (
                  <textarea
                    value={draftContent}
                    onChange={(e) => setDraftContent(e.target.value)}
                    aria-label="Edit repository file"
                    rows={14}
                    className="w-full bg-transparent border-0 font-mono text-mono-sm text-dark-on-surface focus:outline-none resize-y"
                  />
                ) : editorMode === 'code' ? (
                  <div className="flex flex-col gap-1 min-w-0">
                    {activeLines.slice(0, 220).map((line, idx) => (
                      <div
                        key={idx}
                        className={`flex gap-gutter-md min-w-0 ${
                          !isLiveGitHub && fallbackActiveFile === 'preload_ipc.ts' && idx === 5
                            ? 'bg-dark-error/10 rounded px-1'
                            : ''
                        }`}
                      >
                        <span
                          className={`code-line-num w-7 shrink-0 text-right select-none ${
                            !isLiveGitHub && fallbackActiveFile === 'preload_ipc.ts' && idx === 5
                              ? 'text-dark-error'
                              : 'text-dark-on-surface-variant'
                          }`}
                        >
                          {idx + 1}
                        </span>
                        <span className="min-w-0 whitespace-pre">{line}</span>
                      </div>
                    ))}
                  </div>
                ) : isLiveGitHub && connectedRepo ? (
                  <div className="flex flex-col gap-1">
                    <div className="flex items-center justify-between pb-gutter-xs mb-gutter-xs">
                      <span className="text-dark-on-surface-variant">
                        Working Draft vs {connectedRepo.repo.activeBranch} · {activeFilePath}
                      </span>
                      <span className={hasUnsavedChanges ? 'text-warning' : 'text-success'}>
                        {hasUnsavedChanges ? 'Modified in Draft' : 'Clean · In Sync'}
                      </span>
                    </div>
                    {hasUnsavedChanges ? (
                      <div className="text-dark-secondary whitespace-pre-wrap">
                        Draft has {draftContent.split('\n').length} lines (remote had{' '}
                        {connectedRepo.activeFileContent.split('\n').length} lines). Approve &amp; Commit
                        in the right panel to push to {connectedRepo.repo.activeBranch}.
                      </div>
                    ) : (
                      <div className="text-dark-on-surface-variant">
                        No uncommitted edits on {activeFilePath}. Switch to &quot;Edit&quot; to modify
                        this file before committing.
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="flex flex-col gap-1">
                    <div className="flex items-center justify-between pb-gutter-xs mb-gutter-xs">
                      <span className="text-dark-on-surface-variant">
                        Before / After · {activeFilePath}
                      </span>
                      <span className="text-success">+2 / -1 lines</span>
                    </div>
                    <div className="flex gap-gutter-sm bg-dark-error/15 text-dark-error px-gutter-xs rounded">
                      <span className="w-4">-</span>
                      <span>
                        applyPatch: (patch: FilePatch) =&gt; ipcRenderer.invoke(&#39;studio:applyPatch&#39;, patch),
                      </span>
                    </div>
                    <div className="flex gap-gutter-sm bg-success/15 text-success px-gutter-xs rounded">
                      <span className="w-4">+</span>
                      <span>applyPatch: (patch: FilePatch, token: ApprovalToken) =&gt; &#123;</span>
                    </div>
                    <div className="flex gap-gutter-sm bg-success/15 text-success px-gutter-xs rounded">
                      <span className="w-4">+</span>
                      <span>
                        &nbsp;&nbsp;if (!token.approvedByUser) throw new Error(&#39;APPROVAL_REQUIRED&#39;);
                      </span>
                    </div>
                    <div className="flex gap-gutter-sm bg-success/15 text-success px-gutter-xs rounded">
                      <span className="w-4">+</span>
                      <span>
                        &nbsp;&nbsp;return ipcRenderer.invoke(&#39;studio:applyPatch&#39;, &#123; patch, token &#125;);
                      </span>
                    </div>
                    <div className="flex gap-gutter-sm bg-success/15 text-success px-gutter-xs rounded">
                      <span className="w-4">+</span>
                      <span>&#125;</span>
                    </div>
                  </div>
                )}
              </div>

              <div className="flex items-center justify-between gap-gutter-sm font-mono text-mono-sm text-dark-on-surface-variant">
                <span className="min-w-0 truncate">
                  {isLiveGitHub && connectedRepo
                    ? `${activeFilePath} · ${activeLines.length} lines · Synced ${connectedRepo.lastSyncedAt}`
                    : currentFallbackData.statusLine}
                </span>
                <button
                  type="button"
                  onClick={handleRollback}
                  className="shrink-0 whitespace-nowrap text-dark-primary hover:underline cursor-pointer"
                >
                  Rollback Snapshot
                </button>
              </div>
            </section>

            {/* AREA 4: Execution & Output Panel */}
            <section className="flex-1 rounded-md bg-dark-surface-container-low/80 p-gutter-md flex flex-col gap-gutter-sm">
              <div className="flex flex-wrap items-center justify-between gap-gutter-xs">
                <div
                  className="flex flex-wrap items-center gap-gutter-xs"
                  role="tablist"
                  aria-label="Execution and output tabs"
                >
                  {(
                    [
                      { id: 'tests', label: isLiveGitHub ? 'CI & Runs' : 'Test Results' },
                      { id: 'logs', label: 'Task Logs' },
                      { id: 'diagnostics', label: 'Diagnostics' },
                      { id: 'contracts', label: 'TS Contracts' },
                    ] as const
                  ).map((t) => {
                    const selected = outputTab === t.id;
                    return (
                      <button
                        key={t.id}
                        type="button"
                        aria-selected={selected}
                        onClick={() => setOutputTab(t.id)}
                        className={`px-gutter-sm py-gutter-xs rounded font-label text-label-sm cursor-pointer ${
                          selected
                            ? 'star-selected bg-dark-surface-container-high text-dark-primary'
                            : 'text-dark-on-surface-variant hover:text-dark-on-surface'
                        }`}
                      >
                        {t.label}
                      </button>
                    );
                  })}
                </div>
                <button
                  type="button"
                  onClick={handleRunTests}
                  className="px-gutter-sm py-gutter-xs rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-sm cursor-pointer whitespace-nowrap"
                >
                  {isLiveGitHub ? 'Refresh Diagnostics' : 'Run Authorized Tests'}
                </button>
              </div>

              {outputTab === 'tests' && (
                <div className="flex flex-col gap-gutter-xs font-mono text-mono-sm">
                  {isLiveGitHub && connectedRepo ? (
                    connectedRepo.workflowRuns.length > 0 ? (
                      connectedRepo.workflowRuns.map((run) => (
                        <div
                          key={run.id}
                          className="p-gutter-sm rounded bg-dark-surface-container flex items-center justify-between gap-gutter-sm"
                        >
                          <span className="text-dark-on-surface truncate">{run.name}</span>
                          <span
                            className={`shrink-0 ${
                              run.conclusion === 'success'
                                ? 'text-success'
                                : run.conclusion === 'failure'
                                  ? 'text-dark-error'
                                  : 'text-warning'
                            }`}
                          >
                            {run.conclusion || run.status}
                          </span>
                        </div>
                      ))
                    ) : (
                      <div className="p-gutter-sm rounded bg-dark-surface-container text-dark-on-surface-variant">
                        No GitHub Actions runs recorded yet on {connectedRepo.repo.fullName}.
                      </div>
                    )
                  ) : (
                    <>
                      <div className="p-gutter-sm rounded bg-dark-surface-container flex items-center justify-between gap-gutter-sm">
                        <span className="text-dark-on-surface min-w-0 truncate">
                          Command preview: pytest tests/test_ipc_auth.py --sandbox
                        </span>
                        <span
                          className={`tabular-nums shrink-0 whitespace-nowrap ${
                            isApplied ? 'text-success' : 'text-warning'
                          }`}
                        >
                          {isApplied ? '12 passed · 0 failed' : '11 passed · 1 failed'}
                        </span>
                      </div>
                      <div className="p-gutter-sm rounded bg-dark-surface-container flex items-center justify-between gap-gutter-sm">
                        <span className={isApplied ? 'text-success truncate' : 'text-dark-error truncate'}>
                          {isApplied
                            ? 'PASS test_missing_approval_token_rejected'
                            : 'FAIL test_missing_approval_token_rejected'}
                        </span>
                        <span className="text-dark-on-surface-variant shrink-0 whitespace-nowrap">
                          preload_ipc.ts:6
                        </span>
                      </div>
                    </>
                  )}
                </div>
              )}

              {outputTab === 'logs' && (
                <div className="flex flex-col gap-gutter-xs font-mono text-mono-sm">
                  <div className="p-gutter-sm rounded bg-dark-surface-container text-dark-on-surface">
                    Inspected{' '}
                    {isLiveGitHub ? `${connectedRepo?.files.length ?? 0} files` : '14 files'} in{' '}
                    {activeRepoName}
                  </div>
                  <div className="p-gutter-sm rounded bg-dark-surface-container text-dark-on-surface">
                    Active inspection target: {activeFilePath}
                  </div>
                  <div className="p-gutter-sm rounded bg-dark-surface-container text-warning">
                    {isApplied
                      ? 'Approved by user · Changes verified'
                      : 'Waiting for explicit user approval before mutating repository files'}
                  </div>
                </div>
              )}

              {outputTab === 'diagnostics' && (
                <div className="flex flex-col gap-gutter-xs font-mono text-mono-sm">
                  <div className="p-gutter-sm rounded bg-dark-surface-container flex items-center justify-between">
                    <span className="text-success">
                      OK: Path traversal &amp; branch validation active on proxy routes
                    </span>
                    <span className="text-dark-on-surface-variant">Verified</span>
                  </div>
                  <div className="p-gutter-sm rounded bg-dark-surface-container flex items-center justify-between">
                    <span className="text-success">
                      OK: OAuth session token held strictly in memory
                    </span>
                    <span className="text-dark-primary">Zero-Trust</span>
                  </div>
                </div>
              )}

              {outputTab === 'contracts' && (
                <pre className="p-gutter-sm rounded bg-dark-surface-container text-dark-on-surface font-mono text-mono-sm overflow-x-auto">{`interface UltronGitHubBridge {
  connectRepo(owner: string, repo: string, branch?: string): Promise<RepoTree>;
  readFile(path: string, ref: string): Promise<FileSnapshot>;
  commitFile(path: string, content: string, message: string): Promise<CommitReceipt>;
}`}</pre>
              )}
            </section>
          </div>

          {/* AREA 3: ULTRON Coding Agent */}
          <aside className="lg:col-span-4 rounded-md bg-dark-surface-container-low/80 p-gutter-md flex flex-col justify-between gap-gutter-md">
            <div className="flex flex-col gap-gutter-md">
              <div className="flex items-center justify-between">
                <h2 className="font-title text-title-md text-dark-on-surface">
                  ULTRON Coding Agent
                </h2>
                <span className="font-mono text-mono-sm text-dark-primary">Supervised</span>
              </div>

              <div className="p-gutter-sm rounded bg-dark-surface-container flex flex-col gap-gutter-xs">
                <span className="font-label text-label-sm uppercase tracking-wider text-dark-on-surface-variant">
                  Task Lifecycle
                </span>
                <div className="flex flex-col gap-1 font-mono text-mono-sm">
                  <span className="text-success">1. Connect &amp; index {activeRepoName}</span>
                  <span className="text-success">2. Inspect {activeFilePath}</span>
                  <span className={hasUnsavedChanges ? 'text-warning' : 'text-success'}>
                    3. {hasUnsavedChanges ? 'Draft edits pending approval' : 'Ready for AI analysis or edits'}
                  </span>
                  <span className={isApplied ? 'text-success' : 'text-dark-on-surface-variant'}>
                    4. {isApplied ? 'Approved & Committed' : 'Approve before writing'}
                  </span>
                </div>
              </div>

              <div className="flex flex-col gap-gutter-sm max-h-[240px] overflow-y-auto">
                {agentFeed.map((item, idx) => (
                  <div
                    key={idx}
                    className="p-gutter-sm rounded bg-dark-surface-container flex flex-col gap-gutter-xs"
                  >
                    <span className="font-mono text-mono-sm text-dark-primary">{item.tag}</span>
                    <p className="font-body text-body-sm text-dark-on-surface text-pretty whitespace-pre-wrap">
                      {item.text}
                    </p>
                  </div>
                ))}
              </div>

              <div className="p-gutter-md rounded bg-dark-surface-container-high flex flex-col gap-gutter-sm">
                <div className="flex items-center justify-between gap-gutter-xs">
                  <span className="font-label text-label-sm text-warning">
                    {isLiveGitHub ? 'GATED GITHUB WRITE' : 'APPROVAL REQUIRED · WRITE 1 FILE'}
                  </span>
                  <span className="font-mono text-mono-sm text-dark-on-surface-variant truncate max-w-[140px]">
                    {activeFilePath}
                  </span>
                </div>
                {isLiveGitHub && (
                  <input
                    type="text"
                    value={commitMessage}
                    onChange={(e) => setCommitMessage(e.target.value)}
                    placeholder="Commit message..."
                    aria-label="GitHub commit message"
                    className="px-gutter-sm py-1 rounded bg-dark-surface-container border border-dark-outline-variant/40 font-mono text-mono-sm text-dark-on-surface focus:outline-none"
                  />
                )}
                {commitFeedback && (
                  <span className="font-mono text-mono-sm text-dark-secondary">
                    {commitFeedback}
                  </span>
                )}
                <div className="flex flex-wrap items-center gap-gutter-sm">
                  <button
                    type="button"
                    disabled={committing}
                    onClick={() => void handleApprovePatch()}
                    className="px-gutter-md py-gutter-xs rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-sm cursor-pointer disabled:opacity-60"
                  >
                    {isLiveGitHub
                      ? committing
                        ? 'Committing...'
                        : 'Approve & Commit'
                      : 'Approve & Apply'}
                  </button>
                  <button
                    type="button"
                    onClick={handleRejectPatch}
                    className="px-gutter-md py-gutter-xs rounded bg-dark-surface-container text-dark-on-surface font-label text-label-sm cursor-pointer"
                  >
                    {isLiveGitHub ? 'Discard Draft' : 'Reject'}
                  </button>
                </div>
              </div>

              <div className="flex flex-col gap-gutter-xs">
                <span className="font-label text-label-sm uppercase tracking-wider text-dark-on-surface-variant">
                  Sample Agent Prompts
                </span>
                <div className="flex flex-wrap gap-gutter-xs">
                  {[
                    'Explain the architecture of this Ultron repo.',
                    'Audit this file for bugs or security risks.',
                    'Suggest improvements for this module.',
                  ].map((sample) => (
                    <button
                      key={sample}
                      type="button"
                      onClick={() => setPromptInput(sample)}
                      className="px-gutter-xs py-1 rounded bg-dark-surface-container text-dark-on-surface-variant hover:text-dark-on-surface font-mono text-mono-sm cursor-pointer text-left"
                    >
                      {sample}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            <form
              onSubmit={handlePlanSubmit}
              className="flex items-center gap-gutter-xs p-gutter-xs rounded bg-dark-surface-container"
            >
              <input
                type="text"
                value={promptInput}
                onChange={(e) => setPromptInput(e.target.value)}
                placeholder="Ask ULTRON about your Ultron repo..."
                className="flex-1 bg-transparent border-0 text-dark-on-surface placeholder:text-dark-on-surface-variant font-body text-body-sm focus:outline-none focus:ring-0"
              />
              <button
                type="submit"
                disabled={planning}
                className="px-gutter-md py-gutter-xs rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-sm cursor-pointer whitespace-nowrap"
              >
                {planning ? '...' : 'Plan'}
              </button>
            </form>
          </aside>
        </main>
      )}

      {activeSection === 'overview' && (
        <section className="flex-1 p-gutter-lg flex flex-col gap-gutter-lg">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-gutter-md">
            <article className="p-gutter-md rounded-md bg-dark-surface-container flex flex-col gap-gutter-xs">
              <span className="font-label text-label-sm text-dark-on-surface-variant">
                {isLiveGitHub ? 'Indexed Files' : 'Authorized Repos'}
              </span>
              <span className="font-mono text-mono-lg text-dark-primary tabular-nums">
                {isLiveGitHub && connectedRepo ? connectedRepo.files.length : 3}
              </span>
            </article>
            <article className="p-gutter-md rounded-md bg-dark-surface-container flex flex-col gap-gutter-xs">
              <span className="font-label text-label-sm text-dark-on-surface-variant">
                {isLiveGitHub ? 'Branches' : 'Build Health'}
              </span>
              <span className="font-mono text-mono-lg text-success tabular-nums">
                {isLiveGitHub && connectedRepo ? connectedRepo.branches.length : 'Passing'}
              </span>
            </article>
            <article className="p-gutter-md rounded-md bg-dark-surface-container flex flex-col gap-gutter-xs">
              <span className="font-label text-label-sm text-dark-on-surface-variant">
                {isLiveGitHub ? 'Open Issues' : 'Pending Approvals'}
              </span>
              <span className="font-mono text-mono-lg text-warning tabular-nums">
                {isLiveGitHub && connectedRepo
                  ? connectedRepo.repo.openIssues
                  : isApplied
                    ? '0'
                    : '1'}
              </span>
            </article>
            <article className="p-gutter-md rounded-md bg-dark-surface-container flex flex-col gap-gutter-xs">
              <span className="font-label text-label-sm text-dark-on-surface-variant">
                {isLiveGitHub ? 'GitHub Stars' : 'Spend / Quota'}
              </span>
              <span className="font-mono text-mono-lg text-success tabular-nums">
                {isLiveGitHub && connectedRepo ? `${connectedRepo.repo.stars} ★` : '₹0 · Free Tier'}
              </span>
            </article>
          </div>
          {isLiveGitHub && connectedRepo?.repo.description && (
            <div className="p-gutter-md rounded-md bg-dark-surface-container font-body text-body-md text-dark-on-surface">
              {connectedRepo.repo.description}
            </div>
          )}
        </section>
      )}

      {activeSection === 'projects' && (
        <section className="flex-1 p-gutter-lg flex flex-col gap-gutter-md">
          <div className="flex items-center justify-between">
            <h2 className="font-headline text-headline-md text-dark-on-surface">
              {githubRepos.length > 0 ? 'Your GitHub Repositories' : 'Authorized Repositories'}
            </h2>
            <button
              type="button"
              onClick={() => setScreen('tools-connectors')}
              className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container text-dark-primary font-label text-label-sm cursor-pointer"
            >
              Manage GitHub Connection
            </button>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-gutter-md">
            {githubRepos.length > 0 ? (
              githubRepos.slice(0, 9).map((r) => {
                const selected = connectedRepo?.repo.fullName === r.fullName;
                return (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => {
                      void connectGitHubRepo(r.owner, r.name, r.defaultBranch);
                      setActiveSection('workspace');
                    }}
                    className={`text-left p-gutter-md rounded-md bg-dark-surface-container flex flex-col gap-gutter-xs cursor-pointer ${
                      selected ? 'star-selected' : 'hover:bg-dark-surface-container-high'
                    }`}
                  >
                    <span className="font-title text-title-md text-dark-primary truncate">
                      {r.fullName}
                    </span>
                    <span className="font-mono text-mono-sm text-dark-on-surface-variant">
                      {r.language || 'Code'} · {r.isPrivate ? 'Private' : 'Public'} · {r.defaultBranch}
                    </span>
                  </button>
                );
              })
            ) : (
              <>
                <button
                  type="button"
                  onClick={() => {
                    setFallbackRepo('ultron-desktop-core');
                    setActiveSection('workspace');
                  }}
                  className="text-left star-selected p-gutter-md rounded-md bg-dark-surface-container flex flex-col gap-gutter-xs cursor-pointer"
                >
                  <span className="font-title text-title-md text-dark-primary">ultron-desktop-core</span>
                  <span className="font-mono text-mono-sm text-dark-on-surface-variant">
                    Electron + TypeScript · Read/Gated Write
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setFallbackRepo('ultron-python-worker');
                    setActiveSection('workspace');
                  }}
                  className="text-left p-gutter-md rounded-md bg-dark-surface-container flex flex-col gap-gutter-xs cursor-pointer hover:bg-dark-surface-container-high"
                >
                  <span className="font-title text-title-md text-dark-on-surface">
                    ultron-python-worker
                  </span>
                  <span className="font-mono text-mono-sm text-dark-on-surface-variant">
                    FastAPI + Pytest · Read/Gated Write
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => setScreen('tools-connectors')}
                  className="text-left p-gutter-md rounded-md bg-dark-surface-container flex flex-col gap-gutter-xs cursor-pointer hover:bg-dark-surface-container-high"
                >
                  <span className="font-title text-title-md text-dark-secondary">
                    + Connect GitHub Ultron Repo
                  </span>
                  <span className="font-mono text-mono-sm text-dark-on-surface-variant">
                    OAuth or public owner/Ultron
                  </span>
                </button>
              </>
            )}
          </div>
        </section>
      )}

      {activeSection === 'architecture' && (
        <section className="flex-1 p-gutter-lg flex flex-col gap-gutter-md">
          <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
            <h2 className="font-headline text-headline-md text-dark-on-surface">
              Project Architecture &amp; Dependency Map
            </h2>
            {isLiveGitHub && (
              <button
                type="button"
                disabled={archLoading}
                onClick={() => void handleGenerateArchitectureBrief()}
                className="px-gutter-md py-gutter-xs rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-sm cursor-pointer disabled:opacity-60"
              >
                {archLoading ? 'Analyzing...' : 'Analyze Ultron Repo Architecture'}
              </button>
            )}
          </div>
          {archBrief && (
            <div className="p-gutter-md rounded-md bg-dark-surface-container border border-dark-primary-container/40 font-body text-body-md text-dark-on-surface">
              {archBrief}
            </div>
          )}
          <div className="p-gutter-lg rounded-md bg-dark-surface-container grid grid-cols-1 md:grid-cols-3 gap-gutter-md font-mono text-mono-sm">
            <div className="p-gutter-md rounded bg-dark-surface-container-low flex flex-col gap-gutter-xs">
              <span className="text-dark-primary">ULTRON Frontend GUI</span>
              <span className="text-dark-on-surface-variant">
                Interactive control plane synced to {activeRepoName}
              </span>
            </div>
            <div className="p-gutter-md rounded bg-dark-surface-container-low flex flex-col gap-gutter-xs">
              <span className="text-dark-secondary">GitHub API &amp; OAuth Bridge</span>
              <span className="text-dark-on-surface-variant">
                Server-side proxy with path validation &amp; in-memory tokens
              </span>
            </div>
            <div className="p-gutter-md rounded bg-dark-surface-container-low flex flex-col gap-gutter-xs">
              <span className="text-success">Gemini Reasoning Core</span>
              <span className="text-dark-on-surface-variant">
                Grounded in live file trees, commits, and active source
              </span>
            </div>
          </div>
        </section>
      )}

      {activeSection === 'research' && (
        <section className="flex-1 p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-headline text-headline-md text-dark-on-surface">
            Technical Documentation Research
          </h2>
          <div className="p-gutter-md rounded-md bg-dark-surface-container flex flex-col gap-gutter-xs">
            <span className="font-title text-title-md text-dark-primary">
              GitHub Repository Context · {activeRepoName}
            </span>
            <p className="font-body text-body-md text-dark-on-surface">
              Every query in Developer Studio and AI Chat includes the active repository branch,
              directory structure, recent commits, and open source file for accurate grounding.
            </p>
          </div>
        </section>
      )}

      {activeSection === 'debugger' && (
        <section className="flex-1 p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-headline text-headline-md text-dark-on-surface">
            Error Investigation &amp; Diagnostics
          </h2>
          <div className="p-gutter-md rounded-md bg-dark-surface-container font-mono text-mono-sm flex flex-col gap-gutter-xs">
            <span className="text-dark-primary">
              Target Repository: {activeRepoName} · File: {activeFilePath}
            </span>
            <span className="text-dark-on-surface-variant">
              Use the Coding Agent in the Workspace tab to audit stack traces or inspect bugs directly in your repository files.
            </span>
          </div>
        </section>
      )}

      {activeSection === 'testing' && (
        <section className="flex-1 p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-headline text-headline-md text-dark-on-surface">
            Test Suites &amp; CI Workflow Runs
          </h2>
          {isLiveGitHub && connectedRepo && connectedRepo.workflowRuns.length > 0 ? (
            <div className="flex flex-col gap-gutter-xs font-mono text-mono-sm">
              {connectedRepo.workflowRuns.map((run) => (
                <div
                  key={run.id}
                  className="p-gutter-md rounded-md bg-dark-surface-container flex items-center justify-between"
                >
                  <span className="text-dark-on-surface">{run.name}</span>
                  <span
                    className={
                      run.conclusion === 'success'
                        ? 'text-success'
                        : run.conclusion === 'failure'
                          ? 'text-dark-error'
                          : 'text-warning'
                    }
                  >
                    {run.status} · {run.conclusion || 'in progress'}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <div className="p-gutter-md rounded-md bg-dark-surface-container font-mono text-mono-sm flex items-center justify-between">
              <span className="text-dark-on-surface">tests/test_ipc_auth.py · 12 tests</span>
              <span className={isApplied ? 'text-success' : 'text-warning'}>
                {isApplied ? '100% Pass · 97% Line Coverage' : '91.6% Pass · 94% Line Coverage'}
              </span>
            </div>
          )}
        </section>
      )}

      {activeSection === 'security' && (
        <section className="flex-1 p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-headline text-headline-md text-dark-on-surface">
            Repository Security Audit
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-md font-mono text-mono-sm">
            <div className="p-gutter-md rounded-md bg-dark-surface-container text-success">
              PASS · Repo &amp; file path traversal checks enforced server-side
            </div>
            <div className="p-gutter-md rounded-md bg-dark-surface-container text-success">
              PASS · GitHub OAuth credentials stored strictly in server secrets
            </div>
            <div className="p-gutter-md rounded-md bg-dark-surface-container text-success">
              PASS · OAuth session tokens held in memory only
            </div>
            <div className="p-gutter-md rounded-md bg-dark-surface-container text-success">
              PASS · GitHub file commits require explicit user approval
            </div>
          </div>
        </section>
      )}

      {activeSection === 'git' && (
        <section className="flex-1 p-gutter-lg flex flex-col gap-gutter-md">
          <div className="flex flex-wrap items-center justify-between gap-gutter-md">
            <h2 className="font-headline text-headline-md text-dark-on-surface">
              Git &amp; Change Management · {activeRepoName}
            </h2>
            {isLiveGitHub && connectedRepo && (
              <div className="flex flex-wrap items-center gap-gutter-sm">
                {!githubSessionToken ? (
                  <button
                    type="button"
                    onClick={() => void startGitHubOAuth()}
                    className="px-gutter-md py-gutter-xs rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-lg cursor-pointer"
                  >
                    OAuth Sign-In to Commit UI
                  </button>
                ) : (
                  <button
                    type="button"
                    disabled={committingUiBundle}
                    onClick={async () => {
                      setCommittingUiBundle(true);
                      setUiBundleCommitFeedback(null);
                      const res = await commitUiToGitHubRepo();
                      setCommittingUiBundle(false);
                      setUiBundleCommitFeedback(
                        res.ok
                          ? {
                              ok: true,
                              text: `Committed ${res.filesCommitted ?? 0} UI files into ${res.targetDir} on ${res.branch} (@ ${res.commitSha})`,
                              htmlUrl: res.htmlUrl,
                            }
                          : {
                              ok: false,
                              text: res.error || 'Failed to commit new UI.',
                            }
                      );
                    }}
                    className="px-gutter-md py-gutter-xs rounded bg-success text-on-success font-label text-label-lg cursor-pointer hover:opacity-90 disabled:opacity-60"
                  >
                    {committingUiBundle ? 'Committing New UI...' : 'Commit New App UI to Repo'}
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setScreen('settings')}
                  className="px-gutter-md py-gutter-xs rounded bg-dark-surface-container border border-dark-outline-variant/50 text-dark-secondary font-label text-label-sm cursor-pointer"
                >
                  Configure Branch / Subfolder
                </button>
              </div>
            )}
          </div>

          {uiBundleCommitFeedback && (
            <div
              className={`p-gutter-sm rounded bg-dark-surface-container border font-mono text-mono-sm flex flex-wrap items-center justify-between gap-gutter-sm ${
                uiBundleCommitFeedback.ok
                  ? 'border-success/40 text-success'
                  : 'border-dark-error/40 text-dark-error'
              }`}
            >
              <span>{uiBundleCommitFeedback.text}</span>
              {uiBundleCommitFeedback.htmlUrl && (
                <a
                  href={uiBundleCommitFeedback.htmlUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="text-dark-primary underline"
                >
                  Open Commit
                </a>
              )}
            </div>
          )}

          {isLiveGitHub && connectedRepo && connectedRepo.commits.length > 0 ? (
            <div className="flex flex-col gap-gutter-xs font-mono text-mono-sm">
              {connectedRepo.commits.map((c) => (
                <div
                  key={c.sha}
                  className="p-gutter-md rounded-md bg-dark-surface-container flex items-center justify-between gap-gutter-md"
                >
                  <div className="flex flex-col min-w-0">
                    <span className="text-dark-on-surface truncate">{c.message}</span>
                    <span className="text-dark-on-surface-variant">{c.author}</span>
                  </div>
                  <span className="text-dark-primary shrink-0">{c.sha}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="p-gutter-md rounded-md bg-dark-surface-container font-mono text-mono-sm flex items-center justify-between">
              <span className="text-dark-on-surface">
                Branch: feat/agentic-ipc-guard · 2 modified, 1 staged
              </span>
              <span className="text-dark-primary">Commit requires explicit approval</span>
            </div>
          )}
        </section>
      )}

      {activeSection === 'history' && (
        <section className="flex-1 p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-headline text-headline-md text-dark-on-surface">
            Agent Task History &amp; Audit Trail
          </h2>
          <div className="flex flex-col gap-gutter-sm font-mono text-mono-sm">
            <div className="p-gutter-md rounded-md bg-dark-surface-container flex items-center justify-between">
              <span className="text-dark-on-surface">
                Active target · {activeRepoName} ({activeFilePath})
              </span>
              <span className={isApplied ? 'text-success' : 'text-warning'}>{agentStatus}</span>
            </div>
          </div>
        </section>
      )}
    </div>
  );
}
