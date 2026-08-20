"use client";

/**
 * The authenticated shell: nav, role-aware links, sign-out, and the redirect
 * guard for unauthenticated visitors.
 *
 * The guard here is a CONVENIENCE, not a security boundary. Every route is
 * enforced server-side by FastAPI's `require_role` dependencies - hiding a link
 * only stops an honest mistake. Readme S4: "The API is the source of truth."
 */

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { Button, LoadingState } from "@/components/ui";
import { cn } from "@/lib/cn";
import { useAuth } from "@/lib/auth-context";

interface NavItem {
  href: string;
  label: string;
  roles: Array<"advisor" | "admin">;
}

const NAV: NavItem[] = [
  { href: "/queue", label: "Triage Queue", roles: ["advisor", "admin"] },
  { href: "/clients", label: "Clients", roles: ["advisor", "admin"] },
  { href: "/admin/rules", label: "Rules", roles: ["admin"] },
  { href: "/admin/models", label: "Model Portfolios", roles: ["admin"] },
  { href: "/admin/scoring", label: "Scoring", roles: ["admin"] },
  { href: "/admin/assumptions", label: "Assumptions", roles: ["admin"] },
  { href: "/admin/users", label: "Advisors", roles: ["admin"] },
  { href: "/admin/audit-logs", label: "Audit Logs", roles: ["admin"] },
];

export function AppShell({ children }: { children: ReactNode }) {
  const { user, loading, logout } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [user, loading, router]);

  if (loading) return <LoadingState />;
  // Render nothing rather than the shell while the redirect lands - a flash of
  // an advisor's client list before bouncing to login looks like a leak.
  if (!user) return null;

  const visible = NAV.filter((item) =>
    item.roles.includes(user.role as "advisor" | "admin"),
  );

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3">
          <div className="flex items-center gap-8">
            <Link href="/queue" className="text-sm font-semibold text-slate-900">
              Portfolio Risk Engine
            </Link>
            <nav className="flex items-center gap-1">
              {visible.map((item) => {
                const active =
                  pathname === item.href || pathname.startsWith(`${item.href}/`);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={cn(
                      "rounded-md px-3 py-1.5 text-sm transition-colors",
                      active
                        ? "bg-slate-100 font-medium text-slate-900"
                        : "text-slate-600 hover:bg-slate-50",
                    )}
                  >
                    {item.label}
                  </Link>
                );
              })}
            </nav>
          </div>

          <div className="flex items-center gap-3">
            <div className="text-right">
              <p className="text-sm font-medium text-slate-900">{user.full_name}</p>
              <p className="text-xs capitalize text-slate-500">{user.role}</p>
            </div>
            <Button variant="ghost" onClick={logout}>
              Sign out
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-6">{children}</main>

      <footer className="mx-auto max-w-7xl px-4 pb-8">
        {/* Readme S17: output is rule-based analysis for advisor discussion,
            never investment advice. The disclaimer travels with every screen. */}
        <p className="border-t border-slate-200 pt-4 text-xs text-slate-400">
          Rule-based analysis for advisor discussion. Not investment advice.
          Probabilities are model estimates under stated assumptions, not
          forecasts.
        </p>
      </footer>
    </div>
  );
}
