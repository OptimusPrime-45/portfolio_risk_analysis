/**
 * Client-side mirror of `backend/app/engine/config_resolver.py`.
 *
 * The resolver walks the scope ladder least → most specific and merges
 * `params_json` **key by key**, so an override that sets only
 * `max_sector_pct` keeps inheriting every other key. The console has to show
 * that, not just the winning number — hence `sources`, which records which
 * scope each individual key came from.
 *
 * This is display logic only. The backend re-resolves on every run and is the
 * authority; if the two ever disagree, the backend is right.
 */
import { SCOPE_PRECEDENCE, SCOPE_TYPE, type ScopeType } from "@/types/enums";
import { scopeLabelOf, type Dict, type RuleConfigVersionDto } from "./contracts";

/** What the admin is currently editing. */
export interface ScopeSelection {
  scope_type: ScopeType;
  /** Enum-ish key for keyed scopes: `moderate`, `HNI`. */
  scope_ref_key: string | null;
  /** Row id for advisor / investor scopes. */
  scope_ref_id: string | null;
}

export const GLOBAL_SCOPE: ScopeSelection = {
  scope_type: SCOPE_TYPE.GLOBAL,
  scope_ref_key: null,
  scope_ref_id: null,
};

/**
 * Everything we know about the entity behind the selected scope. An investor
 * belongs to a risk category, a segment and an advisor, so selecting an
 * investor scope lets us show the *whole* ladder; selecting a segment only
 * pins that one rung.
 */
export interface ScopeContext {
  riskCategory?: string | null;
  segment?: string | null;
  advisorId?: string | null;
  investorId?: string | null;
}

export function scopeSelectionLabel(scope: ScopeSelection): string {
  return scopeLabelOf(scope.scope_type, scope.scope_ref_key, scope.scope_ref_id);
}

export function sameScope(a: ScopeSelection, b: ScopeSelection): boolean {
  return scopeSelectionLabel(a) === scopeSelectionLabel(b);
}

/** True when this scope type needs a sub-key/id before it can be saved. */
export function scopeNeedsRef(scopeType: ScopeType): boolean {
  return scopeType !== SCOPE_TYPE.GLOBAL;
}

/**
 * The precedence ladder that applies to the selected scope, least → most
 * specific. Rungs we cannot pin (e.g. the risk category of an arbitrary
 * advisor) are simply left out — the UI says so rather than guessing.
 */
export function buildScopeChain(
  target: ScopeSelection,
  context: ScopeContext = {},
): ScopeSelection[] {
  const targetIndex = SCOPE_PRECEDENCE.indexOf(target.scope_type);
  const chain: ScopeSelection[] = [];

  for (const scopeType of SCOPE_PRECEDENCE) {
    const index = SCOPE_PRECEDENCE.indexOf(scopeType);
    if (index > targetIndex) break;

    if (index === targetIndex) {
      chain.push(target);
      continue;
    }

    switch (scopeType) {
      case SCOPE_TYPE.GLOBAL:
        chain.push(GLOBAL_SCOPE);
        break;
      case SCOPE_TYPE.RISK_CATEGORY:
        if (context.riskCategory) {
          chain.push({
            scope_type: SCOPE_TYPE.RISK_CATEGORY,
            scope_ref_key: context.riskCategory,
            scope_ref_id: null,
          });
        }
        break;
      case SCOPE_TYPE.SEGMENT:
        if (context.segment) {
          chain.push({
            scope_type: SCOPE_TYPE.SEGMENT,
            scope_ref_key: context.segment,
            scope_ref_id: null,
          });
        }
        break;
      case SCOPE_TYPE.ADVISOR:
        if (context.advisorId) {
          chain.push({
            scope_type: SCOPE_TYPE.ADVISOR,
            scope_ref_key: null,
            scope_ref_id: context.advisorId,
          });
        }
        break;
      default:
        break;
    }
  }

  return chain;
}

export function findConfigForScope(
  configs: RuleConfigVersionDto[],
  scope: ScopeSelection,
): RuleConfigVersionDto | undefined {
  const label = scopeSelectionLabel(scope);
  return configs.find((config) => config.scope_label === label);
}

/** One rung of the ladder as the UI renders it. */
export interface ResolutionLayer {
  scope: ScopeSelection;
  label: string;
  config?: RuleConfigVersionDto;
  /** Keys this rung actually set (the partial override it stored). */
  keys: string[];
  /** Keys still winning at this rung after everything above it applied. */
  winningKeys: string[];
  isTarget: boolean;
}

export interface Resolution {
  /** Merged parameter values, most specific wins per key. */
  values: Dict;
  /** key → scope label that supplied it (`"default"` for the rule default). */
  sources: Record<string, string>;
  layers: ResolutionLayer[];
  /** The winning scope overall — what `source_scope` would be on an insight. */
  sourceScope: string;
}

export const DEFAULT_SOURCE = "default";

/**
 * Merge the rule default and every rung of the chain, key by key.
 *
 * An explicit `null` in a stored override means "inherit", not "unset" —
 * matching the backend, which skips null values during the merge.
 */
export function resolveParams(
  defaultParams: Dict,
  configs: RuleConfigVersionDto[],
  chain: ScopeSelection[],
): Resolution {
  const values: Dict = { ...defaultParams };
  const sources: Record<string, string> = {};
  for (const key of Object.keys(defaultParams)) sources[key] = DEFAULT_SOURCE;

  const layers: ResolutionLayer[] = [];
  let sourceScope = DEFAULT_SOURCE;

  chain.forEach((scope, index) => {
    const label = scopeSelectionLabel(scope);
    const config = findConfigForScope(configs, scope);
    const keys: string[] = [];

    if (config && config.is_enabled !== false) {
      for (const [key, value] of Object.entries(config.params_json)) {
        if (value === null || value === undefined) continue;
        values[key] = value;
        sources[key] = label;
        keys.push(key);
      }
      if (keys.length) sourceScope = label;
    }

    layers.push({
      scope,
      label,
      config,
      keys,
      winningKeys: [],
      isTarget: index === chain.length - 1,
    });
  });

  // Second pass: which rung still owns each key once the whole ladder applied.
  for (const layer of layers) {
    layer.winningKeys = Object.entries(sources)
      .filter(([, source]) => source === layer.label)
      .map(([key]) => key);
  }

  return { values, sources, layers, sourceScope };
}

/**
 * What the selected scope would inherit if it stored nothing at all — the
 * baseline the form compares against to mark a key "overridden".
 */
export function resolveInherited(
  defaultParams: Dict,
  configs: RuleConfigVersionDto[],
  chain: ScopeSelection[],
): Resolution {
  return resolveParams(defaultParams, configs, chain.slice(0, -1));
}
