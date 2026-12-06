"""Bounded same-device two-leg switching policy; no DB, network or media I/O.

A coordinator must serialize transitions under the agent/device claim lock,
persist the returned state before dispatching idempotent effects and verify
server-side media/hold acknowledgments. This is not an admission override.
"""
from dataclasses import dataclass,replace
from enum import Enum
import re

TOKEN=re.compile(r"[A-Za-z0-9_-]{1,140}\Z")
TRANSPORTS=("Internal","WhatsApp")
MAX_WINDOW=45

class SwitchError(ValueError): pass

class Phase(str,Enum):
    IDLE="idle"
    HOLDING="holding"
    CONNECTING="connecting"
    READY="ready"
    SWAPPING="swapping"
    RESTORING="restoring"

@dataclass(frozen=True)
class Leg:
    key:str
    transport:str
    def __post_init__(self):
        if not isinstance(self.key,str) or not TOKEN.fullmatch(self.key) or self.transport not in TRANSPORTS:
            raise SwitchError("Invalid call leg")

@dataclass(frozen=True)
class Workspace:
    """One authenticated device owns at most two legs; only foreground is audible."""
    foreground:Leg
    background:Leg|None=None
    phase:Phase=Phase.IDLE
    revision:int=0
    operation:str=""
    until:int=0
    restore_pair:bool=False

    def __post_init__(self):
        if not isinstance(self.foreground,Leg) or not isinstance(self.phase,Phase):
            raise SwitchError("Invalid workspace")
        if self.background is not None and (not isinstance(self.background,Leg) or self.background.key==self.foreground.key):
            raise SwitchError("Duplicate or invalid leg")
        if type(self.revision) is not int or self.revision<0:
            raise SwitchError("Invalid revision")
        if type(self.restore_pair) is not bool or (self.restore_pair and self.phase!=Phase.RESTORING):raise SwitchError("Invalid restore state")
        if self.phase==Phase.IDLE:
            if self.background or self.operation or self.until:raise SwitchError("Invalid idle workspace")
        elif self.phase==Phase.READY:
            if not self.background or self.operation or self.until:raise SwitchError("Invalid ready workspace")
        elif not self.background or not isinstance(self.operation,str) or not TOKEN.fullmatch(self.operation) or type(self.until) is not int or self.until<=0:
            raise SwitchError("Invalid transition workspace")

    @property
    def audible(self):
        # Unknown/partially acknowledged switch means neither leg is audible.
        return self.foreground if self.phase in (Phase.IDLE,Phase.READY) else None

    def matches(self,operation,revision,now):
        return (type(revision) is int and revision==self.revision
            and isinstance(operation,str) and self.operation==operation
            and type(now) is int and now<self.until)

    def step(self,**updates):
        return replace(self,revision=self.revision+1,**updates)

    def begin(self,candidate,operation,revision,now,deadline,*,authorized,owns_device):
        if self.phase!=Phase.IDLE or type(revision) is not int or revision!=self.revision:
            return self,()
        if not (authorized is True and owns_device is True):return self,()
        if not isinstance(candidate,Leg) or candidate.key==self.foreground.key:
            raise SwitchError("Invalid candidate")
        if not isinstance(operation,str) or not TOKEN.fullmatch(operation) or type(now) is not int or type(deadline) is not int:
            raise SwitchError("Invalid operation")
        until=min(now+MAX_WINDOW,deadline)
        if until<=now:return self,()
        return self.step(background=candidate,phase=Phase.HOLDING,operation=operation,until=until), (("pause",self.foreground),)

    def held(self,operation,revision,now,*,confirmed,owned):
        if self.phase!=Phase.HOLDING or not self.matches(operation,revision,now) or confirmed is not True or owned is not True:
            return self,()
        return self.step(phase=Phase.CONNECTING),(("connect_muted",self.background),)

    def connected(self,operation,revision,now,*,media_ready,authorized,original_held):
        if self.phase!=Phase.CONNECTING or not self.matches(operation,revision,now) or not all(x is True for x in (media_ready,authorized,original_held)):
            return self,()
        return self.step(foreground=self.background,background=self.foreground,phase=Phase.READY,operation="",until=0),(("activate",self.background),)

    def abort(self,operation,revision,now,*,owned):
        if self.phase not in (Phase.HOLDING,Phase.CONNECTING) or owned is not True or not self.matches(operation,revision,now):
            return self,()
        return self._restore(now)

    def expire(self,now):
        if type(now) is not int:raise SwitchError("Invalid clock")
        if self.phase not in (Phase.HOLDING,Phase.CONNECTING,Phase.SWAPPING) or now<self.until:return self,()
        return self._restore(now)

    def _restore(self,now):
        # During a swap both established legs are preserved. During initial
        # connection cancel the candidate, keeping the original on hold.
        if self.phase==Phase.SWAPPING:
            return self.step(phase=Phase.RESTORING,until=now+MAX_WINDOW,restore_pair=True),(("hold",self.background),("restore",self.foreground))
        return self.step(phase=Phase.RESTORING,until=now+MAX_WINDOW),(("cancel_candidate",self.background),("restore",self.foreground))

    def restored(self,operation,revision,now,*,media_ready,other_safe,keep_background=False):
        if self.phase!=Phase.RESTORING or not self.matches(operation,revision,now) or media_ready is not True or other_safe is not True or keep_background is not self.restore_pair:
            return self,()
        # Adapter must establish cancellation or a confirmed held second leg;
        # keep_background is explicit and never inferred from a timeout.
        return self.step(phase=Phase.READY if keep_background is True else Phase.IDLE,
            background=self.background if keep_background is True else None,operation="",until=0,restore_pair=False),(("activate",self.foreground),)

    def swap(self,operation,revision,now,*,authorized,owns_device):
        if self.phase!=Phase.READY or type(revision) is not int or revision!=self.revision or authorized is not True or owns_device is not True:return self,()
        if not isinstance(operation,str) or not TOKEN.fullmatch(operation) or type(now) is not int:raise SwitchError("Invalid swap")
        return self.step(phase=Phase.SWAPPING,operation=operation,until=now+MAX_WINDOW),(("pause",self.foreground),)

    def swapped(self,operation,revision,now,*,previous_held,target_ready,authorized):
        if self.phase!=Phase.SWAPPING or not self.matches(operation,revision,now) or not all(x is True for x in (previous_held,target_ready,authorized)):
            return self,()
        return self.step(foreground=self.background,background=self.foreground,phase=Phase.READY,operation="",until=0),(("activate",self.background),)
