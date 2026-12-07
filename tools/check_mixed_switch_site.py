"""Actual isolated Frappe DB and locks, simulated Meta and media transport."""
import secrets
from unittest.mock import patch
import frappe
from frappe.utils import now_datetime,add_to_date
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.calling import mixed_switch as m,inbound_switch as sw,agent,reservations as r,ledger,outbound_attempts as out
from onechat.calling.internal_signal_policy import claim_digest
from onechat.inbox import visibility
from onechat.calling.signaling import SignalError

def deny(fn):
    try:fn()
    except (frappe.PermissionError,frappe.ValidationError,SignalError):return
    raise AssertionError("Expected denial")

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User") and sw.ready() and out.ready()
    tables=("User","OneChat User","OneChat Account","OneChat Contact",ledger.CALL,out.DOCTYPE)
    counts={dt:frappe.db.count(dt) for dt in tables}
    tag="mixed-"+secrets.token_hex(6)
    names=[secrets.token_hex(32) for _ in range(2)]
    key=secrets.token_hex(16);token=secrets.token_hex(32);wrong=secrets.token_hex(32)
    now=now_datetime();phone="123456789"
    states={n:{"caller":"connected","agent":"connected","held":False,"outbound":False} for n in names}
    states[key]={"caller":"connected","agent":"connected","held":False,"outbound":True,"outbound_answered":True}
    effects=[]
    def media(doc,op,*args):
        effects.append((doc.name,op))
        if op=="status":return dict(states[doc.name])
        if op=="hold":states[doc.name]["held"]=True
        if op in ("resume","outbound_enable"):states[doc.name]["held"]=False
        if op=="agent_offer":return {"sdp":"v=0"}
        return {"ok":True}
    try:
        fixture_agents()
        a,b,c=visibility.app_users()[:3]
        account=insert("OneChat Account",tag+"-account",account_name=tag,status="Active",channel="WhatsApp",
            phone_id=phone,url="https://graph.facebook.com",voice_enabled=1,voice_outbound=1,voice_multi_call=1,voice_mixed_call=1,voice_reservation=1)
        contacts=[insert("OneChat Contact",tag+"-contact-"+str(i),contact_name="Fixture "+str(i),channel="WhatsApp",
            whatsapp_account=account,wa_number=str(15550001234+i),disable=0) for i in range(3)]
        insert(out.DOCTYPE,key,attempt_key=key,agent=a,account=account,contact=contacts[0],phone_id=phone,
            destination="15550001234",device_digest=claim_digest(token),status="Connected",deadline=add_to_date(now,seconds=45),
            provider_id="wacid."+tag,provider_key=out.key_for(account,"wacid."+tag),provider_accepted=1,answer_applied=1,connected_at=now,media_closed=0)
        for i,name in enumerate(names):
            insert(ledger.CALL,name,call_key=name,account=account,call_id=tag+str(i),phone_id=phone,peer="fixture"+str(i),contact=contacts[i+1],
                status="Queued",prepared=1,provider_accepted=1,queue_user=a,queue_since=now,started_at=now,answer_deadline=add_to_date(now,seconds=110),queue_source="IVR")
        frappe.local.onechat_visibility_mode=visibility.ALL;frappe.local.onechat_account_teams={}
        with patch.object(ledger,"control",side_effect=media),patch.object(agent,"control",side_effect=media),patch.object(out,"media",side_effect=media),patch.object(agent,"send"),patch.object(agent,"close_media"),patch("onechat.calling.notify.incoming"),patch.object(frappe,"publish_realtime"),patch("onechat.calling.flow_assignment.schedule"),patch.object(frappe,"enqueue"):
            frappe.set_user(a)
            assert m.enabled(account)
            assert out.status(key,token)["account"]==account
            assert any(row["name"]==names[0] and row["can_hold_outbound_answer"] and not row["can_answer"] for row in agent.calls()["rows"])
            deny(lambda:r.reserve(names[0]))
            deny(lambda:r.reserve(names[0],key,token,"outbound"))
            deny(lambda:out.command(key,wrong,"hold"))
            assert out.command(key,token,"hold")["status"]=="Held"
            deny(lambda:r.reserve(names[0],key,wrong,"outbound"))
            states[key]["held"]=False
            deny(lambda:r.reserve(names[0],key,token,"outbound"))
            states[key]["held"]=True
            lease=r.reserve(names[0],key,token,"outbound")
            assert lease["required"]
            deny(lambda:out.command(key,token,"resume"))
            deny(lambda:r.reserve(names[1],key,token,"outbound"))
            assert out.status(key,token)["status"]=="Held"
            result=agent.answer(names[0],"v=0",lease["token"],token,key,"outbound")
            assert result["call"]["status"]=="Connected"
            assert states[key]["held"] and not states[names[0]]["held"]
            deny(lambda:out.command(key,token,"resume"))
            deny(lambda:r.reserve(names[1],key,token,"outbound"))
            print("Real DB: second admission, ownership, media hold, pending lease and third call denial PASS")
            assert agent.command(names[0],"hold",token)["status"]=="Held"
            assert out.command(key,token,"resume")["status"]=="Connected"
            deny(lambda:agent.command(names[0],"resume",token))
            assert out.command(key,token,"hold")["status"]=="Held"
            assert agent.command(names[0],"resume",token)["status"]=="Connected"
            deny(lambda:out.command(key,token,"resume"))
            # Model an ambiguous hold side effect without a committed status.
            frappe.db.set_value(out.DOCTYPE,key,"status","Connected")
            count=sum(op=="outbound_enable" for _,op in effects)
            assert out.status(key,token)["status"]=="Held"
            assert sum(op=="outbound_enable" for _,op in effects)==count
            print("Real DB: bidirectional swap guards and heartbeat cannot silently unhold PASS")
            frappe.set_user(b)
            deny(lambda:out.command(key,token,"resume"))
            deny(lambda:agent.command(names[0],"hangup",token))
            frappe.set_user(a)
            # Disabling admission does not require abandoning an established
            # pair: both transport features stay enabled for existing calls.
            frappe.db.set_value("OneChat Account",account,"voice_mixed_call",0)
            assert not m.enabled(account)
            assert agent.command(names[0],"hold",token)["status"]=="Held"
            assert out.command(key,token,"resume")["status"]=="Connected"
            assert agent.command(names[0],"hangup",token)["status"]=="Completed"
            assert out.command(key,token,"hold")["status"]=="Held"
            assert out.command(key,token,"resume")["status"]=="Connected"
            assert out.hangup(key,token)["status"]=="Closing"
            with patch("onechat.calling.meta.send",return_value=True):out.cleanup(key)
            assert frappe.db.get_value(out.DOCTYPE,key,"status")=="Completed"
            assert r.capacity_conflict(a,names[1],now_datetime()) is None
            print("Real DB: disable admission safely, independent hangup, provider-confirmed cleanup PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("Synthetic fixtures rolled back PASS")
