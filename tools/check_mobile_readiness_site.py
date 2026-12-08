"""Real disposable DB and Redis, no provider traffic."""
import secrets
from unittest.mock import patch
import frappe
from frappe.utils import now_datetime
from check_isolated_security_site import SITE,fixture_agents,insert
from onechat.collaboration import endpoint_registry as e,communication_policy as policy
from onechat.calling import mobile_readiness as m
from onechat.inbox import visibility
from onechat.collaboration.keys import digest

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User")
    tables=("OneChat Agent Endpoint","OneChat Account","OneChat User","User","OneChat Message")
    counts={dt:frappe.db.count(dt) for dt in tables}
    tag="mobile-"+secrets.token_hex(6)
    cache=frappe.cache();keys=set()
    permission={"messaging_product":"whatsapp","permission":{"status":"permanent"},"actions":[{"action_name":"start_call","can_perform_action":True}]}
    try:
        fixture_agents()
        a,b=visibility.app_users()[:2]
        account=insert("OneChat Account",tag,account_name=tag,status="Active",channel="WhatsApp",phone_id="111111111111111",business_id="333333333333333",display_phone_number="+12025550199",url="https://graph.facebook.com",version="v23.0",voice_enabled=1,voice_outbound=1)
        frappe.set_user(a)
        e.request_registration(account,"+12025550101",0,0,1,"parallel")
        with patch("onechat.whatsapp.accounts.graph") as graph:
            assert m.check(account,1)["reason"]=="ownership_required";graph.assert_not_called()
        name=e.key(a,account)
        frappe.db.set_value(e.DOCTYPE,name,{"state":"Verified","verified_at":now_datetime(),"proof_business_id":"333333333333333","revision":2})
        value,reason=m.scope(a,account,2)
        assert value and reason is None
        keys.add(m.observed_key(value));keys.add(m.epoch_key(a,account))
        throttled="onechat:mobile-check:"+digest("agent",a)
        keys.add(throttled)
        # Keep synthetic fixtures inside the disposable transaction while
        # exercising real row reads, Redis and exact provider GET arguments.
        with patch.object(frappe.db,"rollback"),patch("onechat.whatsapp.accounts.graph",return_value=permission) as graph:
            row=m.check(account,2)
            assert row["permission"]["can_call"] is True and row["effective_mode"]=="system_only" and not row["bridge_ready"]
            assert "12025550101" not in str(row)
            graph.assert_called_once()
            assert graph.call_args.args[1]=="111111111111111/call_permissions"
            assert graph.call_args.kwargs=={"params":{"user_wa_id":"12025550101"},"method":"GET"}
            assert m.check(account,2)["reason"]=="throttled"
            graph.assert_called_once()
        frappe.set_user(b)
        assert m.status(account)["reason"]=="ownership_required"
        frappe.set_user(a)
        assert m.status(account)["permission"]["can_call"]
        print("Owner-scoped exact Meta GET, 5s cooldown, no personal number or activation grant PASS")
        frappe.set_user("Administrator")
        summary=m.admin_summary(account)
        assert summary["counts"]=={"registered":1,"verified_opted_in":1,"permission_observed":1,"permission_allowed":1},summary
        assert "12025550101" not in str(summary) and a not in str(summary)
        with patch.object(frappe,"publish_realtime") as publish:
            assert not m.invalidate_reply(value[1],"12025550102")
            assert m.invalidate_reply(value[1],"12025550101")
            publish.assert_called_once_with("onechat_mobile_permission_changed",{},user=a,after_commit=True)
        frappe.set_user(a)
        assert m.status(account)["permission"] is None
        keys.add(m.observed_key(value))
        print("Admin aggregates without personal identities, exact owner-only invalidation PASS")
        cache.delete_value(throttled)
        def revoke_during_get(*args,**kw):
            frappe.db.set_value(e.DOCTYPE,name,{"call_requested":0,"revision":3})
            return permission
        with patch.object(frappe.db,"rollback"),patch("onechat.whatsapp.accounts.graph",side_effect=revoke_during_get):
            assert m.check(account,2)["reason"]=="registration_changed"
        assert m.status(account)["reason"]=="consent_required"
        frappe.db.set_value(e.DOCTYPE,name,{"call_requested":1,"revision":4})
        cache.delete_value(throttled)
        value,_=m.scope(a,account,4);keys.add(m.observed_key(value))
        def reply_during_get(*args,**kw):
            with patch.object(frappe,"publish_realtime"):
                assert m.invalidate_reply(value[1],"12025550101")
            return permission
        with patch.object(frappe.db,"rollback"),patch("onechat.whatsapp.accounts.graph",side_effect=reply_during_get):
            assert m.check(account,4)["reason"]=="permission_changed"
        keys.add(m.observed_key(value))
        assert m.status(account)["permission"] is None
        frappe.db.set_value(e.ACCOUNT,account,"phone_id","444444444444444")
        assert m.status(account)["reason"]=="ownership_required"
        print("Revision revoke, concurrent signed reply and account remap cannot resurrect cached permission PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
        for key in keys:cache.delete_value(key)
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("Synthetic fixtures and cache entries removed PASS")
