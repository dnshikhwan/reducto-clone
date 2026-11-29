import * as React from "react";
import { cn } from "@/lib/utils";

const TABS = [
  { id: "upload", href: "/", label: "Admin / Upload" },
  { id: "finance", href: "/finance/", label: "Finance / Expenses" },
  { id: "accuracy", href: "/accuracy/", label: "Accuracy" },
] as const;

export type NavTab = (typeof TABS)[number]["id"];

export function NavHeader({
  active,
  title,
  description,
}: {
  active?: NavTab;
  title?: string;
  description?: string;
}) {
  return (
    <header className="space-y-4">
      <nav
        aria-label="Main"
        className="flex flex-wrap gap-1 border-b border-neutral-200 dark:border-neutral-800"
      >
        {TABS.map((tab) => (
          <a
            key={tab.id}
            href={tab.href}
            aria-current={active === tab.id ? "page" : undefined}
            className={cn(
              "-mb-px border-b-2 px-3 py-2 text-sm font-medium transition-colors",
              active === tab.id
                ? "border-neutral-900 dark:border-neutral-100"
                : "border-transparent text-neutral-500 hover:text-neutral-900 dark:text-neutral-400 dark:hover:text-neutral-100"
            )}
          >
            {tab.label}
          </a>
        ))}
      </nav>
      {title && (
        <div>
          <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
          {description && (
            <p className="text-sm text-neutral-500 dark:text-neutral-400">{description}</p>
          )}
        </div>
      )}
    </header>
  );
}
