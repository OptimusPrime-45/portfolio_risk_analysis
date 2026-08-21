from decimal import Decimal
from typing import Dict, List, Any

from app.engine.contracts import (
    DimensionType,
    InsightType,
    PortfolioContext,
    ResolvedConfig,
    RuleFinding,
    ThresholdOperator,
    ContributingHolding
)
from app.engine.rules.base import BaseRule
from app.engine.rules.registry import register_rule

@register_rule
class FundOverlapRule(BaseRule):
    code = "FUND_OVERLAP"
    
    def evaluate(self, context: PortfolioContext, investor, config: ResolvedConfig) -> List[RuleFinding]:
        findings = []
        max_overlap_pct = Decimal(str(config.params.get("max_overlap_pct", "30.0")))
        
        # We only care about funds that have look-through data
        fund_ids = list(context.fund_holdings.keys())
        n = len(fund_ids)
        
        # Build mapping of fund_id -> HoldingContext
        holdings_by_instrument = {h.instrument_id: h for h in context.holdings}
        
        for i in range(n):
            for j in range(i + 1, n):
                fund_a_id = fund_ids[i]
                fund_b_id = fund_ids[j]
                
                set_a = set(context.fund_holdings[fund_a_id])
                set_b = set(context.fund_holdings[fund_b_id])
                
                if not set_a or not set_b:
                    continue
                
                intersection = set_a.intersection(set_b)
                overlap_pct = Decimal(len(intersection)) / Decimal(min(len(set_a), len(set_b))) * 100
                
                if overlap_pct > max_overlap_pct:
                    fund_a = holdings_by_instrument.get(fund_a_id)
                    fund_b = holdings_by_instrument.get(fund_b_id)
                    
                    if not fund_a or not fund_b:
                        continue
                        
                    affected_amount = fund_a.current_value + fund_b.current_value
                    breach = overlap_pct - max_overlap_pct
                    
                    pair_name = f"{fund_a.instrument_name} & {fund_b.instrument_name}"
                    
                    findings.append(RuleFinding(
                        rule_code=self.code,
                        insight_type=InsightType.RISK,
                        dimension=DimensionType.FUND_PAIR,
                        dimension_value=pair_name,
                        observed_value=overlap_pct,
                        observed_unit="pct",
                        threshold_value=max_overlap_pct,
                        threshold_operator=ThresholdOperator.GREATER_THAN,
                        breach_magnitude=breach,
                        affected_amount=affected_amount,
                        contributing_holdings=[
                            ContributingHolding(
                                holding_id=fund_a.holding_id,
                                name=fund_a.instrument_name,
                                value=fund_a.current_value,
                                weight_pct=fund_a.weight_pct
                            ),
                            ContributingHolding(
                                holding_id=fund_b.holding_id,
                                name=fund_b.instrument_name,
                                value=fund_b.current_value,
                                weight_pct=fund_b.weight_pct
                            )
                        ],
                        evidence={
                            "why": f"{pair_name} share {len(intersection)} underlying holdings, creating a {overlap_pct:.1f}% overlap.",
                            "observed": {"amount": float(affected_amount)}
                        }
                    ))
                    
        return findings
