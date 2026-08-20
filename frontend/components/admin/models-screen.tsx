"use client";

/**
 * `/models` — model portfolios and their allocation bands.
 *
 * The bands here are what `ASSET_ALLOCATION_MISMATCH` measures a client against
 * and what the advisor's allocation-vs-model chart draws, so the 100% rule is
 * not cosmetic: a model whose targets do not sum to 100 makes every drift
 * figure downstream wrong. Save stays blocked until the editor is clean.
 *
 * Seed values are README section 16.
 */
import * as React from "react";
import { Plus, RotateCcw, Save, Users } from "lucide-react";
import { formatPct, humanise } from "@/lib/format";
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
import { Field } from "@/components/ui/label";
import { Input, Textarea } from "@/components/ui/input";
import { Select, toOptions } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PageHeader } from "@/components/common/page-header";
import { EmptyState, ErrorState } from "@/components/common/states";
import { TableSkeleton } from "@/components/common/skeletons";
import { useModelPortfolios } from "@/hooks";
import { RISK_CATEGORIES, type RiskCategory } from "@/types/enums";
import { toModelPortfolios, type ModelPortfolioDto } from "./contracts";
import { useSaveModelPortfolio } from "./admin-client";
import {
  AllocationBandEditor,
  validateAllocations,
  type AllocationRow,
} from "./allocation-band-editor";

/** README section 16, "Model allocations (target %)". */
const SEED_BANDS: Record<RiskCategory, AllocationRow[]> = {
  conservative: [
    { asset_class: "equity", min_pct: 20, target_pct: 25, max_pct: 35 },
    { asset_class: "debt", min_pct: 50, target_pct: 60, max_pct: 70 },
    { asset_class: "cash", min_pct: 5, target_pct: 10, max_pct: 15 },
    { asset_class: "alternate", min_pct: 0, target_pct: 5, max_pct: 10 },
  ],
  moderate: [
    { asset_class: "equity", min_pct: 40, target_pct: 55, max_pct: 65 },
    { asset_class: "debt", min_pct: 25, target_pct: 35, max_pct: 45 },
    { asset_class: "cash", min_pct: 3, target_pct: 7, max_pct: 12 },
    { asset_class: "alternate", min_pct: 0, target_pct: 3, max_pct: 8 },
  ],
  aggressive: [
    { asset_class: "equity", min_pct: 65, target_pct: 75, max_pct: 85 },
    { asset_class: "debt", min_pct: 10, target_pct: 18, max_pct: 28 },
    { asset_class: "cash", min_pct: 2, target_pct: 5, max_pct: 8 },
    { asset_class: "alternate", min_pct: 0, target_pct: 2, max_pct: 7 },
  ],
};

interface ModelDraft {
  name: string;
  description: string;
  rows: AllocationRow[];
}

function draftFrom(model: ModelPortfolioDto): ModelDraft {
  return {
    name: model.name,
    description: model.description,
    rows: model.allocations.map((band) => ({
      asset_class: band.asset_class,
      min_pct: band.min_pct,
      target_pct: band.target_pct,
      max_pct: band.max_pct,
    })),
  };
}

function ModelEditor({ model }: { model: ModelPortfolioDto }) {
  const saveMutation = useSaveModelPortfolio();
  const initial = React.useMemo(() => draftFrom(model), [model]);

  const key = `${model.id}|${model.version}`;
  const [loadedKey, setLoadedKey] = React.useState(key);
  const [draft, setDraft] = React.useState<ModelDraft>(initial);
  if (loadedKey !== key) {
    setLoadedKey(key);
    setDraft(initial);
  }

  const validation = React.useMemo(() => validateAllocations(draft.rows), [draft.rows]);
  const isDirty = JSON.stringify(draft) !== JSON.stringify(initial);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="outline">{humanise(model.risk_category)}</Badge>
          <Badge variant="neutral">v{model.version}</Badge>
          <Badge variant={model.is_active ? "success" : "warning"} dot>
            {model.is_active ? "Active" : "Inactive"}
          </Badge>
          <span className="flex items-center gap-1 text-2xs text-muted-foreground">
            <Users aria-hidden className="size-3" />
            {model.investor_count} client{model.investor_count === 1 ? "" : "s"} mapped
          </span>
        </div>
        <div className="flex items-center gap-2">
          <Button
            type="button"
            size="sm"
            variant="ghost"
            className="text-2xs"
            disabled={!isDirty || saveMutation.isPending}
            onClick={() => setDraft(initial)}
          >
            <RotateCcw aria-hidden className="size-3" />
            Discard
          </Button>
          <Button
            type="button"
            size="sm"
            loading={saveMutation.isPending}
            disabled={!isDirty || !validation.valid}
            onClick={() =>
              saveMutation.mutate({
                id: model.id,
                name: draft.name.trim(),
                risk_category: model.risk_category,
                description: draft.description.trim() || null,
                is_active: model.is_active,
                allocations: draft.rows.map((row) => ({
                  asset_class: row.asset_class as AllocationRow["asset_class"],
                  min_pct: row.min_pct,
                  target_pct: row.target_pct,
                  max_pct: row.max_pct,
                })) as ModelPortfolioDto["allocations"],
              })
            }
          >
            <Save aria-hidden />
            Save model
          </Button>
        </div>
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        <Field label="Name" htmlFor={`name-${model.id}`} required>
          <Input
            id={`name-${model.id}`}
            value={draft.name}
            disabled={saveMutation.isPending}
            onChange={(event) => setDraft((prev) => ({ ...prev, name: event.target.value }))}
          />
        </Field>
        <Field
          label="Description"
          htmlFor={`desc-${model.id}`}
          description="Shown on the advisor's allocation-vs-model panel as the cited model."
        >
          <Textarea
            id={`desc-${model.id}`}
            className="min-h-9"
            rows={2}
            value={draft.description}
            disabled={saveMutation.isPending}
            onChange={(event) =>
              setDraft((prev) => ({ ...prev, description: event.target.value }))
            }
          />
        </Field>
      </div>

      <AllocationBandEditor
        rows={draft.rows}
        disabled={saveMutation.isPending}
        onChange={(rows) => setDraft((prev) => ({ ...prev, rows }))}
        onReset={() =>
          setDraft((prev) => ({
            ...prev,
            rows: SEED_BANDS[model.risk_category] ?? prev.rows,
          }))
        }
      />

      {!validation.valid ? (
        <Alert variant="danger" title="Fix the bands before saving">
          Targets currently sum to {formatPct(validation.targetTotal, 2)}. Every row also needs
          min ≤ target ≤ max.
        </Alert>
      ) : null}
    </div>
  );
}

function CreateModelDialog({
  open,
  onOpenChange,
  existing,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  existing: ModelPortfolioDto[];
}) {
  const saveMutation = useSaveModelPortfolio();
  const [riskCategory, setRiskCategory] = React.useState<RiskCategory>("moderate");
  const [name, setName] = React.useState("");

  const taken = existing.map((model) => model.risk_category);

  return (
    <Dialog open={open} onOpenChange={onOpenChange} labelledBy="create-model">
      <DialogHeader onClose={() => onOpenChange(false)}>
        <DialogTitle id="create-model">New model portfolio</DialogTitle>
        <DialogDescription>
          Starts from the README section 16 defaults for the chosen risk category. You can adjust
          the bands before or after saving.
        </DialogDescription>
      </DialogHeader>
      <DialogBody className="flex flex-col gap-3">
        <Field label="Risk category" htmlFor="new-model-risk" required>
          <Select
            id="new-model-risk"
            value={riskCategory}
            onChange={(event) => setRiskCategory(event.target.value as RiskCategory)}
            options={toOptions(RISK_CATEGORIES, humanise)}
          />
        </Field>
        {taken.includes(riskCategory) ? (
          <Alert variant="warning" title="A model already exists for this risk category">
            Investors map to one model per category; adding a second means choosing which is
            active.
          </Alert>
        ) : null}
        <Field label="Name" htmlFor="new-model-name" required>
          <Input
            id="new-model-name"
            value={name}
            placeholder={`${humanise(riskCategory)} v1`}
            onChange={(event) => setName(event.target.value)}
          />
        </Field>
      </DialogBody>
      <DialogFooter>
        <Button variant="secondary" size="sm" onClick={() => onOpenChange(false)}>
          Cancel
        </Button>
        <Button
          size="sm"
          loading={saveMutation.isPending}
          onClick={() =>
            saveMutation.mutate(
              {
                name: name.trim() || `${humanise(riskCategory)} v1`,
                risk_category: riskCategory,
                is_active: true,
                allocations: SEED_BANDS[riskCategory].map((row) => ({
                  asset_class: row.asset_class as ModelPortfolioDto["allocations"][number]["asset_class"],
                  min_pct: row.min_pct,
                  target_pct: row.target_pct,
                  max_pct: row.max_pct,
                })),
              },
              {
                onSuccess: () => {
                  setName("");
                  onOpenChange(false);
                },
              },
            )
          }
        >
          Create model
        </Button>
      </DialogFooter>
    </Dialog>
  );
}

export function ModelsScreen() {
  const modelsQuery = useModelPortfolios();
  const [createOpen, setCreateOpen] = React.useState(false);

  const models = React.useMemo(
    () => toModelPortfolios(modelsQuery.data),
    [modelsQuery.data],
  );

  const [activeTab, setActiveTab] = React.useState("");
  const firstId = models[0]?.id ?? "";
  const [seededTab, setSeededTab] = React.useState(firstId);
  if (seededTab !== firstId && !activeTab) {
    setSeededTab(firstId);
    setActiveTab(firstId);
  }

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        eyebrow="Configuration"
        title="Model portfolios"
        description="Allocation bands per risk profile. Σ target must be 100% and every band needs min ≤ target ≤ max."
        actions={
          <Button size="sm" variant="secondary" onClick={() => setCreateOpen(true)}>
            <Plus aria-hidden />
            New model
          </Button>
        }
      />

      {modelsQuery.isError ? (
        <ErrorState error={modelsQuery.error} onRetry={() => void modelsQuery.refetch()} />
      ) : modelsQuery.isPending ? (
        <TableSkeleton rows={5} columns={5} />
      ) : models.length === 0 ? (
        <EmptyState
          title="No model portfolios yet"
          description="Without a model there is nothing to measure allocation drift against, so ASSET_ALLOCATION_MISMATCH cannot fire. Seed one per risk category to get started."
          action={
            <Button size="sm" onClick={() => setCreateOpen(true)}>
              <Plus aria-hidden />
              Create the first model
            </Button>
          }
        />
      ) : (
        <Tabs value={activeTab || firstId} onValueChange={setActiveTab}>
          <TabsList>
            {models.map((model) => (
              <TabsTrigger key={model.id} value={model.id}>
                {model.name || humanise(model.risk_category)}
                <Badge size="sm" variant="neutral" className="ml-1.5 font-normal">
                  {model.investor_count}
                </Badge>
              </TabsTrigger>
            ))}
          </TabsList>

          {models.map((model) => (
            <TabsContent key={model.id} value={model.id}>
              <Card>
                <CardHeader>
                  <CardTitle>{model.name || humanise(model.risk_category)}</CardTitle>
                </CardHeader>
                <CardContent>
                  <ModelEditor model={model} />
                </CardContent>
              </Card>
            </TabsContent>
          ))}
        </Tabs>
      )}

      <CreateModelDialog open={createOpen} onOpenChange={setCreateOpen} existing={models} />
    </div>
  );
}
