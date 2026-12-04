"""Candidate native-field, notification-feed and lifecycle checks; rollback only."""
from copy import deepcopy
import json
from pathlib import Path
import secrets
import sys
from unittest.mock import patch

import frappe
from onechat.inbox import conversations as inbox, visibility as v, service
from onechat.workspace import notifications, session
from onechat.collaboration import threads as t
from onechat.onechat.doctype.onechat_user.onechat_user import invalidate_agent_access
from onechat.onechat.doctype.onechat_team.onechat_team import OneChatTeam

CONTACT = v.CONTACT
CHILD = "OneChat Contact Account"
PRIVATE = ("last_message", "last_message_at", "last_message_type", "unread_count", "accounts")


def candidate_metadata():
    """Isolated metadata overlay, not a real site schema/permissions migration."""
    original = frappe.get_meta
    root = Path(__file__).resolve().parents[1] / "onechat/onechat/doctype"
    metas = {}
    for dt in (CONTACT, CHILD):
        slug = dt.lower().replace(" ", "_")
        data = json.loads((root / slug / (slug + ".json")).read_text())
        meta = deepcopy(original(dt))
        for field in data["fields"]:
            if field.get("permlevel"):
                meta.get_field(field["fieldname"]).permlevel = field["permlevel"]
        for perm in data["permissions"]:
            if perm.get("permlevel"):
                meta.append("permissions", perm)
        metas[dt] = meta

    def get_meta(dt, *args, **kwargs):
        return metas[dt] if isinstance(dt, str) and dt in metas else original(dt, *args, **kwargs)

    return patch.object(frappe, "get_meta", side_effect=get_meta)


def run():
    assert frappe.session.user == "Administrator"
    tag = "B111-native-" + secrets.token_hex(8)
    users = [u for u in v.app_users() if t.registered(u) and not session.is_admin(u)]
    assert len(users) >= 2
    a, b = users[:2]
    tables = (CONTACT, CHILD, "Notification Log")
    before = {dt: frappe.db.count(dt) for dt in tables}

    def insert(dt, suffix, **fields):
        doc = frappe.get_doc({"doctype": dt, **fields})
        doc.name = tag + suffix
        doc.db_insert()
        return doc.name

    try:
        contact = insert(CONTACT, "-visible", contact_name=tag, assigned_to=a, channel="WhatsApp",
                         last_message=tag, unread_count=3, disable=0)
        other = insert(CONTACT, "-hidden", contact_name=tag, assigned_to=b, channel="WhatsApp", disable=0)
        insert(CHILD, "-history", parent=contact, parenttype=CONTACT, parentfield="accounts",
               idx=1, account=tag+"-account", last_message=tag, unread_count=3)
        visible_log = insert("Notification Log", "-visible-log", for_user=a,
                             document_type=CONTACT, document_name=contact, subject=tag, read=0)
        hidden_log = insert("Notification Log", "-hidden-log", for_user=a,
                            document_type=CONTACT, document_name=other, subject=tag, read=0)
        frappe.set_user(a)
        frappe.local.onechat_visibility_mode = v.TEAM
        assert v.recipient(contact, a) and not v.recipient(other, a)
        with candidate_metadata():
            doc = frappe.get_doc(CONTACT, contact)
            doc.check_permission("read")
            doc.apply_fieldlevel_read_permissions()
            assert not any(doc.get(field) for field in PRIVATE), "native document exposed raw fields"
            from frappe.model import get_permitted_fields
            assert not set(PRIVATE) & set(get_permitted_fields(CONTACT))
            assert not {"account","last_message","unread_count"} & set(get_permitted_fields(CHILD, parenttype=CONTACT))
            rows = frappe.get_list(CONTACT, filters={"name":contact}, fields=["name","last_message","unread_count"])
            assert rows and rows[0].name == contact and not {"last_message","unread_count"} & set(rows[0])
            # Application projection still has its own authorization.
            assert inbox.conversation(contact)["name"] == contact
        print("native_contact_fields_and_child_permission_projection PASS")

        filters = {"for_user":a,"name":["in",[visible_log,hidden_log]],"read":0}
        rows = notifications.authorized_query(filters,["name"],limit_page_length=0).run(as_dict=True)
        assert {row.name for row in rows} == {visible_log}
        total = notifications.authorized_query(filters,[{"COUNT":"*", "as":"total"}],order_by="",limit_page_length=0).run(as_dict=True)
        assert int(total[0].total) == 1
        print("notification_feed_and_count_current_access PASS")

        actual_get_all = frappe.get_all
        def overdue_only(dt, *args, **kwargs):
            if dt == CONTACT and isinstance(kwargs.get("filters"),dict) and "sla_due_at" in kwargs["filters"]:
                return [frappe._dict(name=other, contact_name=tag, assigned_to=a)]
            return actual_get_all(dt,*args,**kwargs)
        with patch.object(frappe,"get_all",side_effect=overdue_only), patch.object(frappe,"publish_realtime") as emit, patch.object(inbox,"publish"):
            service.check_overdue()
            emit.assert_not_called()
        print("sla_alert_rechecks_recipient PASS")

        real_get_value = frappe.db.get_value
        def disabled(dt, *args, **kwargs):
            if dt == "OneChat User" and len(args)>=2 and args[0]=={"user":a} and args[1]=="enabled":
                return 0
            return real_get_value(dt,*args,**kwargs)
        with patch.object(frappe.db,"get_value",side_effect=disabled), patch.object(frappe,"get_roles",return_value=["System Manager"]):
            assert not session.can_use_app(a)
            assert v.message_query(a)=="1=0" and v.note_query(a)=="1=0"
            try:
                session.require_admin()
            except frappe.PermissionError:
                pass
            else:
                raise AssertionError("Disabled OneChat administrator admitted")
        with patch.object(frappe,"publish_realtime") as emit:
            invalidate_agent_access(a)
            assert {x.args[0] for x in emit.call_args_list} == {"onechat_access_changed","onechat_internal_access_changed","onechat_agent_access_changed"}
            assert all(x.kwargs.get("user")==a and x.kwargs.get("after_commit") and x.args[1]=={} for x in emit.call_args_list)
        print("disabled_agent_admin_and_targeted_revocation PASS")
        with patch.object(v,"invalidate_access") as invalidate:
            OneChatTeam._invalidate_access()
            invalidate.assert_called_once_with()
        print("native_team_access_invalidation PASS")
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in before.items())
    print("synthetic_fixtures_rolled_back PASS")


if __name__ == "__main__":
    frappe.init(site=sys.argv[1],sites_path=sys.argv[2])
    frappe.connect()
    frappe.set_user("Administrator")
    try:
        run()
    finally:
        frappe.db.rollback()
        frappe.destroy()
