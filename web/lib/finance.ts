/** Filtering, summing and CSV for the finance screen. One currency at a time, always. */
import type { ApprovalStatus, ExpenseItem } from "@/lib/api";

export interface Filters {
  verification: "all" | "verified" | "needs_review";
  approval: "all" | ApprovalStatus;
  from: string; // YYYY-MM-DD, or empty
  to: string;
  vendor: string;
}

export const NO_FILTERS: Filters = {
  verification: "all",
  approval: "all",
  from: "",
  to: "",
  vendor: "",
};

export function currencyLabel(code: string): string {
  return code === "UNSPECIFIED" ? "Unknown" : code;
}

const AMOUNT = new Intl.NumberFormat("en-US", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 3,
});

export function formatMoney(amount: number | null, currency: string): string {
  if (amount === null) return "–";
  const text = AMOUNT.format(amount);
  return currency === "UNSPECIFIED" ? text : `${currency} ${text}`;
}

/** Add money in thousandths, so that 0.1 + 0.2 stays 0.3. */
export function addMoney(amounts: (number | null)[]): number {
  return amounts.reduce<number>((sum, a) => sum + Math.round((a ?? 0) * 1000), 0) / 1000;
}

export function filterItems(
  items: ExpenseItem[],
  currency: string,
  filters: Filters
): ExpenseItem[] {
  const vendor = filters.vendor.trim().toLowerCase();
  return items.filter(
    (item) =>
      item.currency === currency &&
      (filters.verification === "all" ||
        item.needs_review === (filters.verification === "needs_review")) &&
      (filters.approval === "all" || item.approval_status === filters.approval) &&
      (!filters.from || item.invoice_date_iso >= filters.from) &&
      (!filters.to || item.invoice_date_iso <= filters.to) &&
      (!vendor || (item.vendor ?? "").toLowerCase().includes(vendor))
  );
}

export function summarize(items: ExpenseItem[]) {
  const spend = (list: ExpenseItem[]) => addMoney(list.map((i) => i.invoice_total));
  const withTotal = items.filter((i) => i.invoice_total !== null).length;
  const totalSpend = spend(items);
  return {
    count: items.length,
    totalSpend,
    netTotal: addMoney(items.map((i) => i.net_total)),
    totalTax: addMoney(items.map((i) => i.total_tax)),
    verifiedSpend: spend(items.filter((i) => !i.needs_review)),
    reviewSpend: spend(items.filter((i) => i.needs_review)),
    rejectedSpend: spend(items.filter((i) => i.approval_status === "rejected")),
    missingTotal: items.length - withTotal,
    averageSpend: withTotal ? Math.round((totalSpend / withTotal) * 1000) / 1000 : null,
    pending: items.filter((i) => i.approval_status === "pending").length,
    needsReview: items.filter((i) => i.needs_review).length,
  };
}

export interface MonthSpend {
  month: string;
  net: number;
  tax: number;
  other: number; // charges, rounding, and totals printed without a net or tax figure
  total: number;
}

function monthNumber(month: string): number {
  const [year, number] = month.split("-").map(Number);
  return year * 12 + number - 1;
}

function monthName(n: number): string {
  return `${Math.floor(n / 12)}-${String((n % 12) + 1).padStart(2, "0")}`;
}

/** Grand totals by month, oldest first. Gaps are filled unless that would pass `maxFilled`. */
export function monthlySeries(items: ExpenseItem[], maxFilled = 24): MonthSpend[] {
  const counted = items.filter((i) => i.invoice_total !== null);
  if (counted.length === 0) return [];
  const present = [...new Set(counted.map((i) => i.month))].sort();
  const first = monthNumber(present[0]);
  const span = monthNumber(present[present.length - 1]) - first + 1;
  const months =
    span <= maxFilled ? Array.from({ length: span }, (_, i) => monthName(first + i)) : present;
  return months.map((month) => {
    const inMonth = counted.filter((i) => i.month === month);
    const net = addMoney(inMonth.map((i) => i.net_total));
    const tax = addMoney(inMonth.map((i) => i.total_tax));
    const total = addMoney(inMonth.map((i) => i.invoice_total));
    return { month, net, tax, other: addMoney([total, -net, -tax]), total };
  });
}

export interface Amount {
  name: string;
  amount: number;
}

function largestFirst(rows: Amount[], limit: number, others: (n: number) => string): Amount[] {
  const sorted = [...rows].sort((a, b) => b.amount - a.amount);
  if (sorted.length <= limit + 1) return sorted; // never fold a single row
  const rest = sorted.slice(limit);
  return [
    ...sorted.slice(0, limit),
    { name: others(rest.length), amount: addMoney(rest.map((r) => r.amount)) },
  ];
}

export function vendorSpend(items: ExpenseItem[], limit = 8): (Amount & { share: number })[] {
  const vendors = new Map<string, Amount>();
  for (const item of items) {
    if (item.invoice_total === null) continue;
    const name = item.vendor?.trim().replace(/\s+/g, " ") || "Unknown vendor";
    const key = name.toLowerCase();
    const row = vendors.get(key) ?? { name, amount: 0 };
    vendors.set(key, { ...row, amount: addMoney([row.amount, item.invoice_total]) });
  }
  const total = addMoney([...vendors.values()].map((v) => v.amount));
  return largestFirst([...vendors.values()], limit, (n) => `${n} other vendors`).map((row) => ({
    ...row,
    share: total ? row.amount / total : 0,
  }));
}

export function categorySpend(items: ExpenseItem[], limit = 8): Amount[] {
  const categories = new Map<string, number>();
  for (const { name, amount } of items.flatMap((i) => i.categories)) {
    categories.set(name, addMoney([categories.get(name) ?? 0, amount]));
  }
  const rows = [...categories].map(([name, amount]) => ({ name, amount }));
  return largestFirst(rows, limit, (n) => `${n} other categories`);
}

export function breakdown(items: ExpenseItem[]) {
  return {
    net: addMoney(items.map((i) => i.net_total)),
    tax: addMoney(items.map((i) => i.total_tax)),
    charges: addMoney(items.map((i) => i.charges_total)),
    discounts: addMoney(items.map((i) => i.discounts)),
  };
}

function csvText(value: string | null): string {
  let text = value ?? "";
  // Invoice text is untrusted: a spreadsheet would run a cell that starts like a formula.
  if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

function csvAmount(amount: number | null): string {
  if (amount === null) return "";
  return Math.round(amount * 1000) % 10 ? amount.toFixed(3) : amount.toFixed(2);
}

const CSV_COLUMNS: [string, (i: ExpenseItem) => string][] = [
  ["Invoice #", (i) => csvText(i.invoice_number)],
  ["Date", (i) => i.invoice_date_iso],
  ["Date from", (i) => i.date_source],
  ["Vendor", (i) => csvText(i.vendor)],
  ["Customer", (i) => csvText(i.customer)],
  ["PO #", (i) => csvText(i.po_number)],
  ["Currency", (i) => currencyLabel(i.currency)],
  ["Net", (i) => csvAmount(i.net_total)],
  ["Tax", (i) => csvAmount(i.total_tax)],
  ["Discounts", (i) => csvAmount(i.discounts)],
  ["Charges", (i) => csvAmount(i.charges_total)],
  ["Grand total", (i) => csvAmount(i.invoice_total)],
  ["Verification", (i) => i.verification_status],
  ["To check", (i) => String(i.to_check)],
  ["Approval", (i) => i.approval_status],
  ["File", (i) => csvText(i.file_name)],
];

export function toCsv(items: ExpenseItem[]): string {
  const rows = [
    CSV_COLUMNS.map(([name]) => name),
    ...items.map((item) => CSV_COLUMNS.map(([, cell]) => cell(item))),
  ];
  return rows.map((row) => row.join(",")).join("\r\n") + "\r\n";
}

export function csvFileName(currency: string, today: Date): string {
  const two = (n: number) => String(n).padStart(2, "0");
  const date = `${today.getFullYear()}-${two(today.getMonth() + 1)}-${two(today.getDate())}`;
  return `expenses-${currencyLabel(currency)}-${date}.csv`;
}
