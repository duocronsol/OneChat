"""Private execution boundary for already-committed mobile journal heads.

No whitelisted endpoints, jobs, scheduler, or production call sites.
The future isolated worker must invoke only after the intent transaction
commits, then commit the acknowledgement before scheduling the next head.
The lock is held across bounded media I/O to serialize parent mutations.
No provider call placement or permission request happens here.
"""
import re
import frappe
from onechat.calling import mobile_race_store as store,mobile_media as media
from onechat.calling.signaling import SignalError

PHONE_ID=re.compile(r"[0-9]{1,64}\Z")

def pilot_enabled():
    # No UI or production launcher enables the media pilot in this release.
    return frappe.conf.get("onechat_mobile_executor_pilot") is True

def available():
    from onechat.calling.client import request_voice
    try:return request_voice(frappe.local.site,"configuration-test","mobile-capabilities","capabilities").get("mobile_pilot") is True
    except SignalError:return False

def execute_head(parent,agent,epoch,revision,*,authorize=None,cleanup_only=False,publish_parent=False):
    """Internal trusted adapter only; do not expose caller-supplied booleans.

    authorize(doc,state,head) must independently validate current provider
    permission, device identity and context approval. It is not a cached
    readiness check. A successful media operation is not acknowledged until
    the signed status confirms exact effect ID, revision and isolation.
    """
    if not pilot_enabled() and cleanup_only is not True:return {"status":"disabled"}
    doc,state,rows=store.locked(parent,agent)
    if epoch!=state.epoch or type(revision) is not int or revision!=state.revision:
        return {"status":"stale","revision":state.revision}
    if not rows:return {"status":"idle","revision":state.revision}
    if cleanup_only is True and (state.phase!="closing" or rows[0]["op"]!="close"):return {"status":"disabled"}
    # Expiry may replace the head. Persist that new revision before any
    # external effect (the worker must commit and invoke again).
    new_state,head=store.next_intent(parent,agent,epoch,revision,authorized=False)
    if new_state.revision!=revision:return {"status":"superseded","revision":new_state.revision}
    original=rows[0]
    if not PHONE_ID.fullmatch(str(doc.phone_id or "")):return {"status":"invalid_binding"}
    authorized=False
    if original["op"]=="activate":
        if not callable(authorize) or authorize(doc,state,original) is not True:
            return {"status":"authorization_required","revision":revision}
        authorized=True
        new_state,head=store.next_intent(parent,agent,epoch,revision,authorized=True)
        if new_state.revision!=revision:return {"status":"superseded","revision":new_state.revision}
    if head!=original:return {"status":"stale","revision":revision}
    if original["op"]!="close" and not available():return {"status":"media_unavailable","revision":revision}
    if not media.execute_effect(frappe.local.site,doc.phone_id,parent,state,head,activation_authorized=authorized):
        return {"status":"unconfirmed","revision":revision}
    next_state,remaining=store.acknowledge(parent,agent,epoch,revision,head["id"],confirmed=True,authorized=authorized)
    if next_state.revision!=revision:return {"status":"superseded","revision":next_state.revision}
    if remaining==rows:return {"status":"unconfirmed","revision":revision}
    if publish_parent is True:
        from onechat.calling import mobile_parent
        if next_state.phase=="active":mobile_parent.publish(doc,next_state)
        elif next_state.phase=="closed":mobile_parent.finish(doc)
    return {"status":"confirmed","revision":next_state.revision,"pending":len(remaining),"phase":next_state.phase}
