import { useEffect, useState } from 'react';
import { useUltron } from '../store/ultronStore';

export function WorkflowsScreen() {
  const {
    state,
    setWorkflowStatus,
    setActiveWorkflowNode,
    updateWorkflowNode,
    connectedRepo,
    setScreen,
  } = useUltron();

  const selectedNode =
    state.workflowNodes.find((n) => n.id === state.activeWorkflowNodeId) ||
    state.workflowNodes[0];

  const [nodeName, setNodeName] = useState(selectedNode.title);
  const [timeoutMs, setTimeoutMs] = useState(selectedNode.timeoutMs);
  const [savedToast, setSavedToast] = useState(false);

  useEffect(() => {
    setNodeName(selectedNode.title);
    setTimeoutMs(selectedNode.timeoutMs);
  }, [selectedNode.id, selectedNode.title, selectedNode.timeoutMs]);

  const statusTone =
    state.workflowStatus === 'Completed' || state.workflowStatus === 'Running'
      ? 'border-success/40 text-success'
      : state.workflowStatus === 'Permission Denied' || state.workflowStatus === 'Stopped'
        ? 'border-dark-error/40 text-dark-error'
        : 'border-warning/40 text-warning';

  const nodeKindColor = (kind: string) => {
    if (kind === 'TRIGGER') return 'text-dark-primary border-dark-primary-container/60';
    if (kind === 'ACTION') return 'text-dark-secondary border-dark-secondary-container/60';
    if (kind === 'CONDITION') return 'text-dark-tertiary border-dark-tertiary/60';
    return 'text-warning border-warning/60';
  };

  return (
    <div className="relative z-10 flex-1 flex flex-col min-w-0">
      <header className="sticky top-0 z-20 bg-dark-surface-container-low/90 border-b border-dark-outline-variant/40 pl-12 pr-gutter-xl lg:pl-gutter-xl py-gutter-md flex flex-wrap items-center justify-between gap-gutter-md">
        <div className="flex items-center gap-gutter-md">
          <h1 className="font-headline text-headline-md text-dark-on-surface">
            Workflows · Repo Dependency Audit
          </h1>
          <span
            className={`px-gutter-sm py-gutter-xs rounded-full bg-dark-surface-container border font-mono text-mono-sm ${statusTone}`}
          >
            {state.workflowStatus}
          </span>
        </div>
        <div className="flex items-center gap-gutter-sm">
          <button
            type="button"
            onClick={() => setWorkflowStatus('Running', false)}
            className="px-gutter-md py-gutter-xs rounded bg-dark-primary-container text-dark-on-primary-container font-label text-label-lg cursor-pointer"
          >
            Run
          </button>
          <button
            type="button"
            onClick={() => setWorkflowStatus('Paused')}
            className="px-gutter-md py-gutter-xs rounded bg-dark-surface-container-high border border-dark-outline-variant/50 text-dark-on-surface font-label text-label-lg cursor-pointer"
          >
            Pause
          </button>
          <button
            type="button"
            onClick={() => setWorkflowStatus('Stopped')}
            className="px-gutter-md py-gutter-xs rounded bg-dark-surface-container-high border border-dark-error/40 text-dark-error font-label text-label-lg cursor-pointer"
          >
            Stop
          </button>
        </div>
      </header>

      <main className="flex-1 p-gutter-xl grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
        {/* Visual Node Canvas */}
        <section className="lg:col-span-8 rounded-lg bg-dark-surface-container-lowest border border-dark-outline-variant/50 p-gutter-xl flex flex-col justify-between gap-gutter-lg">
          {state.workflowBannerVisible && (
            <div className="p-gutter-md rounded-md bg-dark-surface-container border border-warning/50 flex flex-wrap items-center justify-between gap-gutter-md">
              <div className="flex flex-col">
                <span className="font-title text-title-md text-warning">
                  Approval Checkpoint · Node 03
                </span>
                <span className="font-body text-body-sm text-dark-on-surface-variant">
                  Allow workflow to write dependency report to /docs/audit.md?
                </span>
              </div>
              <div className="flex items-center gap-gutter-sm">
                <button
                  type="button"
                  onClick={() => setWorkflowStatus('Completed', true)}
                  className="px-gutter-md py-gutter-xs rounded bg-success text-on-success font-label text-label-lg cursor-pointer"
                >
                  Approve
                </button>
                <button
                  type="button"
                  onClick={() => setWorkflowStatus('Permission Denied', true)}
                  className="px-gutter-md py-gutter-xs rounded bg-dark-surface-container-high border border-dark-error/40 text-dark-error font-label text-label-lg cursor-pointer"
                >
                  Deny
                </button>
              </div>
            </div>
          )}

          {/* Node Graph */}
          <div className="grid grid-cols-1 md:grid-cols-4 gap-gutter-md items-center">
            {state.workflowNodes.map((node) => {
              const selected = node.id === selectedNode.id;
              return (
                <button
                  key={node.id}
                  type="button"
                  onClick={() => setActiveWorkflowNode(node.id)}
                  className={`text-left p-gutter-md rounded-md bg-dark-surface-container border flex flex-col gap-gutter-xs cursor-pointer transition-colors ${nodeKindColor(
                    node.kind
                  )} ${selected ? 'star-selected bg-dark-surface-container-high' : ''}`}
                >
                  <span className="font-mono text-mono-sm">{node.kind}</span>
                  <span className="font-title text-title-md text-dark-on-surface">{node.title}</span>
                </button>
              );
            })}
          </div>

          {/* GitHub Actions Workflows & Recent Runs from connected Ultron repo */}
          <div className="p-gutter-md rounded bg-dark-surface-container-low border border-dark-outline-variant/40 flex flex-col gap-gutter-sm">
            <div className="flex items-center justify-between">
              <span className="font-title text-title-md text-dark-on-surface">
                {connectedRepo
                  ? `GitHub Actions · ${connectedRepo.repo.fullName}`
                  : 'GitHub Actions Integration'}
              </span>
              {!connectedRepo && (
                <button
                  type="button"
                  onClick={() => setScreen('tools-connectors')}
                  className="font-label text-label-sm text-dark-primary hover:underline cursor-pointer"
                >
                  Connect Ultron Repo
                </button>
              )}
            </div>

            {connectedRepo ? (
              connectedRepo.workflows.length > 0 || connectedRepo.workflowRuns.length > 0 ? (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-sm font-mono text-mono-sm">
                  {connectedRepo.workflows.map((wf) => (
                    <div
                      key={wf.id}
                      className="p-gutter-sm rounded bg-dark-surface-container border border-dark-outline-variant/30 flex items-center justify-between gap-gutter-sm"
                    >
                      <div className="flex flex-col min-w-0">
                        <span className="text-dark-on-surface truncate">{wf.name}</span>
                        <span className="text-dark-on-surface-variant truncate">{wf.path}</span>
                      </div>
                      <span className="text-dark-secondary shrink-0">{wf.state}</span>
                    </div>
                  ))}
                  {connectedRepo.workflowRuns.map((run) => (
                    <div
                      key={run.id}
                      className="p-gutter-sm rounded bg-dark-surface-container border border-dark-outline-variant/30 flex items-center justify-between gap-gutter-sm"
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
                  ))}
                </div>
              ) : (
                <span className="font-mono text-mono-sm text-dark-on-surface-variant">
                  No GitHub Actions workflow files found in {connectedRepo.repo.fullName}.
                </span>
              )
            ) : (
              <span className="font-body text-body-sm text-dark-on-surface-variant">
                Connect your GitHub Ultron repository to view live GitHub Actions workflows and recent CI runs here.
              </span>
            )}
          </div>

          <div className="p-gutter-md rounded bg-dark-surface-container-low border border-dark-outline-variant/40 flex flex-wrap items-center justify-between gap-gutter-sm">
            <span className="font-body text-body-sm text-dark-on-surface-variant">
              Recovery Policy: Retry 2x with exponential backoff, pause on permission denial.
            </span>
            <span className="font-mono text-mono-sm text-dark-secondary">Last run: 08:59 AM</span>
          </div>
        </section>

        {/* Node Inspector */}
        <aside className="lg:col-span-4 rounded-md bg-dark-surface-container-low border border-dark-outline-variant/40 p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-headline text-headline-md text-dark-primary">
            {selectedNode.detail}
          </h2>
          <label className="flex flex-col gap-gutter-xs">
            <span className="font-label text-label-sm text-dark-on-surface-variant">Node Name</span>
            <input
              type="text"
              value={nodeName}
              onChange={(e) => setNodeName(e.target.value)}
              className="rounded px-gutter-sm py-gutter-xs bg-dark-surface-container border border-dark-outline-variant/50 text-body-sm text-dark-on-surface focus:outline-none"
            />
          </label>
          <label className="flex flex-col gap-gutter-xs">
            <span className="font-label text-label-sm text-dark-on-surface-variant">
              Timeout (ms)
            </span>
            <input
              type="text"
              value={timeoutMs}
              onChange={(e) => setTimeoutMs(e.target.value)}
              className="rounded px-gutter-sm py-gutter-xs bg-dark-surface-container border border-dark-outline-variant/50 font-mono text-mono-sm text-dark-on-surface focus:outline-none tabular-nums"
            />
          </label>
          <button
            type="button"
            onClick={() => {
              updateWorkflowNode(selectedNode.id, nodeName, timeoutMs);
              setSavedToast(true);
              window.setTimeout(() => setSavedToast(false), 1800);
            }}
            className="w-full py-gutter-sm rounded bg-dark-surface-container-high border border-dark-primary-container/50 text-dark-primary font-label text-label-lg cursor-pointer hover:bg-dark-primary-container"
          >
            {savedToast ? 'Node Updated' : 'Update Node'}
          </button>
        </aside>
      </main>
    </div>
  );
}
