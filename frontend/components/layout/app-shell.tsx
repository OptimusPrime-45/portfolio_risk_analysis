"use client";

import * as React from "react";
import { cn } from "@/lib/utils";
import { MobileSidebar, Sidebar } from "./sidebar";
import { Topbar } from "./topbar";
import { ErrorBoundary } from "@/components/common/error-boundary";
import type { SessionUser } from "@/types/auth";
import type { Role } from "@/types/enums";

/**
 * The chrome both route groups share: fixed rail, sticky topbar, scrolling
 * content column. `navRole` decides which nav renders, which lets an admin see
 * the admin nav while browsing an advisor screen read-only.
 */
export interface AppShellProps {
  user: SessionUser;
  /** Which nav to render. Defaults to the user's own role. */
  navRole?: Role;
  children: React.ReactNode;
  className?: string;
  /** Optional banner strip under the topbar (e.g. "read-only" notice). */
  banner?: React.ReactNode;
}

export function AppShell({ user, navRole, children, className, banner }: AppShellProps) {
  const role = navRole ?? user.role;
  return (
    <div className="flex min-h-screen w-full bg-background">
      <Sidebar role={role} />
      <MobileSidebar role={role} />
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar user={user} />
        {banner}
        <main
          className={cn(
            "mx-auto w-full max-w-[1600px] flex-1 px-3 py-4 md:px-5 md:py-6",
            className,
          )}
        >
          <ErrorBoundary>{children}</ErrorBoundary>
        </main>
      </div>
    </div>
  );
}
