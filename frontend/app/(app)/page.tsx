'use client';

import Link from 'next/link';
import { useState } from 'react';
import RevenueChart from '@/components/RevenueChart';
import { Card, CardHeader, ErrorNote, Loading, PageHeader, StatTile, Swatch, Td, Th } from '@/components/ui';
import { ActivityEvent, Overview } from '@/lib/api';
import { ago, FLOW_COLORS, FLOW_NAMES, FLOW_ORDER, money, number } from '@/lib/format';
import { useData } from '@/lib/useData';

const RANGES = [7, 30, 90];

function ActivityRow({ ev }: { ev: ActivityEvent }) {
  const icon = ev.type === 'order_attributed' ? '$' : ev.type === 'email_failed' ? '!' : '✉';
  const tone =
    ev.type === 'order_attributed'
      ? 'bg-emerald-100 text-emerald-800'
      : ev.type === 'email_failed'
        ? 'bg-red-100 text-red-800'
        : 'bg-stone-100 text-stone-600';
  return (
    <li className="flex gap-3 px-5 py-3">
      <span
        className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${tone}`}
        aria-hidden
      >
        {icon}
      </span>
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm text-stone-900">
          {ev.type === 'order_attributed' ? (
            <>
              <span className="font-medium">{money(ev.amount ?? 0, ev.currency)}</span> order from {ev.email}
            </>
          ) : (
            <>
              {ev.type === 'email_failed' ? 'Failed: ' : ''}“{ev.detail}”
            </>
          )}
        </div>
        <div className="mt-0.5 flex items-center gap-1.5 truncate text-xs text-stone-500">
          <Swatch color={FLOW_COLORS[ev.flow] ?? '#999'} />
          {ev.flow_name}
          {ev.type !== 'order_attributed' && <span className="truncate">· {ev.email}</span>}
          {ev.clicked ? <span>· clicked</span> : ev.opened ? <span>· opened</span> : null}
          <span>· {ago(ev.at)}</span>
        </div>
      </div>
    </li>
  );
}

export default function OverviewPage() {
  const [days, setDays] = useState(30);
  const { data, error } = useData<Overview>(`/api/overview?days=${days}`);
  const { data: activity } = useData<ActivityEvent[]>('/api/activity?limit=7');

  const rangePicker = (
    <div className="inline-flex rounded-lg border border-stone-200 bg-white p-0.5" role="group" aria-label="Date range">
      {RANGES.map((d) => (
        <button
          key={d}
          onClick={() => setDays(d)}
          aria-pressed={days === d}
          className={`rounded-md px-3 py-1 text-xs font-medium ${days === d ? 'bg-stone-900 text-white' : 'text-stone-600 hover:text-stone-900'}`}
        >
          {d} days
        </button>
      ))}
    </div>
  );

  return (
    <>
      <PageHeader
        title="Overview"
        subtitle={`What your automations earned in the last ${days} days`}
        actions={rangePicker}
      />
      {error && <ErrorNote message={error} />}
      {!data ? (
        <Loading />
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatTile
              label="Revenue from automations"
              value={money(data.automated_revenue, data.currency, true)}
              change={data.automated_revenue_change}
              sub={`${data.automated_share}% of all sales`}
            />
            <StatTile
              label="Total sales"
              value={money(data.revenue, data.currency, true)}
              change={data.revenue_change}
              sub={`${number(data.orders)} orders`}
            />
            <StatTile
              label="Cart recovery rate"
              value={`${data.cart_recovery_rate}%`}
              sub={`${data.carts_recovered} of ${data.carts_emailed} emailed carts`}
            />
            <StatTile
              label="Emails sent"
              value={number(data.emails_sent)}
              sub={`${data.open_rate}% opened · ${data.click_rate}% clicked`}
            />
          </div>

          <div className="mt-6 grid grid-cols-1 items-start gap-6 xl:grid-cols-3">
            <Card className="pb-4 xl:col-span-2">
              <CardHeader
                title="Revenue earned by automations"
                subtitle="Per day, by the flow that earned it (abandoned-cart recovery, or the last email clicked within 5 days)"
              />
              <div className="pt-4">
                <RevenueChart series={data.series} currency={data.currency} />
              </div>
            </Card>

            <Card>
              <CardHeader title="Live activity" subtitle="Emails and orders, newest first" />
              {activity && activity.length > 0 ? (
                <ul className="divide-y divide-stone-100">
                  {activity.map((ev, i) => (
                    <ActivityRow key={`${ev.type}-${ev.at}-${i}`} ev={ev} />
                  ))}
                </ul>
              ) : (
                <div className="px-5 py-10 text-center text-sm text-stone-500">No activity yet.</div>
              )}
            </Card>
          </div>

          <Card className="mt-6">
            <CardHeader
              title="Flow performance"
              subtitle={`Last ${days} days`}
              actions={
                <Link href="/flows" className="text-xs font-medium text-stone-600 hover:text-stone-900">
                  Manage flows →
                </Link>
              }
            />
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead className="bg-stone-50">
                  <tr>
                    <Th>Flow</Th>
                    <Th right>Emails sent</Th>
                    <Th right>Open rate</Th>
                    <Th right>Click rate</Th>
                    <Th right>Orders</Th>
                    <Th right>Revenue</Th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-stone-100">
                  {FLOW_ORDER.map((k) => {
                    const s = data.flows[k];
                    return (
                      <tr key={k}>
                        <Td>
                          <span className="flex items-center gap-2 font-medium text-stone-900">
                            <Swatch color={FLOW_COLORS[k]} />
                            {FLOW_NAMES[k]}
                          </span>
                        </Td>
                        <Td right>{number(s.sent)}</Td>
                        <Td right>{s.open_rate}%</Td>
                        <Td right>{s.click_rate}%</Td>
                        <Td right>{number(s.orders)}</Td>
                        <Td right className="font-medium text-stone-900">
                          {money(s.revenue, data.currency)}
                        </Td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}
    </>
  );
}
