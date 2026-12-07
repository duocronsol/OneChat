"""Real disposable DB, fake media/provider. No live calls."""
import secrets
from unittest.mock import patch
import frappe
from frappe.utils import now_datetime,add_to_date
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.calling import inbound_switch as sw,agent,reservations as r,ledger
from onechat.calling.internal_signal_policy import claim_digest
from onechat.inbox import visibility
from onechat.calling.signaling import SignalError

def deny(fn):
    try:fn()
    except (frappe.PermissionError,frappe.ValidationError,SignalError):return
    raise AssertionError("Expected denial")

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User") and sw.ready()
    tables=("User","OneChat User","OneChat Account","OneChat Contact",ledger.CALL)
    counts={dt:frappe.db.count(dt) for dt in tables}
    tag="switch-"+secrets.token_hex(6); names=[secrets.token_hex(32) for _ in range(3)]
    token=secrets.token_hex(32);wrong=secrets.token_hex(32)
    now=now_datetime()
    states={name:{"caller":"connected","agent":"connected","held":False,"outbound":False} for name in names}
    effects=[]
    def media(doc,op,*args):
        effects.append((doc.name,op))
        if op=="status":return dict(states[doc.name])
        if op=="hold":states[doc.name]["held"]=True
        if op=="resume":states[doc.name]["held"]=False
        if op=="agent_offer":return {"sdp":"v=0"}
        return {"ok":True}
    try:
        fixture_agents()
        a,b,c=visibility.app_users()[:3]
        account=insert("OneChat Account",tag+"-account",account_name=tag,status="Active",channel="WhatsApp",phone_id="123456789",voice_enabled=1,voice_multi_call=1,voice_reservation=1)
        contacts=[insert("OneChat Contact",tag+"-contact-"+str(i),contact_name="Fixture "+str(i),channel="WhatsApp",whatsapp_account=account,disable=0) for i in range(3)]
        for i,name in enumerate(names):
            insert(ledger.CALL,name,call_key=name,account=account,call_id=tag+str(i),phone_id="123456789",peer="fixture"+str(i),contact=contacts[i],
                status="Queued",prepared=1,provider_accepted=1,queue_user=a,queue_since=now,started_at=now,answer_deadline=add_to_date(now,seconds=110),queue_source="IVR")
        frappe.local.onechat_visibility_mode=visibility.ALL;frappe.local.onechat_account_teams={}
        with patch.object(ledger,"control",side_effect=media),patch.object(agent,"control",side_effect=media),patch.object(agent,"send"),patch.object(agent,"close_media"),patch("onechat.calling.notify.incoming"),patch.object(frappe,"publish_realtime"),patch("onechat.calling.flow_assignment.schedule"):
            frappe.set_user(a)
            lease=r.reserve(names[0]);result=agent.answer(names[0],"v=0",lease["token"],token)
            assert result["call"]["status"]=="Connected"
            assert frappe.db.get_value(ledger.CALL,names[0],"agent_device_digest")==claim_digest(token)
            assert token not in frappe.get_doc(ledger.CALL,names[0]).as_json()
            assert any(row["name"]==names[1] and row["can_hold_answer"] for row in agent.calls()["rows"])
            deny(lambda:r.reserve(names[1]))
            deny(lambda:r.reserve(names[1],names[0],token))
            deny(lambda:agent.command(names[0],"hold",wrong))
            assert agent.command(names[0],"hold",token)["status"]=="Held"
            deny(lambda:r.reserve(names[1],names[0],wrong))
            states[names[0]]["held"]=False
            deny(lambda:r.reserve(names[1],names[0],token))
            states[names[0]]["held"]=True
            lease2=r.reserve(names[1],names[0],token)
            assert lease2["required"]
            deny(lambda:agent.command(names[0],"resume",token))
            deny(lambda:r.reserve(names[2],names[0],token))
            print("Exact-device and actual held-media admission; resume blocked during second reservation PASS")
            result=agent.answer(names[1],"v=0",lease2["token"],token,names[0])
            assert result["call"]["status"]=="Connected"
            assert frappe.db.get_value(ledger.CALL,names[0],"status")=="Held"
            assert states[names[0]]["held"]
            deny(lambda:r.reserve(names[2],names[0],token))
            deny(lambda:agent.command(names[0],"resume",token))
            assert agent.command(names[1],"hold",token)["status"]=="Held"
            assert agent.command(names[0],"resume",token)["status"]=="Connected"
            assert not states[names[0]]["held"] and states[names[1]]["held"]
            deny(lambda:agent.command(names[1],"resume",token))
            deny(lambda:agent.heartbeat(names[1],wrong))
            frappe.set_user(b)
            deny(lambda:agent.command(names[0],"hangup",token))
            frappe.set_user(a)
            assert agent.command(names[0],"hangup",token)["status"]=="Completed"
            assert agent.command(names[1],"resume",token)["status"]=="Connected"
            assert agent.command(names[1],"hangup",token)["status"]=="Completed"
            assert r.capacity_conflict(a,names[2],now_datetime()) is None
            print("Two-leg swap, third-call rejection, exact device control, independent hangup and explicit resume PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("Synthetic call fixtures rolled back PASS")
