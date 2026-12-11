'use client';

import { useState } from 'react';
import EmailPreview, { PreviewTarget } from '@/components/EmailPreview';
import { Badge, Card, ErrorNote, Loading, PageHeader } from '@/components/ui';
import { SeasonalCampaign } from '@/lib/api';
import { money, number } from '@/lib/format';
import { useData } from '@/lib/useData';

function dateLabel(iso: string) {
  return new Date(`${iso}T12:00:00`).toLocaleDateString('en-CA', {
    weekday: 'short',
    month: 'long',
    day: 'numeric',
    year: 'numeric',
  });
}

export default function CampaignsPage() {
  const { data, error } = useData<SeasonalCampaign[]>('/api/seasonal');
  const [preview, setPreview] = useState<PreviewTarget | null>(null);

  return (
    <>
      <PageHeader
        title="Seasonal campaigns"
        subtitle="Each campaign goes out once a year on its date (Easter's moves with the calendar) to every customer who can be emailed."
      />
      {error && <ErrorNote message={error} />}
      {!data ? (
        <Loading />
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {data.map((c) => (
            <Card key={`${c.key}-${c.date}`} className="flex flex-col p-5">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="text-xs font-medium uppercase tracking-wide text-stone-500">{dateLabel(c.date)}</div>
                  <h2 className="mt-1 text-lg font-semibold text-stone-900">{c.name}</h2>
                </div>
                {c.status === 'sent' ? (
                  <Badge tone="good">Sent</Badge>
                ) : c.status === 'sending' ? (
                  <Badge tone="warn">Sending now</Badge>
                ) : (
                  <Badge tone="info">In {c.days_until} days</Badge>
                )}
              </div>
              <p className="mt-2 text-sm text-stone-600">“{c.subject}”</p>
              {c.status !== 'scheduled' ? (
                <dl className="mt-4 grid grid-cols-3 gap-3 border-t border-stone-100 pt-4">
                  <div>
                    <dt className="text-xs text-stone-500">Sent to</dt>
                    <dd className="text-sm font-semibold tabular-nums text-stone-900">{number(c.sent)}</dd>
                  </div>
                  <div>
                    <dt className="text-xs text-stone-500">Clicked</dt>
                    <dd className="text-sm font-semibold tabular-nums text-stone-900">
                      {c.sent ? `${((100 * c.clicked) / c.sent).toFixed(1)}%` : '—'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs text-stone-500">Revenue</dt>
                    <dd className="text-sm font-semibold tabular-nums text-stone-900">{money(c.revenue)}</dd>
                  </div>
                </dl>
              ) : (
                <p className="mt-4 border-t border-stone-100 pt-4 text-xs text-stone-500">
                  Scheduled automatically. Nothing to do: it will go to every eligible customer on the day.
                </p>
              )}
              <button
                onClick={() =>
                  setPreview({ flow: 'seasonal', step: 1, campaign: c.key, title: `Seasonal · ${c.name}` })
                }
                className="mt-4 self-start text-sm font-medium text-stone-700 hover:text-stone-900"
              >
                Preview email →
              </button>
            </Card>
          ))}
        </div>
      )}
      {preview && <EmailPreview target={preview} onClose={() => setPreview(null)} />}
    </>
  );
}
