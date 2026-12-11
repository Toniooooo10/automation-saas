'use client';

import { Badge, Card, ErrorNote, Loading, PageHeader, Td, Th } from '@/components/ui';
import { AbandonedCart, CartStatus } from '@/lib/api';
import { ago, money, when } from '@/lib/format';
import { useData } from '@/lib/useData';

const STATUS: Record<CartStatus, { label: string; tone: 'good' | 'warn' | 'info' | 'neutral' | 'muted' }> = {
  waiting: { label: 'Waiting', tone: 'neutral' },
  in_sequence: { label: 'Emailing', tone: 'warn' },
  sequence_done: { label: 'Sequence done', tone: 'muted' },
  stopped: { label: 'Stopped', tone: 'muted' },
  recovered: { label: 'Recovered', tone: 'good' },
  purchased: { label: 'Purchased', tone: 'info' },
  no_email: { label: 'No email', tone: 'muted' },
};

export default function CartsPage() {
  const { data: carts, error } = useData<AbandonedCart[]>('/api/abandoned-carts?limit=150');

  const recovered = carts?.filter((c) => c.recovered) ?? [];
  const recoveredValue = recovered.reduce((s, c) => s + (c.recovered_amount ?? 0), 0);

  return (
    <>
      <PageHeader
        title="Abandoned carts"
        subtitle={
          carts
            ? `${carts.length} most recent · ${recovered.length} recovered (${money(recoveredValue)})`
            : 'Checkouts that were not completed straight away'
        }
      />
      {error && <ErrorNote message={error} />}
      {!carts ? (
        <Loading />
      ) : (
        <Card>
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead className="bg-stone-50">
                <tr>
                  <Th>Shopper</Th>
                  <Th>Items</Th>
                  <Th right>Cart</Th>
                  <Th>Left</Th>
                  <Th>Emails</Th>
                  <Th>Status</Th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {carts.map((cart) => {
                  const status = STATUS[cart.status];
                  const items = cart.cart_items ?? [];
                  return (
                    <tr key={cart.id} className="hover:bg-stone-50">
                      <Td className="text-stone-900">{cart.email}</Td>
                      <Td className="max-w-xs truncate text-stone-600">
                        {items.length
                          ? items.map((i) => `${i.title}${i.quantity > 1 ? ` ×${i.quantity}` : ''}`).join(', ')
                          : '—'}
                      </Td>
                      <Td right className="text-stone-900">
                        {money(cart.cart_total, cart.currency)}
                      </Td>
                      <Td className="whitespace-nowrap text-stone-500">
                        <span title={when(cart.abandoned_at)}>{ago(cart.abandoned_at)}</span>
                      </Td>
                      <Td className="whitespace-nowrap text-stone-600">
                        {cart.sequence_step} of {cart.sequence_length}
                        {cart.next_email_at && (
                          <div className="text-xs text-stone-500">next {ago(cart.next_email_at)}</div>
                        )}
                      </Td>
                      <Td>
                        <Badge tone={status.tone}>{status.label}</Badge>
                        {cart.recovered && cart.recovered_amount != null && (
                          <div className="mt-1 text-xs font-medium text-emerald-700">
                            +{money(cart.recovered_amount, cart.currency)}
                          </div>
                        )}
                      </Td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            {carts.length === 0 && (
              <div className="py-12 text-center text-sm text-stone-500">
                No abandoned carts yet. They appear once Shopify sends checkout webhooks.
              </div>
            )}
          </div>
        </Card>
      )}
    </>
  );
}
