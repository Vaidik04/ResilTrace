"""Base contract for reversible device/application fault controllers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from resiltrace.core.context import ExecutionContext
from resiltrace.core.models import DeviceCapabilities


@dataclass(frozen=True)
class SupportCheck:
    """Explicit capability check returned before applying a fault."""

    supported: bool
    reason: str = ""


@dataclass
class FaultHandle:
    """Opaque handle representing an active injected fault and its baseline state."""

    module: str
    profile: str
    baseline: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


class FaultController(ABC):
    """Lifecycle interface implemented by every ResilTrace fault module."""

    module_name: str

    @abstractmethod
    def check_support(
        self, caps: DeviceCapabilities, profile: str, params: dict[str, Any]
    ) -> SupportCheck:
        """Check whether the connected target supports this fault profile."""

    @abstractmethod
    def prepare(
        self, ctx: ExecutionContext, profile: str, params: dict[str, Any]
    ) -> dict[str, Any]:
        """Capture baseline device state prior to mutation."""

    @abstractmethod
    def apply(
        self,
        ctx: ExecutionContext,
        profile: str,
        params: dict[str, Any],
        baseline: dict[str, Any],
    ) -> FaultHandle:
        """Inject the failure and return a handle used for cleanup."""

    @abstractmethod
    def restore(self, ctx: ExecutionContext, handle: FaultHandle) -> None:
        """Undo the injected failure using the captured baseline snapshot."""

    def verify_restored(self, ctx: ExecutionContext, handle: FaultHandle) -> bool:
        """Optional verification that the device returned to its pre-fault state."""
        return True
