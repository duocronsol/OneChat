"""Bounded, immutable endpoint arbitration; no network, no call activation.

The future adapter must enforce revision fencing at the media service itself.
A selection is NOT an active endpoint. Every journal acknowledgement requires
an independently confirmed effect and exact revision, epoch and effect ID.
"""
from dataclasses import dataclass, replace
import re

KEY=re.compile(r"[a-f0-9]{32}\Z")
ENDPOINTS=("system","whatsapp")
PHASES=("offering","selected","active","closing","closed")
MAX_SECONDS=45

def key(value):
    return isinstance(value,str) and bool(KEY.fullmatch(value))

@dataclass(frozen=True)
class RaceState:
    epoch:str
    system:str
    whatsapp:str
    expires:int
    revision:int=0
    phase:str="offering"
    selected:str=""
    active:str=""
    declined:tuple=()

    def __post_init__(self):
        if not all(key(k) for k in (self.epoch,self.system,self.whatsapp)) or len({self.epoch,self.system,self.whatsapp})!=3:
            raise ValueError("Invalid candidate identity")
        if type(self.expires) is not int or self.expires<=0 or type(self.revision) is not int or not 0<=self.revision<2147483647:
            raise ValueError("Invalid deadline or revision")
        if self.phase not in PHASES or self.selected not in ("",*ENDPOINTS) or self.active not in ("",*ENDPOINTS):
            raise ValueError("Invalid race phase")
        if not isinstance(self.declined,tuple) or any(e not in ENDPOINTS for e in self.declined) or len(set(self.declined))!=len(self.declined):
            raise ValueError("Invalid declined endpoints")
        if self.phase in ("selected","active") and (not self.selected or self.selected in self.declined):
            raise ValueError("Invalid selection")
        if self.phase=="active":
            if self.active!=self.selected:raise ValueError("Invalid active endpoint")
        elif self.active:raise ValueError("Unexpected active endpoint")
        if self.phase in ("offering","closing","closed") and self.selected:
            raise ValueError("Unexpected selected endpoint")

    @classmethod
    def begin(cls,epoch,system,whatsapp,now,deadline):
        if type(now) is not int or type(deadline) is not int or not 0<deadline-now<=MAX_SECONDS:
            raise ValueError("Invalid race duration")
        return cls(epoch,system,whatsapp,deadline)

    def identity(self,endpoint,candidate):
        return endpoint in ENDPOINTS and getattr(self,endpoint)==candidate

    def select(self,endpoint,candidate,now,*,authenticated,media_ready,authorized):
        if type(now) is not int or self.phase!="offering" or now>=self.expires or endpoint in self.declined:
            return self,()
        if not self.identity(endpoint,candidate) or not all(v is True for v in (authenticated,media_ready,authorized)):
            return self,()
        loser=next(e for e in ENDPOINTS if e!=endpoint)
        # Even a previously declined candidate needs confirmed teardown.
        return replace(self,revision=self.revision+1,phase="selected",selected=endpoint),(("isolate",loser),("activate",endpoint))

    def decline(self,endpoint,candidate,now,*,authenticated):
        if type(now) is not int or now>=self.expires or self.phase!="offering" or not self.identity(endpoint,candidate) or authenticated is not True or endpoint in self.declined:
            return self,()
        state=replace(self,revision=self.revision+1,declined=(*self.declined,endpoint))
        if len(state.declined)==2:
            return replace(state,phase="closing"),tuple(("close",e) for e in ENDPOINTS)
        return state,()

    def close(self):
        if self.phase in ("closing","closed"):return self,()
        # Supersede an uncertain pending activation; a stale acknowledgement
        # cannot reactivate. Actual executor must fence old effects.
        return replace(self,revision=self.revision+1,phase="closing",selected="",active=""),tuple(("close",e) for e in ENDPOINTS)

    def expire(self,now):
        if type(now) is not int or now<self.expires or self.phase not in ("offering","selected"):return self,()
        return self.close()

    def confirmed(self,op,endpoint,now,*,authorized):
        if op=="activate" and self.phase=="selected" and endpoint==self.selected and authorized is True and type(now) is int and now<self.expires:
            return replace(self,phase="active",active=endpoint)
        if op=="finish_close" and self.phase=="closing":
            return replace(self,phase="closed")
        return self
