"""Rollback-only site checks. No provider sends, contact mutations or remote sync."""
import json,secrets
from unittest.mock import patch
import frappe
from onechat.automation import composition as c,engine,flows
from onechat.onechat.doctype.onechat_flow import onechat_flow as controller

CONTACT="WC-26-274"

def node(id,kind,cfg=None):
    return {"id":id,"type":"custom","data":{"nodeType":kind,"config":cfg or {}}}

def edge(a,b,handle=None):
    return {"source":a,"target":b,**({"sourceHandle":handle} if handle else {})}

def graph(nodes,edges):
    return json.dumps({"nodes":nodes,"edges":edges})

def make(name,g):
    doc=frappe.get_doc({"doctype":c.FLOW,"flow_name":name,"trigger_type":"Manual","is_active":1,"graph_json":g})
    doc.insert(ignore_permissions=True)
    return doc.name

def run():
    # Site screenshot's actual contact and published Sales flow; no start.
    assert frappe.db.exists("OneChat Contact",CONTACT)
    names=[r["name"] for r in flows.manual_flows(CONTACT)]
    assert "Sales Enquiry Flow" in names and "WhatsApp IVR welcome menu" not in names
    account,version=c.authorize_start("Sales Enquiry Flow",CONTACT)
    with patch.object(engine,"start_manual",return_value=frappe._dict(name="synthetic",status="Waiting")) as start:
        result=flows.start_for_contact("Sales Enquiry Flow",CONTACT,expected_version=version)
        assert result["status"]=="Waiting"
        start.assert_called_once_with("Sales Enquiry Flow",CONTACT,account=account,version=version)
    print("actual_inbox_published_sales_available_no_voice_or_send",True)
    counts={dt:frappe.db.count(dt) for dt in (c.FLOW,c.VERSION,engine.SESSION,engine.LOG,"OneChat Message","OneChat Voice Call")}
    prefix="Synthetic composition "+secrets.token_hex(5)
    try:
        with patch.object(controller,"schedule_sync"),patch.object(controller,"clear_trigger_cache"),patch.object(engine,"sync_contact"),patch.object(engine,"stop_open_sessions"),patch.object(engine.Run,"send") as send:
            dst=make(prefix+" B",graph([node("entry","manual_trigger",{"allow_agent_start":0}),node("ask","ask_question",{"text":"{{vars.marker}}","save_as":"answer","answer_type":"text"}),node("end","end")],[edge("entry","ask"),edge("ask","end","answered")]))
            src=make(prefix+" A",graph([node("entry","manual_trigger"),node("vars","set_variable",{"variables":{"marker":"preserved"}}),node("jump","go_to_flow",{"flow":dst})],[edge("entry","vars"),edge("vars","jump")]))
            assert dst not in [r["name"] for r in flows.manual_flows(CONTACT)]
            assert src in [r["name"] for r in flows.manual_flows(CONTACT)]
            # Simulate source with real published destination.
            g=frappe.db.get_value(c.FLOW,src,"graph_json")
            sim=engine.simulate(g)
            assert sim["waiting"]["node"]=="ask" and sim["state"]["context"]["vars"]["marker"]=="preserved",sim
            completed=engine.simulate(g,state=sim["state"],reply={"text":"synthetic reply"})
            assert completed["done"] and completed["state"] is None
            # Actual session transitions with the real engine, but no provider or existing-contact writes.
            result=flows.start_for_contact(src,CONTACT)
            session=frappe.get_doc(engine.SESSION,result["session"])
            assert session.flow==dst and session.status=="Waiting" and session.current_node=="ask"
            saved=json.loads(session.context_json)
            assert saved["context"]["vars"]["marker"]=="preserved"
            assert saved["state"]["flow_handoffs"][-1]["flow"]==dst
            # New published revision does not change a waiting session's pinned graph.
            doc=frappe.get_doc(c.FLOW,dst)
            doc.graph_json=graph([node("entry","manual_trigger"),node("other","end")],[edge("entry","other")])
            doc.save(ignore_permissions=True)
            engine.resume_run(session,{"kind":"reply","message":{"text":"synthetic reply"}})
            assert session.status=="Completed"
            assert json.loads(session.context_json)["context"]["answers"]["answer"]=="synthetic reply"
            assert send.call_count>=1
            # Reject self link, and reject a destination requiring a live call.
            for target in (src,"WhatsApp IVR welcome menu"):
                try:c.validate_links(engine.Graph(graph([node("entry","manual_trigger"),node("jump","go_to_flow",{"flow":target})],[edge("entry","jump")])),src)
                except ValueError:pass
                else:raise AssertionError("Unsafe destination accepted")
            flow=frappe.get_doc(c.FLOW,src)
            fake=engine.Run(flow,engine.Graph(flow.graph_json),{},state={"flow_origin":src,"flow_handoffs":[{"flow":dst,"version":1}]},simulate=True)
            try:c.next_target(fake,dst)
            except ValueError:pass
            else:raise AssertionError("Circular path accepted")
            print("published_handoff_single_session_context_pinned_reply_cycle_guards",True)
    finally:frappe.db.rollback()
    assert all(frappe.db.count(dt)==n for dt,n in counts.items())
    print("synthetic_rows_rolled_back_no_provider_messages_or_calls",True)

if __name__=="__main__":
    import sys
    frappe.init(site=sys.argv[1],sites_path=sys.argv[2]);frappe.connect();frappe.set_user("Administrator")
    try:run()
    finally:frappe.db.rollback();frappe.destroy()
