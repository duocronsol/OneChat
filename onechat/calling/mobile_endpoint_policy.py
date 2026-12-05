"""Pure planning contract for agent mobile endpoints.

Not wired into live signaling. No provider I/O, numbers, permissions or
media grants are created here. A trusted coordinator must supply current
verified endpoint/account eligibility and atomically claim the winning leg.
"""
from dataclasses import dataclass

MODES = frozenset(("system_only", "whatsapp_only", "parallel", "system_first"))
PROFILE_MODES = MODES | {"inherit"}
CONTEXTS = frozenset(("customer", "internal", "conference"))


@dataclass(frozen=True)
class Policy:
    enabled: bool = False
    default: str = "system_only"
    allow_override: bool = False
    allow_manual: bool = False
    fallback_seconds: int = 15
    allow_system_fallback: bool = True

    def __post_init__(self):
        if self.default not in MODES:
            raise ValueError("Unknown global endpoint mode")
        if type(self.fallback_seconds) is not int or not 5 <= self.fallback_seconds <= 30:
            raise ValueError("Fallback must be 5–30 seconds")
        for flag in (self.enabled, self.allow_override, self.allow_manual, self.allow_system_fallback):
            if type(flag) is not bool:
                raise ValueError("Expected boolean policy flag")


@dataclass(frozen=True)
class Eligibility:
    # These assertions come from trusted runtime checks, not agent input.
    verified: bool = False
    consent: bool = False
    provider_permission: bool = False
    account_eligible: bool = False
    bridge_ready: bool = False
    context_approved: bool = False
    emergency_stop: bool = False

    def available(self):
        return (not self.emergency_stop and all(v is True for v in (
            self.verified, self.consent, self.provider_permission,
            self.account_eligible, self.bridge_ready, self.context_approved)))


@dataclass(frozen=True)
class RingPlan:
    initial: tuple
    delayed: tuple = ()
    delay: int = 0
    reason: str = "ready"


def resolve(policy, profile="inherit"):
    if profile not in PROFILE_MODES:
        raise ValueError("Unknown agent endpoint mode")
    if not policy.enabled:
        return "system_only"
    return profile if policy.allow_override and profile != "inherit" else policy.default


def incoming_plan(policy, profile, eligibility, *, context, eligible_agent=True):
    if context not in CONTEXTS:
        raise ValueError("Unknown call context")
    mode = resolve(policy, profile)
    if not eligible_agent or eligibility.emergency_stop:
        return RingPlan((), reason="agent_unavailable" if not eligible_agent else "paused")
    if mode == "system_only":
        return RingPlan(("system",))
    if not eligibility.available():
        # No silent mobile dial or permission bypass. Strict mobile-only may
        # decline the route rather than secretly changing the agent preference.
        if mode == "whatsapp_only" and not policy.allow_system_fallback:
            return RingPlan((), reason="mobile_unavailable")
        return RingPlan(("system",), reason="mobile_unavailable")
    if mode == "whatsapp_only":
        return RingPlan(("whatsapp",))
    if mode == "parallel":
        return RingPlan(("system", "whatsapp"))
    return RingPlan(("system",), ("whatsapp",), policy.fallback_seconds)


def manual_handoff_allowed(policy, eligibility, *, context, active, owns_leg):
    if context not in CONTEXTS:
        raise ValueError("Unknown call context")
    return (policy.enabled and policy.allow_manual and active is True
            and owns_leg is True and eligibility.available())
