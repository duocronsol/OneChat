"""Bounded, persistent ringing schedule for a single direct customer offer.

The schedule is an admission policy, not proof of provider/media readiness.
All decisions are revalidated under the parent lock before side effects.
"""
from dataclasses import dataclass

MIN_MOBILE_WINDOW=5

@dataclass(frozen=True)
class Schedule:
    mode:str
    opened:int
    expires:int
    mobile_due:int
    system_fallback:bool=False

    def __post_init__(self):
        if self.mode not in ("parallel","system_first","whatsapp_only"):
            raise ValueError("Invalid endpoint mode")
        if any(type(x) is not int for x in (self.opened,self.expires,self.mobile_due)) or not 0<self.expires-self.opened<=45:
            raise ValueError("Invalid ring window")
        if not self.opened<=self.mobile_due<=self.expires or type(self.system_fallback) is not bool:
            raise ValueError("Invalid fallback schedule")
        if self.mode!="system_first" and self.mobile_due!=self.opened:
            raise ValueError("Invalid immediate ring schedule")
        if self.mode=="system_first" and not 5<=self.mobile_due-self.opened<=30:
            raise ValueError("Invalid delayed ring schedule")

    @classmethod
    def plan(cls,mode,now,expires,delay=15,system_fallback=False):
        if type(delay) is not int or not 5<=delay<=30:raise ValueError("Invalid fallback delay")
        due=now+delay if mode=="system_first" else now
        return cls(mode,now,expires,due,system_fallback)

    def open(self,state,now):
        return type(now) is int and state.phase=="offering" and self.opened<=now<min(self.expires,state.expires)

    def browser_allowed(self,state,now,*,mobile_failed=False):
        return self.open(state,now) and "system" not in state.declined and (self.mode!="whatsapp_only" or (self.system_fallback and mobile_failed is True))

    def mobile_allowed(self,state,now):
        return self.open(state,now) and "whatsapp" not in state.declined and (now>=self.mobile_due or "system" in state.declined) and min(self.expires,state.expires)-now>=MIN_MOBILE_WINDOW
