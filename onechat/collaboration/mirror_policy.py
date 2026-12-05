"""Pure, fail-closed contracts for future authorized WhatsApp mirror delivery.

No provider access, DB mutation, webhook routing or credential collection.
The coordinator must load verified bindings and current membership under
locks; client-provided booleans/IDs are not authorization evidence.
"""
from dataclasses import dataclass

KINDS = frozenset(("dm", "group", "channel"))
TRANSPORTS = frozenset(("native_group", "relay"))
PUBLIC_CONTENT = frozenset(("text", "media", "voice_note", "reply"))
PRIVATE_CONTENT = frozenset(("private_note", "audit", "typing", "call", "internal_action"))


@dataclass(frozen=True)
class Participant:
    identity: str
    kind: str
    verified: bool = False
    consent: bool = False
    active: bool = True
    joined: bool = False
    window_open: bool = False

    def __post_init__(self):
        if not isinstance(self.identity,str) or not self.identity or self.kind not in ("agent","external","unknown"):
            raise ValueError("Invalid participant")
        for flag in (self.verified,self.consent,self.active,self.joined,self.window_open):
            if type(flag) is not bool:
                raise ValueError("Expected boolean eligibility")

    @property
    def eligible(self):
        return self.active and self.kind != "unknown" and self.verified and self.consent


def classify(*, verified_agent=False, linked_customer=False):
    """Transport or display name is never identity evidence."""
    if verified_agent:
        return "agent"
    if linked_customer:
        return "customer"
    return "contact"


def requested_default(kind, participants, *, group_replica=False):
    if kind not in KINDS:
        raise ValueError("Unknown conversation kind")
    if kind == "channel":
        return False
    if kind == "group":
        return bool(group_replica or any(p.kind=="external" for p in participants))
    return False


@dataclass(frozen=True)
class Plan:
    state: str
    recipients: tuple = ()


def delivery_plan(*, kind, mode, participants, enabled, epoch, event_epoch,
                  content, account_ready, native_group_ready=False,
                  roster_matches=False, source=None):
    """Plan only; membership/consent/epoch must be rechecked at dispatch."""
    if kind not in KINDS or mode not in TRANSPORTS:
        raise ValueError("Unknown conversation or mirror mode")
    if type(epoch) is not int or type(event_epoch) is not int or epoch<0 or event_epoch<0:
        raise ValueError("Invalid sync revision")
    if not enabled or epoch!=event_epoch or kind=="channel":
        return Plan("off_or_stale")
    if content not in PUBLIC_CONTENT:
        return Plan("local_only")
    if not account_ready:
        return Plan("account_unavailable")
    members=tuple(participants)
    ids=tuple(p.identity for p in members)
    if len(ids)!=len(set(ids)) or (kind=="dm" and len(ids)!=2) or (kind=="group" and len(ids)<2):
        return Plan("invalid_roster")
    if source is not None and source not in ids:
        return Plan("invalid_source")
    if not all(p.eligible for p in members):
        # No partial group membership or unexpected audience expansion.
        return Plan("consent_or_identity_pending")
    if mode=="native_group":
        if kind!="group":
            return Plan("unsupported_mode")
        # The provider capability check owns the actual group limit including
        # the business account. Do not assume an exact count from this helper.
        if not native_group_ready or not roster_matches or not all(p.joined for p in members):
            return Plan("group_not_ready")
        # A provider group message is already visible on WhatsApp.
        # Ingest once; never post it back to the same group.
        return Plan("ingest_only" if source is not None else "native_group_ready")
    # Relay is a separate explicitly approved mode, never an implicit fallback.
    # A WhatsApp-origin sender already sees their own outgoing message.
    recipients=tuple(p for p in members if p.identity!=source)
    if any(not p.window_open for p in recipients):
        return Plan("window_closed")
    return Plan("relay_ready",tuple(p.identity for p in recipients))


@dataclass(frozen=True)
class ReplyRoute:
    account: str
    sender: str
    thread: str
    provider_reply_id: str
    epoch: int


def route_reply(*, account, sender, reply_id, routes, epoch, member_active, enabled):
    """Exact account+sender+quoted message match; never guess last active DM."""
    if not enabled or not member_active or not all(isinstance(v,str) and v for v in (account,sender,reply_id)):
        return None
    matches=[r for r in routes if (r.account,r.sender,r.provider_reply_id,r.epoch)==(account,sender,reply_id,epoch)]
    return matches[0].thread if len(matches)==1 and matches[0].thread else None
