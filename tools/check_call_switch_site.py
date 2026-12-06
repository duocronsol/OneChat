"""Synthetic disposable DB check. No live media, no provider calls."""
import secrets
from unittest.mock import patch
import frappe
from check_isolated_security_site import SITE,fixture_agents
from onechat.calling import extensions,internal_signal as sig,internal_sessions as calls,switch_store as store
from onechat.calling.call_switch_policy import Leg,Phase
from onechat.inbox import visibility

def deny(fn):
    try:fn()
    except frappe.PermissionError:return
    raise AssertionError("Expected permission denial")

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User") and frappe.db.table_exists(store.DOCTYPE)
    tracked=("OneChat User","User","OneChat Extension",calls.DOCTYPE,store.DOCTYPE)
    counts={dt:frappe.db.count(dt) for dt in tracked}
    token_a,token_b,other=[secrets.token_hex(32) for _ in range(3)]
    try:
        fixture_agents()
        a,b,c=visibility.app_users()[:3]
        ext=extensions.assign(b)
        extensions.assign(a)
        with patch.object(sig,"ready",return_value=True),patch.object(sig,"notice"),patch.object(frappe,"publish_realtime"):
            frappe.set_user(a)
            row=sig.start(ext,secrets.token_hex(16),token_a);name=row["name"]
            deny(lambda:store.open_internal(a,token_a,name))
            frappe.set_user(b)
            sig.action(name,token_b,"accept")
            # Synthetic connected ledger; no SDP or media service involved.
            frappe.db.set_value(calls.DOCTYPE,name,{"status":"Connected","caller_media":1,"callee_media":1})
            frappe.set_user(a)
            deny(lambda:store.open_internal(a,other,name))
            start=store.open_internal(a,token_a,name)
            assert store.open_internal(a,token_a,name)==start
            assert token_a not in frappe.get_doc(store.DOCTYPE,a).as_json()
            deny(lambda:store.read(a,other))
            frappe.set_user(c)
            deny(lambda:store.read(a,token_a))
            frappe.set_user(a)
            candidate=Leg("synthetic-wa","WhatsApp")
            w,e=store.stage(a,token_a,0,"begin",candidate,"op",0,100,120,authorized=True,owns_device=True)
            assert w.phase==Phase.HOLDING and w.audible is None and e[0]["op"]=="pause"
            assert store.read(a,token_a)==(w,e)
            assert store.stage(a,token_a,1,"held","op",1,101,confirmed=True,owned=True)==(w,e)
            assert store.acknowledge(a,token_a,1,e[0]["id"],confirmed=False)==(w,e)
            assert store.acknowledge(a,token_a,0,e[0]["id"],confirmed=True)==(w,e)
            assert store.acknowledge(a,token_a,1,"wrong",confirmed=True)==(w,e)
            assert store.acknowledge(a,token_a,1,e[0]["id"],confirmed=True)==(w,[])
            w,e=store.stage(a,token_a,1,"held","op",1,101,confirmed=True,owned=True)
            assert e[0]["op"]=="connect_muted" and w.phase==Phase.CONNECTING
            store.acknowledge(a,token_a,2,e[0]["id"],confirmed=True)
            w,e=store.stage(a,token_a,2,"abort","op",2,102,owned=True)
            assert [r["op"] for r in e]==["cancel_candidate","restore"]
            assert store.acknowledge(a,token_a,3,e[1]["id"],confirmed=True)==(w,e)
            store.acknowledge(a,token_a,3,e[0]["id"],confirmed=True)
            store.acknowledge(a,token_a,3,e[1]["id"],confirmed=True)
            w,e=store.stage(a,token_a,3,"restored","op",3,103,media_ready=True,other_safe=True)
            assert w.phase==Phase.IDLE and w.foreground==start.foreground and e[0]["op"]=="activate"
            print("Switch workspace device ownership, CAS, ordered journal, rollback policy PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("Synthetic workspace and call fixtures rolled back PASS")
