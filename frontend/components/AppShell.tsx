'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { createContext, ReactNode, useCallback, useContext, useEffect, useState } from 'react';
import { clearToken, getAuthConfig, getToken } from '@/lib/api';
import DemoPanel from './DemoPanel';

interface AppState {
  refreshKey: number;
  refresh: () => void;
  notify: (message: string) => void;
  demoMode: boolean;
  storeName: string;
}

const AppContext = createContext<AppState>({
  refreshKey: 0,
  refresh: () => {},
  notify: () => {},
  demoMode: false,
  storeName: '',
});

export const useApp = () => useContext(AppContext);

const NAV = [
  { href: '/', label: 'Overview' },
  { href: '/flows', label: 'Flows' },
  { href: '/campaigns', label: 'Seasonal campaigns' },
  { href: '/carts', label: 'Abandoned carts' },
  { href: '/customers', label: 'Customers' },
];

export default function AppShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [ready, setReady] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const [toast, setToast] = useState<string | null>(null);
  const [config, setConfig] = useState({ demo_mode: false, store_name: '' });

  useEffect(() => {
    if (!getToken()) {
      router.replace('/login');
      return;
    }
    getAuthConfig().then((c) => {
      setConfig(c);
      setReady(true);
    });
  }, [router]);

  const refresh = useCallback(() => setRefreshKey((k) => k + 1), []);
  const notify = useCallback((message: string) => {
    setToast(message);
    window.setTimeout(() => setToast((t) => (t === message ? null : t)), 4500);
  }, []);

  if (!ready) return null;

  const signOut = () => {
    clearToken();
    router.replace('/login');
  };

  return (
    <AppContext.Provider
      value={{ refreshKey, refresh, notify, demoMode: config.demo_mode, storeName: config.store_name }}
    >
      <div className="min-h-screen bg-stone-50 lg:flex">
        <aside className="border-b border-stone-200 bg-white lg:sticky lg:top-0 lg:h-screen lg:w-60 lg:shrink-0 lg:border-b-0 lg:border-r">
          <div className="flex items-center justify-between px-5 py-5 lg:block">
            <div>
              <div className="text-xs font-medium uppercase tracking-[0.2em] text-rose-700">Automations</div>
              <div className="mt-1 text-base font-semibold text-stone-900">{config.store_name}</div>
            </div>
            <button onClick={signOut} className="text-sm text-stone-500 hover:text-stone-900 lg:hidden">
              Sign out
            </button>
          </div>
          <nav className="flex gap-1 overflow-x-auto px-3 pb-3 lg:flex-col lg:pb-0">
            {NAV.map((item) => {
              const active = item.href === '/' ? pathname === '/' : pathname.startsWith(item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`whitespace-nowrap rounded-lg px-3 py-2 text-sm transition ${
                    active
                      ? 'bg-stone-900 font-medium text-white'
                      : 'text-stone-600 hover:bg-stone-100 hover:text-stone-900'
                  }`}
                >
                  {item.label}
                </Link>
              );
            })}
          </nav>
          <div className="hidden px-5 py-6 lg:absolute lg:bottom-0 lg:block">
            <button onClick={signOut} className="text-sm text-stone-500 hover:text-stone-900">
              Sign out
            </button>
          </div>
        </aside>

        <main className="min-w-0 flex-1 px-4 py-6 sm:px-8 lg:py-8">
          {config.demo_mode && <DemoPanel />}
          <div className="mx-auto max-w-6xl">{children}</div>
        </main>
      </div>

      {toast && (
        <div
          role="status"
          className="fixed bottom-6 right-6 z-50 max-w-sm rounded-lg bg-stone-900 px-4 py-3 text-sm text-white shadow-lg"
        >
          {toast}
        </div>
      )}
    </AppContext.Provider>
  );
}
