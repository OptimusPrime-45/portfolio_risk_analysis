"use client";

import * as React from "react";
import { ChevronDown, LogOut } from "lucide-react";
import { cn } from "@/lib/utils";
import { initials } from "@/lib/format";
import { logoutAction } from "@/lib/actions/auth";
import { RoleBadge } from "./role-badge";
import type { SessionUser } from "@/types/auth";

export function UserMenu({ user, className }: { user: SessionUser; className?: string }) {
  const [open, setOpen] = React.useState(false);
  const ref = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    if (!open) return;
    function onPointerDown(event: MouseEvent) {
      if (!ref.current?.contains(event.target as Node)) setOpen(false);
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  return (
    <div ref={ref} className={cn("relative", className)}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        className="flex items-center gap-2 rounded-md border border-transparent px-1.5 py-1 transition-colors hover:bg-surface-2"
      >
        <span
          aria-hidden
          className="flex size-7 items-center justify-center rounded-full bg-primary-soft text-2xs font-semibold text-primary"
        >
          {initials(user.full_name)}
        </span>
        <span className="hidden min-w-0 flex-col items-start leading-tight sm:flex">
          <span className="max-w-32 truncate text-xs font-medium">{user.full_name}</span>
          <span className="max-w-32 truncate text-2xs text-faint-foreground">
            {user.email}
          </span>
        </span>
        <ChevronDown aria-hidden className="size-3.5 text-faint-foreground" />
      </button>

      {open ? (
        <div
          role="menu"
          className="animate-fade-in absolute right-0 z-50 mt-1.5 w-56 overflow-hidden rounded-card border border-border bg-surface shadow-overlay"
        >
          <div className="flex flex-col gap-1 border-b border-border px-3 py-2.5">
            <span className="truncate text-sm font-medium">{user.full_name}</span>
            <span className="truncate text-2xs text-muted-foreground">{user.email}</span>
            <RoleBadge role={user.role} className="mt-1 self-start" />
          </div>
          <form action={logoutAction}>
            <button
              type="submit"
              role="menuitem"
              className="flex w-full items-center gap-2 px-3 py-2.5 text-left text-sm text-muted-foreground transition-colors hover:bg-surface-2 hover:text-foreground"
            >
              <LogOut aria-hidden className="size-3.5" />
              Sign out
            </button>
          </form>
        </div>
      ) : null}
    </div>
  );
}
