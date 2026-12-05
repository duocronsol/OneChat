"""Read shared quick replies without manufacturing contact records.
Only text replies with no attachment are supported in this increment.
"""
import frappe
from frappe import _
from onechat.collaboration import threads as t
from onechat.workspace.session import require_read

@frappe.whitelist(methods=["POST"])
def search(thread,query=""):
    doc,ident,_=t.access(thread,t.actor(),lock=True)
    require_read("OneChat Quick Reply")
    from onechat.collaboration.lifecycle import dm_can_post
    if not dm_can_post(doc):t.deny()
    if not isinstance(query,str) or len(query)>100:frappe.throw(_("Invalid quick reply search."))
    q=query.strip().lstrip("/")
    pattern="%"+q+"%"
    rows=frappe.get_list("OneChat Quick Reply",filters={"attach":["is","not set"]},
        or_filters={"shortcut":["like",pattern],"title":["like",pattern]},
        fields=["name","shortcut","title","message"],order_by="shortcut asc",limit_page_length=30)
    return [r for r in rows if isinstance(r.message,str) and r.message.strip() and len(r.message)<=4000]
