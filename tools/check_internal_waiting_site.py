"""Waiting offer acceptance on disposable DB; external I/O mocked."""
import secrets
from unittest.mock import patch
from contextlib import ExitStack
import frappe
from frappe.utils import now_datetime,add_to_date
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.calling import internal_waiting as waiting,internal_anchor as anchor,internal_pair as pair,internal_signal as sig,internal_sessions as calls,extensions,ledger,inbound_switch,reservations,agent,mixed_switch,outbound_attempts as out
from onechat.calling.internal_signal_policy import claim_digest
from onechat.inbox import visibility
from onechat.collaboration import threads
from onechat.calling.signaling import SignalError

AUDIO="v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=fingerprint:sha-256 AB:CD\r\na=candidate:1 1 UDP 1 192.0.2.1 5000 typ relay\r\n"

def deny(fn):
    try:fn()
    except (frappe.PermissionError,frappe.ValidationError):return
    raise AssertionError("Expected rejection")

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User")
    tables=("User","OneChat User","OneChat Account","OneChat Contact",extensions.DOCTYPE,calls.DOCTYPE,ledger.CALL,out.DOCTYPE,*threads.TABLES)
    counts={dt:frappe.db.count(dt) for dt in tables}
    tag="anchored-"+secrets.token_hex(6)
    phone="111111111111111"
    token,peer_token,wrong=[secrets.token_hex(32) for _ in range(3)]
    try:
        fixture_agents()
        a,b,c=visibility.app_users()[:3]
        for u in (a,b,c):extensions.assign(u)
        extension=frappe.db.get_value(extensions.DOCTYPE,a,"extension")
        account=insert("OneChat Account",tag,account_name=tag,status="Active",channel="WhatsApp",phone_id=phone,business_id="333333333333333",display_phone_number="+12025550199",url="https://graph.facebook.com",version="v23.0",voice_enabled=1,voice_outbound=1)
        contact=insert("OneChat Contact",tag+"-contact",contact_name="Fixture",channel="WhatsApp",whatsapp_account=account,wa_number="12025550188",disable=0)
        frappe.local.onechat_visibility_mode=visibility.ALL;frappe.local.onechat_account_teams={}
        parent=ledger.call_key(account,tag)
        insert(ledger.CALL,parent,call_key=parent,account=account,call_id=tag,phone_id=phone,peer="12025550188",contact=contact,status="Held",prepared=1,provider_accepted=1,agent=a,agent_seen_at=now_datetime(),agent_device_digest=claim_digest(token),started_at=now_datetime(),accepted_at=now_datetime(),first_agent_at=now_datetime())
        state={"held":False,"connected":False}
        def media(doc,op,sdp=None):
            if op.endswith("_offer"):return {"sdp":"v=0"}
            if op=="status":return {"caller":"connected","agent":"connected" if state["connected"] else "connecting","held":state["held"],"outbound":False}
            if op in ("hold","resume"):state["held"]=op=="hold";return {"ok":True}
            return {"ok":True}
        media_held={parent:True}
        def external(doc,op,sdp=None,prompt=None):
            if op=="status":return {"caller":"connected","agent":"connected","held":media_held.get(doc.name,False),"outbound":False}
            if op=="agent_offer":return {"sdp":"v=0"}
            if op in ("hold","resume"):media_held[doc.name]=op=="hold"
            return {"ok":True}
        with ExitStack() as x:
            for obj,attr,val in ((sig,"ready",True),(anchor,"configured",True),(anchor,"available",True),(pair,"enabled",True),(frappe,"enqueue",None),(frappe,"publish_realtime",None)):
                x.enter_context(patch.object(obj,attr,return_value=val))
            x.enter_context(patch.object(anchor,"control",side_effect=media))
            x.enter_context(patch.object(ledger,"control",side_effect=external))
            x.enter_context(patch.object(agent,"control",side_effect=external))
            x.enter_context(patch.object(agent,"send",return_value={}))
            x.enter_context(patch.object(agent,"close_media",return_value=None))
            x.enter_context(patch("onechat.calling.flow_assignment.schedule",return_value=None))
            x.enter_context(patch.object(waiting,"enabled",return_value=True))
            frappe.set_user(b)
            row=sig.start(extension,secrets.token_hex(16),peer_token)
            name=row["name"]
            assert row["waiting"] and row["anchored"] and row["status"]=="Ringing"
            assert frappe.db.get_value(calls.DOCTYPE,name,"waiting_source")==parent
            assert sig.anchor_offer(name,peer_token,AUDIO)["sdp"]=="v=0"
            frappe.set_user(c)
            deny(lambda:sig.start(extension,secrets.token_hex(16),wrong))
            frappe.set_user(a)
            assert sig.incoming()["rows"][0]["name"]==name
            deny(lambda:sig.action(name,wrong,"accept","inbound",parent))
            deny(lambda:sig.action(name,token,"accept"))
            deny(lambda:sig.action(name,token,"accept","inbound","replacement"))
            frappe.db.set_value(ledger.CALL,parent,"status","Connected")
            media_held[parent]=False
            deny(lambda:sig.action(name,token,"accept","inbound",parent))
            assert agent.command(parent,"hold",token)["status"]=="Held"
            assert sig.action(name,token,"accept","inbound",parent)["status"]=="Connecting"
            assert sig.anchor_offer(name,token,AUDIO)["sdp"]=="v=0"
            state["connected"]=True
            assert sig.poll(name,token)["status"]=="Connected"
            deny(lambda:agent.command(parent,"resume",token))
            assert sig.set_hold(name,token,1,0)["self_held"]
            assert agent.command(parent,"resume",token)["status"]=="Connected"
            assert sig.action(name,token,"hangup")["status"]=="Completed"
            # Expiry, decline, and an ended source do not claim another leg.
            frappe.set_user(b)
            row=sig.start(extension,secrets.token_hex(16),peer_token)
            frappe.set_user(a)
            assert sig.action(row["name"],token,"reject")["status"]=="Rejected"
            frappe.set_user(b)
            row=sig.start(extension,secrets.token_hex(16),peer_token)
            frappe.db.set_value(calls.DOCTYPE,row["name"],"deadline",add_to_date(now_datetime(),seconds=-1))
            frappe.set_user(a)
            assert sig.action(row["name"],token,"accept","inbound",parent)["status"]=="Missed"
            frappe.set_user(b)
            row=sig.start(extension,secrets.token_hex(16),peer_token)
            frappe.db.set_value(ledger.CALL,parent,"status","Completed")
            frappe.set_user(a)
            assert sig.action(row["name"],wrong,"accept")["status"]=="Connecting"
            assert sig.action(row["name"],wrong,"hangup")["status"]=="Cancelled"
            assert reservations.capacity_conflict(a,"",now_datetime(),locking=True) is None
            print("Waiting offer, third-leg denial, wrong device/source, hold/answer/swap, decline, timeout, ended-source idle answer PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("All internal anchor fixtures rolled back PASS")
