"use client";

import * as React from "react";
import { ExpenseCharts } from "@/components/expense-charts";
import { ExpenseLedger } from "@/components/expense-ledger";
import { NavHeader } from "@/components/nav-header";
import { Card } from "@/components/ui/card";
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

const FIELD =
  "h-9 rounded-md border border-neutral-300 bg-white px-2 text-sm dark:border-neutral-700 dark:bg-neutral-900";

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-xs text-neutral-500 dark:text-neutral-400">
      {label}
      {children}
    </label>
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
    <Card role="group" aria-label={label} className="space-y-1 p-4">
      <p className="text-xs text-neutral-500 dark:text-neutral-400">{label}</p>
      <p className="text-2xl font-semibold tracking-tight">{value}</p>
      <div className="text-xs text-neutral-500 dark:text-neutral-400">{children}</div>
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
        <div
          role="alert"
          className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/60 dark:text-red-200"
        >
          {error}
        </div>
      )}

      {!report ? (
        !error && <p className="text-sm text-neutral-500">Loading expenses…</p>
      ) : !currency ? (
        <p className="rounded-lg border border-neutral-200 p-8 text-center text-sm text-neutral-500 dark:border-neutral-800">
          No finished invoices yet. Upload one on the Admin / Upload tab.
        </p>
      ) : (
        <>
          <section aria-label="Filters" className="flex flex-wrap items-end gap-4">
            <div role="tablist" aria-label="Currency" className="flex gap-1">
              {currencies.map((c) => (
                <button
                  key={c.code}
                  type="button"
                  role="tab"
                  aria-selected={c.code === currency}
                  onClick={() => setChosen(c.code)}
                  className={`h-9 rounded-md border px-3 text-sm font-medium ${
                    c.code === currency
                      ? "border-neutral-900 bg-neutral-900 text-neutral-50 dark:border-neutral-100 dark:bg-neutral-100 dark:text-neutral-900"
                      : "border-neutral-300 dark:border-neutral-700"
                  }`}
                >
                  {currencyLabel(c.code)} ({c.count})
                </button>
              ))}
            </div>
            <Field label="Verification">
              <select
                className={FIELD}
                value={filters.verification}
                onChange={(e) =>
                  change({ verification: e.target.value as Filters["verification"] })
                }
              >
                <option value="all">All</option>
                <option value="verified">Verified only</option>
                <option value="needs_review">Needs review</option>
              </select>
            </Field>
            <Field label="Approval">
              <select
                className={FIELD}
                value={filters.approval}
                onChange={(e) => change({ approval: e.target.value as Filters["approval"] })}
              >
                <option value="all">All</option>
                <option value="approved">Approved</option>
                <option value="pending">Pending</option>
                <option value="rejected">Rejected</option>
              </select>
            </Field>
            <Field label="From">
              <input
                type="date"
                className={FIELD}
                value={filters.from}
                onChange={(e) => change({ from: e.target.value })}
              />
            </Field>
            <Field label="To">
              <input
                type="date"
                className={FIELD}
                value={filters.to}
                onChange={(e) => change({ to: e.target.value })}
              />
            </Field>
            <Field label="Vendor">
              <input
                type="search"
                className={FIELD}
                placeholder="Any vendor"
                value={filters.vendor}
                onChange={(e) => change({ vendor: e.target.value })}
              />
            </Field>
          </section>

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
        </>
      )}
    </main>
  );
}
