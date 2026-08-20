"use client";

import * as React from "react";
import Link from "next/link";
import { CheckCircle2, FileUp, Upload } from "lucide-react";
import { cn } from "@/lib/utils";
import { PageHeader } from "@/components/common/page-header";
import { StatTile } from "@/components/common/stat-tile";
import { EmptyState, ErrorState } from "@/components/common/states";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Field } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Select } from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableEmptyRow,
  TableHead,
  TableHeader,
  TableRow,
  TableWrapper,
} from "@/components/ui/table";
import { useIngestionJob, useInvestors, useUploadCas, unwrapList } from "@/hooks/use-investors";
import { formatCount, formatDateTime, humanise } from "@/lib/format";
import { INGESTION_STATUS } from "@/types/enums";
import type { IngestionJob, IngestionRowError } from "@/types/portfolio";

const STATUS_TONE: Record<string, "info" | "success" | "warning" | "danger"> = {
  [INGESTION_STATUS.PENDING]: "info",
  [INGESTION_STATUS.VALIDATING]: "info",
  [INGESTION_STATUS.SUCCESS]: "success",
  [INGESTION_STATUS.PARTIAL]: "warning",
  [INGESTION_STATUS.FAILED]: "danger",
};

function rowErrors(job: IngestionJob | undefined): IngestionRowError[] {
  return job?.error_report_json?.errors ?? [];
}

function ValidationReport({ job }: { job: IngestionJob }) {
  const errors = rowErrors(job);
  const total = job.total_rows || job.valid_rows + job.error_rows;
  const validPct = total > 0 ? (job.valid_rows / total) * 100 : 0;
  const settled =
    job.status !== INGESTION_STATUS.PENDING && job.status !== INGESTION_STATUS.VALIDATING;

  return (
    <div className="flex flex-col gap-4">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile label="Rows in file" value={formatCount(total)} hint={job.file_name} />
        <StatTile
          label="Accepted"
          value={formatCount(job.valid_rows)}
          valueClassName="text-opportunity"
          hint="Written to the snapshot"
        />
        <StatTile
          label="Rejected"
          value={formatCount(job.error_rows)}
          valueClassName={job.error_rows > 0 ? "text-severity-high" : undefined}
          hint="Reported below, never silently dropped"
        />
        <StatTile
          label="Status"
          value={humanise(job.status)}
          hint={job.created_at ? formatDateTime(job.created_at) : undefined}
          aside={
            <Badge size="sm" variant={STATUS_TONE[job.status] ?? "neutral"}>
              {humanise(job.status)}
            </Badge>
          }
        />
      </div>

      <Progress
        value={validPct}
        indicatorClassName={job.error_rows > 0 ? "bg-severity-medium" : "bg-opportunity"}
        label={`${job.valid_rows} of ${total} rows accepted`}
      />

      {!settled ? (
        <Alert variant="info" title="Validating">
          Schema and row-level checks are running. This panel updates itself.
        </Alert>
      ) : null}

      {settled && job.error_rows === 0 ? (
        <Alert variant="success" title="Every row passed validation">
          A new snapshot was created and the previous one demoted. Run an analysis to
          produce insights against it.
        </Alert>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Row-level errors</CardTitle>
          <CardDescription>
            Each rejected row, the column that failed and why. Fix them in the source
            file and re-upload — accepted rows are unaffected.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <TableWrapper>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-16">Row</TableHead>
                  <TableHead className="w-40">Column</TableHead>
                  <TableHead className="w-48">Value</TableHead>
                  <TableHead>Reason</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {errors.length === 0 ? (
                  <TableEmptyRow colSpan={4}>
                    <span className="flex items-center justify-center gap-2 text-xs text-muted-foreground">
                      <CheckCircle2 aria-hidden className="size-4 text-opportunity" />
                      No row-level errors were reported.
                    </span>
                  </TableEmptyRow>
                ) : (
                  errors.map((error, index) => (
                    <TableRow key={`${error.row_number}-${error.column ?? index}`}>
                      <TableCell className="tabular-nums">{error.row_number}</TableCell>
                      <TableCell className="font-mono text-2xs">
                        {error.column ?? "—"}
                      </TableCell>
                      <TableCell className="max-w-[200px] truncate font-mono text-2xs text-muted-foreground">
                        {error.value === null || error.value === undefined
                          ? "—"
                          : String(error.value)}
                      </TableCell>
                      <TableCell className="text-xs">
                        {error.message}
                        {error.code ? (
                          <span className="ml-1.5 font-mono text-2xs text-faint-foreground">
                            {error.code}
                          </span>
                        ) : null}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </TableWrapper>
        </CardContent>
      </Card>
    </div>
  );
}

export function UploadView() {
  const [investorId, setInvestorId] = React.useState("");
  const [file, setFile] = React.useState<File | null>(null);
  const [jobId, setJobId] = React.useState<string | null>(null);
  const inputRef = React.useRef<HTMLInputElement>(null);

  const investorsQuery = useInvestors();
  const investors = unwrapList(investorsQuery.data);
  const upload = useUploadCas(investorId);
  const jobQuery = useIngestionJob(jobId ?? undefined);

  // Poll the job the upload created, falling back to the mutation's own result.
  const job = jobQuery.data ?? upload.data;

  function submit() {
    if (!investorId || !file) return;
    upload.mutate(
      { file },
      { onSuccess: (created) => setJobId(created.id) },
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        eyebrow="Ingestion"
        title="Upload holdings"
        description="CSV, JSON or XLSX. Rows that fail validation are reported row by row rather than dropped, and a new immutable snapshot is created for the rows that pass."
      />

      <Card>
        <CardHeader>
          <CardTitle>New upload</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Client" htmlFor="upload-investor" required>
              <Select
                id="upload-investor"
                value={investorId}
                placeholder={
                  investorsQuery.isLoading ? "Loading clients…" : "Choose a client"
                }
                onChange={(event) => setInvestorId(event.target.value)}
                options={investors.map((investor) => ({
                  value: investor.id,
                  label: `${investor.full_name} · ${investor.client_code}`,
                }))}
              />
            </Field>

            <Field
              label="Holdings file"
              htmlFor="upload-file"
              description="Required columns are validated before any row is written."
            >
              <div className="flex items-center gap-2">
                <input
                  ref={inputRef}
                  id="upload-file"
                  type="file"
                  accept=".csv,.json,.xlsx"
                  className="sr-only"
                  onChange={(event) => setFile(event.target.files?.[0] ?? null)}
                />
                <Button
                  variant="secondary"
                  size="md"
                  onClick={() => inputRef.current?.click()}
                >
                  <FileUp aria-hidden />
                  Choose file
                </Button>
                <span
                  className={cn(
                    "min-w-0 truncate text-xs",
                    file ? "text-foreground" : "text-faint-foreground",
                  )}
                >
                  {file ? file.name : "No file selected"}
                </span>
              </div>
            </Field>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              loading={upload.isPending}
              disabled={!investorId || !file}
              onClick={submit}
            >
              <Upload aria-hidden />
              Upload and validate
            </Button>
            {investors.length === 0 && !investorsQuery.isLoading ? (
              <Link
                href="/clients"
                className={buttonVariants({ size: "md", variant: "ghost" })}
              >
                No clients yet — open your book
              </Link>
            ) : null}
          </div>

          {upload.isError ? (
            <ErrorState
              variant="bare"
              error={upload.error}
              title="The file could not be uploaded"
            />
          ) : null}
        </CardContent>
      </Card>

      {job ? (
        <ValidationReport job={job} />
      ) : (
        <EmptyState
          title="No upload in this session"
          description="Pick a client and a holdings file above. The validation report appears here as soon as the parser finishes."
          icon={<Upload aria-hidden className="size-6" />}
        />
      )}

      {job && investorId ? (
        <div className="flex justify-end">
          <Link
            href={`/clients/${investorId}`}
            className={buttonVariants({ size: "sm", variant: "secondary" })}
          >
            Open the client
          </Link>
        </div>
      ) : null}
    </div>
  );
}
