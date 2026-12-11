'use client';

import { useState } from 'react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { SeriesPoint } from '@/lib/api';
import { day, FLOW_COLORS, FLOW_NAMES, FLOW_ORDER, money } from '@/lib/format';
import { Swatch } from './ui';

interface TooltipProps {
  active?: boolean;
  label?: string;
  payload?: { dataKey: string; value: number }[];
  currency: string;
}

function ChartTooltip({ active, label, payload, currency }: TooltipProps) {
  if (!active || !payload?.length || !label) return null;
  const rows = payload.filter((p) => p.value > 0);
  const total = rows.reduce((s, p) => s + p.value, 0);
  return (
    <div className="min-w-48 rounded-lg border border-stone-200 bg-white px-3 py-2 text-xs shadow-lg">
      <div className="mb-1.5 font-semibold text-stone-900">{day(label)}</div>
      {rows.length === 0 && <div className="text-stone-500">No automated revenue</div>}
      {[...rows].reverse().map((p) => (
        <div key={p.dataKey} className="flex items-center justify-between gap-4 py-0.5">
          <span className="flex items-center gap-1.5 text-stone-600">
            <Swatch color={FLOW_COLORS[p.dataKey]} />
            {FLOW_NAMES[p.dataKey]}
          </span>
          <span className="tabular-nums text-stone-900">{money(p.value, currency)}</span>
        </div>
      ))}
      {rows.length > 1 && (
        <div className="mt-1 flex justify-between border-t border-stone-100 pt-1 font-medium text-stone-900">
          <span>Total</span>
          <span className="tabular-nums">{money(total, currency)}</span>
        </div>
      )}
    </div>
  );
}

/** Round axis ticks: 4 equal steps of a "nice" size (1, 1.5, 2, 2.5 … 10 × 10^n). */
function niceTicks(max: number): number[] {
  if (max <= 0) return [0, 1];
  const raw = max / 4;
  const pow = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 1.5, 2, 2.5, 3, 4, 5, 6, 7.5, 8, 10].map((m) => m * pow).find((v) => v >= raw) ?? raw;
  return [0, 1, 2, 3, 4].map((i) => i * step);
}

export default function RevenueChart({ series, currency }: { series: SeriesPoint[]; currency: string }) {
  const [asTable, setAsTable] = useState(false);
  const flows = FLOW_ORDER.filter((k) => series.some((p) => p[k] > 0));
  const ticks = niceTicks(Math.max(0, ...series.map((p) => p.automated)));

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3 px-5">
        <ul className="flex flex-wrap gap-x-4 gap-y-1" aria-label="Legend">
          {flows.map((k) => (
            <li key={k} className="flex items-center gap-1.5 text-xs text-stone-600">
              <Swatch color={FLOW_COLORS[k]} />
              {FLOW_NAMES[k]}
            </li>
          ))}
        </ul>
        <button
          onClick={() => setAsTable((v) => !v)}
          className="text-xs font-medium text-stone-600 underline-offset-2 hover:underline"
        >
          {asTable ? 'View as chart' : 'View as table'}
        </button>
      </div>

      {asTable ? (
        <div className="max-h-72 overflow-auto px-5">
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-white">
              <tr className="text-left text-stone-500">
                <th className="py-1.5 font-medium">Day</th>
                {flows.map((k) => (
                  <th key={k} className="py-1.5 text-right font-medium">
                    {FLOW_NAMES[k]}
                  </th>
                ))}
                <th className="py-1.5 text-right font-medium">Total</th>
              </tr>
            </thead>
            <tbody className="tabular-nums">
              {series.map((p) => (
                <tr key={p.date} className="border-t border-stone-100">
                  <td className="py-1.5 text-stone-600">{day(p.date)}</td>
                  {flows.map((k) => (
                    <td key={k} className="py-1.5 text-right text-stone-800">
                      {p[k] ? money(p[k], currency) : '—'}
                    </td>
                  ))}
                  <td className="py-1.5 text-right font-medium text-stone-900">{money(p.automated, currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="h-72 px-2" role="img" aria-label="Daily revenue from automations, stacked by flow">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={series} margin={{ top: 8, right: 16, left: 8, bottom: 0 }} barCategoryGap="22%">
              <CartesianGrid vertical={false} stroke="#e7e7e7" />
              <XAxis
                dataKey="date"
                tickFormatter={day}
                tick={{ fontSize: 11, fill: '#666666' }}
                axisLine={{ stroke: '#c2c2c2' }}
                tickLine={false}
                minTickGap={24}
              />
              <YAxis
                ticks={ticks}
                domain={[0, ticks[ticks.length - 1]]}
                tickFormatter={(v: number) => money(v, currency, true)}
                tick={{ fontSize: 11, fill: '#666666' }}
                axisLine={false}
                tickLine={false}
                width={64}
              />
              <Tooltip content={<ChartTooltip currency={currency} />} cursor={{ fill: 'rgba(0,0,0,0.04)' }} />
              {flows.map((k, i) => (
                <Bar
                  key={k}
                  dataKey={k}
                  stackId="flows"
                  fill={FLOW_COLORS[k]}
                  stroke="#ffffff"
                  strokeWidth={1}
                  radius={i === flows.length - 1 ? [4, 4, 0, 0] : 0}
                  isAnimationActive={false}
                />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
