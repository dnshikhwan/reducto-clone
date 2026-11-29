"use client";

/** shadcn charts (recharts), bundled with the app: nothing is loaded from outside. */
import * as React from "react";
import { Bar, BarChart, CartesianGrid, LabelList, Rectangle, ReferenceLine, XAxis, YAxis } from "recharts";
import { ChevronDownIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  ChartContainer,
  ChartLegend,
  ChartLegendContent,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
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
const NET = "var(--chart-1)";
const TAX = "var(--chart-2)";
const OTHER = "var(--chart-3)";
const DISCOUNT = "var(--chart-4)";

const PARTS = ["net", "tax", "other"] as const;
type Part = (typeof PARTS)[number];

const MONTHLY = {
  net: { label: "Net", color: NET },
  tax: { label: "Tax", color: TAX },
  other: { label: "Charges, rounding and unsplit", color: OTHER },
} satisfies ChartConfig;

const AMOUNT = { amount: { label: "Amount", color: NET } } satisfies ChartConfig;

const COMPACT = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });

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
    <Card className={cn("min-w-0 gap-3 py-4", className)}>
      <CardHeader className="px-4">
        <CardTitle className="text-sm">
          <h3>{title}</h3>
        </CardTitle>
        {note && <CardDescription className="text-xs">{note}</CardDescription>}
      </CardHeader>
      <CardContent className="px-4">{children}</CardContent>
    </Card>
  );
}

function Empty() {
  return <p className="py-6 text-center text-sm text-muted-foreground">Nothing to chart</p>;
}

/** One line of a tooltip: colour key, name, amount. */
function TooltipRow({ color, label, value }: { color: string; label: React.ReactNode; value: string }) {
  return (
    <div className="flex w-full items-center gap-2 whitespace-nowrap">
      <span className="size-2.5 shrink-0 rounded-[2px]" style={{ background: color }} />
      <span className="text-muted-foreground">{label}</span>
      <span className="ml-auto pl-2 font-medium tabular-nums">{value}</span>
    </div>
  );
}

/** A stacked segment: only the end of each stack is rounded, and the upper one carries the total. */
function monthSegment(part: Part, showTotal: boolean) {
  return function Segment(props: any) {
    const month: MonthSpend = props.payload;
    const value = month[part];
    const end = [...PARTS].reverse().find((p) => (value < 0 ? month[p] < 0 : month[p] > 0)) === part;
    return (
      <g>
        <Rectangle {...props} radius={end && value !== 0 ? [4, 4, 0, 0] : 0} />
        {showTotal && end && value > 0 && month.total !== 0 && (
          <text
            x={props.x + props.width / 2}
            y={props.y - 6}
            textAnchor="middle"
            className="fill-muted-foreground"
          >
            {COMPACT.format(month.total)}
          </text>
        )}
      </g>
    );
  };
}

function MonthlyTrend({ months, currency }: { months: MonthSpend[]; currency: string }) {
  const showTotal = months.length <= 12;
  return (
    <div className="space-y-2">
      <ChartContainer config={MONTHLY} className="aspect-auto h-64 w-full">
        <BarChart accessibilityLayer data={months} stackOffset="sign" margin={{ top: 16 }}>
          <CartesianGrid vertical={false} />
          <XAxis dataKey="month" tickLine={false} axisLine={false} tickMargin={8} minTickGap={8} />
          <YAxis
            tickLine={false}
            axisLine={false}
            width={52}
            tickFormatter={(value: number) => COMPACT.format(value)}
          />
          <ReferenceLine y={0} stroke="var(--border)" />
          <ChartTooltip
            itemSorter={(item) => PARTS.indexOf(item.dataKey as Part)}
            content={
              <ChartTooltipContent
                formatter={(value, name, item, index) => (
                  <>
                    <TooltipRow
                      color={MONTHLY[name as Part].color}
                      label={MONTHLY[name as Part].label}
                      value={formatMoney(Number(value), currency)}
                    />
                    {index === PARTS.length - 1 && (
                      <div className="flex w-full justify-between gap-2 border-t pt-1.5 font-medium">
                        <span>Total</span>
                        <span className="tabular-nums">
                          {formatMoney((item.payload as MonthSpend).total, currency)}
                        </span>
                      </div>
                    )}
                  </>
                )}
              />
            }
          />
          <ChartLegend
            verticalAlign="top"
            itemSorter={null}
            content={<ChartLegendContent className="flex-wrap" />}
          />
          {PARTS.map((part) => (
            <Bar
              key={part}
              dataKey={part}
              stackId="month"
              fill={`var(--color-${part})`}
              // a thin gap of surface between stacked segments
              stroke="var(--card)"
              strokeWidth={1}
              maxBarSize={26}
              isAnimationActive={false}
              shape={monthSegment(part, showTotal)}
            />
          ))}
        </BarChart>
      </ChartContainer>
      <Collapsible>
        <CollapsibleTrigger asChild>
          <Button variant="ghost" size="sm" className="group text-muted-foreground">
            Show as a table
            <ChevronDownIcon className="transition-transform group-data-[state=open]:rotate-180" />
          </Button>
        </CollapsibleTrigger>
        <CollapsibleContent>
          <Table className="mt-2 max-w-2xl text-xs tabular-nums">
            <TableHeader>
              <TableRow>
                <TableHead>Month</TableHead>
                {["Net", "Tax", "Other", "Total"].map((head) => (
                  <TableHead key={head} className="text-right">
                    {head}
                  </TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {months.map((m) => (
                <TableRow key={m.month}>
                  <TableCell>{m.month}</TableCell>
                  {[m.net, m.tax, m.other, m.total].map((amount, i) => (
                    <TableCell key={i} className="text-right">
                      {formatMoney(amount, currency)}
                    </TableCell>
                  ))}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CollapsibleContent>
      </Collapsible>
    </div>
  );
}

interface BarRow {
  name: string;
  amount: number;
  note?: string;
  color: string;
}

/** The amount just past the end of its bar, on one line: recharts would wrap it to the bar. */
function endLabel({ x, y, width, height, value }: any) {
  const back = Number(width) < 0;
  return (
    <text
      x={Number(x) + Number(width) + (back ? -6 : 6)}
      y={Number(y) + Number(height) / 2}
      textAnchor={back ? "end" : "start"}
      dominantBaseline="central"
      className="fill-foreground"
    >
      {value}
    </text>
  );
}

/** Horizontal bars from a shared zero, the name on the axis and the amount at the end. */
function BarList({ rows, currency }: { rows: BarRow[]; currency: string }) {
  const data = rows.map((row) => {
    const amount = formatMoney(row.amount, currency);
    return {
      ...row,
      label: row.note ? `${amount} · ${row.note.replace(" of spend", "")}` : amount,
      description: `${row.name}: ${amount}${row.note ? `, ${row.note}` : ""}`,
    };
  });
  const low = Math.min(0, ...rows.map((r) => r.amount));
  const high = Math.max(0, ...rows.map((r) => r.amount));
  const labelWidth = Math.max(...data.map((d) => d.label.length)) * 6.5 + 8;

  return (
    <ChartContainer config={AMOUNT} className="aspect-auto w-full" style={{ height: rows.length * 40 + 8 }}>
      <BarChart
        accessibilityLayer
        layout="vertical"
        data={data}
        margin={{ top: 4, bottom: 4, left: 0, right: labelWidth }}
      >
        <XAxis
          type="number"
          hide
          domain={[low, high]}
          padding={{ left: low < 0 ? labelWidth : 0 }}
        />
        <YAxis
          type="category"
          dataKey="name"
          width={120}
          interval={0}
          tickLine={false}
          axisLine={false}
          tickFormatter={(name: string) => (name.length > 36 ? `${name.slice(0, 35)}…` : name)}
        />
        {low < 0 && <ReferenceLine x={0} stroke="var(--border)" />}
        <ChartTooltip
          cursor={false}
          content={
            <ChartTooltipContent
              hideLabel
              formatter={(_value, _name, item) => (
                <TooltipRow
                  color={item.payload.color}
                  label={item.payload.name}
                  value={item.payload.label}
                />
              )}
            />
          }
        />
        <Bar
          dataKey="amount"
          barSize={12}
          minPointSize={1}
          isAnimationActive={false}
          shape={(props: any) => (
            <Rectangle
              {...props}
              fill={props.payload.color}
              radius={[0, 4, 4, 0]}
              role="img"
              aria-label={props.payload.description}
            />
          )}
        >
          <LabelList dataKey="label" content={endLabel} />
        </Bar>
      </BarChart>
    </ChartContainer>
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
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <ChartCard
        title="Monthly expense trend"
        note="Grand totals by invoice month"
        className="lg:col-span-2"
      >
        {months.length ? <MonthlyTrend months={months} currency={currency} /> : <Empty />}
      </ChartCard>
      <ChartCard title="Spend by vendor" note="Grand totals, largest first">
        {vendors.length ? <BarList rows={vendors} currency={currency} /> : <Empty />}
      </ChartCard>
      <ChartCard title="Spend by category" note="Line net amounts by section heading, plus charges; tax not included">
        {categories.length ? <BarList rows={categories} currency={currency} /> : <Empty />}
      </ChartCard>
      <ChartCard title="Net, tax, charges and discounts" className="lg:col-span-2">
        {split.some((s) => s.amount !== 0) ? <BarList rows={split} currency={currency} /> : <Empty />}
      </ChartCard>
    </div>
  );
}
