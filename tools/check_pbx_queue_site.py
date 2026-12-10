"""Disposable schema checks, synthetic records only, no media or provider I/O."""
from unittest.mock import patch
import secrets
import frappe
from frappe.utils import now_datetime,add_to_date
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.calling import queue_redirect as q,agent,extensions,ledger,reservations
from onechat.inbox import visibility

def deny(fn):
    try:fn()
    except frappe.PermissionError:return
    raise AssertionError("Expected permission denial")

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User") and q.ready()
    tables=("User","Has Role","OneChat User","OneChat Account","OneChat Contact","OneChat Voice Call","OneChat Extension","OneChat Team","OneChat Team Member")
    counts={dt:frappe.db.count(dt) for dt in tables}
    tag="fixture-"+secrets.token_hex(8)
    name=secrets.token_hex(32)
    try:
        fixture_agents()
        a,b,c=visibility.app_users()[:3]
        account=insert("OneChat Account",tag+"-account",account_name=tag,status="Active",channel="WhatsApp",phone_id="fixture-phone",voice_enabled=1)
        contact=insert("OneChat Contact",tag+"-contact",contact_name=tag,channel="WhatsApp",whatsapp_account=account,disable=0)
        team=insert("OneChat Team",tag+"-team",team_name=tag)
        insert("OneChat Team Member",tag+"-member",parent=team,parenttype="OneChat Team",parentfield="members",idx=1,user=c)
        frappe.local.onechat_visibility_mode=visibility.OWN
        frappe.local.onechat_account_teams={}
        now=now_datetime()
        deadline=add_to_date(now,seconds=110)
        insert(ledger.CALL,name,call_key=name,account=account,call_id=tag,phone_id="fixture-phone",peer="fixture",contact=contact,status="Queued",prepared=1,provider_accepted=1,queue_user=a,queue_since=now,started_at=now,answer_deadline=deadline,queue_source="IVR",assign_on_connect=1)
        with patch("onechat.calling.notify.incoming") as notify,patch.object(frappe,"publish_realtime"):
            frappe.set_user(a)
            assert agent.visible(frappe.get_doc(ledger.CALL,name))
            assert not visibility.can_see(contact,a)
            assert not agent.public(frappe.get_doc(ledger.CALL,name))["contact"]
            from onechat.calling import history
            deny(lambda:history.journey(name))
            from onechat.inbox import conversations
            deny(lambda:conversations.messages(contact))
            assert not agent.visible(frappe.get_doc(ledger.CALL,name),b)
            assert b in [r["user"] for r in q.choices(name)["agents"]]
            assert any(r["name"]==name and r["can_redirect"] for r in agent.calls()["rows"])
            assert q.redirect(name,"agent",b)=={"ok":True}
            assert not any(r["name"]==name for r in agent.calls()["rows"])
            deny(lambda:q.redirect(name,"agent",c))
            frappe.set_user(b)
            assert a not in [r["user"] for r in q.choices(name)["agents"]]
            assert team in q.choices(name)["teams"]
            assert q.redirect(name,"team",team)=={"ok":True}
            doc=frappe.get_doc(ledger.CALL,name)
            assert doc.queue_team==team and not doc.queue_user
            assert str(doc.answer_deadline)==str(deadline) and str(doc.queue_since)==str(now)
            assert doc.queue_source=="IVR" and not doc.assign_on_connect
            assert len(q.audit(doc))==2 and not reservations.eligible_for_transfer(doc,a) and not reservations.eligible_for_transfer(doc,b)
            assert "queue_redirect_log" not in agent.public(doc)
            assert notify.call_count==2
            frappe.set_user(c)
            assert agent.visible(doc) and reservations.eligible_for_transfer(doc,c)
            assert not agent.public(doc)["contact"]
            assert not visibility.can_see(contact,c)
            deny(lambda:q.redirect(name,"agent",a))
            print("Real queue ACL, agent and team redirect, deadline/audit, stale claimant denial PASS")
            frappe.set_user("Administrator")
            number=extensions.assign(a)
            assert extensions.external_target(number) is None
            assert extensions.set_external_dialable(a,1)["external_dialable"]
            assert extensions.external_target(number)==a
            frappe.set_user(b)
            deny(lambda:extensions.set_external_dialable(a,0))
            frappe.set_user("Administrator")
            assert not extensions.set_external_dialable(a,0)["external_dialable"]
            assert extensions.external_target(number) is None
            print("Real extension opt-in and admin enforcement PASS")
            # Two separate customers share one business line. Capacity is
            # measured per agent, never per account.
            second=secrets.token_hex(32)
            other_contact=insert("OneChat Contact",tag+"-second-contact",contact_name=tag+"-other",channel="WhatsApp",whatsapp_account=account,disable=0)
            insert(ledger.CALL,second,call_key=second,account=account,call_id=tag+"-second",phone_id="fixture-phone",peer="fixture-other",contact=other_contact,status="Queued",prepared=1,provider_accepted=1,queue_user=b,queue_since=now,started_at=now,answer_deadline=deadline,queue_source="IVR")
            frappe.db.set_value(ledger.CALL,name,{"status":"Connected","agent":a,"queue_team":None,"queue_user":None})
            assert reservations.capacity_conflict(a,second,now)=="active"
            assert reservations.capacity_conflict(b,second,now) is None
            frappe.set_user(b)
            assert any(r["name"]==second and r["can_answer"] for r in agent.calls()["rows"])
            with patch.object(reservations,"required",return_value=True):
                lease=reservations.reserve(second)
                assert lease["required"] and lease["seconds"]>0
                assert reservations.active_owner(frappe.get_doc(ledger.CALL,second),now)==b
                assert frappe.get_doc(ledger.CALL,name).status=="Connected"
                reservations.cancel(second,lease["token"])
            assert reservations.capacity_conflict(b,second,now) is None
            print("Same business account: independent agents, connected first call, reservable second call PASS")
            # Connected customer A is transferred directly from agent A to C;
            # customer B is unchanged, and only the new target sees the offer.
            frappe.set_user(a)
            assert c in [r["user"] for r in agent.transfer_destinations(name)["agents"]]
            with patch.object(agent,"control",return_value={"ok":True}) as media:
                deny(lambda:agent.transfer(name,target_user=a))
                media.assert_not_called()
                assert agent.transfer(name,target_user=c)=={"ok":True}
                assert media.call_count==1 and media.call_args.args[1]=="detach_agent"
                assert not agent.visible(frappe.get_doc(ledger.CALL,name))
                assert frappe.get_doc(ledger.CALL,second).queue_user==b
                frappe.set_user(c)
                doc=frappe.get_doc(ledger.CALL,name)
                assert doc.status=="Queued" and doc.queue_user==c and not doc.agent and doc.last_transfer_agent==a
                assert any(r["name"]==name and r["can_answer"] for r in agent.calls()["rows"])
                deny(lambda:agent.transfer(name,target_user=b))
            print("Real exclusive active transfer ACL, independent second caller and previous-owner denial PASS")
            # No real provider contact: actual Frappe/Redis permission checks
            # with a fake signed provider response and synthetic account/number.
            from onechat.calling import outbound_preflight as outbound
            from hashlib import sha256
            frappe.set_user("Administrator")
            frappe.db.set_value("OneChat Account",account,{"phone_id":"123456789","url":"https://graph.facebook.com"})
            frappe.db.set_value("OneChat Contact",other_contact,{"wa_number":"15550001235","assigned_to":b})
            frappe.set_user(b)
            cache=frappe.cache()
            throttle=cache.make_key("onechat:outbound-check:"+sha256((b+"\n"+other_contact).encode()).hexdigest())
            try:
                with patch("onechat.whatsapp.accounts.graph",return_value={"messaging_product":"whatsapp","permission":{"status":"permanent"},"actions":[{"action_name":"start_call","can_perform_action":True}]}) as graph:
                    assert outbound.contact_permission(other_contact)["can_call"]
                    assert outbound.contact_permission(other_contact)["status"]=="throttled"
                    assert graph.call_count==1
                    assert graph.call_args.args[1]=="123456789/call_permissions"
                    assert graph.call_args.kwargs=={"params":{"user_wa_id":"15550001235"},"method":"GET"}
                print("Real authorized contact scope, live-shaped Meta permission response and Redis throttle PASS")
            finally:
                cache.delete(throttle)



    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("Synthetic rows rolled back PASS")
