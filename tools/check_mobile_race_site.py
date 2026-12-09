"""Isolated DB journal checks. Simulated trusted effect confirmations only."""
import secrets
from unittest.mock import patch
import frappe
from frappe.utils import now_datetime,add_to_date
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.calling import mobile_race_store as s,mobile_executor as executor,mobile_provider as provider,ledger
from onechat.collaboration import endpoint_registry as e,communication_policy as p
from onechat.inbox import visibility

def deny(fn):
    try:fn()
    except frappe.PermissionError:return
    raise AssertionError("expected denial")

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User") and s.ready()
    tables=("User","OneChat User","OneChat Account","OneChat Contact",e.DOCTYPE,ledger.CALL,s.DOCTYPE)
    if provider.ready():tables=(*tables,provider.DOCTYPE)
    counts={dt:frappe.db.count(dt) for dt in tables}
    tag="race-"+secrets.token_hex(6); phone="111111111111111"; waba="333333333333333"
    flags=dict(provider_confirmed=True,bridge_qualified=True,context_approved=True)
    proof=dict(authenticated=True,media_ready=True,authorized=True)
    try:
        fixture_agents()
        a,b,c=visibility.app_users()[:3]
        account=insert("OneChat Account",tag,account_name=tag,status="Active",channel="WhatsApp",phone_id=phone,business_id=waba,display_phone_number="+12025550199",url="https://graph.facebook.com",version="v23.0",voice_enabled=1,voice_outbound=1)
        contact=insert("OneChat Contact",tag+"-contact",contact_name="Fixture",channel="WhatsApp",whatsapp_account=account,disable=0)
        frappe.local.onechat_visibility_mode=visibility.ALL;frappe.local.onechat_account_teams={}
        frappe.set_user(a)
        e.request_registration(account,"+12025550101",0,0,1,"parallel")
        name=e.key(a,account)
        frappe.db.set_value(e.DOCTYPE,name,{"state":"Verified","verified_at":now_datetime(),"proof_business_id":waba,"revision":2})
        prefs={**p.DEFAULT,"handoff_requested":True,"default_mode":"parallel"}
        names=[secrets.token_hex(32) for _ in range(3)]
        now=now_datetime()
        for i,parent in enumerate(names):
            insert(ledger.CALL,parent,call_key=parent,account=account,call_id=tag+str(i),phone_id=phone,peer="12025550188",contact=contact,status="Queued",prepared=1,provider_accepted=1,queue_user=a,queue_since=now,started_at=now,answer_deadline=add_to_date(now,seconds=90),queue_source="IVR")
        with patch.object(p,"read",return_value=(prefs,7)):
            parent=names[0]
            deny(lambda:s.begin(parent,a,account,2,7,**{**flags,"bridge_qualified":False}))
            deny(lambda:s.begin(parent,b,account,2,7,**flags))
            deny(lambda:s.begin(parent,a,account,1,7,**flags))
            state,rows=s.begin(parent,a,account,2,7,**flags)
            assert rows==[] and s.begin(parent,a,account,2,7,**flags)==(state,rows)
            assert frappe.db.get_value(s.DOCTYPE,parent,"phone_id")==phone
            from onechat.calling import mobile_admission,reservations
            journal=frappe.get_doc(s.DOCTYPE,parent)
            parent_doc=frappe.get_doc(ledger.CALL,parent)
            assert journal.lease_digest==parent_doc.reservation_digest and parent_doc.reservation_owner==a
            assert s.schedule_for(journal,state).mode=="parallel"
            assert mobile_admission.owns_parent(parent,locking=True)
            assert mobile_admission.busy(a,locking=True)
            assert not mobile_admission.busy(a,parent=parent,locking=True)
            assert not reservations.capacity_conflict(a,parent,now_datetime(),locking=True,mobile_parent=parent)
            print("Real DB durable parent lease, persisted ring schedule and shared capacity fence PASS")
            deny(lambda:s.begin(names[1],a,account,2,7,**flags))
            assert "12025550101" not in frappe.get_doc(s.DOCTYPE,parent).as_json()
            deny(lambda:s.locked(parent,b))
            epoch=state.epoch
            if provider.ready():
                assert not provider.enabled()
                deny(lambda:provider.reserve(parent,a,epoch))
                with patch.object(provider,"enabled",return_value=True):
                    candidate=provider.reserve(parent,a,epoch)
                    assert candidate==state.whatsapp
                    assert provider.reserve(parent,a,epoch)==candidate
                    deny(lambda:provider.reserve(parent,b,epoch))
                    leg=frappe.get_doc(provider.DOCTYPE,candidate)
                    assert leg.status=="Reserved" and leg.parent_call==parent
                    assert leg.phone_id==phone and leg.business_id==waba
                    assert "12025550101" not in leg.as_json()
                    assert provider.lock(candidate)[0].name==candidate
                    assert provider.cleanup(candidate)=="Closed"
                print("Private provider reservation, exact identity, idempotent reserve and pre-dispatch cancellation PASS")
            selected,journal=s.stage(parent,a,epoch,0,"select","whatsapp",state.whatsapp,**proof)
            assert selected.phase=="selected" and not selected.active
            assert [r["op"] for r in journal]==["isolate","activate"]
            assert s.stage(parent,a,epoch,0,"select","system",state.system,**proof)==(selected,journal)
            assert s.acknowledge(parent,a,epoch,1,journal[1]["id"],confirmed=True,authorized=True)==(selected,journal)
            assert s.next_intent(parent,a,epoch,1)==(selected,journal[0])
            assert executor.execute_head(parent,a,epoch,1)=={"status":"disabled"}
            with patch.object(executor,"pilot_enabled",return_value=True),patch.object(executor,"available",return_value=True),patch.object(executor.media,"execute_effect",return_value=False) as media:
                assert executor.execute_head(parent,a,epoch,1)["status"]=="unconfirmed"
                media.assert_called_once_with(frappe.local.site,phone,parent,selected,journal[0],activation_authorized=False)
                assert s.locked(parent,a)[2]==journal
                media.return_value=True
                assert executor.execute_head(parent,a,epoch,1)=={"status":"confirmed","revision":1,"pending":1,"phase":"selected"}
                selected,remaining=s.locked(parent,a)[1:]
                assert remaining==journal[1:]
                assert s.next_intent(parent,a,epoch,1)==(selected,None)
                media.reset_mock()
                assert executor.execute_head(parent,a,epoch,1)["status"]=="authorization_required"
                media.assert_not_called()
                assert executor.execute_head(parent,a,epoch,1,authorize=lambda *args:True)=={"status":"confirmed","revision":1,"pending":0,"phase":"active"}
                media.assert_called_once_with(frappe.local.site,phone,parent,selected,remaining[0],activation_authorized=True)
            active,rows=s.locked(parent,a)[1:]
            assert active.active=="whatsapp" and active.phase=="active" and not rows
            closing,rows=s.stage(parent,a,epoch,1,"close")
            assert closing.phase=="closing" and closing.revision==2 and not closing.active
            assert s.acknowledge(parent,a,epoch,1,remaining[0]["id"],confirmed=True,authorized=True)==(closing,rows)
            closing,rows=s.acknowledge(parent,a,epoch,2,rows[0]["id"],confirmed=True)
            closed,rows=s.acknowledge(parent,a,epoch,2,rows[0]["id"],confirmed=True)
            assert closed.phase=="closed" and not rows
            print("Exact parent scope, single winner, ordered isolation/activation, stale revision denial and close PASS")
            parent=names[1]
            state,_=s.begin(parent,a,account,2,7,**flags)
            state,rows=s.stage(parent,a,state.epoch,0,"select","system",state.system,**proof)
            state,rows=s.acknowledge(parent,a,state.epoch,1,rows[0]["id"],confirmed=True)
            frappe.db.set_value(e.DOCTYPE,name,{"call_requested":0,"revision":3})
            deny(lambda:s.next_intent(parent,a,state.epoch,1,authorized=True))
            deny(lambda:s.acknowledge(parent,a,state.epoch,1,rows[0]["id"],confirmed=True,authorized=True))
            closing,rows=s.stage(parent,a,state.epoch,1,"close")
            assert closing.phase=="closing"
            deny(lambda:s.begin(names[2],a,account,2,7,**flags))
            closing,rows=s.acknowledge(parent,a,closing.epoch,closing.revision,rows[0]["id"],confirmed=True)
            closing,rows=s.acknowledge(parent,a,closing.epoch,closing.revision,rows[0]["id"],confirmed=True)
            assert closing.phase=="closed"
            frappe.db.set_value(e.DOCTYPE,name,{"call_requested":1,"revision":4})
            parent=names[2]
            state,_=s.begin(parent,a,account,4,7,**flags)
            if provider.ready():
                from onechat.calling.outbound_events import Event
                with patch.object(provider,"enabled",return_value=True):
                    key=provider.reserve(parent,a,state.epoch)
                frappe.db.set_value(provider.DOCTYPE,key,{"status":"Unknown"})
                event=Event("wacid."+tag,"ended","12025550101",key)
                assert provider.route(account,phone,event,business_id="wrong")
                assert frappe.db.get_value(provider.DOCTYPE,key,"status")=="Unknown"
                assert provider.route(account,phone,Event(event.call_id,"ended","12025550102",key),business_id=waba)
                assert frappe.db.get_value(provider.DOCTYPE,key,"status")=="Unknown"
                assert provider.route(account,phone,event,business_id=waba)
                leg=frappe.get_doc(provider.DOCTYPE,key)
                assert leg.status=="Closed" and leg.terminate_confirmed
                assert leg.provider_id==event.call_id
                assert provider.route(account,phone,Event(event.call_id,"accepted","12025550101",key),business_id=waba)
                assert frappe.db.get_value(provider.DOCTYPE,key,"status")=="Closed"
                print("Synthetic late signed-provider event scope, terminal binding and monotonic closure PASS")
            state,rows=s.stage(parent,a,state.epoch,0,"select","system",state.system,**proof)
            with patch.object(s.time,"time",return_value=state.expires):
                expired,head=s.next_intent(parent,a,state.epoch,1,authorized=True)
                assert expired.phase=="closing" and head["op"]=="close"
                assert s.acknowledge(parent,a,state.epoch,1,rows[1]["id"],confirmed=True,authorized=True)[0]==expired
            print("Revoked consent prevents activation; expired selection supersedes pending activation PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("All synthetic race rows rolled back PASS")
