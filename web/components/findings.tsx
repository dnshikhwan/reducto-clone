"use client";

import * as React from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { Finding, View } from "@/lib/api";
import { cn } from "@/lib/utils";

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
          <Card key={key} className="gap-2 py-4">
            <CardHeader className="px-4">
              <CardTitle className="text-sm">
                <h2>{title}</h2>
              </CardTitle>
            </CardHeader>
            <CardContent className="px-4">
              {items.length === 0 ? (
                <p className="text-xs text-muted-foreground">None</p>
              ) : (
                <ul className="space-y-1.5">
                  {items.map((item, idx) => {
                    const isSelected = selectedFinding === item;
                    return (
                      <li key={idx}>
                        <Button
                          type="button"
                          variant="outline"
                          aria-pressed={isSelected}
                          onClick={() => onSelectFinding(item)}
                          className={cn(
                            "h-auto w-full flex-col items-start gap-0.5 py-2 text-left whitespace-normal",
                            isSelected && "border-primary bg-accent dark:border-primary dark:bg-accent"
                          )}
                        >
                          <span>{item.text}</span>
                          {item.detail && (
                            <span className="text-xs font-normal text-muted-foreground">
                              {item.detail}
                            </span>
                          )}
                        </Button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}
