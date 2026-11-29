"use client";

import * as React from "react";
import { ApprovalControl } from "@/components/approval";
import { Badge } from "@/components/ui/badge";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableRow } from "@/components/ui/table";
import { PageViewer } from "@/components/page-viewer";
import { Findings } from "@/components/findings";
import type {
  ApprovalStatus,
  Finding,
  Highlight,
  Job,
  LineItemGroup,
  Outcome,
  Value,
  View,
} from "@/lib/api";
import { cn } from "@/lib/utils";

export interface InvoiceFieldsProps {
  view: View;
  selectedValueId: string | null;
  onSelectValue: (value: Value) => void;
}

export function formatOutcome(outcome: Outcome): string {
  switch (outcome) {
    case "passed":
      return "✓ passed";
    case "failed":
      return "✗ failed";
    case "not_found":
      return "not found";
    case "not_checked":
    default:
      return "? not checked";
  }
}

function outcomeVariant(outcome: Outcome): "success" | "destructive" | "warning" | "secondary" {
  switch (outcome) {
    case "passed":
      return "success";
    case "failed":
      return "destructive";
    case "not_found":
      return "warning";
    case "not_checked":
    default:
      return "secondary";
  }
}

function ValueButton({
  value,
  selected,
  onSelect,
}: {
  value: Value;
  selected: boolean;
  onSelect: (value: Value) => void;
}) {
  return (
    <Button
      type="button"
      variant="outline"
      aria-pressed={selected}
      onClick={() => onSelect(value)}
      className={cn(
        "h-auto w-full justify-between gap-3 py-2 text-left whitespace-normal",
        selected && "border-primary bg-accent dark:border-primary dark:bg-accent"
      )}
    >
      <span className="min-w-0">
        <span className="block text-xs font-normal text-muted-foreground">{value.label}</span>
        <span className="block truncate">
          {value.text !== null && value.text !== "" ? value.text : "–"}
        </span>
      </span>
      <Badge variant={outcomeVariant(value.outcome)}>{formatOutcome(value.outcome)}</Badge>
    </Button>
  );
}

function groupLineItemsBySection(
  items: LineItemGroup[]
): { section: string | null; items: LineItemGroup[] }[] {
  const groups: { section: string | null; items: LineItemGroup[] }[] = [];
  for (const item of items) {
    const last = groups[groups.length - 1];
    if (last && last.section === item.section) {
      last.items.push(item);
    } else {
      groups.push({ section: item.section, items: [item] });
    }
  }
  return groups;
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Card className="gap-3 py-4">
      <CardHeader className="px-4">
        <CardTitle className="text-sm">
          <h3>{title}</h3>
        </CardTitle>
      </CardHeader>
      <CardContent className="px-4">{children}</CardContent>
    </Card>
  );
}

export function InvoiceFields({
  view,
  selectedValueId,
  onSelectValue,
}: InvoiceFieldsProps) {
  const sectionGroups = groupLineItemsBySection(view.line_items);

  return (
    <div className="space-y-4">
      <Section title="Required fields">
        <div className="grid gap-2 sm:grid-cols-2">
          {view.required.map((val) => (
            <ValueButton
              key={`req-${val.id}`}
              value={val}
              selected={selectedValueId === val.id}
              onSelect={onSelectValue}
            />
          ))}
        </div>
      </Section>

      <Section title="Document details">
        <div className="grid gap-2 sm:grid-cols-2">
          {view.document.map((val) => (
            <ValueButton
              key={val.id}
              value={val}
              selected={selectedValueId === val.id}
              onSelect={onSelectValue}
            />
          ))}
        </div>
      </Section>

      {view.line_items.length > 0 && (
        <Section title="Line items">
          <div className="space-y-4">
            {sectionGroups.map((group, gIdx) => (
              <div key={gIdx} className="space-y-2">
                {group.section && (
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                    {group.section}
                  </h4>
                )}
                <div className="space-y-2">
                  {group.items.map((item, iIdx) => (
                    <div
                      key={iIdx}
                      className="rounded-md border p-3"
                    >
                      <div className="grid gap-2 sm:grid-cols-2">
                        {item.values
                          .filter((v) => !v.id.endsWith(".section"))
                          .map((val) => (
                            <ValueButton
                              key={val.id}
                              value={val}
                              selected={selectedValueId === val.id}
                              onSelect={onSelectValue}
                            />
                          ))}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </Section>
      )}

      <Section title="Totals">
        <div className="grid gap-2 sm:grid-cols-2">
          {view.totals.map((val) => (
            <ValueButton
              key={val.id}
              value={val}
              selected={selectedValueId === val.id}
              onSelect={onSelectValue}
            />
          ))}
        </div>
      </Section>

      {view.charges.length > 0 && (
        <Section title="Charges">
          <div className="grid gap-2 sm:grid-cols-2">
            {view.charges.map((charge) => (
              <ValueButton
                key={charge.value.id}
                value={charge.value}
                selected={selectedValueId === charge.value.id}
                onSelect={onSelectValue}
              />
            ))}
          </div>
        </Section>
      )}

      {view.tax_summary.length > 0 && (
        <Section title="Tax summary">
          <div className="space-y-2">
            {view.tax_summary.map((row, rIdx) => (
              <div key={rIdx} className="grid gap-2 sm:grid-cols-4">
                {row.map((val) => (
                  <ValueButton
                    key={val.id}
                    value={val}
                    selected={selectedValueId === val.id}
                    onSelect={onSelectValue}
                  />
                ))}
              </div>
            ))}
          </div>
        </Section>
      )}

      {view.model_error && view.raw_tables.length > 0 && (
        <Section title="Tables read by Docling">
          <div className="space-y-4">
            {view.raw_tables.map((table, tIdx) => (
              <div key={tIdx} className="rounded-md border">
                <Table className="text-xs">
                  <TableBody>
                    {table.map((row, rIdx) => (
                      <TableRow key={rIdx}>
                        {row.map((cell, cIdx) => (
                          <TableCell key={cIdx} className="whitespace-normal">
                            {cell}
                          </TableCell>
                        ))}
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            ))}
          </div>
        </Section>
      )}
    </div>
  );
}

export function ResultView({
  job,
  onRetry,
  onSetApproval,
  savingApproval = false,
}: {
  job: Job;
  onRetry?: () => void;
  onSetApproval?: (status: ApprovalStatus) => void;
  savingApproval?: boolean;
}) {
  const [currentPage, setCurrentPage] = React.useState(1);
  const [highlights, setHighlights] = React.useState<Highlight[]>([]);
  const [selectedFinding, setSelectedFinding] = React.useState<Finding | null>(null);
  const [selectedValueId, setSelectedValueId] = React.useState<string | null>(null);
  const [positionUnknown, setPositionUnknown] = React.useState(false);

  const view = job.view;

  function handleSelectFinding(finding: Finding) {
    setSelectedFinding(finding);
    setSelectedValueId(null);
    if (finding.highlights.length > 0) {
      setPositionUnknown(false);
      setHighlights(finding.highlights);
      const primary = finding.highlights.find((h) => h.primary) ?? finding.highlights[0];
      setCurrentPage(primary.page);
    } else {
      setHighlights([]);
      setPositionUnknown(true);
    }
  }

  function handleSelectValue(value: Value) {
    setSelectedValueId(value.id);
    setSelectedFinding(null);
    if (value.boxes.length > 0) {
      setPositionUnknown(false);
      const boxes: Highlight[] = value.boxes.map((b, i) => ({
        ...b,
        primary: i === 0,
      }));
      setHighlights(boxes);
      setCurrentPage(boxes[0].page);
    } else {
      setHighlights([]);
      setPositionUnknown(true);
    }
  }

  if (!view) {
    return (
      <Card className="gap-3 p-6 text-sm">
        {job.state === "failed" ? (
          <div className="space-y-3">
            <p className="font-medium text-destructive">Failed: {job.error ?? "Unknown error"}</p>
            {onRetry && (
              <Button variant="outline" size="sm" onClick={onRetry}>
                Retry
              </Button>
            )}
          </div>
        ) : (
          <p>
            Processing {job.name} ({job.stage ?? job.state}
            {job.questions > 0 ? `, ${job.questions} questions` : ""}
            {job.elapsed_seconds !== null ? `, ${job.elapsed_seconds} s` : ""})…
          </p>
        )}
      </Card>
    );
  }

  const checkHeadline =
    view.to_check === 0
      ? "Nothing to check"
      : view.to_check === 1
      ? "1 thing to check"
      : `${view.to_check} things to check`;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">
            {checkHeadline} · {job.name} · {view.status}
          </h1>
          {view.model_error && (
            <Alert className="mt-2 text-amber-700 dark:text-amber-300">
              <AlertDescription className="text-current">
                Model unavailable: {view.model_error}
              </AlertDescription>
            </Alert>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {job.state === "done" && onSetApproval && (
            <ApprovalControl
              status={job.approval_status}
              onChange={onSetApproval}
              disabled={savingApproval}
            />
          )}
          {view.model_error && onRetry && (
            <Button variant="outline" size="sm" onClick={onRetry}>
              Retry
            </Button>
          )}
        </div>
      </div>

      <div className="grid gap-6 min-[900px]:grid-cols-2 min-[900px]:items-start">
        <PageViewer
          jobId={job.id}
          pageCount={job.pages ?? 1}
          currentPage={currentPage}
          onPageChange={setCurrentPage}
          highlights={highlights}
          positionUnknown={positionUnknown}
        />
        <div className="space-y-6">
          <Findings
            findings={view.findings}
            selectedFinding={selectedFinding}
            onSelectFinding={handleSelectFinding}
          />
          <InvoiceFields
            view={view}
            selectedValueId={selectedValueId}
            onSelectValue={handleSelectValue}
          />
        </div>
      </div>
    </div>
  );
}
