"use client";

import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryOptions,
} from "@tanstack/react-query";
import { investorsApi, portfoliosApi, ingestionApi } from "@/lib/api";
import { queryKeys } from "@/lib/query-client";
import { toast } from "@/components/ui/toast";
import { friendlyErrorMessage } from "@/lib/api/error";
import { INGESTION_STATUS } from "@/types/enums";
import type { Paginated } from "@/types/common";
import type {
  Investor,
  InvestorCreateRequest,
  InvestorListParams,
  InvestorSummary,
  InvestorUpdateRequest,
} from "@/types/investor";
import type {
  HoldingsResponse,
  IngestionJob,
  PortfolioSnapshot,
  PortfolioSummary,
} from "@/types/portfolio";

/** Normalises "array or paginated envelope" so screens only handle one shape. */
export function unwrapList<T>(payload: Paginated<T> | T[] | undefined | null): T[] {
  if (!payload) return [];
  return Array.isArray(payload) ? payload : (payload.items ?? []);
}

export function useInvestors(
  params?: InvestorListParams,
  options?: Partial<UseQueryOptions<Paginated<InvestorSummary> | InvestorSummary[]>>,
) {
  return useQuery({
    queryKey: queryKeys.investors(params),
    queryFn: () => investorsApi.list(params),
    ...options,
  });
}

export function useInvestor(
  investorId: string | undefined,
  options?: Partial<UseQueryOptions<InvestorSummary>>,
) {
  return useQuery({
    queryKey: queryKeys.investor(investorId ?? ""),
    queryFn: () => investorsApi.detail(investorId as string),
    enabled: Boolean(investorId),
    ...options,
  });
}

export function useCreateInvestor() {
  const queryClient = useQueryClient();
  return useMutation<Investor, Error, InvestorCreateRequest>({
    mutationFn: (body) => investorsApi.create(body),
    onSuccess: (investor) => {
      toast.success(`${investor.full_name} added`);
      void queryClient.invalidateQueries({ queryKey: ["investors"] });
    },
    onError: (error) =>
      toast.error("Could not create the client", {
        description: friendlyErrorMessage(error),
      }),
  });
}

export function useUpdateInvestor(investorId: string) {
  const queryClient = useQueryClient();
  return useMutation<Investor, Error, InvestorUpdateRequest>({
    mutationFn: (body) => investorsApi.update(investorId, body),
    onSuccess: () => {
      toast.success("Client updated");
      void queryClient.invalidateQueries({ queryKey: queryKeys.investor(investorId) });
      void queryClient.invalidateQueries({ queryKey: ["investors"] });
    },
    onError: (error) =>
      toast.error("Could not update the client", {
        description: friendlyErrorMessage(error),
      }),
  });
}

export function usePortfolioSummary(
  portfolioId: string | undefined,
  snapshotId?: string,
  options?: Partial<UseQueryOptions<PortfolioSummary>>,
) {
  return useQuery({
    queryKey: queryKeys.portfolioSummary(portfolioId ?? "", snapshotId),
    queryFn: () =>
      portfoliosApi.summary(portfolioId as string, snapshotId ? { snapshot_id: snapshotId } : undefined),
    enabled: Boolean(portfolioId),
    ...options,
  });
}

export function usePortfolioHoldings(
  portfolioId: string | undefined,
  params?: Record<string, unknown>,
  options?: Partial<UseQueryOptions<HoldingsResponse>>,
) {
  return useQuery({
    queryKey: queryKeys.portfolioHoldings(portfolioId ?? "", params),
    queryFn: () => portfoliosApi.holdings(portfolioId as string, params),
    enabled: Boolean(portfolioId),
    ...options,
  });
}

export function usePortfolioSnapshots(
  portfolioId: string | undefined,
  options?: Partial<UseQueryOptions<PortfolioSnapshot[]>>,
) {
  return useQuery({
    queryKey: queryKeys.portfolioSnapshots(portfolioId ?? ""),
    queryFn: () => portfoliosApi.snapshots(portfolioId as string),
    enabled: Boolean(portfolioId),
    ...options,
  });
}

/** CAS upload. Returns the ingestion job so the screen can poll its report. */
export function useUploadCas(investorId: string) {
  const queryClient = useQueryClient();
  return useMutation<IngestionJob, Error, { file: File; fields?: Record<string, string> }>({
    mutationFn: ({ file, fields }) => investorsApi.uploadCas(investorId, file, fields),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.investor(investorId) });
    },
    onError: (error) =>
      toast.error("Upload failed", { description: friendlyErrorMessage(error) }),
  });
}

/** Polls an ingestion job until validation settles. */
export function useIngestionJob(
  jobId: string | undefined,
  options?: Partial<UseQueryOptions<IngestionJob>> & { pollMs?: number },
) {
  const { pollMs = 1500, ...queryOptions } = options ?? {};
  return useQuery({
    queryKey: queryKeys.ingestionJob(jobId ?? ""),
    queryFn: () => ingestionApi.job(jobId as string),
    enabled: Boolean(jobId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === INGESTION_STATUS.PENDING || status === INGESTION_STATUS.VALIDATING
        ? pollMs
        : false;
    },
    ...queryOptions,
  });
}
