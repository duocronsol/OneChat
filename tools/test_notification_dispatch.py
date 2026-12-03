"""Isolated notification regression tests (no network or database writes)."""
import json
import pathlib
import sys
import types
import unittest
from unittest.mock import MagicMock, patch

ROOT=pathlib.Path(__file__).resolve().parents[1]
for name, path in {"onechat":"onechat","onechat.utils":"onechat/utils","onechat.inbox":"onechat/inbox","onechat.workspace":"onechat/workspace"}.items():
    m=types.ModuleType(name);m.__path__=[str(ROOT/path)];sys.modules[name]=m
    if "." in name:
        parent,child=name.rsplit(".",1);setattr(sys.modules[parent],child,m)
frappe=types.ModuleType("frappe")
frappe._=lambda s:s
frappe._dict=dict
frappe.whitelist=lambda *a,**k:lambda f:f
frappe.enqueue=MagicMock()
frappe.safe_eval=MagicMock(return_value=True)
frappe.get_doc=MagicMock()
frappe.flags=types.SimpleNamespace(integration_request=MagicMock())
frappe.flags.integration_request.json.return_value={"messages":[{"id":"accepted"}]}
frappe.msgprint=MagicMock()
sys.modules["frappe"]=frappe
def module(name,**attrs):
    m=types.ModuleType(name);m.__dict__.update(attrs);sys.modules[name]=m
    return m
module("frappe.utils",add_to_date=MagicMock(),datetime=__import__("datetime"),nowdate=MagicMock())
module("frappe.utils.safe_exec",get_safe_globals=lambda:{})
module("frappe.desk.form.utils",get_pdf_link=MagicMock())
module("frappe.integrations.utils",make_post_request=MagicMock(return_value={"messages":[{"id":"accepted"}]}))
module("frappe.model.document",Document=object)
module("onechat.inbox.consent",is_opted_out=MagicMock(return_value=False))
module("onechat.workspace.session",require_admin=MagicMock())
sys.modules["onechat.utils"].get_whatsapp_account=MagicMock()
from onechat.utils.notification_text import plain_text,recipients,has_parameters,render_parameters
from onechat.utils.notification_dispatch import enqueue_plain,deliver_plain
from onechat.onechat.doctype.whatsapp_notification import whatsapp_notification as notification

class Flags(dict):
    def __setattr__(self,key,value):self[key]=value
    def __getattr__(self,key):return self.get(key)

class TestNotification(unittest.TestCase):
    def test_html(self):
        self.assertEqual(plain_text("Subject: A<br><br><div>Line &amp; tax</div><script>hidden</script>"),"Subject: A\n\nLine & tax")
        self.assertEqual(plain_text("Amount < 100 and 5 > 2"),"Amount < 100 and 5 > 2")
    def test_numbers(self):
        self.assertEqual(recipients(["+1 555-123-4567","15551234567","invalid"]),["15551234567"])
    def test_after_commit_and_dedup(self):
        r=MagicMock(disabled=False,condition="");r.name="rule"
        r.render_plain_message.return_value=(["15551234567"],"invoice")
        d=MagicMock();d.flags=Flags();d.get.return_value="revision"
        frappe.enqueue.reset_mock()
        enqueue_plain(r,d,"after_insert");enqueue_plain(r,d,"after_insert")
        frappe.enqueue.assert_called_once_with("onechat.utils.notification_dispatch.deliver_plain",queue="short",timeout=180,enqueue_after_commit=True,rule_name="rule",numbers=["15551234567"],body="invoice")
        r.notify_text.assert_not_called()
        d.get.return_value="next"
        enqueue_plain(r,d,"after_insert")
        self.assertEqual(frappe.enqueue.call_count,2)
    def test_condition_and_disabled(self):
        r=MagicMock(disabled=False,condition="condition")
        d=MagicMock();d.flags=Flags()
        frappe.enqueue.reset_mock()
        with patch.object(frappe,"safe_eval",return_value=False):enqueue_plain(r,d,"after_insert")
        r.disabled=True;enqueue_plain(r,d,"after_insert")
        frappe.enqueue.assert_not_called()
    def test_worker_rule_check_and_dedupe(self):
        r=MagicMock(disabled=False,send_plain_message=True)
        with patch.object(frappe,"get_doc",return_value=r):
            deliver_plain("rule",["+15551234567","15551234567"],"text")
            r.notify_text.assert_called_once_with("15551234567","text")
            r.disabled=True;deliver_plain("rule",["15551234567"],"text")
            self.assertEqual(r.notify_text.call_count,1)
    def test_provider_accepted_record_does_not_resend(self):
        rule=notification.WhatsAppNotification()
        rule.disabled=False;rule.name="rule"
        rule.sending_account=lambda phone:None
        account=MagicMock();account.url="https://example.invalid";account.version="v1";account.phone_id="test";account.name="account"
        message=MagicMock();message.flags=Flags()
        log=MagicMock()
        with patch.object(notification,"get_whatsapp_account",return_value=account),patch.object(notification,"make_post_request",return_value={"messages":[{"id":"accepted"}]}) as send,patch.object(frappe,"get_doc",side_effect=[message,log]) as get:
            rule.notify_text("15551234567","Invoice<br>details")
            send.assert_called_once()
            self.assertEqual(json.loads(send.call_args.kwargs["data"])["text"]["body"],"Invoice\ndetails")
            self.assertTrue(message.flags.skip_send)
            message.save.assert_called_once_with(ignore_permissions=True)
            self.assertEqual(get.call_args_list[0].args[0]["message_id"],"accepted")
    def test_scheduler_ignores_doc_event_even_with_stale_frequency(self):
        rule=notification.WhatsAppNotification()
        rule.disabled=False;rule.notification_type="DocType Event"
        rule.send_plain_message=True;rule.condition=""
        rule.send_plain_message_to_numbers=MagicMock()
        rule.send_scheduled_message()
        rule.send_plain_message_to_numbers.assert_not_called()
        rule.notification_type="Scheduler Event"
        rule.send_scheduled_message()
        rule.send_plain_message_to_numbers.assert_called_once_with()
        rule.disabled=True
        rule.send_scheduled_message()
        self.assertEqual(rule.send_plain_message_to_numbers.call_count,1)
    def test_scheduler_query_requires_explicit_scheduler_type(self):
        import runpy
        module("frappe.core.doctype.server_script.server_script_utils",EVENT_MAP={})
        namespace=runpy.run_path(str(ROOT/"onechat/utils/__init__.py"))
        with patch.object(frappe,"get_list",return_value=[],create=True) as query:
            namespace["trigger_whatsapp_notifications"]("All")
            query.assert_called_once_with("WhatsApp Notification",filters={"event_frequency":"All","notification_type":"Scheduler Event","disabled":0})
    def test_single_pass_parameter_rendering(self):
        self.assertEqual(render_parameters("{{ 1 }} {{3}} {{2}}",["SECO","Details",85]),"SECO 85 Details")
        self.assertEqual(render_parameters("{{1}} {{2}}",["{{2}}","actual"]),"{{2}} actual")
        self.assertTrue(has_parameters(render_parameters("{{1}} {{4}}",[None])))
        self.assertFalse(has_parameters(render_parameters("{{1}}",[0])))
    def test_unresolved_notification_never_reaches_provider(self):
        rule=notification.WhatsAppNotification()
        rule.disabled=False
        rule.log_unresolved_parameters=MagicMock()
        with patch.object(notification,"get_whatsapp_account") as account,patch.object(notification,"make_post_request") as send:
            rule.notify_text("15551234567","Invoice {{ 1 }}")
            account.assert_not_called()
            send.assert_not_called()
            rule.log_unresolved_parameters.assert_called_once()
    def test_missing_document_context_blocks_raw_template(self):
        rule=notification.WhatsAppNotification()
        rule.mobile_numbers="15551234567";rule.field_name=None
        rule.message_body="Hi {{1}}";rule.fields=[]
        rule.log_unresolved_parameters=MagicMock()
        self.assertEqual(rule.render_plain_message(),([], ""))
        rule.log_unresolved_parameters.assert_called_once()
        rule.message_body="Static update"
        self.assertEqual(rule.render_plain_message(),(["15551234567"],"Static update"))
    def test_schema_import_never_queries_notification_metadata(self):
        import runpy
        module("frappe.core.doctype.server_script.server_script_utils",EVENT_MAP={"before_insert":"Before Insert"})
        namespace=runpy.run_path(str(ROOT/"onechat/utils/__init__.py"))
        with patch.object(frappe,"flags",Flags(in_import=True)),patch.object(frappe,"get_all",create=True) as query:
            namespace["run_server_script_for_doc_event"](types.SimpleNamespace(doctype="DocType"),"before_insert")
            query.assert_not_called()

if __name__=="__main__":unittest.main()
