"use client";

import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryOptions,
} from "@tanstack/react-query";
import { analysisApi, portfoliosApi } from "@/lib/api";
import { queryKeys } from "@/lib/query-client";
import { toast } from "@/components/ui/toast";
import { friendlyErrorMessage } from "@/lib/api/error";
import { RUN_STATUS } from "@/types/enums";
import type {
  AnalyseRequest,
  AnalyseResponse,
  AnalysisRun,
  RunComparison,
} from "@/types/analysis";

/**
 * A single analysis run. While the run is `queued`/`running` the query polls;
 * once it settles it stops, and because the output is immutable per run it can
 * then be cached hard.
 */
export function useAnalysisRun(
  runId: string | undefined,
  options?: Partial<UseQueryOptions<AnalysisRun>> & { pollMs?: number },
) {
  const { pollMs = 1500, ...queryOptions } = options ?? {};
  return useQuery({
    queryKey: queryKeys.analysisRun(runId ?? ""),
    queryFn: () => analysisApi.run(runId as string),
    enabled: Boolean(runId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === RUN_STATUS.QUEUED || status === RUN_STATUS.RUNNING
        ? pollMs
        : false;
    },
    staleTime: Infinity,
    ...queryOptions,
  });
}

/** Run history for the client "History / compare runs" screen. */
export function useAnalysisHistory(
  params?: { portfolio_id?: string; investor_id?: string; limit?: number },
  options?: Partial<UseQueryOptions<AnalysisRun[]>>,
) {
  return useQuery({
    queryKey: queryKeys.analysisHistory(params),
    queryFn: () => analysisApi.history(params),
    enabled: Boolean(params?.portfolio_id || params?.investor_id),
    ...options,
  });
}

/** Before/after comparison of two runs — Demo Scenario 15. */
export function useRunComparison(
  beforeRunId: string | undefined,
  afterRunId: string | undefined,
  options?: Partial<UseQueryOptions<RunComparison>>,
) {
  return useQuery({
    queryKey: queryKeys.runComparison(beforeRunId ?? "", afterRunId ?? ""),
    queryFn: () => analysisApi.compare(beforeRunId as string, afterRunId as string),
    enabled: Boolean(beforeRunId && afterRunId),
    staleTime: Infinity,
    ...options,
  });
}

/**
 * Trigger analysis on a portfolio. Returns the new `analysis_run_id`; feed it
 * straight into `useAnalysisRun` to watch it complete.
 */
export function useTriggerAnalysis(portfolioId: string) {
  const queryClient = useQueryClient();

  return useMutation<AnalyseResponse, Error, AnalyseRequest | void>({
    mutationFn: (body) => portfoliosApi.analyse(portfolioId, body ?? undefined),
    onSuccess: () => {
      toast.info("Analysis started", { description: "Insights appear as it finishes." });
      void queryClient.invalidateQueries({ queryKey: ["runs"] });
      void queryClient.invalidateQueries({ queryKey: ["portfolio", portfolioId] });
    },
    onError: (error) => {
      toast.error("Could not start the analysis", {
        description: friendlyErrorMessage(error),
      });
    },
  });
}
