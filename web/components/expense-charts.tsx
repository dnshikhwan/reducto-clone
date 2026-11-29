"use client";

/** Charts drawn as plain SVG: no chart library and nothing loaded from outside. */
import * as React from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { ExpenseItem } from "@/lib/api";
import {
  breakdown,
  categorySpend,
  formatMoney,
  monthlySeries,
  vendorSpend,
  type MonthSpend,
} from "@/lib/finance";
import { cn } from "@/lib/utils";

// Colour follows the measure in every chart (see globals.css).
const NET = "var(--series-1)";
const TAX = "var(--series-2)";
const OTHER = "var(--series-3)";
const DISCOUNT = "var(--series-4)";

const PARTS = [
  { key: "net", label: "Net", color: NET },
  { key: "tax", label: "Tax", color: TAX },
  { key: "other", label: "Charges, rounding and unsplit", color: OTHER },
] as const;

function ChartCard({
  title,
  note,
  className,
  children,
}: {
  title: string;
  note?: string;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <Card className={cn("min-w-0", className)}>
      <CardHeader>
        <CardTitle className="text-sm">{title}</CardTitle>
        {note && <p className="text-xs text-neutral-500 dark:text-neutral-400">{note}</p>}
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

function Empty() {
  return <p className="py-6 text-center text-sm text-neutral-500">Nothing to chart</p>;
}

function useWidth(fallback: number) {
  const ref = React.useRef<HTMLDivElement>(null);
  const [width, setWidth] = React.useState(fallback);
  React.useEffect(() => {
    const node = ref.current;
    if (!node || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width > 0) setWidth(entry.contentRect.width);
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

/** About four round steps covering low..high, which always include zero. */
function ticks(low: number, high: number): number[] {
  const raw = (high - low || 1) / 4;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw) ?? raw;
  const result: number[] = [];
  for (let i = Math.floor(low / step); i <= Math.ceil(high / step); i++) result.push(i * step);
  return result;
}

const COMPACT = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });

/** A column segment with its far end rounded; `up` says which end that is. */
function segment(x: number, y: number, w: number, h: number, round: boolean, up: boolean) {
  const r = round ? Math.min(4, h, w / 2) : 0;
  return up
    ? `M${x},${y + h}V${y + r}q0,${-r} ${r},${-r}h${w - 2 * r}q${r},0 ${r},${r}V${y + h}Z`
    : `M${x},${y}V${y + h - r}q0,${r} ${r},${r}h${w - 2 * r}q${r},0 ${r},${-r}V${y}Z`;
}

function monthDescription(m: MonthSpend, currency: string) {
  return (
    `${m.month}: net ${formatMoney(m.net, currency)}, tax ${formatMoney(m.tax, currency)}, ` +
    `other ${formatMoney(m.other, currency)}, total ${formatMoney(m.total, currency)}`
  );
}

function MonthlyTrend({ months, currency }: { months: MonthSpend[]; currency: string }) {
  const [ref, width] = useWidth(720);
  const [active, setActive] = React.useState<number | null>(null);
  const height = 240;
  const margin = { top: 20, right: 8, bottom: 24, left: 52 };
  const plotWidth = Math.max(width - margin.left - margin.right, months.length * 12);
  const plotHeight = height - margin.top - margin.bottom;

  const above = months.map((m) => PARTS.reduce((s, p) => s + Math.max(m[p.key], 0), 0));
  const below = months.map((m) => PARTS.reduce((s, p) => s + Math.min(m[p.key], 0), 0));
  const scale = ticks(Math.min(0, ...below), Math.max(0, ...above));
  const [low, high] = [scale[0], scale[scale.length - 1]];
  const y = (value: number) => margin.top + ((high - value) / (high - low || 1)) * plotHeight;
  const band = plotWidth / Math.max(months.length, 1);
  const barWidth = Math.min(24, band * 0.6);
  const labelEvery = Math.ceil(56 / band);
  const hovered = active === null ? null : months[active];

  return (
    <div className="space-y-2">
      <ul className="flex flex-wrap gap-4 text-xs text-neutral-600 dark:text-neutral-400">
        {PARTS.map((part) => (
          <li key={part.key} className="flex items-center gap-1.5">
            <span className="inline-block size-2.5 rounded-sm" style={{ background: part.color }} />
            {part.label}
          </li>
        ))}
      </ul>
      <div ref={ref} className="relative overflow-x-auto">
        <svg width={margin.left + plotWidth + margin.right} height={height} className="block text-[11px]">
          {scale.map((tick) => (
            <g key={tick}>
              <line
                x1={margin.left}
                x2={margin.left + plotWidth}
                y1={y(tick)}
                y2={y(tick)}
                stroke={tick === 0 ? "var(--chart-axis)" : "var(--chart-grid)"}
              />
              <text x={margin.left - 6} y={y(tick) + 4} textAnchor="end" fill="var(--chart-ink)">
                {COMPACT.format(tick)}
              </text>
            </g>
          ))}
          {months.map((m, i) => {
            const x = margin.left + i * band + (band - barWidth) / 2;
            let up = 0;
            let down = 0;
            const drawn = PARTS.filter((p) => m[p.key] !== 0);
            const lastUp = [...drawn].reverse().find((p) => m[p.key] > 0)?.key;
            const lastDown = [...drawn].reverse().find((p) => m[p.key] < 0)?.key;
            return (
              <g key={m.month} opacity={active === null || active === i ? 1 : 0.55}>
                {drawn.map((part) => {
                  const value = m[part.key];
                  const isUp = value > 0;
                  const from = isUp ? up : down;
                  const to = from + value;
                  if (isUp) up = to;
                  else down = to;
                  const top = y(Math.max(from, to));
                  const full = Math.abs(y(from) - y(to));
                  // a 2px gap of surface between stacked segments
                  const gap = from !== 0 && full > 3 ? 2 : 0;
                  return (
                    <path
                      key={part.key}
                      d={segment(
                        x,
                        isUp ? top : top + gap,
                        barWidth,
                        full - gap,
                        part.key === (isUp ? lastUp : lastDown),
                        isUp
                      )}
                      fill={part.color}
                    />
                  );
                })}
                {months.length <= 12 && m.total !== 0 && (
                  <text x={x + barWidth / 2} y={y(above[i]) - 6} textAnchor="middle" fill="var(--chart-ink)">
                    {COMPACT.format(m.total)}
                  </text>
                )}
                {i % labelEvery === 0 && (
                  <text x={x + barWidth / 2} y={height - 6} textAnchor="middle" fill="var(--chart-ink)">
                    {m.month}
                  </text>
                )}
                <rect
                  x={margin.left + i * band}
                  y={margin.top}
                  width={band}
                  height={plotHeight}
                  fill="transparent"
                  tabIndex={0}
                  role="img"
                  aria-label={monthDescription(m, currency)}
                  onPointerEnter={() => setActive(i)}
                  onPointerLeave={() => setActive(null)}
                  onFocus={() => setActive(i)}
                  onBlur={() => setActive(null)}
                />
              </g>
            );
          })}
        </svg>
        {hovered && active !== null && (
          <div
            className="pointer-events-none absolute top-0 rounded-md border border-neutral-200 bg-white p-2 text-xs shadow-md dark:border-neutral-700 dark:bg-neutral-900"
            style={
              active < months.length / 2
                ? { left: margin.left + (active + 1) * band }
                : { right: width - margin.left - active * band }
            }
          >
            <p className="font-semibold">{hovered.month}</p>
            {PARTS.map((part) => (
              <p key={part.key} className="flex items-center gap-1.5 whitespace-nowrap">
                <span className="inline-block h-0.5 w-3" style={{ background: part.color }} />
                <strong>{formatMoney(hovered[part.key], currency)}</strong>
                <span className="text-neutral-500">{part.label}</span>
              </p>
            ))}
            <p className="mt-1 whitespace-nowrap">
              <strong>{formatMoney(hovered.total, currency)}</strong>{" "}
              <span className="text-neutral-500">Total</span>
            </p>
          </div>
        )}
      </div>
      <details className="text-xs">
        <summary className="cursor-pointer text-neutral-500">Show as a table</summary>
        <table className="mt-2 w-full max-w-xl text-right tabular-nums">
          <thead>
            <tr>
              <th className="text-left">Month</th>
              <th>Net</th>
              <th>Tax</th>
              <th>Other</th>
              <th>Total</th>
            </tr>
          </thead>
          <tbody>
            {months.map((m) => (
              <tr key={m.month}>
                <td className="text-left">{m.month}</td>
                <td>{formatMoney(m.net, currency)}</td>
                <td>{formatMoney(m.tax, currency)}</td>
                <td>{formatMoney(m.other, currency)}</td>
                <td>{formatMoney(m.total, currency)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}

interface BarRow {
  name: string;
  amount: number;
  note?: string;
  color: string;
}

/** Horizontal bars with the name and amount written above each, from a shared zero. */
function BarList({ rows, currency }: { rows: BarRow[]; currency: string }) {
  const low = Math.min(0, ...rows.map((r) => r.amount));
  const high = Math.max(0, ...rows.map((r) => r.amount));
  const span = high - low || 1;
  const zero = (-low / span) * 100;
  return (
    <ul className="space-y-2.5">
      {rows.map((row) => {
        const size = (Math.abs(row.amount) / span) * 100;
        const description = `${row.name}: ${formatMoney(row.amount, currency)}${
          row.note ? `, ${row.note}` : ""
        }`;
        return (
          <li key={row.name} title={description} aria-label={description} className="group">
            <div className="flex items-baseline justify-between gap-3 text-xs">
              <span className="truncate">{row.name}</span>
              <span className="shrink-0 tabular-nums">
                <strong>{formatMoney(row.amount, currency)}</strong>
                {row.note && <span className="ml-1.5 text-neutral-500">{row.note}</span>}
              </span>
            </div>
            <svg width="100%" height="8" className="mt-1 block group-hover:brightness-110" aria-hidden="true">
              <rect
                x={`${row.amount < 0 ? zero - size : zero}%`}
                width={`${size}%`}
                height="8"
                rx="4"
                fill={row.color}
              />
              {/* square at the baseline, rounded at the far end */}
              {size > 1 && (
                <rect
                  x={`${row.amount < 0 ? zero - 1 : zero}%`}
                  width="1%"
                  height="8"
                  fill={row.color}
                />
              )}
              {low < 0 && <line x1={`${zero}%`} x2={`${zero}%`} y1="0" y2="8" stroke="var(--chart-axis)" />}
            </svg>
          </li>
        );
      })}
    </ul>
  );
}

export function ExpenseCharts({ items, currency }: { items: ExpenseItem[]; currency: string }) {
  const months = monthlySeries(items);
  const vendors = vendorSpend(items).map((v) => ({
    name: v.name,
    amount: v.amount,
    note: `${(v.share * 100).toFixed(1)}% of spend`,
    color: NET,
  }));
  const categories = categorySpend(items).map((c) => ({ ...c, color: NET }));
  const parts = breakdown(items);
  const split = [
    { name: "Net", amount: parts.net, color: NET },
    { name: "Tax", amount: parts.tax, color: TAX },
    { name: "Charges", amount: parts.charges, color: OTHER },
    { name: "Discounts (already taken off)", amount: parts.discounts, color: DISCOUNT },
  ];

  return (
    <div className="viz-root grid grid-cols-1 gap-4 md:grid-cols-2">
      <ChartCard
        title="Monthly expense trend"
        note="Grand totals by invoice month"
        className="md:col-span-2"
      >
        {months.length ? <MonthlyTrend months={months} currency={currency} /> : <Empty />}
      </ChartCard>
      <ChartCard title="Spend by vendor" note="Grand totals, largest first">
        {vendors.length ? <BarList rows={vendors} currency={currency} /> : <Empty />}
      </ChartCard>
      <ChartCard title="Spend by category" note="Line net amounts by section heading, plus charges; tax not included">
        {categories.length ? <BarList rows={categories} currency={currency} /> : <Empty />}
      </ChartCard>
      <ChartCard title="Net, tax, charges and discounts" className="md:col-span-2">
        {split.some((s) => s.amount !== 0) ? <BarList rows={split} currency={currency} /> : <Empty />}
      </ChartCard>
    </div>
  );
}
