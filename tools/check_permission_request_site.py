"""Disposable site: native message and permission-reply tests, no Meta writes."""
import secrets
import frappe
from unittest.mock import patch
from frappe.utils import now_datetime,add_to_date
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.calling import permission_request as p,outbound_preflight as preflight
from onechat.inbox import visibility
from onechat.onechat.doctype.onechat_message.onechat_message import OneChatMessage

def deny(fn):
    try:fn()
    except frappe.PermissionError:return
    raise AssertionError("expected access denial")

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User")
    tag="permission-fixture-"+secrets.token_hex(5)
    phone="123456789";number="15550001234";business="987654321"
    cache=frappe.cache();keys=[]
    tables=("User","OneChat User","OneChat Account","OneChat Contact","OneChat Contact Account","OneChat Message")
    counts={dt:frappe.db.count(dt) for dt in tables}
    try:
        fixture_agents()
        a,b,c=visibility.app_users()[:3]
        account=insert("OneChat Account",tag+"-account",account_name=tag,status="Active",channel="WhatsApp",phone_id=phone,business_id=business,url="https://graph.facebook.com",voice_enabled=1,voice_outbound=1)
        contact=insert("OneChat Contact",tag+"-contact",contact_name="Fixture",channel="WhatsApp",whatsapp_account=account,wa_number=number,disable=0,opted_out=0)
        frappe.local.onechat_visibility_mode=visibility.ALL
        frappe.local.onechat_account_teams={}
        frappe.set_user(a)
        deny(lambda:p.scope(contact))
        frappe.set_user("Administrator")
        window=insert("OneChat Contact Account",tag+"-window",parent=contact,parenttype="OneChat Contact",parentfield="accounts",idx=1,account=account,last_incoming_at=now_datetime())
        frappe.set_user(a)
        account_doc,_=p.scope(contact)
        cooldown=cache.make_key(p.key(account_doc,number));keys.append(cooldown)
        assert p.request_available(contact)
        # Document hook only: provider network is fully mocked, actual
        # DocType validation and message insertion execute on isolated DB.
        sent=[]
        def notify(doc,payload):
            sent.append(payload)
            doc.message_id="wamid."+tag
        with patch.object(preflight,"check",return_value={"can_request":True,"can_call":False}),patch.object(OneChatMessage,"notify",notify),patch.object(frappe,"enqueue"):
            result=p.send(contact,"May we call?","SEND")
            assert result["status"]=="sent",result
            assert len(sent)==1 and sent[0]["to"]==number
            assert sent[0]["interactive"]==p.payload("May we call?")
            assert frappe.get_doc("OneChat Message",result["reference"]).message_id=="wamid."+tag
            assert not p.request_available(contact)
            frappe.set_user(b)
            assert p.send(contact,"May we call?","SEND")=={"status":"cooldown"}
            assert len(sent)==1
        print("Real exact-account free-form message, DocType hook, cross-agent cooldown PASS")
        # A forged standalone message cannot bypass request authorization.
        row=frappe.get_doc({"doctype":"OneChat Message","type":"Outgoing","content_type":"interactive","whatsapp_account":account,"reference_doctype":"OneChat Contact","reference_name":contact,"to":number,"message":"May we call?"})
        row.flags.onechat_permission_request=True
        deny(lambda:p.validate_message(row))
        frappe.set_user("Administrator")
        frappe.db.set_value("OneChat Contact",contact,"opted_out",1)
        frappe.set_user(a)
        deny(lambda:p.scope(contact))
        frappe.set_user("Administrator")
        frappe.db.set_value("OneChat Contact",contact,"opted_out",0)
        frappe.db.set_value("OneChat Contact Account",window,"last_incoming_at",add_to_date(now_datetime(),days=-2))
        frappe.set_user(a)
        deny(lambda:p.scope(contact))
        print("Real opt-out, service-window and direct document bypass denial PASS")
        msg={"id":"wamid."+tag+"-reply","from":number,"interactive":{"type":"call_permission_reply","call_permission_reply":{"response":"accept","response_source":"user_action","is_permanent":True}}}
        import hashlib
        dedupe=cache.make_key("onechat:call-permission-reply:"+hashlib.sha256((account+"\n"+msg["id"]).encode()).hexdigest())
        keys.append(dedupe)
        frappe.set_user("Administrator")
        with patch("onechat.calling.meta.verify_account_signature",return_value=False),patch.object(frappe,"publish_realtime") as publish:
            p.consume_reply(msg,phone,business,b"test","fake")
            publish.assert_not_called()
        with patch("onechat.calling.meta.verify_account_signature",return_value=True),patch.object(frappe,"publish_realtime") as publish:
            p.consume_reply(msg,phone,"other",b"test","fake")
            publish.assert_not_called()
            p.consume_reply(msg,phone,business,b"test","fake")
            assert publish.call_count==3,publish.call_count
            for call in publish.call_args_list:
                assert call.args==("onechat_call_permission_changed",{})
                assert call.kwargs["after_commit"] is True
            p.consume_reply(msg,phone,business,b"test","fake")
            assert publish.call_count==3
        print("Permission reply exact WABA/signature, deduplication and scoped invalidation PASS")
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
        for key in keys:cache.delete(key)
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("All synthetic permission fixtures rolled back PASS")
