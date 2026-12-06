"""Disposable Frappe schema/ACL/transaction test, no provider or real media I/O."""
import secrets
from unittest.mock import patch
import frappe
from frappe.utils import add_to_date,now_datetime
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.calling import outbound_attempts as o,reservations,call_presence
from onechat.calling.outbound_events import Event
from onechat.inbox import visibility

OFFER="v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=fingerprint:sha-256 AA\r\na=candidate:1 1 UDP 1 127.0.0.1 9 typ host\r\n"
ANSWER=OFFER
def deny(fn):
    try:fn()
    except frappe.PermissionError:return
    raise AssertionError("Expected denial")

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User") and o.ready()
    tables=("User","Has Role","OneChat User","OneChat Account","OneChat Contact",o.DOCTYPE)
    counts={dt:frappe.db.count(dt) for dt in tables}
    tag="fixture-"+secrets.token_hex(8)
    key1,key2,key3=[secrets.token_hex(16) for _ in range(3)]
    token1,token2,token3=[secrets.token_hex(32) for _ in range(3)]
    phone="123456789";n1="15550001234";n2="15550001235"
    state={"agent":"connected","caller":"new","outbound":True,"held":True,"outbound_answered":False}
    effects=[]
    def media(doc,op,sdp=None):
        effects.append((doc.name,op))
        if op in ("outbound_offer","agent_offer"):return {"sdp":OFFER}
        if op=="status":return dict(state)
        if op=="outbound_answer":state["outbound_answered"]=True;return {"ok":True}
        if op=="outbound_enable":state["held"]=False;return {"ok":True}
        if op=="hold":state["held"]=True;return {"ok":True}
        return {"ok":True}
    try:
        fixture_agents()
        a,b,c=visibility.app_users()[:3]
        account=insert("OneChat Account",tag+"-account",account_name=tag,status="Active",channel="WhatsApp",phone_id=phone,url="https://graph.facebook.com",voice_enabled=1,voice_outbound=1)
        contact1=insert("OneChat Contact",tag+"-contact1",contact_name="One",channel="WhatsApp",whatsapp_account=account,wa_number=n1,disable=0)
        contact2=insert("OneChat Contact",tag+"-contact2",contact_name="Two",channel="WhatsApp",whatsapp_account=account,wa_number=n2,disable=0)
        frappe.local.onechat_visibility_mode=visibility.ALL
        frappe.local.onechat_account_teams={}
        with patch.object(o,"capabilities",return_value=True),patch.object(o,"media",side_effect=media),patch.object(frappe,"enqueue"):
            frappe.set_user(a)
            assert o.reserve(contact1,key1,token1)["status"]=="Reserved"
            assert o.reserve(contact1,key1,token1)["name"]==key1
            deny(lambda:o.reserve(contact1,key1,token2))
            deny(lambda:o.status(key1,token2))
            assert reservations.capacity_conflict(a,"",now_datetime())=="active"
            assert reservations.capacity_conflict(b,"",now_datetime()) is None
            assert call_presence.busy_states()[a]=="Connecting"
            frappe.set_user(b)
            deny(lambda:o.status(key1,token1))
            assert o.reserve(contact2,key2,token2)["status"]=="Reserved"
            assert o.hangup(key2,token2)["status"]=="Completed"
            assert reservations.capacity_conflict(b,"",now_datetime()) is None
            frappe.set_user(a)
            assert o.prepare(key1,token1,OFFER)["sdp"]==ANSWER
            assert o.dial(key1,token1)["status"]=="Queued"
            assert o.dial(key1,token1)["status"]=="Queued"
            print("Real attempt schema, device authorization, two-agent capacity and idempotent queue PASS")
            # Mock only commit and provider transport. Real DB row mutation and
            # locking reads remain in same disposable transaction.
            with patch.object(frappe.db,"commit") as commit,patch("onechat.whatsapp.accounts.graph") as graph:
                graph.side_effect=[{"messaging_product":"whatsapp","permission":{"status":"permanent"},"actions":[{"action_name":"start_call","can_perform_action":True}]},{"messaging_product":"whatsapp","calls":[{"id":"wacid.fixture1"}]}]
                o.dispatch(key1);o.dispatch(key1)
                assert commit.call_count==1 and graph.call_count==2
                assert graph.call_args.args[1]==phone+"/calls"
                assert graph.call_args.kwargs["payload"]["biz_opaque_callback_data"]==key1
            assert o.status(key1,token1)["status"]=="Dialing"
            o.record("other",phone,Event("wacid.fixture1","answer",n1,key1,ANSWER))
            o.record(account,phone,Event("wacid.fixture1","answer",n2,key1,ANSWER))
            assert not frappe.get_doc(o.DOCTYPE,key1).answer_applied
            o.record(account,phone,Event("wacid.fixture1","answer",n1,key1,ANSWER))
            assert o.status(key1,token1)["media_ready"] is False
            o.record(account,phone,Event("wacid.fixture1","accepted",n1))
            assert o.status(key1,token1)["media_ready"] is False
            state["caller"]="connected"
            assert o.status(key1,token1)["media_ready"] is True
            assert o.status(key1,token1)["status"]=="Connected"
            o.record(account,phone,Event("wacid.fixture1","ringing",n1))
            assert o.status(key1,token1)["status"]=="Connected"
            assert call_presence.busy_states()[a]=="On call"
            from onechat.calling import outbound_history as history
            assert o.command(key1,token1,"hold")["status"]=="Held"
            assert o.status(key1,token1)["media_ready"] is False
            assert o.status(key1,token1)["status"]=="Held"
            assert call_presence.busy_states()[a]=="On hold"
            assert reservations.capacity_conflict(a,"",now_datetime())=="active"
            assert [r["name"] for r in history.rows(contact1)]==[key1]
            frappe.set_user(b)
            assert history.rows(contact1)==[]
            deny(lambda:o.command(key1,token1,"resume"))
            frappe.set_user(a)
            assert o.command(key1,token1,"resume")["media_ready"] is True
            assert o.status(key1,token1)["status"]=="Connected"
            print("Real held call state, ownership, presence and resume gate PASS")

            o.record(account,phone,Event("wacid.fixture1","ended",n1))
            assert o.status(key1,token1)["status"]=="Completed"
            assert reservations.capacity_conflict(a,"",now_datetime()) is None
            o.record(account,phone,Event("wacid.fixture1","answer",n1,key1,ANSWER))
            assert o.status(key1,token1)["status"]=="Completed"
            frappe.set_user(b)
            assert [r["name"] for r in history.rows(contact1)]==[key1]
            assert history.rows(contact2)==[]
            assert [r["name"] for r in history.history(contact=contact1)["rows"]]==[key1]
            assert history.history(contact=contact2)["rows"]==[]
            frappe.set_user(a)
            print("Real finished-call projection and paged history, no false preflight completion PASS")
            print("Committed one-shot provider claim, callback identity, readiness gate, monotonic terminal state PASS")
            # A timeout after a provider write is ambiguous; no automatic replay.
            state.update(agent="connected",caller="new",held=True,outbound_answered=False)
            assert o.reserve(contact1,key3,token3)["status"]=="Reserved"
            o.prepare(key3,token3,OFFER);o.dial(key3,token3)
            with patch.object(frappe.db,"commit"),patch("onechat.whatsapp.accounts.graph") as graph:
                graph.side_effect=[{"messaging_product":"whatsapp","permission":{"status":"permanent"},"actions":[{"action_name":"start_call","can_perform_action":True}]},TimeoutError()]
                o.dispatch(key3);o.dispatch(key3)
                assert graph.call_count==2
            assert o.status(key3,token3)["status"]=="Unknown"
            o.record(account,phone,Event("wacid.fixture3","answer",n1,key3,ANSWER))
            assert frappe.get_doc(o.DOCTYPE,key3).provider_id=="wacid.fixture3"
            assert o.status(key3,token3)["status"]=="Unknown"
            with patch("onechat.calling.meta.send",return_value=True) as send:
                o.cleanup(key3);o.cleanup(key3)
                send.assert_called_once()
            assert o.status(key3,token3)["status"]=="Expired"
            print("Uncertain send not replayed, late provider ID correlated and terminated PASS")
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("All outbound fixture rows rolled back PASS")
