"use client";

/**
 * Admin mutations that `hooks/use-rule-config.ts` does not cover.
 *
 * The shared hooks handle every read plus the three headline writes (threshold
 * upsert, impact preview, scoring update). The rest of the governance surface —
 * disabling a rule, editing a user, moving investors between advisors, saving a
 * model portfolio — maps onto REST verbs the shared client does not expose, so
 * those live here rather than in `lib/api`, which the advisor screens share.
 *
 * Every mutation toasts and invalidates the same query keys the shared hooks
 * use, so the two sets stay coherent.
 */
import { useMutation, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { endpoints, http } from "@/lib/api";
import { friendlyErrorMessage } from "@/lib/api/error";
import { queryKeys } from "@/lib/query-client";
import { toast } from "@/components/ui/toast";
import type { UUID } from "@/types/common";
import type { RiskCategory, Segment } from "@/types/enums";
import type { AllocationBandDto } from "./contracts";

const AUDIT_KEY = ["admin", "audit-logs"] as const;

function invalidateGovernance(queryClient: QueryClient) {
  void queryClient.invalidateQueries({ queryKey: AUDIT_KEY });
  void queryClient.invalidateQueries({ queryKey: queryKeys.adminOverview });
}

// ---------------------------------------------------------------------------
// Rule definitions
// ---------------------------------------------------------------------------
export interface RuleDefinitionPatch {
  is_active?: boolean;
  name?: string;
  description?: string;
  default_priority_weight?: number;
}

/**
 * Enable/disable a rule, or edit its copy.
 *
 * README section 17: a system rule is never deleted, only disabled — the API
 * enforces that and the catalogue UI never offers a delete affordance.
 */
export function useUpdateRuleDefinition(code: string) {
  const queryClient = useQueryClient();
  return useMutation<unknown, Error, RuleDefinitionPatch>({
    mutationFn: (body) => http.patch<unknown>(endpoints.admin.rule(code), { body }),
    onSuccess: (_data, variables) => {
      toast.success(
        variables.is_active === false
          ? "Rule disabled"
          : variables.is_active === true
            ? "Rule enabled"
            : "Rule updated",
        { description: `${code} — the change is recorded in the audit trail.` },
      );
      void queryClient.invalidateQueries({ queryKey: queryKeys.adminRules });
      void queryClient.invalidateQueries({ queryKey: queryKeys.adminRule(code) });
      invalidateGovernance(queryClient);
    },
    onError: (error) =>
      toast.error("Could not update the rule", {
        description: friendlyErrorMessage(error),
      }),
  });
}

// ---------------------------------------------------------------------------
// Model portfolios
// ---------------------------------------------------------------------------
export interface ModelPortfolioSaveRequest {
  id?: UUID;
  name: string;
  risk_category: RiskCategory;
  description?: string | null;
  is_active?: boolean;
  allocations: AllocationBandDto[];
}

/** POST for a new model, PUT `/{id}` for an existing one. */
export function useSaveModelPortfolio() {
  const queryClient = useQueryClient();
  return useMutation<unknown, Error, ModelPortfolioSaveRequest>({
    mutationFn: ({ id, ...body }) =>
      id
        ? http.put<unknown>(endpoints.admin.modelPortfolio(id), { body })
        : http.post<unknown>(endpoints.admin.modelPortfolios, { body }),
    onSuccess: (_data, variables) => {
      toast.success("Model portfolio saved", {
        description: `${variables.name} — allocation bands updated.`,
      });
      void queryClient.invalidateQueries({ queryKey: queryKeys.adminModelPortfolios });
      invalidateGovernance(queryClient);
    },
    onError: (error) =>
      toast.error("Could not save the model portfolio", {
        description: friendlyErrorMessage(error),
      }),
  });
}

// ---------------------------------------------------------------------------
// Users
// ---------------------------------------------------------------------------
export interface AdminUserPatch {
  full_name?: string;
  phone?: string | null;
  is_active?: boolean;
  branch?: string | null;
  segment_focus?: Segment | null;
  /** Delegation flag — lets this advisor write investor-scope thresholds. */
  can_override_thresholds?: boolean;
}

export function useUpdateAdminUser() {
  const queryClient = useQueryClient();
  return useMutation<unknown, Error, { userId: UUID; patch: AdminUserPatch }>({
    mutationFn: ({ userId, patch }) =>
      http.patch<unknown>(endpoints.admin.user(userId), { body: patch }),
    onSuccess: (_data, variables) => {
      const { patch } = variables;
      const description =
        patch.can_override_thresholds !== undefined
          ? patch.can_override_thresholds
            ? "Threshold delegation granted."
            : "Threshold delegation revoked."
          : patch.is_active !== undefined
            ? patch.is_active
              ? "Account reactivated."
              : "Account deactivated."
            : "Profile updated.";
      toast.success("User updated", { description });
      void queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
      invalidateGovernance(queryClient);
    },
    onError: (error) =>
      toast.error("Could not update the user", {
        description: friendlyErrorMessage(error),
      }),
  });
}

export interface AdminUserCreate {
  email: string;
  full_name: string;
  password: string;
  role: "advisor" | "admin";
  phone?: string | null;
  profile?: {
    employee_code: string;
    branch?: string | null;
    segment_focus?: Segment | null;
    can_override_thresholds?: boolean;
  } | null;
}

export function useCreateAdminUser() {
  const queryClient = useQueryClient();
  return useMutation<unknown, Error, AdminUserCreate>({
    mutationFn: (body) => http.post<unknown>(endpoints.admin.users, { body }),
    onSuccess: (_data, variables) => {
      toast.success(`${variables.full_name} added`, {
        description: `Signed up as ${variables.role}.`,
      });
      void queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
      invalidateGovernance(queryClient);
    },
    onError: (error) =>
      toast.error("Could not create the user", {
        description: friendlyErrorMessage(error),
      }),
  });
}

/**
 * Move investors into an advisor's book.
 *
 * Reassignment is a governance event, not a data tidy-up: it changes who can
 * see a client's insights and whose advisor-scope thresholds apply to them.
 */
export function useAssignInvestors() {
  const queryClient = useQueryClient();
  return useMutation<unknown, Error, { advisorId: UUID; investorIds: UUID[] }>({
    mutationFn: ({ advisorId, investorIds }) =>
      http.post<unknown>(`${endpoints.admin.user(advisorId)}/investors`, {
        body: { investor_ids: investorIds },
      }),
    onSuccess: (_data, variables) => {
      toast.success("Clients reassigned", {
        description: `${variables.investorIds.length} client${
          variables.investorIds.length === 1 ? "" : "s"
        } moved. Each move is audited.`,
      });
      void queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
      void queryClient.invalidateQueries({ queryKey: ["investors"] });
      invalidateGovernance(queryClient);
    },
    onError: (error) =>
      toast.error("Could not reassign the clients", {
        description: friendlyErrorMessage(error),
      }),
  });
}
