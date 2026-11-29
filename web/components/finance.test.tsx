import * as React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NavHeader } from "./nav-header";
import { JobList } from "./job-list";
import { ResultView } from "./invoice-fields";
import type { Job, View } from "@/lib/api";
import * as api from "@/lib/api";

function makeJob(overrides: Partial<Job> = {}): Job {
  return {
    id: "j1",
    name: "inv-a.pdf",
    state: "done",
    stage: null,
    questions: 0,
    elapsed_seconds: 1,
    queue_position: null,
    status: "verified",
    to_check: 0,
    model_error: null,
    error: null,
    approval_status: "pending",
    ...overrides,
  };
}

const EMPTY_VIEW: View = {
  status: "verified",
  model_error: null,
  to_check: 0,
  findings: { not_found: [], doesnt_add_up: [], couldnt_check: [] },
  required: [],
  document: [],
  totals: [],
  line_items: [],
  charges: [],
  tax_summary: [],
  raw_tables: [],
};

describe("Navigation and approval", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("the header links the three screens and marks the active one", () => {
    render(<NavHeader active="finance" title="Expenses" />);
    expect(screen.getByRole("link", { name: "Admin / Upload" })).toHaveAttribute("href", "/");
    expect(screen.getByRole("link", { name: "Accuracy" })).toHaveAttribute("href", "/accuracy/");
    const finance = screen.getByRole("link", { name: "Finance / Expenses" });
    expect(finance).toHaveAttribute("href", "/finance/");
    expect(finance).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Accuracy" })).not.toHaveAttribute("aria-current");
  });

  it("the job list shows the approval badge of finished jobs only", () => {
    render(
      <JobList
        jobs={[
          makeJob({ id: "1", approval_status: "approved" }),
          makeJob({ id: "2", approval_status: "rejected" }),
          makeJob({ id: "3", state: "queued", status: null }),
        ]}
      />
    );
    expect(screen.getByText("Approved")).toBeInTheDocument();
    expect(screen.getByText("Rejected")).toBeInTheDocument();
    expect(screen.queryByText("Pending")).toBeNull();
  });

  it("the result screen shows the current decision and reports a new one", () => {
    const decide = vi.fn();
    render(
      <ResultView job={makeJob({ view: EMPTY_VIEW, pages: 1 })} onSetApproval={decide} />
    );
    const group = screen.getByRole("group", { name: "Approval status" });
    expect(group).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Pending" })).toHaveAttribute("aria-pressed", "true");

    fireEvent.click(screen.getByRole("button", { name: "Approved" }));
    expect(decide).toHaveBeenCalledWith("approved");
  });

  it("updateJobApproval sends a PATCH with the new status", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response(JSON.stringify(makeJob({ approval_status: "rejected" }))));

    const job = await api.updateJobApproval("j 1", "rejected");

    expect(job.approval_status).toBe("rejected");
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/jobs/j%201/approval");
    expect(init?.method).toBe("PATCH");
    expect(JSON.parse(init?.body as string)).toEqual({ approval_status: "rejected" });
  });
});
