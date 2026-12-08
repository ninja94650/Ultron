"""Central, fail-closed permission policy for every ULTRON capability."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import Enum, IntEnum


class RiskTier(IntEnum):
    READ_ONLY = 0
    REVERSIBLE = 1
    SENSITIVE = 2
    CRITICAL = 3


class OperationMode(str, Enum):
    ASSIST = "assist"
    SAFE = "safe"


class ApprovalKind(str, Enum):
    NONE = "none"
    APPROVAL = "approval"
    TYPED_CONFIRMATION = "typed_confirmation"
    BLOCKED = "blocked"


CONSENT_CAPABILITIES = frozenset({"microphone", "camera", "screen", "audio", "external_transmission"})


@dataclass(frozen=True)
class ToolPolicy:
    tool_id: str
    description: str
    risk_tier: RiskTier
    reversible: bool = False
    external_transmission: bool = False
    requires_explicit_consent: bool = False
    required_capabilities: tuple[str, ...] = ()
    estimated_cost_usd: Decimal = Decimal("0")
    confirmation_phrase: str = "CONFIRM"

    def __post_init__(self) -> None:
        if (self.external_transmission or self.requires_explicit_consent) and not self.required_capabilities:
            raise ValueError("External-data tools must declare the exact consent capabilities they require.")
        if any(item not in CONSENT_CAPABILITIES for item in self.required_capabilities):
            raise ValueError("Tool policy contains an unknown consent capability.")


@dataclass(frozen=True)
class PolicyDecision:
    kind: ApprovalKind
    reason: str
    confirmation_phrase: str | None = None

    @property
    def allowed_without_prompt(self) -> bool:
        return self.kind is ApprovalKind.NONE


class GuardianPolicy:
    """Evaluates actions independently of the renderer or model-generated intent."""

    SENSITIVE_CONSENT_CAPABILITIES = CONSENT_CAPABILITIES

    def evaluate(
        self,
        policy: ToolPolicy,
        mode: OperationMode,
        *,
        consent_granted: bool = False,
        capability: str | None = None,
        max_spend_usd: Decimal = Decimal("0"),
    ) -> PolicyDecision:
        try:
            cost = Decimal(str(policy.estimated_cost_usd))
            budget = Decimal(str(max_spend_usd))
        except (InvalidOperation, ValueError):
            return PolicyDecision(ApprovalKind.BLOCKED, "Invalid cost or budget value.")

        # The product-level zero-spend rule is a hard block, not an approval prompt.
        if cost < 0 or budget < 0 or cost > budget or cost > 0:
            return PolicyDecision(ApprovalKind.BLOCKED, "ULTRON's zero-spend policy blocks paid actions.")

        if policy.required_capabilities and capability not in policy.required_capabilities:
            return PolicyDecision(ApprovalKind.BLOCKED, "The requested capability is not declared by this tool.")
        if policy.external_transmission or policy.requires_explicit_consent or policy.required_capabilities:
            if not consent_granted:
                return PolicyDecision(
                    ApprovalKind.BLOCKED,
                    "Explicit, action-specific consent is required before using this capability or transmitting private data.",
                )

        if capability in self.SENSITIVE_CONSENT_CAPABILITIES and not consent_granted:
            return PolicyDecision(
                ApprovalKind.BLOCKED,
                f"Explicit consent is required before using {capability}.",
            )

        tier = policy.risk_tier
        if tier is RiskTier.READ_ONLY:
            return PolicyDecision(ApprovalKind.NONE, "Tier 0 read-only action.")

        if tier is RiskTier.REVERSIBLE:
            if mode is OperationMode.ASSIST and policy.reversible:
                return PolicyDecision(ApprovalKind.NONE, "Reversible Tier 1 action allowed in Assist mode.")
            return PolicyDecision(ApprovalKind.APPROVAL, "Tier 1 action requires approval in Safe mode.")

        if tier is RiskTier.SENSITIVE:
            return PolicyDecision(ApprovalKind.APPROVAL, "Tier 2 actions always require explicit approval.")

        return PolicyDecision(
            ApprovalKind.TYPED_CONFIRMATION,
            "Tier 3 actions require a fresh typed confirmation for this exact action.",
            confirmation_phrase=policy.confirmation_phrase,
        )

    @staticmethod
    def validate_confirmation(decision: PolicyDecision, supplied: str | None) -> bool:
        if decision.kind is not ApprovalKind.TYPED_CONFIRMATION:
            return True
        return bool(supplied) and supplied.strip() == decision.confirmation_phrase
