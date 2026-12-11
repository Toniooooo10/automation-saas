import axios, { AxiosError } from 'axios';

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000').replace(/\/$/, '');

const TOKEN_KEY = 'cart_recovery_token';

export function getToken(): string | null {
  if (typeof window === 'undefined') return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string) {
  window.localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken() {
  window.localStorage.removeItem(TOKEN_KEY);
}

export class UnauthorizedError extends Error {}

function authHeaders() {
  const token = getToken();
  if (!token) throw new UnauthorizedError();
  return { Authorization: `Bearer ${token}` };
}

function handle(err: unknown): never {
  const status = (err as AxiosError).response?.status;
  if (status === 401) {
    clearToken();
    throw new UnauthorizedError();
  }
  const detail = ((err as AxiosError).response?.data as { detail?: string } | undefined)?.detail;
  throw new Error(detail || 'Something went wrong. Is the API running?');
}

export async function apiGet<T>(path: string): Promise<T> {
  try {
    return (await axios.get<T>(`${API_URL}${path}`, { headers: authHeaders() })).data;
  } catch (err) {
    handle(err);
  }
}

export async function apiPost<T>(path: string, body: unknown = {}): Promise<T> {
  try {
    return (await axios.post<T>(`${API_URL}${path}`, body, { headers: authHeaders() })).data;
  } catch (err) {
    handle(err);
  }
}

export async function login(password: string): Promise<void> {
  try {
    const res = await axios.post(`${API_URL}/api/auth/login`, { password });
    setToken(res.data.token);
  } catch (err) {
    const status = (err as AxiosError).response?.status;
    if (status === 401) throw new Error('Incorrect password');
    if (status === 429) throw new Error('Too many attempts. Try again in 15 minutes.');
    throw new Error('Could not reach the server');
  }
}

export async function demoLogin(): Promise<void> {
  const res = await axios.post(`${API_URL}/api/auth/demo`);
  setToken(res.data.token);
}

export async function getAuthConfig(): Promise<{ demo_mode: boolean; store_name: string }> {
  try {
    return (await axios.get(`${API_URL}/api/auth/config`)).data;
  } catch {
    return { demo_mode: false, store_name: '' };
  }
}

// ---------- Types ----------

export type FlowKey = 'abandoned_cart' | 'welcome' | 'post_purchase' | 'win_back' | 'seasonal';

export interface FlowStats {
  sent: number;
  opened: number;
  clicked: number;
  failed: number;
  orders: number;
  revenue: number;
  enrolled: number;
  active: number;
  open_rate: number;
  click_rate: number;
}

export interface SeriesPoint {
  date: string;
  revenue: number;
  automated: number;
  abandoned_cart: number;
  welcome: number;
  post_purchase: number;
  win_back: number;
  seasonal: number;
}

export interface Overview {
  store_name: string;
  currency: string;
  days: number;
  revenue: number;
  revenue_change: number | null;
  automated_revenue: number;
  automated_revenue_change: number | null;
  automated_share: number;
  orders: number;
  automated_orders: number;
  aov: number;
  emails_sent: number;
  open_rate: number;
  click_rate: number;
  carts_emailed: number;
  carts_recovered: number;
  cart_recovery_rate: number;
  series: SeriesPoint[];
  flows: Record<FlowKey, FlowStats>;
}

export interface ActivityEvent {
  type: 'email_sent' | 'email_failed' | 'order_attributed';
  at: string | null;
  flow: string;
  flow_name: string;
  email: string | null;
  detail: string | null;
  amount?: number;
  currency?: string;
  opened?: boolean;
  clicked?: boolean;
}

export interface Flow {
  key: string;
  name: string;
  category: string;
  description: string;
  trigger: string;
  audience: string;
  enabled: boolean;
  exit_on_order: boolean;
  steps: { number: number; name: string; wait: string }[];
  stats: FlowStats | null;
}

export interface EmailPreview {
  subject: string;
  preheader: string;
  html: string;
}

export interface SeasonalCampaign {
  key: string;
  name: string;
  date: string;
  days_until: number;
  status: 'scheduled' | 'sending' | 'sent';
  subject: string;
  recipients: number;
  sent: number;
  clicked: number;
  revenue: number;
}

export interface CartItem {
  title: string;
  quantity: number;
  price: string;
  variant_title?: string | null;
}

export type CartStatus =
  'waiting' | 'in_sequence' | 'sequence_done' | 'stopped' | 'recovered' | 'purchased' | 'no_email';

export interface AbandonedCart {
  id: number;
  customer_id: number | null;
  email: string | null;
  checkout_url: string | null;
  cart_total: number;
  currency: string;
  cart_items: CartItem[] | null;
  abandoned_at: string | null;
  sequence_step: number;
  sequence_length: number;
  next_email_at: string | null;
  completed_at: string | null;
  recovered: boolean;
  recovered_amount: number | null;
  status: CartStatus;
}

export interface Customer {
  id: number;
  email: string;
  first_name: string | null;
  last_name: string | null;
  phone: string | null;
  total_spent: number | null;
  orders_count: number | null;
  unsubscribed: boolean;
  accepts_marketing: boolean;
  created_at: string | null;
  last_order_at: string | null;
  lifecycle: string;
  segments: string[];
}

export interface Segments {
  total: number;
  marketable: number;
  lifecycle: { name: string; count: number }[];
  product: { name: string; count: number }[];
}
