"""Disposable site, synthetic signed envelopes. No network calls."""
import hashlib,hmac,json,secrets
from unittest.mock import patch
import frappe
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.collaboration import dm_sync as d,endpoint_registry as e,threads as t,activity,mirror_delivery as m,mirror_transport as x
from onechat.inbox import visibility
from onechat.collaboration import mirror_worker as worker, mirror_window as windows, mirror_release as release, api
from frappe.utils import now_datetime,add_to_date

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User")
    tables=(m.DOCTYPE,d.DOCTYPE,e.DOCTYPE,"OneChat Account",t.THREAD,t.MEMBER,t.ACTIVITY,"OneChat User","User")
    counts={dt:frappe.db.count(dt) for dt in tables}
    tag="mirror-transaction-"+secrets.token_hex(8)
    secret=secrets.token_hex(32)
    try:
        fixture_agents()
        a,b,c=visibility.app_users()[:3]
        account=insert("OneChat Account",tag,account_name=tag,status="Active",channel="WhatsApp",phone_id="111111111111111",business_id="333333333333333",url="https://graph.facebook.com",version="v23.0")
        for user,number in ((a,"+12025550101"),(b,"+12025550102")):
            frappe.set_user(user)
            e.request_registration(account,number,0,1)
            frappe.db.set_value(e.DOCTYPE,e.key(user,account),{"state":"Verified","proof_business_id":"333333333333333"})
        frappe.set_user(a)
        thread=t.get_or_create_dm(a,b)
        d.change(thread,"consent",0,account)
        frappe.set_user(b);d.change(thread,"consent",1,account)
        frappe.set_user(a)
        nonce=secrets.token_hex(16)
        old=activity.post(thread,a,"Closed gate",nonce)["name"]
        assert not frappe.db.count(m.DOCTYPE,{"activity":old})
        cls=type(frappe.get_doc(e.ACCOUNT,account))
        def envelope(message=None,status=None,business="333333333333333",phone="111111111111111",key=secret):
            value={"metadata":{"phone_number_id":phone}}
            if message is not None:value["messages"]=[message]
            if status is not None:value["statuses"]=[status]
            raw=json.dumps({"object":"whatsapp_business_account","entry":[{"id":business,"changes":[{"field":"messages","value":value}]}]}).encode()
            signature="sha256="+hmac.new(key.encode(),raw,hashlib.sha256).hexdigest()
            return x.ingest_signed(raw,signature)
        assert envelope({"id":"wamid.off","type":"text"})==[]
        with patch.object(x,"enabled",return_value=True),patch.object(cls,"get_password",return_value=secret),patch.object(release,"boundary",return_value=add_to_date(now_datetime(),minutes=-1)),patch.object(worker,"queue"):
            assert activity.post(thread,a,"Closed gate",nonce)["name"]==old
            assert not frappe.db.count(m.DOCTYPE,{"activity":old})
            nonce2=secrets.token_hex(16)
            msg=activity.post(thread,a,"New message",nonce2)["name"]
            assert activity.post(thread,a,"New message",nonce2)["name"]==msg
            ids=frappe.get_all(m.DOCTYPE,filters={"activity":msg},fields=["name","recipient"])
            assert len(ids)==2
            assert worker.preflight(ids[0].name)=="window_closed"
            with patch.object(windows,"open_window",return_value=True):
                assert worker.preflight(ids[0].name)=="ready"
            assert next(r for r in api.timeline(thread)["rows"] if r["name"]==msg)["mirror_delivery"]=={"Planned":2}
            frappe.set_user(b)
            assert next(r for r in api.timeline(thread)["rows"] if r["name"]==msg)["mirror_delivery"]=={"Planned":1}
            frappe.set_user(a)
            # Prove insertion and enqueue roll back together.
            frappe.db.savepoint("mirror_atomic")
            transient=activity.post(thread,a,"Rolled back",secrets.token_hex(16))["name"]
            assert frappe.db.count(m.DOCTYPE,{"activity":transient})==2
            frappe.db.rollback(save_point="mirror_atomic")
            assert not frappe.db.exists(t.ACTIVITY,transient)
            assert not frappe.db.count(m.DOCTYPE,{"activity":transient})
            recipient=next(r.name for r in ids if frappe.db.get_value(t.IDENTITY,r.recipient,"user")==b)
            assert m.finish(recipient,m.claim(recipient),outcome="Submitted",provider_id="wamid.quote")
            reply={"id":"wamid.reply","from":"12025550102","type":"text","text":{"body":"Reply from WhatsApp"},"context":{"id":"wamid.quote"}}
            for invalid in ({"key":"wrong-secret"},{"business":"other"}):
                try:envelope(reply,**invalid)
                except frappe.PermissionError:pass
                else:raise AssertionError("Account mismatch accepted")
            assert envelope(reply,phone="other")==[]
            assert envelope(dict(reply,**{"from":"12025550101"}))==["blocked"]
            assert envelope(dict(reply,context={}))==["unrelated"]
            assert envelope(dict(reply,context={"id":"ordinary"}))==["unrelated"]
            assert envelope(dict(reply,context={"id":"wamid.quote","forwarded":True}))==["blocked"]
            assert envelope(dict(reply,type="image"))==["blocked"]
            # Exercise the same filter used by the live webhook, with one
            # known mirror event and one ordinary customer event.
            ordinary={"id":"wamid.ordinary","from":"12025550103","type":"text","text":{"body":"Ordinary"}}
            value={"metadata":{"phone_number_id":"111111111111111"},"messages":[reply,ordinary]}
            raw=json.dumps({"object":"whatsapp_business_account","entry":[{"id":"333333333333333","changes":[{"field":"messages","value":value}]}]}).encode()
            signature="sha256="+hmac.new(secret.encode(),raw,hashlib.sha256).hexdigest()
            filtered,outcomes=x.process_change(value,"333333333333333",raw,signature)
            assert filtered["messages"]==[ordinary] and outcomes==["accepted","unrelated"]
            assert value["messages"]==[reply,ordinary]
            assert envelope(reply)==["duplicate"]
            assert envelope(reply)==["duplicate"]
            rid=x.inbound_key(account,reply["id"])
            r=frappe.get_doc(t.ACTIVITY,rid)
            assert r.thread==thread and r.reply_to==msg and r.body=='"Reply from WhatsApp"'
            assert frappe.db.get_value(t.IDENTITY,r.actor_identity,"user")==b
            deliveries=frappe.get_all(m.DOCTYPE,filters={"activity":rid},fields=["recipient"])
            assert len(deliveries)==1 and frappe.db.get_value(t.IDENTITY,deliveries[0].recipient,"user")==a
            assert envelope(status={"id":"wamid.quote","status":"read"})==["receipt"]
            assert envelope(status={"id":"wamid.quote","status":"sent"})==["receipt"]
            assert frappe.db.get_value(m.DOCTYPE,recipient,"state")=="Read"
            assert next(r for r in api.timeline(thread)["rows"] if r["name"]==msg)["mirror_delivery"]=={"Planned":1,"Read":1}
            frappe.set_user(b)
            assert next(r for r in api.timeline(thread)["rows"] if r["name"]==msg)["mirror_delivery"]=={"Read":1}
            frappe.set_user(a)
            d.change(thread,"disable",2)
            assert envelope(dict(reply,id="wamid.late"))==["blocked"]
            assert not frappe.db.exists(t.ACTIVITY,x.inbound_key(account,"wamid.late"))
            print("closed gate, atomic enqueue, no backlog, signed reply, dedupe, no echo, receipt and revoked quote PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("synthetic mirror transaction rows rolled back PASS")
