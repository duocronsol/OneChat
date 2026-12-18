"""Disposable DB tests for independent issue data model. No provider calls."""
import secrets
from unittest.mock import patch
import frappe
from frappe.utils import now_datetime,add_to_date
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.inbox import issue_store as s,issue_migration,visibility

def deny(fn):
    try:fn()
    except frappe.PermissionError:return
    raise AssertionError("Expected permission denial")

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User")
    counts={dt:frappe.db.count(dt) for dt in ("User","OneChat User",s.CONTACT,s.ISSUE,s.MESSAGE,"OneChat Account","OneChat Issue Choice")}
    try:
        fixture_agents();a,b,c=visibility.app_users()[:3]
        tag="issue-"+secrets.token_hex(8);account=insert("OneChat Account",tag+"-account",account_name=tag,status="Active",channel="WhatsApp",phone_id=tag)
        contact=insert(s.CONTACT,tag,contact_name="Synthetic customer",whatsapp_account=account,
            channel="WhatsApp",disable=0,assigned_to=a)
        other=insert(s.CONTACT,tag+"-other",contact_name="Other customer",whatsapp_account=account,
            channel="WhatsApp",disable=0,assigned_to=c)
        with patch.object(s.numbers,"hidden",return_value=[]),patch.object(s.accounts,"blocked",return_value=set()),patch.object(frappe,"publish_realtime"):
            billing=s.create(contact,account,"Billing issue",assigned_to=a)
            support=s.create(contact,account,"Technical support",assigned_to=b)
            foreign=s.create(other,account,"Other",assigned_to=c)
            deny(lambda:s.create(contact,account,"Foreign link",previous=foreign.name))
            def incoming(suffix,reply=None,created=None,scope=contact,acct=account):
                return insert(s.MESSAGE,tag+suffix,whatsapp_contact=scope,whatsapp_account=acct,type="Incoming",
                    content_type="text",message="Synthetic "+suffix,message_id=tag+suffix,
                    is_reply=int(bool(reply)),reply_to_message_id=reply,
                    issue_route_state="Unrouted",creation=created or now_datetime())
            m1=incoming("-billing");m2=incoming("-support");m3=incoming("-ambiguous")
            assert s.route_message(m1,explicit=billing.name)["issue"]==billing.name
            assert s.route_message(m2,explicit=support.name)["issue"]==support.name
            assert s.route_message(m3)["action"]=="select"
            assert s.route_message(m3,explicit=foreign.name)["action"]=="hold"
            assert not frappe.db.get_value(s.MESSAGE,m3,"issue_conversation")
            from onechat.inbox import issue_selector as selector
            menu=selector.offer(contact,account,m3)
            assert menu["state"]=="ready" and len(menu["choices"])==3
            token=next(x["id"] for x in menu["choices"] if x["description"].endswith(" · Technical support"))
            deny(lambda:selector.consume(other,account,token))
            assert selector.consume(contact,account,token)["issue"]==support.name
            deny(lambda:selector.consume(contact,account,token))
            deny(lambda:selector.consume(contact,account,menu["choices"][-1]["id"]))
            quote=incoming("-quote",reply=m1)
            assert s.route_message(quote)["issue"]==billing.name
            assert s.route_message(quote)["reason"]=="already_linked"
            assert frappe.db.get_value(s.ISSUE,billing.name,"issue_unread_count")==2
            assert {r["name"] for r in s.list_issues(a)}=={billing.name}
            assert {r["name"] for r in s.list_issues(b)}=={support.name}
            assert len(s.list_issues("Administrator"))==3
            assert {r.name for r in s.message_rows(billing.name,a)}=={m1,quote}
            assert {r.name for r in s.message_rows(support.name,b)}=={m2,m3}
            deny(lambda:s.message_rows(billing.name,b))
            deny(lambda:s.read(support.name,a))
            deny(lambda:s.set_owner(billing.name,b,b))
            from onechat.inbox import issue_workspace as api
            latest=frappe.db.get_value(s.MESSAGE, {"issue_conversation":billing.name}, "name", order_by="creation desc,name desc")
            sibling_count=frappe.db.get_value(s.ISSUE,support.name,"issue_unread_count")
            from onechat.inbox import reply_reminders
            assert {r.issue for r in reply_reminders.pending_issues(a)}=={billing.name}
            assert {r.issue for r in reply_reminders.pending_issues(b)}=={support.name}
            assert api.mark_read(billing.name,latest) is False
            assert frappe.db.get_value(s.ISSUE,billing.name,"issue_unread_count")==2
            assert api.mark_read(billing.name,latest,supervisor_confirm=1) is True
            assert frappe.db.get_value(s.ISSUE,billing.name,"issue_unread_count")==0
            assert frappe.db.get_value(s.ISSUE,support.name,"issue_unread_count")==sibling_count
            assert not reply_reminders.pending_issues(a)
            assert {r.issue for r in reply_reminders.pending_issues(b)}=={support.name}
            fresh=incoming("-after-read")
            assert s.route_message(fresh,explicit=billing.name)["issue"]==billing.name
            assert {r.issue for r in reply_reminders.pending_issues(a)}=={billing.name}
            latest=frappe.db.get_value(s.MESSAGE,{"issue_conversation":billing.name},"name",order_by="creation desc,name desc")
            assert api.mark_read(billing.name,latest,supervisor_confirm=1)
            assert not reply_reminders.pending_issues(a)
            assert {r.issue for r in reply_reminders.pending_issues(b)}=={support.name}
            label=insert("OneChat Label", tag+"-label", label_name=tag, color="gray")
            frappe.set_user(b)
            assert api.set_labels(support.name,[label])["conversation"]["labels"]==[label]
            assert {r["name"] for r in api.list_issues(status="All",label=label)["rows"]}=={support.name}
            assert {r.name for r in api.search_messages(support.name,"Synthetic")}=={m2,m3}
            deny(lambda:api.search_messages(billing.name,"Synthetic"))
            frappe.set_user("Administrator")
            assert not s.project(s.read(billing.name,"Administrator"),"Administrator")["labels"]
            print("Owner-specific unread, supervisor explicit confirmation, scoped search and labels PASS")
            assert s.allowed(s.read(billing.name,a),a,alert=True)
            assert not s.allowed(s.read(billing.name,"Administrator"),"Administrator",alert=True)
            s.resolve(billing.name,a)
            assert frappe.db.get_value(s.ISSUE,billing.name,"status")=="Resolved"
            assert frappe.db.get_value(s.ISSUE,support.name,"status")=="Open"
            follow=incoming("-followup",reply=m1)
            result=s.route_message(follow)
            assert result["action"]=="create"
            next_issue=result["issue"]
            assert frappe.db.get_value(s.ISSUE,next_issue,"previous_conversation")==billing.name
            assert not frappe.db.get_value(s.ISSUE,next_issue,"assigned_to")
            deny(lambda:s.read(next_issue,a))
            s.set_owner(next_issue,"Administrator",b)
            assert s.read(next_issue,b).assigned_to==b
            assert s.project(s.read(next_issue,b),b)["previous_conversation"] is None
            deny(lambda:s.split(support.name,b,"Invalid split",[m1]))
            s.update_subject(support.name,b,"Support follow-up")
            split=s.split(support.name,b,"Separate support issue",[m3])
            assert {r.name for r in s.message_rows(split,b)}=={m3}
            assert {r.name for r in s.message_rows(support.name,b)}=={m2}
            deny(lambda:s.message_rows(split,a))
            s.set_owner(support.name,b,c)
            deny(lambda:s.message_rows(support.name,b))
            assert {r.name for r in s.message_rows(support.name,c)}=={m2}
            assert frappe.db.get_value(s.CONTACT,contact,"assigned_to")==a
            frappe.db.set_value(s.ISSUE,billing.name,"issue_access_state","Review")
            deny(lambda:s.read(billing.name,a))
            assert s.read(billing.name,"Administrator").issue_access_state=="Review"
            print("Independent owners, exact quote, ambiguous hold, scoped history, notifications, resolve, linked followup, reassignment and review fence PASS")
            # Separate synthetic legacy issue with bounded historical interval.
            start=add_to_date(now_datetime(),days=-10);end=add_to_date(start,hours=2)
            legacy=insert(s.ISSUE,tag+"-legacy",contact=other,whatsapp_account=account,status="Resolved",
                opened_at=start,resolved_at=end,assigned_to=c,issue_access_state="Legacy")
            old=incoming("-old",created=add_to_date(start,minutes=20),scope=other)
            orphan=incoming("-orphan",created=add_to_date(start,days=-1),scope=other)
            assert not frappe.conf.get("maintenance_mode")
            deny(issue_migration.stage_legacy)
            first=issue_migration._stage()
            assert frappe.db.get_value(s.MESSAGE,old,"issue_conversation")==legacy
            assert frappe.db.get_value(s.MESSAGE,old,"issue_route_state")=="Review"
            assert frappe.db.get_value(s.MESSAGE,orphan,"issue_route_state")=="Review"
            assert not frappe.db.get_value(s.MESSAGE,orphan,"issue_conversation")
            assert frappe.db.get_value(s.ISSUE,legacy,"issue_access_state")=="Review"
            deny(lambda:s.read(legacy,c))
            assert not s.message_rows(legacy,"Administrator")
            issue_migration._stage()
            assert frappe.db.get_value(s.MESSAGE,old,"issue_conversation")==legacy
            assert frappe.db.get_value(s.MESSAGE,m2,"issue_route_state")=="Linked"
            print("Legacy stage preserves existing linked messages, retains ambiguous history, denies inferred ownership and is idempotent PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("All issue foundation fixtures rolled back PASS")
