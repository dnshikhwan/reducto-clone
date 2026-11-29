"use client";

import * as React from "react";
import { ApprovalBadge, ApprovalControl } from "@/components/approval";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { ApprovalStatus, ExpenseItem } from "@/lib/api";
import { csvFileName, formatMoney, toCsv } from "@/lib/finance";

const ACTIONS: Record<ApprovalStatus, string> = {
  approved: "Approve",
  rejected: "Reject",
  pending: "Pending",
};

function matches(item: ExpenseItem, query: string) {
  return [item.invoice_number, item.vendor, item.customer, item.po_number, item.file_name].some(
    (text) => text?.toLowerCase().includes(query)
  );
}

function download(items: ExpenseItem[], currency: string) {
  // the byte order mark makes Excel read the file as UTF-8
  const blob = new Blob(["﻿", toCsv(items)], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = csvFileName(currency, new Date());
  link.click();
  URL.revokeObjectURL(url);
}

function Verification({ item }: { item: ExpenseItem }) {
  const variant = !item.needs_review
    ? "success"
    : item.verification_status === "low_confidence"
      ? "destructive"
      : "warning";
  return (
    <div className="space-y-1">
      <Badge variant={variant}>{item.verification_status}</Badge>
      {item.to_check > 0 && (
        <div className="text-xs text-neutral-500">{item.to_check} to check</div>
      )}
    </div>
  );
}

export function ExpenseLedger({
  items,
  currency,
  onSetApproval,
  savingId = null,
}: {
  items: ExpenseItem[];
  currency: string;
  onSetApproval: (jobId: string, status: ApprovalStatus) => void;
  savingId?: string | null;
}) {
  const [query, setQuery] = React.useState("");
  const shown = items.filter((item) => !query.trim() || matches(item, query.trim().toLowerCase()));

  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-sm font-semibold">Expense ledger</h2>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="search"
            aria-label="Search ledger"
            placeholder="Search number, vendor, PO, file"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="h-8 w-64 rounded-md border border-neutral-300 bg-transparent px-2 text-sm dark:border-neutral-700"
          />
          <Button
            variant="outline"
            size="sm"
            disabled={shown.length === 0}
            onClick={() => download(shown, currency)}
          >
            Export CSV
          </Button>
        </div>
      </div>
      <div className="rounded-lg border border-neutral-200 bg-white dark:border-neutral-800 dark:bg-neutral-900">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Invoice #</TableHead>
              <TableHead>Date</TableHead>
              <TableHead>Vendor</TableHead>
              <TableHead>PO #</TableHead>
              <TableHead className="text-right">Net</TableHead>
              <TableHead className="text-right">Tax</TableHead>
              <TableHead className="text-right">Grand Total</TableHead>
              <TableHead>Verification Status</TableHead>
              <TableHead>Approval Status</TableHead>
              <TableHead>Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {shown.length === 0 && (
              <TableRow>
                <TableCell colSpan={10} className="text-center text-neutral-500">
                  No invoices match
                </TableCell>
              </TableRow>
            )}
            {shown.map((item) => (
              <TableRow key={item.job_id}>
                <TableCell>
                  <div className="font-medium">{item.invoice_number ?? "–"}</div>
                  <div className="max-w-40 truncate text-xs text-neutral-500" title={item.file_name}>
                    {item.file_name}
                  </div>
                </TableCell>
                <TableCell className="whitespace-nowrap">
                  {item.invoice_date_iso}
                  {item.date_source === "uploaded" && (
                    <div
                      className="text-xs text-neutral-500"
                      title="No readable invoice date, so the upload date is shown"
                    >
                      upload date
                    </div>
                  )}
                </TableCell>
                <TableCell>
                  <div className="max-w-52 truncate" title={item.vendor ?? undefined}>
                    {item.vendor ?? "Unknown vendor"}
                  </div>
                </TableCell>
                <TableCell>{item.po_number ?? "–"}</TableCell>
                {[item.net_total, item.total_tax, item.invoice_total].map((amount, i) => (
                  <TableCell key={i} className="whitespace-nowrap text-right tabular-nums">
                    {formatMoney(amount, currency)}
                  </TableCell>
                ))}
                <TableCell>
                  <Verification item={item} />
                </TableCell>
                <TableCell>
                  <ApprovalBadge status={item.approval_status} />
                </TableCell>
                <TableCell>
                  <div className="flex flex-col items-start gap-1">
                    <ApprovalControl
                      status={item.approval_status}
                      labels={ACTIONS}
                      groupLabel={`Decision for ${item.invoice_number ?? item.file_name}`}
                      disabled={savingId === item.job_id}
                      onChange={(status) => onSetApproval(item.job_id, status)}
                    />
                    <a
                      href={`/job/?id=${encodeURIComponent(item.job_id)}`}
                      className="text-xs font-medium underline-offset-4 hover:underline"
                    >
                      View invoice
                    </a>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </section>
  );
}
