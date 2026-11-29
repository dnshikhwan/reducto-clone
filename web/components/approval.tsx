"use client";

import * as React from "react";
import { Badge } from "@/components/ui/badge";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { ApprovalStatus } from "@/lib/api";

export const APPROVAL_LABELS: Record<ApprovalStatus, string> = {
  pending: "Pending",
  approved: "Approved",
  rejected: "Rejected",
};

const VARIANTS = {
  pending: "warning",
  approved: "success",
  rejected: "destructive",
} as const;

export function ApprovalBadge({ status }: { status: ApprovalStatus }) {
  return <Badge variant={VARIANTS[status]}>{APPROVAL_LABELS[status]}</Badge>;
}

// The chosen item is tinted like its badge.
const CHOSEN: Record<ApprovalStatus, string> = {
  pending:
    "data-[state=on]:bg-amber-100 data-[state=on]:text-amber-900 dark:data-[state=on]:bg-amber-950 dark:data-[state=on]:text-amber-200",
  approved:
    "data-[state=on]:bg-emerald-100 data-[state=on]:text-emerald-900 dark:data-[state=on]:bg-emerald-950 dark:data-[state=on]:text-emerald-200",
  rejected:
    "data-[state=on]:bg-red-100 data-[state=on]:text-red-900 dark:data-[state=on]:bg-red-950 dark:data-[state=on]:text-red-200",
};

/** Three choices, one on. `labels` renames them, for use as actions in a table row. */
export function ApprovalControl({
  status,
  onChange,
  disabled = false,
  labels = APPROVAL_LABELS,
  groupLabel = "Approval status",
}: {
  status: ApprovalStatus;
  onChange: (status: ApprovalStatus) => void;
  disabled?: boolean;
  labels?: Record<ApprovalStatus, string>;
  groupLabel?: string;
}) {
  return (
    <ToggleGroup
      type="single"
      variant="outline"
      size="sm"
      aria-label={groupLabel}
      value={status}
      disabled={disabled}
      // choosing the one already on sends "", which is not a new decision
      onValueChange={(next) => {
        if (next && next !== status) onChange(next as ApprovalStatus);
      }}
    >
      {(Object.keys(labels) as ApprovalStatus[]).map((option) => (
        <ToggleGroupItem key={option} value={option} className={`text-xs ${CHOSEN[option]}`}>
          {labels[option]}
        </ToggleGroupItem>
      ))}
    </ToggleGroup>
  );
}
