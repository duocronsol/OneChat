"""Private bounded attachment content in a no-permission DocType.

Storage is transactional with the timeline. No Frappe File URLs, no cache
or provider sends. Every content fetch rechecks membership and join cutoff.
"""
import frappe
from frappe import _
from onechat.collaboration import threads as t, productivity as prod, media_policy as policy

ATTACHMENT="OneChat Thread Attachment"
FIELDS=["activity","filename","mime","size_bytes","voice_note"]

def ready():
    return frappe.db.table_exists(ATTACHMENT)

def metadata(rows):
    names=[r.name for r in rows if r.kind=="Message"]
    if not names or not ready():
        return {}
    return {r.activity:{k:r[k] for k in FIELDS if k!="activity"} for r in frappe.get_all(ATTACHMENT,filters={"activity":["in",names]},fields=FIELDS,limit_page_length=len(names))}

@frappe.whitelist(methods=["POST"])
def send(thread:str,filename:str,encoded:str,nonce:str,caption="",voice_note=0,reply_to=None,mentions=None):
    user=t.actor()
    if not ready():
        t.deny()
    # Reject nonmembers before decoding/inspecting content.
    t.access(thread,user)
    if voice_note not in (0,1,False,True,"0","1"):
        frappe.throw(_("Invalid attachment type."))
    try:
        item=policy.validate_internal(filename,encoded,int(voice_note)==1)
    except ValueError as exc:
        frappe.throw(str(exc))
    if not isinstance(caption,str):
        frappe.throw(_("Invalid caption."))
    from onechat.collaboration import activity
    body=caption.strip() or (_("Voice message") if item["voice_note"] else _("Attachment: {0}").format(filename))
    return activity.post(thread,user,body,nonce,reply_to,mentions,attachment=item)

@frappe.whitelist(methods=["POST"])
def fetch(thread:str,name:str):
    user=t.actor()
    _doc,_ident,member=t.access(thread,user,lock=True)
    prod.visible_message(thread,name,member)
    if not ready():
        t.deny()
    row=frappe.db.get_value(ATTACHMENT,{"activity":name,"thread":thread},FIELDS+["payload"],as_dict=True)
    if not row:
        t.deny()
    return {k:row[k] for k in FIELDS+["payload"] if k!="activity"}
