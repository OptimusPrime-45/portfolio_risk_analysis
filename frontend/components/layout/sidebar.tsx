"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { PanelLeftClose, PanelLeftOpen, X } from "lucide-react";
import { cn } from "@/lib/utils";
import { isNavItemActive, navForRole } from "@/config/nav";
import { homePathFor } from "@/config/routes";
import { useUiStore } from "@/store/ui-store";
import { NavItem } from "./nav-item";
import { Disclaimer } from "@/components/common/disclaimer";
import type { Role } from "@/types/enums";

/** Wordmark + product name. Kept small so the shell stays dense. */
function Brand({ collapsed, href }: { collapsed?: boolean; href: string }) {
  return (
    <Link
      href={href}
      className="flex items-center gap-2 rounded-md px-1 py-1 outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
    >
      <span
        aria-hidden
        className="flex size-7 shrink-0 items-center justify-center rounded-md bg-primary text-xs font-bold text-primary-foreground"
      >
        PR
      </span>
      {collapsed ? null : (
        <span className="flex min-w-0 flex-col leading-tight">
          <span className="truncate text-sm font-semibold tracking-tight">
            Portfolio Risk
          </span>
          <span className="truncate text-2xs text-faint-foreground">
            Risk &amp; opportunity engine
          </span>
        </span>
      )}
    </Link>
  );
}

function NavSections({
  role,
  collapsed,
  onNavigate,
}: {
  role: Role;
  collapsed?: boolean;
  onNavigate?: () => void;
}) {
  const pathname = usePathname();
  const sections = navForRole(role);

  return (
    <nav aria-label="Primary" className="scrollbar-slim flex-1 overflow-y-auto px-2 py-2">
      {sections.map((section, index) => (
        <div key={section.label ?? index} className={cn(index > 0 && "mt-4")}>
          {section.label && !collapsed ? (
            <p className="px-2.5 pb-1 text-2xs font-medium tracking-wide text-faint-foreground uppercase">
              {section.label}
            </p>
          ) : null}
          <div className="flex flex-col gap-0.5">
            {section.items.map((item) => (
              <NavItem
                key={`${item.href}-${item.label}`}
                item={item}
                collapsed={collapsed}
                active={isNavItemActive(pathname, item)}
                onNavigate={onNavigate}
              />
            ))}
          </div>
        </div>
      ))}
    </nav>
  );
}

export interface SidebarProps {
  role: Role;
}

/** Fixed desktop rail. The mobile drawer is `<MobileSidebar />`. */
export function Sidebar({ role }: SidebarProps) {
  const collapsed = useUiStore((s) => s.sidebarCollapsed);
  const toggle = useUiStore((s) => s.toggleSidebar);

  return (
    <aside
      className={cn(
        "hidden shrink-0 flex-col border-r border-border bg-surface transition-[width] duration-150 md:flex",
        collapsed ? "w-14" : "w-60",
      )}
    >
      <div
        className={cn(
          "flex h-14 items-center border-b border-border px-2.5",
          collapsed && "justify-center px-0",
        )}
      >
        <Brand collapsed={collapsed} href={homePathFor(role)} />
      </div>

      <NavSections role={role} collapsed={collapsed} />

      <div className="border-t border-border p-2">
        {collapsed ? null : <Disclaimer variant="muted" className="mb-2 px-1" />}
        <button
          type="button"
          onClick={toggle}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className={cn(
            "flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-xs text-muted-foreground transition-colors hover:bg-surface-2 hover:text-foreground",
            collapsed && "justify-center px-0",
          )}
        >
          {collapsed ? (
            <PanelLeftOpen aria-hidden className="size-4" />
          ) : (
            <>
              <PanelLeftClose aria-hidden className="size-4" />
              Collapse
            </>
          )}
        </button>
      </div>
    </aside>
  );
}

/** Off-canvas nav for narrow viewports, opened from the topbar. */
export function MobileSidebar({ role }: SidebarProps) {
  const open = useUiStore((s) => s.mobileNavOpen);
  const setOpen = useUiStore((s) => s.setMobileNavOpen);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 md:hidden">
      <div
        aria-hidden
        onClick={() => setOpen(false)}
        className="animate-overlay-in absolute inset-0 bg-black/45"
      />
      <div className="animate-sheet-in absolute inset-y-0 left-0 flex w-64 flex-col border-r border-border bg-surface shadow-overlay">
        <div className="flex h-14 items-center justify-between border-b border-border px-2.5">
          <Brand href={homePathFor(role)} />
          <button
            type="button"
            aria-label="Close navigation"
            onClick={() => setOpen(false)}
            className="rounded-md p-1 text-muted-foreground hover:bg-surface-2 hover:text-foreground"
          >
            <X className="size-4" />
          </button>
        </div>
        <NavSections role={role} onNavigate={() => setOpen(false)} />
      </div>
    </div>
  );
}
