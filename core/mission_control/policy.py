from __future__ import annotations
from dataclasses import dataclass
from enum import IntEnum, StrEnum
from typing import Mapping
class RiskTier(IntEnum):
    READ_ONLY=0
    REVERSIBLE=1
    SENSITIVE=2
    CRITICAL=3
class PermissionMode(StrEnum):
    ASSIST="assist"
    SAFE="safe"
@dataclass(frozen=True)
class ToolSpec:
    name: str
    tier: RiskTier
    description: str
    external_transmission: bool=False
    reversible: bool=False
    spend_capable: bool=False
    enabled: bool=True
@dataclass(frozen=True)
class ActionContext:
    tool_name: str
    arguments: Mapping[str,object]
    external_data_consent: bool=False
    typed_confirmation: str=""
@dataclass(frozen=True)
class Decision:
    allowed: bool
    requires_approval: bool
    requires_typed_confirmation: bool
    reason: str
    tier: RiskTier|None=None
class ToolRegistry:
    def __init__(self,specs: tuple[ToolSpec,...]=()) -> None:
        self._specs={}
        for spec in specs: self.register(spec)
    def register(self,spec: ToolSpec) -> None:
        if not spec.name or spec.name.strip()!=spec.name or spec.name in self._specs: raise ValueError("Tool names must be unique canonical identifiers")
        if spec.spend_capable: raise ValueError("Spend-capable tools are prohibited by the zero-spend policy")
        self._specs[spec.name]=spec
    def get(self,name: str) -> ToolSpec|None: return self._specs.get(name)
    def names(self) -> tuple[str,...]: return tuple(sorted(self._specs))
class PolicyEngine:
    def __init__(self,registry: ToolRegistry,max_spend: int=0) -> None:
        if max_spend!=0: raise ValueError("ULTRON has a hard zero-spend budget")
        self.registry=registry
    def evaluate(self,action: ActionContext,mode: PermissionMode=PermissionMode.SAFE) -> Decision:
        spec=self.registry.get(action.tool_name)
        if spec is None: return Decision(False,False,False,"Unknown tool: denied by default")
        if not spec.enabled: return Decision(False,False,False,"Tool is disabled")
        if spec.spend_capable: return Decision(False,False,False,"Spend-capable actions are prohibited")
        if spec.external_transmission and not action.external_data_consent:
            return Decision(False,False,False,"Explicit consent required for external data transmission",spec.tier)
        if spec.tier==RiskTier.READ_ONLY: return Decision(True,False,False,"Read-only action allowed",spec.tier)
        if spec.tier==RiskTier.REVERSIBLE:
            if mode==PermissionMode.ASSIST: return Decision(True,False,False,"Reversible action allowed in Assist mode",spec.tier)
            return Decision(False,True,False,"Safe mode requires approval",spec.tier)
        if spec.tier==RiskTier.SENSITIVE: return Decision(False,True,False,"Sensitive action always requires approval",spec.tier)
        return Decision(False,True,True,"Critical action requires typed confirmation",spec.tier)
