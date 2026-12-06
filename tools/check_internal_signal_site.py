"""Rollback-only actual DB checks; synthetic SDP stays in process memory."""
import secrets,frappe
from unittest.mock import patch
from frappe.utils import now_datetime,add_to_date
from onechat.calling import extensions,internal_signal as sig,internal_sessions as calls,reservations
from onechat.collaboration import threads as t
AUDIO="v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=fingerprint:sha-256 AB:CD\r\na=candidate:1 1 UDP 1 192.0.2.1 5000 typ relay\r\n"
class MemoryCache:
    def __init__(self):self.rows={}
    def set_value(self,k,v,**kw):self.rows[k]=v
    def get_value(self,k):return self.rows.get(k)
    def delete_value(self,k):self.rows.pop(k,None)
def deny(fn):
    try:fn()
    except frappe.PermissionError:return
    raise AssertionError("Expected permission denial")
def denied_dnd(fn):
    try:fn()
    except frappe.ValidationError as exc:
        assert "Do Not Disturb" in str(exc)
        return
    raise AssertionError("DND target accepted an incoming dial")

def directory_row(user):
    return next(r for r in extensions.directory()["rows"] if r["user"]==user)

def run():
    users=[r for r in extensions.directory()["rows"] if r["extension"] and t.registered(r["user"])]
    a,b,c=users[:3]
    A,B,C=[r["user"] for r in (a,b,c)]
    counts={dt:frappe.db.count(dt) for dt in (*t.TABLES,calls.DOCTYPE,"OneChat Message","OneChat Voice Call")}
    token_a,token_b,other=[secrets.token_hex(32) for _ in range(3)]
    cache=MemoryCache()
    assert not sig.ready()
    try:
        with patch.object(sig,"ready",return_value=True),patch.object(sig,"notice"),patch.object(frappe,"publish_realtime"):
            for u in (A,B):frappe.db.set_value("OneChat User",{"user":u},"availability","Available",update_modified=False)
            frappe.set_user(B)
            original=frappe.db.get_value("OneChat User",{"user":B},"availability")
            assert extensions.set_internal_dnd(1)=={"internal_dnd":True}
            assert directory_row(B)["internal_dnd"] is True
            assert frappe.db.get_value("OneChat User",{"user":B},"availability")==original
            frappe.set_user(A)
            target=directory_row(B)
            assert target["call_presence"]=="Do not disturb" and "internal_dnd" not in target
            denied_dnd(lambda:sig.start(b["extension"],secrets.token_hex(16),token_a))
            frappe.set_user(B)
            assert extensions.set_internal_dnd(0)=={"internal_dnd":False}
            frappe.set_user(A)
            assert directory_row(B)["call_presence"]=="Available"
            print("self_dnd_privacy_incoming_gate_whatsapp_availability_unchanged",True)
            nonce=secrets.token_hex(16)
            row=sig.start(b["extension"],nonce,token_a)
            name=row["name"]
            assert row["thread"] and row["role"]=="caller"
            assert directory_row(B)["call_presence"]=="Busy"
            assert directory_row(B)["call_detail"]=="Ringing"
            deny(lambda:sig.set_hold(name,token_a,1,0))
            assert sig.start(b["extension"],nonce,token_a)["name"]==name
            deny(lambda:sig.start(b["extension"],nonce,other))
            deny(lambda:sig.poll(name,other))
            def heartbeat():
                return frappe.db.sql("select caller_seen,modified from `tabOneChat Call Session` where name=%s",(name,))[0]
            before=heartbeat()
            with patch.object(sig,"configured_ice",return_value=[{"urls":"turn:example.invalid","credential":"synthetic"}]):
                assert sig.ice_config(name,token_a)[0]["credential"]=="synthetic"
                deny(lambda:sig.ice_config(name,other))
                frappe.set_user(C)
                deny(lambda:sig.ice_config(name,other))
                frappe.set_user(A)
            assert heartbeat()==before
            with patch.object(sig,"now_datetime",return_value=before[0]):
                assert sig.poll(name,token_a)["status"]=="Ringing"
            assert heartbeat()==before
            # A lease refresh still occurs on a later poll, but not every second.
            later=add_to_date(before[0],seconds=6)
            with patch.object(sig,"now_datetime",return_value=later):
                sig.poll(name,token_a)
            assert heartbeat()[0]==later
            print("ice_read_only_claim_membership_and_sparse_heartbeat PASS")
            # Replace only signal storage; other Frappe Redis dependencies remain live.
            with patch.object(sig,"key",side_effect=lambda doc,kind: "onechat:synthetic:"+name+":"+kind):
                real_cache=frappe.cache()
                original_get=real_cache.get_value
                original_set=real_cache.set_value
                original_delete=real_cache.delete_value
                def get(k,*args,**kw):return cache.get_value(k) if isinstance(k,str) and k.startswith("onechat:synthetic:") else original_get(k,*args,**kw)
                def put(k,v,*args,**kw):return cache.set_value(k,v,**kw) if isinstance(k,str) and k.startswith("onechat:synthetic:") else original_set(k,v,*args,**kw)
                def delete(k,*args,**kw):return cache.delete_value(k) if isinstance(k,str) and k.startswith("onechat:synthetic:") else original_delete(k,*args,**kw)
                with patch.object(real_cache,"get_value",side_effect=get),patch.object(real_cache,"set_value",side_effect=put),patch.object(real_cache,"delete_value",side_effect=delete):
                    sig.put_description(name,token_a,"offer",AUDIO)
                    sig.put_description(name,token_a,"offer",AUDIO)
                    deny(lambda:sig.put_description(name,token_a,"offer",AUDIO+"a=inactive\r\n"))
                    frappe.set_user(C)
                    deny(lambda:sig.poll(name,other))
                    assert not sig.incoming()["rows"]
                    frappe.set_user(B)
                    assert any(r["name"]==name for r in sig.incoming()["rows"])
                    assert sig.action(name,token_b,"accept")["status"]=="Connecting"
                    assert directory_row(A)["call_detail"]=="Connecting"
                    assert sig.action(name,token_b,"accept")["status"]=="Connecting"
                    deny(lambda:sig.action(name,other,"accept"))
                    deny(lambda:sig.poll(name,other))
                    assert sig.poll(name,token_b)["description"]==AUDIO
                    assert sig.poll(name,token_b,media=1)["status"]=="Connecting"
                    sig.put_description(name,token_b,"answer",AUDIO)
                    assert sig.poll(name,token_b,media=1)["status"]=="Connecting"
                    frappe.set_user(A)
                    assert sig.poll(name,token_a)["description"]==AUDIO
                    assert sig.poll(name,token_a,media=1)["status"]=="Connected"
                    assert directory_row(B)["call_detail"]=="On call"
                    assert not cache.rows
                    deny(lambda:sig.set_hold(name,other,1,0))
                    held=sig.set_hold(name,token_a,1,0)
                    assert held["self_held"] and not held["peer_held"] and held["hold_revision"]==1
                    assert held["status"]=="Connected"
                    assert directory_row(B)["call_presence"]=="Busy"
                    assert directory_row(B)["call_detail"]=="On hold"
                    assert reservations.capacity_conflict(A,"",now_datetime(),locking=True) is not None
                    assert sig.set_hold(name,token_a,0,0)["self_held"]
                    frappe.set_user(C)
                    third_party=directory_row(A)
                    assert third_party["call_detail"]=="On hold"
                    assert not {"caller","callee","peer_name","thread","contact"}.intersection(third_party)
                    deny(lambda:sig.set_hold(name,other,0,1))
                    frappe.set_user(B)
                    assert sig.poll(name,token_b)["peer_held"]
                    both=sig.set_hold(name,token_b,1,1)
                    assert both["self_held"] and both["peer_held"] and both["hold_revision"]==2
                    frappe.set_user(A)
                    resumed=sig.set_hold(name,token_a,0,2)
                    assert not resumed["self_held"] and resumed["peer_held"]
                    frappe.set_user(B)
                    resumed=sig.set_hold(name,token_b,0,3)
                    assert not resumed["self_held"] and not resumed["peer_held"] and resumed["hold_revision"]==4
                    assert directory_row(A)["call_detail"]=="On call"
                    frappe.set_user(A)
                    assert sig.set_hold(name,token_a,1,4)["self_held"]
                    final=sig.action(name,token_a,"hangup")
                    assert final["status"]=="Completed" and not final["self_held"] and not final["peer_held"]
                    print("participant_owned_hold_revision_conflict_capacity_and_terminal_cleanup",True)
                    assert sig.poll(name,token_a)["status"]=="Completed"
                    assert reservations.capacity_conflict(A,"",now_datetime(),locking=True) is None
                    assert directory_row(B)["call_presence"]=="Available"
                    assert directory_row(B)["call_detail"] is None
                    print("directory_busy_includes_ringing_held_and_clears_on_hangup",True)
            print("site_gate_device_claim_role_isolation_immutable_signal_two_reports_hangup",True)
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("all_synthetic_rows_rolled_back",True)

if __name__=="__main__":
    import sys
    frappe.init(site=sys.argv[1],sites_path=sys.argv[2]);frappe.connect();frappe.set_user("Administrator")
    try:run()
    finally:frappe.destroy()
