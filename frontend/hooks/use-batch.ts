"use client";

import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryOptions,
} from "@tanstack/react-query";
import { batchApi, portfoliosApi, reportsApi, simulationsApi } from "@/lib/api";
import { queryKeys } from "@/lib/query-client";
import { toast } from "@/components/ui/toast";
import { friendlyErrorMessage } from "@/lib/api/error";
import { BATCH_STATUS } from "@/types/enums";
import type { BatchAnalyseRequest, BatchRun } from "@/types/analysis";
import type { OverlapMatrixResponse } from "@/types/portfolio";
import type {
  Report,
  ReportListParams,
  ReportRequest,
  SimulationRequest,
  SimulationResult,
} from "@/types/simulation";

/** Book- or firm-wide fan-out run. */
export function useTriggerBatch() {
  const queryClient = useQueryClient();
  return useMutation<BatchRun, Error, BatchAnalyseRequest>({
    mutationFn: (body) => batchApi.analyse(body),
    onSuccess: () => {
      toast.info("Batch analysis started");
      void queryClient.invalidateQueries({ queryKey: ["batch"] });
    },
    onError: (error) =>
      toast.error("Could not start the batch run", {
        description: friendlyErrorMessage(error),
      }),
  });
}

export function useBatchRun(
  batchId: string | undefined,
  options?: Partial<UseQueryOptions<BatchRun>> & { pollMs?: number },
) {
  const { pollMs = 2000, ...queryOptions } = options ?? {};
  return useQuery({
    queryKey: queryKeys.batchRun(batchId ?? ""),
    queryFn: () => batchApi.detail(batchId as string),
    enabled: Boolean(batchId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === BATCH_STATUS.QUEUED || status === BATCH_STATUS.RUNNING
        ? pollMs
        : false;
    },
    ...queryOptions,
  });
}

export function useBatchRuns(
  params?: { limit?: number },
  options?: Partial<UseQueryOptions<BatchRun[]>>,
) {
  return useQuery({
    queryKey: queryKeys.batchRuns(params),
    queryFn: () => batchApi.list(params),
    ...options,
  });
}

/** Fund overlap matrix for the heat map. */
export function usePortfolioOverlap(
  portfolioId: string | undefined,
  runId?: string,
  options?: Partial<UseQueryOptions<OverlapMatrixResponse>>,
) {
  return useQuery({
    queryKey: queryKeys.portfolioOverlap(portfolioId ?? "", runId),
    queryFn: () =>
      portfoliosApi.overlap(portfolioId as string, runId ? { analysis_run_id: runId } : undefined),
    enabled: Boolean(portfolioId),
    ...options,
  });
}

/** What-if run. Pure engine call on the backend; nothing persists unless saved. */
export function useSimulation() {
  return useMutation<SimulationResult, Error, SimulationRequest>({
    mutationFn: (body) => simulationsApi.run(body),
    onError: (error) =>
      toast.error("Simulation failed", { description: friendlyErrorMessage(error) }),
  });
}

export function useReports(
  params?: ReportListParams,
  options?: Partial<UseQueryOptions<Report[]>>,
) {
  return useQuery({
    queryKey: queryKeys.reports(params),
    queryFn: () => reportsApi.list(params),
    ...options,
  });
}

export function useGenerateReport() {
  const queryClient = useQueryClient();
  return useMutation<Report, Error, ReportRequest>({
    mutationFn: (body) => reportsApi.create(body),
    onSuccess: () => {
      toast.info("Report queued", { description: "It appears here when ready." });
      void queryClient.invalidateQueries({ queryKey: ["reports"] });
    },
    onError: (error) =>
      toast.error("Could not generate the report", {
        description: friendlyErrorMessage(error),
      }),
  });
}
