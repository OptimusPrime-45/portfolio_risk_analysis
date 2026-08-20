from decimal import Decimal, ROUND_HALF_UP
from typing import Dict

from app.engine.contracts import PortfolioContext


class MetricsAggregator:
    @staticmethod
    def calculate_aggregates(context: PortfolioContext) -> PortfolioContext:
        """
        Computes aggregate weights by dimensions like asset class and sector.
        Mutates the PortfolioContext in-place by populating its aggregation dictionaries.
        """
        
        # 1. Edge Case: Zero or near-zero portfolio value
        # Skip percentage calculations to avoid DivisionByZero errors.
        if context.total_current_value <= Decimal("0"):
            context.weights_by_asset_class = {}
            context.weights_by_sector = {}
            return context

        val_by_asset_class: Dict[str, Decimal] = {}
        val_by_sector: Dict[str, Decimal] = {}

        # 2. Accumulate raw absolute values across dimensions
        for holding in context.holdings:
            
            # Aggregate by Asset Class
            ac = holding.asset_class
            if ac:
                val_by_asset_class[ac] = val_by_asset_class.get(ac, Decimal("0")) + holding.current_value

            # Aggregate by Sector (only applies to equities or funds with mapped sectors)
            sec = holding.sector
            if sec:
                val_by_sector[sec] = val_by_sector.get(sec, Decimal("0")) + holding.current_value

        # 3. Convert accumulated values to weight percentages (e.g., 42.5000%)
        # Using 4 decimal places of precision as defined in the Numeric(9,4) schema
        quantize_format = Decimal("0.0001")
        multiplier = Decimal("100")
        
        weights_by_asset_class: Dict[str, Decimal] = {}
        for ac, val in val_by_asset_class.items():
            weight = (val / context.total_current_value) * multiplier
            weights_by_asset_class[ac] = weight.quantize(quantize_format, rounding=ROUND_HALF_UP)

        weights_by_sector: Dict[str, Decimal] = {}
        for sec, val in val_by_sector.items():
            weight = (val / context.total_current_value) * multiplier
            weights_by_sector[sec] = weight.quantize(quantize_format, rounding=ROUND_HALF_UP)

        # 4. Attach the calculated metrics back to the context
        context.weights_by_asset_class = weights_by_asset_class
        context.weights_by_sector = weights_by_sector

        return context