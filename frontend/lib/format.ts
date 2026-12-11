export function money(amount: number, currency = 'CAD', compact = false) {
  return new Intl.NumberFormat('en-CA', {
    style: 'currency',
    currency: currency || 'CAD',
    minimumFractionDigits: compact ? 0 : 2,
    maximumFractionDigits: compact ? 0 : 2,
  }).format(amount);
}

export function number(n: number) {
  return new Intl.NumberFormat('en-CA').format(n);
}

export function when(iso: string | null | undefined) {
  if (!iso) return '—';
  return new Date(iso).toLocaleString('en-CA', { dateStyle: 'medium', timeStyle: 'short' });
}

export function day(iso: string) {
  return new Date(`${iso}T12:00:00`).toLocaleDateString('en-CA', { month: 'short', day: 'numeric' });
}

export function ago(iso: string | null | undefined) {
  if (!iso) return '';
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 0) {
    const f = -s;
    if (f < 3600) return `in ${Math.max(1, Math.round(f / 60))} min`;
    if (f < 86400) return `in ${Math.round(f / 3600)} h`;
    return `in ${Math.round(f / 86400)} d`;
  }
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  const d = Math.round(s / 86400);
  if (d < 60) return `${d} d ago`;
  if (d < 730) return `${Math.round(d / 30)} mo ago`;
  return `${Math.round(d / 365)} yr ago`;
}

/** Flow colours: categorical slots in fixed order (validated palette), keyed by flow so they never repaint. */
export const FLOW_COLORS: Record<string, string> = {
  abandoned_cart: '#257de0',
  welcome: '#f47230',
  post_purchase: '#00b894',
  win_back: '#f2a600',
  seasonal: '#ee7fac',
};

export const FLOW_ORDER = ['abandoned_cart', 'welcome', 'post_purchase', 'win_back', 'seasonal'] as const;

export const FLOW_NAMES: Record<string, string> = {
  abandoned_cart: 'Abandoned cart',
  welcome: 'Welcome series',
  post_purchase: 'Post-purchase',
  win_back: 'Win-back',
  seasonal: 'Seasonal campaigns',
  daily_summary: 'Daily summary',
};
