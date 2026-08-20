import { Eye } from "lucide-react";
import { AppShell } from "@/components/layout/app-shell";
import { requireAdvisorSession } from "@/lib/auth";
import { ROLE } from "@/types/enums";

/**
 * Advisor shell.
 *
 * Admins are allowed in read-only (README section 4: they can view insights
 * and the action queue across the firm but cannot acknowledge/dismiss). The
 * guard here is a UX convenience — the API enforces the real rules on every
 * request, so never treat reaching this layout as authorisation.
 */
export default async function AdvisorLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const user = await requireAdvisorSession();
  const isAdminViewing = user.role === ROLE.ADMIN;

  return (
    <AppShell
      user={user}
      banner={
        isAdminViewing ? (
          <div className="flex items-center gap-2 border-b border-border bg-surface-2 px-3 py-1.5 text-2xs text-muted-foreground md:px-5">
            <Eye aria-hidden className="size-3" />
            Admin view — firm-wide and read-only. Acknowledging, snoozing and dismissing
            insights is an advisor action.
          </div>
        ) : null
      }
    >
      {children}
    </AppShell>
  );
}
