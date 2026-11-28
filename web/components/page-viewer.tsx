"use client";

import * as React from "react";
import { Button } from "@/components/ui/button";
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
    <div className="space-y-3 rounded-lg border border-neutral-200 bg-white p-4 dark:border-neutral-800 dark:bg-neutral-900">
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
            &lt; Prev
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={currentPage >= totalPages}
            onClick={() => onPageChange(currentPage + 1)}
            aria-label="Next page"
          >
            Next &gt;
          </Button>
        </div>
      </div>

      {positionUnknown && (
        <div
          role="status"
          className="rounded-md border border-neutral-300 bg-neutral-100 px-3 py-2 text-xs text-neutral-700 dark:border-neutral-700 dark:bg-neutral-800 dark:text-neutral-300"
        >
          Position on the page is not known
        </div>
      )}

      <div className="relative w-full overflow-hidden rounded border border-neutral-200 bg-neutral-100 dark:border-neutral-800 dark:bg-neutral-950">
        {pageCount > 0 ? (
          <img
            src={pageImageUrl(jobId, currentPage)}
            alt={`Invoice page ${currentPage}`}
            className="block h-auto w-full select-none"
          />
        ) : (
          <div className="flex h-96 items-center justify-center text-sm text-neutral-500">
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
    </div>
  );
}
