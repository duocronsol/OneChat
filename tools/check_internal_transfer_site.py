"""Disposable real DB transfer lifecycle; signed media effects mocked."""
import secrets
from unittest.mock import patch
from contextlib import ExitStack
import frappe
from frappe.utils import now_datetime,add_to_date
from check_isolated_security_site import SITE,fixture_agents
from onechat.calling import internal_transfer as transfer,internal_anchor as anchor,internal_pair as pair,internal_signal as sig,internal_sessions as calls,extensions,reservations
from onechat.calling.internal_signal_policy import claim_digest
from onechat.inbox import visibility
from onechat.collaboration import threads
from onechat.calling.signaling import SignalError

AUDIO="v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=fingerprint:sha-256 AB:CD\r\na=candidate:1 1 UDP 1 192.0.2.1 5000 typ relay\r\n"

def deny(fn):
    try:fn()
    except (frappe.PermissionError,frappe.ValidationError):return
    raise AssertionError("Expected denial")

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User")
    tables=("User","OneChat User",extensions.DOCTYPE,calls.DOCTYPE,transfer.DOCTYPE,*threads.TABLES)
    counts={dt:frappe.db.count(dt) for dt in tables}
    try:
        fixture_agents()
        a,b,c=visibility.app_users()[:3]
        for u in (a,b,c):extensions.assign(u)
        numbers={u:frappe.db.get_value(extensions.DOCTYPE,u,"extension") for u in (a,b,c)}
        tokens={u:secrets.token_hex(32) for u in (a,b,c)}
        wrong=secrets.token_hex(32)
        media={}
        results={}
        def anchor_control(doc,op,sdp=None):
            if op.endswith("_offer"):
                media.setdefault(doc.name,False)
                return {"sdp":"v=0"}
            if op=="status":
                if doc.name not in media:raise SignalError("No media")
                return {"caller":"connected","agent":"connected","held":media[doc.name],"outbound":False}
            if op in ("hold","resume"):
                assert doc.name in media
                media[doc.name]=op=="hold"
            if op=="close":media.pop(doc.name,None)
            return {"ok":True}
        def splice_control(op,action):
            key=op.name
            if action=="_abort" and key not in results:results[key]="aborted"
            if action=="" and key not in results:
                assert media[op.original] is True and media[op.consult] is True
                media.pop(op.original);media.pop(op.consult);media[key]=True
                results[key]="committed"
            committed=results.get(key)=="committed"
            present=committed and key in media
            return {"original":op.original,"consult":op.consult,"successor":key,"roles":op.roles,
                "committed":committed,"aborted":results.get(key)=="aborted","present":present,
                **({"held":media[key],"caller_connected":True,"agent_connected":True} if present else {})}
        def connect(caller,callee,held=None):
            frappe.set_user(caller)
            row=sig.start(numbers[callee],secrets.token_hex(16),tokens[caller],"internal" if held else None,held)
            name=row["name"]
            assert sig.anchor_offer(name,tokens[caller],AUDIO)["sdp"]=="v=0"
            frappe.set_user(callee)
            assert sig.action(name,tokens[callee],"accept")["status"]=="Connecting"
            assert sig.anchor_offer(name,tokens[callee],AUDIO)["sdp"]=="v=0"
            assert sig.poll(name,tokens[callee])["status"]=="Connected"
            frappe.set_user(caller)
            assert sig.poll(name,tokens[caller])["status"]=="Connected"
            return name
        with ExitStack() as x:
            for obj,attr,val in ((sig,"ready",True),(anchor,"configured",True),(anchor,"available",True),(pair,"enabled",True),(transfer,"available",True),(frappe,"enqueue",None),(frappe,"publish_realtime",None)):
                x.enter_context(patch.object(obj,attr,return_value=val))
            x.enter_context(patch.object(anchor,"control",side_effect=anchor_control))
            x.enter_context(patch.object(transfer,"control",side_effect=splice_control))
            original=connect(a,b)
            assert sig.set_hold(original,tokens[a],1,0)["self_held"]
            consult=connect(a,c,original)
            deny(lambda:transfer.start(original,consult,wrong))
            first=transfer.start(original,consult,tokens[a])
            name=first["name"];assert first["status"]=="Offered"
            assert transfer.start(original,consult,tokens[a])["name"]==name
            deny(lambda:transfer.accept(name,original,tokens[a]))
            frappe.set_user(c)
            offer=sig.poll(consult,tokens[c])["internal_transfer"]
            assert offer["role"]=="target" and offer["status"]=="Offered"
            deny(lambda:transfer.accept(name,consult,tokens[c])) # target has not held
            assert transfer.cancel(name,consult,tokens[c])["status"]=="Cancelled"
            frappe.set_user(a)
            name=transfer.start(original,consult,tokens[a])["name"]
            frappe.set_user(b)
            assert sig.poll(original,tokens[b])["internal_transfer"]["role"]=="remote"
            deny(lambda:transfer.accept(name,original,wrong))
            deny(lambda:transfer.accept(name,consult,tokens[b]))
            assert transfer.accept(name,original,tokens[b])["status"]=="Offered"
            assert not frappe.db.exists(calls.DOCTYPE,name)
            frappe.set_user(c)
            hold=sig.set_hold(consult,tokens[c],1,0)
            assert hold["self_held"]
            assert transfer.accept(name,consult,tokens[c])["status"]=="Commit"
            assert transfer.busy(a) and transfer.busy(b) and transfer.busy(c)
            deny(lambda:sig.anchor_offer(name,tokens[c],AUDIO))
            deny(lambda:sig.action(consult,tokens[c],"hangup"))
            deny(lambda:sig.set_hold(consult,tokens[c],0,hold["hold_revision"]))
            assert sig.poll(consult,tokens[c])["anchor_confirmed"] is False
            assert sig.poll(name,tokens[c])["anchor_confirmed"] is False
            # A signed commit is held and publication survives worker retry.
            transfer.recover(name)
            assert frappe.db.get_value(transfer.DOCTYPE,name,"status")=="Adopt"
            assert media[name] is True
            assert frappe.db.get_value(calls.DOCTYPE,original,"status")=="Completed"
            assert frappe.db.get_value(calls.DOCTYPE,consult,"status")=="Completed"
            assert sig.poll(consult,tokens[c])["status"]=="Connected"
            assert sig.poll(consult,tokens[c])["anchor_confirmed"] is False
            transfer.recover(name)
            assert frappe.db.get_value(transfer.DOCTYPE,name,"status")=="Completed"
            assert media[name] is False and not transfer.busy(c)
            row=sig.poll(consult,tokens[c])
            assert row["name"]==name and row["transfer_from"]==consult and row["role"]=="callee" and row["anchor_confirmed"]
            assert row["caller"]==b and row["callee"]==c and not row["self_held"] and not row["peer_held"]
            deny(lambda:sig.poll(consult,wrong))
            frappe.set_user(b)
            row2=sig.poll(original,tokens[b])
            assert row2["name"]==name and row2["role"]=="caller" and row2["transfer_from"]==original
            assert row2["thread"]==row["thread"]
            frappe.set_user(a)
            assert sig.poll(original,tokens[a])["status"]=="Completed"
            deny(lambda:sig.poll(name,tokens[a]))
            deny(lambda:threads.access(row["thread"],a))
            frappe.set_user(b)
            assert sig.set_hold(name,tokens[b],1,row2["hold_revision"])["self_held"]
            assert sig.action(name,tokens[b],"hangup")["status"]=="Completed"
            # New call pair with the transferor in the callee role.
            original=connect(b,a)
            frappe.set_user(a)
            assert sig.set_hold(original,tokens[a],1,0)["self_held"]
            consult=connect(a,c,original)
            name=transfer.start(original,consult,tokens[a])["name"]
            frappe.set_user(b);transfer.accept(name,original,tokens[b])
            frappe.set_user(c);sig.set_hold(consult,tokens[c],1,0)
            assert transfer.accept(name,consult,tokens[c])["status"]=="Commit"
            frappe.db.set_value(transfer.DOCTYPE,name,"deadline",add_to_date(now_datetime(),seconds=-1))
            transfer.recover(name)
            assert frappe.db.get_value(transfer.DOCTYPE,name,"status")=="Cancelled" and results[name]=="aborted"
            assert not transfer.busy(c)
            assert frappe.db.get_value(calls.DOCTYPE,original,"status")=="Connected"
            assert frappe.db.get_value(calls.DOCTYPE,consult,"status")=="Connected"
            assert media[original] and media[consult]
            print("Internal attended transfer: three exact device claims, two consents, held commit/adoption, private new DM, stale source denial, successor controls, timeout abort fence PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("All internal transfer fixtures rolled back PASS")
