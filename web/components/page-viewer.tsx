"use client";

import * as React from "react";
import { ChevronLeftIcon, ChevronRightIcon } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { pageImageUrl, type Highlight } from "@/lib/api";

export interface PageViewerProps {
  jobId: string;
  pageCount: number;
  currentPage: number;
  onPageChange: (page: number) => void;
  highlights: Highlight[];
  positionUnknown?: boolean;
}

export function PageViewer({
  jobId,
  pageCount,
  currentPage,
  onPageChange,
  highlights,
  positionUnknown = false,
}: PageViewerProps) {
  const totalPages = Math.max(1, pageCount);
  const pageHighlights = highlights.filter((h) => h.page === currentPage);

  return (
    <Card className="gap-3 p-4">
      <div className="flex items-center justify-between gap-2 text-sm">
        <span className="font-medium">
          Page {currentPage} of {totalPages}
        </span>
        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={currentPage <= 1}
            onClick={() => onPageChange(currentPage - 1)}
            aria-label="Previous page"
          >
            <ChevronLeftIcon /> Prev
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={currentPage >= totalPages}
            onClick={() => onPageChange(currentPage + 1)}
            aria-label="Next page"
          >
            Next <ChevronRightIcon />
          </Button>
        </div>
      </div>

      {positionUnknown && (
        <Alert role="status" className="py-2">
          <AlertDescription className="text-xs">Position on the page is not known</AlertDescription>
        </Alert>
      )}

      <div className="relative w-full overflow-hidden rounded-md border bg-muted">
        {pageCount > 0 ? (
          <img
            src={pageImageUrl(jobId, currentPage)}
            alt={`Invoice page ${currentPage}`}
            className="block h-auto w-full select-none"
          />
        ) : (
          <div className="flex h-96 items-center justify-center text-sm text-muted-foreground">
            No rendered page image available
          </div>
        )}
        {pageHighlights.map((box, idx) => (
          <div
            key={idx}
            data-testid={box.primary ? "highlight-primary" : "highlight-box"}
            data-primary={box.primary ? "true" : "false"}
            style={{
              left: `${box.x * 100}%`,
              top: `${box.y * 100}%`,
              width: `${box.w * 100}%`,
              height: `${box.h * 100}%`,
            }}
            className={`pointer-events-none absolute rounded-xs transition-all ${
              box.primary
                ? "border-2 border-red-600 bg-red-500/25 ring-2 ring-red-600/40"
                : "border-2 border-amber-500 bg-amber-400/20"
            }`}
          />
        ))}
      </div>
    </Card>
  );
}
