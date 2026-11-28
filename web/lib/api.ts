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

export interface ReportSummary {
  statuses: Record<string, number>;
  verified_but_wrong: number | null;
  cases: number;
  errors: number;
  model_errors?: number;
  cell_accuracy: number | null;
  number_recall: number | null;
  seconds_per_page: number | null;
  by_variant?: Record<string, ReportSummary>;
}

export interface ReportCase {
  id: string;
  variant: string;
  doc_type: string;
  seconds: number;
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
