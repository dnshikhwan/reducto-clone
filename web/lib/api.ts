export interface PageBox {
  page: number;
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface Highlight extends PageBox {
  primary: boolean;
}

export interface Finding {
  text: string;
  detail: string;
  optional: boolean;
  highlights: Highlight[];
}

export type Outcome = "passed" | "failed" | "not_checked" | "not_found";

export interface Value {
  id: string;
  label: string;
  text: string | null;
  outcome: Outcome;
  boxes: PageBox[];
}

export interface LineItemGroup {
  section: string | null;
  values: Value[];
}

export interface ChargeEntry {
  label: string;
  value: Value;
}

export interface View {
  status: string;
  model_error: string | null;
  to_check: number;
  findings: {
    not_found: Finding[];
    doesnt_add_up: Finding[];
    couldnt_check: Finding[];
  };
  required: Value[];
  document: Value[];
  totals: Value[];
  line_items: LineItemGroup[];
  charges: ChargeEntry[];
  tax_summary: Value[][];
  raw_tables: string[][][];
}

export type ApprovalStatus = "pending" | "approved" | "rejected";

export interface Job {
  id: string;
  name: string;
  state: "queued" | "running" | "done" | "failed";
  stage: "reading" | "loading_model" | "labelling" | "checking" | null;
  questions: number;
  elapsed_seconds: number | null;
  queue_position: number | null;
  status: string | null;
  to_check: number | null;
  model_error: string | null;
  error: string | null;
  approval_status: ApprovalStatus;
  pages?: number;
  view?: View | null;
}

export interface State {
  paused: boolean;
  pausing: boolean;
  model: "not_loaded" | "loading" | "loaded";
  gpu: { used_mib: number; total_mib: number } | null;
  vision_model: string;
}

export interface ReportListItem {
  name: string;
  modified: string;
}

export interface FieldMetric {
  expected: number;
  predicted: number;
  correct: number;
  with_box: number;
  precision: number | null;
  recall: number | null;
  f1: number | null;
  provenance: number | null;
}

export interface FieldMetricsSummary extends FieldMetric {
  by_field: Record<string, FieldMetric>;
}

export interface ReportSummary {
  statuses: Record<string, number>;
  verified_but_wrong: number | null;
  cases: number;
  errors: number;
  model_errors?: number;
  cell_accuracy: number | null;
  number_recall: number | null;
  seconds_per_page: number | null;
  field_metrics?: FieldMetricsSummary;
  by_variant?: Record<string, ReportSummary>;
  by_layout?: Record<string, ReportSummary>;
}

export interface ReportCase {
  id: string;
  variant: string;
  doc_type: string;
  layout?: string;
  seconds: number;
  model_seconds?: number;
  pages: number;
  error: string | null;
  status: string | null;
  model_error?: string;
  score: {
    cells: number;
    cells_ok: number;
    nums: number;
    nums_found: number;
  };
  field_score?: {
    expected: number;
    predicted: number;
    correct: number;
    with_box: number;
  };
}

export interface Report {
  dataset: string;
  generated: boolean;
  cases: ReportCase[];
  summary: ReportSummary;
}

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data && typeof data.detail === "string") {
        detail = data.detail;
      }
    } catch {
      // ignore json parse error
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export async function uploadJob(file: File): Promise<Job> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch("/api/jobs", {
    method: "POST",
    body: form,
  });
  return handleResponse<Job>(res);
}

export async function listJobs(): Promise<Job[]> {
  const res = await fetch("/api/jobs");
  return handleResponse<Job[]>(res);
}

export async function getJob(id: string): Promise<Job> {
  const res = await fetch(`/api/jobs/${encodeURIComponent(id)}`);
  return handleResponse<Job>(res);
}

export function pageImageUrl(id: string, page: number): string {
  return `/api/jobs/${encodeURIComponent(id)}/pages/${page}.png`;
}

export async function deleteJob(id: string): Promise<void> {
  const res = await fetch(`/api/jobs/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
  await handleResponse<{ deleted: boolean }>(res);
}

export async function retryJob(id: string): Promise<Job> {
  const res = await fetch(`/api/jobs/${encodeURIComponent(id)}/retry`, {
    method: "POST",
  });
  return handleResponse<Job>(res);
}

export async function getState(): Promise<State> {
  const res = await fetch("/api/state");
  return handleResponse<State>(res);
}

export async function setQueuePaused(paused: boolean): Promise<State> {
  const res = await fetch("/api/queue", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ paused }),
  });
  return handleResponse<State>(res);
}

export async function listReports(): Promise<ReportListItem[]> {
  const res = await fetch("/api/reports");
  return handleResponse<ReportListItem[]>(res);
}

export async function getReport(name: string): Promise<Report> {
  const res = await fetch(`/api/reports/${encodeURIComponent(name)}`);
  return handleResponse<Report>(res);
}

export async function updateJobApproval(id: string, status: ApprovalStatus): Promise<Job> {
  const res = await fetch(`/api/jobs/${encodeURIComponent(id)}/approval`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ approval_status: status }),
  });
  return handleResponse<Job>(res);
}

export interface ExpenseCategory {
  name: string;
  amount: number;
}

export interface ExpenseItem {
  job_id: string;
  file_name: string;
  queued_at: number;
  verification_status: string;
  to_check: number;
  needs_review: boolean;
  approval_status: ApprovalStatus;
  invoice_number: string | null;
  vendor: string | null;
  customer: string | null;
  po_number: string | null;
  invoice_date_raw: string | null;
  invoice_date_iso: string;
  month: string;
  date_source: "invoice" | "uploaded";
  currency: string;
  net_total: number | null;
  total_tax: number | null;
  invoice_total: number | null;
  discounts: number | null;
  charges_total: number | null;
  categories: ExpenseCategory[];
}

export interface CurrencySummary {
  code: string;
  count: number;
  total_spend: number;
  net_total: number;
  total_tax: number;
  missing_total: number;
  pending: number;
  needs_review: number;
}

export interface ExpenseReport {
  currencies: CurrencySummary[];
  items: ExpenseItem[];
}

export async function fetchFinanceExpenses(): Promise<ExpenseReport> {
  const res = await fetch("/api/finance/expenses");
  return handleResponse<ExpenseReport>(res);
}
