"""Disposable real-schema regression for strict chat/alert ownership."""
import secrets
from unittest.mock import patch
import frappe
from frappe.utils import now_datetime
from check_isolated_security_site import SITE, fixture_agents, insert
from onechat.inbox import visibility as v, conversations as inbox, followups, reply_reminders
from onechat.workspace import notifications as n, push_policy
from onechat.calling import agent

def run():
    assert frappe.local.site==SITE
    assert frappe.session.user=="Administrator" and not frappe.db.count("OneChat User")
    fixture_agents()
    a,b,c=v.app_users()[:3]
    tag="assignment-"+secrets.token_hex(8)
    def doc(dt,suffix,**fields):return insert(dt,tag+suffix,**fields)
    try:
        team=doc("OneChat Team","-team",team_name=tag)
        for i,user in enumerate((a,b)):
            doc(v.MEMBER,"-member"+str(i),parent=team,parenttype="OneChat Team",parentfield="members",user=user,idx=i+1)
        own=doc(v.CONTACT,"-own",contact_name=tag,assigned_to=a,team=team,disable=0,channel="WhatsApp",conversation_status="Open")
        other=doc(v.CONTACT,"-other",contact_name=tag,assigned_to=b,team=team,disable=0,channel="WhatsApp",conversation_status="Open")
        pool=doc(v.CONTACT,"-pool",contact_name=tag,team=team,disable=0,channel="WhatsApp",conversation_status="Open")
        msg=doc("OneChat Message","-msg",whatsapp_contact=own,whatsapp_account="synthetic-account",type="Incoming",content_type="text",message=tag,creation=now_datetime())
        note=doc("OneChat Note","-note",reference_doctype=v.CONTACT,reference_docname=own,content=tag)
        for i,(dt,name) in enumerate(((v.CONTACT,own),(v.CONTACT,other),(v.CONTACT,pool),("OneChat Message",msg),("OneChat Note",note))):
            doc("Notification Log","-log"+str(i),for_user=a,subject=tag,document_type=dt,document_name=name,type="Alert",read=0)
        # Native and API lists, not a frontend-only filter.
        frappe.set_user(a);frappe.local.onechat_visibility_mode=v.OWN
        assert {r.name for r in inbox.conversations(search=tag)}=={own}
        assert set(frappe.get_list(v.CONTACT,filters={"name":["in",[own,other,pool]]},pluck="name"))=={own}
        assert v.can_alert(own) and not v.can_alert(other) and not v.can_alert(pool)
        assert v.recipient(own,a) and not v.recipient(other,a) and not v.recipient(pool,a)
        from onechat.api.v1 import new_contact
        created=new_contact({"doctype":v.CONTACT,"contact_name":tag+" created","mobile_no":"12025550199"})
        assert created.assigned_to==a and v.recipient(created.name,a)
        # It is not permitted to claim an existing contact through this API.
        assert not v.recipient(other,a)
        for target in (other,pool):
            try:inbox.messages(target)
            except frappe.PermissionError:pass
            else:raise AssertionError("Unauthorized chat")
        # Alerts are independent of alternate visibility modes.
        frappe.local.onechat_visibility_mode=v.ALL
        assert v.recipient(other,a) and v.recipient(pool,a)
        assert not v.can_alert(other) and not v.can_alert(pool)
        with patch.object(n,"stored",return_value={"feed_scope":"all"}):
            rows=n.feed()["items"]
            names={r.document_name for r in rows if r.subject==tag}
            assert names=={own,msg,note},names
            assert n.unread_count()==3
        with patch.object(frappe,"publish_realtime") as emit:
            assert not followups.alert(b,own,"reminder",tag)
            assert not followups.alert(a,pool,"reminder",tag)
            emit.assert_not_called()
            assert followups.alert(a,own,"reminder",tag)
        with patch.object(push_policy,"permitted",return_value={"my_messages":True,"all_messages":True,"new_chat":True}),patch.object(push_policy,"shown",return_value=True):
            assert push_policy.eligible("message",msg,a)
            assert not push_policy.eligible("message",msg,b)
            assert not push_policy.eligible("message",msg,"Administrator")
        frappe.set_user("Administrator")
        assert all(v.recipient(x,"Administrator") for x in (own,other,pool))
        assert not v.assigned_recipient(own,"Administrator")
        frappe.db.set_value(v.CONTACT,own,"assigned_to",b)
        frappe.set_user(a)
        assert not v.can_alert(own)
        with patch.object(n,"stored",return_value={"feed_scope":"all"}):
            assert not any(r.subject==tag for r in n.feed()["items"])
        print("strict list/direct API, supervisor oversight, notification feed, push, reassignment PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert not frappe.db.count("OneChat User")
    print("All assignment fixtures rolled back PASS")
