import * as React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { JobList } from "./job-list";
import { GpuPanel } from "./gpu-panel";
import { UploadBox } from "./upload-box";
import * as api from "@/lib/api";

vi.mock("@/lib/api", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api")>("@/lib/api");
  return {
    ...actual,
    uploadJob: vi.fn(),
    deleteJob: vi.fn(),
    retryJob: vi.fn(),
    setQueuePaused: vi.fn(),
  };
});

function makeJob(overrides: Partial<api.Job>): api.Job {
  return {
    id: "1",
    name: "inv-a.pdf",
    state: "done",
    stage: null,
    questions: 0,
    elapsed_seconds: 12,
    queue_position: null,
    status: "verified",
    to_check: 0,
    model_error: null,
    error: null,
    approval_status: "pending",
    ...overrides,
  };
}

describe("Dashboard upload, job list and GPU panel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('job list shows "2 to check · low_confidence" for a done job', () => {
    render(
      <JobList
        jobs={[makeJob({ id: "1", name: "inv-a.pdf", to_check: 2, status: "low_confidence" })]}
      />
    );
    expect(screen.getByText("2 to check · low_confidence")).toBeInTheDocument();
  });

  it('job list shows "Nothing to check · verified" when to_check is 0', () => {
    render(
      <JobList
        jobs={[makeJob({ id: "1", name: "inv-ok.pdf", to_check: 0, status: "verified" })]}
      />
    );
    expect(screen.getByText("Nothing to check · verified")).toBeInTheDocument();
  });

  it('queued job shows "Queued (1st)"; running shows the stage, question count and elapsed seconds', () => {
    render(
      <JobList
        jobs={[
          makeJob({
            id: "1",
            name: "inv-b.pdf",
            state: "running",
            stage: "labelling",
            questions: 3,
            elapsed_seconds: 40,
          }),
          makeJob({
            id: "2",
            name: "inv-c.png",
            state: "queued",
            queue_position: 1,
            elapsed_seconds: null,
          }),
        ]}
      />
    );
    expect(screen.getByText("Queued (1st)")).toBeInTheDocument();
    expect(screen.getByText("Labelling, 3 questions, 40 s")).toBeInTheDocument();
  });

  it("failed job and model_error job offer Retry; running job has Delete disabled", () => {
    render(
      <JobList
        jobs={[
          makeJob({ id: "1", name: "failed.pdf", state: "failed", error: "corrupt" }),
          makeJob({ id: "2", name: "nomodel.pdf", state: "done", model_error: "missing" }),
          makeJob({ id: "3", name: "running.pdf", state: "running", stage: "reading" }),
        ]}
      />
    );
    const retries = screen.getAllByRole("button", { name: "Retry" });
    expect(retries).toHaveLength(2);
    const deletes = screen.getAllByRole("button", { name: "Delete" });
    expect(deletes[0]).not.toBeDisabled();
    expect(deletes[1]).not.toBeDisabled();
    expect(deletes[2]).toBeDisabled();
  });

  it("Delete asks first, and only the confirmation deletes", async () => {
    const mockedDelete = vi.mocked(api.deleteJob).mockResolvedValue();
    const onRefresh = vi.fn();
    render(<JobList jobs={[makeJob({ id: "9", name: "old.pdf" })]} onRefresh={onRefresh} />);

    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(screen.getByRole("alertdialog")).toHaveTextContent('Delete "old.pdf"?');
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(mockedDelete).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete invoice" }));
    await waitFor(() => expect(onRefresh).toHaveBeenCalled());
    expect(mockedDelete).toHaveBeenCalledWith("9");
  });

  it("dropping three files, one refused: two are uploaded and the refusal's reason is shown", async () => {
    const mockedUpload = vi.mocked(api.uploadJob);
    mockedUpload.mockImplementation(async (file: File) => {
      if (file.name === "bad.exe") {
        throw new Error("Only PDF, PNG and JPEG files are supported");
      }
      return makeJob({ id: file.name, name: file.name, state: "queued" });
    });

    const onUploaded = vi.fn();
    render(<UploadBox onUploaded={onUploaded} />);

    const input = screen.getByTestId("file-input");
    const files = [
      new File(["%PDF-1"], "one.pdf", { type: "application/pdf" }),
      new File(["MZ"], "bad.exe", { type: "application/octet-stream" }),
      new File(["%PDF-1"], "two.pdf", { type: "application/pdf" }),
    ];
    fireEvent.change(input, { target: { files } });

    await waitFor(() => {
      expect(mockedUpload).toHaveBeenCalledTimes(3);
    });
    expect(onUploaded).toHaveBeenCalledWith([
      expect.objectContaining({ name: "one.pdf" }),
      expect.objectContaining({ name: "two.pdf" }),
    ]);
    expect(
      screen.getByText(/bad\.exe: Only PDF, PNG and JPEG files are supported/)
    ).toBeInTheDocument();
  });

  it('gpu panel: "5.1 of 6 GB"; "memory unknown" when gpu is null; "Vision model: not used yet"', () => {
    const { rerender } = render(
      <GpuPanel
        state={{
          paused: false,
          pausing: false,
          model: "loaded",
          gpu: { used_mib: 5222, total_mib: 6144 },
          vision_model: "not used yet",
        }}
      />
    );
    expect(screen.getByText(/5\.1 of 6 GB/)).toBeInTheDocument();
    expect(screen.getByText(/Vision model: not used yet/)).toBeInTheDocument();

    rerender(
      <GpuPanel
        state={{
          paused: false,
          pausing: false,
          model: "not_loaded",
          gpu: null,
          vision_model: "not used yet",
        }}
      />
    );
    expect(screen.getByText(/memory unknown/)).toBeInTheDocument();
  });

  it('pause button reads "Pause queue", "Pausing after this job" while pausing, "Resume" when paused', () => {
    const base: api.State = {
      paused: false,
      pausing: false,
      model: "loaded",
      gpu: null,
      vision_model: "not used yet",
    };
    const { rerender } = render(<GpuPanel state={base} />);
    expect(screen.getByRole("button", { name: "Pause queue" })).toBeInTheDocument();

    rerender(<GpuPanel state={{ ...base, paused: true, pausing: true }} />);
    expect(screen.getByRole("button", { name: "Pausing after this job" })).toBeDisabled();

    rerender(<GpuPanel state={{ ...base, paused: true, pausing: false }} />);
    expect(screen.getByRole("button", { name: "Resume" })).toBeInTheDocument();
  });

  it("there is no control that starts or stops the model", () => {
    render(
      <GpuPanel
        state={{
          paused: false,
          pausing: false,
          model: "not_loaded",
          gpu: null,
          vision_model: "not used yet",
        }}
      />
    );
    expect(screen.queryByRole("button", { name: /start|stop|load|unload/i })).toBeNull();
  });
});
