"""Search only the current membership interval, never return attachment bytes."""
import frappe
from frappe import _
from onechat.collaboration import threads as t,keys

PAGE=25

@frappe.whitelist(methods=["POST"])
def messages(thread:str,query:str,before=None):
    _doc,_ident,member=t.access(thread,t.actor(),lock=True)
    if not isinstance(query,str) or not 2<=len(query.strip())<=120 or "\x00" in query:
        frappe.throw(_("Enter 2–120 characters to search."))
    from onechat.collaboration.api import _cursor_int
    cursor=_cursor_int(before) if before is not None else 2147483647
    # JSON_UNQUOTE reverses the text-only JSON storage format. Explicit
    # escape makes '%' and '_' literal, and parameters never become SQL.
    pattern="%"+query.strip().replace("!","!!").replace("%","!%").replace("_","!_")+"%"
    rows=frappe.db.sql("""
        select name,activity_seq,body,creation,actor_identity from `tabOneChat Thread Activity`
        where thread=%s and kind='Message' and activity_seq>%s and activity_seq<%s
          and lower(json_unquote(body)) like lower(%s) escape '!'
        order by activity_seq desc limit 26
        """,(thread,member.joined_seq or 0,cursor,pattern),as_dict=True)
    out=[]
    labels={}
    for row in rows[:PAGE]:
        if row.actor_identity not in labels:
            u=frappe.db.get_value(t.IDENTITY,row.actor_identity,"user")
            labels[row.actor_identity]=frappe.db.get_value("OneChat User",{"user":u},"full_name") if u else None
        out.append({"name":row.name,"sequence":row.activity_seq,"body":keys.decode_body(row.body),
            "creation":row.creation,"author":labels[row.actor_identity] or _("Former member")})
    return {"rows":out,"next":out[-1]["sequence"] if len(rows)>PAGE else None}
