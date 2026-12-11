'use client';

import { useCallback, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import {
  AbandonedCart,
  apiGet,
  CartStatus,
  clearToken,
  Customer,
  getToken,
  Stats,
  UnauthorizedError,
} from '@/lib/api';

const STATUS_STYLES: Record<CartStatus, { label: string; className: string }> = {
  waiting: { label: 'Waiting', className: 'bg-gray-100 text-gray-700' },
  in_sequence: { label: 'Emailing', className: 'bg-yellow-100 text-yellow-800' },
  sequence_done: { label: 'Sequence done', className: 'bg-orange-100 text-orange-800' },
  stopped: { label: 'Stopped', className: 'bg-gray-100 text-gray-500' },
  recovered: { label: 'Recovered', className: 'bg-green-100 text-green-800' },
  purchased: { label: 'Purchased', className: 'bg-blue-100 text-blue-800' },
  no_email: { label: 'No email', className: 'bg-gray-100 text-gray-500' },
};

function money(amount: number, currency: string) {
  return new Intl.NumberFormat('en-CA', { style: 'currency', currency: currency || 'CAD' }).format(amount);
}

function when(iso: string | null) {
  if (!iso) return '—';
  return new Date(iso).toLocaleString('en-CA', { dateStyle: 'medium', timeStyle: 'short' });
}

function StatCard({ title, value, sub, color }: { title: string; value: string; sub?: string; color: string }) {
  return (
    <div className="bg-white p-6 rounded-lg shadow-md">
      <h3 className="text-gray-500 text-sm font-medium">{title}</h3>
      <p className={`text-3xl font-bold mt-2 ${color}`}>{value}</p>
      {sub && <p className="text-xs text-gray-500 mt-1">{sub}</p>}
    </div>
  );
}

export default function Dashboard() {
  const router = useRouter();
  const [stats, setStats] = useState<Stats | null>(null);
  const [carts, setCarts] = useState<AbandonedCart[]>([]);
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const fetchData = useCallback(async () => {
    setError('');
    try {
      const [s, c, cu] = await Promise.all([
        apiGet<Stats>('/api/stats'),
        apiGet<AbandonedCart[]>('/api/abandoned-carts'),
        apiGet<Customer[]>('/api/customers'),
      ]);
      setStats(s);
      setCarts(c);
      setCustomers(cu);
    } catch (err) {
      if (err instanceof UnauthorizedError) {
        router.replace('/login');
        return;
      }
      setError('Could not load data. Is the API running?');
    } finally {
      setLoading(false);
    }
  }, [router]);

  useEffect(() => {
    if (!getToken()) {
      router.replace('/login');
      return;
    }
    fetchData();
    const interval = setInterval(fetchData, 60_000);
    return () => clearInterval(interval);
  }, [fetchData, router]);

  const signOut = () => {
    clearToken();
    router.replace('/login');
  };

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-gray-50">
        <div className="text-2xl text-gray-600">Loading...</div>
      </div>
    );
  }

  const currency = stats?.currency ?? 'CAD';

  return (
    <div className="min-h-screen bg-gray-50 p-8">
      <div className="mb-8 flex items-start justify-between">
        <div>
          <h1 className="text-4xl font-bold text-gray-900">Cart Recovery</h1>
          <p className="text-gray-600 mt-2">{stats?.store_name}</p>
        </div>
        <div className="flex gap-3">
          <button
            onClick={fetchData}
            className="bg-white border border-gray-300 hover:bg-gray-100 text-gray-800 font-medium py-2 px-4 rounded-md"
          >
            Refresh
          </button>
          <button onClick={signOut} className="text-gray-600 hover:text-gray-900 font-medium py-2 px-4">
            Sign out
          </button>
        </div>
      </div>

      {error && <div className="mb-6 p-4 bg-red-50 text-red-700 rounded-md">{error}</div>}

      {stats && (
        <div className="grid grid-cols-1 md:grid-cols-4 gap-6 mb-8">
          <StatCard
            title="Revenue Recovered"
            value={money(stats.revenue_recovered, currency)}
            sub={`${stats.carts_recovered} order${stats.carts_recovered === 1 ? '' : 's'} after our emails`}
            color="text-green-600"
          />
          <StatCard
            title="Recovery Rate"
            value={`${stats.recovery_rate}%`}
            sub={`of ${stats.carts_emailed} emailed cart${stats.carts_emailed === 1 ? '' : 's'}`}
            color="text-green-600"
          />
          <StatCard
            title="Revenue at Risk"
            value={money(stats.revenue_at_risk, currency)}
            sub="open carts, last 7 days"
            color="text-red-600"
          />
          <StatCard
            title="Emails Sent"
            value={String(stats.emails_sent)}
            sub={`${stats.emails_opened} opened · ${stats.emails_clicked} clicked${
              stats.emails_failed ? ` · ${stats.emails_failed} failed` : ''
            }`}
            color="text-gray-900"
          />
        </div>
      )}

      <div className="bg-white rounded-lg shadow-md mb-8">
        <div className="p-6 border-b border-gray-200">
          <h2 className="text-2xl font-bold text-gray-900">Abandoned Carts</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50">
              <tr>
                {['Customer', 'Items', 'Cart Total', 'Abandoned', 'Emails', 'Status', ''].map((h) => (
                  <th key={h} className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-200">
              {carts.map((cart) => {
                const status = STATUS_STYLES[cart.status];
                const items = cart.cart_items ?? [];
                return (
                  <tr key={cart.id} className="hover:bg-gray-50">
                    <td className="px-6 py-4 text-sm text-gray-900">{cart.email}</td>
                    <td className="px-6 py-4 text-sm text-gray-600">
                      {items.length ? items.map((i) => `${i.title} ×${i.quantity}`).join(', ') : '—'}
                    </td>
                    <td className="px-6 py-4 text-sm text-gray-900">{money(cart.cart_total, cart.currency)}</td>
                    <td className="px-6 py-4 text-sm text-gray-500">{when(cart.abandoned_at)}</td>
                    <td className="px-6 py-4 text-sm text-gray-500">
                      {cart.sequence_step}
                      {cart.next_email_at && (
                        <span className="block text-xs">next {when(cart.next_email_at)}</span>
                      )}
                    </td>
                    <td className="px-6 py-4">
                      <span className={`px-2 py-1 text-xs rounded-full ${status.className}`}>{status.label}</span>
                      {cart.recovered && cart.recovered_amount != null && (
                        <span className="block text-xs text-green-700 mt-1">
                          {money(cart.recovered_amount, cart.currency)}
                        </span>
                      )}
                    </td>
                    <td className="px-6 py-4">
                      {cart.checkout_url && (
                        <a
                          href={cart.checkout_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-blue-600 hover:text-blue-800 text-sm font-medium"
                        >
                          View Cart →
                        </a>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {carts.length === 0 && (
            <div className="text-center py-12 text-gray-500">
              No abandoned carts yet. They appear here once Shopify sends checkout webhooks.
            </div>
          )}
        </div>
      </div>

      <div className="bg-white rounded-lg shadow-md">
        <div className="p-6 border-b border-gray-200">
          <h2 className="text-2xl font-bold text-gray-900">Customers</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full">
            <thead className="bg-gray-50">
              <tr>
                {['Name', 'Email', 'Phone', 'Orders', 'Total Spent', 'Emails'].map((h) => (
                  <th key={h} className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-200">
              {customers.map((c) => (
                <tr key={c.id} className="hover:bg-gray-50">
                  <td className="px-6 py-4 text-sm text-gray-900">
                    {[c.first_name, c.last_name].filter(Boolean).join(' ') || '—'}
                  </td>
                  <td className="px-6 py-4 text-sm text-gray-600">{c.email}</td>
                  <td className="px-6 py-4 text-sm text-gray-600">{c.phone || '—'}</td>
                  <td className="px-6 py-4 text-sm text-gray-900">{c.orders_count ?? 0}</td>
                  <td className="px-6 py-4 text-sm text-gray-900">{money(c.total_spent ?? 0, currency)}</td>
                  <td className="px-6 py-4 text-sm">
                    {c.unsubscribed ? (
                      <span className="text-gray-500">Unsubscribed</span>
                    ) : (
                      <span className="text-green-700">Subscribed</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
