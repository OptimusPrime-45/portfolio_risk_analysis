import { AppShell } from "@/components/layout/app-shell";
import { requireAdminSession } from "@/lib/auth";

/**
 * Admin shell — rule catalogue, thresholds, model portfolios, scoring, users
 * and audit.
 *
 * Advisors are redirected to their own home. As with the advisor shell this is
 * convenience only: `proxy.ts` and this guard just keep the UI tidy, while the
 * FastAPI `require_role` dependency is what actually protects the data
 * (README section 4).
 */
export default async function AdminLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const user = await requireAdminSession();
  return <AppShell user={user}>{children}</AppShell>;
}
