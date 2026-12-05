"""Isolated internal voice readiness; synthetic configuration, no network or calls."""
import sys
from unittest.mock import patch
import frappe
from onechat.calling import extensions,internal_readiness as ready,internal_signal as sig
from onechat.inbox import visibility
from check_isolated_security_site import fixture_agents,SITE
from check_conversation_security_site import deny

def run():
    assert frappe.local.site==SITE
    fixture_agents()
    a,b,c=visibility.app_users()[:3]
    try:
        with patch.object(frappe,"publish_realtime"):
            for user in (a,b,c): extensions.assign(user)
            frappe.conf.onechat_internal_voice_enabled=0
            frappe.conf.onechat_voice_emergency_stop=0
            frappe.conf.onechat_voice_browser_turn=[]
            frappe.conf.onechat_voice_turn_secret=None
            from onechat.calling.deployment import internal_relay_preflight
            pre=internal_relay_preflight()
            assert pre=={"source":"site_incomplete","configured":False,"schema":True,"emergency_stop":False}
            frappe.set_user(a)
            assert sig.status()=={"enabled":False,"reason":"relay_missing"}
            deny(lambda:ready.relay_probe())
            print("agent_readiness_reason_and_probe_permission PASS")
            frappe.set_user("Administrator")
            result=ready.status()
            assert result["checks"]["session_schema"] and not result["checks"]["relay_configured"]
            assert ready.relay_probe()=={"state":"relay_missing","ice_servers":[]}
            print("admin_safe_checks_and_missing_relay PASS")
            # Deliberately non-routable fictional config. No browser allocation or calls.
            frappe.conf.onechat_voice_browser_turn=["turn:relay.example.invalid:3478"]
            frappe.conf.onechat_voice_turn_secret="test-only-"*4
            result=ready.relay_probe()
            assert result["state"]=="configured" and result["ice_servers"][0]["credential"]
            assert frappe.conf.onechat_voice_turn_secret not in str(result)
            frappe.set_user(a)
            assert sig.status()=={"enabled":False,"reason":"activation_pending"}
            frappe.conf.onechat_internal_voice_enabled=1
            assert sig.ready() and sig.status()=={"enabled":True,"reason":"ready"}
            print("configured_relay_requires_explicit_activation_and_agent_extension PASS")
            frappe.conf.onechat_voice_emergency_stop=1
            assert not sig.ready() and sig.status()["reason"]=="paused"
            frappe.set_user("Administrator")
            assert ready.relay_probe()=={"state":"paused","ice_servers":[]}
            print("emergency_stop_blocks_signal_and_diagnostic PASS")
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert frappe.db.count("OneChat User")==0
    print("readiness_fixtures_rolled_back PASS")

if __name__=="__main__":
    frappe.init(site=SITE,sites_path=sys.argv[1])
    frappe.connect()
    frappe.set_user("Administrator")
    try: run()
    finally:
        frappe.db.rollback()
        frappe.destroy()
