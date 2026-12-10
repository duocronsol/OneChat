"""Disposable real-schema coordinator regression; signed effects mocked."""
import secrets
from contextlib import ExitStack
from unittest.mock import patch
import frappe
from frappe.utils import now_datetime,add_to_date
from check_isolated_security_site import SITE,fixture_agents
from check_internal_transfer_site import deny,AUDIO
from onechat.calling import conference_conversion as cv,conference as conf,conference_media as media,internal_anchor as anchor,internal_signal as sig,internal_sessions as calls,extensions,internal_pair as pair
from onechat.inbox import visibility
from onechat.collaboration import threads
from onechat.calling.signaling import SignalError

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator" and not frappe.db.count("OneChat User")
    tables=("User","OneChat User",extensions.DOCTYPE,calls.DOCTYPE,cv.DOCTYPE,conf.ROOM,conf.PART,*threads.TABLES)
    counts={dt:frappe.db.count(dt) for dt in tables}
    try:
        fixture_agents()
        a,b,c=visibility.app_users()[:3]
        for u in (a,b,c):extensions.assign(u)
        numbers={u:frappe.db.get_value(extensions.DOCTYPE,u,"extension") for u in (a,b,c)}
        tokens={u:secrets.token_hex(32) for u in (a,b,c)}
        original={};converted={};results={}
        def anchor_control(doc,op,sdp=None):
            if op.endswith("_offer"):
                original.setdefault(doc.name,False);return {"sdp":"v=0"}
            if op=="status":
                if doc.name not in original:raise SignalError("No media")
                return {"caller":"connected","agent":"connected","held":original[doc.name],"outbound":False}
            if op in ("hold","resume"):
                assert doc.name in original;original[doc.name]=op=="hold"
            if op=="close":original.pop(doc.name,None)
            return {"ok":True}
        def conversion(op,suffix):
            key=op.name
            if suffix=="_abort" and key not in results:results[key]="aborted"
            if suffix=="" and key not in results:
                assert original[op.parent_session]
                original.pop(op.parent_session)
                converted[key]={p:{"candidate":p,"present":True,"active":True,"connected":True,"held":True,"muted":False,"revision":1,"action":"hold"} for p in (op.caller_candidate,op.callee_candidate)}
                results[key]="committed"
            return {"room":key,"source":op.parent_session,"caller_candidate":op.caller_candidate,"callee_candidate":op.callee_candidate,"committed":results.get(key)=="committed","aborted":results.get(key)=="aborted","present":key in converted}
        def control(room,op,candidate=None,**kw):
            if op=="close":converted.pop(room,None);return {"ok":True}
            if op=="remove":
                converted.get(room,{}).pop(candidate,None);return {"ok":True}
            st=converted.get(room,{}).get(candidate)
            if op=="status":return dict(st) if st else {"candidate":candidate,"present":False}
            assert st
            if op=="command":
                assert kw["revision"]==st["revision"]+1
                st.update(revision=kw["revision"],action=kw["action"],held=kw["action"]=="hold")
                return {"ok":True}
            if op=="heartbeat":return dict(st)
            raise AssertionError(op)
        def connect(caller,callee):
            frappe.set_user(caller)
            row=sig.start(numbers[callee],secrets.token_hex(16),tokens[caller]);name=row["name"]
            sig.anchor_offer(name,tokens[caller],AUDIO)
            frappe.set_user(callee);sig.action(name,tokens[callee],"accept");sig.anchor_offer(name,tokens[callee],AUDIO)
            assert sig.poll(name,tokens[callee])["status"]=="Connected"
            frappe.set_user(caller);assert sig.poll(name,tokens[caller])["status"]=="Connected"
            return name
        with ExitStack() as x:
            for obj,attr,val in ((sig,"ready",True),(anchor,"configured",True),(anchor,"available",True),(pair,"enabled",True),(cv,"available",True),(media,"available",True),(frappe,"enqueue",None),(frappe,"publish_realtime",None)):
                x.enter_context(patch.object(obj,attr,return_value=val))
            x.enter_context(patch.object(anchor,"control",side_effect=anchor_control))
            x.enter_context(patch.object(cv,"control",side_effect=conversion))
            x.enter_context(patch.object(media,"control",side_effect=control))
            parent=connect(a,b)
            deny(lambda:cv.start(parent,[c],tokens[a]))
            assert sig.set_hold(parent,tokens[a],1,0)["self_held"]
            deny(lambda:cv.start(parent,[b],tokens[a]))
            name=cv.start(parent,[c],tokens[a])["name"]
            assert cv.start(parent,[c],tokens[a])["name"]==name
            deny(lambda:cv.accept(name,parent,tokens[a]))
            frappe.set_user(b)
            assert sig.poll(parent,tokens[b])["conference_conversion"]["role"]=="peer"
            deny(lambda:cv.accept(name,parent,secrets.token_hex(32)))
            assert cv.cancel(name,parent,tokens[b])["status"]=="Cancelled"
            assert not frappe.db.exists(conf.ROOM,name)
            frappe.set_user(a);name=cv.start(parent,[c],tokens[a])["name"]
            frappe.set_user(b);assert cv.accept(name,parent,tokens[b])["status"]=="Commit"
            assert cv.busy(a) and cv.busy(b)
            deny(lambda:sig.action(parent,tokens[b],"hangup"))
            deny(lambda:conf.poll(name,tokens[b]))
            frappe.set_user(c);assert not conf.incoming()["rows"]
            deny(lambda:conf.accept(name,tokens[c]))
            cv.recover(name)
            assert frappe.db.get_value(cv.DOCTYPE,name,"status")=="Adopt"
            assert all(p["held"] for p in converted[name].values())
            assert not conf.incoming()["rows"]
            frappe.set_user(b);assert sig.poll(parent,tokens[b])["anchor_confirmed"] is False
            cv.recover(name)
            assert frappe.db.get_value(cv.DOCTYPE,name,"status")=="Completed"
            assert not any(p["held"] for p in converted[name].values())
            assert not cv.busy(b)
            row=sig.poll(parent,tokens[b])["conference_adopt"]
            assert row["name"]==name and row["status"]=="Connected"
            assert conf.poll(name,tokens[b])["status"]=="Connected"
            deny(lambda:sig.poll(parent,secrets.token_hex(32)))
            frappe.set_user(c);assert conf.incoming()["rows"][0]["name"]==name
            assert conf.accept(name,tokens[c])["status"]=="Connecting"
            frappe.set_user(a);assert sig.poll(parent,tokens[a])["conference_adopt"]["host"]
            assert conf.leave(name,tokens[a])["ok"]
            # Rejected/expired conversion cannot retire the original call.
            parent=connect(b,a);sig.set_hold(parent,tokens[b],1,0)
            name=cv.start(parent,[c],tokens[b])["name"]
            frappe.set_user(a);assert cv.accept(name,parent,tokens[a])["status"]=="Commit"
            frappe.db.set_value(cv.DOCTYPE,name,"deadline",add_to_date(now_datetime(),seconds=-1))
            cv.recover(name)
            assert frappe.db.get_value(cv.DOCTYPE,name,"status")=="Cancelled"
            assert results[name]=="aborted" and original[parent] and not cv.busy(a)
            assert frappe.db.get_value(calls.DOCTYPE,parent,"status")=="Connected"
            print("Explicit roster consent, exact devices, staged adoption, invitation fence, original-call preservation and timeout abort PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("All conversion fixtures rolled back PASS")
