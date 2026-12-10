"""Two browser-owned internal legs on the disposable DB, signed media mocked."""
import secrets
from unittest.mock import patch
from contextlib import ExitStack
import frappe
from check_isolated_security_site import SITE,fixture_agents
from onechat.calling import internal_waiting as waiting,internal_anchor as anchor,internal_pair as pair,internal_signal as sig,internal_sessions as calls,extensions,reservations
from onechat.inbox import visibility
from onechat.collaboration import threads

AUDIO="v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=fingerprint:sha-256 AB:CD\r\na=candidate:1 1 UDP 1 192.0.2.1 5000 typ relay\r\n"

def deny(fn):
    try:fn()
    except (frappe.PermissionError,frappe.ValidationError):return
    raise AssertionError("Expected rejection")

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User")
    tables=("User","OneChat User",extensions.DOCTYPE,calls.DOCTYPE,*threads.TABLES)
    counts={dt:frappe.db.count(dt) for dt in tables}
    try:
        fixture_agents();fixture_agents()
        a,b,c,d=visibility.app_users()[:4]
        ext={u:extensions.assign(u) for u in (a,b,c,d)}
        ext={u:frappe.db.get_value(extensions.DOCTYPE,u,"extension") for u in ext}
        tokens={u:secrets.token_hex(32) for u in ext}
        held={}
        def media(doc,op,sdp=None):
            if op.endswith("_offer"):return {"sdp":"v=0"}
            if op=="status":return {"caller":"connected","agent":"connected","held":held.get(doc.name,False),"outbound":False}
            if op in ("hold","resume"):held[doc.name]=op=="hold"
            return {"ok":True}
        def dial(u,v,source=None,token=None):
            frappe.set_user(u)
            return sig.start(ext[v],secrets.token_hex(16),token or tokens[u],* (("internal",source) if source else ()))
        def connect(row,u,v,source=None):
            name=row["name"]
            frappe.set_user(u);sig.anchor_offer(name,tokens[u],AUDIO)
            frappe.set_user(v)
            assert sig.action(name,tokens[v],"accept",*(("internal",source) if source else ()))["status"]=="Connecting"
            sig.anchor_offer(name,tokens[v],AUDIO)
            assert sig.poll(name,tokens[v])["status"]=="Connected"
            frappe.set_user(u);assert sig.poll(name,tokens[u])["status"]=="Connected"
            return name
        def hold(u,name,desired):
            frappe.set_user(u)
            rev=frappe.db.get_value(calls.DOCTYPE,name,"hold_revision") or 0
            return sig.set_hold(name,tokens[u],int(desired),rev)
        def hangup(u,name):
            frappe.set_user(u);return sig.action(name,tokens[u],"hangup")
        with ExitStack() as x:
            for obj,attr,val in ((sig,"ready",True),(anchor,"configured",True),(anchor,"available",True),(pair,"enabled",True),(waiting,"enabled",True),(frappe,"enqueue",None),(frappe,"publish_realtime",None)):
                x.enter_context(patch.object(obj,attr,return_value=val))
            x.enter_context(patch.object(anchor,"control",side_effect=media))
            first=connect(dial(a,b),a,b)
            deny(lambda:dial(a,c,first))
            assert hold(a,first,True)["self_held"] and held[first]
            deny(lambda:dial(a,c,first,secrets.token_hex(32)))
            second=connect(dial(a,c,first),a,c)
            assert set(pair.names(a))=={first,second}
            deny(lambda:dial(a,d,first))
            deny(lambda:dial(d,a))
            deny(lambda:hold(a,first,False))
            assert hold(a,second,True)["self_held"]
            assert not hold(a,first,False)["self_held"]
            assert not held[first] and held[second]
            deny(lambda:hold(a,second,False))
            hangup(a,second);hangup(a,first)
            first=connect(dial(a,b),a,b)
            offer=dial(c,a)
            assert offer["waiting"] and offer["waiting_kind"]=="internal"
            assert frappe.db.get_value(calls.DOCTYPE,offer["name"],"waiting_source")==first
            deny(lambda:dial(d,a))
            frappe.set_user(a)
            deny(lambda:sig.action(offer["name"],tokens[a],"accept"))
            deny(lambda:sig.action(offer["name"],tokens[a],"accept","internal",first))
            hold(a,first,True)
            deny(lambda:sig.action(offer["name"],secrets.token_hex(32),"accept","internal",first))
            deny(lambda:sig.action(offer["name"],tokens[a],"accept","internal",offer["name"]))
            second=connect(offer,c,a,first)
            assert set(pair.names(a))=={first,second}
            deny(lambda:hold(a,first,False))
            hangup(a,second);hangup(a,first)
            assert reservations.capacity_conflict(a,"",frappe.utils.now_datetime(),locking=True) is None
            print("Internal hold/dial, waiting answer, exact device, replacement and third-leg denial, safe switch, cleanup PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("All internal second-leg fixtures rolled back PASS")
