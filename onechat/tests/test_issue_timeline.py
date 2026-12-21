"""Issue timeline and note action scope regression coverage."""
from unittest.mock import patch, Mock
import json
import frappe
from onechat.tests.compat import UnitTestCase
from onechat.inbox import issue_activity as activity, issue_store as store, issue_workspace as api, conversations


class TestIssueTimeline(UnitTestCase):
    def row(self, **kw):
        return frappe._dict(dict(name="I", contact="C", whatsapp_account="A", status="Open",
            issue_access_state="Verified", assigned_to="old", team="T", opened_at="2026-12-20 09:00:00") | kw)

    def test_assignment_recorded_once_with_exact_issue_scope(self):
        with patch.object(frappe.db,"set_value") as write,patch.object(activity,"record") as record:
            activity.change_locked(self.row(),{"assigned_to":"new","team":"T"},actor="admin")
        write.assert_called_once_with(store.ISSUE,"I",{"assigned_to":"new"},update_modified=False)
        record.assert_called_once()
        self.assertEqual(record.call_args.args[1:],("assigned_to","old","new"))
        self.assertEqual(record.call_args.kwargs["actor"],"admin")

    def test_event_version_carries_exact_scope_and_actor(self):
        doc=Mock()
        with patch.object(frappe,"get_doc",return_value=doc) as create:
            activity.record(self.row(),"assigned_to","old","new",actor="admin",source="flow_error_handover")
        value=create.call_args.args[0]
        self.assertEqual((value["ref_doctype"],value["docname"]),(store.ISSUE,"I"))
        event=json.loads(value["data"])["onechat_issue_activity"]
        self.assertEqual((event["contact"],event["account"],event["actor"]),("C","A","admin"))
        self.assertEqual(event["source"],"flow_error_handover")
        with patch.object(activity,"person",side_effect=lambda x:x):
            item={"name":"V","creation":"2026-12-20 10:00:00","data":value["data"]}
            self.assertEqual(activity.project_version(item,self.row())["source"],"flow_error_handover")
            event.pop("source")
            item["data"]=json.dumps({"onechat_issue_activity":event})
            self.assertIsNone(activity.project_version(item,self.row())["source"])
            event["source"]="untrusted"
            item["data"]=json.dumps({"onechat_issue_activity":event})
            self.assertIsNone(activity.project_version(item,self.row())["source"])
        doc.insert.assert_called_once_with(ignore_permissions=True)

    def test_foreign_account_version_rejected(self):
        item={"name":"V","creation":"2026-12-20 10:00:00","data":json.dumps({"onechat_issue_activity":{
            "action":"assigned_to","contact":"C","account":"OTHER","new":"agent"}})}
        self.assertIsNone(activity.project_version(item,self.row()))

    def test_unassigned_reader_cannot_load_any_sources(self):
        with patch.object(store,"allowed",return_value=False),patch.object(activity,"source") as source:
            with self.assertRaises(frappe.PermissionError):
                activity.page(self.row(),"other",40)
        source.assert_not_called()

    def test_page_merges_notes_activity_calls_and_messages(self):
        def source(doctype,filters,fields,kind,cursor,limit):
            self.assertEqual(filters.get("issue_conversation", filters.get("docname")),"I")
            if kind=="message":
                self.assertEqual(filters["whatsapp_account"],"A")
                return [{"kind":kind,"name":"M","creation":"2026-12-20 10:00:00"}]
            if kind=="note":
                self.assertEqual(filters["reference_docname"],"C")
                return [{"kind":kind,"name":"N","creation":"2026-12-20 11:00:00","owner":"old","content":"<p>private</p>"}]
            if kind=="activity":
                return [{"kind":kind,"name":"V","creation":"2026-12-20 12:00:00","data":json.dumps({"onechat_issue_activity":{
                    "action":"status","contact":"C","account":"A","new":"Pending","actor":"old"}})}]
            return []
        with (patch.object(store,"allowed",return_value=True),
              patch.object(activity.session,"can_read",return_value=True),
              patch.object(activity.session,"can",return_value=True),
              patch.object(activity,"person",side_effect=lambda x:x),
              patch.object(activity,"source",side_effect=source),
              patch.object(store,"message_rows",return_value=[{"name":"M"}]) as messages):
            result=activity.page(self.row(),"old",4,calls=[{"name":"CALL","creation":"2026-12-20 13:00:00","status":"Completed"}])
        self.assertEqual([x["kind"] for x in result["entries"]],["call","activity","note"])
        self.assertEqual(result["entries"][-1]["text"],"private")
        self.assertNotIn("content",result["entries"][-1])
        self.assertTrue(result["has_more"])
        self.assertEqual(result["cursor"]["name"],"M")
        messages.assert_called_once_with("I","old",limit=4,names=["M"])

    def test_keyset_tied_date_has_second_query(self):
        stamp=frappe.utils.get_datetime("2026-12-20 12:00:00")
        with patch.object(frappe,"get_all",side_effect=[[{"name":"B","creation":stamp}],[]]) as query:
            items=activity.source(store.MESSAGE,{"issue_conversation":"I"},["name","creation"],"message",(stamp,"message","C"),3)
        self.assertEqual(items[0]["kind"],"message")
        self.assertEqual(query.call_args_list[0].kwargs["filters"]["name"],["<","C"])
        self.assertEqual(query.call_args_list[1].kwargs["filters"]["creation"],["<",stamp])

    def test_scoped_note_hook_never_uses_contact_room(self):
        doc=frappe._dict(issue_conversation="I",reference_doctype=store.CONTACT,reference_docname="C")
        with patch.object(frappe.db,"get_value",return_value=frappe._dict(contact="C",issue_access_state="Verified")),patch("onechat.inbox.issue_events.publish") as publish,patch.object(conversations,"publish_note") as legacy:
            conversations.note_saved(doc)
            conversations.note_deleted(doc)
        self.assertEqual(publish.call_count,2)
        legacy.assert_not_called()

    def test_note_edit_id_must_belong_to_exact_issue(self):
        with (patch.object(api,"guard",return_value="old"),patch.object(store,"read",return_value=self.row()),
              patch.object(store,"lock_contact"),patch.object(api.session,"require"),
              patch.object(frappe.db,"get_value",return_value=None) as read,patch.object(frappe,"get_doc") as get):
            with self.assertRaises(frappe.PermissionError):
                api.edit_note("I","OTHER","text")
        self.assertEqual(read.call_args.args[1]["issue_conversation"],"I")
        get.assert_not_called()

    def test_search_notes_are_exact_issue_and_permission_scoped(self):
        with (patch.object(api,"guard",return_value="old"),patch.object(store,"read",return_value=self.row()),
              patch.object(api.session,"require_read"),patch.object(api.session,"can_read",return_value=True),
              patch.object(frappe,"get_all",side_effect=[[],[frappe._dict(name="N",creation="2026-12-20",content="<p>private</p>")]]) as query):
            result=api.search_messages("I","private")
        self.assertEqual(result[0]["type"],"Internal note")
        self.assertEqual(result[0]["message"],"private")
        self.assertEqual(query.call_args_list[1].kwargs["filters"]["issue_conversation"],"I")
        self.assertEqual(query.call_args_list[1].kwargs["filters"]["reference_docname"],"C")
