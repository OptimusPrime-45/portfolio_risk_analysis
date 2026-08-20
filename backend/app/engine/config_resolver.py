import hashlib
import json
from decimal import Decimal
from typing import Any, Dict, List

from app.models.config import RuleDefinition, RuleConfig
from app.engine.contracts import InvestorContext, ResolvedConfig


class ConfigResolver:
    # Precedence levels: Higher number = higher priority
    PRECEDENCE = {
        "global": 0,
        "risk_category": 1,
        "segment": 2,
        "advisor": 3,
        "investor": 4,
    }

    @classmethod
    def resolve(
        cls, 
        rule_def: RuleDefinition, 
        investor_ctx: InvestorContext, 
        advisor_id: str
    ) -> ResolvedConfig:
        """
        Resolves the effective configuration for a single rule by stacking overrides
        from lowest precedence (global) to highest (investor).
        """
        
        # 1. Start with the rule's baseline defaults
        merged_params = dict(rule_def.default_params_json or {})
        effective_priority = rule_def.default_priority_weight
        effective_min_opp_amount = None  # Typically defaults from ScoringSetting later if None here
        source_scope = "default"
        effective_config_id = None

        # 2. Filter and sort the loaded configs by our precedence map
        # Note: The ConfigRepository already filtered for only configs applicable to this investor/advisor.
        valid_configs: List[RuleConfig] = []
        for config in (rule_def.configs or []):
            if not getattr(config, "is_enabled", True):
                continue
            # Double-check scope applicability just in case
            if config.scope_type == "global":
                valid_configs.append(config)
            elif config.scope_type == "risk_category" and config.scope_ref_key == investor_ctx.risk_category:
                valid_configs.append(config)
            elif config.scope_type == "segment" and config.scope_ref_key == investor_ctx.segment:
                valid_configs.append(config)
            elif config.scope_type == "advisor" and str(config.scope_ref_id) == str(advisor_id):
                valid_configs.append(config)
            elif config.scope_type == "investor" and str(config.scope_ref_id) == str(investor_ctx.investor_id):
                valid_configs.append(config)

        # Sort configs by precedence (0 to 4)
        valid_configs.sort(key=lambda c: cls.PRECEDENCE.get(c.scope_type, -1))

        # 3. Stack the overrides
        for config in valid_configs:
            effective_config_id = str(config.id)
            # Merge params key-by-key (partial overrides are allowed)
            if config.params_json:
                merged_params.update(config.params_json)
            
            # Override root-level settings if explicitly provided in this scope
            if config.priority_weight is not None:
                effective_priority = config.priority_weight
                
            if config.min_opportunity_amount is not None:
                effective_min_opp_amount = Decimal(str(config.min_opportunity_amount))
                
            # Track the highest-precedence scope applied for explainability
            scope_val = config.scope_ref_key or str(config.scope_ref_id) or "global"
            source_scope = f"{config.scope_type}:{scope_val}"

        # Convert numeric params to Decimal for safe financial math, preserving booleans, strings, lists
        for k, v in merged_params.items():
            if isinstance(v, bool):
                continue
            elif isinstance(v, (int, float)):
                merged_params[k] = Decimal(str(v))
            elif isinstance(v, str):
                try:
                    # Attempt to parse numeric strings as Decimal
                    merged_params[k] = Decimal(v)
                except Exception:
                    pass

        # 4. Generate deterministic Fingerprint (SHA-256)
        # We need a stable string representation of the config to hash
        hash_payload = {
            "rule_code": rule_def.code,
            "params": {k: str(v) for k, v in merged_params.items()}, # Stringify decimals for JSON
            "priority": effective_priority,
            "min_opp_amount": str(effective_min_opp_amount) if effective_min_opp_amount else None
        }
        
        payload_str = json.dumps(hash_payload, sort_keys=True)
        fingerprint = hashlib.sha256(payload_str.encode("utf-8")).hexdigest()

        # 5. Return the clean, pure dataclass contract
        return ResolvedConfig(
            rule_code=rule_def.code,
            params=merged_params,
            priority_weight=effective_priority,
            min_opportunity_amount=effective_min_opp_amount,
            config_fingerprint=fingerprint,
            source_scope=source_scope,
            rule_config_id=effective_config_id
        )