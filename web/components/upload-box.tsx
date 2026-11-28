"use client";

import * as React from "react";
import { Upload } from "lucide-react";
import { uploadJob, type Job } from "@/lib/api";

export interface UploadBoxProps {
  onUploaded?: (jobs: Job[]) => void;
}

export function UploadBox({ onUploaded }: UploadBoxProps) {
  const [dragging, setDragging] = React.useState(false);
  const [uploading, setUploading] = React.useState(false);
  const [errors, setErrors] = React.useState<string[]>([]);
  const inputRef = React.useRef<HTMLInputElement | null>(null);

  async function handleFiles(fileList: FileList | File[]) {
    const files = Array.from(fileList);
    if (files.length === 0) return;

    setUploading(true);
    setErrors([]);
    const created: Job[] = [];
    const refusals: string[] = [];

    for (const file of files) {
      try {
        const job = await uploadJob(file);
        created.push(job);
      } catch (err) {
        const reason = err instanceof Error ? err.message : "Upload failed";
        refusals.push(`${file.name}: ${reason}`);
      }
    }

    setUploading(false);
    setErrors(refusals);
    if (created.length > 0 && onUploaded) {
      onUploaded(created);
    }
  }

  function onDrop(e: React.DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setDragging(false);
    if (e.dataTransfer?.files) {
      void handleFiles(e.dataTransfer.files);
    }
  }

  return (
    <div className="space-y-2">
      <div
        role="button"
        tabIndex={0}
        aria-label="Drop PDF, PNG or JPEG files here to upload"
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            inputRef.current?.click();
          }
        }}
        className={`flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed p-6 text-center transition-colors ${
          dragging
            ? "border-neutral-900 bg-neutral-100 dark:border-neutral-100 dark:bg-neutral-800"
            : "border-neutral-300 hover:border-neutral-400 dark:border-neutral-700 dark:hover:border-neutral-600"
        }`}
      >
        <Upload className="mb-2 h-6 w-6 text-neutral-500" />
        <p className="text-sm font-medium">
          {uploading ? "Uploading…" : "Drop PDF, PNG or JPEG invoice files here, or click to browse"}
        </p>
        <p className="mt-1 text-xs text-neutral-500">Up to 50 MB per file · Runs locally one at a time</p>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
          data-testid="file-input"
          className="hidden"
          onChange={(e) => {
            if (e.target.files) {
              void handleFiles(e.target.files);
              e.target.value = "";
            }
          }}
        />
      </div>
      {errors.length > 0 && (
        <div role="alert" className="rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/60 dark:text-red-200">
          <ul className="list-disc pl-4 space-y-1">
            {errors.map((err, idx) => (
              <li key={idx}>{err}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
