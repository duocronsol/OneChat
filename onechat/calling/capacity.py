"""Read-only native media/queue capacity snapshot for OneChat account admins."""
import frappe

def safe_capacity(value):
    if not isinstance(value,dict):return {"available":False}
    used,limit=value.get("used"),value.get("limit")
    if type(used) is not int or type(limit) is not int or not 0<=used<=limit<=128 or limit<1:
        return {"available":False}
    return {"available":True,"used":used,"limit":limit,"remaining":limit-used,"outbound_supported":value.get("outbound") is True}

@frappe.whitelist()
def snapshot(account):
    from onechat.calling.settings import guard
    from onechat.calling.client import request_voice
    from onechat.calling.queues import worker_health
    from onechat.calling.outbound_attempts import ready,LIVE
    guard(account)
    try:media=safe_capacity(request_voice(frappe.local.site,"configuration-test","capacity","capabilities"))
    except Exception:media={"available":False}
    queues=worker_health()
    counts={"incoming":0,"outgoing":0}
    if frappe.db.table_exists("OneChat Voice Call"):
        counts["incoming"]=frappe.db.count("OneChat Voice Call",{"account":account,"status":["in",["Ringing","IVR","Queued","Connected","Held"]]})
    if ready():counts["outgoing"]=frappe.db.count("OneChat Outbound Attempt",{"account":account,"status":["in",list(LIVE)]})
    return {"media":media,"queues":{key:{"workers":row["workers"],"pending":row["pending"]} for key,row in queues.items()},"account":counts}
