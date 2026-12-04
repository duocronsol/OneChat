"""Real-schema DB integration suite on the disposable OneChat acceptance site only.

No login credentials, browser sessions, email or provider calls are created.
All synthetic data is rolled back; this is not HTTP/browser certification.
"""
import importlib
import secrets
import sys
from pathlib import Path

import frappe
from onechat.inbox import visibility
from onechat.collaboration import threads
from onechat.workspace import session

SITE = "onechat-acceptance.local"


def insert(dt, name, **fields):
    doc = frappe.get_doc({"doctype": dt, **fields})
    doc.name = name
    doc.db_insert()
    return name


def fixture_agents():
    tag = "fixture-" + secrets.token_hex(8)
    for index in range(3):
        user = f"{tag}-{index}@example.invalid"
        insert("User", user, email=user, first_name=f"Test Agent {index}",
               full_name=f"Test Agent {index}", user_type="System User", enabled=1,
               send_welcome_email=0)
        insert("Has Role", tag+f"-role-{index}", parent=user, parenttype="User",
               parentfield="roles", idx=1, role="OneChat Agent")
        # OneChat User uses autoname field:user; native save normalizes it.
        insert("OneChat User", user, user=user,
               first_name="Test", full_name=f"Test Agent {index}", enabled=1, availability="Available")
        assert threads.registered(user) and not session.is_admin(user)
    assert len(visibility.app_users()) >= 3


def run():
    assert frappe.local.site == SITE
    assert set(frappe.get_installed_apps()) == {"frappe", "onechat"}
    assert frappe.get_meta("OneChat Contact").get_field("last_message").permlevel == 1
    assert frappe.get_meta("OneChat Contact Account").get_field("account").permlevel == 1
    assert "Moderator" in frappe.get_meta(threads.MEMBER).get_field("member_role").options.splitlines()
    assert "Ownership transferred" in frappe.get_meta(threads.ACTIVITY).get_field("kind").options.splitlines()
    assert "onechat.workspace.notifications.notification_query" in frappe.get_hooks("permission_query_conditions").get("Notification Log", [])
    print("real_installed_security_schema_and_hooks PASS")
    for name in ("check_conversation_security_site", "check_external_search_alert_security_site",
                 "check_native_access_lifecycle_site"):
        frappe.set_user("Administrator")
        fixture_agents()
        try:
            importlib.import_module(name).run()
        finally:
            frappe.set_user("Administrator")
            frappe.db.rollback()
    assert frappe.db.count("OneChat User") == 0
    print("isolated_non_login_fixtures_rolled_back PASS")


if __name__ == "__main__":
    sites = Path(sys.argv[1]).resolve()
    assert sites.name == "sites" and sites.parent.name == "onechat-b112-isolated"
    frappe.init(site=SITE, sites_path=str(sites))
    frappe.connect()
    frappe.set_user("Administrator")
    try:
        run()
    finally:
        frappe.db.rollback()
        frappe.destroy()
