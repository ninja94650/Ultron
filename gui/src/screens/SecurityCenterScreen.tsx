import { useState } from 'react';
import { useUltron } from '../store/ultronStore';

export function SecurityCenterScreen() {
  const { state, resolveSecurityRequest, emergencyRevokeAll } = useUltron();
  const [statusBanner, setStatusBanner] = useState<string | null>(null);

  const pendingRequests = state.securityRequests.filter((r) => r.status === 'pending');

  return (
    <div className="relative z-10 flex-1 flex flex-col min-w-0">
      <header className="sticky top-0 z-20 bg-dark-surface-container-low/90 border-b border-dark-outline-variant/40 pl-12 pr-gutter-xl lg:pl-gutter-xl py-gutter-md flex flex-wrap items-center justify-between gap-gutter-md">
        <h1 className="font-headline text-headline-md text-dark-on-surface">Security Center</h1>
        <button
          type="button"
          onClick={() => {
            emergencyRevokeAll();
            setStatusBanner('Emergency Revoke executed. All connectors & pending tokens halted.');
          }}
          className="px-gutter-lg py-gutter-sm rounded bg-dark-error-container text-dark-on-error-container font-label text-label-lg cursor-pointer whitespace-nowrap"
        >
          Emergency Revoke All
        </button>
      </header>

      <main className="flex-1 p-gutter-xl grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg items-start">
        <section className="lg:col-span-7 flex flex-col gap-gutter-lg">
          <div className="rounded-md bg-dark-surface-container-low border border-warning/40 p-gutter-lg flex flex-col gap-gutter-md">
            <h2 className="font-headline text-headline-md text-warning">
              Pending Approval Requests
            </h2>

            {pendingRequests.map((req) => (
              <div
                key={req.id}
                className="p-gutter-md rounded bg-dark-surface-container border border-dark-outline-variant/40 flex flex-wrap items-center justify-between gap-gutter-md"
              >
                <div className="flex flex-col">
                  <span className="font-title text-title-md text-dark-on-surface">{req.action}</span>
                  <span className="font-mono text-mono-sm text-dark-on-surface-variant">
                    {req.requester}
                  </span>
                </div>
                <div className="flex items-center gap-gutter-sm">
                  <button
                    type="button"
                    onClick={() => {
                      resolveSecurityRequest(req.id, 'approved');
                      setStatusBanner('Request approved.');
                    }}
                    className="px-gutter-md py-gutter-xs rounded bg-success text-on-success font-label text-label-sm cursor-pointer"
                  >
                    Approve
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      resolveSecurityRequest(req.id, 'denied');
                      setStatusBanner('Request denied and logged.');
                    }}
                    className="px-gutter-md py-gutter-xs rounded bg-dark-surface-container-high border border-dark-error/40 text-dark-error font-label text-label-sm cursor-pointer"
                  >
                    Deny
                  </button>
                </div>
              </div>
            ))}

            {pendingRequests.length === 0 && !statusBanner && (
              <p className="font-mono text-mono-sm text-dark-on-surface-variant">
                No pending approval requests.
              </p>
            )}

            {statusBanner && (
              <p className="font-mono text-mono-sm text-dark-secondary">{statusBanner}</p>
            )}
          </div>

          <div className="rounded-md bg-dark-surface-container-low border border-dark-outline-variant/40 p-gutter-lg flex flex-col gap-gutter-md">
            <h2 className="font-headline text-headline-md text-dark-on-surface">
              Device &amp; Network Permissions
            </h2>
            <div className="flex flex-col gap-gutter-sm">
              <div className="p-gutter-sm rounded bg-dark-surface-container flex items-center justify-between">
                <span className="font-label text-label-lg text-dark-on-surface">
                  Microphone Access
                </span>
                <span className="font-mono text-mono-sm text-success">
                  Granted (Push-to-Talk)
                </span>
              </div>
              <div className="p-gutter-sm rounded bg-dark-surface-container flex items-center justify-between">
                <span className="font-label text-label-lg text-dark-on-surface">
                  Screen Capture
                </span>
                <span className="font-mono text-mono-sm text-dark-primary">
                  Explicit Trigger Only
                </span>
              </div>
              <div className="p-gutter-sm rounded bg-dark-surface-container flex items-center justify-between">
                <span className="font-label text-label-lg text-dark-on-surface">
                  Outbound Network
                </span>
                <span className="font-mono text-mono-sm text-dark-tertiary">
                  {state.settings.localFirstPrivacy
                    ? 'Blocked (Local-First)'
                    : 'Supervised Bridge'}
                </span>
              </div>
            </div>
          </div>
        </section>

        <aside className="lg:col-span-5 rounded-md bg-dark-surface-container-low border border-dark-outline-variant/40 p-gutter-lg flex flex-col gap-gutter-md">
          <h2 className="font-headline text-headline-md text-dark-on-surface">
            Data Storage &amp; Audit
          </h2>
          <div className="p-gutter-md rounded bg-dark-surface-container border border-dark-outline-variant/30 flex flex-col gap-gutter-xs">
            <span className="font-title text-title-md text-dark-on-surface">
              Encrypted Local Vault
            </span>
            <span className="font-mono text-mono-sm text-success tabular-nums">
              AES-256-GCM · 142 MB used
            </span>
          </div>
        </aside>
      </main>
    </div>
  );
}
