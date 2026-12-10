import { useEffect, useRef, useState } from 'react';
import { useUltron } from '../store/ultronStore';
import type { ScreenId } from '../types/ultron';

interface QuickNavItem {
  id: ScreenId;
  label: string;
  icon: string;
}

const QUICK_NAV_ITEMS: QuickNavItem[] = [
  { id: 'command-center', label: 'Command Center', icon: 'orbit' },
  { id: 'ai-chat', label: 'AI Chat', icon: 'chat_bubble' },
  { id: 'voice-assistant', label: 'Voice Assistant', icon: 'graphic_eq' },
  { id: 'developer-studio', label: 'Developer Studio', icon: 'terminal' },
  { id: 'workflows', label: 'Workflows', icon: 'account_tree' },
  { id: 'tools-connectors', label: 'Tools & Connectors', icon: 'extension' },
  { id: 'knowledge-memory', label: 'Knowledge & Memory', icon: 'psychology' },
  { id: 'file-intelligence', label: 'File Intelligence', icon: 'folder_open' },
  { id: 'screen-vision', label: 'Screen Vision', icon: 'screenshot_monitor' },
  { id: 'activity-history', label: 'Activity History', icon: 'history' },
  { id: 'security-center', label: 'Security Center', icon: 'shield_lock' },
  { id: 'settings', label: 'Settings', icon: 'settings' },
  { id: 'boot', label: '3D Boot & Core', icon: 'deployed_code' },
];

export function QuickNavPanel() {
  const { screen, setScreen } = useUltron();
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    const onPointerDown = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('mousedown', onPointerDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('mousedown', onPointerDown);
    };
  }, []);

  return (
    <div ref={containerRef} className="relative inline-flex flex-col items-start z-50">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        aria-expanded={open}
        aria-haspopup="menu"
        aria-label={open ? 'Shrink navigation panel' : 'Open navigation panel'}
        title="Pages & Modules"
        className={`w-5 h-5 inline-flex items-center justify-center rounded-sm bg-transparent border-0 transition-colors duration-200 cursor-pointer ${
          open
            ? 'text-dark-primary'
            : 'text-dark-on-surface-variant hover:text-dark-primary'
        }`}
      >
        <span className="material-symbols-outlined text-[15px] leading-none" aria-hidden="true">
          more_vert
        </span>
      </button>

      <div
        role="menu"
        aria-label="ULTRON Modules"
        className={`absolute left-0 top-full mt-1 w-52 rounded-md bg-dark-surface border border-dark-outline-variant/40 shadow-2xl overflow-visible origin-top-left transition-all duration-250 ease-out ${
          open
            ? 'max-h-[600px] opacity-100 scale-100 translate-y-0 pointer-events-auto'
            : 'max-h-0 opacity-0 scale-95 -translate-y-1 pointer-events-none overflow-hidden'
        }`}
      >
        <div className="p-1 flex flex-col gap-0.5 bg-dark-surface rounded-md">
          {QUICK_NAV_ITEMS.map((item) => {
            const active = screen === item.id;
            return (
              <button
                key={item.id}
                type="button"
                role="menuitem"
                onClick={() => {
                  setScreen(item.id);
                  setOpen(false);
                }}
                className={`flex items-center gap-2 px-2 py-1 rounded text-left cursor-pointer transition-colors ${
                  active
                    ? 'bg-dark-surface-container-high text-dark-primary border border-dark-primary/40'
                    : 'bg-dark-surface text-dark-on-surface hover:bg-dark-surface-container hover:text-dark-primary'
                }`}
              >
                <span className="material-symbols-outlined text-[14px] shrink-0" aria-hidden="true">
                  {item.icon}
                </span>
                <span className="font-label text-label-sm whitespace-nowrap">{item.label}</span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}
