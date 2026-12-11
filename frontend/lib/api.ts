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

export async function apiGet<T>(path: string): Promise<T> {
  const token = getToken();
  if (!token) throw new UnauthorizedError();
  try {
    const res = await axios.get<T>(`${API_URL}${path}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    return res.data;
  } catch (err) {
    if ((err as AxiosError).response?.status === 401) {
      clearToken();
      throw new UnauthorizedError();
    }
    throw err;
  }
}

export interface Stats {
  store_name: string;
  carts_emailed: number;
  carts_recovered: number;
  recovery_rate: number;
  revenue_recovered: number;
  revenue_at_risk: number;
  emails_sent: number;
  emails_failed: number;
  emails_opened: number;
  emails_clicked: number;
  currency: string;
}

export interface CartItem {
  title: string;
  quantity: number;
  price: string;
  variant_title?: string | null;
}

export type CartStatus =
  | 'waiting'
  | 'in_sequence'
  | 'sequence_done'
  | 'stopped'
  | 'recovered'
  | 'purchased'
  | 'no_email';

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
  created_at: string | null;
}
