import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { ListChecks, ShieldCheck, SlidersHorizontal } from "lucide-react";
import { getSessionUser } from "@/lib/auth";
import { homePathFor } from "@/config/routes";
import { Disclaimer } from "@/components/common/disclaimer";
import { LoginForm } from "./login-form";

export const metadata: Metadata = {
  title: "Sign in",
};

const HIGHLIGHTS = [
  {
    icon: ListChecks,
    title: "Prioritised action queue",
    body: "Every client ranked by severity, priority score and rupees at risk — so you know who to call first.",
  },
  {
    icon: SlidersHorizontal,
    title: "Configured, not guessed",
    body: "Thresholds resolve per investor, segment and risk profile. Change one and re-run to see the delta.",
  },
  {
    icon: ShieldCheck,
    title: "Explainable end to end",
    body: "Observed value, threshold, breach and the holdings behind it — every number traces to a rule.",
  },
];

/**
 * Login screen. Signed-in users are bounced to their own home.
 * `searchParams` is a Promise in Next.js 16 and must be awaited.
 */
export default async function LoginPage(props: PageProps<"/login">) {
  const user = await getSessionUser();
  if (user) redirect(homePathFor(user.role));

  const params = await props.searchParams;
  const rawNext = params?.next;
  const next = typeof rawNext === "string" ? rawNext : undefined;

  return (
    <div className="grid min-h-screen bg-background lg:grid-cols-[1.1fr_1fr]">
      {/* Marketing rail — hidden on small screens so the form stays the focus. */}
      <section className="relative hidden flex-col justify-between overflow-hidden border-r border-border bg-surface p-10 lg:flex">
        <div
          aria-hidden
          className="pointer-events-none absolute -top-32 -left-24 size-96 rounded-full bg-primary/10 blur-3xl"
        />
        <div
          aria-hidden
          className="pointer-events-none absolute -right-24 -bottom-32 size-96 rounded-full bg-opportunity/10 blur-3xl"
        />

        <div className="relative flex items-center gap-2.5">
          <span
            aria-hidden
            className="flex size-8 items-center justify-center rounded-md bg-primary text-xs font-bold text-primary-foreground"
          >
            PR
          </span>
          <span className="text-sm font-semibold tracking-tight">
            Portfolio Risk &amp; Opportunity Engine
          </span>
        </div>

        <div className="relative max-w-lg">
          <h2 className="text-2xl leading-snug font-semibold tracking-tight">
            Turn raw holdings into a call list you can defend.
          </h2>
          <p className="mt-2 text-sm text-muted-foreground">
            Deterministic, rule-based portfolio analysis for wealth advisors. No black-box
            scoring, no market forecasts — just the observed number, the configured
            threshold, and the rupees in between.
          </p>

          <ul className="mt-8 flex flex-col gap-5">
            {HIGHLIGHTS.map(({ icon: Icon, title, body }) => (
              <li key={title} className="flex gap-3">
                <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-md border border-border bg-surface-2 text-primary">
                  <Icon aria-hidden className="size-4" />
                </span>
                <div>
                  <p className="text-sm font-medium">{title}</p>
                  <p className="mt-0.5 text-xs text-muted-foreground">{body}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>

        <Disclaimer variant="muted" className="relative max-w-md" />
      </section>

      {/* Form column */}
      <section className="flex items-center justify-center p-6 sm:p-10">
        <div className="w-full max-w-sm">
          <div className="mb-7 flex flex-col gap-1.5 lg:mb-8">
            <span
              aria-hidden
              className="mb-2 flex size-9 items-center justify-center rounded-md bg-primary text-sm font-bold text-primary-foreground lg:hidden"
            >
              PR
            </span>
            <h1 className="text-xl font-semibold tracking-tight">Sign in</h1>
            <p className="text-sm text-muted-foreground">
              Use your advisor or admin credentials to continue.
            </p>
          </div>

          <LoginForm next={next} />

          <p className="mt-6 text-2xs leading-relaxed text-faint-foreground">
            Access is scoped by role: advisors work within their own book of clients,
            admins own rule definitions, thresholds and governance. Permissions are
            enforced by the API on every request.
          </p>
        </div>
      </section>
    </div>
  );
}
