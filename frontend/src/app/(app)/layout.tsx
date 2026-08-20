import { AppShell } from "@/components/app-shell";

/**
 * Route group for everything behind auth. The (app) folder does not appear in
 * URLs - /queue, /clients, /admin/assumptions all render inside this shell.
 */
export default function AppLayout({ children }: { children: React.ReactNode }) {
  return <AppShell>{children}</AppShell>;
}
