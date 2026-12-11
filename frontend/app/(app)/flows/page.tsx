'use client';

import { useState } from 'react';
import { useApp } from '@/components/AppShell';
import EmailPreview, { PreviewTarget } from '@/components/EmailPreview';
import { Badge, Card, ErrorNote, Loading, PageHeader, Swatch, Toggle } from '@/components/ui';
import { apiPost, Flow } from '@/lib/api';
import { FLOW_COLORS, money, number } from '@/lib/format';
import { useData } from '@/lib/useData';

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-xs text-stone-500">{label}</div>
      <div className="text-sm font-semibold tabular-nums text-stone-900">{value}</div>
    </div>
  );
}

function FlowCard({
  flow,
  onToggle,
  onPreview,
}: {
  flow: Flow;
  onToggle: (v: boolean) => void;
  onPreview: (t: PreviewTarget) => void;
}) {
  const s = flow.stats;
  const isReport = flow.key === 'daily_summary';
  return (
    <Card className={flow.enabled ? '' : 'opacity-70'}>
      <div className="flex items-start justify-between gap-4 px-5 pt-5">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            {FLOW_COLORS[flow.key] && <Swatch color={FLOW_COLORS[flow.key]} />}
            <h2 className="text-base font-semibold text-stone-900">{flow.name}</h2>
            <Badge tone="muted">{flow.category}</Badge>
            {flow.enabled ? <Badge tone="good">Live</Badge> : <Badge>Off</Badge>}
          </div>
          <p className="mt-1.5 text-sm text-stone-600">{flow.description}</p>
        </div>
        <Toggle checked={flow.enabled} onChange={onToggle} label={`Turn ${flow.name} ${flow.enabled ? 'off' : 'on'}`} />
      </div>

      <div className="mt-4 grid grid-cols-1 gap-x-6 gap-y-1 px-5 text-xs text-stone-500 sm:grid-cols-2">
        <div>
          <span className="font-medium text-stone-700">Trigger:</span> {flow.trigger}
        </div>
        <div>
          <span className="font-medium text-stone-700">Who gets it:</span> {flow.audience}
        </div>
        {flow.exit_on_order && (
          <div>
            <span className="font-medium text-stone-700">Stops:</span> as soon as they place an order
          </div>
        )}
      </div>

      {isReport ? (
        <div className="px-5 py-4">
          <button
            onClick={() => onPreview({ flow: flow.key, step: 1, title: `${flow.name}: yesterday` })}
            className="rounded-lg border border-stone-200 px-3 py-2 text-sm font-medium text-stone-800 hover:bg-stone-50"
          >
            Preview yesterday&apos;s summary
          </button>
        </div>
      ) : (
        <ol className="mt-4 flex flex-col gap-2 px-5 sm:flex-row sm:items-stretch">
          {flow.steps.map((step, i) => (
            <li key={step.number} className="flex flex-1 items-center gap-2">
              <button
                onClick={() =>
                  onPreview({
                    flow: flow.key,
                    step: step.number,
                    title: `${flow.name} · email ${step.number}: ${step.name}`,
                  })
                }
                className="group flex-1 rounded-lg border border-stone-200 bg-stone-50 px-3 py-2.5 text-left transition hover:border-stone-400 hover:bg-white"
              >
                <div className="text-[11px] uppercase tracking-wide text-stone-500">{step.wait}</div>
                <div className="mt-0.5 text-sm font-medium text-stone-900">
                  {step.number}. {step.name}
                </div>
                <div className="mt-0.5 text-xs text-stone-500 group-hover:text-stone-800">Preview email →</div>
              </button>
              {i < flow.steps.length - 1 && (
                <span className="hidden text-stone-300 sm:block" aria-hidden>
                  →
                </span>
              )}
            </li>
          ))}
        </ol>
      )}

      {s && !isReport && (
        <div className="mt-4 grid grid-cols-3 gap-4 border-t border-stone-100 px-5 py-4 sm:grid-cols-6">
          <Metric label="In flow now" value={number(s.active)} />
          <Metric label="Emails sent" value={number(s.sent)} />
          <Metric label="Open rate" value={`${s.open_rate}%`} />
          <Metric label="Click rate" value={`${s.click_rate}%`} />
          <Metric label="Orders" value={number(s.orders)} />
          <Metric label="Revenue" value={money(s.revenue)} />
        </div>
      )}
    </Card>
  );
}

export default function FlowsPage() {
  const { notify } = useApp();
  const { data: flows, error, setData } = useData<Flow[]>('/api/flows?days=30');
  const [preview, setPreview] = useState<PreviewTarget | null>(null);

  const toggle = async (flow: Flow, enabled: boolean) => {
    if (!enabled && !window.confirm(`Turn off ${flow.name}? Emails it has scheduled will be cancelled.`)) return;
    try {
      await apiPost(`/api/flows/${flow.key}`, { enabled });
      setData((prev) => prev?.map((f) => (f.key === flow.key ? { ...f, enabled } : f)) ?? prev);
      notify(`${flow.name} is ${enabled ? 'on' : 'off'}.`);
    } catch (err) {
      notify((err as Error).message);
    }
  };

  return (
    <>
      <PageHeader
        title="Flows"
        subtitle="Each flow waits for its trigger, then sends its emails on schedule. Stats cover the last 30 days. Click a step to preview its email."
      />
      <div className="mb-6 rounded-xl border border-stone-200 bg-white px-5 py-4 text-sm text-stone-600">
        <span className="font-medium text-stone-900">Built-in safeguards for every flow:</span> unsubscribed customers
        are never emailed · one marketing email per customer per 20 hours at most · nothing goes out overnight (8 am to
        9 pm store time) · every email has an unsubscribe link and the business address (CASL / CAN-SPAM).
      </div>
      {error && <ErrorNote message={error} />}
      {!flows ? (
        <Loading />
      ) : (
        <div className="grid gap-6">
          {flows.map((f) => (
            <FlowCard key={f.key} flow={f} onToggle={(v) => toggle(f, v)} onPreview={setPreview} />
          ))}
        </div>
      )}
      {preview && <EmailPreview target={preview} onClose={() => setPreview(null)} />}
    </>
  );
}
