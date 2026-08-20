"use client";

import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryOptions,
} from "@tanstack/react-query";
import { adminApi } from "@/lib/api";
import { queryKeys } from "@/lib/query-client";
import { toast } from "@/components/ui/toast";
import { friendlyErrorMessage } from "@/lib/api/error";
import type {
  AdminUser,
  AuditLog,
  AuditLogParams,
  FirmOverview,
  ModelPortfolio,
  ModelPortfolioUpsertRequest,
  PreviewImpactRequest,
  PreviewImpactResponse,
  RuleConfig,
  RuleConfigListResponse,
  RuleConfigUpsertRequest,
  RuleDefinition,
  ScoringSettings,
  ScoringSettingsUpdateRequest,
} from "@/types/admin";
import type { Paginated } from "@/types/common";

/** The rule catalogue (admin screen 1). */
export function useRules(options?: Partial<UseQueryOptions<RuleDefinition[]>>) {
  return useQuery({
    queryKey: queryKeys.adminRules,
    queryFn: () => adminApi.rules(),
    staleTime: 60_000,
    ...options,
  });
}

export function useRule(
  code: string | undefined,
  options?: Partial<UseQueryOptions<RuleDefinition>>,
) {
  return useQuery({
    queryKey: queryKeys.adminRule(code ?? ""),
    queryFn: () => adminApi.rule(code as string),
    enabled: Boolean(code),
    ...options,
  });
}

/** All scoped configs for one rule, newest version first (admin screen 2). */
export function useRuleConfigs(
  code: string | undefined,
  options?: Partial<UseQueryOptions<RuleConfigListResponse>>,
) {
  return useQuery({
    queryKey: queryKeys.adminRuleConfigs(code ?? ""),
    queryFn: () => adminApi.ruleConfigs(code as string),
    enabled: Boolean(code),
    ...options,
  });
}

/**
 * Upsert a scoped threshold. The backend never updates in place — it writes a
 * new version and chains the old one via `superseded_by_id`.
 */
export function useUpsertRuleConfig(code: string) {
  const queryClient = useQueryClient();
  return useMutation<RuleConfig, Error, RuleConfigUpsertRequest>({
    mutationFn: (body) => adminApi.upsertRuleConfig(code, body),
    onSuccess: () => {
      toast.success("Threshold saved", { description: "A new config version was created." });
      void queryClient.invalidateQueries({ queryKey: queryKeys.adminRuleConfigs(code) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.adminRules });
      void queryClient.invalidateQueries({ queryKey: ["admin", "audit-logs"] });
    },
    onError: (error) =>
      toast.error("Could not save the threshold", {
        description: friendlyErrorMessage(error),
      }),
  });
}

/** "N insights would change" before committing — Demo Scenario 15. */
export function usePreviewImpact(code: string) {
  return useMutation<PreviewImpactResponse, Error, PreviewImpactRequest>({
    mutationFn: (body) => adminApi.previewImpact(code, body),
    onError: (error) =>
      toast.error("Could not compute the impact preview", {
        description: friendlyErrorMessage(error),
      }),
  });
}

export function useModelPortfolios(
  options?: Partial<UseQueryOptions<ModelPortfolio[]>>,
) {
  return useQuery({
    queryKey: queryKeys.adminModelPortfolios,
    queryFn: () => adminApi.modelPortfolios(),
    ...options,
  });
}

export function useUpsertModelPortfolio() {
  const queryClient = useQueryClient();
  return useMutation<ModelPortfolio, Error, ModelPortfolioUpsertRequest>({
    mutationFn: (body) => adminApi.upsertModelPortfolio(body),
    onSuccess: () => {
      toast.success("Model portfolio saved");
      void queryClient.invalidateQueries({ queryKey: queryKeys.adminModelPortfolios });
    },
    onError: (error) =>
      toast.error("Could not save the model portfolio", {
        description: friendlyErrorMessage(error),
      }),
  });
}

export function useScoringSettings(
  options?: Partial<UseQueryOptions<ScoringSettings>>,
) {
  return useQuery({
    queryKey: queryKeys.adminScoring,
    queryFn: () => adminApi.scoring(),
    ...options,
  });
}

export function useUpdateScoringSettings() {
  const queryClient = useQueryClient();
  return useMutation<ScoringSettings, Error, ScoringSettingsUpdateRequest>({
    mutationFn: (body) => adminApi.updateScoring(body),
    onSuccess: () => {
      toast.success("Scoring settings saved");
      void queryClient.invalidateQueries({ queryKey: queryKeys.adminScoring });
    },
    onError: (error) =>
      toast.error("Could not save the scoring settings", {
        description: friendlyErrorMessage(error),
      }),
  });
}

export function useAdminUsers(
  params?: Record<string, unknown>,
  options?: Partial<UseQueryOptions<AdminUser[]>>,
) {
  return useQuery({
    queryKey: queryKeys.adminUsers(params),
    queryFn: () => adminApi.users(params),
    ...options,
  });
}

export function useAuditLogs(
  params?: AuditLogParams,
  options?: Partial<UseQueryOptions<Paginated<AuditLog> | AuditLog[]>>,
) {
  return useQuery({
    queryKey: queryKeys.adminAuditLogs(params),
    queryFn: () => adminApi.auditLogs(params),
    ...options,
  });
}

export function useFirmOverview(options?: Partial<UseQueryOptions<FirmOverview>>) {
  return useQuery({
    queryKey: queryKeys.adminOverview,
    queryFn: () => adminApi.overview(),
    ...options,
  });
}
