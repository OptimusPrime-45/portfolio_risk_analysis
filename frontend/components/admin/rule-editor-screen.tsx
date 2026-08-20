"use client";

/**
 * `/rules/[ruleCode]` — the scoped threshold editor.
 *
 * The demo path this has to support end to end (README section 14, scenario 5):
 * pick `risk_category:moderate`, move `max_sector_pct` 30 → 40, look at the
 * impact preview, commit, and the advisor side shows the before/after delta on
 * the next run.
 *
 * Three things make it a governance tool rather than a settings page:
 *   1. the form is generated from `param_schema_json`, never hand-coded;
 *   2. every key says whether it is inherited (and from where) or overridden;
 *   3. saving is a new version in a chain, previewed before it is committed.
 */
import * as React from "react";
import Link from "next/link";
import {
  ArrowLeft,
  Eye,
  GitCommitVertical,
  RotateCcw,
  Save,
  SlidersHorizontal,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { formatScopeLabel, humanise } from "@/lib/format";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogBody,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PageHeader } from "@/components/common/page-header";
import { ErrorState } from "@/components/common/states";
import { PageSkeleton } from "@/components/common/skeletons";
import { Disclaimer } from "@/components/common/disclaimer";
import { insightTypeMeta } from "@/lib/severity";
import {
  usePreviewImpact,
  useRule,
  useRuleConfigs,
  useUpsertRuleConfig,
  useAdminUsers,
  useInvestors,
  unwrapList,
} from "@/hooks";
import { SCOPE_TYPE } from "@/types/enums";
import type { InvestorSummary } from "@/types/investor";
import type { PreviewImpactRequest, RuleConfigUpsertRequest } from "@/types/admin";
import {
  toAdminUsers,
  toPreviewImpact,
  toRuleConfigs,
  toRuleDetail,
  type Dict,
  type PreviewImpactDto,
} from "./contracts";
import { paramFieldsFrom, describeParamValue } from "./param-schema";
import {
  GLOBAL_SCOPE,
  buildScopeChain,
  findConfigForScope,
  resolveInherited,
  resolveParams,
  scopeSelectionLabel,
  DEFAULT_SOURCE,
  type ScopeContext,
  type ScopeSelection,
} from "./resolve";
import { ScopeSelector } from "./scope-selector";
import { RuleConfigForm, pruneRedundantOverrides } from "./rule-config-form";
import { ThresholdImpactPreview, ParamDiffList } from "./threshold-impact-preview";
import { VersionHistory } from "./version-history";

interface Draft {
  overrides: Dict;
  priorityWeight: number | null;
  minOpportunityAmount: number | null;
  isEnabled: boolean;
}

function draftsEqual(a: Draft, b: Draft): boolean {
  return (
    JSON.stringify(a.overrides) === JSON.stringify(b.overrides) &&
    a.priorityWeight === b.priorityWeight &&
    a.minOpportunityAmount === b.minOpportunityAmount &&
    a.isEnabled === b.isEnabled
  );
}

export function RuleEditorScreen({ ruleCode }: { ruleCode: string }) {
  const ruleQuery = useRule(ruleCode);
  const configsQuery = useRuleConfigs(ruleCode);
  const advisorsQuery = useAdminUsers({ role: "advisor" });
  const investorsQuery = useInvestors({ page_size: 200 });

  const previewMutation = usePreviewImpact(ruleCode);
  const upsertMutation = useUpsertRuleConfig(ruleCode);

  const [selection, setSelection] = React.useState<ScopeSelection>(GLOBAL_SCOPE);
  const [context, setContext] = React.useState<ScopeContext>({});
  const [note, setNote] = React.useState("");
  const [confirmOpen, setConfirmOpen] = React.useState(false);
  const [preview, setPreview] = React.useState<PreviewImpactDto | undefined>();

  const rule = React.useMemo(
    () => (ruleQuery.data ? toRuleDetail(ruleQuery.data) : undefined),
    [ruleQuery.data],
  );
  const configs = React.useMemo(
    () => toRuleConfigs(configsQuery.data, ruleCode),
    [configsQuery.data, ruleCode],
  );
  const advisors = React.useMemo(
    () => toAdminUsers(advisorsQuery.data).filter((user) => user.role === "advisor"),
    [advisorsQuery.data],
  );
  const investors = React.useMemo<InvestorSummary[]>(
    () => unwrapList(investorsQuery.data),
    [investorsQuery.data],
  );

  const defaultParams = React.useMemo(
    () => configs.default_params_json ?? rule?.default_params_json ?? {},
    [configs.default_params_json, rule?.default_params_json],
  );
  const paramSchema = React.useMemo(
    () =>
      Object.keys(configs.param_schema_json).length > 0
        ? configs.param_schema_json
        : (rule?.param_schema_json ?? {}),
    [configs.param_schema_json, rule?.param_schema_json],
  );

  const chain = React.useMemo(
    () => buildScopeChain(selection, context),
    [selection, context],
  );
  const inherited = React.useMemo(
    () => resolveInherited(defaultParams, configs.current, chain),
    [defaultParams, configs.current, chain],
  );
  const stored = React.useMemo(
    () => resolveParams(defaultParams, configs.current, chain),
    [defaultParams, configs.current, chain],
  );

  const existing = React.useMemo(
    () => findConfigForScope(configs.current, selection),
    [configs.current, selection],
  );

  const initialDraft = React.useMemo<Draft>(
    () => ({
      overrides: { ...(existing?.params_json ?? {}) },
      priorityWeight: existing?.priority_weight ?? null,
      minOpportunityAmount: existing?.min_opportunity_amount ?? null,
      isEnabled: existing?.is_enabled ?? true,
    }),
    [existing],
  );

  // Reset the draft whenever the edited scope — or the version underneath it —
  // changes. Adjusting state during render is the documented pattern for this;
  // an effect would render one frame with the previous scope's values.
  const draftKey = `${scopeSelectionLabel(selection)}|${existing?.id ?? "none"}|${existing?.version ?? 0}`;
  const [loadedKey, setLoadedKey] = React.useState(draftKey);
  const [draft, setDraft] = React.useState<Draft>(initialDraft);
  if (loadedKey !== draftKey) {
    setLoadedKey(draftKey);
    setDraft(initialDraft);
    setPreview(undefined);
  }

  const fields = React.useMemo(
    () => paramFieldsFrom(paramSchema, stored.values),
    [paramSchema, stored.values],
  );

  const prunedOverrides = React.useMemo(
    () => pruneRedundantOverrides(draft.overrides, inherited),
    [draft.overrides, inherited],
  );

  const isDirty = !draftsEqual(draft, initialDraft);
  const needsRef =
    selection.scope_type !== SCOPE_TYPE.GLOBAL &&
    !selection.scope_ref_key &&
    !selection.scope_ref_id;
  const canSubmit = isDirty && !needsRef && !upsertMutation.isPending;

  const requestBody = React.useCallback(
    (extra: Record<string, unknown> = {}) =>
      ({
        scope_type: selection.scope_type,
        scope_ref_key: selection.scope_ref_key,
        scope_ref_id: selection.scope_ref_id,
        // The live API names this `params`; the shared type mirror calls it
        // `params_json`. Sending both keeps either contract happy — the
        // unrecognised one is ignored by Pydantic.
        params: prunedOverrides,
        params_json: prunedOverrides,
        priority_weight: draft.priorityWeight,
        min_opportunity_amount: draft.minOpportunityAmount,
        is_enabled: draft.isEnabled,
        ...extra,
      }) as unknown,
    [selection, prunedOverrides, draft],
  );

  const runPreview = React.useCallback(() => {
    previewMutation.mutate(
      requestBody({ max_investors: 200 }) as PreviewImpactRequest,
      { onSuccess: (data) => setPreview(toPreviewImpact(data)) },
    );
  }, [previewMutation, requestBody]);

  const commit = React.useCallback(() => {
    upsertMutation.mutate(
      requestBody({ note: note.trim() || undefined }) as RuleConfigUpsertRequest,
      {
        onSuccess: () => {
          setConfirmOpen(false);
          setNote("");
          setPreview(undefined);
        },
      },
    );
  }, [upsertMutation, requestBody, note]);

  const handleScopeChange = React.useCallback(
    (next: ScopeSelection, nextContext: ScopeContext) => {
      setSelection(next);
      setContext(nextContext);
    },
    [],
  );

  if (ruleQuery.isPending || configsQuery.isPending) {
    return <PageSkeleton />;
  }

  if (ruleQuery.isError || !rule) {
    return (
      <ErrorState
        error={ruleQuery.error}
        title="Rule not found"
        description={`No rule definition is catalogued as "${ruleCode}".`}
        onRetry={() => void ruleQuery.refetch()}
      />
    );
  }

  const typeMeta = insightTypeMeta(rule.insight_type);
  const scopeLabel = scopeSelectionLabel(selection);
  const allVersions = [...configs.current, ...configs.history];

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        eyebrow={
          <Link
            href="/rules"
            className="inline-flex items-center gap-1 hover:text-foreground"
          >
            <ArrowLeft aria-hidden className="size-3" />
            Rule catalogue
          </Link>
        }
        title={rule.name}
        description={rule.description}
        actions={
          <>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={runPreview}
              loading={previewMutation.isPending}
              disabled={needsRef}
            >
              <Eye aria-hidden />
              Preview impact
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={!canSubmit}
              onClick={() => setConfirmOpen(true)}
            >
              <Save aria-hidden />
              Save new version
            </Button>
          </>
        }
      >
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge variant="severity" className={typeMeta.badgeClass}>
            {typeMeta.label}
          </Badge>
          <Badge variant="outline">{humanise(rule.dimension)}</Badge>
          <Badge variant="neutral" className="font-mono font-normal">
            {rule.code}
          </Badge>
          {rule.is_system ? <Badge variant="neutral">system rule</Badge> : null}
          {!rule.is_active ? <Badge variant="warning">disabled</Badge> : null}
          <span className="text-2xs text-faint-foreground">
            {rule.config_count} scoped config{rule.config_count === 1 ? "" : "s"} ·{" "}
            {rule.fired_count} insight{rule.fired_count === 1 ? "" : "s"} produced
          </span>
        </div>
      </PageHeader>

      {!rule.is_active ? (
        <Alert variant="warning" title="This rule is disabled">
          Thresholds can still be edited, but the engine will not evaluate the rule until it is
          re-enabled from the catalogue.
        </Alert>
      ) : null}

      <div className="grid gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <SlidersHorizontal aria-hidden className="size-4 text-muted-foreground" />
              Thresholds
            </CardTitle>
            <p className="text-xs text-muted-foreground">
              Rendered from this rule&apos;s <code className="font-mono">param_schema_json</code>.
              Only the keys you override are stored; the rest keep inheriting.
            </p>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <ScopeSelector
              value={selection}
              onChange={handleScopeChange}
              configs={configs.current}
              layers={stored.layers}
              advisors={advisors}
              investors={investors}
              disabled={upsertMutation.isPending}
            />

            <Separator />

            <RuleConfigForm
              fields={fields}
              inherited={inherited}
              overrides={draft.overrides}
              onOverridesChange={(overrides) => setDraft((prev) => ({ ...prev, overrides }))}
              priorityWeight={draft.priorityWeight}
              onPriorityWeightChange={(priorityWeight) =>
                setDraft((prev) => ({ ...prev, priorityWeight }))
              }
              minOpportunityAmount={draft.minOpportunityAmount}
              onMinOpportunityAmountChange={(minOpportunityAmount) =>
                setDraft((prev) => ({ ...prev, minOpportunityAmount }))
              }
              isEnabled={draft.isEnabled}
              onIsEnabledChange={(isEnabled) => setDraft((prev) => ({ ...prev, isEnabled }))}
              defaultPriorityWeight={rule.default_priority_weight}
              disabled={upsertMutation.isPending}
            />

            <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-surface-2/40 px-3 py-2">
              <p className="text-2xs text-muted-foreground">
                {isDirty
                  ? `${Object.keys(prunedOverrides).length} key${
                      Object.keys(prunedOverrides).length === 1 ? "" : "s"
                    } would be stored at ${formatScopeLabel(scopeLabel)}.`
                  : "No unsaved changes at this scope."}
              </p>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="text-2xs"
                disabled={!isDirty || upsertMutation.isPending}
                onClick={() => setDraft(initialDraft)}
              >
                <RotateCcw aria-hidden className="size-3" />
                Discard changes
              </Button>
            </div>
          </CardContent>
        </Card>

        <div className="flex flex-col gap-4">
          <Card>
            <CardHeader>
              <CardTitle>Resolved for this scope</CardTitle>
              <p className="text-xs text-muted-foreground">
                What the engine would read for an investor matching{" "}
                {formatScopeLabel(scopeLabel)}.
              </p>
            </CardHeader>
            <CardContent className="flex flex-col gap-2">
              {fields.length === 0 ? (
                <p className="text-xs text-muted-foreground">This rule has no parameters.</p>
              ) : (
                <dl className="flex flex-col gap-1.5">
                  {fields.map((field) => {
                    const isOverridden = Object.prototype.hasOwnProperty.call(
                      draft.overrides,
                      field.key,
                    );
                    const value = isOverridden
                      ? draft.overrides[field.key]
                      : inherited.values[field.key];
                    const source = isOverridden
                      ? scopeLabel
                      : (inherited.sources[field.key] ?? DEFAULT_SOURCE);
                    return (
                      <div
                        key={field.key}
                        className="flex items-baseline justify-between gap-2 border-b border-border pb-1.5 last:border-0"
                      >
                        <dt className="min-w-0">
                          <span className="block truncate text-xs">{field.label}</span>
                          <span
                            className={cn(
                              "block text-2xs",
                              isOverridden ? "text-primary" : "text-faint-foreground",
                            )}
                          >
                            {source === DEFAULT_SOURCE
                              ? "rule default"
                              : formatScopeLabel(source)}
                          </span>
                        </dt>
                        <dd className="shrink-0 text-sm font-medium tabular-nums">
                          {describeParamValue(field, value)}
                        </dd>
                      </div>
                    );
                  })}
                </dl>
              )}

              <Separator className="my-1" />
              <p className="text-2xs text-faint-foreground">
                Precedence: investor &gt; advisor &gt; segment &gt; risk category &gt; global,
                merged key by key. Values above show the winning scope for each key.
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Explanation template</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-2">
              <p className="rounded-md bg-surface-2 px-2.5 py-2 font-mono text-2xs leading-relaxed text-muted-foreground">
                {rule.explanation_template || "—"}
              </p>
              <p className="rounded-md bg-surface-2 px-2.5 py-2 font-mono text-2xs leading-relaxed text-muted-foreground">
                {rule.action_template || "—"}
              </p>
              <Disclaimer />
            </CardContent>
          </Card>
        </div>
      </div>

      <Tabs defaultValue="preview">
        <TabsList>
          <TabsTrigger value="preview">
            <Eye aria-hidden className="mr-1.5 size-3.5" />
            Impact preview
          </TabsTrigger>
          <TabsTrigger value="history">
            <GitCommitVertical aria-hidden className="mr-1.5 size-3.5" />
            Version history
            <Badge size="sm" variant="neutral" className="ml-1.5">
              {allVersions.length}
            </Badge>
          </TabsTrigger>
        </TabsList>

        <TabsContent value="preview">
          <ThresholdImpactPreview
            preview={preview}
            isPending={previewMutation.isPending}
            error={previewMutation.isError ? previewMutation.error : undefined}
            fields={fields}
          />
        </TabsContent>

        <TabsContent value="history">
          <VersionHistory
            versions={allVersions}
            fields={fields}
            focusScopeLabel={scopeLabel}
            onSelectScope={(version) =>
              handleScopeChange(
                {
                  scope_type: version.scope_type,
                  scope_ref_key: version.scope_ref_key,
                  scope_ref_id: version.scope_ref_id,
                },
                {},
              )
            }
          />
        </TabsContent>
      </Tabs>

      {/* Commit confirmation — a threshold change rewrites every advisor's queue. */}
      <Dialog open={confirmOpen} onOpenChange={setConfirmOpen} labelledBy="commit-threshold">
        <DialogHeader onClose={() => setConfirmOpen(false)}>
          <DialogTitle id="commit-threshold">
            Commit a new version at {formatScopeLabel(scopeLabel)}?
          </DialogTitle>
          <DialogDescription>
            This writes config version {(existing?.version ?? 0) + 1} and retires the current row
            through <code className="font-mono">superseded_by_id</code>. Nothing is deleted, and the
            change applies from the next analysis run.
          </DialogDescription>
        </DialogHeader>
        <DialogBody className="flex flex-col gap-3">
          <div>
            <p className="text-2xs font-medium tracking-wide text-muted-foreground uppercase">
              Parameter change
            </p>
            <ParamDiffList
              className="mt-1.5"
              before={existing?.params_json ?? {}}
              after={prunedOverrides}
              fields={fields}
            />
          </div>

          {preview ? (
            <div className="rounded-md border border-border bg-surface-2/40 p-3">
              <ThresholdImpactPreview preview={preview} fields={fields} variant="compact" />
            </div>
          ) : (
            <Alert variant="warning" title="No impact preview has been run">
              You are about to change what every advisor in scope sees in their queue without
              checking the effect first. Cancel and run the preview if that was not deliberate.
            </Alert>
          )}

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="config-note">Change note</Label>
            <Input
              id="config-note"
              value={note}
              maxLength={500}
              placeholder="Why is this changing? Recorded in the audit trail."
              onChange={(event) => setNote(event.target.value)}
            />
          </div>
        </DialogBody>
        <DialogFooter>
          <Button variant="secondary" size="sm" onClick={() => setConfirmOpen(false)}>
            Cancel
          </Button>
          <Button size="sm" loading={upsertMutation.isPending} onClick={commit}>
            <Save aria-hidden />
            Commit version
          </Button>
        </DialogFooter>
      </Dialog>
    </div>
  );
}
