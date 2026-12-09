"""Permission regression on disposable database only; all fixtures rollback."""
import secrets
from unittest.mock import patch
import frappe
from frappe.utils import now_datetime,add_to_date
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.calling import analytics,internal_sessions as sessions,ledger
from onechat.collaboration import threads,activity,keys
from onechat.inbox import visibility

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User")
    counts={dt:frappe.db.count(dt) for dt in ("User","OneChat User","OneChat Account","OneChat Contact",ledger.CALL,sessions.DOCTYPE,*threads.TABLES)}
    tag="analytics-"+secrets.token_hex(8)
    try:
        fixture_agents()
        a,b,c=visibility.app_users()[:3]
        now=now_datetime()
        account=insert("OneChat Account",tag,account_name=tag,status="Active",channel="WhatsApp",phone_id="111111111111111",business_id="333333333333333",display_phone_number="+12025550199",url="https://graph.facebook.com",version="v23.0",voice_enabled=1)
        contact=insert("OneChat Contact",tag+"-contact",contact_name="Fixture",channel="WhatsApp",whatsapp_account=account,disable=0)
        frappe.local.onechat_visibility_mode=visibility.ALL;frappe.local.onechat_account_teams={}
        frappe.set_user(a)
        thread=threads.get_or_create_dm(a,b)
        name=secrets.token_hex(32)
        row=frappe.get_doc(dict(doctype=sessions.DOCTYPE,session_key=name,thread=thread,transport="Internal",caller=a,callee=b,caller_extension="1001",callee_extension="1002",status="Completed",connected_at=now,ended_at=add_to_date(now,seconds=60)))
        row.insert(ignore_permissions=True)
        activity.project_call(row)
        name2=ledger.call_key(account,tag)
        insert(ledger.CALL,name2,call_key=name2,account=account,call_id=tag,phone_id="111111111111111",peer="12025550188",contact=contact,status="Completed",prepared=1,provider_accepted=1,agent=a,started_at=now,accepted_at=now,first_agent_at=now,ended_at=add_to_date(now,seconds=60))
        with patch.object(analytics.numbers,"hidden",return_value=[]):
            result=analytics.summary(7)
            assert result["transports"]["Internal"]["total"]==1
            assert result["transports"]["Inbound"]["total"]==1
            assert result["total"]["total"]==2
            assert name not in str(result) and name2 not in str(result) and contact not in str(result)
            pages=[]
            cursor=None
            for _ in range(10):
                page=analytics.period_page(7,cursor)
                pages.append(page)
                cursor=page["continuation"]
                if not cursor:break
            assert not cursor
            assert sum(page["summary"]["total"] for page in pages)==2
            assert all(name not in str(page) and name2 not in str(page) and contact not in str(page) for page in pages)
            print("Real DB paginated full-period ACL projection PASS")
            frappe.set_user(c)
            assert analytics.summary(7)["transports"]["Internal"]["total"]==0
            frappe.set_user(b)
            assert analytics.summary(7)["transports"]["Internal"]["total"]==1
            ident=threads.identity(b)
            frappe.db.set_value(threads.MEMBER,keys.member_key(thread,ident),"joined_seq",999)
            assert analytics.summary(7)["transports"]["Internal"]["total"]==0
            frappe.set_user(a)
            with patch.object(analytics.numbers,"hidden",return_value=[account]):
                assert analytics.summary(7)["transports"]["Inbound"]["total"]==0
        print("Real DB aggregate, internal participant and membership cutoff, hidden-account exclusion and sanitized projection PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("Analytics fixture rollback PASS")
