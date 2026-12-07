"""Isolated Frappe DB, mocked Meta/media: reverse mixed admission and worker fences."""
import secrets
from unittest.mock import patch
import frappe
from frappe.utils import now_datetime,add_to_date
from check_isolated_security_site import SITE,fixture_agents,insert
from check_mixed_switch_site import deny
from check_outbound_attempt_site import OFFER
from onechat.calling import mixed_switch as m,agent,reservations as r,ledger,outbound_attempts as out
from onechat.calling.outbound_events import Event
from onechat.calling.internal_signal_policy import claim_digest
from onechat.inbox import visibility

PERMISSION={"messaging_product":"whatsapp","permission":{"status":"permanent"},"actions":[{"action_name":"start_call","can_perform_action":True}]}
def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User") and m.reverse_ready()
    tables=("User","OneChat User","OneChat Account","OneChat Contact",ledger.CALL,out.DOCTYPE)
    counts={dt:frappe.db.count(dt) for dt in tables}
    tag="reverse-"+secrets.token_hex(6);source=secrets.token_hex(32)
    keys=[secrets.token_hex(16) for _ in range(6)]
    token=secrets.token_hex(32);wrong=secrets.token_hex(32)
    phone="123456789";now=now_datetime()
    states={source:{"caller":"connected","agent":"connected","held":False,"outbound":False}}
    effects=[]
    for key in keys:states[key]={"caller":"new","agent":"connected","held":True,"outbound":True,"outbound_answered":False}
    def media(doc,op,*args):
        effects.append((doc.name,op))
        state=states[doc.name]
        if op=="status":return dict(state)
        if op in ("agent_offer","outbound_offer"):return {"sdp":OFFER}
        if op=="outbound_answer":state["outbound_answered"]=True
        if op=="hold":state["held"]=True
        if op in ("resume","outbound_enable"):state["held"]=False
        return {"ok":True}
    try:
        fixture_agents()
        a,b,c=visibility.app_users()[:3]
        account=insert("OneChat Account",tag+"-account",account_name=tag,status="Active",channel="WhatsApp",phone_id=phone,url="https://graph.facebook.com",
            voice_enabled=1,voice_outbound=1,voice_mixed_call=1,voice_reservation=1)
        contacts=[insert("OneChat Contact",tag+"-contact-"+str(i),contact_name="Fixture "+str(i),channel="WhatsApp",whatsapp_account=account,wa_number=str(15550001234+i),disable=0) for i in range(3)]
        insert(ledger.CALL,source,call_key=source,account=account,call_id=tag+"-incoming",phone_id=phone,peer="15550001234",contact=contacts[0],
            status="Connected",agent=a,agent_device_digest=claim_digest(token),agent_seen_at=now,provider_accepted=1,prepared=1,started_at=now)
        frappe.local.onechat_visibility_mode=visibility.ALL;frappe.local.onechat_account_teams={}
        with patch.object(ledger,"control",side_effect=media),patch.object(agent,"control",side_effect=media),patch.object(out,"media",side_effect=media),patch.object(out,"capabilities",return_value=True),patch.object(agent,"send"),patch.object(agent,"close_media"),patch.object(frappe,"publish_realtime"),patch.object(frappe,"enqueue"):
            frappe.set_user(a)
            k=keys[0]
            deny(lambda:out.reserve(contacts[1],k,token,source))
            assert agent.command(source,"hold",token)["status"]=="Held"
            deny(lambda:out.reserve(contacts[1],k,wrong,source))
            deny(lambda:out.reserve(contacts[0],k,token,source))
            states[source]["held"]=False
            deny(lambda:out.reserve(contacts[1],k,token,source))
            states[source]["held"]=True
            row=out.reserve(contacts[1],k,token,source)
            assert row["status"]=="Reserved" and "held_inbound" not in row
            assert frappe.db.get_value(out.DOCTYPE,k,"held_inbound")==source
            assert out.reserve(contacts[1],k,token,source)["name"]==k
            deny(lambda:out.reserve(contacts[1],k,token))
            deny(lambda:agent.command(source,"resume",token))
            deny(lambda:out.reserve(contacts[2],keys[1],token,source))
            states[source]["held"]=False
            assert out.prepare(k,token,OFFER)["call"]["status"]=="Failed"
            states[source]["held"]=True
            print("Reverse reservation, identity, duplicate/third-leg guards and preparation revalidation PASS")
            k=keys[1]
            out.reserve(contacts[1],k,token,source);out.prepare(k,token,OFFER)
            states[source]["held"]=False
            assert out.dial(k,token)["status"]=="Failed"
            states[source]["held"]=True
            k=keys[2]
            out.reserve(contacts[1],k,token,source);out.prepare(k,token,OFFER);out.dial(k,token)
            # Simulate loss of the held media after the fresh permission GET.
            def permission_then_lost(*args,**kw):
                states[source]["held"]=False
                return PERMISSION
            with patch.object(frappe.db,"commit") as commit,patch("onechat.whatsapp.accounts.graph",side_effect=permission_then_lost) as graph:
                out.dispatch(k)
                assert graph.call_count==1 and graph.call_args.kwargs["method"]=="GET"
                commit.assert_not_called()
            assert out.status(k,token)["status"]=="Failed"
            states[source]["held"]=True
            print("No provider POST if original hold lost at dial or after permission GET PASS")
            k=keys[3]
            out.reserve(contacts[1],k,token,source);out.prepare(k,token,OFFER);out.dial(k,token)
            provider="wacid."+tag+"-3"
            with patch.object(frappe.db,"commit") as commit,patch("onechat.whatsapp.accounts.graph",side_effect=[PERMISSION,{"messaging_product":"whatsapp","calls":[{"id":provider}]}]) as graph:
                out.dispatch(k);out.dispatch(k)
                assert graph.call_count==2 and commit.call_count==1
            out.record(account,phone,Event(provider,"answer","15550001235",k,OFFER))
            out.record(account,phone,Event(provider,"accepted","15550001235"))
            states[k]["caller"]="connected"
            assert out.status(k,token)["media_ready"] is True
            assert states[source]["held"] and not states[k]["held"]
            deny(lambda:agent.command(source,"resume",token))
            assert out.command(k,token,"hold")["status"]=="Held"
            assert agent.command(source,"resume",token)["status"]=="Connected"
            deny(lambda:out.command(k,token,"resume"))
            assert agent.command(source,"hold",token)["status"]=="Held"
            assert out.command(k,token,"resume")["status"]=="Connected"
            out.record(account,phone,Event(provider,"ended","15550001235"))
            assert out.status(k,token)["status"]=="Completed"
            assert agent.command(source,"resume",token)["status"]=="Connected"
            print("Real reverse admission, one-shot dispatch, callback activation, bidirectional swap and independent hangup PASS")
            assert agent.command(source,"hold",token)["status"]=="Held"
            k=keys[4]
            out.reserve(contacts[2],k,token,source);out.prepare(k,token,OFFER);out.dial(k,token)
            provider="wacid."+tag+"-4"
            with patch.object(frappe.db,"commit"),patch("onechat.whatsapp.accounts.graph",side_effect=[PERMISSION,{"messaging_product":"whatsapp","calls":[{"id":provider}]}]):out.dispatch(k)
            out.record(account,phone,Event(provider,"answer","15550001236",k,OFFER));out.record(account,phone,Event(provider,"accepted","15550001236"))
            states[k]["caller"]="connected"
            assert agent.command(source,"hangup",token)["status"]=="Completed"
            assert out.status(k,token)["media_ready"] is True
            out.record(account,phone,Event(provider,"ended","15550001236"))
            assert out.status(k,token)["status"]=="Completed"
            assert r.capacity_conflict(a,"",now_datetime()) is None
            print("Original hangup after provider dispatch does not kill independently accepted outbound call PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("All reverse mixed fixtures rolled back PASS")
