"use client";

import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryOptions,
} from "@tanstack/react-query";
import { insightsApi } from "@/lib/api";
import { queryKeys } from "@/lib/query-client";
import { toast } from "@/components/ui/toast";
import { friendlyErrorMessage } from "@/lib/api/error";
import type {
  ActionQueueParams,
  ActionQueueResponse,
  Insight,
  InsightAction,
  InsightActionRequest,
  InsightListParams,
  InsightListResponse,
} from "@/types/insight";
import { ACTION_TYPE } from "@/types/enums";

/** Filterable insight list. Pass `analysis_run_id` to pin a run. */
export function useInsights(
  params?: InsightListParams,
  options?: Partial<UseQueryOptions<InsightListResponse>>,
) {
  return useQuery({
    queryKey: queryKeys.insights(params),
    queryFn: () => insightsApi.list(params),
    ...options,
  });
}

export function useInsight(
  id: string | undefined,
  options?: Partial<UseQueryOptions<Insight>>,
) {
  return useQuery({
    queryKey: queryKeys.insight(id ?? ""),
    queryFn: () => insightsApi.detail(id as string),
    enabled: Boolean(id),
    ...options,
  });
}

/** The cross-client prioritised queue that is the advisor home screen. */
export function useActionQueue(
  params?: ActionQueueParams,
  options?: Partial<UseQueryOptions<ActionQueueResponse>>,
) {
  return useQuery({
    queryKey: queryKeys.actionQueue(params),
    queryFn: () => insightsApi.actionQueue(params),
    staleTime: 15_000,
    ...options,
  });
}

const ACTION_COPY: Record<string, string> = {
  [ACTION_TYPE.ACKNOWLEDGE]: "Insight acknowledged",
  [ACTION_TYPE.SNOOZE]: "Insight snoozed",
  [ACTION_TYPE.DISMISS]: "Insight dismissed",
  [ACTION_TYPE.MARK_DISCUSSED]: "Marked as discussed",
  [ACTION_TYPE.REOPEN]: "Insight reopened",
};

/**
 * Acknowledge / snooze / dismiss / mark discussed / reopen.
 * Invalidates the insight, the list and the action queue so the row moves.
 */
export function useInsightAction(insightId: string) {
  const queryClient = useQueryClient();

  return useMutation<InsightAction, Error, InsightActionRequest>({
    mutationFn: (body) => insightsApi.act(insightId, body),
    onSuccess: (_data, variables) => {
      toast.success(ACTION_COPY[variables.action_type] ?? "Insight updated");
      void queryClient.invalidateQueries({ queryKey: queryKeys.insight(insightId) });
      void queryClient.invalidateQueries({ queryKey: ["insights"] });
      void queryClient.invalidateQueries({ queryKey: ["action-queue"] });
    },
    onError: (error) => {
      toast.error("Could not update the insight", {
        description: friendlyErrorMessage(error),
      });
    },
  });
}
