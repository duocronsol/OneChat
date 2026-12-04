"""Reconcile restricted memberships when native policy records change.

Read paths independently check current eligibility; reconciliation closes the
membership interval so restoration does not silently restore earlier history.
"""
import frappe
from onechat.collaboration import channel_policy as policy, threads as t, lifecycle


def _rows(user=None,kind=None,target=None,after=None,limit=None):
    if not t.ready() or not policy.ready():
        return []
    clauses=["m.active=1","th.kind='Channel'","th.channel_visibility in (%s,%s,%s)"]
    params=list(policy.RESTRICTIONS)
    if user:
        clauses.append("i.user=%s")
        params.append(user)
    if kind:
        if kind not in policy.FIELDS:
            return []
        field=policy.FIELDS[kind]
        if not frappe.db.has_column(t.THREAD,field):
            return []
        clauses.extend(["th.channel_visibility=%s","th."+field+"=%s"])
        params.extend([kind,target])
    if after:
        clauses.append("(th.name>%s or (th.name=%s and m.identity>%s))")
        params.extend([after[0],after[0],after[1]])
    suffix=" limit %s" if limit else ""
    if limit:
        params.append(int(limit))
    return frappe.db.sql("""
        select th.name as thread,m.identity,i.user
        from `tabOneChat Thread Member` m
        join `tabOneChat Thread` th on th.name=m.thread
        join `tabOneChat Participant Identity` i on i.name=m.identity
        where """+" and ".join(clauses)+" order by th.name asc,m.identity asc"+suffix,tuple(params),as_dict=True)


def reconcile(rows):
    count=0
    doc=None
    for row in rows:
        if doc is None or doc.name!=row.thread:
            doc=t.lock_thread(row.thread)
        if not t.registered(row.user) or not policy.eligible(doc,row.user):
            count+=int(lifecycle.close_membership(doc,row.identity,row.user,"policy_revoked"))
    return count


def reconcile_user(user):
    if user:
        return reconcile(_rows(user=user))
    return 0


def user_changed(doc,method=None):
    if doc.name not in ("Guest","Administrator"):
        reconcile_user(doc.name)


def employee_changed(doc,method=None):
    users={doc.get("user_id")}
    before=doc.get_doc_before_save()
    if before:
        users.add(before.get("user_id"))
    for user in sorted(u for u in users if u):
        reconcile_user(user)


def target_changed(doc,method=None):
    kind={"Role":policy.ROLE,"Department":policy.DEPARTMENT}.get(doc.doctype)
    if kind:
        reconcile(_rows(kind=kind,target=doc.name))


def protect_target(doc,method=None,*args,**kwargs):
    kind={"Role":policy.ROLE,"Department":policy.DEPARTMENT}.get(doc.doctype)
    if not kind or not t.ready() or not policy.ready():
        return
    field=policy.FIELDS[kind]
    if frappe.db.has_column(t.THREAD,field) and frappe.db.exists(t.THREAD,
        {"channel_visibility":kind,field:doc.name}):
        frappe.throw(frappe._("This policy target is used by a restricted OneChat channel. Resolve the channel before renaming or deleting it."))


def sweep():
    """Repair currently invalid memberships after out-of-band changes.

    Commit each thread separately through the normal scheduler transaction.
    A revoke/restore entirely between sweeps cannot be reconstructed.
    """
    cursor=None
    while True:
        rows=_rows(after=cursor,limit=200)
        if not rows:
            return
        groups={}
        for row in rows:
            groups.setdefault(row.thread,[]).append(row)
        for group in groups.values():
            try:
                reconcile(group)
                frappe.db.commit()
            except Exception:
                frappe.db.rollback()
                frappe.log_error(title="OneChat restricted membership reconciliation",
                    message="A restricted channel could not be reconciled; retry on next sweep.")
        cursor=(rows[-1].thread,rows[-1].identity)
        if len(rows)<200:
            return
