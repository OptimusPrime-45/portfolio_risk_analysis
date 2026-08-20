from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Tuple

from app.engine.contracts import InsightType
from app.engine.scoring.prioritiser import ScoredFinding, SeverityBandDef


class HealthScoreCalculator:
    @staticmethod
    def calculate(
        scored_findings: List[ScoredFinding], 
        bands: List[SeverityBandDef]
    ) -> Tuple[Decimal, List[Dict[str, Any]]]:
        """
        Calculates the 0-100 portfolio health score.
        Deductions are applied ONLY for RISK insights (opportunities do not penalize health).
        Deductions are applied at most once per rule category using the highest severity finding 
        in that category to prevent multiple findings from sinking a healthy portfolio.
        
        Returns:
            Tuple containing:
            1. The final clamped health score (0-100)
            2. A breakdown list of deductions for explainability rendering.
        """
        # Map band names to their deduction values for quick lookup
        deduction_map = {band.name.lower(): band.health_deduction for band in bands}
        
        # Track the maximum deduction per rule code for RISK findings
        max_deductions_per_rule: Dict[str, Decimal] = {}
        
        for sf in scored_findings:
            # Opportunities do not deduct from health score
            if sf.finding.insight_type != InsightType.RISK:
                continue

            rule_code = sf.finding.rule_code
            severity_key = sf.severity.lower()
            
            # Default to 0 if band is missing somehow
            deduction = deduction_map.get(severity_key, Decimal("0")) 
            
            if rule_code not in max_deductions_per_rule:
                max_deductions_per_rule[rule_code] = deduction
            else:
                # Keep the largest deduction for this specific rule
                if deduction > max_deductions_per_rule[rule_code]:
                    max_deductions_per_rule[rule_code] = deduction

        # Calculate final health score
        total_deduction = sum(max_deductions_per_rule.values())
        raw_health_score = Decimal("100") - total_deduction
        
        # Clamp between 0 and 100
        final_health_score = min(max(raw_health_score, Decimal("0")), Decimal("100"))
        
        # Build the deduction breakdown for UI explainability
        deduction_breakdown = [
            {"rule_code": code, "deduction": float(val)}
            for code, val in max_deductions_per_rule.items()
            if val > 0
        ]
        
        return final_health_score.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), deduction_breakdown