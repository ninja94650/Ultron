export type ScreenId =
  | 'boot'
  | 'command-center'
  | 'ai-chat'
  | 'voice-assistant'
  | 'developer-studio'
  | 'workflows'
  | 'tools-connectors'
  | 'knowledge-memory'
  | 'file-intelligence'
  | 'screen-vision'
  | 'activity-history'
  | 'security-center'
  | 'settings';

export type BotState = 'booting' | 'idle' | 'listening' | 'thinking' | 'speaking';

export interface ChatAttachment {
  name: string;
  size: string;
  content?: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: string;
  attachment?: ChatAttachment;
  toolStatus?: string;
  codeBlock?: string;
  tokensPerSec?: string;
}

export interface ChatThread {
  id: string;
  title: string;
  subtitle: string;
  updatedAt: string;
  messages: ChatMessage[];
}

export interface MemoryNode {
  id: string;
  category: 'PREFERENCE' | 'PROJECT' | 'ENTITY';
  source: string;
  content: string;
}

export interface SessionContextItem {
  id: string;
  label: string;
  content: string;
}

export interface IndexedDocument {
  id: string;
  name: string;
  size: string;
  status: 'Ready' | 'Extracting';
  progress: number;
  summary: string;
  entities: string[];
  rawText?: string;
}

export interface ConnectorItem {
  id: string;
  name: string;
  status: 'Connected' | 'Disconnected';
  description: string;
  permission: string;
  lastUsed: string;
  health: string;
  enabled: boolean;
  requireApprovalOnWrite: boolean;
}

export interface WorkflowNode {
  id: string;
  kind: 'TRIGGER' | 'ACTION' | 'CONDITION' | 'CHECKPOINT';
  title: string;
  detail: string;
  timeoutMs: string;
}

export interface AuditEvent {
  id: string;
  title: string;
  meta: string;
  time: string;
  tone: 'success' | 'primary' | 'warning' | 'error';
}

export interface SecurityRequest {
  id: string;
  action: string;
  requester: string;
  status: 'pending' | 'approved' | 'denied';
}

export interface UltronSettings {
  provider: string;
  defaultModel: string;
  localFirstPrivacy: boolean;
  wakeShortcut: string;
  voiceTtsEnabled: boolean;
}

export interface UltronState {
  threads: ChatThread[];
  activeThreadId: string;
  memories: MemoryNode[];
  sessionContext: SessionContextItem[];
  documents: IndexedDocument[];
  activeDocumentId: string;
  connectors: ConnectorItem[];
  activeConnectorId: string;
  workflowStatus: 'Awaiting Approval' | 'Running' | 'Paused' | 'Stopped' | 'Completed' | 'Permission Denied';
  workflowBannerVisible: boolean;
  workflowNodes: WorkflowNode[];
  activeWorkflowNodeId: string;
  auditEvents: AuditEvent[];
  securityRequests: SecurityRequest[];
  settings: UltronSettings;
  screenCapture: {
    label: string;
    region: string;
    analysis: string;
    imageDataUrl?: string;
  };
  appliedCapabilities?: MissingRepoCapability[];
}

export interface RepoGapItem {
  feature: string;
  status: 'covered' | 'partial' | 'missing' | string;
  sourceFiles: string[];
  notes: string;
}

export interface MissingRepoCapability {
  id: string;
  name: string;
  description: string;
  sourceFiles: string[];
  permission: string;
  endpointPath: string;
  samplePrompt: string;
}

export interface RepoSyncAnalysis {
  repoFullName: string;
  branch: string;
  analyzedAt: string;
  inspectedFiles: string[];
  repoSummary: string;
  detectedStack: {
    language: string;
    framework: string;
    entryPoint: string;
    uiTargetDir: string;
    defaultPort: number;
    backendAdapterLang: string;
  };
  gapAnalysis: RepoGapItem[];
  missingCapabilities: MissingRepoCapability[];
  bridgeAdapterFilename: string;
  bridgeAdapterCode: string;
  integrationSteps: string[];
}

export interface GitHubUserInfo {
  login: string;
  name: string | null;
  avatar_url: string;
  html_url: string;
}

export interface GitHubRepoSummary {
  id: number;
  name: string;
  fullName: string;
  owner: string;
  isPrivate: boolean;
  defaultBranch: string;
  description: string | null;
  htmlUrl: string;
  language: string | null;
  updatedAt?: string;
  stars: number;
  openIssues: number;
}

export interface GitHubCommit {
  sha: string;
  message: string;
  author: string;
  date: string;
}

export interface GitHubTreeFile {
  path: string;
  size: number;
}

export interface GitHubWorkflow {
  id: number;
  name: string;
  path: string;
  state: string;
}

export interface GitHubWorkflowRun {
  id: number;
  name: string;
  status: string;
  conclusion: string | null;
  updated_at: string;
}

export interface ConnectedGitHubRepo {
  repo: GitHubRepoSummary & { activeBranch: string };
  branches: string[];
  commits: GitHubCommit[];
  files: GitHubTreeFile[];
  truncatedTree: boolean;
  workflows: GitHubWorkflow[];
  workflowRuns: GitHubWorkflowRun[];
  authenticated: boolean;
  activeFilePath: string | null;
  activeFileContent: string;
  activeFileSha: string | null;
  fileLoading: boolean;
  lastSyncedAt: string;
}

export interface GitHubOAuthStatus {
  configured: boolean;
  callbackUrl: string;
}
