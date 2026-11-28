"use client";

import * as React from "react";
import { Button } from "@/components/ui/button";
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
      <div className="flex items-center justify-between rounded-lg border border-neutral-200 px-4 py-3 text-sm dark:border-neutral-800">
        <span>GPU: loading state…</span>
      </div>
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
    <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-neutral-200 bg-white px-4 py-3 text-sm dark:border-neutral-800 dark:bg-neutral-900">
      <div className="flex flex-wrap items-center gap-3">
        <span className="font-medium">
          GPU: {formatModelState(state.model)} · {memoryText}
        </span>
        <span className="text-xs text-neutral-500 dark:text-neutral-400">
          Vision model: {state.vision_model}
        </span>
      </div>
      <Button
        variant={state.paused || state.pausing ? "default" : "outline"}
        size="sm"
        disabled={busy || state.pausing}
        onClick={() => void handleToggle()}
      >
        {buttonLabel}
      </Button>
    </div>
  );
}
