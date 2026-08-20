from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional

from app.engine.contracts import ResolvedConfig, RuleFinding


@dataclass
class SeverityBandDef:
    """Pure representation of a severity band configuration."""
    name: str
    min_score: Decimal
    max_score: Decimal
    health_deduction: Decimal
    colour_token: str


@dataclass
class ScoringParams:
    """Pure representation of the global/advisor scoring weights."""
    weight_breach: Decimal
    weight_amount: Decimal
    weight_rule: Decimal
    amount_normalisation_cap: Decimal
    max_rule_priority_weight: Decimal = Decimal("10")


@dataclass
class ScoredFinding:
    """Wraps a RuleFinding with its calculated score and severity."""
    finding: RuleFinding
    priority_score: Decimal
    severity: str


class Prioritiser:
    @staticmethod
    def calculate_score(
        finding: RuleFinding,
        config: ResolvedConfig,
        params: ScoringParams,
    ) -> Decimal:
        """
        Calculates a priority score from 0 to 100 based on the breach, amount, and rule weights.
        """
        # 1. Breach Normalisation: clamp((observed - threshold) / threshold, 0, 1)
        if finding.threshold_value > Decimal("0"):
            raw_breach = abs(finding.observed_value - finding.threshold_value) / finding.threshold_value
            breach_norm = min(max(raw_breach, Decimal("0")), Decimal("1"))
        else:
            # Fallback if threshold is zero to avoid division by zero
            breach_norm = Decimal("1") if finding.observed_value > Decimal("0") else Decimal("0")

        # 2. Amount Normalisation: min(affected_amount / normalisation_cap, 1)
        amount_norm = min(
            (finding.affected_amount / params.amount_normalisation_cap), 
            Decimal("1")
        )

        # 3. Rule Normalisation: rule_weight / max_rule_weight
        rule_weight = Decimal(str(config.priority_weight))
        rule_norm = min(rule_weight / params.max_rule_priority_weight, Decimal("1"))

        # 4. Final Weighted Score
        priority_score = Decimal("100") * (
            (params.weight_breach * breach_norm) +
            (params.weight_amount * amount_norm) +
            (params.weight_rule * rule_norm)
        )

        return priority_score.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @staticmethod
    def map_severity(score: Decimal, bands: List[SeverityBandDef]) -> str:
        """
        Maps a 0-100 priority score to a named severity band.
        Standard Bands (Readme §8):
          - Critical: 80 - 100
          - High: 60 - 79
          - Medium: 35 - 59
          - Low: 0 - 34
        """
        if not bands:
            if score >= Decimal("80"):
                return "critical"
            elif score >= Decimal("60"):
                return "high"
            elif score >= Decimal("35"):
                return "medium"
            return "low"

        # Check exact range first
        for band in bands:
            if band.min_score <= score <= band.max_score:
                return band.name.lower()

        # If score falls in rounding gaps (e.g. 34.5), sort bands descending by min_score
        sorted_bands = sorted(bands, key=lambda b: b.min_score, reverse=True)
        for band in sorted_bands:
            if score >= band.min_score:
                return band.name.lower()

        return sorted_bands[-1].name.lower()

    @classmethod
    def score_findings(
        cls,
        findings: List[RuleFinding],
        configs: Dict[str, ResolvedConfig],
        params: ScoringParams,
        bands: List[SeverityBandDef]
    ) -> List[ScoredFinding]:
        """
        Iterates over raw findings, scores them, and filters out those below the min_opportunity_amount.
        """
        scored_results = []
        
        for finding in findings:
            config = configs.get(finding.rule_code)
            if not config:
                # Fallback to default config if missing
                config = ResolvedConfig(
                    rule_code=finding.rule_code,
                    params={},
                    priority_weight=5,
                    min_opportunity_amount=None,
                    config_fingerprint="",
                    source_scope="default"
                )
            
            # Guardrail: Suppress insights that don't meet the minimum materiality threshold
            if config.min_opportunity_amount is not None and finding.affected_amount < config.min_opportunity_amount:
                continue

            score = cls.calculate_score(finding, config, params)
            severity = cls.map_severity(score, bands)
            
            scored_results.append(
                ScoredFinding(
                    finding=finding,
                    priority_score=score,
                    severity=severity
                )
            )
            
        return scored_results