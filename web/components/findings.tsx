"use client";

import * as React from "react";
import type { Finding, View } from "@/lib/api";

export interface FindingsProps {
  findings: View["findings"];
  selectedFinding: Finding | null;
  onSelectFinding: (finding: Finding) => void;
}

const SECTIONS: {
  key: keyof View["findings"];
  title: "Not found" | "Doesn't add up" | "Couldn't be checked";
}[] = [
  { key: "not_found", title: "Not found" },
  { key: "doesnt_add_up", title: "Doesn't add up" },
  { key: "couldnt_check", title: "Couldn't be checked" },
];

export function Findings({
  findings,
  selectedFinding,
  onSelectFinding,
}: FindingsProps) {
  return (
    <div className="space-y-4">
      {SECTIONS.map(({ key, title }) => {
        const items = findings[key];
        return (
          <section
            key={key}
            className="rounded-lg border border-neutral-200 bg-white p-4 dark:border-neutral-800 dark:bg-neutral-900"
          >
            <h2 className="text-sm font-semibold tracking-tight">{title}</h2>
            {items.length === 0 ? (
              <p className="mt-1 text-xs text-neutral-500">None</p>
            ) : (
              <ul className="mt-2 space-y-1.5">
                {items.map((item, idx) => {
                  const isSelected = selectedFinding === item;
                  return (
                    <li key={idx}>
                      <button
                        type="button"
                        onClick={() => onSelectFinding(item)}
                        className={`w-full rounded-md border px-3 py-2 text-left text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neutral-400 ${
                          isSelected
                            ? "border-neutral-900 bg-neutral-100 dark:border-neutral-100 dark:bg-neutral-800"
                            : "border-neutral-200 hover:bg-neutral-50 dark:border-neutral-800 dark:hover:bg-neutral-800/50"
                        }`}
                      >
                        <div className="font-medium">{item.text}</div>
                        {item.detail && (
                          <div className="mt-0.5 text-xs text-neutral-500 dark:text-neutral-400">
                            {item.detail}
                          </div>
                        )}
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        );
      })}
    </div>
  );
}
