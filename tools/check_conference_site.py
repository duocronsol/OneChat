"""Disposable MariaDB workflow; signed sidecar simulated, no live provider."""
import secrets
from unittest.mock import patch
from contextlib import ExitStack
import frappe
from frappe.utils import now_datetime,add_to_date
from check_isolated_security_site import SITE,fixture_agents
from onechat.calling import conference as c,conference_media as media,extensions,reservations
from onechat.collaboration import threads,keys,activity,api
from onechat.inbox import visibility
from onechat.calling.signaling import SignalError

AUDIO="v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=fingerprint:sha-256 AB:CD\r\na=candidate:1 1 UDP 1 192.0.2.1 5000 typ relay\r\n"

def deny(fn):
    try:fn()
    except (frappe.PermissionError,frappe.ValidationError):return
    raise AssertionError("Expected rejection")

def run():
    assert frappe.local.site==SITE and frappe.session.user=="Administrator"
    assert not frappe.db.count("OneChat User")
    assert not frappe.db.count(c.ROOM)
    tables=("User","OneChat User",extensions.DOCTYPE,c.ROOM,c.PART,*threads.TABLES)
    counts={dt:frappe.db.count(dt) for dt in tables}
    state={};closed=set();removed=set();failing=set()
    def signed(room,op,candidate=None,*,sdp=None,revision=None,action=None):
        k=(room,candidate)
        if op=="close":
            if room in failing:raise SignalError("Unavailable")
            closed.add(room)
            for p in list(state):
                if p[0]==room:del state[p]
            return {"ok":True}
        if op=="remove":
            if room in failing:raise SignalError("Unavailable")
            removed.add(k);state.pop(k,None);return {"ok":True}
        if op=="status" and k not in state:return {"candidate":candidate,"present":False}
        if room in closed or k in removed:raise SignalError("Closed")
        if op=="reserve":
            state.setdefault(k,dict(candidate=candidate,present=True,active=False,connected=False,muted=False,held=True,revision=0,action=""))
            return {"ok":True}
        st=state[k]
        if op=="offer":st["connected"]=True;return {"sdp":"v=0"}
        if op=="status" or op=="heartbeat":return dict(st)
        if op=="command":
            assert revision==st["revision"]+1 or (revision==st["revision"] and action==st["action"])
            if action=="activate":assert st["connected"];st.update(active=True,held=False)
            elif action=="mute":st["muted"]=True
            elif action=="unmute":st["muted"]=False
            elif action=="hold":st["held"]=True
            elif action=="resume":st["held"]=False
            st.update(revision=revision,action=action)
            return {"ok":True}
        raise AssertionError(op)
    try:
        fixture_agents();fixture_agents()
        a,b,d,e,f,g=visibility.app_users()[:6]
        for user in (a,b,d,e,f,g):extensions.assign(user)
        thread=threads.create_group(a,[b,d,e,f],"Conference fixture","Group",secrets.token_hex(16))
        token_a,token_b,token_d,wrong=[secrets.token_hex(32) for _ in range(4)]
        nonce=secrets.token_hex(16)
        with ExitStack() as stack:
            stack.enter_context(patch.object(c.sig,"ready",return_value=True))
            stack.enter_context(patch.object(media,"available",return_value=True))
            stack.enter_context(patch.object(media,"control",side_effect=signed))
            stack.enter_context(patch.object(frappe,"publish_realtime",return_value=None))
            frappe.set_user(a)
            deny(lambda:c.start(thread,[g],nonce,token_a))
            row=c.start(thread,[b,d],nonce,token_a);name=row["name"]
            assert row["status"]=="Connecting" and row["host"]
            assert c.busy(a) and not c.busy(b)
            assert c.start(thread,[b,d],nonce,token_a)["name"]==name
            deny(lambda:c.start(thread,[b],secrets.token_hex(16),token_a))
            deny(lambda:c.offer(name,wrong,AUDIO))
            frappe.set_user(b)
            assert not c.incoming()["rows"]
            frappe.set_user(a)
            assert c.offer(name,token_a,AUDIO)["sdp"]=="v=0"
            assert c.poll(name,token_a)["status"]=="Connected"
            assert c.poll(name,token_a)["revision"]==1
            frappe.set_user(g)
            deny(lambda:c.accept(name,wrong))
            frappe.set_user(b)
            assert c.incoming()["rows"][0]["name"]==name
            assert c.accept(name,token_b)["status"]=="Connecting"
            assert c.busy(b)
            deny(lambda:c.accept(name,wrong))
            assert c.offer(name,token_b,AUDIO)["sdp"]=="v=0"
            assert c.poll(name,token_b)["status"]=="Connected"
            deny(lambda:c.roster(name,token_b))
            deny(lambda:c.remove(name,token_b,a))
            assert c.command(name,token_b,"mute",2)["muted"]
            assert c.command(name,token_b,"mute",2)["muted"]
            assert c.command(name,token_b,"resume",4)["status"]=="Conflict"
            assert c.command(name,token_b,"hold",3)["held"]
            assert not c.command(name,token_b,"resume",4)["held"]
            frappe.set_user(a)
            assert {p["user"] for p in c.roster(name,token_a)["rows"]}=={e,f}
            row=c.invite(name,token_a,e)
            assert len(row["participants"])==4
            assert not c.roster(name,token_a)["rows"]
            deny(lambda:c.invite(name,token_a,f))
            frappe.set_user(e);assert c.decline(name)["ok"]
            frappe.set_user(d)
            assert c.accept(name,token_d)["status"]=="Connecting"
            assert c.offer(name,token_d,AUDIO)["sdp"]=="v=0"
            assert c.poll(name,token_d)["status"]=="Connected"
            frappe.set_user(a)
            # Removal from underlying conversation revokes the live media.
            activity.change_member(thread,a,d,False)
            row=c.poll(name,token_a)
            assert all(p["user"]!=d for p in row["participants"])
            assert not c.busy(d)
            frappe.set_user(d);deny(lambda:c.poll(name,token_d))
            frappe.set_user(a)
            assert c.remove(name,token_a,b)["ok"]
            assert not c.busy(b)
            assert c.leave(name,token_a)["ok"]
            assert not c.busy(a)
            assert frappe.db.get_value(c.ROOM,name,"status")=="Completed"
            assert any(p["kind"]=="Conference" and p["call_status"]=="Completed" for p in api.timeline(thread)["rows"])
            # Directory creates an explicitly selected private group and room.
            nd=secrets.token_hex(16)
            deny(lambda:c.start_from_directory([b],nd,token_a))
            directory=c.start_from_directory([b,e],nd,token_a)
            assert directory["thread"]!=thread
            assert {p["user"] for p in directory["participants"]}=={a,b,e}
            assert c.start_from_directory([b,e],nd,token_a)["name"]==directory["name"]
            deny(lambda:c.start_from_directory([b,f],nd,token_a))
            assert c.leave(directory["name"],token_a)["ok"]
            # Uncertain signed close holds capacity until the bounded fence.
            second=c.start(thread,[b],secrets.token_hex(16),token_a)["name"]
            assert c.offer(second,token_a,AUDIO)["sdp"]=="v=0"
            assert c.poll(second,token_a)["status"]=="Connected"
            failing.add(second)
            c.leave(second,token_a)
            assert c.busy(a)
            assert frappe.db.get_value(c.ROOM,second,"status")=="Closing"
            frappe.db.set_value(c.PART,c.pkey(second,a),"deadline",add_to_date(now_datetime(),seconds=-1))
            room=c.lock_room(second);doc=threads.lock_thread(thread)
            c.enforce(room,doc,c.parts(room))
            assert not c.busy(a)
            assert frappe.db.get_value(c.ROOM,second,"status")=="Completed"
            print("Conference: membership, device ownership, explicit consent, capacity, roster, revision controls, revocation, timeline and bounded uncertain cleanup PASS")
    finally:
        frappe.set_user("Administrator");frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("All conference fixtures rolled back PASS")
