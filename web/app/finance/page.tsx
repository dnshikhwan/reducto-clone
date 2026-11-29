"use client";

import * as React from "react";
import { ExpenseCharts } from "@/components/expense-charts";
import { ExpenseLedger } from "@/components/expense-ledger";
import { NavHeader } from "@/components/nav-header";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  fetchFinanceExpenses,
  updateJobApproval,
  type ApprovalStatus,
  type ExpenseReport,
} from "@/lib/api";
import {
  currencyLabel,
  filterItems,
  formatMoney,
  NO_FILTERS,
  summarize,
  type Filters,
} from "@/lib/finance";

function Field({ id, label, children }: { id: string; label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={id} className="text-xs text-muted-foreground">
        {label}
      </Label>
      {children}
    </div>
  );
}

function Choice({
  id,
  label,
  value,
  options,
  onChange,
}: {
  id: string;
  label: string;
  value: string;
  options: [value: string, label: string][];
  onChange: (value: string) => void;
}) {
  return (
    <Field id={id} label={label}>
      <Select value={value} onValueChange={onChange}>
        <SelectTrigger id={id} className="w-40">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {options.map(([option, text]) => (
            <SelectItem key={option} value={option}>
              {text}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </Field>
  );
}

function Kpi({
  label,
  value,
  children,
}: {
  label: string;
  value: string;
  children?: React.ReactNode;
}) {
  return (
    <Card role="group" aria-label={label} className="gap-1 p-4">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="text-2xl font-semibold tracking-tight">{value}</p>
      <div className="space-y-1 text-xs text-muted-foreground">{children}</div>
    </Card>
  );
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

export default function FinancePage() {
  const [report, setReport] = React.useState<ExpenseReport | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [chosen, setChosen] = React.useState<string | null>(null);
  const [filters, setFilters] = React.useState<Filters>(NO_FILTERS);
  const [savingId, setSavingId] = React.useState<string | null>(null);
  // A reply that was asked for before the latest decision would undo it on screen.
  const generation = React.useRef(0);

  const refresh = React.useCallback(async () => {
    const asked = generation.current;
    try {
      const data = await fetchFinanceExpenses();
      if (asked === generation.current) {
        setReport(data);
        setError(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Server not reachable");
    }
  }, []);

  React.useEffect(() => {
    void refresh();
    const onFocus = () => void refresh();
    window.addEventListener("focus", onFocus);
    const timer = setInterval(onFocus, 15000);
    return () => {
      window.removeEventListener("focus", onFocus);
      clearInterval(timer);
    };
  }, [refresh]);

  async function setApproval(jobId: string, status: ApprovalStatus) {
    setSavingId(jobId);
    try {
      const job = await updateJobApproval(jobId, status);
      generation.current += 1;
      setReport(
        (current) =>
          current && {
            ...current,
            items: current.items.map((item) =>
              item.job_id === jobId ? { ...item, approval_status: job.approval_status } : item
            ),
          }
      );
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the decision");
    } finally {
      setSavingId(null);
    }
  }

  const currencies = report?.currencies ?? [];
  const currency = currencies.find((c) => c.code === chosen)?.code ?? currencies[0]?.code ?? null;
  const items = report && currency ? filterItems(report.items, currency, filters) : [];
  const sum = summarize(items);
  const money = (amount: number | null) => formatMoney(amount, currency ?? "UNSPECIFIED");
  const share = (amount: number) =>
    sum.totalSpend ? `${Math.round((amount / sum.totalSpend) * 100)}%` : "0%";
  const change = (part: Partial<Filters>) => setFilters((f) => ({ ...f, ...part }));

  return (
    <main className="mx-auto max-w-7xl space-y-6 p-6">
      <NavHeader
        active="finance"
        title="Expenses"
        description="Company expenses from every invoice that has finished processing"
      />

      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {!report ? (
        !error && <p className="text-sm text-muted-foreground">Loading expenses…</p>
      ) : !currency ? (
        <Card className="p-8 text-center text-sm text-muted-foreground">
          No finished invoices yet. Upload one on the Admin / Upload tab.
        </Card>
      ) : (
        <Tabs value={currency} onValueChange={setChosen} className="gap-6">
          <section aria-label="Filters" className="flex flex-wrap items-end gap-4">
            <TabsList aria-label="Currency" className="h-auto flex-wrap">
              {currencies.map((c) => (
                <TabsTrigger key={c.code} value={c.code}>
                  {currencyLabel(c.code)} ({c.count})
                </TabsTrigger>
              ))}
            </TabsList>
            <Choice
              id="filter-verification"
              label="Verification"
              value={filters.verification}
              options={[
                ["all", "All"],
                ["verified", "Verified only"],
                ["needs_review", "Needs review"],
              ]}
              onChange={(value) => change({ verification: value as Filters["verification"] })}
            />
            <Choice
              id="filter-approval"
              label="Approval"
              value={filters.approval}
              options={[
                ["all", "All"],
                ["approved", "Approved"],
                ["pending", "Pending"],
                ["rejected", "Rejected"],
              ]}
              onChange={(value) => change({ approval: value as Filters["approval"] })}
            />
            <Field id="filter-from" label="From">
              <Input
                id="filter-from"
                type="date"
                className="w-40"
                value={filters.from}
                onChange={(e) => change({ from: e.target.value })}
              />
            </Field>
            <Field id="filter-to" label="To">
              <Input
                id="filter-to"
                type="date"
                className="w-40"
                value={filters.to}
                onChange={(e) => change({ to: e.target.value })}
              />
            </Field>
            <Field id="filter-vendor" label="Vendor">
              <Input
                id="filter-vendor"
                type="search"
                className="w-48"
                placeholder="Any vendor"
                value={filters.vendor}
                onChange={(e) => change({ vendor: e.target.value })}
              />
            </Field>
          </section>

          <TabsContent value={currency} className="space-y-6">
            <section aria-label="Summary" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Kpi label="Total spend" value={money(sum.totalSpend)}>
                <p>
                  Verified {money(sum.verifiedSpend)} ({share(sum.verifiedSpend)}) · Needs review{" "}
                  {money(sum.reviewSpend)} ({share(sum.reviewSpend)})
                </p>
                {sum.rejectedSpend !== 0 && <p>Includes {money(sum.rejectedSpend)} rejected</p>}
                {sum.missingTotal > 0 && (
                  <p>{plural(sum.missingTotal, "invoice")} without a grand total, not counted</p>
                )}
              </Kpi>
              <Kpi label="Net spend" value={money(sum.netTotal)}>
                <p>Total tax {money(sum.totalTax)}</p>
              </Kpi>
              <Kpi label="Invoices processed" value={String(sum.count)}>
                <p>Average {money(sum.averageSpend)} per invoice</p>
              </Kpi>
              <Kpi label="Action required" value={String(sum.pending)}>
                <p>{plural(sum.pending, "pending approval")}</p>
                <p>{sum.needsReview} needing review</p>
              </Kpi>
            </section>

            <ExpenseCharts items={items} currency={currency} />
            <ExpenseLedger
              key={currency}
              items={items}
              currency={currency}
              savingId={savingId}
              onSetApproval={(id, status) => void setApproval(id, status)}
            />
          </TabsContent>
        </Tabs>
      )}
    </main>
  );
}
