import { useEffect, useState } from 'react';
import { useUltron } from '../store/ultronStore';

export function ToolsConnectorsScreen() {
  const {
    state,
    setScreen,
    setActiveConnector,
    updateConnectorPolicy,
    githubUser,
    githubRepos,
    connectedRepo,
    githubLoading,
    githubError,
    oauthStatus,
    clearGitHubError,
    startGitHubOAuth,
    disconnectGitHub,
    connectGitHubRepo,
  } = useUltron();
  const [search, setSearch] = useState('');
  const [ownerInput, setOwnerInput] = useState('');
  const [repoInput, setRepoInput] = useState('Ultron');

  const selected =
    state.connectors.find((c) => c.id === state.activeConnectorId) || state.connectors[0];

  const [enabled, setEnabled] = useState(selected.enabled);
  const [requireWriteApproval, setRequireWriteApproval] = useState(
    selected.requireApprovalOnWrite
  );
  const [savedMsg, setSavedMsg] = useState(false);

  useEffect(() => {
    setEnabled(selected.enabled);
    setRequireWriteApproval(selected.requireApprovalOnWrite);
  }, [selected.id, selected.enabled, selected.requireApprovalOnWrite]);

  useEffect(() => {
    if (connectedRepo) {
      setOwnerInput(connectedRepo.repo.owner);
      setRepoInput(connectedRepo.repo.name);
    } else if (githubUser && !ownerInput) {
      setOwnerInput(githubUser.login);
    }
  }, [connectedRepo, githubUser, ownerInput]);

  const filtered = state.connectors.filter(
    (c) =>
      c.name.toLowerCase().includes(search.toLowerCase()) ||
      c.description.toLowerCase().includes(search.toLowerCase())
  );

  const connectedCount = state.connectors.filter((c) => c.status === 'Connected').length;

  const handlePublicConnect = async (e: React.FormEvent) => {
    e.preventDefault();
    clearGitHubError();
    let owner = ownerInput.trim();
    let repo = repoInput.trim() || 'Ultron';
    // Support pasting "owner/repo" into the owner field cleanly
    if (owner.includes('/')) {
      const parts = owner.split('/').filter(Boolean);
      if (parts.length >= 2) {
        owner = parts[0];
        repo = parts[1];
      }
    }
    await connectGitHubRepo(owner, repo);
  };

  return (
    <div className="relative z-10 flex-1 flex flex-col min-w-0">
      <header className="sticky top-0 z-20 bg-dark-surface-container-low/90 border-b border-dark-outline-variant/40 pl-12 pr-gutter-xl lg:pl-gutter-xl py-gutter-md flex flex-wrap items-center justify-between gap-gutter-md">
        <div className="flex items-center gap-gutter-md">
          <h1 className="font-headline text-headline-md text-dark-on-surface">
            Tools &amp; Connectors
          </h1>
          <span className="px-gutter-sm py-gutter-xs rounded-full bg-dark-surface-container border border-success/40 text-success font-mono text-mono-sm tabular-nums">
            {connectedCount} Connected
          </span>
        </div>
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search tools or connectors..."
          className="w-64 px-gutter-sm py-gutter-xs rounded bg-dark-surface-container border border-dark-outline-variant/50 text-body-sm text-dark-on-surface placeholder:text-dark-on-surface-variant focus:outline-none"
        />
      </header>

      <main className="flex-1 p-gutter-xl grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
        {/* GitHub Ultron Repository Bridge Panel */}
        <section className="lg:col-span-12 rounded-md bg-dark-surface-container-low border border-dark-primary-container/40 p-gutter-lg flex flex-col gap-gutter-md">
          <div className="flex flex-wrap items-center justify-between gap-gutter-md">
            <div className="flex flex-col gap-gutter-xs">
              <div className="flex items-center gap-gutter-sm">
                <span className="material-symbols-outlined text-[20px] text-dark-primary" aria-hidden="true">
                  hub
                </span>
                <h2 className="font-headline text-headline-md text-dark-on-surface">
                  GitHub Ultron Repository Bridge
                </h2>
                <span
                  className={`font-mono text-mono-sm ${
                    connectedRepo ? 'text-success' : 'text-dark-on-surface-variant'
                  }`}
                >
                  {connectedRepo ? `Synced · ${connectedRepo.repo.fullName}` : 'Standby'}
                </span>
              </div>
              <p className="font-body text-body-sm text-dark-on-surface-variant">
                Link your GitHub account via OAuth for private repos &amp; gated commits, or connect any public{' '}
                <span className="font-mono text-dark-primary">owner/Ultron</span> repository immediately.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-gutter-sm">
              {githubUser ? (
                <div className="flex items-center gap-gutter-sm px-gutter-sm py-gutter-xs rounded bg-dark-surface-container border border-dark-outline-variant/40">
                  {githubUser.avatar_url && (
                    <img
                      src={githubUser.avatar_url}
                      alt={githubUser.login}
                      className="w-6 h-6 rounded-full"
                    />
                  )}
                  <span className="font-mono text-mono-sm text-dark-on-surface">
                    @{githubUser.login}
                  </span>
                  <button
                    type="button"
                    onClick={() => void disconnectGitHub()}
                    className="font-label text-label-sm text-dark-error hover:underline cursor-pointer"
                  >
                    Sign Out
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => void startGitHubOAuth()}
                  className="px-gutter-md py-gutter-xs rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-lg hover:bg-dark-primary hover:text-dark-on-primary cursor-pointer whitespace-nowrap"
                >
                  Connect GitHub Account (OAuth)
                </button>
              )}

              {connectedRepo && (
                <button
                  type="button"
                  onClick={() => setScreen('developer-studio')}
                  className="px-gutter-md py-gutter-xs rounded bg-dark-surface-container-high border border-dark-secondary/40 text-dark-secondary font-label text-label-lg hover:bg-dark-surface-container cursor-pointer whitespace-nowrap"
                >
                  Open in Developer Studio
                </button>
              )}
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-md items-end">
            {githubRepos.length > 0 && (
              <label className="lg:col-span-4 flex flex-col gap-gutter-xs">
                <span className="font-label text-label-sm text-dark-on-surface-variant">
                  Your GitHub Repositories ({githubRepos.length})
                </span>
                <select
                  aria-label="Select GitHub repository"
                  value={connectedRepo?.repo.fullName || ''}
                  onChange={(e) => {
                    const picked = githubRepos.find((r) => r.fullName === e.target.value);
                    if (picked) {
                      void connectGitHubRepo(picked.owner, picked.name, picked.defaultBranch);
                    }
                  }}
                  className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container border border-dark-outline-variant/50 font-mono text-mono-sm text-dark-on-surface focus:outline-none cursor-pointer"
                >
                  <option value="" disabled>
                    Select a repository...
                  </option>
                  {githubRepos.map((r) => (
                    <option key={r.id} value={r.fullName} className="bg-dark-surface-container">
                      {r.fullName} {r.isPrivate ? '(private)' : '(public)'}
                    </option>
                  ))}
                </select>
              </label>
            )}

            <form
              onSubmit={handlePublicConnect}
              className={`${
                githubRepos.length > 0 ? 'lg:col-span-8' : 'lg:col-span-12'
              } grid grid-cols-1 sm:grid-cols-12 gap-gutter-sm items-end`}
            >
              <label className="sm:col-span-5 flex flex-col gap-gutter-xs">
                <span className="font-label text-label-sm text-dark-on-surface-variant">
                  GitHub Username / Owner (or owner/repo)
                </span>
                <input
                  type="text"
                  value={ownerInput}
                  onChange={(e) => setOwnerInput(e.target.value)}
                  placeholder="your-github-username"
                  className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container border border-dark-outline-variant/50 font-mono text-mono-sm text-dark-on-surface placeholder:text-dark-on-surface-variant focus:outline-none"
                />
              </label>
              <label className="sm:col-span-4 flex flex-col gap-gutter-xs">
                <span className="font-label text-label-sm text-dark-on-surface-variant">
                  Repository Name
                </span>
                <input
                  type="text"
                  value={repoInput}
                  onChange={(e) => setRepoInput(e.target.value)}
                  placeholder="Ultron"
                  className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container border border-dark-outline-variant/50 font-mono text-mono-sm text-dark-on-surface placeholder:text-dark-on-surface-variant focus:outline-none"
                />
              </label>
              <div className="sm:col-span-3 flex gap-gutter-xs">
                <button
                  type="submit"
                  disabled={githubLoading}
                  className="w-full px-gutter-md py-gutter-xs rounded bg-dark-surface-container-high border border-dark-primary-container/50 text-dark-primary font-label text-label-lg hover:bg-dark-primary-container hover:text-dark-on-primary-container cursor-pointer disabled:opacity-60 whitespace-nowrap"
                >
                  {githubLoading ? 'Syncing...' : 'Connect Repo'}
                </button>
              </div>
            </form>
          </div>

          {oauthStatus && !oauthStatus.configured && !githubUser && (
            <div className="p-gutter-sm rounded bg-dark-surface-container border border-dark-outline-variant/40 font-mono text-mono-sm text-dark-on-surface-variant flex flex-col gap-1">
              <span className="text-dark-secondary">
                OAuth App Setup (for private repos &amp; commits): register callback{' '}
                <span className="text-dark-on-surface">{oauthStatus.callbackUrl}</span> and configure{' '}
                <span className="text-dark-on-surface">GITHUB_CLIENT_ID</span> &amp;{' '}
                <span className="text-dark-on-surface">GITHUB_CLIENT_SECRET</span> in AI Studio Secrets.
              </span>
            </div>
          )}

          {githubError && (
            <div className="p-gutter-sm rounded bg-dark-error-container/30 border border-dark-error/40 font-mono text-mono-sm text-dark-error flex items-center justify-between gap-gutter-sm">
              <span>{githubError}</span>
              <button
                type="button"
                onClick={clearGitHubError}
                className="text-dark-on-surface-variant hover:text-dark-on-surface cursor-pointer shrink-0"
              >
                Dismiss
              </button>
            </div>
          )}

          {connectedRepo && (
            <div className="p-gutter-sm rounded bg-dark-surface-container border border-success/40 flex flex-wrap items-center justify-between gap-gutter-md font-mono text-mono-sm">
              <div className="flex flex-wrap items-center gap-gutter-md text-dark-on-surface">
                <span className="text-success">{connectedRepo.repo.fullName}</span>
                <span className="text-dark-secondary">Branch: {connectedRepo.repo.activeBranch}</span>
                <span>{connectedRepo.files.length} files indexed</span>
                <span>
                  {connectedRepo.repo.stars} stars · {connectedRepo.repo.openIssues} issues
                </span>
                {connectedRepo.repo.language && (
                  <span className="text-dark-primary">{connectedRepo.repo.language}</span>
                )}
              </div>
              <div className="flex items-center gap-gutter-md">
                {connectedRepo.repo.htmlUrl.startsWith('https://') && (
                  <a
                    href={connectedRepo.repo.htmlUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="text-dark-primary hover:underline"
                  >
                    View on GitHub
                  </a>
                )}
                <button
                  type="button"
                  onClick={() => void disconnectGitHub()}
                  className="text-dark-error hover:underline cursor-pointer"
                >
                  Disconnect
                </button>
              </div>
            </div>
          )}
        </section>

        <section className="lg:col-span-8 grid grid-cols-1 md:grid-cols-2 gap-gutter-md">
          {filtered.map((conn) => {
            const isSelected = conn.id === selected.id;
            return (
              <article
                key={conn.id}
                onClick={() => setActiveConnector(conn.id)}
                className={`p-gutter-lg rounded-md bg-dark-surface-container border flex flex-col gap-gutter-md cursor-pointer transition-colors ${
                  isSelected
                    ? 'star-selected border-dark-primary-container/60 bg-dark-surface-container-high/70'
                    : 'border-dark-outline-variant/40 hover:bg-dark-surface-container-high/40'
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="font-title text-title-md text-dark-on-surface">{conn.name}</span>
                  <span
                    className={`font-mono text-mono-sm ${
                      conn.status === 'Connected' ? 'text-success' : 'text-dark-on-surface-variant'
                    }`}
                  >
                    {conn.status}
                  </span>
                </div>
                <p className="font-body text-body-sm text-dark-on-surface-variant">
                  {conn.description}
                </p>
                <div className="flex items-center justify-between">
                  <span
                    className={`font-mono text-mono-sm ${
                      conn.status === 'Connected'
                        ? 'text-dark-secondary'
                        : 'text-dark-on-surface-variant'
                    }`}
                  >
                    {conn.permission}
                  </span>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      setActiveConnector(conn.id);
                    }}
                    className="px-gutter-sm py-gutter-xs rounded bg-dark-surface-container-high font-label text-label-sm text-dark-primary cursor-pointer"
                  >
                    {conn.status === 'Connected' ? 'Configure' : 'Connect'}
                  </button>
                </div>
              </article>
            );
          })}
        </section>

        {/* Tool Configuration Inspector */}
        <aside className="lg:col-span-4 rounded-md bg-dark-surface-container-low border border-dark-outline-variant/40 p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-headline text-headline-md text-dark-primary">{selected.name}</h2>
          <p className="font-body text-body-sm text-dark-on-surface-variant">
            Last used {selected.lastUsed} · Health: {selected.health}
          </p>
          <div className="flex flex-col gap-gutter-sm">
            <label className="flex items-center justify-between p-gutter-sm rounded bg-dark-surface-container border border-dark-outline-variant/30 cursor-pointer">
              <span className="font-label text-label-lg text-dark-on-surface">
                Enable Connector
              </span>
              <input
                type="checkbox"
                checked={enabled}
                onChange={(e) => setEnabled(e.target.checked)}
                className="rounded bg-dark-surface-container-high text-dark-primary-container"
              />
            </label>
            <label className="flex items-center justify-between p-gutter-sm rounded bg-dark-surface-container border border-dark-outline-variant/30 cursor-pointer">
              <span className="font-label text-label-lg text-dark-on-surface">
                Require Approval on Write
              </span>
              <input
                type="checkbox"
                checked={requireWriteApproval}
                onChange={(e) => setRequireWriteApproval(e.target.checked)}
                className="rounded bg-dark-surface-container-high text-dark-primary-container"
              />
            </label>
          </div>
          <button
            type="button"
            onClick={() => {
              updateConnectorPolicy(selected.id, enabled, requireWriteApproval);
              setSavedMsg(true);
              window.setTimeout(() => setSavedMsg(false), 1800);
            }}
            className="w-full py-gutter-sm rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-lg cursor-pointer hover:bg-dark-primary hover:text-dark-on-primary transition-colors"
          >
            {savedMsg ? 'Policy Saved' : 'Save Connector Policy'}
          </button>
        </aside>
      </main>
    </div>
  );
}
