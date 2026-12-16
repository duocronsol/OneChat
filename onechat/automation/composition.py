"""Compatible published conversation entry points and bounded tail handoff.

A messaging entry can be invoked by an agent or another messaging flow
without forging a provider event. Call entry points still require live media.
"""
import json
import frappe
from frappe import _
from frappe.utils import cint

FLOW="OneChat Flow"
VERSION="Automation Flow Version"
ENTRY_KINDS=("manual_trigger","message_received")
MAX_HANDOFFS=12


def entry(graph_json):
    from onechat.automation.engine import Graph
    from onechat.calling.unified import has_voice
    if has_voice(graph_json):
        return None
    graph=Graph(graph_json)
    triggers=[node for node in graph.nodes.values() if (Graph.kind(node) or "").endswith("_trigger") or Graph.kind(node) in ("message_received","button_clicked","form_submitted","order_placed","chat_link_opened","comment_received","whatsapp_trigger")]
    if len(triggers)!=1 or Graph.kind(triggers[0]) not in ENTRY_KINDS:
        return None
    config=dict(Graph.config(triggers[0]))
    if Graph.kind(triggers[0])=="manual_trigger":
        config.setdefault("channel","Any")
    return config


def published(name, version=None):
    if not isinstance(name,str) or not 1<=len(name)<=140:
        raise ValueError("Invalid destination flow.")
    row=frappe.db.get_value(FLOW,name,["name","flow_name","is_active","graph_json","trigger_type","published_version"],as_dict=True)
    if not row or not row.is_active or not row.published_version or row.trigger_type not in ("Manual","WhatsApp Incoming"):
        raise ValueError("Choose an active published conversation flow.")
    number=cint(version or row.published_version)
    rev=frappe.db.get_value(VERSION,{"flow":name,"version":number},["graph_json","trigger_type"],as_dict=True)
    if not rev or rev.trigger_type not in ("Manual","WhatsApp Incoming") or (version is None and (rev.graph_json!=row.graph_json or rev.trigger_type!=row.trigger_type)):
        raise ValueError("The destination publication is unavailable.")
    config=entry(rev.graph_json)
    if config is None:
        raise ValueError("This entry requires a different event or live call.")
    return row,rev,number,config


def compatible(config,channel,account):
    return (config.get("channel") or "WhatsApp") in ("Any",channel) and (not config.get("account") or config["account"]==account)


def allowed_entry(config):
    return config.get("allow_agent_start",True) not in (False,0,"0","false")


def conversation(contact):
    from onechat.inbox import accounts,visibility
    from onechat.workspace.session import require
    require("OneChat Message","create")
    visibility.check(contact)
    row=frappe.db.get_value("OneChat Contact",contact,["name","channel","whatsapp_account","disable","opted_out"],as_dict=True)
    if not row or row.disable or row.opted_out:
        frappe.throw(_("This conversation is not available for automation."))
    channel=row.channel or "WhatsApp"
    account=row.whatsapp_account
    if not account or not accounts.can_use(account) or not frappe.db.exists("OneChat Account",{"name":account,"status":["!=","Inactive"]}):
        frappe.throw(_("No permitted active account for this conversation."),frappe.PermissionError)
    return channel,account


def choices(contact):
    channel,account=conversation(contact)
    rows=frappe.get_all(FLOW,filters={"is_active":1,"trigger_type":["in",["Manual","WhatsApp Incoming"]]},fields=["name","flow_name","description"],order_by="flow_name asc",limit_page_length=500)
    out=[]
    for row in rows:
        try:
            _r,_rev,version,cfg=published(row.name)
            if compatible(cfg,channel,account) and allowed_entry(cfg):
                out.append({"name":row.name,"flow_name":row.flow_name,"description":row.description,"version":version})
        except (ValueError,TypeError,KeyError):
            continue
    return out


def authorize_start(name,contact):
    channel,account=conversation(contact)
    _row,_rev,version,cfg=published(name)
    if not allowed_entry(cfg) or not compatible(cfg,channel,account):
        raise ValueError("This flow cannot start in this conversation.")
    return account,version


def validate_links(graph, source=None):
    from onechat.automation.engine import Graph
    for node_id,node in graph.nodes.items():
        if Graph.kind(node)!="go_to_flow":continue
        cfg=Graph.config(node)
        name=cfg.get("flow")
        if set(cfg)-{"flow"} or name==source:
            raise ValueError("A flow cannot jump to itself.")
        published(name)
        if any((edge.get("sourceHandle") or "default")!="error" for edge in graph.edges.get(node_id,[])):
            raise ValueError("Go to flow transfers execution; only its Error output can continue the source.")


def next_target(run,name):
    from onechat.automation.engine import Graph
    if run.waiting:
        raise ValueError("Finish the pending reply before transferring to another flow.")
    history=run.state.get("flow_handoffs") or []
    origin=run.state.get("flow_origin") or run.flow.name
    if len(history)>=MAX_HANDOFFS or name==origin or name==run.flow.name or name in [r["flow"] for r in history]:
        raise ValueError("Circular flow handoff or maximum handoff limit reached.")
    row,revision,version,cfg=published(name)
    context=run.context.get("contact") or {}
    channel=context.get("channel") or "WhatsApp"
    account=run.session.whatsapp_account if run.session else None
    if not run.simulate:
        from onechat.inbox import accounts,visibility
        from onechat.workspace.session import can_read
        if not run.contact or not account or not compatible(cfg,channel,account) or not accounts.can_use(account):
            raise ValueError("Destination is not compatible with this conversation/account.")
        issue_name = run.session.get("issue_conversation") if run.session else None
        if issue_name:
            # Do not consult the legacy contact visibility gate: it deliberately
            # rejects managed contacts, including for admins. Validate the exact
            # issue/account/contact and the running automation principal instead.
            from onechat.inbox import issue_store as store

            issue = frappe.db.get_value(store.ISSUE, issue_name, store.FIELDS, as_dict=True)
            if (
                not issue or issue.contact != run.contact or issue.whatsapp_account != account
                or issue.issue_access_state != "Verified" or issue.status not in ("Open", "Pending")
                or not store.allowed(issue, frappe.session.user)
                or not can_read(store.ISSUE, issue_name)
            ):
                raise ValueError("Destination is not compatible with this conversation/account.")
        elif not visibility.can_see(run.contact) or not can_read("OneChat Contact",run.contact):
            raise ValueError("Destination is not compatible with this conversation/account.")
        if not frappe.db.exists("OneChat Contact",{"name":run.contact,"disable":0,"opted_out":0}):
            raise ValueError("The conversation is not available for automation.")
        if not frappe.db.exists("OneChat Account",{"name":account,"status":["!=","Inactive"]}):
            raise ValueError("The conversation account is inactive.")
    # A real session uses the pinned publication, never a mutable draft.
    return row,Graph(revision.graph_json),version


def apply_target(run,target):
    row,graph,version=target
    name=row.name
    history=run.state.setdefault("flow_handoffs",[])
    run.state.setdefault("flow_origin",run.flow.name)
    history.append({"flow":name,"version":version})
    run.state["retries"]={}
    run.flow=frappe.get_doc(FLOW,name)
    run.graph=graph
    run.waiting=None
    if run.session:
        run.session.flow=name
    return graph.trigger()


def pinned_graph(flow,state):
    history=state.get("flow_handoffs") or []
    if not history:return None
    last=history[-1]
    if last["flow"]!=flow:
        raise ValueError("Flow handoff state is invalid.")
    _row,revision,_version,_cfg=published(flow,last["version"])
    from onechat.automation.engine import Graph
    return Graph(revision.graph_json)
