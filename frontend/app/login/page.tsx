'use client';

import { FormEvent, useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { demoLogin, getAuthConfig, login } from '@/lib/api';

export default function LoginPage() {
  const router = useRouter();
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [demo, setDemo] = useState(false);
  const [storeName, setStoreName] = useState('');

  const enterDemo = useCallback(async () => {
    setSubmitting(true);
    setError('');
    try {
      await demoLogin();
      router.replace('/');
    } catch {
      setError('Could not start the demo');
      setSubmitting(false);
    }
  }, [router]);

  useEffect(() => {
    getAuthConfig().then((c) => {
      setDemo(c.demo_mode);
      setStoreName(c.store_name);
      // Portfolio links can point straight into the demo: /login?demo=1
      if (c.demo_mode && new URLSearchParams(window.location.search).has('demo')) enterDemo();
    });
  }, [enterDemo]);

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError('');
    try {
      await login(password);
      router.replace('/');
    } catch (err) {
      setError((err as Error).message);
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-stone-50 p-4">
      <div className="w-full max-w-sm">
        <div className="mb-6 text-center">
          <div className="text-xs font-medium uppercase tracking-[0.2em] text-rose-700">Automations</div>
          <h1 className="mt-1 text-2xl font-semibold text-stone-900">{storeName || 'Sign in'}</h1>
        </div>

        {demo && (
          <div className="mb-4 rounded-xl border border-rose-200 bg-white p-6 text-center">
            <p className="text-sm text-stone-600">
              Explore a working demo: a boutique with five months of simulated shoppers, carts and orders, run through
              the real automation engine.
            </p>
            <button
              onClick={enterDemo}
              disabled={submitting}
              className="mt-4 w-full rounded-lg bg-stone-900 py-2.5 text-sm font-semibold text-white transition hover:bg-stone-700 disabled:opacity-60"
            >
              {submitting ? 'Opening…' : 'Try the live demo'}
            </button>
          </div>
        )}

        <form onSubmit={onSubmit} className="rounded-xl border border-stone-200 bg-white p-6">
          <label htmlFor="password" className="mb-1 block text-sm font-medium text-stone-700">
            {demo ? 'Owner sign-in' : 'Password'}
          </label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            autoFocus={!demo}
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="w-full rounded-lg border border-stone-300 px-3 py-2 text-stone-900 focus:outline-none focus:ring-2 focus:ring-stone-400"
          />
          {error && <p className="mt-3 text-sm text-red-700">{error}</p>}
          <button
            type="submit"
            disabled={submitting}
            className="mt-4 w-full rounded-lg border border-stone-300 py-2 text-sm font-semibold text-stone-800 transition hover:bg-stone-50 disabled:opacity-60"
          >
            Sign in
          </button>
        </form>
      </div>
    </div>
  );
}
