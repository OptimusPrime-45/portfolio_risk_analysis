"use client";

import * as React from "react";
import { QueryClientProvider } from "@tanstack/react-query";
import { getQueryClient } from "@/lib/query-client";
import { Toaster } from "@/components/ui/toast";
import { useUiStore } from "@/store/ui-store";
import type { SessionUser } from "@/types/auth";

/**
 * Client-side providers mounted once in the root layout.
 *
 * The session is *passed in from the server* (read out of the httpOnly cookie
 * in `app/layout.tsx`) rather than fetched in the browser, so there is no
 * flash of "signed out" chrome and no token in client storage.
 */

const SessionContext = React.createContext<SessionUser | null>(null);

/** The signed-in user, or null on public routes. */
export function useSessionUser(): SessionUser | null {
  return React.useContext(SessionContext);
}

function applyTheme(preference: "light" | "dark" | "system") {
  const root = document.documentElement;
  const resolved =
    preference === "system"
      ? window.matchMedia("(prefers-color-scheme: dark)").matches
        ? "dark"
        : "light"
      : preference;
  root.setAttribute("data-theme", resolved);
  root.style.colorScheme = resolved;
}

function ThemeSync() {
  const theme = useUiStore((s) => s.theme);

  React.useEffect(() => {
    applyTheme(theme);
    if (theme !== "system") return;
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const listener = () => applyTheme("system");
    media.addEventListener("change", listener);
    return () => media.removeEventListener("change", listener);
  }, [theme]);

  return null;
}

/**
 * Runs before paint so the first frame already has the right theme.
 * Kept in sync with the `pri-ui` zustand persist key.
 */
export const themeInitScript = `(function(){try{var s=localStorage.getItem("pri-ui");var p=s?JSON.parse(s).state.theme:"system";var d=p==="dark"||(p!=="light"&&window.matchMedia("(prefers-color-scheme: dark)").matches);var r=document.documentElement;r.setAttribute("data-theme",d?"dark":"light");r.style.colorScheme=d?"dark":"light";}catch(e){}})();`;

export function Providers({
  session,
  children,
}: {
  session: SessionUser | null;
  children: React.ReactNode;
}) {
  const queryClient = getQueryClient();

  return (
    <QueryClientProvider client={queryClient}>
      <SessionContext.Provider value={session}>
        <ThemeSync />
        {children}
        <Toaster />
      </SessionContext.Provider>
    </QueryClientProvider>
  );
}
