'use client';

import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { useApp } from '@/components/AppShell';
import { apiGet, UnauthorizedError } from './api';

/** Fetch from the API, refetching when the app asks for a refresh and every minute. */
export function useData<T>(path: string) {
  const router = useRouter();
  const { refreshKey } = useApp();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let cancelled = false;
    const load = () =>
      apiGet<T>(path)
        .then((d) => {
          if (!cancelled) {
            setData(d);
            setError('');
          }
        })
        .catch((err) => {
          if (err instanceof UnauthorizedError) router.replace('/login');
          else if (!cancelled) setError((err as Error).message);
        });
    load();
    const timer = window.setInterval(load, 60_000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [path, refreshKey, router]);

  return { data, error, setData };
}
