"""Real isolated DB: both active handoff paths and historical callback fencing.
External media/provider I/O is simulated; no live account access.
"""
import secrets
from unittest.mock import patch
from contextlib import ExitStack
import frappe
from frappe.utils import now_datetime,add_to_date
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.calling import ledger,mobile_move as move,mobile_return as ret,mobile_runtime as runtime,mobile_race_store as store,mobile_provider as provider,mobile_media as media,internal_signal_policy as device
from onechat.calling.outbound_events import Event
from onechat.collaboration import endpoint_registry as e,communication_policy as policy
from onechat.inbox import visibility

def deny(fn):
    try:fn()
    except frappe.PermissionError:return
    raise AssertionError("Expected permission denial")

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User") and move.schema() and ret.schema()
    tables=("User","OneChat User","OneChat Account","OneChat Contact",e.DOCTYPE,ledger.CALL,store.DOCTYPE,provider.DOCTYPE)
    counts={dt:frappe.db.count(dt) for dt in tables}
    tag="handoff-"+secrets.token_hex(6);phone="111111111111111";waba="333333333333333"
    token="d"*64;second="e"*64
    try:
        fixture_agents()
        a,b,c=visibility.app_users()[:3]
        account=insert("OneChat Account",tag,account_name=tag,status="Active",channel="WhatsApp",phone_id=phone,business_id=waba,display_phone_number="+12025550199",url="https://graph.facebook.com",version="v23.0",voice_enabled=1,voice_outbound=1)
        contact=insert("OneChat Contact",tag+"-contact",contact_name="Fixture",channel="WhatsApp",whatsapp_account=account,disable=0)
        frappe.local.onechat_visibility_mode=visibility.ALL;frappe.local.onechat_account_teams={}
        frappe.set_user(a)
        e.request_registration(account,"+12025550101",0,0,1,"parallel")
        frappe.db.set_value(e.DOCTYPE,e.key(a,account),{"state":"Verified","verified_at":now_datetime(),"proof_business_id":waba,"revision":4})
        prefs={**policy.DEFAULT,"handoff_requested":True,"allow_manual":True,"default_mode":"parallel"}
        parent=ledger.call_key(account,tag)
        insert(ledger.CALL,parent,call_key=parent,account=account,call_id=tag,phone_id=phone,peer="12025550188",contact=contact,status="Connected",prepared=1,provider_accepted=1,agent=a,agent_seen_at=now_datetime(),agent_device_digest=device.claim_digest(token),started_at=now_datetime(),accepted_at=now_datetime(),first_agent_at=now_datetime())
        ordinary=dict(caller="connected",agent="connected",held=False,outbound=False,handoff_origin_epoch="",handoff_origin_revision=0)
        with ExitStack() as x:
            for target,attr,val in ((policy,"read",(prefs,7)),(move,"enabled",True),(ret,"enabled",True),(ret,"available",True),(runtime,"enabled",True),(provider,"enabled",True),(provider.readiness,"provider_check",{"can_call":True}),(frappe,"enqueue",None),(frappe,"publish_realtime",None)):
                x.enter_context(patch.object(target,attr,return_value=val))
            status=x.enter_context(patch.object(ledger,"control",return_value=ordinary))
            move_status=x.enter_context(patch.object(move,"status"))
            return_status=x.enter_context(patch.object(ret,"status"))
            signed=x.enter_context(patch.object(media,"call",return_value={"ok":True,"sdp":"v=0"}))
            # Start ordinary browser -> handset. Reject wrong agent/device.
            deny(lambda:move.start(parent,second))
            frappe.set_user(b);deny(lambda:move.start(parent,token));frappe.set_user(a)
            assert move.start(parent,token)["status"]=="preparing"
            doc,state,_=store.locked(parent,a);old=state.whatsapp
            assert move.read(doc).previous_epoch==""
            assert provider.lock(old)[0].status=="Reserved"
            assert move.bind(doc,state)["ok"] is True
            assert signed.call_args.args[4]["previous_epoch"]==""
            pid="wacid."+tag+"-first"
            frappe.db.set_value(provider.DOCTYPE,old,{"status":"Dialing","provider_id":pid,"provider_key":provider.provider_key(account,phone,pid)})
            assert provider.route(account,phone,Event(pid,"accepted","12025550101",old),business_id=waba)
            assert provider.route(account,phone,Event(pid,"answer","12025550101",old,"v=0"),business_id=waba)
            move_status.return_value=dict(epoch=state.epoch,revision=0,handoff=True,active="system",closing=False,caller="connected",system="connected",whatsapp="connected",answered=True)
            assert runtime.step(parent)=="moving"
            assert move.read(store.locked(parent,a)[0]).phase=="commit"
            move_status.return_value=dict(epoch=state.epoch,revision=1,handoff=False,last_effect=move.effect(state,"handoff_commit")["effect"],active="whatsapp",isolated="system",closing=False,caller="connected",system="absent",whatsapp="connected")
            assert runtime.step(parent)=="active"
            assert move.poll(parent,token)["status"]=="handset"
            assert not frappe.db.get_value(ledger.CALL,parent,"agent_device_digest")
            # Cancel return once: source remains connected and epoch advances.
            assert ret.reserve(parent,second)["seconds"]>0
            deny(lambda:ret.reserve(parent,token))
            assert ret.cancel(parent,second)=={"ok":True}
            doc,state,_=store.locked(parent,a);op=ret.read(doc)
            return_status.return_value=dict(epoch=op.epoch,revision=1,handoff=False,last_effect=op.effect("handoff_abort")["effect"],active="whatsapp",isolated="system",closing=False,caller="connected",whatsapp="connected",system="absent")
            assert runtime.step(parent)=="active"
            assert provider.lock(old)[0].epoch==op.epoch
            # Return to browser. Late source terminal after committed target
            # must not end the customer call.
            assert ret.reserve(parent,second)["seconds"]>0
            doc,state,_=store.locked(parent,a);op=ret.read(doc)
            offer="v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=fingerprint:sha-256 AB:CD\r\na=candidate:1 1 UDP 1 192.0.2.1 5000 typ relay\r\n"
            assert ret.offer(parent,second,offer)["sdp"]=="v=0"
            return_status.return_value=dict(epoch=op.epoch,revision=0,handoff=True,active="whatsapp",closing=False,caller="connected",whatsapp="connected",system="connected",system_answered=True)
            assert ret.poll(parent,second)["status"]=="waiting"
            assert ret.read(store.locked(parent,a)[0]).phase=="commit"
            assert provider.route(account,phone,Event(pid,"ended","12025550101",old),business_id=waba)
            assert store.locked(parent,a)[1].phase=="active"
            promoted=ret.digest("mobile-effect:v1",op.epoch,1,"promote","system",op.system)
            return_status.side_effect=[dict(epoch=op.epoch,revision=1,handoff=False,last_effect=op.effect("handoff_commit")["effect"],active="system",isolated="whatsapp",closing=False,caller="connected",system="connected",whatsapp="absent"),
                dict(epoch=op.epoch,revision=1,handoff=False,promoted=True,last_effect=promoted,active="system",isolated="whatsapp",closing=False,caller="connected",system="connected",whatsapp="absent")]
            assert runtime.step(parent)=="retired"
            assert ret.poll(parent,second)["status"]=="connected"
            assert ret.poll(parent,token)["status"]=="lost"
            assert runtime.step(parent)=="closed"
            assert move.history_clear(parent)
            # Second move retains old provider identity; stale callbacks
            # must not mutate the new journal.
            status.return_value={**ordinary,"handoff_origin_epoch":op.epoch,"handoff_origin_revision":1}
            assert move.start(parent,second)["status"]=="preparing"
            doc,new,_=store.locked(parent,a)
            assert new.whatsapp!=old and move.read(doc).previous_epoch==op.epoch
            assert frappe.db.count(provider.DOCTYPE,{"parent_call":parent})==2
            assert provider.route(account,phone,Event(pid,"ended","12025550101",old),business_id=waba)
            assert store.locked(parent,a)[1]==new
            assert provider.lock(new.whatsapp)[0].status=="Reserved"
            assert move.cancel(parent,second)=={"ok":True}
            move_status.side_effect=media.SignalError("unbound")
            x.enter_context(patch.object(media,"probe",return_value={"present":True,"bound":False,"matching":False}))
            assert runtime.step(parent)=="retired"
            assert move.poll(parent,second)["status"]=="browser"
            assert frappe.db.get_value(ledger.CALL,parent,"status")=="Connected"
            print("Active move/return/cancel, terminal callback fencing, historical leg rollover and exact device claims PASS")
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("All active handoff fixtures rolled back PASS")
