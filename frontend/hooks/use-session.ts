"use client";

import { useSessionUser } from "@/components/providers";
import { homePathFor } from "@/config/routes";
import { ROLE, type Role } from "@/types/enums";
import type { SessionUser } from "@/types/auth";

export interface UseSessionResult {
  user: SessionUser | null;
  role: Role | null;
  isAuthenticated: boolean;
  isAdvisor: boolean;
  isAdmin: boolean;
  /** README section 4: admins are read-only on the insight action loop. */
  canActOnInsights: boolean;
  canEditRules: boolean;
  canManageUsers: boolean;
  canViewAudit: boolean;
  homePath: string;
}

/**
 * The signed-in user, straight from the server-rendered session context.
 *
 * The `can*` flags exist to hide affordances a role cannot use — they are
 * **not** authorisation. The FastAPI dependencies are the source of truth
 * (README section 4); assume any of these could be bypassed.
 */
export function useSession(): UseSessionResult {
  const user = useSessionUser();
  const role = user?.role ?? null;
  const isAdmin = role === ROLE.ADMIN;
  const isAdvisor = role === ROLE.ADVISOR;

  return {
    user,
    role,
    isAuthenticated: Boolean(user),
    isAdvisor,
    isAdmin,
    canActOnInsights: isAdvisor,
    canEditRules: isAdmin,
    canManageUsers: isAdmin,
    canViewAudit: isAdmin,
    homePath: homePathFor(role),
  };
}
