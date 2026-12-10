import { useEffect, useState } from 'react';
import { useUltron } from '../store/ultronStore';

export function SettingsScreen() {
  const {
    state,
    updateSettings,
    connectedRepo,
    githubSessionToken,
    githubLoading,
    githubError,
    oauthStatus,
    startGitHubOAuth,
    connectGitHubRepo,
    commitGitHubFile,
    commitUiToGitHubRepo,
    repoSyncAnalysis,
    repoSyncLoading,
    repoSyncError,
    analyzeConnectedRepoForSync,
    applyMissingCapabilities,
    downloadSystemUpdateBundle,
  } = useUltron();

  const [provider, setProvider] = useState(state.settings.provider);
  const [defaultModel, setDefaultModel] = useState(state.settings.defaultModel);
  const [localFirstPrivacy, setLocalFirstPrivacy] = useState(state.settings.localFirstPrivacy);
  const [voiceTtsEnabled, setVoiceTtsEnabled] = useState(state.settings.voiceTtsEnabled);
  const [savedToast, setSavedToast] = useState(false);

  const [ownerInput, setOwnerInput] = useState('');
  const [repoInput, setRepoInput] = useState('Ultron');
  const [targetDir, setTargetDir] = useState('ultron-ui');
  const [bundleStatus, setBundleStatus] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);
  const [pushingToGitHub, setPushingToGitHub] = useState(false);
  const [committingFullUi, setCommittingFullUi] = useState(false);
  const [commitBranchInput, setCommitBranchInput] = useState('');
  const [commitMessageInput, setCommitMessageInput] = useState('feat(ui): commit new ULTRON app UI');
  const [commitResult, setCommitResult] = useState<{
    ok: boolean;
    message: string;
    htmlUrl?: string;
  } | null>(null);
  const [copiedAdapter, setCopiedAdapter] = useState(false);

  const [localBuildInfo, setLocalBuildInfo] = useState<{
    version: string;
    buildHash: string;
    deploymentUrl: string;
    savedRemoteUrl: string | null;
    fileCount: number;
  } | null>(null);
  const [remoteDeployUrl, setRemoteDeployUrl] = useState('');
  const [remoteCheckStatus, setRemoteCheckStatus] = useState<{
    checking: boolean;
    pulling: boolean;
    updateAvailable?: boolean;
    remoteHash?: string;
    message?: string;
    error?: string;
  }>({ checking: false, pulling: false });
  const [copiedCmd, setCopiedCmd] = useState<'sh' | 'ps1' | 'sync' | null>(null);

  useEffect(() => {
    if (repoSyncAnalysis?.detectedStack?.uiTargetDir) {
      setTargetDir(repoSyncAnalysis.detectedStack.uiTargetDir);
    }
  }, [repoSyncAnalysis]);

  useEffect(() => {
    if (connectedRepo?.repo.activeBranch) {
      setCommitBranchInput(connectedRepo.repo.activeBranch);
    }
  }, [connectedRepo?.repo.activeBranch]);

  useEffect(() => {
    fetch('/api/system-update/version')
      .then((r) => r.json())
      .then((data: {
        version?: string;
        buildHash?: string;
        deploymentUrl?: string;
        savedRemoteUrl?: string | null;
        fileCount?: number;
      }) => {
        if (data.buildHash && data.deploymentUrl) {
          const info = {
            version: data.version || '2.4.0',
            buildHash: data.buildHash,
            deploymentUrl: data.deploymentUrl,
            savedRemoteUrl: data.savedRemoteUrl || null,
            fileCount: data.fileCount || 0,
          };
          setLocalBuildInfo(info);
          setRemoteDeployUrl(data.savedRemoteUrl || data.deploymentUrl);
        }
      })
      .catch(() => {
        // Ignore version probe errors
      });
  }, []);

  const appliedIds = new Set((state.appliedCapabilities || []).map((c) => c.id));

  const effectiveDeployOrigin =
    (localBuildInfo?.deploymentUrl ||
      (typeof window !== 'undefined' ? window.location.origin : '')).replace(/\/+$/, '');
  const bashInstallCmd = `curl -fsSL "${effectiveDeployOrigin}/api/system-update/install.sh?targetDir=${encodeURIComponent(targetDir || 'ultron-ui')}" | bash -s -- /path/to/Ultron`;
  const ps1InstallCmd = `& ([scriptblock]::Create((irm "${effectiveDeployOrigin}/api/system-update/install.ps1?targetDir=${encodeURIComponent(targetDir || 'ultron-ui')}"))) -TargetDir "C:\\path\\to\\Ultron"`;
  const quickSyncCmd = `node ${targetDir || 'ultron-ui'}/sync-from-deployment.mjs`;

  const copyText = async (text: string, which: 'sh' | 'ps1' | 'sync') => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedCmd(which);
      window.setTimeout(() => setCopiedCmd(null), 1800);
    } catch {
      // ignore clipboard restrictions
    }
  };

  const handleCheckRemoteUpdate = async () => {
    setRemoteCheckStatus({ checking: true, pulling: false });
    try {
      const res = await fetch('/api/system-update/check-remote', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ deploymentUrl: remoteDeployUrl }),
      });
      const data = (await res.json()) as {
        error?: string;
        updateAvailable?: boolean;
        remote?: { buildHash: string; updatedAt: string };
        local?: { buildHash: string };
      };
      if (!res.ok) {
        setRemoteCheckStatus({
          checking: false,
          pulling: false,
          error: data.error || 'Version check failed.',
        });
        return;
      }
      setRemoteCheckStatus({
        checking: false,
        pulling: false,
        updateAvailable: data.updateAvailable,
        remoteHash: data.remote?.buildHash,
        message: data.updateAvailable
          ? `New deployment available (${data.remote?.buildHash} vs local ${data.local?.buildHash}).`
          : `Up to date with deployed build (${data.local?.buildHash}).`,
      });
    } catch {
      setRemoteCheckStatus({
        checking: false,
        pulling: false,
        error: 'Network error checking deployment version.',
      });
    }
  };

  const handlePullRemoteUpdate = async () => {
    setRemoteCheckStatus((prev) => ({ ...prev, pulling: true, error: undefined }));
    try {
      const res = await fetch('/api/system-update/pull-remote', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ deploymentUrl: remoteDeployUrl }),
      });
      const data = (await res.json()) as {
        error?: string;
        updatedFiles?: number;
        buildHash?: string;
        backupDir?: string;
      };
      if (!res.ok) {
        setRemoteCheckStatus((prev) => ({
          ...prev,
          pulling: false,
          error: data.error || 'Pull failed.',
        }));
        return;
      }
      setRemoteCheckStatus({
        checking: false,
        pulling: false,
        updateAvailable: false,
        remoteHash: data.buildHash,
        message: `Updated ${data.updatedFiles} files to build ${data.buildHash} (backup saved in ${data.backupDir}). Reload or restart dev server to view changes.`,
      });
    } catch {
      setRemoteCheckStatus((prev) => ({
        ...prev,
        pulling: false,
        error: 'Failed to pull update from deployed URL.',
      }));
    }
  };

  const handleSave = () => {
    updateSettings({
      provider,
      defaultModel,
      localFirstPrivacy,
      voiceTtsEnabled,
    });
    setSavedToast(true);
    window.setTimeout(() => setSavedToast(false), 1800);
  };

  const handleConnectSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    let owner = ownerInput.trim();
    let repo = repoInput.trim() || 'Ultron';
    if (owner.includes('/')) {
      const parts = owner.split('/').filter(Boolean);
      if (parts.length >= 2) {
        owner = parts[0];
        repo = parts[1];
      }
    }
    await connectGitHubRepo(owner, repo);
  };

  const handleDownloadBundle = async () => {
    setDownloading(true);
    setBundleStatus(null);
    const res = await downloadSystemUpdateBundle(targetDir);
    setDownloading(false);
    setBundleStatus(
      res.ok
        ? 'Downloaded ultron-ui-update.zip. Extract and run apply-update.mjs against your laptop Ultron folder.'
        : res.error || 'Download failed.'
    );
  };

  const handlePushSyncToGitHub = async () => {
    if (!connectedRepo || !repoSyncAnalysis || !githubSessionToken) return;
    setPushingToGitHub(true);
    setBundleStatus(null);

    const manifestPayload = JSON.stringify(
      {
        repoFullName: repoSyncAnalysis.repoFullName,
        uiTargetDir: targetDir,
        deploymentUrl: effectiveDeployOrigin,
        buildHash: localBuildInfo?.buildHash,
        updatedAt: new Date().toISOString(),
        detectedStack: repoSyncAnalysis.detectedStack,
        missingCapabilities: repoSyncAnalysis.missingCapabilities,
        appliedCapabilities: (state.appliedCapabilities || []).map((c) => c.name),
      },
      null,
      2
    );

    const manifestRes = await commitGitHubFile(
      'ultron-ui-manifest.json',
      manifestPayload,
      'Add ULTRON GUI sync manifest'
    );

    if (!manifestRes.ok) {
      setPushingToGitHub(false);
      setBundleStatus(manifestRes.error || 'Failed to push manifest to GitHub.');
      return;
    }

    if (repoSyncAnalysis.bridgeAdapterCode?.trim()) {
      const adapterRes = await commitGitHubFile(
        `ultron-bridge/${repoSyncAnalysis.bridgeAdapterFilename || 'ultron_ui_bridge.py'}`,
        repoSyncAnalysis.bridgeAdapterCode,
        'Add ULTRON UI local bridge adapter'
      );
      if (!adapterRes.ok) {
        setPushingToGitHub(false);
        setBundleStatus(
          `Manifest pushed (${manifestRes.commitSha}), but bridge adapter failed: ${adapterRes.error}`
        );
        return;
      }
    }

    setPushingToGitHub(false);
    setBundleStatus(
      `Pushed ultron-ui-manifest.json & bridge adapter to ${connectedRepo.repo.fullName} (${connectedRepo.repo.activeBranch}). Pull on your laptop to sync!`
    );
  };

  const handleCommitNewUiToRepo = async () => {
    if (!connectedRepo) return;
    setCommittingFullUi(true);
    setCommitResult(null);
    const res = await commitUiToGitHubRepo({
      targetDir,
      branch: commitBranchInput || connectedRepo.repo.activeBranch,
      message: commitMessageInput,
    });
    setCommittingFullUi(false);
    if (!res.ok) {
      setCommitResult({
        ok: false,
        message: res.error || 'Failed to commit new UI to repository.',
      });
      return;
    }
    setCommitResult({
      ok: true,
      message: `Committed ${res.filesCommitted ?? 0} UI files into ${res.targetDir} on branch ${res.branch} (@ ${res.commitSha}).`,
      htmlUrl: res.htmlUrl,
    });
  };

  const handleCopyAdapter = async () => {
    if (!repoSyncAnalysis?.bridgeAdapterCode) return;
    try {
      await navigator.clipboard.writeText(repoSyncAnalysis.bridgeAdapterCode);
      setCopiedAdapter(true);
      window.setTimeout(() => setCopiedAdapter(false), 1800);
    } catch {
      // ignore clipboard restrictions
    }
  };

  return (
    <div className="relative z-10 flex-1 flex flex-col min-w-0">
      <header className="sticky top-0 z-20 bg-dark-surface-container-low/90 border-b border-dark-outline-variant/40 pl-12 pr-gutter-xl lg:pl-gutter-xl py-gutter-md flex flex-wrap items-center justify-between gap-gutter-md">
        <h1 className="font-headline text-headline-md text-dark-on-surface">Settings</h1>
        <button
          type="button"
          onClick={handleSave}
          className="px-gutter-lg py-gutter-sm rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-lg cursor-pointer hover:bg-dark-primary hover:text-dark-on-primary transition-colors"
        >
          {savedToast ? 'Preferences Saved' : 'Save Preferences'}
        </button>
      </header>

      <main className="flex-1 p-gutter-xl grid grid-cols-1 lg:grid-cols-2 gap-gutter-lg max-w-5xl items-start">
        <section className="rounded-md bg-dark-surface-container-low border border-dark-outline-variant/40 p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-headline text-headline-md text-dark-primary">
            AI Provider &amp; Model
          </h2>
          <label className="flex flex-col gap-gutter-xs">
            <span className="font-label text-label-sm text-dark-on-surface-variant">
              Active Local Provider
            </span>
            <select
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
              className="rounded px-gutter-sm py-gutter-sm bg-dark-surface-container border border-dark-outline-variant/50 text-body-md text-dark-on-surface focus:outline-none"
            >
              <option value="Ollama (Local GPU)">Ollama (Local GPU)</option>
              <option value="llama.cpp Server">llama.cpp Server</option>
              <option value="LM Studio Bridge">LM Studio Bridge</option>
            </select>
          </label>
          <label className="flex flex-col gap-gutter-xs">
            <span className="font-label text-label-sm text-dark-on-surface-variant">
              Default Model
            </span>
            <input
              type="text"
              value={defaultModel}
              onChange={(e) => setDefaultModel(e.target.value)}
              className="rounded px-gutter-sm py-gutter-sm bg-dark-surface-container border border-dark-outline-variant/50 font-mono text-mono-sm text-dark-on-surface focus:outline-none"
            />
          </label>
        </section>

        <section className="rounded-md bg-dark-surface-container-low border border-dark-outline-variant/40 p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-headline text-headline-md text-dark-secondary">
            Voice, Privacy &amp; Shortcuts
          </h2>
          <label className="flex items-center justify-between p-gutter-sm rounded bg-dark-surface-container cursor-pointer">
            <span className="font-label text-label-lg text-dark-on-surface">
              Local-First Privacy Mode
            </span>
            <input
              type="checkbox"
              checked={localFirstPrivacy}
              onChange={(e) => setLocalFirstPrivacy(e.target.checked)}
              className="rounded bg-dark-surface-container-high text-dark-primary-container"
            />
          </label>
          <label className="flex items-center justify-between p-gutter-sm rounded bg-dark-surface-container cursor-pointer">
            <span className="font-label text-label-lg text-dark-on-surface">
              Voice Assistant Spoken TTS
            </span>
            <input
              type="checkbox"
              checked={voiceTtsEnabled}
              onChange={(e) => setVoiceTtsEnabled(e.target.checked)}
              className="rounded bg-dark-surface-container-high text-dark-primary-container"
            />
          </label>
          <div className="p-gutter-sm rounded bg-dark-surface-container flex items-center justify-between">
            <span className="font-label text-label-lg text-dark-on-surface">
              Global Wake Shortcut
            </span>
            <span className="font-mono text-mono-sm text-dark-primary">
              {state.settings.wakeShortcut}
            </span>
          </div>
          <div className="p-gutter-sm rounded bg-dark-surface-container flex items-center justify-between">
            <span className="font-label text-label-lg text-dark-on-surface">About ULTRON</span>
            <span className="font-mono text-mono-sm text-dark-on-surface-variant">
              v2.4.0 · Electron + Python
            </span>
          </div>
        </section>

        {/* System Update · Laptop App Sync & Missing Frontend Capability Analyzer */}
        <section className="lg:col-span-2 rounded-md bg-dark-surface-container-low border border-dark-primary-container/40 p-gutter-lg flex flex-col gap-gutter-md">
          <div className="flex flex-wrap items-center justify-between gap-gutter-md">
            <div className="flex flex-col gap-gutter-xs">
              <div className="flex items-center gap-gutter-sm">
                <span className="material-symbols-outlined text-[20px] text-dark-primary" aria-hidden="true">
                  system_update
                </span>
                <h2 className="font-headline text-headline-md text-dark-on-surface">
                  System Update · Apply UI to Laptop App
                </h2>
              </div>
              <p className="font-body text-body-sm text-dark-on-surface-variant">
                Analyze your GitHub <span className="font-mono text-dark-primary">Ultron</span> repo,
                mount missing repo features without altering the existing UI design, and export an installer
                to update the app downloaded on your laptop.
              </p>
            </div>
            <span
              className={`font-mono text-mono-sm ${
                connectedRepo ? 'text-success' : 'text-dark-on-surface-variant'
              }`}
            >
              {connectedRepo
                ? `Repo: ${connectedRepo.repo.fullName} (${connectedRepo.repo.activeBranch})`
                : 'No GitHub repo connected'}
            </span>
          </div>

          {!connectedRepo ? (
            <form
              onSubmit={handleConnectSubmit}
              className="p-gutter-md rounded bg-dark-surface-container border border-dark-outline-variant/40 flex flex-wrap items-end gap-gutter-sm"
            >
              <label className="flex-1 min-w-[180px] flex flex-col gap-gutter-xs">
                <span className="font-label text-label-sm text-dark-on-surface-variant">
                  GitHub Username / Owner
                </span>
                <input
                  type="text"
                  value={ownerInput}
                  onChange={(e) => setOwnerInput(e.target.value)}
                  placeholder="your-github-username"
                  className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container-lowest border border-dark-outline-variant/50 font-mono text-mono-sm text-dark-on-surface focus:outline-none"
                />
              </label>
              <label className="w-40 flex flex-col gap-gutter-xs">
                <span className="font-label text-label-sm text-dark-on-surface-variant">
                  Repository
                </span>
                <input
                  type="text"
                  value={repoInput}
                  onChange={(e) => setRepoInput(e.target.value)}
                  placeholder="Ultron"
                  className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container-lowest border border-dark-outline-variant/50 font-mono text-mono-sm text-dark-on-surface focus:outline-none"
                />
              </label>
              <button
                type="submit"
                disabled={githubLoading}
                className="px-gutter-md py-gutter-xs rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-lg cursor-pointer disabled:opacity-60 whitespace-nowrap"
              >
                {githubLoading ? 'Connecting...' : 'Connect Ultron Repo'}
              </button>
              <button
                type="button"
                onClick={() => void startGitHubOAuth()}
                className="px-gutter-md py-gutter-xs rounded bg-dark-surface-container-high border border-dark-outline-variant/50 text-dark-secondary font-label text-label-lg cursor-pointer whitespace-nowrap"
              >
                OAuth Sign-In
              </button>
            </form>
          ) : (
            <div className="flex flex-wrap items-center gap-gutter-sm">
              <button
                type="button"
                disabled={repoSyncLoading}
                onClick={() => void analyzeConnectedRepoForSync()}
                className="px-gutter-md py-gutter-sm rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-lg cursor-pointer hover:bg-dark-primary hover:text-dark-on-primary disabled:opacity-60"
              >
                {repoSyncLoading
                  ? 'Analyzing Ultron Repo...'
                  : '1. Analyze Ultron Repo & Missing Features'}
              </button>

              {repoSyncAnalysis && repoSyncAnalysis.missingCapabilities.length > 0 && (
                <button
                  type="button"
                  onClick={() => applyMissingCapabilities(repoSyncAnalysis.missingCapabilities)}
                  className="px-gutter-md py-gutter-sm rounded bg-dark-surface-container-high border border-dark-secondary/50 text-dark-secondary font-label text-label-lg cursor-pointer hover:bg-dark-surface-container"
                >
                  2. Add {repoSyncAnalysis.missingCapabilities.length} Missing Features to Frontend
                </button>
              )}

              <button
                type="button"
                disabled={downloading}
                onClick={() => void handleDownloadBundle()}
                className="px-gutter-md py-gutter-sm rounded bg-dark-surface-container-high border border-success/50 text-success font-label text-label-lg cursor-pointer hover:bg-dark-surface-container disabled:opacity-60"
              >
                {downloading
                  ? 'Packaging ZIP...'
                  : '3. Download Laptop Update (.zip)'}
              </button>

              {githubSessionToken && repoSyncAnalysis && (
                <button
                  type="button"
                  disabled={pushingToGitHub}
                  onClick={() => void handlePushSyncToGitHub()}
                  className="px-gutter-md py-gutter-sm rounded bg-dark-surface-container border border-dark-primary-container/50 text-dark-primary font-label text-label-lg cursor-pointer disabled:opacity-60"
                >
                  {pushingToGitHub ? 'Pushing...' : 'Push Sync Manifest to GitHub'}
                </button>
              )}
            </div>
          )}

          {connectedRepo && (
            <div className="p-gutter-md rounded bg-dark-surface-container border border-dark-primary-container/40 flex flex-col gap-gutter-sm">
              <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                <div className="flex flex-col gap-0.5">
                  <span className="font-title text-title-md text-dark-on-surface">
                    Commit This Complete New UI to {connectedRepo.repo.fullName}
                  </span>
                  <span className="font-body text-body-sm text-dark-on-surface-variant">
                    Commits all <span className="font-mono text-dark-primary">src/</span> screens, server routes, manifest, and generated bridge adapter in one atomic Git commit (secrets excluded).
                  </span>
                </div>
                {!githubSessionToken && (
                  <button
                    type="button"
                    onClick={() => void startGitHubOAuth()}
                    className="px-gutter-md py-gutter-xs rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-lg cursor-pointer whitespace-nowrap"
                  >
                    OAuth Sign-In to Commit
                  </button>
                )}
              </div>

              <div className="grid grid-cols-1 md:grid-cols-12 gap-gutter-sm items-end">
                <label className="md:col-span-3 flex flex-col gap-gutter-xs">
                  <span className="font-label text-label-sm text-dark-on-surface-variant">
                    Repo Folder (. for root)
                  </span>
                  <input
                    type="text"
                    value={targetDir}
                    onChange={(e) => setTargetDir(e.target.value)}
                    placeholder="ultron-ui"
                    className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container-lowest border border-dark-outline-variant/50 font-mono text-mono-sm text-dark-on-surface focus:outline-none"
                  />
                </label>
                <label className="md:col-span-3 flex flex-col gap-gutter-xs">
                  <span className="font-label text-label-sm text-dark-on-surface-variant">
                    Branch (creates if new)
                  </span>
                  <input
                    type="text"
                    value={commitBranchInput}
                    onChange={(e) => setCommitBranchInput(e.target.value)}
                    placeholder={connectedRepo.repo.activeBranch}
                    className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container-lowest border border-dark-outline-variant/50 font-mono text-mono-sm text-dark-on-surface focus:outline-none"
                  />
                </label>
                <label className="md:col-span-4 flex flex-col gap-gutter-xs">
                  <span className="font-label text-label-sm text-dark-on-surface-variant">
                    Commit Message
                  </span>
                  <input
                    type="text"
                    value={commitMessageInput}
                    onChange={(e) => setCommitMessageInput(e.target.value)}
                    className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container-lowest border border-dark-outline-variant/50 font-mono text-mono-sm text-dark-on-surface focus:outline-none"
                  />
                </label>
                <button
                  type="button"
                  disabled={committingFullUi || !githubSessionToken}
                  onClick={() => void handleCommitNewUiToRepo()}
                  className="md:col-span-2 px-gutter-md py-gutter-xs rounded bg-success text-on-success font-label text-label-lg cursor-pointer hover:opacity-90 disabled:opacity-50 whitespace-nowrap"
                >
                  {committingFullUi ? 'Committing...' : 'Commit New UI'}
                </button>
              </div>

              {!githubSessionToken && oauthStatus && !oauthStatus.configured && (
                <div className="p-gutter-xs rounded bg-dark-surface-container-lowest border border-warning/40 font-mono text-mono-sm text-warning">
                  Set GITHUB_CLIENT_ID &amp; GITHUB_CLIENT_SECRET (Callback: {oauthStatus.callbackUrl}) to enable direct GitHub commits.
                </div>
              )}

              {commitResult && (
                <div
                  className={`p-gutter-xs rounded bg-dark-surface-container-lowest border font-mono text-mono-sm flex flex-wrap items-center justify-between gap-gutter-sm ${
                    commitResult.ok
                      ? 'border-success/40 text-success'
                      : 'border-dark-error/40 text-dark-error'
                  }`}
                >
                  <span>{commitResult.message}</span>
                  {commitResult.htmlUrl && (
                    <a
                      href={commitResult.htmlUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="text-dark-primary underline"
                    >
                      View Commit on GitHub
                    </a>
                  )}
                </div>
              )}
            </div>
          )}

          {(githubError || repoSyncError) && (
            <div className="p-gutter-sm rounded bg-dark-error-container/30 border border-dark-error/40 font-mono text-mono-sm text-dark-error">
              {repoSyncError || githubError}
            </div>
          )}

          {bundleStatus && (
            <div className="p-gutter-sm rounded bg-dark-surface-container border border-success/40 font-mono text-mono-sm text-success">
              {bundleStatus}
            </div>
          )}

          {/* Analysis Breakdown */}
          {repoSyncAnalysis && (
            <div className="flex flex-col gap-gutter-md pt-gutter-xs">
              <div className="p-gutter-md rounded bg-dark-surface-container border border-dark-outline-variant/40 flex flex-col gap-gutter-xs">
                <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                  <span className="font-title text-title-md text-dark-primary">
                    {repoSyncAnalysis.detectedStack.language} ·{' '}
                    {repoSyncAnalysis.detectedStack.framework}
                  </span>
                  <span className="font-mono text-mono-sm text-dark-on-surface-variant">
                    Entry: {repoSyncAnalysis.detectedStack.entryPoint} · Port{' '}
                    {repoSyncAnalysis.detectedStack.defaultPort}
                  </span>
                </div>
                <p className="font-body text-body-sm text-dark-on-surface">
                  {repoSyncAnalysis.repoSummary}
                </p>
                <span className="font-mono text-mono-sm text-dark-on-surface-variant">
                  Inspected: {repoSyncAnalysis.inspectedFiles.join(', ')}
                </span>
              </div>

              {/* Feature Gap Matrix */}
              {repoSyncAnalysis.gapAnalysis.length > 0 && (
                <div className="flex flex-col gap-gutter-xs">
                  <span className="font-label text-label-sm uppercase tracking-wider text-dark-on-surface-variant">
                    Repository Feature Comparison
                  </span>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-sm">
                    {repoSyncAnalysis.gapAnalysis.map((gap, i) => (
                      <div
                        key={i}
                        className="p-gutter-sm rounded bg-dark-surface-container border border-dark-outline-variant/30 flex flex-col gap-1"
                      >
                        <div className="flex items-center justify-between gap-gutter-xs">
                          <span className="font-title text-title-md text-dark-on-surface truncate">
                            {gap.feature}
                          </span>
                          <span
                            className={`font-mono text-mono-sm shrink-0 ${
                              gap.status === 'covered'
                                ? 'text-success'
                                : gap.status === 'partial'
                                  ? 'text-warning'
                                  : 'text-dark-primary'
                            }`}
                          >
                            {gap.status}
                          </span>
                        </div>
                        <span className="font-body text-body-sm text-dark-on-surface-variant">
                          {gap.notes}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Missing Capabilities Detected */}
              {repoSyncAnalysis.missingCapabilities.length > 0 && (
                <div className="flex flex-col gap-gutter-xs">
                  <span className="font-label text-label-sm uppercase tracking-wider text-dark-on-surface-variant">
                    Missing Frontend Capabilities Ready to Mount ({repoSyncAnalysis.missingCapabilities.length})
                  </span>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-sm">
                    {repoSyncAnalysis.missingCapabilities.map((cap) => {
                      const mounted = appliedIds.has(cap.id);
                      return (
                        <div
                          key={cap.id}
                          className="p-gutter-sm rounded bg-dark-surface-container border border-dark-outline-variant/40 flex flex-col justify-between gap-gutter-xs"
                        >
                          <div className="flex items-center justify-between gap-gutter-xs">
                            <span className="font-title text-title-md text-dark-on-surface">
                              {cap.name}
                            </span>
                            <span
                              className={`font-mono text-mono-sm ${
                                mounted ? 'text-success' : 'text-warning'
                              }`}
                            >
                              {mounted ? 'Added to Frontend' : 'Ready'}
                            </span>
                          </div>
                          <p className="font-body text-body-sm text-dark-on-surface-variant">
                            {cap.description}
                          </p>
                          <span className="font-mono text-mono-sm text-dark-secondary truncate">
                            {cap.endpointPath} · {cap.sourceFiles.join(', ')}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Laptop Apply Destination & Generated Adapter */}
              <div className="grid grid-cols-1 md:grid-cols-12 gap-gutter-md items-start">
                <div className="md:col-span-5 p-gutter-md rounded bg-dark-surface-container border border-dark-outline-variant/30 flex flex-col gap-gutter-sm">
                  <label className="flex flex-col gap-gutter-xs">
                    <span className="font-label text-label-sm text-dark-on-surface-variant">
                      UI Subfolder in Laptop Repo
                    </span>
                    <input
                      type="text"
                      value={targetDir}
                      onChange={(e) => setTargetDir(e.target.value)}
                      className="rounded px-gutter-sm py-1 bg-dark-surface-container-lowest border border-dark-outline-variant/50 font-mono text-mono-sm text-dark-on-surface focus:outline-none"
                    />
                  </label>
                  <div className="flex flex-col gap-1 font-mono text-mono-sm text-dark-on-surface-variant">
                    <span className="text-dark-on-surface">Apply on Laptop (after unzip):</span>
                    <span className="text-dark-primary select-all">
                      node apply-update.mjs /path/to/Ultron
                    </span>
                    <span className="text-dark-secondary select-all">
                      .\apply-update.ps1 -TargetDir &quot;C:\path\to\Ultron&quot;
                    </span>
                  </div>
                </div>

                {repoSyncAnalysis.bridgeAdapterCode && (
                  <div className="md:col-span-7 p-gutter-md rounded bg-dark-surface-container border border-dark-outline-variant/30 flex flex-col gap-gutter-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-mono text-mono-sm text-dark-primary">
                        Generated Adapter: ultron-bridge/{repoSyncAnalysis.bridgeAdapterFilename}
                      </span>
                      <button
                        type="button"
                        onClick={() => void handleCopyAdapter()}
                        className="font-label text-label-sm text-dark-secondary hover:underline cursor-pointer"
                      >
                        {copiedAdapter ? 'Copied' : 'Copy Code'}
                      </button>
                    </div>
                    <pre className="max-h-48 overflow-auto p-gutter-sm rounded bg-dark-surface-container-lowest font-mono text-mono-sm text-dark-on-surface">
                      <code>{repoSyncAnalysis.bridgeAdapterCode}</code>
                    </pre>
                  </div>
                )}
              </div>
            </div>
          )}

          {!repoSyncAnalysis && (
            <div className="flex flex-wrap items-center justify-between gap-gutter-sm pt-gutter-xs font-mono text-mono-sm text-dark-on-surface-variant">
              <span>
                You can also export the current UI package immediately using &quot;Download Laptop Update (.zip)&quot; once connected.
              </span>
              {!connectedRepo && (
                <button
                  type="button"
                  disabled={downloading}
                  onClick={() => void handleDownloadBundle()}
                  className="text-dark-primary hover:underline cursor-pointer"
                >
                  {downloading ? 'Packaging...' : 'Download Base UI Package (.zip)'}
                </button>
              )}
            </div>
          )}

          {/* Post-Deployment Live Laptop Updater */}
          <div className="pt-gutter-md border-t border-dark-outline-variant/30 flex flex-col gap-gutter-md">
            <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
              <div className="flex flex-col gap-0.5">
                <span className="font-title text-title-md text-dark-on-surface">
                  Post-Deployment Laptop Sync
                </span>
                <span className="font-body text-body-sm text-dark-on-surface-variant">
                  Run a single terminal command after deploying this app, or pull updates directly from your laptop instance while keeping your local <span className="font-mono text-dark-primary">.env</span> intact.
                </span>
              </div>
              {localBuildInfo && (
                <span className="font-mono text-mono-sm text-dark-secondary">
                  Build {localBuildInfo.buildHash} · {localBuildInfo.fileCount} files
                </span>
              )}
            </div>

            <div className="grid grid-cols-1 gap-gutter-sm">
              <div className="p-gutter-sm rounded bg-dark-surface-container border border-dark-outline-variant/30 flex flex-col gap-1">
                <div className="flex items-center justify-between gap-gutter-xs">
                  <span className="font-label text-label-sm text-dark-on-surface-variant">
                    macOS / Linux · One-Line Update After Deployment
                  </span>
                  <button
                    type="button"
                    onClick={() => void copyText(bashInstallCmd, 'sh')}
                    className="font-label text-label-sm text-dark-primary hover:underline cursor-pointer"
                  >
                    {copiedCmd === 'sh' ? 'Copied' : 'Copy'}
                  </button>
                </div>
                <code className="font-mono text-mono-sm text-dark-on-surface break-all select-all">
                  {bashInstallCmd}
                </code>
              </div>

              <div className="p-gutter-sm rounded bg-dark-surface-container border border-dark-outline-variant/30 flex flex-col gap-1">
                <div className="flex items-center justify-between gap-gutter-xs">
                  <span className="font-label text-label-sm text-dark-on-surface-variant">
                    Windows PowerShell · One-Line Update After Deployment
                  </span>
                  <button
                    type="button"
                    onClick={() => void copyText(ps1InstallCmd, 'ps1')}
                    className="font-label text-label-sm text-dark-primary hover:underline cursor-pointer"
                  >
                    {copiedCmd === 'ps1' ? 'Copied' : 'Copy'}
                  </button>
                </div>
                <code className="font-mono text-mono-sm text-dark-on-surface break-all select-all">
                  {ps1InstallCmd}
                </code>
              </div>

              <div className="p-gutter-sm rounded bg-dark-surface-container border border-dark-outline-variant/30 flex flex-wrap items-center justify-between gap-gutter-sm">
                <div className="flex flex-col gap-0.5">
                  <span className="font-label text-label-sm text-dark-on-surface-variant">
                    Subsequent Deployments (from inside your laptop Ultron folder)
                  </span>
                  <code className="font-mono text-mono-sm text-dark-secondary select-all">
                    {quickSyncCmd}
                  </code>
                </div>
                <div className="flex items-center gap-gutter-md">
                  <button
                    type="button"
                    onClick={() => void copyText(quickSyncCmd, 'sync')}
                    className="font-label text-label-sm text-dark-primary hover:underline cursor-pointer"
                  >
                    {copiedCmd === 'sync' ? 'Copied' : 'Copy Command'}
                  </button>
                  <a
                    href={`/api/system-update/latest.zip?targetDir=${encodeURIComponent(targetDir || 'ultron-ui')}`}
                    className="font-label text-label-sm text-success hover:underline"
                  >
                    Direct .zip
                  </a>
                </div>
              </div>
            </div>

            <div className="p-gutter-md rounded bg-dark-surface-container border border-dark-outline-variant/40 flex flex-col gap-gutter-sm">
              <div className="flex flex-wrap items-end gap-gutter-sm">
                <label className="flex-1 min-w-[240px] flex flex-col gap-gutter-xs">
                  <span className="font-label text-label-sm text-dark-on-surface-variant">
                    Deployed App URL (used when checking or pulling updates on your laptop)
                  </span>
                  <input
                    type="url"
                    value={remoteDeployUrl}
                    onChange={(e) => setRemoteDeployUrl(e.target.value)}
                    placeholder="https://your-deployed-ultron-app.run.app"
                    className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container-lowest border border-dark-outline-variant/50 font-mono text-mono-sm text-dark-on-surface focus:outline-none"
                  />
                </label>
                <button
                  type="button"
                  disabled={remoteCheckStatus.checking || !remoteDeployUrl.trim()}
                  onClick={() => void handleCheckRemoteUpdate()}
                  className="px-gutter-md py-gutter-xs rounded bg-dark-surface-container-high border border-dark-outline-variant/50 text-dark-secondary font-label text-label-lg cursor-pointer disabled:opacity-60 whitespace-nowrap"
                >
                  {remoteCheckStatus.checking ? 'Checking...' : 'Check Deployed Version'}
                </button>
                <button
                  type="button"
                  disabled={remoteCheckStatus.pulling || !remoteDeployUrl.trim()}
                  onClick={() => void handlePullRemoteUpdate()}
                  className="px-gutter-md py-gutter-xs rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-lg cursor-pointer hover:bg-dark-primary hover:text-dark-on-primary disabled:opacity-60 whitespace-nowrap"
                >
                  {remoteCheckStatus.pulling ? 'Pulling Update...' : 'Pull Update to Laptop'}
                </button>
              </div>

              {remoteCheckStatus.error && (
                <div className="p-gutter-xs rounded bg-dark-error-container/30 border border-dark-error/40 font-mono text-mono-sm text-dark-error">
                  {remoteCheckStatus.error}
                </div>
              )}
              {remoteCheckStatus.message && (
                <div
                  className={`p-gutter-xs rounded bg-dark-surface-container-lowest border font-mono text-mono-sm ${
                    remoteCheckStatus.updateAvailable
                      ? 'border-warning/40 text-warning'
                      : 'border-success/40 text-success'
                  }`}
                >
                  {remoteCheckStatus.message}
                </div>
              )}
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}
