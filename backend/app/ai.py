"""AI runtime boundary used by the foundation and future capability tickets."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Mapping, Protocol

from .config import Settings

Capability = Literal["ocr", "embedding", "llm"]
CAPABILITIES: tuple[Capability, ...] = ("ocr", "embedding", "llm")
OfflineResponses = Mapping[Capability, Mapping[str, object]]


@dataclass(frozen=True)
class AIResult:
    """Stable result shape shared by real and deterministic adapters."""

    capability: Capability
    payload: Mapping[str, object]
    deterministic: bool


class AIAdapter(Protocol):
    """Common seam for real and deterministic test adapters."""

    capability: Capability

    def invoke(self, request: Mapping[str, object]) -> AIResult:
        """Execute one capability request through the selected runtime."""


@dataclass(frozen=True)
class DeterministicOfflineAdapter:
    capability: Capability
    response_payload: Mapping[str, object] | None = None
    mode: Literal["offline_test"] = "offline_test"

    def invoke(self, request: Mapping[str, object]) -> AIResult:
        del request
        payload = self.response_payload or {
            "text": f"deterministic offline {self.capability} result"
        }
        return AIResult(
            capability=self.capability,
            payload=payload,
            deterministic=True,
        )


@dataclass(frozen=True)
class RealServiceAdapter:
    capability: Capability
    mode: Literal["real"] = "real"

    def invoke(self, request: Mapping[str, object]) -> AIResult:
        del request
        raise RuntimeError(
            f"real {self.capability} adapter requires a configured service; "
            "provider calls are implemented by the AI service ticket"
        )


def build_adapters(
    settings: Settings,
    *,
    offline_responses: OfflineResponses | None = None,
) -> dict[Capability, AIAdapter]:
    offline_responses = offline_responses or {}
    if settings.ai_runtime_mode == "offline_test":
        return {
            capability: DeterministicOfflineAdapter(
                capability,
                response_payload=offline_responses.get(capability),
            )
            for capability in CAPABILITIES
        }
    return {capability: RealServiceAdapter(capability) for capability in CAPABILITIES}


def describe_ai_runtime(settings: Settings) -> dict[str, object]:
    is_offline = settings.ai_runtime_mode == "offline_test"
    return {
        "mode": settings.ai_runtime_mode,
        "deterministic": is_offline,
        "formal_demo_eligible": not is_offline,
        "offline_test_only": is_offline,
        "capabilities": list(CAPABILITIES),
    }
