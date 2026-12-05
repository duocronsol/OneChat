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

def busy_users():
    import frappe
    from frappe.utils import now_datetime
    # Four set-based indexed queries rather than probing capacity for each agent.
    # Match reservations.capacity_conflict's active and lease conditions.
    busy={row[0] for row in frappe.db.sql(
        "select distinct agent from `tabOneChat Voice Call` where agent is not null and status in ('Connected','Held')") if row[0]}
    now=now_datetime()
    busy.update(row[0] for row in frappe.db.sql("""
        select distinct reservation_owner from `tabOneChat Voice Call`
        where reservation_owner is not null and reservation_until>%s
        and status in ('Ringing','Queued') and (answer_deadline is null or answer_deadline>%s)
        """,(now,now)) if row[0])
    if frappe.db.table_exists("OneChat Call Session"):
        for field in ("caller","callee"):
            busy.update(row[0] for row in frappe.db.sql(
                f"select distinct {field} from `tabOneChat Call Session` where status in ('Ringing','Connecting','Connected')") if row[0])
    return busy
