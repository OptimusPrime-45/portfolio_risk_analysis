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
  roles: Array<"advisor" | "admin" | "investor">;
}

const NAV: NavItem[] = [
  { href: "/investor", label: "My Investments", roles: ["investor"] },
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
  const { user, loading, logout, isInvestor } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (loading) return;
    if (!user) {
      router.replace("/login");
      return;
    }
    // Investor can only stay on /investor
    if (user.role === "investor" && pathname !== "/investor") {
      router.replace("/investor");
    }
  }, [user, loading, router, pathname]);

  if (loading) return <LoadingState />;
  if (!user) return null;

  const visible = NAV.filter((item) =>
    item.roles.includes(user.role as "advisor" | "admin" | "investor"),
  );

  const homeHref = isInvestor ? "/investor" : "/queue";

  return (
    <div className="min-h-screen bg-slate-50/50">
      <header className="border-b border-slate-200 bg-white sticky top-0 z-30 shadow-xs">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3">
          <div className="flex items-center gap-6">
            <Link href={homeHref} className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <span className="flex h-6 w-6 items-center justify-center rounded-md bg-slate-900 text-xs font-bold text-white">
                P
              </span>
              <span>Portfolio Risk Engine</span>
              {isInvestor ? (
                <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700 border border-emerald-200">
                  Investor Portal
                </span>
              ) : null}
            </Link>
            <nav className="flex items-center gap-1">
              {visible.map((item) => {
                const active =
                  pathname === item.href || (item.href !== "/investor" && pathname.startsWith(`${item.href}/`));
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
