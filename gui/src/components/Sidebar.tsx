import { useUltron } from '../store/ultronStore';
import type { ScreenId } from '../types/ultron';
import { QuickNavPanel } from './QuickNavPanel';
import { UltronLogo } from './UltronLogo';

interface NavItem {
  id: ScreenId;
  label: string;
  icon: string;
  badge?: string;
}

const NAV_ITEMS: NavItem[] = [
  { id: 'command-center', label: 'Command Center', icon: 'orbit' },
  { id: 'ai-chat', label: 'AI Chat', icon: 'chat_bubble' },
  { id: 'voice-assistant', label: 'Voice Assistant', icon: 'graphic_eq' },
  { id: 'developer-studio', label: 'Developer Studio', icon: 'terminal', badge: 'New' },
  { id: 'workflows', label: 'Workflows', icon: 'account_tree' },
  { id: 'tools-connectors', label: 'Tools & Connectors', icon: 'extension' },
  { id: 'knowledge-memory', label: 'Knowledge & Memory', icon: 'psychology' },
  { id: 'file-intelligence', label: 'File Intelligence', icon: 'folder_open' },
  { id: 'screen-vision', label: 'Screen Vision', icon: 'screenshot_monitor' },
  { id: 'activity-history', label: 'Activity History', icon: 'history' },
  { id: 'security-center', label: 'Security Center', icon: 'shield_lock' },
  { id: 'settings', label: 'Settings', icon: 'settings' },
];

export function Sidebar() {
  const { screen, setScreen, sidebarCollapsed, setSidebarCollapsed } = useUltron();

  const isStudio = screen === 'developer-studio';

  return (
    <>
      {/* Sleek 3-dots smooth shrinkable panel on smaller/split viewports */}
      <div className="lg:hidden fixed top-5 left-3 z-40">
        <QuickNavPanel />
      </div>

      {/* Original Desktop persistent sidebar */}
      <aside
        id="ultron-sidebar"
        className={`hidden lg:flex relative z-10 ${
          sidebarCollapsed ? 'w-20' : 'w-60'
        } shrink-0 min-h-screen bg-dark-surface-container-low/70 flex-col justify-between p-gutter-md transition-[width] duration-150`}
      >
        <div className="flex flex-col gap-gutter-lg">
          <div className="flex items-center justify-between gap-gutter-sm px-gutter-xs">
            <button
              type="button"
              onClick={() => setScreen('boot')}
              className="flex items-center gap-gutter-sm text-left cursor-pointer group"
              title="Return to 3D Boot & Bot Core"
            >
              <UltronLogo />
              {!sidebarCollapsed && (
                <div className="flex flex-col">
                  <span className="font-headline text-title-md text-dark-on-surface tracking-tight group-hover:text-dark-primary">
                    ULTRON
                  </span>
                  <span className="font-mono text-mono-sm text-dark-primary whitespace-nowrap">
                    {isStudio ? 'ONLINE PROTOTYPE' : 'LOCAL OS · v2.4'}
                  </span>
                </div>
              )}
            </button>

            <button
              type="button"
              onClick={() => setSidebarCollapsed(!sidebarCollapsed)}
              aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              className="flex w-7 h-7 rounded bg-dark-surface-container hover:bg-dark-surface-container-high text-dark-on-surface-variant items-center justify-center cursor-pointer shrink-0"
            >
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                {sidebarCollapsed ? 'chevron_right' : 'chevron_left'}
              </span>
            </button>
          </div>

          <nav aria-label="Primary navigation" className="flex flex-col gap-gutter-xs">
            {NAV_ITEMS.map((item) => {
              const active = screen === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  aria-current={active ? 'page' : undefined}
                  onClick={() => setScreen(item.id)}
                  title={sidebarCollapsed ? item.label : undefined}
                  className={`flex items-center justify-between gap-gutter-xs px-gutter-sm py-gutter-sm rounded cursor-pointer text-left transition-colors ${
                    active
                      ? 'bg-dark-surface-container-high text-dark-primary border border-dark-primary-container/40'
                      : 'text-dark-on-surface-variant hover:text-dark-on-surface hover:bg-dark-surface-container'
                  }`}
                >
                  <span className="flex items-center gap-gutter-sm min-w-0">
                    <span className="material-symbols-outlined text-[18px] shrink-0" aria-hidden="true">
                      {item.icon}
                    </span>
                    {!sidebarCollapsed && (
                      <span className="font-label text-label-lg whitespace-nowrap truncate">
                        {item.label}
                      </span>
                    )}
                  </span>
                  {item.badge && !sidebarCollapsed && (
                    <span className="px-gutter-xs py-0.5 rounded bg-dark-primary-container text-dark-on-primary-container font-mono text-mono-sm shrink-0">
                      {item.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        </div>

        {!sidebarCollapsed && (
          <div className="p-gutter-sm rounded bg-dark-surface-container border border-dark-outline-variant/40 flex items-center gap-gutter-sm mt-gutter-md">
            <span
              className="material-symbols-outlined text-[18px] text-dark-tertiary shrink-0"
              aria-hidden="true"
            >
              {isStudio ? 'verified_user' : 'smartphone'}
            </span>
            <div className="flex flex-col min-w-0">
              <span className="font-label text-label-sm text-dark-on-surface truncate">
                {isStudio ? 'IPC Sandbox' : 'Phone Companion'}
              </span>
              <span
                className={`font-mono text-mono-sm truncate ${
                  isStudio ? 'text-success' : 'text-dark-on-surface-variant'
                }`}
              >
                {isStudio ? 'Zero-Trust · ₹0' : 'Standby · Encrypted'}
              </span>
            </div>
          </div>
        )}
      </aside>
    </>
  );
}
