import * as React from "react";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";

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
      <div className="space-y-2">
        <nav aria-label="Main" className="flex flex-wrap gap-1">
          {TABS.map((tab) => (
            <Button
              key={tab.id}
              asChild
              size="sm"
              variant={active === tab.id ? "secondary" : "ghost"}
              className={active === tab.id ? undefined : "text-muted-foreground"}
            >
              <a href={tab.href} aria-current={active === tab.id ? "page" : undefined}>
                {tab.label}
              </a>
            </Button>
          ))}
        </nav>
        <Separator />
      </div>
      {title && (
        <div>
          <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
          {description && <p className="text-sm text-muted-foreground">{description}</p>}
        </div>
      )}
    </header>
  );
}
