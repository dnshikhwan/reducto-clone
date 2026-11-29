"use client";

import * as React from "react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { setQueuePaused, type State } from "@/lib/api";

export interface GpuPanelProps {
  state: State | null;
  onStateChange?: (next: State) => void;
}

function formatGb(mib: number): string {
  const gb = mib / 1024;
  const rounded = Math.round(gb * 10) / 10;
  return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(1);
}

function formatModelState(model: State["model"]): string {
  switch (model) {
    case "loaded":
      return "Qwen loaded";
    case "loading":
      return "Qwen loading";
    default:
      return "Qwen not loaded";
  }
}

export function GpuPanel({ state, onStateChange }: GpuPanelProps) {
  const [busy, setBusy] = React.useState(false);

  if (!state) {
    return (
      <Card className="px-4 py-3 text-sm">
        <span>GPU: loading state…</span>
      </Card>
    );
  }

  const memoryText = state.gpu
    ? `${formatGb(state.gpu.used_mib)} of ${formatGb(state.gpu.total_mib)} GB`
    : "memory unknown";

  const buttonLabel = state.pausing
    ? "Pausing after this job"
    : state.paused
    ? "Resume"
    : "Pause queue";

  async function handleToggle() {
    if (!state || busy) return;
    setBusy(true);
    try {
      const nextPaused = !(state.paused || state.pausing);
      const updated = await setQueuePaused(nextPaused);
      onStateChange?.(updated);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="flex-row flex-wrap items-center justify-between gap-4 px-4 py-3 text-sm">
      <div className="flex flex-col gap-1.5">
        <span className="font-medium">
          GPU: {formatModelState(state.model)} · {memoryText}
        </span>
        {state.gpu && state.gpu.total_mib > 0 && (
          <Progress
            aria-label="GPU memory used"
            value={(state.gpu.used_mib / state.gpu.total_mib) * 100}
          />
        )}
        <span className="text-xs text-muted-foreground">Vision model: {state.vision_model}</span>
      </div>
      <Button
        variant={state.paused || state.pausing ? "default" : "outline"}
        size="sm"
        disabled={busy || state.pausing}
        onClick={() => void handleToggle()}
      >
        {buttonLabel}
      </Button>
    </Card>
  );
}
