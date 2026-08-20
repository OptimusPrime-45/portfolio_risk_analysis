"use client";

import * as React from "react";
import { usePathname } from "next/navigation";
import Link from "next/link";
import { ChevronRight, Menu } from "lucide-react";
import { cn } from "@/lib/utils";
import { humanise } from "@/lib/format";
import { useUiStore } from "@/store/ui-store";
import { ThemeToggle } from "./theme-toggle";
import { UserMenu } from "./user-menu";
import type { SessionUser } from "@/types/auth";

/** Path → breadcrumb trail. UUID segments are shown as a short id. */
function useCrumbs() {
  const pathname = usePathname();
  return React.useMemo(() => {
    const segments = pathname.split("/").filter(Boolean);
    return segments.map((segment, index) => {
      const href = `/${segments.slice(0, index + 1).join("/")}`;
      const isId = /^[0-9a-f-]{8,}$/i.test(segment);
      return {
        href,
        label: isId ? `${segment.slice(0, 8)}…` : humanise(decodeURIComponent(segment)),
        isLast: index === segments.length - 1,
      };
    });
  }, [pathname]);
}

export interface TopbarProps {
  user: SessionUser;
  /** Right-hand slot for page-level actions injected by a screen. */
  actions?: React.ReactNode;
  className?: string;
}

export function Topbar({ user, actions, className }: TopbarProps) {
  const setMobileNavOpen = useUiStore((s) => s.setMobileNavOpen);
  const crumbs = useCrumbs();

  return (
    <header
      className={cn(
        "sticky top-0 z-30 flex h-14 shrink-0 items-center gap-3 border-b border-border bg-surface/85 px-3 backdrop-blur md:px-5",
        className,
      )}
    >
      <button
        type="button"
        onClick={() => setMobileNavOpen(true)}
        aria-label="Open navigation"
        className="rounded-md p-1.5 text-muted-foreground hover:bg-surface-2 hover:text-foreground md:hidden"
      >
        <Menu className="size-4" />
      </button>

      <nav aria-label="Breadcrumb" className="hidden min-w-0 md:block">
        <ol className="flex items-center gap-1 text-xs">
          {crumbs.map((crumb) => (
            <li key={crumb.href} className="flex items-center gap-1">
              {crumb.isLast ? (
                <span className="font-medium text-foreground">{crumb.label}</span>
              ) : (
                <>
                  <Link
                    href={crumb.href}
                    className="text-muted-foreground transition-colors hover:text-foreground"
                  >
                    {crumb.label}
                  </Link>
                  <ChevronRight aria-hidden className="size-3 text-faint-foreground" />
                </>
              )}
            </li>
          ))}
        </ol>
      </nav>

      <div className="ml-auto flex items-center gap-2">
        {actions}
        <ThemeToggle className="hidden sm:inline-flex" />
        <UserMenu user={user} />
      </div>
    </header>
  );
}
