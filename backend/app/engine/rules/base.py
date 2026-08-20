from abc import ABC, abstractmethod
from typing import List

from app.engine.contracts import (
    DimensionType,
    InsightType,
    InvestorContext,
    PortfolioContext,
    ResolvedConfig,
    RuleFinding,
)


class BaseRule(ABC):
    """
    Abstract base class for all portfolio analysis rules.
    Every rule evaluates deterministic logic and returns standardized findings.
    """
    
    # Must be defined by subclass
    code: str
    name: str
    insight_type: InsightType
    dimension: DimensionType
    required_params: List[str]

    def validate_config(self, config: ResolvedConfig) -> None:
        """
        Guardrail: Ensures all required parameters are present in the resolved config.
        Fails fast if the database config is missing expected keys.
        """
        for param in self.required_params:
            if param not in config.params:
                raise ValueError(
                    f"Rule Execution Error: {self.code} requires parameter '{param}', "
                    f"but it is missing from the resolved config."
                )
            if config.params[param] is None:
                raise ValueError(
                    f"Rule Execution Error: {self.code} parameter '{param}' cannot be null."
                )

    @abstractmethod
    def evaluate(
        self,
        context: PortfolioContext,
        investor: InvestorContext,
        config: ResolvedConfig,
    ) -> List[RuleFinding]:
        """
        Core logic execution.
        
        Args:
            context: The normalised portfolio data and metrics.
            investor: The client's profile data (risk, segment, etc.).
            config: The resolved parameter thresholds for this rule.
            
        Returns:
            A list of RuleFinding objects (empty list if no breaches/opportunities found).
        """
        pass