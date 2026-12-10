"""Site-local advisory presence. Only an active reservation, not online proof."""
def parse_flag(value):
    if type(value) not in (int,bool,str) or str(value) not in ("0","1","True","False"):
        raise ValueError("Invalid flag")
    return str(value) in ("1","True")

def presence(availability,dnd,busy):
    if busy:
        return "Busy"
    if dnd:
        return "Do not disturb"
    return "Available" if availability=="Available" else "Away"

# The broad Busy category remains the dialing gate. Details never include
# call IDs, participant names, contact, provider or conversation metadata.
DETAIL_RANK={"Ringing":1,"Connecting":2,"On hold":3,"On call":4}

def merge_detail(states,user,detail):
    if user and DETAIL_RANK.get(detail,0)>DETAIL_RANK.get(states.get(user),0):
        states[user]=detail

def busy_states():
    import frappe
    from frappe.utils import now_datetime
    states={}
    for user,status in frappe.db.sql(
        "select distinct agent,status from `tabOneChat Voice Call` where agent is not null and status in ('Connected','Held')"):
        merge_detail(states,user,"On hold" if status=="Held" else "On call")
    now=now_datetime()
    for (user,) in frappe.db.sql("""
        select distinct reservation_owner from `tabOneChat Voice Call`
        where reservation_owner is not null and reservation_until>%s
        and status in ('Ringing','Queued') and (answer_deadline is null or answer_deadline>%s)
        """,(now,now)):
        merge_detail(states,user,"Connecting")
    if frappe.db.table_exists("OneChat Outbound Attempt"):
        from onechat.calling.outbound_attempts import LIVE_SQL
        for user,status in frappe.db.sql("select distinct agent,status from `tabOneChat Outbound Attempt` where status in "+LIVE_SQL):
            merge_detail(states,user,"On call" if status=="Connected" else "On hold" if status=="Held" else "Ringing" if status=="Ringing" else "Connecting")
    if frappe.db.table_exists("OneChat Call Session"):
        held_columns=(frappe.db.has_column("OneChat Call Session","caller_held")
            and frappe.db.has_column("OneChat Call Session","callee_held"))
        hold_sql="caller_held,callee_held" if held_columns else "0,0"
        for caller,callee,status,a,b in frappe.db.sql(
            "select caller,callee,status,"+hold_sql+" from `tabOneChat Call Session` where status in ('Ringing','Connecting','Connected')"):
            detail=("On hold" if a or b else "On call") if status=="Connected" else status
            for user in (caller,callee):
                merge_detail(states,user,detail)
    if frappe.db.table_exists("OneChat Conference Participant"):
        for user,status,held in frappe.db.sql("select distinct user,status,held from `tabOneChat Conference Participant` where status in ('Connecting','Connected','Closing')"):
            merge_detail(states,user,("On hold" if held else "On call") if status=="Connected" else "Connecting")
    return states

def busy_users():
    return set(busy_states())
