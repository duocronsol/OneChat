"""Cross-transport busy checks for persistent mobile ownership.

A private candidate is busy until both the race and its provider leg have
closed. Neither a disabled pilot nor an expired ringing deadline releases
uncertain ownership. All mutations must use the existing agent User lock.
"""
import frappe

TABLES=(("OneChat Mobile Call Race","phase","closed"),("OneChat Mobile Provider Leg","status","Closed"))

def busy(user,*,parent=None,locking=False):
    if not user:return False
    for table,field,closed in TABLES:
        if not frappe.db.table_exists(table):continue
        query=f"select name from `tab{table}` where agent=%s and {field}!=%s"
        values=(user,closed)
        if parent is not None:
            query+=" and parent_call!=%s"
            values+=(parent,)
        if locking:query+=" for update"
        if frappe.db.sql(query,values):return True
    return False

def owns_parent(name,*,locking=False):
    if not name or not frappe.db.table_exists(TABLES[0][0]):return False
    query="select name from `tabOneChat Mobile Call Race` where parent_call=%s and phase!='closed'"
    if locking:query+=" for update"
    return bool(frappe.db.sql(query,(name,)))

def require_legacy_parent(name):
    if owns_parent(name,locking=True):
        frappe.throw(frappe._("Call is reserved for endpoint coordination."),frappe.PermissionError)
