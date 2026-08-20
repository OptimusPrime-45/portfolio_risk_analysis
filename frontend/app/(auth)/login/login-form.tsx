"use client";

import * as React from "react";
import { useActionState, useState } from "react";
import { useFormStatus } from "react-dom";
import { AlertCircle, ArrowRight, KeyRound, Lock, Mail, Shield, UserCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { loginAction } from "@/lib/actions/auth";
import { EMPTY_LOGIN_STATE } from "@/types/auth";

const DEMO_PRESETS = [
  {
    label: "Admin",
    email: "admin@ps03.demo",
    password: "Admin@12345",
    icon: Shield,
    badge: "Governance",
  },
  {
    label: "Priya (Advisor)",
    email: "priya.sharma@ps03.demo",
    password: "Advisor@12345",
    icon: UserCheck,
    badge: "Delegated",
  },
  {
    label: "Rahul (Advisor)",
    email: "rahul.verma@ps03.demo",
    password: "Advisor@12345",
    icon: KeyRound,
    badge: "Standard",
  },
];

function SubmitButton() {
  const { pending } = useFormStatus();
  return (
    <Button type="submit" size="lg" block loading={pending}>
      {pending ? "Signing in…" : "Sign in"}
      {pending ? null : <ArrowRight aria-hidden className="size-4" />}
    </Button>
  );
}

/**
 * The credentials form. The action runs on the server, exchanges the password
 * for a JWT and writes it into an httpOnly cookie — the token never reaches
 * this component.
 */
export function LoginForm({ next }: { next?: string }) {
  const [state, formAction] = useActionState(loginAction, EMPTY_LOGIN_STATE);
  const [email, setEmail] = useState<string>(state.email ?? "");
  const [password, setPassword] = useState<string>("");

  const applyPreset = (presetEmail: string, presetPassword: string) => {
    setEmail(presetEmail);
    setPassword(presetPassword);
  };

  return (
    <div className="flex flex-col gap-5">
      {/* Quick Demo Logins Bar */}
      <div className="rounded-lg border border-border/70 bg-surface/50 p-3">
        <p className="mb-2 text-2xs font-semibold uppercase tracking-wider text-muted-foreground">
          Quick Demo Presets
        </p>
        <div className="grid grid-cols-3 gap-2">
          {DEMO_PRESETS.map((preset) => {
            const Icon = preset.icon;
            return (
              <button
                key={preset.label}
                type="button"
                onClick={() => applyPreset(preset.email, preset.password)}
                className="flex flex-col items-start gap-1 rounded-md border border-border/80 bg-surface p-2 text-left transition hover:border-primary/50 hover:bg-surface-2 focus-visible:ring-2 focus-visible:ring-ring"
              >
                <div className="flex w-full items-center justify-between">
                  <Icon className="size-3.5 text-primary" />
                  <span className="rounded bg-surface-2 px-1 text-[10px] text-muted-foreground font-mono">
                    {preset.badge}
                  </span>
                </div>
                <span className="text-xs font-medium text-foreground truncate w-full">
                  {preset.label}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      <form action={formAction} className="flex flex-col gap-4">
        <input type="hidden" name="next" value={next ?? ""} />

        <Field label="Work email" htmlFor="email" required>
          <div className="relative">
            <Mail
              aria-hidden
              className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-faint-foreground"
            />
            <Input
              id="email"
              name="email"
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="advisor@firm.in"
              className="pl-8"
              invalid={Boolean(state.error)}
            />
          </div>
        </Field>

        <Field label="Password" htmlFor="password" required>
          <div className="relative">
            <Lock
              aria-hidden
              className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-faint-foreground"
            />
            <Input
              id="password"
              name="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="pl-8"
              invalid={Boolean(state.error)}
            />
          </div>
        </Field>

        {state.error ? (
          <p
            role="alert"
            className="flex items-start gap-1.5 rounded-md border border-danger/25 bg-danger-soft px-3 py-2 text-xs text-danger"
          >
            <AlertCircle aria-hidden className="mt-px size-3.5 shrink-0" />
            {state.error}
          </p>
        ) : null}

        <SubmitButton />
      </form>
    </div>
  );
}

