import { ROLE, type Role } from "@/types/enums";

/**
 * Route-group ownership, shared by `proxy.ts`, the shells and the nav config.
 * Keep this the only place that knows which URL belongs to which role.
 */

export const LOGIN_PATH = "/login";

/** Where each role lands after login and on `/`. */
export const ROLE_HOME: Record<Role, string> = {
  [ROLE.ADVISOR]: "/dashboard",
  [ROLE.ADMIN]: "/overview",
};

/** Top-level segments served by the `(advisor)` route group. */
export const ADVISOR_ROUTES = [
  "/dashboard",
  "/clients",
  "/upload",
  "/batch",
  "/reports",
] as const;

/** Top-level segments served by the `(admin)` route group. */
export const ADMIN_ROUTES = [
  "/overview",
  "/rules",
  "/models",
  "/scoring",
  "/users",
  "/audit",
] as const;

/** Reachable without a session. */
export const PUBLIC_ROUTES = [LOGIN_PATH] as const;

function matches(pathname: string, routes: readonly string[]) {
  return routes.some((route) => pathname === route || pathname.startsWith(`${route}/`));
}

export function isAdvisorRoute(pathname: string) {
  return matches(pathname, ADVISOR_ROUTES);
}

export function isAdminRoute(pathname: string) {
  return matches(pathname, ADMIN_ROUTES);
}

export function isPublicRoute(pathname: string) {
  return matches(pathname, PUBLIC_ROUTES);
}

export function homePathFor(role: Role | null | undefined): string {
  return role ? (ROLE_HOME[role] ?? LOGIN_PATH) : LOGIN_PATH;
}

/**
 * Admins get read-only access to the advisor surfaces (README section 4:
 * "View insights & action queue — admin ✅ all, read"). Advisors never get the
 * admin surfaces.
 */
export function canAccess(role: Role | null | undefined, pathname: string): boolean {
  if (!role) return isPublicRoute(pathname);
  if (isAdminRoute(pathname)) return role === ROLE.ADMIN;
  return true;
}
