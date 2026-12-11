'use client';

import { useEffect, useState } from 'react';
import { apiGet, EmailPreview as Preview } from '@/lib/api';

export interface PreviewTarget {
  flow: string;
  step: number;
  title: string;
  campaign?: string;
}

export default function EmailPreview({ target, onClose }: { target: PreviewTarget; onClose: () => void }) {
  const [preview, setPreview] = useState<Preview | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    const q = target.campaign ? `?campaign=${encodeURIComponent(target.campaign)}` : '';
    apiGet<Preview>(`/api/flows/${target.flow}/preview/${target.step}${q}`)
      .then(setPreview)
      .catch((e) => setError((e as Error).message));
  }, [target]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-stone-900/50 p-4" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`Email preview: ${target.title}`}
        className="flex max-h-[92vh] w-full max-w-2xl flex-col overflow-hidden rounded-xl bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4 border-b border-stone-200 px-5 py-4">
          <div className="min-w-0">
            <div className="text-xs font-medium uppercase tracking-wide text-stone-500">{target.title}</div>
            <div className="mt-1 truncate text-base font-semibold text-stone-900">{preview?.subject ?? '…'}</div>
            {preview?.preheader && <div className="truncate text-sm text-stone-500">{preview.preheader}</div>}
          </div>
          <button
            onClick={onClose}
            className="rounded-md px-2 py-1 text-stone-500 hover:bg-stone-100 hover:text-stone-900"
            aria-label="Close"
          >
            ✕
          </button>
        </div>
        <div className="min-h-0 flex-1 bg-stone-100">
          {error && <div className="p-6 text-sm text-red-700">{error}</div>}
          {preview && (
            // The email is rendered in a sandbox with scripts disabled.
            <iframe title="Email preview" sandbox="" srcDoc={preview.html} className="h-[70vh] w-full border-0" />
          )}
        </div>
        <div className="border-t border-stone-200 px-5 py-2 text-xs text-stone-500">
          Shown with sample data. Real emails use the customer&apos;s name, items and tracked links.
        </div>
      </div>
    </div>
  );
}
