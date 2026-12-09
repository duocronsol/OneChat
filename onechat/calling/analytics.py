"""Bounded, permission-filtered call analytics independent of history paging.

The sample contains only finished calls from the selected period. Limits are
applied per transport before ACL filtering; no invisible IDs or raw counts
are returned. The caller must explicitly request this snapshot.
"""
import frappe
from frappe.utils import cint,add_to_date,now_datetime,get_datetime
from onechat.calling import history, outbound_history as outbound
from onechat.calling import internal_sessions as internal, session_state
from onechat.workspace import numbers

LIMIT=500

def internal_visible(row,user):
    if user not in (row.caller,row.callee) or not row.thread:return False
    from onechat.collaboration import threads,keys,channel_policy
    if not threads.registered(user):return False
    ident=threads.identity(user)
    if not ident or not frappe.db.exists(threads.THREAD,row.thread):return False
    doc=frappe.get_doc(threads.THREAD,row.thread)
    if not channel_policy.eligible(doc,user):return False
    member=frappe.db.get_value(threads.MEMBER,keys.member_key(row.thread,ident),["active","joined_seq"],as_dict=True)
    if not member or not member.active:return False
    seq=frappe.db.get_value(threads.ACTIVITY,keys.digest("onechat:call-activity:v1",row.thread,row.name),"activity_seq")
    return bool(seq and int(seq)>int(member.joined_seq or 0))

def internal_project(row):
    return dict(direction="Internal",status=row.status,started_at=row.creation,
        first_agent_at=row.connected_at,ended_at=row.ended_at,
        duration_seconds=history.seconds(row.connected_at,row.ended_at),
        wait_seconds=history.seconds(row.creation,row.connected_at))

def internal_rows(cutoff,user):
    if not frappe.db.table_exists(internal.DOCTYPE):return []
    raw=frappe.get_all(internal.DOCTYPE,filters={"creation":[">=",cutoff],"status":["in",list(session_state.FINAL)]},
        or_filters=[["caller","=",user],["callee","=",user]],fields=["name","thread","caller","callee","status","creation","connected_at","ended_at"],
        order_by="creation desc, name desc",limit_page_length=LIMIT)
    return [internal_project(row) for row in raw if internal_visible(row,user)]

def external_rows(cutoff,direction):
    from onechat.inbox import accounts
    hidden=set(numbers.hidden())
    hidden_teams=set(numbers.hidden_teams())
    user=frappe.session.user
    allowed=[r.name for r in frappe.get_all("OneChat Account",fields=["name"],limit_page_length=0)
        if r.name not in hidden and accounts.can_use(r.name,user)]
    if not allowed:return []
    base={"creation":[">=",cutoff],"account":["in",allowed]}
    if direction=="Inbound":
        if not frappe.db.table_exists(history.CALL):return []
        rows=frappe.get_all(history.CALL,filters={**base,"status":["in",sorted(history.FINAL)]},
            fields=history.FIELDS,order_by="creation desc, name desc",limit_page_length=LIMIT)
        return [{**history.serialize(r),"direction":"Inbound"} for r in rows if r.queue_team not in hidden_teams and history.visible(r)]
    if not outbound.ready():return []
    rows=frappe.get_all(outbound.DOCTYPE,filters={**base,"status":["in",list(outbound.TERMINAL)]},
        or_filters=[["provider_id","is","set"],["failure_stage","in",["provider_unknown","provider_identity_conflict"]]],
        fields=outbound.FIELDS,order_by="creation desc, name desc",limit_page_length=LIMIT)
    return [{**outbound.project(r),"started_at":r.creation,"wait_seconds":None} for r in rows if outbound.visible(r,user) and outbound.placed(r)]

def aggregate(rows):
    result=history.summarize(rows)
    durations=[r["duration_seconds"] for r in rows if r.get("duration_seconds") is not None]
    result.update(answer_rate=round(100*result["agent_connected"]/len(rows),1) if rows else None,
        average_duration_seconds=round(sum(durations)/len(durations)) if durations else None,
        duration_sample=len(durations))
    statuses={}
    daily={}
    for row in rows:
        status=row["status"]
        statuses[status]=statuses.get(status,0)+1
        if row.get("started_at"):
            day=get_datetime(row["started_at"]).date().isoformat()
            counts=daily.setdefault(day,{"total":0,"connected":0,"missed":0})
            counts["total"]+=1
            counts["connected"]+=int(bool(row.get("first_agent_at")))
            counts["missed"]+=int(status=="Missed")
    result["statuses"]=statuses
    result["daily"]=[{"day":day,**counts} for day,counts in sorted(daily.items())]
    return result

@frappe.whitelist(methods=["POST"])
def summary(days=7):
    history.guard()
    days=cint(days)
    if days not in (7,30,90):frappe.throw("Invalid call analytics period.")
    cutoff=add_to_date(now_datetime(),days=-days)
    data={"Inbound":external_rows(cutoff,"Inbound"),"Outbound":external_rows(cutoff,"Outbound"),"Internal":internal_rows(cutoff,frappe.session.user)}
    return {"days":days,"limit_per_transport":LIMIT,"transports":{key:aggregate(rows) for key,rows in data.items()},
        "total":aggregate([row for rows in data.values() for row in rows])}
