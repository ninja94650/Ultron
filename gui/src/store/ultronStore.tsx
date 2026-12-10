import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import type {
  AuditEvent,
  BotState,
  ChatMessage,
  ChatThread,
  ConnectedGitHubRepo,
  ConnectorItem,
  GitHubCommit,
  GitHubOAuthStatus,
  GitHubRepoSummary,
  GitHubTreeFile,
  GitHubUserInfo,
  GitHubWorkflow,
  GitHubWorkflowRun,
  IndexedDocument,
  MemoryNode,
  MissingRepoCapability,
  RepoSyncAnalysis,
  ScreenId,
  SecurityRequest,
  UltronSettings,
  UltronState,
  WorkflowNode,
} from '../types/ultron';

const STORAGE_KEY = 'ultron_os_state_v1';

const INITIAL_THREADS: ChatThread[] = [
  {
    id: 'thread-ipc',
    title: 'Electron IPC Bridge Refactor',
    subtitle: 'Active · 14 msgs',
    updatedAt: 'Active',
    messages: [
      {
        id: 'm1',
        role: 'user',
        content:
          'Inspect the attached Electron preload contract and verify that all tool calls require explicit user approval.',
        timestamp: '10:41 AM',
        attachment: { name: 'preload_ipc.ts · 4.2 KB', size: '4.2 KB' },
      },
      {
        id: 'm2',
        role: 'assistant',
        content:
          'I reviewed the preload bridge. All sensitive actions route through ipcRenderer.invoke with explicit approval tokens.',
        timestamp: '10:41 AM',
        toolStatus: 'Tool: FileAnalyzer · Completed',
        codeBlock: `export interface UltronBridge {\n  requestApproval: (actionId: string) => Promise<boolean>;\n  invokeTool: (toolId: string, token: string) => Promise<ToolResult>;\n}`,
        tokensPerSec: '42 tok/s',
      },
    ],
  },
  {
    id: 'thread-q4',
    title: 'Q4 Architecture Brief',
    subtitle: '1h ago · 8 msgs',
    updatedAt: '1h ago',
    messages: [
      {
        id: 'm3',
        role: 'user',
        content: 'Summarize the key boundary rules from Architecture_v4.pdf.',
        timestamp: '9:35 AM',
      },
      {
        id: 'm4',
        role: 'assistant',
        content:
          'Architecture_v4.pdf establishes strict process isolation: renderer UI communicates solely via typed contextBridge channels, Python FastAPI workers run locally without outbound network access, and mutating actions pause at an ApprovalToken gate.',
        timestamp: '9:35 AM',
        toolStatus: 'Tool: KnowledgeIndex · Completed',
        tokensPerSec: '44 tok/s',
      },
    ],
  },
  {
    id: 'thread-vector',
    title: 'Local Vector Index Tuning',
    subtitle: 'Yesterday · 22 msgs',
    updatedAt: 'Yesterday',
    messages: [
      {
        id: 'm5',
        role: 'user',
        content: 'What chunk overlap works best for TypeScript AST indexing in the local vault?',
        timestamp: 'Yesterday',
      },
      {
        id: 'm6',
        role: 'assistant',
        content:
          'Using symbol-aware 420-token chunks with a 64-token overlap preserves import headers and function signatures while keeping recall latency under 18 ms across 1,284 memory nodes.',
        timestamp: 'Yesterday',
        tokensPerSec: '39 tok/s',
      },
    ],
  },
];

const INITIAL_MEMORIES: MemoryNode[] = [
  {
    id: '#mem-104',
    category: 'PREFERENCE',
    source: 'User',
    content: 'Always prefer TypeScript strict mode and Electron contextIsolation enabled.',
  },
  {
    id: '#mem-098',
    category: 'PROJECT',
    source: 'README.md',
    content: 'ULTRON Python engine communicates over local IPC bridge.',
  },
];

const INITIAL_DOCUMENTS: IndexedDocument[] = [
  {
    id: 'doc-arch',
    name: 'Architecture_v4.pdf',
    size: '2.4 MB',
    status: 'Ready',
    progress: 100,
    summary:
      'Defines the Electron preload IPC contract, Python FastAPI worker lifecycle, and zero-trust tool approval boundaries.',
    entities: ['Electron contextBridge', 'FastAPI Worker', 'ApprovalToken', 'SQLite AES-256-GCM'],
  },
  {
    id: 'doc-audit',
    name: 'Q4_Security_Audit.docx',
    size: '840 KB',
    status: 'Extracting',
    progress: 68,
    summary:
      'Covers local filesystem sandboxing, zero outbound telemetry compliance, and hardware microphone push-to-talk gating.',
    entities: ['Zero-Trust Sandbox', 'Push-to-Talk Gate', 'CVE-2026 Lockfile Scan'],
  },
];

const INITIAL_CONNECTORS: ConnectorItem[] = [
  {
    id: 'conn-fs',
    name: 'Local Filesystem',
    status: 'Connected',
    description: 'Read-only workspace indexing with explicit write approval.',
    permission: 'Perm: Scoped Read',
    lastUsed: '2m ago',
    health: '100% (14ms)',
    enabled: true,
    requireApprovalOnWrite: true,
  },
  {
    id: 'conn-gh',
    name: 'GitHub Local Bridge',
    status: 'Disconnected',
    description: 'Connect your GitHub Ultron repo via OAuth or public owner/Ultron slug.',
    permission: 'Perm: Not Connected',
    lastUsed: 'Standby',
    health: 'Ready',
    enabled: true,
    requireApprovalOnWrite: true,
  },
  {
    id: 'conn-imap',
    name: 'Outlook / IMAP',
    status: 'Disconnected',
    description: 'Local email summarization and draft preparation.',
    permission: 'Perm: None',
    lastUsed: 'Never',
    health: 'Standby',
    enabled: false,
    requireApprovalOnWrite: true,
  },
  {
    id: 'conn-ocr',
    name: 'Screen Vision OCR',
    status: 'Connected',
    description: 'On-demand display capture and region text extraction.',
    permission: 'Perm: Explicit Trigger',
    lastUsed: '18m ago',
    health: '100% (19ms)',
    enabled: true,
    requireApprovalOnWrite: true,
  },
];

const INITIAL_WORKFLOW_NODES: WorkflowNode[] = [
  {
    id: 'wf-1',
    kind: 'TRIGGER',
    title: 'Daily 09:00',
    detail: 'Trigger: Schedule 09:00',
    timeoutMs: '15000',
  },
  {
    id: 'wf-2',
    kind: 'ACTION',
    title: 'Scan Lockfile',
    detail: 'Action: Scan package.json',
    timeoutMs: '30000',
  },
  {
    id: 'wf-3',
    kind: 'CONDITION',
    title: 'CVE Check',
    detail: 'Condition: Vulnerabilities > 0',
    timeoutMs: '10000',
  },
  {
    id: 'wf-4',
    kind: 'CHECKPOINT',
    title: 'Write Report',
    detail: 'Action: Write Audit Report',
    timeoutMs: '20000',
  },
];

const INITIAL_AUDIT_EVENTS: AuditEvent[] = [
  {
    id: 'aud-9042',
    title: 'Tool · FileAnalyzer.summarize(Architecture_v4.pdf)',
    meta: 'Audit ID #aud-9042 · Approved by User',
    time: '10:41 AM',
    tone: 'success',
  },
  {
    id: 'aud-9041',
    title: 'Screen Vision · Explicit Capture (Display 1)',
    meta: 'Audit ID #aud-9041 · Local RAM Only',
    time: '10:24 AM',
    tone: 'primary',
  },
  {
    id: 'aud-9039',
    title: 'Workflow · Repo Dependency Audit',
    meta: 'Audit ID #aud-9039 · Awaiting Approval',
    time: '09:00 AM',
    tone: 'warning',
  },
];

const INITIAL_STATE: UltronState = {
  threads: INITIAL_THREADS,
  activeThreadId: 'thread-ipc',
  memories: INITIAL_MEMORIES,
  sessionContext: [
    { id: 'sess-1', label: 'EPHEMERAL · EXPIRES ON EXIT', content: 'Current active file: preload_ipc.ts (4.2 KB).' },
    { id: 'sess-2', label: 'EPHEMERAL · EXPIRES ON EXIT', content: 'Pending workflow approval for Repo Dependency Audit.' },
  ],
  documents: INITIAL_DOCUMENTS,
  activeDocumentId: 'doc-arch',
  connectors: INITIAL_CONNECTORS,
  activeConnectorId: 'conn-gh',
  workflowStatus: 'Awaiting Approval',
  workflowBannerVisible: true,
  workflowNodes: INITIAL_WORKFLOW_NODES,
  activeWorkflowNodeId: 'wf-1',
  auditEvents: INITIAL_AUDIT_EVENTS,
  securityRequests: [
    {
      id: 'sec-1',
      action: 'Write /docs/audit.md',
      requester: 'Requested by Workflow: Repo Dependency Audit',
      status: 'pending',
    },
  ],
  settings: {
    provider: 'Ollama (Local GPU)',
    defaultModel: 'llama3.3:70b-instruct-q4_K_M',
    localFirstPrivacy: true,
    wakeShortcut: 'Ctrl + Shift + U',
    voiceTtsEnabled: true,
  },
  screenCapture: {
    label: 'Display 1 · 1920x1080',
    region: 'Selected Region · Terminal Error',
    analysis:
      'Detected TypeScript compiler error TS2345 in Electron preload handler. Suggested fix: narrow IPC channel union type.',
  },
};

function loadInitialState(): UltronState {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return INITIAL_STATE;
    const parsed = JSON.parse(raw) as Partial<UltronState>;
    return { ...INITIAL_STATE, ...parsed };
  } catch {
    return INITIAL_STATE;
  }
}

function pickDefaultFile(files: GitHubTreeFile[]): string | null {
  if (files.length === 0) return null;
  const preferred = [
    'README.md',
    'readme.md',
    'package.json',
    'main.py',
    'app.py',
    'src/App.tsx',
    'src/main.tsx',
    'index.ts',
    'index.js',
  ];
  for (const candidate of preferred) {
    const found = files.find((f) => f.path.toLowerCase() === candidate.toLowerCase());
    if (found) return found.path;
  }
  const readable = files.find((f) =>
    /\.(md|py|ts|tsx|js|jsx|json|toml|yaml|yml|rs|go|txt)$/i.test(f.path)
  );
  return readable ? readable.path : files[0].path;
}

interface UltronContextValue {
  screen: ScreenId;
  setScreen: (screen: ScreenId) => void;
  botState: BotState;
  setBotState: (state: BotState) => void;
  sidebarCollapsed: boolean;
  setSidebarCollapsed: (v: boolean) => void;
  state: UltronState;
  addAuditEvent: (title: string, meta: string, tone?: AuditEvent['tone']) => void;
  setActiveThread: (id: string) => void;
  createThread: (title?: string) => string;
  appendMessage: (threadId: string, msg: ChatMessage) => void;
  addMemory: (category: MemoryNode['category'], source: string, content: string) => void;
  clearSessionContext: () => void;
  setActiveDocument: (id: string) => void;
  addDocument: (doc: IndexedDocument) => void;
  setActiveConnector: (id: string) => void;
  updateConnectorPolicy: (id: string, enabled: boolean, requireApprovalOnWrite: boolean) => void;
  setWorkflowStatus: (status: UltronState['workflowStatus'], hideBanner?: boolean) => void;
  setActiveWorkflowNode: (id: string) => void;
  updateWorkflowNode: (id: string, title: string, timeoutMs: string) => void;
  resolveSecurityRequest: (id: string, decision: 'approved' | 'denied') => void;
  emergencyRevokeAll: () => void;
  updateSettings: (next: Partial<UltronSettings>) => void;
  updateScreenCapture: (next: Partial<UltronState['screenCapture']>) => void;
  // GitHub integration state (token kept strictly in React memory)
  githubSessionToken: string | null;
  githubUser: GitHubUserInfo | null;
  githubRepos: GitHubRepoSummary[];
  connectedRepo: ConnectedGitHubRepo | null;
  githubLoading: boolean;
  githubError: string | null;
  oauthStatus: GitHubOAuthStatus | null;
  clearGitHubError: () => void;
  startGitHubOAuth: () => Promise<void>;
  disconnectGitHub: () => Promise<void>;
  connectGitHubRepo: (
    owner: string,
    repo: string,
    branch?: string,
    tokenOverride?: string | null
  ) => Promise<boolean>;
  loadGitHubFile: (filePath: string) => Promise<void>;
  commitGitHubFile: (
    filePath: string,
    content: string,
    message: string
  ) => Promise<{ ok: boolean; commitSha?: string; error?: string }>;
  commitUiToGitHubRepo: (options?: {
    targetDir?: string;
    branch?: string;
    message?: string;
  }) => Promise<{
    ok: boolean;
    commitSha?: string;
    branch?: string;
    targetDir?: string;
    filesCommitted?: number;
    htmlUrl?: string;
    error?: string;
  }>;
  getRepoContextSummary: () => string;
  // System Update & Laptop Repo Sync
  repoSyncAnalysis: RepoSyncAnalysis | null;
  repoSyncLoading: boolean;
  repoSyncError: string | null;
  analyzeConnectedRepoForSync: () => Promise<RepoSyncAnalysis | null>;
  applyMissingCapabilities: (caps: MissingRepoCapability[]) => void;
  downloadSystemUpdateBundle: (
    customTargetDir?: string
  ) => Promise<{ ok: boolean; error?: string }>;
}

const UltronContext = createContext<UltronContextValue | null>(null);

export function UltronProvider({ children }: { children: React.ReactNode }) {
  const [screen, setScreen] = useState<ScreenId>('boot');
  const [botState, setBotState] = useState<BotState>('booting');
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [state, setState] = useState<UltronState>(loadInitialState);

  // GitHub in-memory state only (never persist githubSessionToken to localStorage)
  const [githubSessionToken, setGithubSessionToken] = useState<string | null>(null);
  const [githubUser, setGithubUser] = useState<GitHubUserInfo | null>(null);
  const [githubRepos, setGithubRepos] = useState<GitHubRepoSummary[]>([]);
  const [connectedRepo, setConnectedRepo] = useState<ConnectedGitHubRepo | null>(null);
  const [githubLoading, setGithubLoading] = useState(false);
  const [githubError, setGithubError] = useState<string | null>(null);
  const [oauthStatus, setOauthStatus] = useState<GitHubOAuthStatus | null>(null);
  const [repoSyncAnalysis, setRepoSyncAnalysis] = useState<RepoSyncAnalysis | null>(null);
  const [repoSyncLoading, setRepoSyncLoading] = useState(false);
  const [repoSyncError, setRepoSyncError] = useState<string | null>(null);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch {
      // Ignore storage quota errors
    }
  }, [state]);

  const nowStr = () =>
    new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

  const addAuditEvent = useCallback(
    (title: string, meta: string, tone: AuditEvent['tone'] = 'primary') => {
      const id = `aud-${Math.floor(9050 + Math.random() * 900)}`;
      setState((prev) => ({
        ...prev,
        auditEvents: [
          { id, title, meta: `Audit ID #${id} · ${meta}`, time: nowStr(), tone },
          ...prev.auditEvents,
        ],
      }));
    },
    []
  );

  // Probe server OAuth config status (returns non-sensitive configured flag + callback URL)
  useEffect(() => {
    fetch('/api/auth/github/url')
      .then((r) => r.json())
      .then((data: { configured?: boolean; callbackUrl?: string }) => {
        if (typeof data.configured === 'boolean' && data.callbackUrl) {
          setOauthStatus({ configured: data.configured, callbackUrl: data.callbackUrl });
        }
      })
      .catch(() => {
        // Ignore network errors on mount
      });
  }, []);

  const syncGitHubConnectorCard = useCallback(
    (connected: boolean, summary: string, permission: string) => {
      setState((prev) => ({
        ...prev,
        connectors: prev.connectors.map((c) =>
          c.id === 'conn-gh'
            ? {
                ...c,
                status: connected ? 'Connected' : 'Disconnected',
                description: summary,
                permission,
                lastUsed: connected ? 'Just now' : 'Standby',
                health: connected ? '100% (Live API)' : 'Ready',
              }
            : c
        ),
      }));
    },
    []
  );

  const fetchRepoFile = useCallback(
    async (
      owner: string,
      repo: string,
      filePath: string,
      branch: string,
      token: string | null
    ): Promise<{ content: string; sha: string | null }> => {
      const headers: Record<string, string> = {};
      if (token) headers.Authorization = `Bearer ${token}`;

      const params = new URLSearchParams({ path: filePath, ref: branch });
      const res = await fetch(
        `/api/github/file/${encodeURIComponent(owner)}/${encodeURIComponent(repo)}?${params.toString()}`,
        { headers }
      );
      if (!res.ok) {
        const err = (await res.json().catch(() => ({}))) as { error?: string };
        throw new Error(err.error || `Unable to read ${filePath}`);
      }
      const data = (await res.json()) as { content?: string; sha?: string };
      return { content: data.content ?? '', sha: data.sha ?? null };
    },
    []
  );

  const connectGitHubRepo = useCallback(
    async (
      owner: string,
      repo: string,
      branch?: string,
      tokenOverride?: string | null
    ): Promise<boolean> => {
      const cleanOwner = owner.trim();
      const cleanRepo = repo.trim();
      if (!cleanOwner || !cleanRepo) {
        setGithubError('Please enter both GitHub owner and repository name.');
        return false;
      }

      const token = tokenOverride !== undefined ? tokenOverride : githubSessionToken;
      setGithubLoading(true);
      setGithubError(null);

      try {
        const headers: Record<string, string> = {};
        if (token) headers.Authorization = `Bearer ${token}`;

        const branchQuery = branch ? `?branch=${encodeURIComponent(branch)}` : '';
        const res = await fetch(
          `/api/github/repo/${encodeURIComponent(cleanOwner)}/${encodeURIComponent(cleanRepo)}${branchQuery}`,
          { headers }
        );
        const data = (await res.json()) as {
          error?: string;
          repo?: GitHubRepoSummary & { activeBranch: string };
          branches?: string[];
          commits?: GitHubCommit[];
          files?: GitHubTreeFile[];
          truncatedTree?: boolean;
          workflows?: GitHubWorkflow[];
          workflowRuns?: GitHubWorkflowRun[];
          authenticated?: boolean;
        };

        if (!res.ok || !data.repo) {
          setGithubError(data.error || `Unable to load ${cleanOwner}/${cleanRepo}.`);
          setGithubLoading(false);
          return false;
        }

        const files = data.files || [];
        const defaultFile = pickDefaultFile(files);
        let initialContent = '';
        let initialSha: string | null = null;

        if (defaultFile) {
          try {
            const fileData = await fetchRepoFile(
              data.repo.owner,
              data.repo.name,
              defaultFile,
              data.repo.activeBranch,
              token
            );
            initialContent = fileData.content;
            initialSha = fileData.sha;
          } catch {
            initialContent = `// Unable to decode ${defaultFile}`;
          }
        }

        const nextConnected: ConnectedGitHubRepo = {
          repo: data.repo,
          branches: data.branches || [data.repo.activeBranch],
          commits: data.commits || [],
          files,
          truncatedTree: Boolean(data.truncatedTree),
          workflows: data.workflows || [],
          workflowRuns: data.workflowRuns || [],
          authenticated: Boolean(data.authenticated),
          activeFilePath: defaultFile,
          activeFileContent: initialContent,
          activeFileSha: initialSha,
          fileLoading: false,
          lastSyncedAt: nowStr(),
        };

        setConnectedRepo(nextConnected);
        syncGitHubConnectorCard(
          true,
          `Connected to ${data.repo.fullName} (${data.repo.activeBranch}) · ${files.length} indexed files.`,
          data.authenticated ? 'Perm: Repo Write (Gated)' : 'Perm: Public Repo Read'
        );
        addAuditEvent(
          `GitHub · Connected ${data.repo.fullName}`,
          `Branch ${data.repo.activeBranch} · ${files.length} files`,
          'success'
        );
        setGithubLoading(false);
        return true;
      } catch {
        setGithubError(`Network error while connecting ${cleanOwner}/${cleanRepo}.`);
        setGithubLoading(false);
        return false;
      }
    },
    [addAuditEvent, fetchRepoFile, githubSessionToken, syncGitHubConnectorCard]
  );

  // Listen for OAuth popup completion via postMessage
  useEffect(() => {
    const handleMessage = async (event: MessageEvent) => {
      const origin = event.origin || '';
      if (!origin.endsWith('.run.app') && !origin.includes('localhost')) {
        return;
      }
      const data = event.data as {
        type?: string;
        sessionToken?: string;
        user?: GitHubUserInfo;
      } | null;

      if (data?.type !== 'GITHUB_OAUTH_SUCCESS' || !data.sessionToken) return;

      const token = data.sessionToken;
      setGithubSessionToken(token);
      if (data.user) setGithubUser(data.user);
      setGithubError(null);
      setGithubLoading(true);

      try {
        const res = await fetch('/api/github/me', {
          headers: { Authorization: `Bearer ${token}` },
        });
        const me = (await res.json()) as {
          user?: GitHubUserInfo;
          repos?: GitHubRepoSummary[];
          error?: string;
        };
        if (!res.ok) {
          setGithubError(me.error || 'Failed to load GitHub repositories.');
          setGithubLoading(false);
          return;
        }
        if (me.user) setGithubUser(me.user);
        const repos = me.repos || [];
        setGithubRepos(repos);

        // Prefer exact "ultron" repository match, then substring "ultron", then first repo
        const exactUltron = repos.find((r) => r.name.toLowerCase() === 'ultron');
        const partialUltron = repos.find((r) => r.name.toLowerCase().includes('ultron'));
        const target = exactUltron || partialUltron || repos[0];

        if (target) {
          await connectGitHubRepo(target.owner, target.name, target.defaultBranch, token);
        } else {
          setGithubLoading(false);
        }
      } catch {
        setGithubError('Unable to fetch GitHub account repositories.');
        setGithubLoading(false);
      }
    };

    window.addEventListener('message', handleMessage);
    return () => window.removeEventListener('message', handleMessage);
  }, [connectGitHubRepo]);

  const startGitHubOAuth = useCallback(async () => {
    setGithubError(null);
    try {
      const res = await fetch('/api/auth/github/url');
      const data = (await res.json()) as {
        configured: boolean;
        callbackUrl: string;
        url: string | null;
      };
      setOauthStatus({ configured: data.configured, callbackUrl: data.callbackUrl });

      if (!data.configured || !data.url) {
        setGithubError(
          `GitHub OAuth is waiting for GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET secrets. You can still connect any public GitHub Ultron repository immediately below.`
        );
        return;
      }

      const popup = window.open(
        data.url,
        'ultron_github_oauth',
        'width=620,height=740,menubar=no,toolbar=no,status=no'
      );
      if (!popup) {
        setGithubError('Popup blocked by browser. Please allow popups for this site and try again.');
      }
    } catch {
      setGithubError('Failed to initialize GitHub OAuth flow.');
    }
  }, []);

  const disconnectGitHub = useCallback(async () => {
    const token = githubSessionToken;
    setGithubSessionToken(null);
    setGithubUser(null);
    setGithubRepos([]);
    setConnectedRepo(null);
    setGithubError(null);
    syncGitHubConnectorCard(
      false,
      'Connect your GitHub Ultron repo via OAuth or public owner/Ultron slug.',
      'Perm: Not Connected'
    );
    if (token) {
      await fetch('/api/auth/github/logout', {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
      }).catch(() => {});
    }
    addAuditEvent('GitHub · Disconnected Repository Bridge', 'Session cleared from memory', 'primary');
  }, [addAuditEvent, githubSessionToken, syncGitHubConnectorCard]);

  const loadGitHubFile = useCallback(
    async (filePath: string) => {
      if (!connectedRepo) return;
      setConnectedRepo((prev) => (prev ? { ...prev, activeFilePath: filePath, fileLoading: true } : null));
      setGithubError(null);
      try {
        const data = await fetchRepoFile(
          connectedRepo.repo.owner,
          connectedRepo.repo.name,
          filePath,
          connectedRepo.repo.activeBranch,
          githubSessionToken
        );
        setConnectedRepo((prev) =>
          prev
            ? {
                ...prev,
                activeFilePath: filePath,
                activeFileContent: data.content,
                activeFileSha: data.sha,
                fileLoading: false,
              }
            : null
        );
      } catch (err) {
        setGithubError(err instanceof Error ? err.message : `Failed to load ${filePath}`);
        setConnectedRepo((prev) => (prev ? { ...prev, fileLoading: false } : null));
      }
    },
    [connectedRepo, fetchRepoFile, githubSessionToken]
  );

  const commitGitHubFile = useCallback(
    async (
      filePath: string,
      content: string,
      message: string
    ): Promise<{ ok: boolean; commitSha?: string; error?: string }> => {
      if (!connectedRepo) {
        return { ok: false, error: 'No GitHub repository is currently connected.' };
      }
      if (!githubSessionToken) {
        return {
          ok: false,
          error: 'GitHub OAuth sign-in is required to push commits to GitHub.',
        };
      }

      try {
        const res = await fetch('/api/github/commit-file', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${githubSessionToken}`,
          },
          body: JSON.stringify({
            owner: connectedRepo.repo.owner,
            repo: connectedRepo.repo.name,
            branch: connectedRepo.repo.activeBranch,
            path: filePath,
            content,
            message,
            sha: connectedRepo.activeFilePath === filePath ? connectedRepo.activeFileSha : undefined,
          }),
        });
        const data = (await res.json()) as {
          commitSha?: string;
          newFileSha?: string;
          error?: string;
        };
        if (!res.ok) {
          return { ok: false, error: data.error || 'GitHub commit failed.' };
        }

        const commitSha = data.commitSha || 'updated';
        setConnectedRepo((prev) =>
          prev
            ? {
                ...prev,
                activeFileContent: prev.activeFilePath === filePath ? content : prev.activeFileContent,
                activeFileSha:
                  prev.activeFilePath === filePath && data.newFileSha
                    ? data.newFileSha
                    : prev.activeFileSha,
                commits: [
                  {
                    sha: commitSha,
                    message,
                    author: githubUser?.login || 'ULTRON Agent',
                    date: new Date().toISOString(),
                  },
                  ...prev.commits,
                ],
                lastSyncedAt: nowStr(),
              }
            : null
        );
        addAuditEvent(
          `GitHub · Committed ${filePath}`,
          `${connectedRepo.repo.fullName} @ ${commitSha}`,
          'success'
        );
        return { ok: true, commitSha };
      } catch {
        return { ok: false, error: 'Network error while committing to GitHub.' };
      }
    },
    [addAuditEvent, connectedRepo, githubSessionToken, githubUser]
  );

  const commitUiToGitHubRepo = useCallback(
    async (options?: { targetDir?: string; branch?: string; message?: string }) => {
      if (!connectedRepo) {
        return { ok: false, error: 'Connect your GitHub repository first.' };
      }
      if (!githubSessionToken) {
        return {
          ok: false,
          error: 'GitHub OAuth sign-in is required to commit the new UI to your repository.',
        };
      }

      const targetBranch = options?.branch?.trim() || connectedRepo.repo.activeBranch;
      const targetDir = options?.targetDir?.trim() || 'ultron-ui';
      const commitMessage = options?.message?.trim() || 'feat(ui): commit new ULTRON app UI';

      try {
        const res = await fetch('/api/github/commit-ui-bundle', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${githubSessionToken}`,
          },
          body: JSON.stringify({
            owner: connectedRepo.repo.owner,
            repo: connectedRepo.repo.name,
            branch: targetBranch,
            baseBranch: connectedRepo.repo.activeBranch,
            targetDir,
            message: commitMessage,
            manifest: {
              detectedStack: repoSyncAnalysis?.detectedStack,
              missingCapabilities: repoSyncAnalysis?.missingCapabilities || [],
              appliedCapabilities: (state.appliedCapabilities || []).map((c) => c.name),
            },
            bridgeAdapterFilename: repoSyncAnalysis?.bridgeAdapterFilename,
            bridgeAdapterCode: repoSyncAnalysis?.bridgeAdapterCode,
          }),
        });

        const data = (await res.json()) as {
          ok?: boolean;
          commitSha?: string;
          branch?: string;
          targetDir?: string;
          filesCommitted?: number;
          htmlUrl?: string;
          error?: string;
        };

        if (!res.ok || !data.commitSha) {
          return { ok: false, error: data.error || 'Failed to commit UI bundle to GitHub.' };
        }

        addAuditEvent(
          `GitHub · Committed New App UI (${data.filesCommitted || 0} files)`,
          `${connectedRepo.repo.fullName} (${data.branch || targetBranch}) @ ${data.commitSha}`,
          'success'
        );

        await connectGitHubRepo(
          connectedRepo.repo.owner,
          connectedRepo.repo.name,
          data.branch || targetBranch,
          githubSessionToken
        );

        return {
          ok: true,
          commitSha: data.commitSha,
          branch: data.branch || targetBranch,
          targetDir: data.targetDir || targetDir,
          filesCommitted: data.filesCommitted,
          htmlUrl: data.htmlUrl,
        };
      } catch {
        return { ok: false, error: 'Network error while committing new UI to GitHub.' };
      }
    },
    [
      addAuditEvent,
      connectGitHubRepo,
      connectedRepo,
      githubSessionToken,
      repoSyncAnalysis,
      state.appliedCapabilities,
    ]
  );

  const getRepoContextSummary = useCallback(() => {
    if (!connectedRepo) return '';
    const r = connectedRepo.repo;
    const sampleFiles = connectedRepo.files.slice(0, 40).map((f) => f.path).join(', ');
    const recentCommits = connectedRepo.commits
      .slice(0, 5)
      .map((c) => `${c.sha}: ${c.message} (${c.author})`)
      .join(' | ');
    const activeSnippet = connectedRepo.activeFilePath
      ? `\nCurrently open file (${connectedRepo.activeFilePath}):\n${connectedRepo.activeFileContent.slice(0, 2800)}`
      : '';
    return [
      `Repository: ${r.fullName} (branch: ${r.activeBranch}, language: ${r.language || 'Mixed'}, stars: ${r.stars}, openIssues: ${r.openIssues})`,
      r.description ? `Description: ${r.description}` : '',
      sampleFiles ? `Files (${connectedRepo.files.length} total): ${sampleFiles}` : '',
      recentCommits ? `Recent commits: ${recentCommits}` : '',
      activeSnippet,
    ]
      .filter(Boolean)
      .join('\n');
  }, [connectedRepo]);

  const analyzeConnectedRepoForSync = useCallback(async (): Promise<RepoSyncAnalysis | null> => {
    if (!connectedRepo) {
      setRepoSyncError('Connect your GitHub Ultron repository first to analyze missing features.');
      return null;
    }
    setRepoSyncLoading(true);
    setRepoSyncError(null);

    try {
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (githubSessionToken) {
        headers.Authorization = `Bearer ${githubSessionToken}`;
      }
      const res = await fetch('/api/ai/analyze-repo-sync', {
        method: 'POST',
        headers,
        body: JSON.stringify({
          owner: connectedRepo.repo.owner,
          repo: connectedRepo.repo.name,
          branch: connectedRepo.repo.activeBranch,
        }),
      });
      const data = (await res.json()) as RepoSyncAnalysis & { error?: string };
      if (!res.ok) {
        setRepoSyncError(data.error || 'Failed to analyze repository.');
        setRepoSyncLoading(false);
        return null;
      }

      setRepoSyncAnalysis(data);
      addAuditEvent(
        `System Update · Analyzed ${connectedRepo.repo.fullName}`,
        `${data.missingCapabilities?.length || 0} missing frontend capabilities detected`,
        'success'
      );
      setRepoSyncLoading(false);
      return data;
    } catch {
      setRepoSyncError('Network error while running repository gap analysis.');
      setRepoSyncLoading(false);
      return null;
    }
  }, [addAuditEvent, connectedRepo, githubSessionToken]);

  const applyMissingCapabilities = useCallback(
    (caps: MissingRepoCapability[]) => {
      if (caps.length === 0) return;
      setState((prev) => {
        const existingCapIds = new Set((prev.appliedCapabilities || []).map((c) => c.id));
        const mergedCaps = [...(prev.appliedCapabilities || [])];
        for (const c of caps) {
          if (!existingCapIds.has(c.id)) {
            mergedCaps.push(c);
          }
        }

        const existingConnIds = new Set(prev.connectors.map((c) => c.id));
        const extraConnectors: ConnectorItem[] = [];
        for (const cap of caps) {
          const cid = `conn-repo-${cap.id}`;
          if (!existingConnIds.has(cid)) {
            extraConnectors.push({
              id: cid,
              name: cap.name,
              status: 'Connected',
              description: `${cap.description} (${cap.sourceFiles.join(', ') || 'Ultron repo'})`,
              permission: cap.permission || 'Perm: Repo Capability',
              lastUsed: 'Repo Sync',
              health: `Synced (${cap.endpointPath || 'Local Bridge'})`,
              enabled: true,
              requireApprovalOnWrite: true,
            });
          }
        }

        return {
          ...prev,
          appliedCapabilities: mergedCaps,
          connectors: [...prev.connectors, ...extraConnectors],
        };
      });
      addAuditEvent(
        `System Update · Added ${caps.length} frontend features`,
        'Mounted dynamically into Tools & Command Center',
        'success'
      );
    },
    [addAuditEvent]
  );

  const downloadSystemUpdateBundle = useCallback(
    async (customTargetDir?: string): Promise<{ ok: boolean; error?: string }> => {
      try {
        const res = await fetch('/api/system-update/download-bundle', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            repoFullName:
              repoSyncAnalysis?.repoFullName || connectedRepo?.repo.fullName || 'Ultron',
            uiTargetDir:
              customTargetDir?.trim() ||
              repoSyncAnalysis?.detectedStack?.uiTargetDir ||
              'ultron-ui',
            bridgeAdapterFilename:
              repoSyncAnalysis?.bridgeAdapterFilename || 'ultron_ui_bridge.py',
            bridgeAdapterCode: repoSyncAnalysis?.bridgeAdapterCode || '',
            missingCapabilities: repoSyncAnalysis?.missingCapabilities || [],
            integrationSteps: repoSyncAnalysis?.integrationSteps || [],
            appliedCapabilityNames: (state.appliedCapabilities || []).map((c) => c.name),
          }),
        });
        if (!res.ok) {
          const err = (await res.json().catch(() => ({}))) as { error?: string };
          return { ok: false, error: err.error || 'Bundle download failed.' };
        }

        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = 'ultron-ui-update.zip';
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        URL.revokeObjectURL(url);

        addAuditEvent(
          'System Update · Exported laptop update package',
          'ultron-ui-update.zip',
          'success'
        );
        return { ok: true };
      } catch {
        return { ok: false, error: 'Failed to download system update package.' };
      }
    },
    [addAuditEvent, connectedRepo, repoSyncAnalysis, state.appliedCapabilities]
  );

  const setActiveThread = (id: string) => {
    setState((prev) => ({ ...prev, activeThreadId: id }));
  };

  const createThread = (title = 'New Local Session') => {
    const id = `thread-${Date.now()}`;
    const newThread: ChatThread = {
      id,
      title,
      subtitle: 'Active · 0 msgs',
      updatedAt: 'Just now',
      messages: [],
    };
    setState((prev) => ({
      ...prev,
      threads: [newThread, ...prev.threads],
      activeThreadId: id,
    }));
    return id;
  };

  const appendMessage = (threadId: string, msg: ChatMessage) => {
    setState((prev) => ({
      ...prev,
      threads: prev.threads.map((t) => {
        if (t.id !== threadId) return t;
        const nextMsgs = [...t.messages, msg];
        const autoTitle =
          t.messages.length === 0 && msg.role === 'user'
            ? msg.content.slice(0, 36) + (msg.content.length > 36 ? '...' : '')
            : t.title;
        return {
          ...t,
          title: autoTitle,
          subtitle: `Active · ${nextMsgs.length} msgs`,
          updatedAt: 'Just now',
          messages: nextMsgs,
        };
      }),
    }));
  };

  const addMemory = (
    category: MemoryNode['category'],
    source: string,
    content: string
  ) => {
    const id = `#mem-${Math.floor(110 + Math.random() * 880)}`;
    setState((prev) => ({
      ...prev,
      memories: [{ id, category, source, content }, ...prev.memories],
    }));
    addAuditEvent(`Memory · Saved ${id}`, `Source: ${source}`, 'success');
  };

  const clearSessionContext = () => {
    setState((prev) => ({ ...prev, sessionContext: [] }));
    addAuditEvent('Memory · Cleared ephemeral session context', 'Approved by User', 'primary');
  };

  const setActiveDocument = (id: string) => {
    setState((prev) => ({ ...prev, activeDocumentId: id }));
  };

  const addDocument = (doc: IndexedDocument) => {
    setState((prev) => ({
      ...prev,
      documents: [doc, ...prev.documents],
      activeDocumentId: doc.id,
    }));
    addAuditEvent(`File Intelligence · Indexed ${doc.name}`, 'Local Sandbox Extraction', 'success');
  };

  const setActiveConnector = (id: string) => {
    setState((prev) => ({ ...prev, activeConnectorId: id }));
  };

  const updateConnectorPolicy = (
    id: string,
    enabled: boolean,
    requireApprovalOnWrite: boolean
  ) => {
    setState((prev) => ({
      ...prev,
      connectors: prev.connectors.map((c) =>
        c.id === id
          ? {
              ...c,
              enabled,
              requireApprovalOnWrite,
              status: enabled ? 'Connected' : 'Disconnected',
              permission: enabled
                ? requireApprovalOnWrite
                  ? 'Perm: Gated Write'
                  : 'Perm: Scoped Read'
                : 'Perm: None',
            }
          : c
      ),
    }));
    const target = state.connectors.find((c) => c.id === id);
    addAuditEvent(
      `Connector · Updated ${target?.name ?? id}`,
      enabled ? 'Policy Saved · Enabled' : 'Connector Disabled',
      'primary'
    );
  };

  const setWorkflowStatus = (
    workflowStatus: UltronState['workflowStatus'],
    hideBanner?: boolean
  ) => {
    setState((prev) => ({
      ...prev,
      workflowStatus,
      workflowBannerVisible:
        hideBanner !== undefined ? !hideBanner : prev.workflowBannerVisible,
    }));
    addAuditEvent(
      `Workflow · Repo Dependency Audit -> ${workflowStatus}`,
      'Checkpoint Update',
      workflowStatus === 'Completed'
        ? 'success'
        : workflowStatus === 'Permission Denied'
          ? 'error'
          : 'warning'
    );
  };

  const setActiveWorkflowNode = (id: string) => {
    setState((prev) => ({ ...prev, activeWorkflowNodeId: id }));
  };

  const updateWorkflowNode = (id: string, title: string, timeoutMs: string) => {
    setState((prev) => ({
      ...prev,
      workflowNodes: prev.workflowNodes.map((n) =>
        n.id === id ? { ...n, title, timeoutMs } : n
      ),
    }));
    addAuditEvent(`Workflow · Updated node ${title}`, `Timeout ${timeoutMs}ms`, 'primary');
  };

  const resolveSecurityRequest = (id: string, decision: 'approved' | 'denied') => {
    setState((prev) => ({
      ...prev,
      securityRequests: prev.securityRequests.map((r) =>
        r.id === id ? { ...r, status: decision } : r
      ),
    }));
    addAuditEvent(
      `Security · Approval request ${decision}`,
      decision === 'approved' ? 'Approved by User' : 'Denied & Logged',
      decision === 'approved' ? 'success' : 'error'
    );
  };

  const emergencyRevokeAll = () => {
    setGithubSessionToken(null);
    setGithubUser(null);
    setConnectedRepo(null);
    setState((prev) => ({
      ...prev,
      connectors: prev.connectors.map((c) => ({
        ...c,
        enabled: false,
        status: 'Disconnected',
        permission: 'Perm: Revoked',
      })),
      securityRequests: prev.securityRequests.map((r) => ({ ...r, status: 'denied' })),
      workflowStatus: 'Stopped',
      workflowBannerVisible: false,
    }));
    addAuditEvent('Security · EMERGENCY REVOKE ALL', 'All active tokens & connectors halted', 'error');
  };

  const updateSettings = (next: Partial<UltronSettings>) => {
    setState((prev) => ({
      ...prev,
      settings: { ...prev.settings, ...next },
    }));
    addAuditEvent('Settings · Preferences updated', 'Persisted to Local Vault', 'primary');
  };

  const updateScreenCapture = (next: Partial<UltronState['screenCapture']>) => {
    setState((prev) => ({
      ...prev,
      screenCapture: { ...prev.screenCapture, ...next },
    }));
    addAuditEvent('Screen Vision · Explicit Capture', 'Local RAM Only', 'primary');
  };

  return (
    <UltronContext.Provider
      value={{
        screen,
        setScreen,
        botState,
        setBotState,
        sidebarCollapsed,
        setSidebarCollapsed,
        state,
        addAuditEvent,
        setActiveThread,
        createThread,
        appendMessage,
        addMemory,
        clearSessionContext,
        setActiveDocument,
        addDocument,
        setActiveConnector,
        updateConnectorPolicy,
        setWorkflowStatus,
        setActiveWorkflowNode,
        updateWorkflowNode,
        resolveSecurityRequest,
        emergencyRevokeAll,
        updateSettings,
        updateScreenCapture,
        githubSessionToken,
        githubUser,
        githubRepos,
        connectedRepo,
        githubLoading,
        githubError,
        oauthStatus,
        clearGitHubError: () => setGithubError(null),
        startGitHubOAuth,
        disconnectGitHub,
        connectGitHubRepo,
        loadGitHubFile,
        commitGitHubFile,
        commitUiToGitHubRepo,
        getRepoContextSummary,
        repoSyncAnalysis,
        repoSyncLoading,
        repoSyncError,
        analyzeConnectedRepoForSync,
        applyMissingCapabilities,
        downloadSystemUpdateBundle,
      }}
    >
      {children}
    </UltronContext.Provider>
  );
}

export function useUltron() {
  const ctx = useContext(UltronContext);
  if (!ctx) throw new Error('useUltron must be used within UltronProvider');
  return ctx;
}
