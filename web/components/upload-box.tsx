"use client";

import * as React from "react";
import { Upload } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { uploadJob, type Job } from "@/lib/api";
import { cn } from "@/lib/utils";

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
      <Card
        role="group"
        aria-label="Drop PDF, PNG or JPEG files here to upload"
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        // the button's own click arrives here too
        onClick={() => inputRef.current?.click()}
        className={cn(
          "cursor-pointer items-center gap-2 border-2 border-dashed p-6 text-center transition-colors",
          // the theme's border colour is too faint for a dashed line on white
          dragging
            ? "border-primary bg-accent"
            : "border-muted-foreground/50 hover:border-muted-foreground dark:border-border dark:hover:border-ring"
        )}
      >
        <Upload className="h-6 w-6 text-muted-foreground" />
        <p className="text-sm font-medium">
          {uploading ? "Uploading…" : "Drop PDF, PNG or JPEG invoice files here, or click to browse"}
        </p>
        <p className="text-xs text-muted-foreground">
          Up to 50 MB per file · Runs locally one at a time
        </p>
        <Button type="button" variant="outline" size="sm">
          Browse files
        </Button>
      </Card>
      {/* outside the card, so that opening the picker does not click the card again */}
      <input
        ref={inputRef}
        type="file"
        multiple
        accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"
        data-testid="file-input"
        aria-hidden="true"
        tabIndex={-1}
        className="sr-only"
        onChange={(e) => {
          if (e.target.files) {
            void handleFiles(e.target.files);
            e.target.value = "";
          }
        }}
      />
      {errors.length > 0 && (
        <Alert variant="destructive">
          <AlertDescription>
            <ul className="list-disc space-y-1 pl-4">
              {errors.map((err, idx) => (
                <li key={idx}>{err}</li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      )}
    </div>
  );
}
