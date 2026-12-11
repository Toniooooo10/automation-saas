'use client';

import { useState } from 'react';
import { Badge, Card, CardHeader, ErrorNote, Loading, PageHeader, Td, Th } from '@/components/ui';
import { Customer, Segments } from '@/lib/api';
import { ago, money, number } from '@/lib/format';
import { useData } from '@/lib/useData';

const LIFECYCLE_TONE: Record<string, 'good' | 'warn' | 'info' | 'neutral' | 'muted' | 'brand'> = {
  VIP: 'brand',
  'New customer': 'info',
  Active: 'good',
  'At risk': 'warn',
  Lapsed: 'muted',
  Subscriber: 'neutral',
  Lead: 'muted',
  Unsubscribed: 'muted',
};

const LIFECYCLE_HELP: Record<string, string> = {
  VIP: 'Spent $500+ or 4+ orders',
  'New customer': 'First order in the last 30 days',
  Active: 'Ordered in the last 90 days',
  'At risk': '90 to 120 days since last order',
  Lapsed: 'No order in 120+ days (win-back)',
  Subscriber: 'Opted in, no order yet',
  Lead: 'Started a checkout, no order',
  Unsubscribed: 'Never emailed',
};

export default function CustomersPage() {
  const [segment, setSegment] = useState<string | null>(null);
  const { data: segs } = useData<Segments>('/api/segments');
  const { data: customers, error } = useData<Customer[]>(
    `/api/customers?limit=100${segment ? `&segment=${encodeURIComponent(segment)}` : ''}`,
  );

  const chip = (name: string, count: number) => (
    <button
      key={name}
      onClick={() => setSegment(segment === name ? null : name)}
      aria-pressed={segment === name}
      title={LIFECYCLE_HELP[name]}
      className={`flex items-center justify-between gap-3 rounded-lg border px-3 py-2 text-left text-sm transition ${
        segment === name
          ? 'border-stone-900 bg-stone-900 text-white'
          : 'border-stone-200 bg-white text-stone-700 hover:border-stone-400'
      }`}
    >
      <span>{name}</span>
      <span className="tabular-nums font-semibold">{number(count)}</span>
    </button>
  );

  return (
    <>
      <PageHeader
        title="Customers"
        subtitle={
          segs
            ? `${number(segs.total)} customers · ${number(segs.marketable)} can receive marketing emails`
            : 'Segmented automatically from purchase history'
        }
      />
      {segs && (
        <div className="mb-6 grid gap-4 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <CardHeader
              title="Lifecycle"
              subtitle="Where each customer is in their relationship with the store. Click to filter."
            />
            <div className="grid grid-cols-2 gap-2 p-4 sm:grid-cols-4">
              {segs.lifecycle.map((s) => chip(s.name, s.count))}
            </div>
          </Card>
          <Card>
            <CardHeader title="Product interest" subtitle="From what they've bought" />
            <div className="grid gap-2 p-4">{segs.product.map((s) => chip(s.name, s.count))}</div>
          </Card>
        </div>
      )}
      {error && <ErrorNote message={error} />}
      {!customers ? (
        <Loading />
      ) : (
        <Card>
          <CardHeader
            title={segment ?? 'Top customers'}
            subtitle={segment ? LIFECYCLE_HELP[segment] : 'By lifetime spend'}
          />
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead className="bg-stone-50">
                <tr>
                  <Th>Customer</Th>
                  <Th>Segment</Th>
                  <Th right>Orders</Th>
                  <Th right>Lifetime spend</Th>
                  <Th>Last order</Th>
                  <Th>Email</Th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {customers.map((c) => (
                  <tr key={c.id} className="hover:bg-stone-50">
                    <Td>
                      <div className="font-medium text-stone-900">
                        {[c.first_name, c.last_name].filter(Boolean).join(' ') || '—'}
                      </div>
                      <div className="text-xs text-stone-500">{c.email}</div>
                    </Td>
                    <Td>
                      <div className="flex flex-wrap gap-1">
                        <Badge tone={LIFECYCLE_TONE[c.lifecycle] ?? 'neutral'}>{c.lifecycle}</Badge>
                        {c.segments.map((s) => (
                          <Badge key={s} tone="muted">
                            {s.replace(' buyer', '')}
                          </Badge>
                        ))}
                      </div>
                    </Td>
                    <Td right>{c.orders_count ?? 0}</Td>
                    <Td right className="font-medium text-stone-900">
                      {money(c.total_spent ?? 0)}
                    </Td>
                    <Td className="whitespace-nowrap text-stone-500">{c.last_order_at ? ago(c.last_order_at) : '—'}</Td>
                    <Td className="whitespace-nowrap text-xs">
                      {c.unsubscribed ? (
                        <span className="text-stone-500">Unsubscribed</span>
                      ) : c.accepts_marketing ? (
                        <span className="text-emerald-700">Subscribed</span>
                      ) : (
                        <span className="text-stone-500">Customer only</span>
                      )}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </table>
            {customers.length === 0 && (
              <div className="py-12 text-center text-sm text-stone-500">No customers in this segment.</div>
            )}
          </div>
        </Card>
      )}
    </>
  );
}
