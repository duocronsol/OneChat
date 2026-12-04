"""Real-schema grouped inbox acceptance, independently paged and scoped."""
import secrets
import sys
from unittest.mock import patch
import frappe
from onechat.collaboration import api,channels,threads as t
from onechat.inbox import visibility
from onechat.workspace import push_outbox
from check_isolated_security_site import fixture_agents,SITE
from check_conversation_security_site import deny,invalid

def nonce(): return secrets.token_hex(16)

def run():
    assert frappe.local.site==SITE
    fixture_agents()
    a,b,c=visibility.app_users()[:3]
    tag="grouped-"+nonce()
    try:
        with patch.object(frappe,"publish_realtime"),patch.object(push_outbox,"enqueue"):
            frappe.set_user(a)
            group=api.create_group([b],tag+" group","Group",nonce())["name"]
            channel=api.create_group([b],tag+" channel","Channel",nonce())["name"]
            dm=api.open_dm(b)["name"]
            api.send_message(channel,tag+" unread",nonce())
            api.send_message(dm,tag+" direct",nonce())
            for i in range(41):
                api.create_group([b],tag+f" extra {i}","Group",nonce())
            frappe.set_user(b)
            assert {r["name"] for r in api.list_threads(kind="Channel")["rows"]}=={channel}
            assert {r["name"] for r in api.list_threads(kind="DM")["rows"]}=={dm}
            first=api.list_threads(kind="Group")
            assert len(first["rows"])==40 and first["next"]
            second=api.list_threads(kind="Group",**first["next"])
            assert len(second["rows"])==2 and not second["next"]
            assert len({r["name"] for r in first["rows"]+second["rows"]})==42
            print("independent_kind_keyset_pagination_no_starvation PASS")
            assert api.list_threads(kind="Channel",query=tag)["rows"]
            assert not api.list_threads(kind="DM",query=tag)["rows"]
            assert api.list_threads(kind="Channel",view="unread")["rows"]
            assert not api.list_threads(kind="Group",view="unread")["rows"]
            invalid(lambda:api.list_threads(kind="Unknown"))
            counts=api.inbox_counts()
            assert counts["open"]==44 and counts["unread"]==2
            assert counts["by_kind"]["Channel"]["unread"]==1 and counts["by_kind"]["DM"]["unread"]==1
            assert counts["by_kind"]["Group"]["open"]==42
            print("filters_and_exact_scoped_section_counts PASS")
            frappe.set_user(c)
            assert all(not api.list_threads(kind=kind)["rows"] for kind in ("Channel","Group","DM"))
            assert api.inbox_counts()["open"]==0
            frappe.set_user(a)
            api.remove_member(channel,b)
            frappe.set_user(b)
            assert not api.list_threads(kind="Channel")["rows"] and api.inbox_counts()["by_kind"]["Channel"]["open"]==0
            deny(lambda:api.timeline(channel))
            print("nonmember_and_revoked_section_denial PASS")
            # Pin one group to verify that the server retains its order.
            api.set_preference(group,"pinned",1)
            assert api.list_threads(kind="Group")["rows"][0]["name"]==group
            print("pins_sort_inside_their_own_section PASS")
    finally:
        frappe.set_user("Administrator")
        frappe.db.rollback()
    assert frappe.db.count(t.THREAD)==0 and frappe.db.count("OneChat User")==0
    print("grouped_inbox_fixtures_rolled_back PASS")

if __name__=="__main__":
    frappe.init(site=SITE,sites_path=sys.argv[1])
    frappe.connect()
    frappe.set_user("Administrator")
    try:run()
    finally:
        frappe.db.rollback()
        frappe.destroy()
