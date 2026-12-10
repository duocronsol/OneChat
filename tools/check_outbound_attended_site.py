"""Outbound attended transfer real DB; signed media responses simulated."""
import secrets
from unittest.mock import patch
from contextlib import ExitStack
import frappe
from frappe.utils import now_datetime,add_to_date
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.calling import outbound_attended as attended,internal_anchor as anchor,internal_pair as pair,internal_signal as sig,internal_sessions as calls,extensions,ledger,inbound_switch,reservations,agent,mixed_switch,outbound_attempts as out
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
        extension=frappe.db.get_value(extensions.DOCTYPE,b,"extension")
        account=insert("OneChat Account",tag,account_name=tag,status="Active",channel="WhatsApp",phone_id=phone,business_id="333333333333333",display_phone_number="+12025550199",url="https://graph.facebook.com",version="v23.0",voice_enabled=1,voice_outbound=1)
        contact=insert("OneChat Contact",tag+"-contact",contact_name="Fixture",channel="WhatsApp",whatsapp_account=account,wa_number="12025550188",disable=0,assigned_to=a)
        frappe.local.onechat_visibility_mode=visibility.OWN;frappe.local.onechat_account_teams={}
        parent=secrets.token_hex(16)
        provider_id="provider-"+tag
        insert(out.DOCTYPE,parent,attempt_key=parent,account=account,provider_id=provider_id,provider_key=out.key_for(account,provider_id),phone_id=phone,destination="12025550188",contact=contact,status="Held",provider_accepted=1,answer_applied=1,agent=a,deadline=add_to_date(now_datetime(),seconds=45),device_digest=claim_digest(token),connected_at=now_datetime())
        state={"held":False,"connected":False}
        def media(doc,op,sdp=None):
            if op.endswith("_offer"):return {"sdp":"v=0"}
            if op=="status":return {"caller":"connected","agent":"connected" if state["connected"] else "connecting","held":state["held"],"outbound":False}
            if op in ("hold","resume"):state["held"]=op=="hold";return {"ok":True}
            return {"ok":True}
        media_held={parent:True}
        def external(doc,op,sdp=None,prompt=None):
            if op=="status":return {"caller":"connected","agent":"connected","held":media_held.get(doc.name,False),"outbound":True,"outbound_answered":True}
            if op=="agent_offer":return {"sdp":"v=0"}
            if op in ("hold","resume"):media_held[doc.name]=op=="hold"
            return {"ok":True}
        with ExitStack() as x:
            for obj,attr,val in ((sig,"ready",True),(anchor,"configured",True),(anchor,"available",True),(pair,"enabled",True),(frappe,"enqueue",None),(frappe,"publish_realtime",None)):
                x.enter_context(patch.object(obj,attr,return_value=val))
            x.enter_context(patch.object(anchor,"control",side_effect=media))
            x.enter_context(patch.object(out,"media",side_effect=external))
            x.enter_context(patch.object(agent,"control",side_effect=external))
            x.enter_context(patch.object(agent,"send",return_value={}))
            x.enter_context(patch.object(agent,"close_media",return_value=None))
            x.enter_context(patch("onechat.calling.flow_assignment.schedule",return_value=None))
            x.enter_context(patch.object(attended,"enabled",return_value=True))
            x.enter_context(patch.object(attended,"available",return_value=True))
            # Exercise actual explicit-user account/contact and agent access.
            transfer_status={}
            def signed(doc,op,action,fields=None,sdp=None):
                if action=="attended_status":
                    if not transfer_status:raise SignalError("Not yet bound")
                    return dict(transfer_status)
                if action=="attended_probe":return dict(present=True,bound=False,matching=False,held=True,caller_connected=True,agent_connected=True)
                if action=="attended_bind":
                    transfer_status.update(epoch=op.epoch,candidate=op.candidate,revision=0,held=True,caller_connected=True,agent_connected=True,candidate_connected=False)
                    return {"ok":True}
                if action=="attended_offer":return {"sdp":"v=0"}
                if action=="attended_finish":
                    transfer_status.update(revision=1,effect=fields["effect"],action=fields["action"],held=fields["action"]=="attended_abort",candidate_connected=False)
                    media_held[doc.name]=fields["action"]=="attended_abort"
                    return {"ok":True}
                raise AssertionError(action)
            x.enter_context(patch.object(attended,"call",side_effect=signed))
            frappe.set_user(a)
            row=sig.start(extension,secrets.token_hex(16),token,"outbound",parent)
            name=row["name"]
            assert sig.anchor_offer(name,token,AUDIO)["sdp"]=="v=0"
            frappe.set_user(b)
            assert sig.action(name,peer_token,"accept")["status"]=="Connecting"
            assert sig.anchor_offer(name,peer_token,AUDIO)["sdp"]=="v=0"
            state["connected"]=True
            assert sig.poll(name,peer_token)["status"]=="Connected"
            frappe.set_user(a)
            deny(lambda:attended.start(parent,name,wrong))
            assert attended.start(parent,name,token)["phase"]=="offered"
            deny(lambda:out.command(parent,token,"resume"))
            deny(lambda:out.hangup(parent,token))
            assert out.status(parent,token)["status"]=="Held"
            assert attended.busy(b) and not attended.busy(c)
            frappe.set_user(c)
            deny(lambda:attended.reserve(parent,wrong))
            frappe.set_user(b)
            assert attended.incoming(name,peer_token)["phase"]=="offered"
            deny(lambda:attended.reserve(parent,wrong))
            deny(lambda:attended.reserve(parent,peer_token))
            # Decline before media bind; source stays held.
            assert attended.cancel(parent,peer_token)["ok"]
            assert frappe.db.get_value(out.DOCTYPE,parent,"attended_phase")=="cancelled"
            frappe.set_user(a)
            assert attended.start(parent,name,token)["phase"]=="offered"
            frappe.set_user(b)
            held=sig.set_hold(name,peer_token,1,0)
            assert held["self_held"] and state["held"]
            assert attended.reserve(parent,peer_token)["seconds"]>0
            # Cancel after reserve but before offer: exact signed absence.
            attended.cancel(parent,peer_token);attended.recover(parent)
            assert frappe.db.get_value(out.DOCTYPE,parent,"attended_phase")=="cancelled"
            sig.set_hold(name,peer_token,0,held["hold_revision"])
            frappe.set_user(a)
            assert attended.start(parent,name,token)["phase"]=="offered"
            frappe.set_user(b)
            held=sig.set_hold(name,peer_token,1,2)
            attended.reserve(parent,peer_token)
            assert attended.offer(parent,peer_token,AUDIO)["sdp"]=="v=0"
            assert attended.poll(parent,peer_token)["status"]=="waiting"
            transfer_status["candidate_connected"]=True
            assert attended.poll(parent,peer_token)["status"]=="waiting"
            assert frappe.db.get_value(out.DOCTYPE,parent,"attended_phase")=="commit"
            attended.recover(parent)
            result=attended.poll(parent,peer_token)
            assert result["status"]=="connected" and result["call"]["media_ready"] is True
            assert result["call"]["contact"] is None and not result["call"]["conversation_access"]
            assert not visibility.can_see(contact,b)
            from onechat.calling import outbound_preflight,outbound_history
            deny(lambda:outbound_preflight.scope(account,contact))
            assert not outbound_history.visible(frappe.get_doc(out.DOCTYPE,parent))
            assert frappe.db.get_value("OneChat Contact",contact,"assigned_to")==a
            assert frappe.db.get_value(out.DOCTYPE,parent,"device_digest")==claim_digest(peer_token)
            assert frappe.db.get_value(calls.DOCTYPE,name,"status")=="Completed"
            assert frappe.db.get_value(out.DOCTYPE,parent,"agent")==b
            assert frappe.db.get_value(out.DOCTYPE,parent,"provider_id")==provider_id
            assert frappe.db.get_value(out.DOCTYPE,parent,"provider_key")==out.key_for(account,provider_id)
            assert frappe.db.get_value(out.DOCTYPE,parent,"transfer_count")==1
            assert not attended.busy(b)
            frappe.set_user(a);deny(lambda:out.hangup(parent,token))
            frappe.set_user(b);assert out.status(parent,peer_token)["status"]=="Connected"
            # A transferred owner may operate the established leg, but
            # cannot originate an additional provider call to this contact.
            assert out.command(parent,peer_token,"hold")["status"]=="Held"
            # Exact destination and account are revalidated on every heartbeat.
            frappe.db.set_value("OneChat Contact",contact,"disable",1)
            assert out.status(parent,peer_token)["status"]=="Closing"
            print("Outbound attended consultation, explicit consent, decline, unbound abort, connected media commit, exact target ownership and stale source denial PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("All internal anchor fixtures rolled back PASS")
